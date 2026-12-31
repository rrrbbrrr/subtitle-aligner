from pathlib import Path
import subprocess
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.silence import trim_edges
from desktop.backend.main import app as desktop
from web.backend.main import app as web
from web.backend.schemas import AsrCapabilitiesResponse


class SilenceTests(unittest.TestCase):
    def test_pause_at_boundary_and_recording_edges(self):
        cues = [SimpleNamespace(begin=0, end=3), SimpleNamespace(begin=3, end=8)]
        trim_edges(cues, [(0, 1), (2, 5), (7, 8)])
        self.assertEqual([(c.begin, c.end) for c in cues], [(1, 2), (5, 7)])

    def test_protect_short_internal_and_fully_silent_cues(self):
        for pause in [(0, 0.49), (2.5, 3), (1, 2), (0, 3), (0, 2.99)]:
            with self.subTest(pause=pause):
                cue = SimpleNamespace(begin=0, end=3)
                trim_edges([cue], [pause])
                self.assertEqual((cue.begin, cue.end), (0, 3))

    def test_previous_voice_tail_at_next_cue_start(self):
        for delay in (0.08, 0.232):
            cue = SimpleNamespace(begin=79.6, end=89.48)
            trim_edges([cue], [(79.6 + delay, 86.624)])
            self.assertEqual(float(cue.begin), 86.624)
        cue = SimpleNamespace(begin=1, end=5)
        trim_edges([cue], [(1.4, 4)])
        self.assertEqual(cue.begin, 1)

    def test_mandarin_upload_and_local_path(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            lines = ["大家好", "歡迎收看"]
            script = folder / "script.txt"
            script.write_text("\n".join(lines), encoding="utf-8")
            audio = folder / "sample.wav"
            for i, line in enumerate(lines):
                subprocess.run(["espeak", "-v", "zh", "-w", f"{i}.wav", line],
                               cwd=folder, check=True)
            subprocess.run([
                "ffmpeg", "-loglevel", "error", "-i", "0.wav", "-i", "1.wav",
                "-filter_complex", "[0:a]apad=pad_dur=2[a];[a][1:a]concat=n=2:v=0:a=1",
                audio.name,
            ], cwd=folder, check=True)
            local = TestClient(desktop).post("/align", data={
                "audio_path": str(audio), "txt_path": str(script), "language": "cmn",
            })
            with patch("web.backend.main.get_asr_capabilities", return_value=AsrCapabilitiesResponse(any_ready=False, engines=[])):
                online = TestClient(web).post("/api/align", files={
                    "audio_file": (audio.name, audio.read_bytes()),
                    "txt_file": (script.name, script.read_bytes()),
                })
            self.assertEqual(local.status_code, 200, local.text)
            self.assertEqual(online.status_code, 200, online.text)
            self.assertEqual(local.json()["status"], online.json()["status"])
            self.assertEqual(local.json()["aligned_srt"], online.json()["aligned_srt"])
            self.assertEqual(online.json()["method"], "aeneas_vad_fallback")
            cues = [s.splitlines() for s in local.json()["aligned_srt"].strip().split("\n\n")]
            self.assertEqual([c[2] for c in cues], lines)
            end = cues[0][1].split(" --> ")[1]
            begin = cues[1][1].split(" --> ")[0]
            self.assertLess(end, "00:00:01,500")
            self.assertGreater(begin, "00:00:02,500")
