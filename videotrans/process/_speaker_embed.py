# -*- coding: utf-8 -*-
"""Voice print of each speaker (runs in the worker process pool).

Used by film dubbing to recognise characters again in later episodes
(videotrans/util/film_series.py).  Uses the speaker embedding model that the
built-in speaker detection already downloads.
"""
import json
from pathlib import Path


def speaker_embeddings(*, input_file, segments_file, out_file, model_file, max_seconds=30.0, **kw):
    """segments_file: {speaker: [[start_ms, end_ms], ...]}; writes {speaker: [floats]} to out_file."""
    try:
        import numpy as np
        import sherpa_onnx
        import soundfile as sf

        segs = json.loads(Path(segments_file).read_text(encoding='utf-8'))
        cfg = sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=model_file, num_threads=2)
        if not cfg.validate():
            return False, f'bad speaker embedding model: {model_file}'
        extractor = sherpa_onnx.SpeakerEmbeddingExtractor(cfg)
        out = {}
        with sf.SoundFile(str(input_file)) as f:
            sr = f.samplerate
            for spk, items in segs.items():
                items = sorted(items, key=lambda v: v[1] - v[0], reverse=True)
                vecs, total = [], 0.0
                for a, b in items:
                    if total >= max_seconds:
                        break
                    if b - a < 1000:
                        continue
                    f.seek(max(0, min(int(a * sr / 1000), len(f))))
                    x = f.read(int((b - a) * sr / 1000), dtype='float32', always_2d=True).mean(axis=1)
                    if len(x) < sr:
                        continue
                    stream = extractor.create_stream()
                    stream.accept_waveform(sample_rate=sr, waveform=x)
                    stream.input_finished()
                    if not extractor.is_ready(stream):
                        continue
                    v = np.asarray(extractor.compute(stream), dtype=np.float32)
                    n = float(np.linalg.norm(v))
                    if n > 0:
                        vecs.append(v / n)
                        total += (b - a) / 1000.0
                if vecs:
                    m = np.mean(vecs, axis=0)
                    out[spk] = [float(t) for t in m / (np.linalg.norm(m) or 1.0)]
        Path(out_file).write_text(json.dumps(out), encoding='utf-8')
        return True, None
    except Exception as e:
        import traceback
        return False, f'{e}\n{traceback.format_exc()}'
