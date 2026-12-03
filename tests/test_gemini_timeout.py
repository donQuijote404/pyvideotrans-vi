"""Gemini requests have a timeout (a TTS request without an answer hung the dubbing for 10+ minutes)."""
import pytest


def test_http_options_have_a_timeout_and_the_proxy():
    pytest.importorskip('google.genai')
    from videotrans.util import gemini_http
    o = gemini_http.http_options(None, 120)
    assert o.timeout == 120000 and not o.client_args
    o = gemini_http.http_options('http://127.0.0.1:7890', 5)
    assert o.timeout == 5000 and o.client_args == {'proxy': 'http://127.0.0.1:7890'}


def test_gemini_tts_client_gets_the_timeout(monkeypatch, tmp_path):
    pytest.importorskip('google.genai')
    import sys
    if type(sys.modules.get('tenacity')).__name__ == 'MagicMock':
        pytest.skip('tenacity is mocked')
    from videotrans.tts import _geminitts
    from videotrans.util import gemini_http
    seen = {}

    class Client:
        def __init__(self, api_key=None, http_options=None):
            seen['opts'] = http_options
            raise RuntimeError('stop here')

    monkeypatch.setattr(_geminitts.genai, 'Client', Client)
    tts = _geminitts.GEMINITTS.__new__(_geminitts.GEMINITTS)
    tts.proxy_str = None
    with pytest.raises(RuntimeError):
        tts.generate_tts_segment('xin chào', 'Kore', 'gemini-tts', str(tmp_path / 'a.wav'))
    assert seen['opts'].timeout == gemini_http.TTS_TIMEOUT_S * 1000
