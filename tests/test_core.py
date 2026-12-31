import unittest

from core.aligner import decode_transcript


class EncodingTests(unittest.TestCase):
    def test_decode(self):
        for encoding, text in [("utf-8", "第一行\n第二行"), ("big5", "繁體中文"), ("gbk", "简体测试丂")]:
            with self.subTest(encoding=encoding):
                self.assertEqual(decode_transcript(text.encode(encoding)), text)

    def test_legacy_fallback(self):
        self.assertEqual(decode_transcript(b"a\xff"), "a")
        self.assertEqual(decode_transcript(b""), "")
