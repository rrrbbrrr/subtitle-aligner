import unittest
import wave
from unittest.mock import patch

from core.zh_aligner import (AsrSegment, AsrWord, _has_reliable_word_timestamps,
                             refine_asr_segments_with_windows)
from web.backend.asr import transcribe_audio_windows
from web.backend.schemas import TranscriptSegment, TranscriptWord


class WindowTests(unittest.TestCase):
    def test_partial_failure_preserves_original_without_duplicate(self):
        wide = AsrSegment(0, 9000, "甲乙")
        pauses = [(0, 0), (3, 6), (9, 9)]
        result, _, uncertain, stats = refine_asr_segments_with_windows(
            [wide], pauses, lambda _: ([[AsrSegment(0, 2300, "甲")], []], []))
        self.assertEqual(result, [wide])
        self.assertIn((0, 9000), uncertain)
        self.assertEqual(stats["failed_windows"], 1)

    def test_sentence_is_not_a_word_timestamp(self):
        self.assertFalse(_has_reliable_word_timestamps(
            AsrSegment(0, 4000, "甲乙", (AsrWord(0, 4000, "甲乙"),))))

    def test_padding_restores_global_offset(self):
        def decode(_, path):
            with wave.open(path, "wb") as out:
                out.setparams((1, 2, 16000, 0, "NONE", ""))
                out.writeframes(bytes(16000 * 2 * 10))

        segment = TranscriptSegment(start_ms=600, end_ms=1500, text="甲乙", words=[
            TranscriptWord(start_ms=600, end_ms=900, text="甲"),
            TranscriptWord(start_ms=900, end_ms=1500, text="乙")])
        with patch("web.backend.asr._decode_to_16k_mono_wav", decode), patch(
            "web.backend.asr.transcribe_audio", return_value=("test", "test", [segment], [])
        ):
            groups, _ = transcribe_audio_windows("test", [(5000, 7000)])
        cue = groups[0][0]
        self.assertEqual((cue.start_ms, cue.end_ms), (5100, 6000))
        self.assertEqual(cue.words[1].start_ms, 5400)
