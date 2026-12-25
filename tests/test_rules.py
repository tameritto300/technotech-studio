"""فحص القواعد قبل النشر: كل قاعدة مكسورة لازم توقف النشر برقمها وسببها."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from ttstudio import review as review_mod
from ttstudio import rules, store


def make_project(root: Path, **over) -> Path:
    """مشروع سليم من ناحية القواعد اللي بتتفحص آليًا."""
    pd = root / "p1"
    (pd / "out").mkdir(parents=True)
    (pd / "cards").mkdir()
    for c in ("opening_long.png", "end_long.png", "thumbnail.jpg"):
        (pd / "cards" / c).write_bytes(b"x")
    cap = ("عنوان الفيديو\n\nاشترك في قناة تكنو تك وفعّل الجرس وتابع صفحة تكنو تك على فيسبوك\n\n"
           "#تكنو_تك #تقنية #موبايلات")
    man = {
        "title": "3 حيل في أندرويد توفر البطارية",
        "long": {"duration": 200.0, "size": [1920, 1080]},
        "short": {"duration": 38.0, "size": [1080, 1920]},
        "reel": {"duration": 72.0, "size": [1080, 1920]},
        "cards": {"opening": "cards/opening_long.png", "end": "cards/end_long.png",
                  "thumbnail": "cards/thumbnail.jpg"},
        "captions": {"youtube": {"title": "3 حيل في أندرويد | تكنو تك", "description": cap},
                     "tiktok": {"caption": cap},
                     "facebook": {"caption": cap + "\n\nhttps://www.facebook.com/technotech.eg"}},
        "render": {"fps": 25},
        "source_video": "footage/hands_on.mp4",
    }
    man.update(over)
    (pd / "manifest.json").write_text(json.dumps(man, ensure_ascii=False), "utf-8")
    (pd / "spec.json").write_text(json.dumps({
        "topic": "3 حيل في أندرويد", "title": "3 حيل في أندرويد توفر البطارية",
        "sources": ["https://www.android.com/"],
        "photos": [{"file": str(pd / "images" / "real" / "shot1.jpg"), "kind": "device",
                    "source": "https://www.android.com/gallery"},
                   {"file": str(pd / "images" / "real" / "shot2.jpg"), "kind": "device",
                    "source": "https://www.android.com/gallery"},
                   {"file": str(pd / "images" / "real" / "box.jpg"), "kind": "box",
                    "source": "https://www.android.com/gallery"}],
        "device": True,
    }, ensure_ascii=False), "utf-8")
    (pd / "out" / "long.mp4").write_bytes(b"0")
    (pd / "out" / "short.mp4").write_bytes(b"0")
    (pd / "out" / "reel.mp4").write_bytes(b"0")
    # كروت سليمة: صورته كبيرة، اللوجو فوق شمال من غير تلاصق، وكارت النهاية نصّه مقروء
    (pd / "frames").mkdir(exist_ok=True)
    card_meta = {
        "opening_short": {"kind": "opening", "size": [1080, 1920],
                          "photo": [190, 800, 700, 1114], "logo": [65, 58, 120, 150],
                          "title": [76, 262, 930, 300]},
        "short_01": {"kind": "scene", "size": [1080, 1920],
                     "photo": [520, 0, 620, 960], "logo": [48, 50, 130, 160],
                     "title": [65, 336, 440, 380]},
        "end_short_youtube": {"kind": "end", "size": [1080, 1920],
                              "photo": [0, 0, 1080, 1651], "logo": [48, 57, 112, 151],
                              "title": [108, 854, 864, 470], "text_band_luma": 41.0,
                              "link_text": "youtube.com/@mobitechphon"},
    }
    (pd / "frames" / "cards.json").write_text(json.dumps(card_meta, ensure_ascii=False), "utf-8")
    # قاعدة 43: فحص النطق بالتحويل الصوتي قبل التسليم
    (pd / "transcript_check.json").write_text(
        json.dumps({"items": {"hook": {"ok": True}, "scene_00": {"ok": True}}}, ensure_ascii=False),
        "utf-8")
    # قاعدة 44: كارت نهاية بمنصة واحدة لكل نسخة
    for plat, link in (("youtube", "youtube.com/@mobitechphon"),
                       ("tiktok", "tiktok.com/@technotech.eg"),
                       ("facebook", "facebook.com/technotech.eg")):
        (pd / "cards").mkdir(exist_ok=True)
        (pd / "cards" / f"end_meta_{plat}.json").write_text(
            json.dumps({"platform": plat, "link": link}, ensure_ascii=False), "utf-8")
    return pd


def rewrite_manifest(pd: Path, fn) -> None:
    man = json.loads((pd / "manifest.json").read_text("utf-8"))
    fn(man)
    (pd / "manifest.json").write_text(json.dumps(man, ensure_ascii=False), "utf-8")


class RulesSourceTest(unittest.TestCase):
    def test_rules_file_is_the_source(self):
        body = rules.text()
        self.assertIn("قواعد قناة تكنو تك", body)
        self.assertGreaterEqual(rules.rule_count(), 30)
        self.assertIn("https://files.instinct.com/gt7zwz6qhlqx", body)
        self.assertIn("قواعد القناة المعتمدة", rules.prompt_block())
        self.assertEqual(rules.payload()["text"], body)


class RulesCheckTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_clean_project_passes(self):
        chk = rules.check(make_project(self.root), cards_ok=True)
        self.assertTrue(chk["ok"], chk["failures"])

    def test_arabic_digits_block(self):
        pd = make_project(self.root)
        rewrite_manifest(pd, lambda m: m.update(title="٣ حيل في أندرويد"))
        chk = rules.check(pd, cards_ok=True)
        f = next(f for f in chk["failures"] if f["code"] == "arabic_digits")
        self.assertEqual(f["rule"], "12")
        self.assertIn("٣", f["why"])

    def test_short_too_long_blocks(self):
        pd = make_project(self.root)
        rewrite_manifest(pd, lambda m: m["short"].update(duration=63.0))
        chk = rules.check(pd, cards_ok=True)
        f = next(f for f in chk["failures"] if f["code"] == "short_long")
        self.assertEqual(f["rule"], "6")
        self.assertIn("40", f["why"])

    def test_wrong_dimensions_block(self):
        pd = make_project(self.root)
        rewrite_manifest(pd, lambda m: m["short"].update(size=[1920, 1080]))
        codes = {f["code"] for f in rules.check(pd, cards_ok=True)["failures"]}
        self.assertIn("dims_short", codes)

    def test_missing_hashtags_and_cta_block(self):
        pd = make_project(self.root)
        rewrite_manifest(pd, lambda m: m["captions"]["tiktok"].update(
            caption="عنوان بس من غير هاشتاج ولا دعوة"))
        codes = {f["code"] for f in rules.check(pd, cards_ok=True)["failures"]}
        self.assertIn("tags_tiktok", codes)
        self.assertIn("cta_tiktok", codes)

    def test_music_blocks(self):
        pd = make_project(self.root)
        rewrite_manifest(pd, lambda m: m["render"].update(music="track.mp3"))
        codes = {f["code"] for f in rules.check(pd, cards_ok=True)["failures"]}
        self.assertIn("music", codes)

    def test_explicit_request_overrides_and_reports(self):
        """القاعدة الأولى: طلب صريح (فيديو ١٥ دقيقة) ما يمنعش — يسجّل سطر مخالفة."""
        pd = make_project(self.root)
        rewrite_manifest(pd, lambda m: m["long"].update(duration=900.0))
        blocked = rules.check(pd, cards_ok=True)
        self.assertFalse(blocked["ok"])
        self.assertIn("long_too_long", {f["code"] for f in blocked["failures"]})

        ok = rules.check(pd, cards_ok=True,
                         explicit={"text": "فيديو ١٥ دقيقة", "waives": ["6"]})
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["failures"], [])
        self.assertIn("long_too_long", {d["code"] for d in ok["deviations"]})
        note = rules.deviation_note("فيديو ١٥ دقيقة", ok["deviations"])
        self.assertIn("قاعدة 6", note)
        self.assertIn(rules.OVERRIDE_RULE, rules.prompt_block())

    def test_explicit_waives_only_the_conflicting_rule(self):
        """القاعدة الأولى: تتجاوز بس القاعدة المتعارضة — الباقي لسه بيمنع."""
        pd = make_project(self.root)
        rewrite_manifest(pd, lambda m: (m["long"].update(duration=900.0),
                                        m["captions"]["tiktok"].update(caption="كلام من غير هاشتاج")))
        ok = rules.check(pd, cards_ok=True,
                         explicit={"text": "فيديو ١٥ دقيقة", "waives": ["6"]})
        self.assertFalse(ok["ok"])
        self.assertEqual({f["code"] for f in ok["failures"]}, {"tags_tiktok", "cta_tiktok", "page_reco"})
        self.assertEqual({d["code"] for d in ok["deviations"]}, {"long_too_long"})

    def test_cards_must_be_reviewed(self):
        pd = make_project(self.root)
        chk = rules.check(pd, cards_ok=False)
        f = next(f for f in chk["failures"] if f["code"] == "cards_reviewed")
        self.assertEqual(f["rule"], "17")


class ApproveGateTest(unittest.TestCase):
    """المنع الحقيقي: قاعدة مكسورة عمدًا = مفيش موافقة ولا طابور نشر."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self._old = (store.DATA, store.STATE_FILE)
        store.DATA = self.root / "data"
        store.STATE_FILE = self.root / "data" / "state.json"

    def tearDown(self):
        store.DATA, store.STATE_FILE = self._old
        self.tmp.cleanup()

    def test_approve_blocked_with_rule_number(self):
        pd = make_project(self.root)
        rewrite_manifest(pd, lambda m: m.update(title="١٠ حيل"))   # كسر قاعدة 12 عمدًا
        res = review_mod.approve(self.root, "p1", ["youtube"])
        self.assertFalse(res["ok"])
        self.assertTrue(res["blocked"])
        self.assertIn("12", {f["rule"] for f in res["failures"]})
        self.assertIn("12", json.dumps(res["failures"], ensure_ascii=False))
        self.assertNotEqual(store.review_of("p1")["status"], "تمت الموافقة")
        self.assertEqual([i for i in store.queue_items() if i.get("project") == "p1"], [])

    def test_approve_passes_after_fix(self):
        pd = make_project(self.root)
        store.set_cards_ok("p1")
        res = review_mod.approve(self.root, "p1", ["youtube"])
        self.assertTrue(res.get("ok"), res)
        self.assertEqual(store.review_of("p1")["status"], "تمت الموافقة")
        self.assertEqual(pd.name, "p1")


if __name__ == "__main__":
    unittest.main()
