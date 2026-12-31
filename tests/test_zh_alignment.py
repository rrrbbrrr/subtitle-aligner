import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from core.zh_aligner import AsrSegment, AsrWord, align_zh_with_asr, speech_regions_from_pauses
from web.backend.main import app, parse_srt_to_cues
from web.backend.schemas import AsrCapabilitiesResponse, AsrEngineStatus, TranscriptSegment, TranscriptWord


def _assert_cues_valid_and_in_speech(testcase: unittest.TestCase, cues, expected_lines, pauses):
    """驗證字幕保留完整原文、無重疊、正長度，且不跨過或落入 >0.5s VAD 長停頓。"""
    testcase.assertEqual([c.text for c in cues], expected_lines)
    speech_regions = speech_regions_from_pauses(pauses)
    long_pauses = [(round(a * 1000), round(b * 1000)) for a, b in pauses if round((b - a) * 1000) > 500]

    prev_end = 0
    for cue in cues:
        testcase.assertGreater(cue.end_ms, cue.start_ms, f"Non-positive cue: {cue}")
        testcase.assertGreaterEqual(cue.start_ms, prev_end, f"Overlapping cue: {cue}")
        prev_end = cue.end_ms

        # 必須完全落在某一個有效人聲區間內
        inside_speech = any(r_s <= cue.start_ms and cue.end_ms <= r_e for r_s, r_e in speech_regions)
        testcase.assertTrue(inside_speech, f"Cue {cue} not contained in any speech region {speech_regions}")

        # 不可與任何 >0.5s 長停頓重疊
        for p_s, p_e in long_pauses:
            overlap = min(cue.end_ms, p_e) - max(cue.start_ms, p_s)
            testcase.assertLessEqual(overlap, 0, f"Cue {cue} overlaps long pause {(p_s, p_e)}")


