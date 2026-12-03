import math
import os
import shutil
import time
from pathlib import Path

from videotrans.configure.config import tr, logger, settings
from videotrans.util.help_ffmpeg import get_audio_time, runffmpeg, create_concat_txt, concat_multi_audio, \
    change_speed_rubberband
from videotrans.util.help_misc import vail_file


class AudioMixin:

    def _back_music(self) -> None:
        if self._exit() or not self.should_dubbing or not vail_file(self.cfg.target_wav) or not vail_file( self.cfg.background_music):
            return
        try:
            self.signal(text=tr("Adding background audio"))
            vtime = get_audio_time(self.cfg.target_wav)
            atime = get_audio_time(self.cfg.background_music)
            if atime < 1:
                return
            bgm_file=self.cfg.cache_folder + f'/bgm_file.wav'
            self._set_volume(self.cfg.background_music, bgm_file)
            self.cfg.background_music = bgm_file
            beishu = math.ceil(vtime / atime)
            if self.cfg.loop_backaudio and beishu > 1 and vtime - 1000 > atime:
                file_list = [self.cfg.background_music for n in range(beishu + 1)]
                concat_txt = self.cfg.cache_folder + f'/{time.time()}.txt'
                create_concat_txt(file_list, concat_txt=concat_txt)
                concat_multi_audio(
                    concat_txt=concat_txt,
                    out=self.cfg.cache_folder + "/bgm_file_extend.wav")
                self.cfg.background_music = self.cfg.cache_folder + "/bgm_file_extend.wav"

            # amix 加 normalize=0 防止默认归一化把人声音量减半；alimiter 防止音量提升后爆音
            cmd = ['-y',
                   '-i', os.path.basename(self.cfg.target_wav),
                   '-i', self.cfg.background_music,
                   '-filter_complex', "[0:a][1:a]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,alimiter=limit=0.95:level=0",
                   '-ac', '2',
                   '-c:a', 'pcm_s16le',
                   "lastend.wav"
                   ]
            runffmpeg(cmd, cmd_dir=self.cfg.cache_folder)
            self.cfg.target_wav = self.cfg.cache_folder + f"/lastend.wav"
        except Exception as e:
            logger.exception(f'添加背景音乐失败,静默跳过 {e}', exc_info=True)

    def _separate(self) -> None:
        if self._exit() or not self.cfg.embed_bgm or not vail_file(self.cfg.instrument) or not vail_file(self.cfg.target_wav):
            return
        try:
            self.signal(text=tr("Re-embedded background sounds"))
            vtime = get_audio_time(self.cfg.target_wav)
            atime = get_audio_time(self.cfg.instrument)
            if atime < 1:
                return
            beishu = math.ceil(vtime / atime)

            instrument_file = self.cfg.instrument
            logger.debug(f'合并背景音 {beishu=},{atime=},{vtime=}')
            if atime + 1000 < vtime:
                if int(self.cfg.loop_backaudio) == 1:
                    file_list = [instrument_file for n in range(beishu + 1)]
                    concat_txt = self.cfg.cache_folder + f'/{time.time()}.txt'
                    create_concat_txt(file_list, concat_txt=concat_txt)
                    concat_multi_audio(concat_txt=concat_txt,
                                             out=self.cfg.cache_folder + "/instrument-concat.wav")
                else:
                    change_speed_rubberband(instrument_file, self.cfg.cache_folder + f"/instrument-concat.wav",
                                                  vtime)
                instrument_file = self.cfg.cache_folder + f"/instrument-concat.wav"

            tmp_out_wav = Path(self.cfg.cache_folder + f'/{time.time()}-1.wav').as_posix()
            tmp_volume = Path(self.cfg.cache_folder + f'/{time.time()}.wav').as_posix()

            self._set_volume(instrument_file, tmp_volume)
            runffmpeg(['-y', '-i', os.path.basename(self.cfg.target_wav), '-i', os.path.basename(tmp_volume),
                             '-filter_complex',
                             # amix 加 normalize=0 防止默认归一化把人声音量减半；alimiter 防止音量提升后爆音
                             "[0:a][1:a]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,alimiter=limit=0.95:level=0", '-ac', '2', "-b:a", "128k",
                             '-c:a', 'pcm_s16le', os.path.basename(tmp_out_wav)], cmd_dir=self.cfg.cache_folder)
            shutil.copy2(tmp_out_wav, os.path.normpath(self.cfg.target_wav))
        except Exception as e:
            logger.exception(f'重新嵌入分离的背景音失败 {e}', exc_info=True)
    
    def _film_original_voice(self) -> None:
        """Film mode: keep the original voices under the dub, only quieter.

        Mixes the separated voice track (or the whole original audio when the
        separation did not work, the music is missing then anyway) at the
        volume set in film_original_volume; 0 removes the original voices.
        """
        if self._exit() or not getattr(self.cfg, 'film_mode', False) or not self.should_dubbing:
            return
        try:
            vol = float(settings.get('film_original_volume', 0.2) or 0)
        except (TypeError, ValueError):
            vol = 0.2
        if vol <= 0 or not vail_file(self.cfg.target_wav):
            return
        if self.cfg.video_autorate:
            logger.debug('[film] video slowed down, original voices not mixed in (they would be out of sync)')
            return
        if vail_file(self.cfg.instrument) and vail_file(self.cfg.vocal):
            src = self.cfg.vocal
        elif vail_file(self.cfg.source_wav):
            src = self.cfg.source_wav
        else:
            return
        try:
            self.signal(text=tr('film_original_voice_mixing'))
            out = Path(self.cfg.cache_folder + f'/{time.time()}-orig.wav').as_posix()
            level = f'{min(vol, 1.0):.3f}'
            # Louder between the lines (the slider level times film_original_gap_boost),
            # at the slider level under the dialogue
            from videotrans.util.film_duck import gap_level
            try:
                boost = float(settings.get('film_original_gap_boost', 3.0))
            except (TypeError, ValueError):
                boost = 3.0
            gap = gap_level(min(vol, 1.0), boost)
            if gap > vol:
                try:
                    from videotrans.util import film_duck
                    from videotrans.util.help_srt import get_subtitle_from_srt
                    ranges = [(s['start_time'], s['end_time']) for s in get_subtitle_from_srt(self.cfg.source_sub)]
                    ducked = Path(self.cfg.cache_folder + f'/{time.time()}-orig-ducked.wav').as_posix()
                    film_duck.duck(Path(src).as_posix(), Path(self.cfg.target_wav).as_posix(), ducked,
                                   ranges, min(vol, 1.0), gap)
                    src, level = ducked, '1'
                except Exception as e:
                    logger.exception(f'[film] ducking the original voices failed, fixed volume used: {e}', exc_info=True)
            runffmpeg(['-y', '-i', os.path.basename(self.cfg.target_wav), '-i', Path(src).as_posix(),
                       '-filter_complex',
                       f"[1:a]volume={level}[o];"
                       "[0:a][o]amix=inputs=2:duration=first:dropout_transition=2:normalize=0,alimiter=limit=0.95:level=0",
                       '-ac', '2', '-c:a', 'pcm_s16le', os.path.basename(out)], cmd_dir=self.cfg.cache_folder)
            shutil.copy2(out, os.path.normpath(self.cfg.target_wav))
        except Exception as e:
            logger.exception(f'[film] mixing the original voices failed, skipped: {e}', exc_info=True)

    def _set_volume(self,input_file,output_file):
        runffmpeg([
            "-y",
            "-i",
            input_file,
            "-ar",
            "48000",
            "-ac",
            "2",
            "-c:a",
            "pcm_s16le",
            "-filter:a", 
            f"volume={self.cfg.backaudio_volume}",
        
            output_file
        ], force_cpu=True)
