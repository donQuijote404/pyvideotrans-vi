import platform
import time
import tempfile
from pathlib import Path

from videotrans import tts
from videotrans.configure.config import tr, app_cfg
from videotrans.configure import constants
from videotrans.configure.constants import LISTEN_TEXT
from videotrans.util.gpus import exists_hard
from videotrans.util.help_misc import open_url, show_error


class WinActionBaseMiscMixin:

    def check_voice_autorate(self, state):
        if state:
            self.main.remove_silent_mid.setVisible(False)
            self.main.align_sub_audio.setVisible(False)
        elif not self.main.video_autorate.isChecked():
            self.main.remove_silent_mid.setVisible(True)
            self.main.align_sub_audio.setVisible(True)

    def check_film_mode(self, state):
        # Film dubbing needs the background kept and the speakers told apart
        if state:
            self.main.is_separate.setChecked(True)
            self.main.enable_diariz.setChecked(True)
            # the task turns this on anyway (dubbed lines are fitted to the speech)
            if not self.main.video_autorate.isChecked():
                self.main.voice_autorate.setChecked(True)
        self.film_orig_enable(state)

    def film_orig_enable(self, state):
        for w in (self.main.film_orig_label, self.main.film_orig_slider, self.main.film_orig_value):
            w.setEnabled(bool(state))

    def film_orig_changed(self, value):
        self.main.film_orig_value.setText(f'{value}%')
        # keyboard and clicks on the groove change the value without a drag
        if not self.main.film_orig_slider.isSliderDown():
            self.film_orig_save()

    def film_orig_save(self):
        from videotrans.configure.config import settings
        vol = round(self.main.film_orig_slider.value() / 100, 2)
        if settings.get('film_original_volume') != vol:
            settings.save({'film_original_volume': vol})

    def open_film_cast(self):
        """Cast dialog: characters of the film/series, their names and voices."""
        from videotrans import tts
        from videotrans.component.film_cast_dialog import FilmCastDialog
        tts_type = self.main.tts_type.currentIndex()
        voices = [self.main.voice_role.itemText(i) for i in range(self.main.voice_role.count())]
        FilmCastDialog(self.main, tts_type=tts_type, voices=voices, clone_ok=tts_type in tts.SUPPORT_CLONE).exec()

    def check_video_autorate(self, state):
        if state:
            self.main.remove_silent_mid.setVisible(False)
            self.main.align_sub_audio.setVisible(False)
        elif not self.main.voice_autorate.isChecked():
            self.main.remove_silent_mid.setVisible(True)
            self.main.align_sub_audio.setVisible(True)

    def listen_voice_fun(self):
        from videotrans import translator
        from videotrans.util.ListenVoice import ListenVoice
        lang = translator.get_code(show_text=self.main.target_language.currentText())
        if not lang:
            return show_error(
                tr("Please select the target language first"))
        
        text = LISTEN_TEXT.get(lang.split('-')[0])
        if not text:
            return show_error(tr("The voice is not support listen")+f' {lang=}')
        role = self.main.voice_role.currentText()
        if not role or role == 'No':
            return show_error(tr('mustberole'))

        voice_dir = tempfile.gettempdir() + '/pyvideotrans'
        if not Path(voice_dir).exists():
            Path(voice_dir).mkdir(parents=True, exist_ok=True)
        rate = int(self.main.voice_rate.value())
        if rate >= 0:
            rate = f"+{rate}%"
        else:
            rate = f"{rate}%"

        volume = int(self.main.volume_rate.value())
        volume = f'+{volume}%' if volume >= 0 else f'{volume}%'
        pitch = int(self.main.pitch_rate.value())
        pitch = f'+{pitch}Hz' if pitch >= 0 else f'{volume}Hz'
        tts_type=self.main.tts_type.currentIndex()
        voice_file = f"{voice_dir}/{tts_type}-{time.time()}.wav"
        obj = {
            "text": text,
            "rate": rate,
            "role": role,
            "filename": voice_file,
            "tts_type": tts_type,
            "language": lang,
            "volume": volume,
            "pitch": pitch,
        }
        if role == 'clone':
            show_error(
                tr("The original sound clone cannot be auditioned"))
            return
        raw_text = self.main.listen_btn.text()
        def feed(d):
            self.main.listen_btn.setDisabled(False)
            self.main.listen_btn.setText(raw_text)
            if d != "ok":
                show_error(d)

        self.main.listen_btn.setDisabled(True)
        self.main.listen_btn.setText('load...')
        model_name=None
        if obj['tts_type']==tts.AUDIOCPP_TTS:
            model_name=self.main.tts_model.currentText()
        wk = ListenVoice(parent=self.main, queue_tts=[obj], language=lang, tts_type=obj['tts_type'],model_name=model_name)
        wk.uito.connect(feed)
        wk.start()

    def show_listen_btn(self, role):
        voice_role = self.main.voice_role.currentText()
        from videotrans import tts
        _tip = tts.clone_tips(voice_role)
        if _tip:
            self.main.show_tips.setText(_tip)
        if role == 'No' or voice_role == 'clone':
            self.main.listen_btn.hide()
            return
        if self.main.app_mode in ['biaozhun']:
            self.main.listen_btn.show()
            self.main.listen_btn.setDisabled(False)

    def check_name(self):
        if self.main.app_mode != 'tiqu':
            for it in self.queue_mp4:
                if Path(it).suffix.lower() in constants.AUDIO_EXITS:
                    self.main.app_mode = 'tiqu'
                    break
        return True

    @staticmethod
    def open_url(title):
        open_url(title)