class ZhAlignmentTests(unittest.TestCase):
    def test_long_pauses_never_crossed_or_occupied(self):
        lines = [
            "歡迎收看今天的新聞報導",
            "首先關注交通建設最新進度",
            "現場記者帶來詳細說明",
            "感謝收看我們下次見",
        ]
        # 0-10s 前奏音樂，10-14s 第一段人聲，14-26s 長音樂過場，26-30s 第二段人聲，30-35s 片尾靜音
        pauses = [(0.0, 10.0), (14.0, 26.0), (30.0, 35.0)]
        asr_segments = [
            AsrSegment(start_ms=10100, end_ms=12000, text="歡迎收看今天的新聞報導"),
            AsrSegment(start_ms=12100, end_ms=13900, text="首先關注交通建設最新進度"),
            AsrSegment(start_ms=26100, end_ms=28000, text="現場記者帶來詳細說明"),
            AsrSegment(start_ms=28100, end_ms=29900, text="感謝收看我們下次見"),
        ]

        res = align_zh_with_asr(lines, asr_segments, pauses)
        self.assertFalse(res.fallback_recommended)
        self.assertEqual(res.method, "asr_anchored_vad")
        cues = parse_srt_to_cues(res.aligned_srt)
        _assert_cues_valid_and_in_speech(self, cues, lines, pauses)
        # 前兩句應在 10-14s，後兩句應在 26-30s
        self.assertLessEqual(cues[1].end_ms, 14000)
        self.assertGreaterEqual(cues[2].start_ms, 26000)

    def test_asr_missing_chars_and_homophones(self):
        lines = [
            "台灣的經濟發展非常穩健",
            "她的計畫已經正式公佈",
            "我們可以看到最新的數據",
        ]
        pauses = [(0.0, 0.8), (6.5, 8.0)]
        # 故意製造漏字、簡繁異體與近音字（得/的、他/她、計畫/計劃）
        asr_segments = [
            AsrSegment(start_ms=900, end_ms=2600, text="台灣經濟發展非穩健"),
            AsrSegment(start_ms=2700, end_ms=4400, text="他的計劃已經正式公布"),
            AsrSegment(start_ms=4500, end_ms=6300, text="我们看到最新数据"),
        ]

        res = align_zh_with_asr(lines, asr_segments, pauses)
        self.assertFalse(res.fallback_recommended)
        self.assertGreaterEqual(res.matched_anchors, 8)
        cues = parse_srt_to_cues(res.aligned_srt)
        _assert_cues_valid_and_in_speech(self, cues, lines, pauses)
        self.assertGreaterEqual(cues[0].start_ms, 800)
        self.assertLessEqual(cues[2].end_ms, 6500)

    def test_mandarin_taiwanese_mixed_style(self):
        lines = [
            "各位鄉親大家好",
            "今仔日咱欲來講在地故事",
            "這段台語訪問非常精彩",
            "接著看下一則新聞",
        ]
        pauses = [(0.0, 1.0), (9.0, 10.0)]
        # 假設 ASR 對台語句子辨識成近音漢字，未完全命中校訂台語寫法
        asr_segments = [
            AsrSegment(start_ms=1100, end_ms=2500, text="各位鄉親大家好"),
            AsrSegment(start_ms=2600, end_ms=5200, text="金阿力藍梅來宮在地古蘇"),
            AsrSegment(start_ms=5300, end_ms=7100, text="這段台語訪問非常精彩"),
            AsrSegment(start_ms=7200, end_ms=8800, text="接著看下一則新聞"),
        ]

        res = align_zh_with_asr(lines, asr_segments, pauses)
        self.assertFalse(res.fallback_recommended)
        cues = parse_srt_to_cues(res.aligned_srt)
        _assert_cues_valid_and_in_speech(self, cues, lines, pauses)
        # 第二句台語必須夾在第一句結束與第三句開始之間
        self.assertGreaterEqual(cues[1].start_ms, cues[0].end_ms)
        self.assertLessEqual(cues[1].end_ms, cues[2].start_ms)

    def test_repeated_phrases_no_cross_mismatch(self):
        lines = [
            "謝謝大家",
            "第一段報導介紹北部交通",
            "謝謝大家",
            "第二段報導介紹南部農業",
            "謝謝大家",
        ]
        pauses = [(0.0, 1.0), (5.0, 40.0), (46.0, 90.0), (96.0, 98.0)]
        asr_segments = [
            AsrSegment(start_ms=1100, end_ms=2000, text="謝謝大家"),
            AsrSegment(start_ms=2100, end_ms=4800, text="第一段報導介紹北部交通"),
            AsrSegment(start_ms=40100, end_ms=41200, text="謝謝大家"),
            AsrSegment(start_ms=41300, end_ms=45800, text="第二段報導介紹南部農業"),
            AsrSegment(start_ms=90200, end_ms=95500, text="謝謝大家"),
        ]

        res = align_zh_with_asr(lines, asr_segments, pauses)
        self.assertFalse(res.fallback_recommended)
        cues = parse_srt_to_cues(res.aligned_srt)
        _assert_cues_valid_and_in_speech(self, cues, lines, pauses)
        self.assertLessEqual(cues[0].end_ms, 5000)
        self.assertGreaterEqual(cues[2].start_ms, 40000)
        self.assertLessEqual(cues[2].end_ms, 46000)
        self.assertGreaterEqual(cues[4].start_ms, 90000)


