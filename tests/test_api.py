import subprocess
import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from desktop.backend.main import app as desktop
from web.backend.main import app as web


class AlignmentTests(unittest.TestCase):
    def test_routes(self):
        client = TestClient(web)
        self.assertEqual(client.get("/api/health").json()["status"], "ok")
        self.assertEqual(client.post("/api/align", data={"audio_path": "file"}).status_code, 422)
        self.assertEqual(TestClient(desktop).post("/align").status_code, 400)

    def test_synthetic_speech(self):
        lines = ["Good morning.", "The sky is blue.", "Have a nice day."]
        with tempfile.TemporaryDirectory() as tmp:
            audio = Path(tmp) / "sample.wav"
            script = Path(tmp) / "sample.txt"
            script.write_text("\n".join(lines), encoding="utf-8")
            subprocess.run(["espeak", "-v", "en", "-w", str(audio), "-f", str(script)], check=True)
            files = {"audio_file": (audio.name, audio.read_bytes()),
                     "txt_file": (script.name, script.read_bytes())}
            data = {"language": "eng"}
            local = TestClient(desktop)
            responses = [
                TestClient(web).post("/api/align", files=files, data=data),
                local.post("/align", files=files, data=data),
                local.post("/align", data=dict(data, audio_path=str(audio), txt_path=str(script))),
            ]
            for response in responses:
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["status"], "success")
                self.assertEqual(response.json()["aligned_srt"], responses[0].json()["aligned_srt"])
            srt = responses[0].json()["aligned_srt"]
            cues = [cue.splitlines() for cue in srt.strip().split("\n\n")]
            self.assertEqual([cue[2] for cue in cues], lines)
            previous = "00:00:00,000"
            for i, (number, times, _) in enumerate(cues, 1):
                self.assertEqual(int(number), i)
                start, end = times.split(" --> ")
                self.assertGreaterEqual(start, previous)
                self.assertGreater(end, start)
                previous = end
            output = Path(tmp) / "saved.srt"
            result = local.post("/save", json={"absolute_path": str(output), "srt_content": srt})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(output.read_text(encoding="utf-8-sig"), srt)
