from io import BytesIO
from unittest import TestCase
from unittest.mock import patch
import wave

from fastapi.testclient import TestClient

from core.vad import detect_pauses, FRAME, RATE
from desktop.backend.main import app as desktop
from web.backend.main import app as web


class SpeechTests(TestCase):
    def test_ignore_short_noise_between_voices(self):
        scores = [0.8] * 10 + [0.1] * 12 + [0.9] + [0.1] * 12 + [0.7] * 6
        with patch("core.vad.probabilities", return_value=[(s, FRAME) for s in scores]):
            gaps = detect_pauses("unused")
        self.assertIn((10 * FRAME / RATE, 35 * FRAME / RATE), gaps)

    def test_no_speech_does_not_invent_subtitles(self):
        audio = BytesIO()
        with wave.open(audio, "wb") as stream:
            stream.setparams((1, 2, RATE, 0, "NONE", "NONE"))
            stream.writeframes(bytes(RATE * 2))
        for app, route in [(desktop, "/align"), (web, "/api/align")]:
            response = TestClient(app).post(route, files={
                "audio_file": ("silent.wav", audio.getvalue()),
                "txt_file": ("script.txt", "大家好".encode()),
            })
            self.assertEqual(response.status_code, 422)
            self.assertIn("未偵測到說話聲", response.json()["detail"])