class ZhAlignApiTests(unittest.TestCase):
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

    def _build_two_sentence_mandarin_wav(self) -> Path:
        folder = Path(self.tmp_dir.name)
        audio = folder / "news_sample.wav"
        for idx, line in enumerate(["大家好", "歡迎收看"]):
            subprocess.run(["espeak", "-v", "zh", "-w", f"{idx}.wav", line], cwd=folder, check=True)
        subprocess.run(
            [
                "ffmpeg",
                "-loglevel",
                "error",
                "-i",
                "0.wav",
                "-i",
                "1.wav",
                "-filter_complex",
                "[0:a]apad=pad_dur=2[a];[a][1:a]concat=n=2:v=0:a=1",
                audio.name,
            ],
            cwd=folder,
            check=True,
        )
        return audio

    def test_api_align_reuses_record_segments_with_words(self):
        audio = self._build_two_sentence_mandarin_wav()
        fake_segments = [
            TranscriptSegment(
                start_ms=0,
                end_ms=900,
                text="大家好",
                words=[TranscriptWord(start_ms=50, end_ms=850, text="大家好")],
            ),
            TranscriptSegment(
                start_ms=2600,
                end_ms=3600,
                text="歡迎收看",
                words=[TranscriptWord(start_ms=2650, end_ms=3550, text="歡迎收看")],
            ),
        ]

        with patch("web.backend.main.transcribe_audio", return_value=("builtin-breeze", "breeze-asr-q5_k.bin", fake_segments, [])):
            tr_res = self.client.post(
                "/api/transcribe",
                files={"audio_file": (audio.name, audio.read_bytes())},
                data={"language": "cmn", "engine": "builtin-breeze"},
            )
        self.assertEqual(tr_res.status_code, 200, tr_res.text)
        record_id = tr_res.json()["record"]["id"]

        # 使用 record_id 對齊時不得重新呼叫 transcribe_audio
        with patch("web.backend.main.transcribe_audio", side_effect=AssertionError("Should reuse record segments")):
            align_res = self.client.post(
                "/api/align",
                files={"audio_file": (audio.name, audio.read_bytes())},
                data={
                    "transcript_text": "大家好！\n歡迎收看。",
                    "language": "cmn",
                    "record_id": record_id,
                },
            )
        self.assertEqual(align_res.status_code, 200, align_res.text)
        payload = align_res.json()
        self.assertEqual(payload["method"], "asr_anchored_vad")
        self.assertEqual(payload["asr_source"], "record:builtin-breeze")
        cues = parse_srt_to_cues(payload["aligned_srt"])
        self.assertEqual([c.text for c in cues], ["大家好！", "歡迎收看。"])
        self.assertGreaterEqual(cues[1].start_ms, 2000)

    def test_api_align_direct_import_auto_runs_builtin_asr(self):
        audio = self._build_two_sentence_mandarin_wav()
        ready_caps = AsrCapabilitiesResponse(
            any_ready=True,
            engines=[
                AsrEngineStatus(
                    id="builtin-breeze",
                    name="rSubtitle 內建 Breeze ASR",
                    available=True,
                    weights_ready=True,
                    recommended_model="breeze-asr-q5_k.bin",
                    taiwanese_note="",
                    detail="ready",
                )
            ],
        )
        fake_segments = [
            TranscriptSegment(start_ms=0, end_ms=900, text="大家好"),
            TranscriptSegment(start_ms=2600, end_ms=3600, text="歡迎收看"),
        ]

        with patch("web.backend.main.get_asr_capabilities", return_value=ready_caps), patch(
            "web.backend.main.transcribe_audio",
            return_value=("builtin-breeze", "breeze-asr-q5_k.bin", fake_segments, []),
        ) as mock_transcribe:
            align_res = self.client.post(
                "/api/align",
                files={
                    "audio_file": (audio.name, audio.read_bytes()),
                    "txt_file": ("script.txt", "大家好\n歡迎收看".encode("utf-8")),
                },
                data={"language": "cmn"},
            )
        self.assertEqual(align_res.status_code, 200, align_res.text)
        mock_transcribe.assert_called_once()
        payload = align_res.json()
        self.assertEqual(payload["method"], "asr_anchored_vad")
        self.assertEqual(payload["asr_source"], "builtin-breeze")
        self.assertIn("stats", payload)
        self.assertEqual(payload["stats"]["total_cues"], 2)

    def test_api_align_unrelated_script_falls_back_honestly(self):
        audio = self._build_two_sentence_mandarin_wav()
        ready_caps = AsrCapabilitiesResponse(
            any_ready=True,
            engines=[
                AsrEngineStatus(
                    id="builtin-breeze",
                    name="rSubtitle 內建 Breeze ASR",
                    available=True,
                    weights_ready=True,
                    recommended_model="breeze-asr-q5_k.bin",
                    taiwanese_note="",
                    detail="ready",
                )
            ],
        )
        fake_segments = [
            TranscriptSegment(start_ms=0, end_ms=900, text="完全無關的氣象預報"),
            TranscriptSegment(start_ms=2600, end_ms=3600, text="明日晴時多雲偶陣雨"),
        ]

        with patch("web.backend.main.get_asr_capabilities", return_value=ready_caps), patch(
            "web.backend.main.transcribe_audio",
            return_value=("builtin-breeze", "breeze-asr-q5_k.bin", fake_segments, []),
        ):
            align_res = self.client.post(
                "/api/align",
                files={"audio_file": (audio.name, audio.read_bytes())},
                data={"transcript_text": "大家好\n歡迎收看", "language": "cmn"},
            )
        self.assertEqual(align_res.status_code, 200, align_res.text)
        payload = align_res.json()
        self.assertEqual(payload["method"], "aeneas_vad_fallback")
        self.assertTrue(len(payload["warnings"]) > 0)
