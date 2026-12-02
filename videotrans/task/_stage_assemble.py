import glob
import json
import os
import platform
import shutil
import subprocess
import sys
import time
import threading
from pathlib import Path

from videotrans import translator
from videotrans.configure.config import tr, app_cfg, settings, logger
from videotrans.configure.excepts import VideoTransError, FFmpegError
from videotrans.util.help_ffmpeg import get_video_codec, get_audio_time, runffmpeg, get_video_duration
from videotrans.util.help_misc import vail_file, read_last_n_lines, is_novoice_mp4


class AssembleMixin:

    def assembling(self) -> None:
        _st=time.time()
        if self._exit() or self.is_audio_trans or self.cfg.app_mode == 'tiqu' or not self.should_hebing:
            return
        self.precent = self.precent + 3 if self.precent < 95 else self.precent
        self.signal(text=tr('kaishihebing'))
        self._join_video_audio_srt()
        logger.debug(f'[音频+字幕+画面合成阶段结束耗时]:{time.time()-_st}s')

    def task_done(self) -> None:
        if self._exit(): return
        self.precent = max(99, self.precent)

        if self.cfg.app_mode == 'tiqu':
            try:
                Path(f"{self.cfg.target_dir}/{self.cfg.source_language_code}.srt").unlink(
                    missing_ok=True)
                Path(f"{self.cfg.target_dir}/{self.cfg.target_language_code}.srt").unlink(
                    missing_ok=True)
            except OSError:
                logger.warning('仅提取模式时，清理中间文件失败，跳过')
            return self.set_end(True)

        if self.is_audio_trans and vail_file(self.cfg.target_wav):
            try:
                shutil.copy2(self.cfg.target_wav,
                             os.path.normpath(f"{self.cfg.target_dir}/{self.cfg.target_language_code}-{self.cfg.noextname}.wav"))
            except shutil.SameFileError:
                pass
            return self.set_end(True)

        if not Path(self.cfg.targetdir_mp4).exists():
            return self.set_end(False)
        
        if self.cfg.only_out_mp4:
            dst=Path(self.cfg.target_dir).parent / Path(self.cfg.targetdir_mp4).name
            try:
                shutil.move(self.cfg.targetdir_mp4, os.path.normpath(dst))
            except OSError as e:
                shutil.copy2(self.cfg.targetdir_mp4, os.path.normpath(dst))
                logger.exception(f'仅输出mp4时清理临时文件移动视频位置出错，跳过 {e}', exc_info=True)
            
            if dst.exists():
                shutil.rmtree(self.cfg.target_dir, ignore_errors=True)
        
        self.set_end(True)


    def _join_video_audio_srt(self) -> None:
        if self._exit() or not self.should_hebing:
            return
        self.signal(text="Checking novoice.mp4...")
        is_novoice_mp4(self.cfg.novoice_mp4, self.uuid)
        if not Path(self.cfg.novoice_mp4).exists():
            raise VideoTransError(f'{self.cfg.novoice_mp4} 不存在')

        if self.should_dubbing and not vail_file(self.cfg.target_wav):
            raise VideoTransError(f"{tr('The audio file does not exist')}:{self.cfg.target_wav}")

        self.precent = min(max(90, self.precent), 98)
        target_m4a = self.cfg.cache_folder + "/will_embed.m4a"
        output_source_output = True
        duration_ms = int(get_video_duration(self.cfg.novoice_mp4))
        if not self.should_dubbing:
            self.signal(text=tr("Get original sound..."))
            self._get_origin_audio(target_m4a,duration_ms)
        else:
            output_source_output = False
            cmd = [
                "-y",
                "-i",
                self.cfg.name,
                "-vn",
                "-b:a", "128k",
                "-c:a",
                "aac",
                self.cfg.source_wav_output
            ]

            def _output():
                nonlocal output_source_output
                try:
                    runffmpeg(cmd)
                except Exception as e:
                    logger.exception(f'单独输出原始视频中音频文件到目标文件夹失败，跳过{e}', exc_info=True)
                finally:
                    output_source_output = True
            threading.Thread(target=_output, daemon=True).start()
            self.signal(text=tr("Check manually added BGM..."))
            self._back_music()
            self.signal(text=tr("Check original BGM..."))
            self._separate()
            self._film_original_voice()


            _cmd=[
                "-y",
                "-i",
                os.path.basename(self.cfg.target_wav),
                "-ac", "2", "-b:a", "128k", "-c:a", "aac",
                os.path.basename(target_m4a)
            ]
            self.signal(text=tr("Process voiceover for embedding..."))
            runffmpeg(_cmd, cmd_dir=self.cfg.cache_folder)

        shutil.copy2(target_m4a, os.path.normpath(self.cfg.target_wav_output))
        self.precent = min(max(95, self.precent), 98)
        _video_output_ext = settings.get('out_video_ext', '.mp4')
        subtitles_file, subtitle_langcode = None, None
        cover = self._detect_hardsub(duration_ms) if self.cfg.cover_hardsub else None
        cover_chain = self._cover_chain(cover)
        speed_chain = self._speed_chain()
        if self.cfg.subtitle_type > 0:
            self.signal(text=tr("Organize subtitles for embedding..."))
            position = None
            if cover_chain and self.cfg.subtitle_type in [1, 3]:
                from videotrans.util.hardsub_cover import subtitle_center
                position = ('center', subtitle_center(cover))
            subtitles_file, subtitle_langcode = self._process_subtitles(position=position)

        if _video_output_ext!='.mp4':
            subtitle_langcode=translator.get_mkv_code(subtitle_langcode)

        audio_ms = get_audio_time(target_m4a)
        a_v_offset=audio_ms-duration_ms
        logger.debug(f'最终合并视频前：音频时长 {audio_ms}ms, 视频时长: {duration_ms}ms ' + (f'，音频大于时长 {a_v_offset}ms, 应实现视频末尾定格' if a_v_offset>0 else ''))
        # 中间处理均为 h264, 若最终输出也是264，可直接 copy
        is_copy_mode = str(self.video_codec_num) == '264'
        # The slow-video timeline is applied here too, so the video is encoded once
        burn_in = self.cfg.subtitle_type in [1, 3] or bool(cover_chain) or bool(speed_chain)
        is_lossless= is_copy_mode and not self.cfg.video_autorate and not burn_in
        if is_lossless:
            logger.debug(f'当前原始视频是标准264, 输出也是264，未视频慢速，未嵌入硬字幕，实现无损输出。')

        tmp_target_mp4 = self.cfg.cache_folder + f"/laste_target{_video_output_ext}"


        try:
            protxt = self.cfg.cache_folder + f"/compose{time.time()}.txt"
            protxt_basename = os.path.basename(protxt)
            threading.Thread(target=self._hebing_pro, args=(protxt,), daemon=True).start()

            novoice_mp4_basename = os.path.basename(self.cfg.novoice_mp4)
            target_m4a_basename = os.path.basename(target_m4a)
            tmp_target_mp4_basename = os.path.basename(tmp_target_mp4)

            if not app_cfg.video_codec:
                self.signal(text=tr("Check supported hardware codes..."))
                app_cfg.video_codec = get_video_codec(compat=self.video_codec_num)
            self.signal(text=tr("Video + Subtitles + Dubbing in merge"))
            cmd0 = [
                "-y",
                "-progress",
                protxt_basename
            ]

            cmd1 = [
                "-i",
                novoice_mp4_basename,
                "-i",
                target_m4a_basename
            ]
            enc_qua = ['-crf', f'{settings.get("crf", 23)}', '-preset', settings.get('preset', 'medium')]

            fps_mode=None
            if settings.get('fps_mode')=='cfr':
                fps_mode=["-r",f"{self.video_info['video_fps']}","-fps_mode","cfr"]
            elif self.cfg.video_autorate:
                fps_mode=["-fps_mode","vfr"]
            if not burn_in:
                if self.cfg.subtitle_type in [2, 4]:
                    cmd1.extend(["-i", subtitles_file])
                cmd1.extend([
                    '-map',
                    '0:v',
                    '-map',
                    '1:a'
                ])
                if self.cfg.subtitle_type in [2, 4]:
                    cmd1.extend(['-map', '2:s'])

                cmd1.extend([
                    "-c:v",
                    "copy"  if is_copy_mode else f"libx{self.video_codec_num}",
                    "-c:a",
                    "copy",
                ])
                if self.cfg.subtitle_type in [2, 4]:
                    cmd1.extend([
                        "-c:s",
                        "mov_text" if _video_output_ext == '.mp4' else 'srt',
                        "-metadata:s:s:0",
                        f"language={subtitle_langcode}"
                    ])
                self._add_original_audio(cmd1, cmd1, '-map', _video_output_ext)

                cmd2 = [
                    "-movflags",
                    "+faststart",
                ]
                if fps_mode:
                    cmd2.extend(fps_mode)

                cmd2.extend([tmp_target_mp4_basename])
                if is_copy_mode:
                    logger.debug(f'[最终视频合成]copy模式，无需重新编码:\n{cmd0 + cmd1 + cmd2}')
                    runffmpeg(cmd0 + cmd1 + cmd2, cmd_dir=self.cfg.cache_folder, force_cpu=True)
                elif app_cfg.video_codec.startswith('libx') or settings.get('force_lib'):
                    logger.debug(f'[最终视频合成]不支持硬件编码或指定了强制软编解码:\n{cmd0 + cmd1 + cmd2}')
                    runffmpeg(cmd0 + cmd1 + enc_qua + cmd2, cmd_dir=self.cfg.cache_folder, force_cpu=True)
                else:
                    hw_decode_args, _, vcodec, enc_args = self._get_hard_cfg()
                    cmd1[cmd1.index('-c:v') + 1] = vcodec
                    try:
                        self._subprocess(cmd0 + hw_decode_args + cmd1 + enc_args + cmd2)
                    except Exception as e:
                        cmd1[cmd1.index('-c:v') + 1] = f'libx{self.video_codec_num}'
                        logger.exception(f'硬件处理视频合成失败，回退软编 {e}', exc_info=True)
                        logger.debug(f'cmd=\n{cmd0 + cmd1 + enc_qua + cmd2}')
                        runffmpeg(cmd0 + cmd1 + enc_qua + cmd2, cmd_dir=self.cfg.cache_folder, force_cpu=True)

            else:
                # Hard subtitles and/or covering the original ones: the video
                # goes through a filter graph and is re-encoded.
                soft_subs = self.cfg.subtitle_type in [2, 4]
                hard_subs = self.cfg.subtitle_type in [1, 3]
                from videotrans.util._srt_ass import bundled_fonts
                vf_core = self._vf_core(subtitles_file if hard_subs else None, cover_chain, speed_chain,
                                        bundled_fonts(self.cfg.cache_folder) if hard_subs else '')
                if soft_subs:
                    cmd1.extend(["-i", subtitles_file])
                cmd1.append('-filter_complex')
                subtitle_filter = [f"[0:v]{vf_core}[v_out]"]
                cmd2 = [
                    "-map",
                    "[v_out]",
                    "-map",
                    "1:a",
                ]
                if soft_subs:
                    cmd2.extend(['-map', '2:s'])
                cmd2.extend([
                    "-c:v",
                    f'libx{self.video_codec_num}',
                    '-c:a',
                    'copy',
                ])
                if soft_subs:
                    cmd2.extend([
                        "-c:s",
                        "mov_text" if _video_output_ext == '.mp4' else 'srt',
                        "-metadata:s:s:0",
                        f"language={subtitle_langcode}"
                    ])
                self._add_original_audio(cmd1, cmd2, '-filter_complex', _video_output_ext)
                cmd3 = ["-movflags", "+faststart"]

                if fps_mode:
                    cmd3.extend(fps_mode)
                cmd3.extend([ tmp_target_mp4_basename])
                if app_cfg.video_codec.startswith('libx') or settings.get('force_lib'):
                    logger.debug(f'[最终视频合成]不支持硬件编解码或指定了强制软编解码:\n{cmd0 + cmd1 + cmd2}')
                    runffmpeg(self._filter_file(cmd0 + cmd1 + subtitle_filter + cmd2 + enc_qua + cmd3),
                                    cmd_dir=self.cfg.cache_folder, force_cpu=True)
                else:
                    try:
                        hw_decode_args, vf_string, vcodec, enc_args = self._get_hard_cfg(subtitles_file, vf_core=vf_core)
                        cmd2[cmd2.index('-c:v') + 1] = vcodec
                        self._subprocess(self._filter_file(cmd0 + hw_decode_args + cmd1 + [vf_string] + cmd2 + enc_args + cmd3))
                    except Exception as e:
                        cmd2[cmd2.index('-c:v') + 1] = f'libx{self.video_codec_num}'
                        logger.exception(f'硬件处理视频合成失败，回退软编 {e}', exc_info=True)
                        logger.debug(f'cmd=\n{cmd0 + cmd1 + subtitle_filter + cmd2 + enc_qua + cmd3}')
                        runffmpeg(self._filter_file(cmd0 + cmd1 + subtitle_filter + cmd2 + enc_qua + cmd3),
                                        cmd_dir=self.cfg.cache_folder, force_cpu=True)
        except Exception as e:
            raise VideoTransError(tr('Error in embedding the final step of the subtitle dubbing')+str(e)) from e

        if Path(tmp_target_mp4).exists():
            self.cfg.targetdir_mp4=self.cfg.targetdir_mp4[:-4]+_video_output_ext
            try:
                shutil.move(tmp_target_mp4, os.path.normpath(self.cfg.targetdir_mp4))
            except Exception as e:
                logger.exception(e,exc_info=True)
                try:
                    shutil.copy2(tmp_target_mp4, os.path.normpath(self.cfg.targetdir_mp4))
                except Exception as e:
                    logger.exception(e,exc_info=True)
                    raise VideoTransError(tr('Translation successful but transfer failed.', tmp_target_mp4)) from e

        while output_source_output is not True:
            if app_cfg.exit_soft:return
            time.sleep(1)
        return

    def _add_original_audio(self, cmd_in: list, cmd_out: list, before: str, ext: str) -> None:
        """Film mode: keep the source audio as a second, non-default audio track.

        Inserts the source file as the last input (before the token 'before'
        in cmd_in) and adds its mapping, codec and labels to cmd_out.
        Skipped when the video was slowed down: the old audio would drift.
        """
        if not (getattr(self.cfg, 'film_mode', False) and self.should_dubbing):
            return
        if self.video_info.get('streams_audio', 0) < 1:
            return
        if self.cfg.video_autorate:
            logger.debug('[film] video slowed down, original audio track not kept (it would be out of sync)')
            return
        pos = cmd_in.index(before)
        idx = cmd_in[:pos].count('-i')
        cmd_in[pos:pos] = ['-i', Path(self.cfg.name).as_posix()]

        def _lang(name):
            try:
                code = translator.get_subtitle_code(show_target=name) or 'und'
                return translator.get_mkv_code(code) if ext != '.mp4' else code
            except Exception:
                return 'und'

        cmd_out.extend([
            '-map', f'{idx}:a:0',
            '-c:a:1', 'aac', '-b:a:1', '192k',
            '-metadata:s:a:0', f'language={_lang(self.cfg.target_language)}',
            '-metadata:s:a:0', f'title={tr("Dubbed audio")}',
            '-metadata:s:a:1', f'language={_lang(self.cfg.source_language)}',
            '-metadata:s:a:1', f'title={tr("Original audio")}',
            '-disposition:a:0', 'default', '-disposition:a:1', '0',
        ])

    def _detect_hardsub(self, duration_ms: int):
        """Find subtitles burned into novoice_mp4.

        Returns a CoverRegion, or None when there are none or detection fails;
        a failure must not stop the task, the video is then made without cover.
        The result is cached next to the video so a rerun does not scan again.
        """
        from videotrans.util import hardsub_cover as hc
        from videotrans.configure._paths import ROOT_DIR
        title = tr('Detecting original subtitles...')
        src = Path(self.cfg.novoice_mp4)
        cache = Path(self.cfg.cache_folder) / 'hardsub_cover.json'
        key = f'2:{src.stat().st_size}:{int(src.stat().st_mtime)}:{settings.get("hardsub_cover_fps", 3)}'
        try:
            data = json.loads(cache.read_text(encoding='utf-8'))
            if data.get('key') == key:
                logger.debug(f'[hardsub] using cached result {cache}')
                return hc.CoverRegion.from_dict(data['region']) if data.get('region') else None
        except (OSError, ValueError, TypeError, KeyError):
            pass

        self.signal(text=title)
        try:
            model_dir = f'{ROOT_DIR}/models/ocr'
            model = Path(model_dir) / hc.MODEL_FILE
            if not model.exists() or model.stat().st_size == 0:
                from videotrans.util.help_down import down_file_from_hf
                down_file_from_hf(model_dir, urls=[hc.MODEL_URL],
                                  callback=lambda m: self.signal(text=f'{title} {m}'))
            fps = float(settings.get('hardsub_cover_fps', 3) or 3)
            region = hc.detect(self.cfg.novoice_mp4, model, duration=duration_ms / 1000.0,
                               fps=min(10.0, max(1.0, fps)),
                               callback=lambda m: self.signal(text=f'{title} {m}'),
                               stop=self._exit)
        except hc.DetectCancelled:
            return None
        except Exception as e:
            logger.exception(f'[hardsub] detection failed: {e}', exc_info=True)
            self.signal(text=tr('hardsub_detect_failed') + str(e))
            return None
        try:
            cache.write_text(json.dumps({'key': key, 'region': region.to_dict() if region else None}),
                             encoding='utf-8')
        except OSError:
            pass
        if region is None:
            self.signal(text=tr('No original subtitles found'))
        else:
            self.signal(text=tr('hardsub_found', len(region.intervals)))
        return region

    def _cover_chain(self, cover) -> str:
        """Filter fragment that covers the original subtitles, or '' for none."""
        if not cover or not cover.intervals:
            return ''
        from videotrans.util import hardsub_cover as hc
        mode = settings.get('hardsub_cover_mode', 'blur')
        mode = mode if mode in hc.COVER_MODES else 'blur'
        cmd_file = 'hardsub_cover.cmd'
        Path(self.cfg.cache_folder, cmd_file).write_text(hc.sendcmd_script(cover.intervals, mode, cover), encoding='utf-8')
        chain = hc.filter_chain(cover, cmd_file, mode)
        logger.debug(f'[hardsub] cover chain: {chain}')
        return chain

    def _speed_chain(self) -> str:
        """setpts filter for the slow-video timeline worked out at the align stage, or ''."""
        if not self.cfg.video_autorate:
            return ''
        from videotrans.util import video_speed
        segments = video_speed.load(self.cfg.cache_folder)
        if not segments:
            return ''
        logger.debug(f'[video_speed] {len(segments)} segments, {video_speed.total_ms(segments)}ms after slowing down')
        return video_speed.setpts_filter(segments)

    def _filter_file(self, cmd):
        from videotrans.util import video_speed
        return video_speed.filter_script_args(cmd, self.cfg.cache_folder)

    @staticmethod
    def _vf_core(subtitles_file, cover_chain='', speed_chain='', fontsdir='') -> str:
        """The middle of a [0:v]...[v_out] chain.

        Order matters: the cover times come from the source video, so it goes
        before the slow-down; the new subtitles are timed for the output, so
        they go after it.
        """
        parts = [cover_chain] if cover_chain else []
        if speed_chain:
            parts.append(speed_chain)
        if subtitles_file:
            parts.append(f"subtitles=filename='{subtitles_file}'" + (f":fontsdir='{fontsdir}'" if fontsdir else ''))
        return ','.join(parts)

    def _get_origin_audio(self, output,duration_ms=0):
        if self.video_info.get('streams_audio', 0) == 0:
            return
        cmd = [
            "-y",
            "-i",
            self.cfg.name,
            "-vn"
        ]
        v_a_offset=int(self.video_info['time'])-duration_ms
        if duration_ms>0 and v_a_offset>100:
            cmd.extend(['-af', f'apad=pad_dur={v_a_offset/1000.0}'])

        cmd.extend(['-c:a', 'aac', '-b:a', '128k',output])
        return runffmpeg(cmd)

    def _hebing_pro(self, protxt) -> None:
        while 1:
            if app_cfg.exit_soft or self.hasend or self.uuid in app_cfg.stoped_uuid_set: return
            content = read_last_n_lines(protxt)
            if not content:
                time.sleep(0.5)
                continue

            if content[-1] == 'progress=end':
                return
            idx = len(content) - 1
            end_time = "00:00:00"
            while idx > 0:
                if content[idx].startswith('out_time='):
                    end_time = content[idx].split('=')[1].strip()
                    break
                idx -= 1
            self.signal(text=tr('kaishihebing') + f' {end_time}')
            time.sleep(0.5)

    def _get_hard_cfg(self, subtitles_file=None, codec=None, vf_core=None):
        os_name = platform.system()
        if not app_cfg.video_codec:
            app_cfg.video_codec = get_video_codec(compat=self.video_codec_num)
        hw_type = app_cfg.video_codec
        logger.debug(f'原始{hw_type=}')

        if '_' in hw_type:
            _hw_type_list = hw_type.lower().split('_')
            if _hw_type_list[0] == 'vaapi':
                hw_type = 'vaapi'
            else:
                hw_type = _hw_type_list[1]

        logger.debug(f'整理后{hw_type=}')

        codec = f'{self.video_codec_num}' if not codec else codec
        vcodec = f"libx{codec}"
        _crf = f'{settings.get("crf", 23)}'

        global_args = []
        core = vf_core or f"subtitles=filename='{subtitles_file}'"
        vf_string = f"[0:v]{core}[v_out]"

        _preset = settings.get('preset', 'medium')
        if 'fast' in _preset:
            _preset = 'fast'
        elif 'slow' in _preset:
            _preset = 'slow'

        if _preset not in ['fast', 'slow', 'medium']:
            _preset = 'medium'
        enc_args = ['-crf', _crf, '-preset', _preset]

        PRESET_MAP = {
            'nvenc': {'fast': 'p2', 'medium': 'p4', 'slow': 'p7'},
            'qsv': {'fast': 'fast', 'medium': 'medium', 'slow': 'slow'},
            'amf': {'fast': 'speed', 'medium': 'balanced', 'slow': 'quality'},
            'vaapi': {'fast': 'fast', 'medium': 'medium', 'slow': 'slow'},
            'videotoolbox': None
        }

        if hw_type in ['nvenc']:
            vcodec = "h264_nvenc" if codec == '264' else "hevc_nvenc"
            enc_args = ['-cq', _crf, '-preset', PRESET_MAP.get('nvenc').get(_preset, 'p4')]
            if settings.get('hw_decode'):
                global_args = ['-hwaccel', 'cuda', '-hwaccel_output_format', 'cuda']
                vf_string = f"[0:v]hwdownload,format=nv12,{core},hwupload_cuda[v_out]"
            else:
                vf_string = f"[0:v]{core}[v_out]"

            return global_args, vf_string, vcodec, enc_args
        if hw_type in ['videotoolbox']:
            vcodec = "h264_videotoolbox" if codec == '264' else "hevc_videotoolbox"
            quality = int(100 - (int(_crf) * 1.4))
            enc_args = ['-q:v', f'{int(max(1, min(quality, 100)))}']
            return global_args, vf_string, vcodec, enc_args

        if hw_type in ['qsv', 'amf', 'vaapi']:
            if os_name == 'Linux':
                devices = glob.glob('/dev/dri/renderD*')
                device = devices[0] if devices else '/dev/dri/renderD128'
                if settings.get('hw_decode'):
                    global_args = ['-hwaccel', 'vaapi', '-hwaccel_device', device, '-hwaccel_output_format', 'vaapi']
                    vf_string = f"[0:v]hwdownload,format=nv12,{core},format=nv12,hwupload[v_out]"
                else:
                    global_args = [
                        '-init_hw_device', f'vaapi=vaapi:{device}'
                    ]
                    vf_string = f"[0:v]{core},format=nv12,hwupload[v_out]"
                vcodec = "h264_vaapi" if codec == '264' else "hevc_vaapi"
                enc_args = ['-qp', _crf, '-preset', PRESET_MAP.get('vaapi').get(_preset, 'medium')]
                return global_args, vf_string, vcodec, enc_args

            if hw_type in ['qsv']:
                vcodec = "h264_qsv" if codec == '264' else "hevc_qsv"
                enc_args = ['-global_quality', _crf, '-preset', PRESET_MAP.get('qsv').get(_preset, 'medium')]
            else:
                vcodec = "h264_amf" if codec == '264' else "hevc_amf"
                enc_args = ['-rc', 'cqp', '-qp_p', _crf, '-qp_i', _crf, '-quality',
                            PRESET_MAP.get('amf').get(_preset, 'balanced')]
            return global_args, vf_string, vcodec, enc_args

        return global_args, vf_string, vcodec, enc_args

    def _subprocess(self, cmd):
        logger.debug(f'[尝试硬件编解码执行命令]\n{" ".join(cmd)}\n')
        if app_cfg.exit_soft:
            return
        cmd = ["ffmpeg", "-nostdin"] + cmd

        proc = subprocess.Popen(
            cmd,
            encoding="utf-8",
            errors="ignore",
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
            creationflags=(
                subprocess.CREATE_NO_WINDOW if platform.system() == "Windows" else 0
            ),
            cwd=self.cfg.cache_folder,
        )

        _t, _n = 0, 0
        while True:
            try:
                # 内部超时等待 0.1s，同时自动清空缓冲区（无需 sleep）
                stdout, stderr = proc.communicate(timeout=0.1)
                break  # 进程执行完成，跳出循环
            except subprocess.TimeoutExpired:
                _t += 0.1
                _n += 1
                if _n % 10 == 0:
                    self.signal(
                        text=f'Merging  {round(_t, 1)}s'
                    )
                if app_cfg.exit_soft:
                    proc.kill()
                    proc.communicate()
                    return True
                if self._exit():
                    proc.kill()
                    proc.communicate()
                    from videotrans.configure.excepts import StopTask
                    raise StopTask('stopped')

        if proc.returncode != 0:
            logger.error(f"尝试使用硬件执行命令出错:{stderr}\n{stdout},{cmd=}")
            raise RuntimeError(f"{stderr},{stdout}")
        return True