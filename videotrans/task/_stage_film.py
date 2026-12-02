# -*- coding: utf-8 -*-
"""Film dubbing mode: per-speaker voices, voice samples, a cast file and a cast for the translation prompt."""
import hashlib
import json
import shutil
from pathlib import Path

from videotrans.configure.config import tr, logger, settings, ROOT_DIR
from videotrans.util.help_misc import vail_file


class FilmMixin:
    """Mixed into TransCreate. Everything is skipped unless cfg.film_mode is on."""

    def _apply_film_mode(self) -> None:
        """Film mode turns on what a film needs: keep music and effects, find speakers."""
        if not getattr(self.cfg, 'film_mode', False):
            return
        self.cfg.is_separate = True
        self.cfg.embed_bgm = True
        self.cfg.enable_diariz = True
        self.do_diarize = True
        # A dubbed line longer than the original pushes every later line back
        # and the dub drifts behind the picture; speeding it up keeps each line
        # on its own speaker.  (Vietnamese often runs longer than the source.)
        if not self.cfg.video_autorate:
            self.cfg.voice_autorate = True

    def _film_llm(self):
        """The LLM that shortens lines: the AI translation channel of the task,
        else the one chosen for LLM re-segmenting. None when neither can be asked."""
        from videotrans.translator import AI_TRANS_CHANNELS, LLM_CONCERT_DICT
        from videotrans.translator._runner import get_model_transobj
        kinds = []
        if self.cfg.translate_type in AI_TRANS_CHANNELS:
            kinds.append(int(self.cfg.translate_type))
        try:
            kinds.append(int(LLM_CONCERT_DICT[int(settings.get('llm_ai_type', 1))]['id']))
        except (IndexError, KeyError, TypeError, ValueError):
            pass
        for kind in kinds:
            try:
                ob = get_model_transobj(translate_type=kind, uuid=self.uuid)
            except Exception as e:
                logger.debug(f'[film] LLM channel {kind} not usable: {e}')
                continue
            if hasattr(ob, 'ask'):
                return ob
        return None

    def _film_shorten_long_lines(self) -> bool:
        """Ask the LLM for shorter wordings of the dubbed lines that are much longer
        than the speech; saves them in the target subtitles. True when any changed."""
        if (not getattr(self.cfg, 'film_mode', False) or not self.should_trans
                or not settings.get('film_shorten_lines', True) or self._exit()):
            return False
        try:
            ratio = max(1.05, float(settings.get('film_shorten_ratio', 1.25)))
        except (TypeError, ValueError):
            ratio = 1.25
        items = [it for it in (getattr(self, 'queue_tts', None) or []) if 'sub_index' in it]
        if not items:
            return False
        try:
            import soundfile as sf
            from videotrans.util import film_shorten as fs
            from videotrans.util.help_srt import get_subtitle_from_srt

            def length_ms(path):
                if not vail_file(path):
                    return 0
                with sf.SoundFile(str(path)) as f:
                    return len(f) * 1000.0 / f.samplerate

            lang = self.cfg.target_language_code or ''
            long_lines = fs.find_long_lines(items, [length_ms(it['filename']) for it in items], ratio, lang)
            logger.debug(f'[film] {len(long_lines)} dubbed lines longer than {ratio}x their speech')
            if not long_lines:
                return False
            llm = self._film_llm()
            if llm is None:
                logger.info('[film] no LLM channel to shorten long lines, they are only sped up')
                return False
            self.signal(text=tr('film_shortening', len(long_lines)))
            source_subs = get_subtitle_from_srt(self.cfg.source_sub)
            sources = {}
            for ln in long_lines:
                si = items[ln['index']]['sub_index']
                sources[ln['index']] = source_subs[si]['text'] if si < len(source_subs) else ''
            new = fs.shorten(llm.ask, long_lines, sources, lang, stop=self._exit)
            if not new:
                return False
            subs = get_subtitle_from_srt(self.cfg.target_sub)
            changed = 0
            for idx, text in new.items():
                si = items[idx]['sub_index']
                if si < len(subs):
                    logger.debug(f"[film] line {subs[si]['line']} shortened: {subs[si]['text']!r} -> {text!r}")
                    subs[si]['text'] = text
                    changed += 1
            if changed:
                self._save_srt_target(subs, self.cfg.target_sub)
                self.signal(text=Path(self.cfg.target_sub).read_text(encoding='utf-8', errors='ignore'),
                            type='replace_subtitle')
            return changed > 0
        except Exception as e:
            logger.exception(f'[film] shortening long lines failed, they are only sped up: {e}', exc_info=True)
            return False

    def _film_is_clone(self) -> bool:
        from videotrans import tts
        return str(self.cfg.voice_role).strip().lower() == 'clone' and self.cfg.tts_type in tts.SUPPORT_CLONE

    def _film_cast(self):
        """(speakers per source line, stats per speaker, voice per speaker) or None.

        Worked out once per task and saved as film_cast.json in the cache and
        output folders, so a rerun and the user see the same assignment.
        stats[spk] may hold 'sample'/'sample_text' (voice sample for cloning),
        'character'/'name' (character of the cast file).
        voices[spk] = {'voice', 'pitch'} and, for cloning, 'ref'/'ref_text'.
        """
        if not getattr(self.cfg, 'film_mode', False):
            return None
        if getattr(self, '_film_cache', None) is not None:
            return self._film_cache or None
        self._film_cache = ()
        spk_file = Path(self.cfg.cache_folder) / 'speaker.json'
        if not spk_file.exists():
            logger.warning('[film] no speaker.json, film mode uses one voice')
            self.signal(text=tr('film_no_speakers'))
            return None
        try:
            from videotrans.util import film_cast as fc
            from videotrans.util.help_srt import get_subtitle_from_srt
            speakers = [str(s) for s in json.loads(spk_file.read_text(encoding='utf-8'))]
            if len(set(speakers)) < 2:
                logger.debug('[film] only one speaker, nothing to assign')
                return None
            cast_file = Path(self.cfg.cache_folder) / 'film_cast.json'
            stats = {}
            if cast_file.exists():
                stats, _ = fc.load_cast(cast_file)
            _subs = []

            def lines():
                """(speakers, source subtitles) of the same length, read once when needed."""
                if not _subs:
                    _subs.append(get_subtitle_from_srt(self.cfg.source_sub))
                n = min(len(_subs[0]), len(speakers))
                return speakers[:n], _subs[0][:n]

            wav = self.cfg.vocal if vail_file(self.cfg.vocal) else self.cfg.source_wav
            if not stats:
                self.signal(text=tr('Analysing characters...'))
                stats = fc.analyse_speakers(wav, *lines())
            # F5: a clean voice sample of each speaker, for cloning voices and for the cast dialog
            if self.should_dubbing and not any('sample' in st for st in stats.values()):
                try:
                    for spk, s in fc.build_samples(wav, *lines(), Path(self.cfg.cache_folder) / 'film_samples').items():
                        if spk in stats:
                            stats[spk].update(s)
                except Exception as e:
                    logger.exception(f'[film] voice samples failed: {e}', exc_info=True)
            # F3: recognise characters of the cast file
            series_path = self._film_series_path()
            if series_path and not any('character' in st for st in stats.values()):
                self._film_match_series(series_path, *lines(), stats)
            fc.save_cast(cast_file, stats, {})
            voices = self._film_voices(stats, series_path) if self.should_dubbing else {}
            fc.save_cast(cast_file, stats, {k: {x: v[x] for x in ('voice', 'pitch') if x in v}
                                            for k, v in voices.items()})
            try:
                shutil.copy2(cast_file, Path(self.cfg.target_dir) / 'film_cast.json')
            except OSError:
                pass
            self._film_cache = (speakers, stats, voices)
            self.signal(text=tr('film_cast_summary', self._film_summary(stats, voices)))
            logger.debug(f'[film] cast={stats} voices={voices}')
            return self._film_cache
        except Exception as e:  # film extras must never stop the task
            logger.exception(f'[film] cast analysis failed: {e}', exc_info=True)
            return None

    # ------------------------------------------------------------------
    # Cast file of the series (F3)
    # ------------------------------------------------------------------
    def _film_series_path(self) -> str:
        p = str(getattr(self.cfg, 'film_cast_file', '') or '').strip()
        return p if p and Path(p).parent.is_dir() else ''

    def _film_embed_model(self) -> str:
        """Speaker embedding model file, downloaded with the built-in speaker detection."""
        from videotrans.configure.constants import BUILTINT_URL_HF
        from videotrans.util.help_down import down_file_from_hf
        down_file_from_hf(f'{ROOT_DIR}/models/onnx', BUILTINT_URL_HF, callback=self._process_callback)
        name = ('3dspeaker_speech_eres2net_large_sv_zh-cn_3dspeaker_16k.onnx'
                if self.cfg.detect_language.split('-')[0] == 'zh' else 'nemo_en_titanet_small.onnx')
        return f'{ROOT_DIR}/models/onnx/{name}'

    def _film_match_series(self, series_path, speakers, subs, stats) -> None:
        """Voice print of each speaker, compared with the cast file; new characters are added to it."""
        from videotrans.util import film_series as fs
        from videotrans.util.film_cast import speaker_segments
        from videotrans.configure._atomic_json import path_lock
        try:
            self.signal(text=tr('film_matching_characters'))
            model = self._film_embed_model()
            seg_file = Path(self.cfg.cache_folder) / 'film_segments.json'
            emb_file = Path(self.cfg.cache_folder) / 'film_embeddings.json'
            if not emb_file.exists():
                seg_file.write_text(json.dumps(speaker_segments(speakers, subs)), encoding='utf-8')
                from videotrans.process.prepare_audio import speaker_embeddings
                self._new_process(callback=speaker_embeddings, title=tr('film_matching_characters'),
                                  kwargs={'input_file': self.cfg.source_wav, 'segments_file': str(seg_file),
                                          'out_file': str(emb_file), 'model_file': model})
            embeddings = json.loads(emb_file.read_text(encoding='utf-8'))
            model_name = Path(model).stem
            try:
                threshold = float(settings.get('film_match_threshold', fs.DEFAULT_THRESHOLD))
            except (TypeError, ValueError):
                threshold = fs.DEFAULT_THRESHOLD
            with path_lock(series_path):
                data = fs.load(series_path)
                matches = fs.match(embeddings, data, model_name, threshold)
                found = fs.merge_episode(data, series_path, stats, embeddings, matches, model_name,
                                         name_fmt=tr('film_character_n'))
                fs.save(series_path, data)
            chars = fs.by_id(data)
            for spk, cid in found.items():
                stats[spk]['character'] = cid
                stats[spk]['name'] = chars[cid].get('name', cid)
            logger.debug(f'[film] cast file {series_path}: matched={matches} characters={found}')
        except Exception as e:
            logger.exception(f'[film] cast file matching failed: {e}', exc_info=True)

    def _film_voices(self, stats, series_path) -> dict:
        """Voice of each speaker: the cast file's choice, a voice sample when cloning, else picked by gender."""
        from videotrans import tts
        from videotrans.util import film_cast as fc
        from videotrans.util import film_series as fs
        voices = {}
        data = fs.load(series_path) if series_path else fs.empty()
        chars = fs.by_id(data)
        voice_list = self._film_voice_list()
        clone_ok = self.cfg.tts_type in tts.SUPPORT_CLONE
        for spk, st in stats.items():
            char = chars.get(st.get('character'))
            if char:
                st['name'] = char.get('name', st.get('name'))
                v = fs.voice_for(char, self.cfg.tts_type)
                if v and (v['voice'] in voice_list or (v['voice'] == 'clone' and clone_ok)):
                    if v['voice'] == 'clone':
                        ref = fs.sample_of(char, series_path) or (
                            (st['sample'], st.get('sample_text', '')) if st.get('sample') else None)
                        if not ref:
                            continue
                        v.update(ref=ref[0], ref_text=ref[1])
                    voices[spk] = v
        if str(self.cfg.voice_role).strip().lower() == 'clone':
            if not clone_ok:
                return voices
            # F5: every speaker speaks with a sample of their own voice
            for spk, st in stats.items():
                if spk in voices:
                    continue
                char = chars.get(st.get('character'))
                ref = (fs.sample_of(char, series_path) if char else None) or (
                    (st['sample'], st.get('sample_text', '')) if st.get('sample') and Path(st['sample']).exists() else None)
                if ref:
                    voices[spk] = {'voice': 'clone', 'pitch': self.cfg.pitch, 'ref': ref[0], 'ref_text': ref[1]}
            return voices
        rest = {s: st for s, st in stats.items() if s not in voices}
        if rest:
            auto = fc.assign_voices(rest, voice_list, self.cfg.voice_role, base_pitch=self.cfg.pitch,
                                    shift_pitch=self.cfg.tts_type in (tts.EDGE_TTS, tts.AZURE_TTS),
                                    taken=[v['voice'] for v in voices.values()])
            voices.update(auto)
            # Keep the automatic choice in the cast file, so later episodes use the same voice
            new = {stats[s]['character']: v for s, v in auto.items() if stats[s].get('character') in chars}
            if new and series_path:
                self._film_store_voices(series_path, new)
        return voices

    def _film_store_voices(self, series_path, new) -> None:
        from videotrans.util import film_series as fs
        from videotrans.configure._atomic_json import path_lock
        try:
            with path_lock(series_path):
                data = fs.load(series_path)
                for cid, v in new.items():
                    char = fs.by_id(data).get(cid)
                    if char and not fs.voice_for(char, self.cfg.tts_type):
                        fs.set_voice(char, self.cfg.tts_type, v['voice'], v.get('pitch', '+0Hz'))
                fs.save(series_path, data)
        except Exception as e:
            logger.warning(f'[film] cannot save voices to the cast file: {e}')

    # ------------------------------------------------------------------
    def _film_voice_list(self):
        try:
            from videotrans.util.help_role import role_menu
            return list(role_menu(self.cfg.tts_type, langcode=self.cfg.target_language_code) or [])
        except Exception as e:
            logger.warning(f'[film] cannot list voices: {e}')
            return []

    @staticmethod
    def _film_summary(stats, voices) -> str:
        names = {'male': tr('gender_male'), 'female': tr('gender_female')}
        parts = []
        for spk, st in sorted(stats.items(), key=lambda kv: -kv[1].get('lines', 0)):
            who = st.get('name') or spk
            s = f"{who} ({names.get(st.get('gender'), tr('gender_unknown'))}, {st.get('lines', 0)})"
            if spk in voices:
                v = voices[spk]
                s += f" → {v['voice']}" + ('' if v.get('pitch') in ('+0Hz', '0Hz', None) else f" {v['pitch']}")
            parts.append(s)
        return '; '.join(parts)

    def _film_translation_cast(self, source_list):
        """Character section for the LLM translation prompt, or None."""
        cast = self._film_cast()
        if not cast:
            return None
        from videotrans.util.film_cast import cast_prompt
        speakers, stats, _ = cast
        names = {spk: st['name'] for spk, st in stats.items() if st.get('name')}
        pairs = [(int(it['line']), speakers[i]) for i, it in enumerate(source_list) if i < len(speakers)]
        return {'srt': cast_prompt(stats, pairs, with_lines=True, names=names),
                'text': cast_prompt(stats, pairs, with_lines=False, names=names)}

    def _film_line_voice(self, index: int):
        """{'voice', 'pitch'[, 'ref', 'ref_text']} for the line at index, or None to use the task defaults."""
        cast = self._film_cast()
        if not cast:
            return None
        speakers, _, voices = cast
        if index < len(speakers) and speakers[index] in voices:
            v = dict(voices[speakers[index]])
            v['pitch'] = v.get('pitch') or self.cfg.pitch
            return v
        return None

    @staticmethod
    def _file_md5(path) -> str:
        try:
            return hashlib.md5(Path(path).read_bytes()).hexdigest()[:10]
        except OSError:
            return ''
