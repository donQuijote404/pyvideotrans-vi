# -*- coding: utf-8 -*-
"""Film dubbing mode: per-speaker voices and a cast for the translation prompt."""
import json
import shutil
from pathlib import Path

from videotrans.configure.config import tr, logger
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

    def _film_cast(self):
        """(speakers per source line, stats per speaker, voice per speaker) or None.

        Worked out once per task and saved as film_cast.json in the cache and
        output folders, so a rerun and the user see the same assignment.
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
            stats, voices = ({}, {})
            if cast_file.exists():
                stats, voices = fc.load_cast(cast_file)
            if not stats:
                self.signal(text=tr('Analysing characters...'))
                subs = get_subtitle_from_srt(self.cfg.source_sub)
                n = min(len(subs), len(speakers))
                wav = self.cfg.vocal if vail_file(self.cfg.vocal) else self.cfg.source_wav
                stats = fc.analyse_speakers(wav, speakers[:n], subs[:n])
            if self.should_dubbing and not voices and str(self.cfg.voice_role).strip().lower() != 'clone':
                from videotrans import tts
                voices = fc.assign_voices(stats, self._film_voice_list(), self.cfg.voice_role,
                                          base_pitch=self.cfg.pitch,
                                          shift_pitch=self.cfg.tts_type in (tts.EDGE_TTS, tts.AZURE_TTS))
            fc.save_cast(cast_file, stats, voices)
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
            s = f"{spk} ({names.get(st.get('gender'), tr('gender_unknown'))}, {st.get('lines', 0)})"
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
        pairs = [(int(it['line']), speakers[i]) for i, it in enumerate(source_list) if i < len(speakers)]
        return {'srt': cast_prompt(stats, pairs, with_lines=True),
                'text': cast_prompt(stats, pairs, with_lines=False)}

    def _film_line_voice(self, index: int):
        """(voice, pitch) for the line at index, or None to use the task defaults."""
        cast = self._film_cast()
        if not cast:
            return None
        speakers, _, voices = cast
        if index < len(speakers) and speakers[index] in voices:
            v = voices[speakers[index]]
            return v['voice'], v.get('pitch') or self.cfg.pitch
        return None
