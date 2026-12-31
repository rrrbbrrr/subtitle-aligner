"""Offline Silero VAD 6.2 inference on consecutive 32 ms frames."""
from functools import lru_cache
from importlib.metadata import distribution
from pathlib import Path
import subprocess
import sys

import numpy as np
import onnxruntime as ort


RATE = 16000
FRAME = 512
MODEL = "silero_vad/data/silero_vad.onnx"


class NoSpeech(ValueError):
    pass


@lru_cache(maxsize=1)
def session():
    if hasattr(sys, "_MEIPASS"):
        path = Path(sys._MEIPASS) / MODEL
    else:
        path = distribution("silero-vad").locate_file(MODEL)
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = opts.inter_op_num_threads = 1
    return ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])


def probabilities(audio_path):
    model = session()
    # State and context belong to this recording only.
    state = np.zeros((2, 1, 128), dtype=np.float32)
    samples = np.zeros((1, 64 + FRAME), dtype=np.float32)
    rate = np.array(RATE, dtype=np.int64)
    command = ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", audio_path,
               "-map", "0:a:0", "-ac", "1", "-ar", str(RATE), "-f", "f32le", "-"]
    with subprocess.Popen(command, stdout=subprocess.PIPE) as proc:
        while data := proc.stdout.read(FRAME * 4):
            frame = np.frombuffer(data, dtype="<f4")
            samples[:, :64] = samples[:, -64:]
            samples[:, 64:] = 0
            samples[0, 64:64 + len(frame)] = frame
            score, state = model.run(None, {"input": samples, "state": state, "sr": rate})
            yield score.item(), len(frame)
        if proc.wait():
            raise RuntimeError("無法解碼音訊以偵測人聲")


def detect_pauses(audio_path):
    """Ignore isolated clicks and allow lower confidence within speech."""
    position = 0
    start = None
    last = 0
    pauses = []
    for score, size in probabilities(audio_path):
        if score >= (0.5 if start is None else 0.35):
            if start is None:
                start = position
        elif start is not None:
            if position - start >= 3 * FRAME:
                pauses.append((last / RATE, start / RATE))
                last = position
            start = None
        position += size
    if start is not None and position - start >= 3 * FRAME:
        pauses.append((last / RATE, start / RATE))
        last = position
    if not last:
        raise NoSpeech("未偵測到說話聲，請確認音檔是否包含清楚的人聲。")
    pauses.append((last / RATE, position / RATE))
    return pauses
