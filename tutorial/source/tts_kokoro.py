"""Speak a list of texts with Kokoro, an open-source neural voice that runs on this computer (nothing is sent online).

    python tts_kokoro.py MODEL_DIR VOICE SPEED JOBS.json      # JOBS: [{"text": ..., "out": "file.wav"}, ...]

Needs Python 3.10+ with kokoro-onnx and soundfile, and the two model files kokoro-v1.0.onnx and voices-v1.0.bin
(https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0) in MODEL_DIR.
"""
import json, sys
import soundfile as sf
from kokoro_onnx import Kokoro

model_dir, voice, speed, jobs = sys.argv[1], sys.argv[2], float(sys.argv[3]), json.load(open(sys.argv[4]))
k = Kokoro(f"{model_dir}/kokoro-v1.0.onnx", f"{model_dir}/voices-v1.0.bin")
lang = "en-gb" if voice.startswith("b") else "en-us"
for j in jobs:
    samples, rate = k.create(j["text"], voice=voice, speed=speed, lang=lang)
    sf.write(j["out"], samples, rate, subtype="PCM_16")
    print(j["out"], round(len(samples) / rate, 1), flush=True)
