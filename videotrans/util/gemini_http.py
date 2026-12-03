# -*- coding: utf-8 -*-
"""HTTP options for the google-genai client: a timeout, and the proxy when there is one.

Without a timeout a request that gets no answer waits for ever: Gemini TTS stopped at one
subtitle line for 10+ minutes ("hangs") until the app was closed. With it the request fails,
is retried (tenacity) and is reported, and the next lines go on.
"""
from typing import Optional

TTS_TIMEOUT_S = 120          # one subtitle line
TRANSLATE_TIMEOUT_S = 300    # one batch of subtitles (the model may think first)
RECOGN_TIMEOUT_S = 600       # an uploaded audio file


def http_options(proxy: Optional[str], timeout_s: float):
    from google.genai import types
    kw = {'timeout': int(timeout_s * 1000)}  # milliseconds
    if proxy:
        kw['client_args'] = {'proxy': proxy}
        kw['async_client_args'] = {'proxy': proxy}
    return types.HttpOptions(**kw)
