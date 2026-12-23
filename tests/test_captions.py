"""اختبارات تنسيق الكابشن: مسافة واحدة قبل أول هاشتاج، من غير تكرار ولا عكس ترتيب.

السبب: بوستات تيك توك طلعت بجملة الـ CTA ملزوقة في الهاشتاج (#تكنو_تك#تقنية)
وبتكرار في الهاشتاجات. الاختبارات دي بتقفل الباب على الحالتين.
"""
from __future__ import annotations

import re
import unittest

from ttstudio import captions


def assert_clean(test: unittest.TestCase, text: str) -> None:
    # مفيش هاشتاج ملزوق في كلمة قبلها
    test.assertIsNone(re.search(r"\S#", text), f"هاشتاج ملزوق: {text!r}")
    # مفيش مسافتين ورا بعض
    test.assertNotIn("  ", text)
    # مفيش تكرار هاشتاج
    tags = captions.HASHTAG_RE.findall(text)
    test.assertEqual(len(tags), len({t.lower() for t in tags}), f"هاشتاج متكرر: {text!r}")


class FormatCaptionTest(unittest.TestCase):
    def test_no_space_input(self):
        out = captions.format_caption("اشترك في قناة تكنو تك#تكنو_تك", ["تقنية", "تكنو_تك"])
        self.assertEqual(out, "اشترك في قناة تكنو تك #تكنو_تك #تقنية")
        assert_clean(self, out)

    def test_already_spaced_input(self):
        out = captions.format_caption("اشترك في القناة #تكنو_تك ", ["#تكنو_تك", "#تقنية"])
        self.assertEqual(out, "اشترك في القناة #تكنو_تك #تقنية")
        assert_clean(self, out)

    def test_exactly_one_space_before_first_tag(self):
        out = captions.format_caption("فعّل الجرس", ["#أ", "#ب"])
        self.assertTrue(out.startswith("فعّل الجرس #أ"))
        self.assertNotIn("\n", out)

    def test_no_tags(self):
        self.assertEqual(captions.format_caption("اشترك وفعّل الجرس", []), "اشترك وفعّل الجرس")
        self.assertEqual(captions.format_caption("اشترك وفعّل الجرس"), "اشترك وفعّل الجرس")

    def test_tags_only(self):
        self.assertEqual(captions.format_caption("", ["أ", "#ب"]), "#أ #ب")

    def test_order_never_reversed(self):
        out = captions.format_caption("تابعنا", ["#ثالث", "#أول", "#ثاني"])
        self.assertEqual(out, "تابعنا #ثالث #أول #ثاني")
        self.assertLess(out.index("#ثالث"), out.index("#أول"))

    def test_dedupe_case_insensitive_keeps_first(self):
        out = captions.format_caption("تابعنا", ["#Tech", "#tech", "#تقنية"])
        self.assertEqual(out, "تابعنا #Tech #تقنية")

    def test_tag_with_space_inside(self):
        self.assertEqual(captions.format_caption("تابعنا", ["تكنو تك"]), "تابعنا #تكنو_تك")


class BuildTest(unittest.TestCase):
    cfg = {"channel": {"youtube": "technotech", "tiktok": "@technotech", "facebook": "technotech"},
           "publish": {"youtube": {"privacy": "public"}}}
    script = {
        "title": "أفضل ٣ موبايلات ٢٠٢٦",
        "hook": "لو بتفكر تشتري موبايل، الفيديو ده ليك.",
        "cta": "لو الفيديو فادك، اشترك وفعّل الجرس#تكنو_تك",
        "hashtags": ["تقنية", "#تكنو_تك", "موبايلات", "#تقنية"],
        "scenes": [{"text": "أول نقطة"}, {"text": "تاني نقطة"}],
        "sources": [],
    }

    def test_short_caption(self):
        cap = captions.build(self.script, self.cfg)["tiktok"]["caption"]
        self.assertIn("اشترك وفعّل الجرس #تكنو_تك #تقنية #موبايلات", cap)
        assert_clean(self, cap)

    def test_facebook_caption(self):
        cap = captions.build(self.script, self.cfg)["facebook"]["caption"]
        self.assertIn("اشترك وفعّل الجرس #تكنو_تك #تقنية #موبايلات", cap)
        assert_clean(self, cap)

    def test_youtube_description(self):
        desc = captions.build(self.script, self.cfg)["youtube"]["description"]
        assert_clean(self, desc)
        # الهاشتاجات بتظهر مرة واحدة في آخر الوصف
        self.assertEqual(desc.count("#تكنو_تك"), 1)

    def test_youtube_tags_deduped(self):
        tags = captions.build(self.script, self.cfg)["youtube"]["tags"]
        self.assertEqual(tags, ["تقنية", "تكنو_تك", "موبايلات"])


if __name__ == "__main__":
    unittest.main()
