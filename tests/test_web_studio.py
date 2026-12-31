import io
import json
import os
import subprocess
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from web.backend.asr import (
    AsrUnavailableError,
    BuiltinEngineManager,
    _get_default_engine_bin,
    _get_default_model_path,
    builtin_engine,
)
from web.backend.main import app, cues_to_srt, parse_srt_to_cues
from web.backend.schemas import TranscriptSegment


class WebStudioTests(unittest.TestCase):
    def setUp(self):
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.prev_data_dir = os.environ.get("RSUBTITLE_DATA_DIR")
        os.environ["RSUBTITLE_DATA_DIR"] = self.tmp_dir.name
        self.client = TestClient(app)

    def tearDown(self):
        if self.prev_data_dir is None:
            os.environ.pop("RSUBTITLE_DATA_DIR", None)
        else:
            os.environ["RSUBTITLE_DATA_DIR"] = self.prev_data_dir
        self.tmp_dir.cleanup()

    def test_asr_capabilities_honest_reporting(self):
        res = self.client.get("/api/asr/capabilities")
        self.assertEqual(res.status_code, 200)
        payload = res.json()
        self.assertIn("any_ready", payload)
        engine_ids = {item["id"] for item in payload["engines"]}
        self.assertEqual(
            engine_ids,
            {"builtin-breeze", "breeze-asr", "faster-whisper", "mlx-whisper", "external-api"},
        )
        self.assertEqual(payload["engines"][0]["id"], "builtin-breeze")

    def test_transcribe_missing_weights_returns_503(self):
        audio = Path(self.tmp_dir.name) / "sample.wav"
        subprocess.run(["espeak", "-v", "en", "-w", str(audio), "Hello world"], check=True)
        with patch("web.backend.asr._has_module", return_value=False), patch.dict(
            os.environ,
            {"ASR_API_URL": "", "RSUBTITLE_ENGINE_BIN": "", "RSUBTITLE_MODEL_PATH": ""},
        ):
            res = self.client.post(
                "/api/transcribe",
                files={"audio_file": (audio.name, audio.read_bytes())},
                data={"language": "cmn", "engine": "auto"},
            )
        self.assertEqual(res.status_code, 503)
        self.assertIn("尚未安裝", res.json()["detail"])

    def test_transcribe_persists_record_and_align_previews_cues(self):
        lines = ["Good morning.", "Have a nice day."]
        audio = Path(self.tmp_dir.name) / "interview.wav"
        script = Path(self.tmp_dir.name) / "script.txt"
        script.write_text("\n".join(lines), encoding="utf-8")
        subprocess.run(["espeak", "-v", "en", "-w", str(audio), "-f", str(script)], check=True)

        fake_segments = [
            TranscriptSegment(start_ms=0, end_ms=900, text="Good morning."),
            TranscriptSegment(start_ms=950, end_ms=2100, text="Have a nice day."),
        ]
        with patch(
            "web.backend.main.transcribe_audio",
            return_value=("faster-whisper", "medium", fake_segments, []),
        ):
            tr_res = self.client.post(
                "/api/transcribe",
                files={"audio_file": (audio.name, audio.read_bytes())},
                data={"language": "eng", "engine": "auto"},
            )
        self.assertEqual(tr_res.status_code, 200, tr_res.text)
        record = tr_res.json()["record"]
        record_id = record["id"]

        # 確認轉錄完成後立即出現在紀錄列表（側欄資料來源）
        list_res = self.client.get("/api/records")
        self.assertEqual(list_res.status_code, 200)
        ids = [item["id"] for item in list_res.json()]
        self.assertIn(record_id, ids)

        # 測試直接傳入校訂文字進行強制對齊，不自動覆寫紀錄
        edited_lines = ["Good morning!", "Have a nice day!"]
        align_res = self.client.post(
            "/api/align",
            files={"audio_file": (audio.name, audio.read_bytes())},
            data={
                "transcript_text": "\n".join(edited_lines),
                "language": "eng",
                "record_id": record_id,
            },
        )
        self.assertEqual(align_res.status_code, 200, align_res.text)
        aligned_srt = align_res.json()["aligned_srt"]
        cues = parse_srt_to_cues(aligned_srt)
        self.assertEqual([cue.text for cue in cues], edited_lines)
        self.assertEqual(self.client.get(f"/api/records/{record_id}").json()["cues"], record["cues"])

        # 測試手動微調時間碼並寫回紀錄、刪除紀錄
        cues[0].start_ms += 100
        cues[0].end_ms += 150
        updated_srt = cues_to_srt(cues)
        patch_res = self.client.patch(
            f"/api/records/{record_id}",
            json={"cues": [c.model_dump() for c in cues], "aligned_srt": updated_srt},
        )
        self.assertEqual(patch_res.status_code, 200)
        self.assertEqual(patch_res.json()["cues"][0]["start_ms"], cues[0].start_ms)

        del_res = self.client.delete(f"/api/records/{record_id}")
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(self.client.get(f"/api/records/{record_id}").status_code, 404)

    def test_frontend_dist_served(self):
        res = self.client.get("/")
        self.assertEqual(res.status_code, 200)
        self.assertIn("text/html", res.headers.get("content-type", ""))

    def test_external_api_readiness_and_language_mapping(self):
        captured = []
        ready_state = {"status": 503}

        class FakeResponse:
            def __init__(self, status: int, body: bytes):
                self.status = status
                self._body = body

            def read(self) -> bytes:
                return self._body

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        def fake_urlopen(req, timeout=0):
            url = req.full_url
            if url.endswith("/ready"):
                if ready_state["status"] != 200:
                    raise urllib.error.HTTPError(
                        url, ready_state["status"], "Not Ready", {}, io.BytesIO(b"")
                    )
                return FakeResponse(200, json.dumps({"ready": True}).encode("utf-8"))
            if url.endswith("/v1/audio/transcriptions"):
                captured.append(req.data)
                payload = {
                    "text": "測試合成語音",
                    "segments": [{"start": 0.0, "end": 1.0, "text": "測試合成語音"}],
                }
                return FakeResponse(200, json.dumps(payload).encode("utf-8"))
            raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO(b""))

        # 1. 無效端點不應視為就緒，且不得暴露端點 URL
        with patch("web.backend.asr._has_module", return_value=False), patch.dict(
            os.environ,
            {"ASR_API_URL": "not-a-valid-url", "RSUBTITLE_ENGINE_BIN": "", "RSUBTITLE_MODEL_PATH": ""},
        ):
            bad_res = self.client.get("/api/asr/capabilities")
            self.assertEqual(bad_res.status_code, 200)
            bad_payload = bad_res.json()
            self.assertFalse(bad_payload["any_ready"])
            ext = next(e for e in bad_payload["engines"] if e["id"] == "external-api")
            self.assertFalse(ext["available"])
            self.assertFalse(ext["weights_ready"])
            self.assertNotIn("not-a-valid-url", ext["detail"])

        api_url = "http://127.0.0.1:7862/v1/audio/transcriptions"
        env = {
            "ASR_API_URL": api_url,
            "ASR_API_MODEL": "breeze-asr-25",
            "RSUBTITLE_ENGINE_BIN": "",
            "RSUBTITLE_MODEL_PATH": "",
        }
        with patch("web.backend.asr._has_module", return_value=False), patch(
            "web.backend.asr.urllib.request.urlopen", side_effect=fake_urlopen
        ), patch.dict(os.environ, env):
            # 2. /ready 回傳 503 時不可視為就緒
            not_ready_res = self.client.get("/api/asr/capabilities")
            self.assertFalse(not_ready_res.json()["any_ready"])
            ext = next(e for e in not_ready_res.json()["engines"] if e["id"] == "external-api")
            self.assertFalse(ext["weights_ready"])
            self.assertNotIn(api_url, ext["detail"])

            # 3. /ready 回傳 200 時視為就緒，並準確顯示本機 Vibe / Breeze
            ready_state["status"] = 200
            ready_res = self.client.get("/api/asr/capabilities")
            self.assertTrue(ready_res.json()["any_ready"])
            ext = next(e for e in ready_res.json()["engines"] if e["id"] == "external-api")
            self.assertTrue(ext["available"])
            self.assertTrue(ext["weights_ready"])
            self.assertEqual(ext["name"], "本機 Vibe / Breeze ASR 服務")
            self.assertEqual(ext["recommended_model"], "breeze-asr-25")
            self.assertNotIn(api_url, ext["detail"])

            # 4. cmn 必須對應為 zh、eng 必須對應為 en 送往 external-api
            audio = Path(self.tmp_dir.name) / "synth.wav"
            subprocess.run(["espeak", "-v", "en", "-w", str(audio), "Hello"], check=True)
            tr_cmn = self.client.post(
                "/api/transcribe",
                files={"audio_file": (audio.name, audio.read_bytes())},
                data={"language": "cmn", "engine": "external-api"},
            )
            self.assertEqual(tr_cmn.status_code, 200, tr_cmn.text)
            self.assertIn(b'name="language"\r\n\r\nzh\r\n', captured[0])
            self.assertNotIn(b'name="language"\r\n\r\ncmn\r\n', captured[0])
            self.assertIn(b'name="response_format"\r\n\r\nverbose_json\r\n', captured[0])
            self.assertEqual(tr_cmn.json()["record"]["cues"][0]["text"], "測試合成語音")

            tr_eng = self.client.post(
                "/api/transcribe",
                files={"audio_file": (audio.name, audio.read_bytes())},
                data={"language": "eng", "engine": "external-api"},
            )
            self.assertEqual(tr_eng.status_code, 200, tr_eng.text)
            self.assertIn(b'name="language"\r\n\r\nen\r\n', captured[1])

    def test_records_api_blocked_in_public_or_proxied_mode(self):
        # 模擬 HF Space 環境
        with patch.dict(os.environ, {"SPACE_ID": "user/rsubtitle-space"}):
            self.assertEqual(self.client.get("/api/records").status_code, 403)
            self.assertEqual(
                self.client.post(
                    "/api/records",
                    json={
                        "id": "x1",
                        "title": "t",
                        "audio_filename": "a.wav",
                        "language": "cmn",
                        "engine": "aeneas",
                        "model": "aeneas",
                        "created_at": "2026-01-01T00:00:00Z",
                        "updated_at": "2026-01-01T00:00:00Z",
                    },
                ).status_code,
                403,
            )
            self.assertEqual(self.client.get("/api/records/x1").status_code, 403)
            self.assertEqual(self.client.patch("/api/records/x1", json={"title": "new"}).status_code, 403)
            self.assertEqual(self.client.delete("/api/records/x1").status_code, 403)

            # 公開模式下 /api/transcribe 不應寫入共用磁碟紀錄
            audio = Path(self.tmp_dir.name) / "public.wav"
            subprocess.run(["espeak", "-v", "en", "-w", str(audio), "Hello"], check=True)
            fake_segments = [TranscriptSegment(start_ms=0, end_ms=800, text="Hello")]
            with patch(
                "web.backend.main.transcribe_audio",
                return_value=("faster-whisper", "medium", fake_segments, []),
            ):
                tr_res = self.client.post(
                    "/api/transcribe",
                    files={"audio_file": (audio.name, audio.read_bytes())},
                    data={"language": "eng", "engine": "auto"},
                )
            self.assertEqual(tr_res.status_code, 200)
            self.assertTrue(tr_res.json()["record"]["id"].startswith("ephemeral-"))
            self.assertEqual(list(Path(self.tmp_dir.name).glob("*.json")), [])

        # 模擬反向代理標頭（非本機直連）
        proxied_res = self.client.get("/api/records", headers={"X-Forwarded-For": "203.0.113.10"})
        self.assertEqual(proxied_res.status_code, 403)

        # 模擬非本機 Host 標頭
        remote_host_res = self.client.get("/api/records", headers={"Host": "example.hf.space"})
        self.assertEqual(remote_host_res.status_code, 403)

    def test_builtin_engine_capabilities_without_external_api(self):
        # 預設路徑必須指向 rSubtitle 自有位置，不得依賴 /Applications/vibe.app
        default_bin = str(_get_default_engine_bin())
        default_model = str(_get_default_model_path())
        self.assertIn("rSubtitle", default_bin)
        self.assertIn("rSubtitle", default_model)
        self.assertNotIn("vibe.app", default_bin)

        fake_bin = Path(self.tmp_dir.name) / "vibe-server"
        fake_bin.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake_bin.chmod(0o755)
        fake_model = Path(self.tmp_dir.name) / "breeze-asr-q5_k.bin"
        fake_model.write_bytes(b"ggml-fake-weights")

        # 僅有執行檔、缺少模型權重時，weights_ready 必須為 False
        with patch("web.backend.asr._has_module", return_value=False), patch.dict(
            os.environ,
            {
                "ASR_API_URL": "",
                "RSUBTITLE_ENGINE_BIN": str(fake_bin),
                "RSUBTITLE_MODEL_PATH": "",
            },
        ):
            res_missing = self.client.get("/api/asr/capabilities")
            self.assertEqual(res_missing.status_code, 200)
            payload_missing = res_missing.json()
            self.assertFalse(payload_missing["any_ready"])
            builtin_missing = payload_missing["engines"][0]
            self.assertEqual(builtin_missing["id"], "builtin-breeze")
            self.assertTrue(builtin_missing["available"])
            self.assertFalse(builtin_missing["weights_ready"])

        # 無外部 API 時，只要有獨立執行檔與 Breeze 權重，capability 即為就緒且排第一
        with patch("web.backend.asr._has_module", return_value=False), patch.dict(
            os.environ,
            {
                "ASR_API_URL": "",
                "RSUBTITLE_ENGINE_BIN": str(fake_bin),
                "RSUBTITLE_MODEL_PATH": str(fake_model),
            },
        ):
            res_ready = self.client.get("/api/asr/capabilities")
            self.assertEqual(res_ready.status_code, 200)
            payload_ready = res_ready.json()
            self.assertTrue(payload_ready["any_ready"])
            builtin = payload_ready["engines"][0]
            self.assertEqual(builtin["id"], "builtin-breeze")
            self.assertTrue(builtin["available"])
            self.assertTrue(builtin["weights_ready"])
            self.assertEqual(builtin["recommended_model"], "breeze-asr-q5_k.bin")
            ext = next(e for e in payload_ready["engines"] if e["id"] == "external-api")
            self.assertFalse(ext["available"])
            self.assertFalse(ext["weights_ready"])

    def test_builtin_engine_lifecycle_and_auto_transcribe(self):
        fake_bin = Path(self.tmp_dir.name) / "vibe-server"
        fake_bin.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        fake_bin.chmod(0o755)
        fake_model = Path(self.tmp_dir.name) / "breeze-asr-q5_k.bin"
        fake_model.write_bytes(b"ggml-fake-weights")

        spawned_cmds = []
        captured_requests = []

        class FakeProc:
            def __init__(self):
                self.stdout = io.StringIO('{"status":"ready","port":54321,"version":"0.6.19"}\n')
                self.stderr = io.StringIO("")
                self.terminated = False
                self._returncode = None

            def poll(self):
                return self._returncode

            def terminate(self):
                self.terminated = True
                self._returncode = 0

            def wait(self, timeout=None):
                self._returncode = 0
                return 0

            def kill(self):
                self._returncode = -9

        fake_proc = FakeProc()

        def fake_popen(cmd, **kwargs):
            spawned_cmds.append(cmd)
            return fake_proc

        class FakeHttpResp:
            def __init__(self, body: bytes):
                self._body = body

            def read(self):
                return self._body

            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

        def fake_urlopen(req, timeout=0):
            captured_requests.append((req.full_url, req.data))
            payload = {
                "text": "這是內建 Breeze 測試。",
                "segments": [
                    {"start": 0.0, "end": 1.25, "text": "這是內建 Breeze"},
                    {"start": 1.3, "end": 2.4, "text": "測試。"},
                ],
            }
            return FakeHttpResp(json.dumps(payload).encode("utf-8"))

        audio = Path(self.tmp_dir.name) / "synth.wav"
        subprocess.run(["espeak", "-v", "en", "-w", str(audio), "Hello"], check=True)

        env = {
            "ASR_API_URL": "",
            "RSUBTITLE_ENGINE_BIN": str(fake_bin),
            "RSUBTITLE_MODEL_PATH": str(fake_model),
            "RSUBTITLE_AUTO_START_ENGINE": "1",
        }
        builtin_engine.stop()
        with patch("web.backend.asr._has_module", return_value=False), patch(
            "web.backend.asr.subprocess.Popen", side_effect=fake_popen
        ), patch("web.backend.asr.urllib.request.urlopen", side_effect=fake_urlopen), patch.dict(
            os.environ, env
        ):
            with TestClient(app) as client:
                # 1. Lifespan 啟動時應以 serve --host 127.0.0.1 --port 0 MODEL 啟動內建引擎
                self.assertEqual(len(spawned_cmds), 1)
                self.assertEqual(
                    spawned_cmds[0],
                    [str(fake_bin), "serve", "--host", "127.0.0.1", "--port", "0", str(fake_model)],
                )
                self.assertTrue(builtin_engine.is_running())

                # 2. auto 應自動選擇 builtin-breeze，語言 cmn 對應為 zh，並正確寫入 segments
                res = client.post(
                    "/api/transcribe",
                    files={"audio_file": (audio.name, audio.read_bytes())},
                    data={"language": "cmn", "engine": "auto"},
                )
                self.assertEqual(res.status_code, 200, res.text)
                record = res.json()["record"]
                self.assertEqual(record["engine"], "builtin-breeze")
                self.assertEqual(record["model"], "breeze-asr-q5_k.bin")
                self.assertEqual(len(record["segments"]), 2)
                self.assertEqual(record["cues"][0]["start_ms"], 0)
                self.assertEqual(record["cues"][0]["end_ms"], 1250)
                self.assertEqual(record["cues"][0]["text"], "這是內建 Breeze")
                self.assertEqual(record["cues"][1]["text"], "測試。")

                self.assertEqual(captured_requests[0][0], "http://127.0.0.1:54321/v1/audio/transcriptions")
                self.assertIn(b'name="language"\r\n\r\nzh\r\n', captured_requests[0][1])

            # 3. 離開 TestClient lifespan 後應自動停止 child process
            self.assertTrue(fake_proc.terminated)
            self.assertFalse(builtin_engine.is_running())

    def test_builtin_engine_early_exit_raises_unavailable(self):
        fake_bin = Path(self.tmp_dir.name) / "vibe-server"
        fake_bin.write_text("#!/bin/sh\nexit 1\n", encoding="utf-8")
        fake_bin.chmod(0o755)
        fake_model = Path(self.tmp_dir.name) / "breeze-asr-q5_k.bin"
        fake_model.write_bytes(b"ggml-fake-weights")

        class CrashedProc:
            def __init__(self):
                self.stdout = io.StringIO("")
                self.stderr = io.StringIO("failed to load model\n")

            def poll(self):
                return 1

            def terminate(self):
                pass

            def wait(self, timeout=None):
                return 1

            def kill(self):
                pass

        manager = BuiltinEngineManager()
        with patch("web.backend.asr.subprocess.Popen", return_value=CrashedProc()), patch.dict(
            os.environ,
            {"RSUBTITLE_ENGINE_BIN": str(fake_bin), "RSUBTITLE_MODEL_PATH": str(fake_model)},
        ):
            with self.assertRaises(AsrUnavailableError) as ctx:
                manager.ensure_started(timeout=2.0)
        self.assertIn("failed to load model", str(ctx.exception))
