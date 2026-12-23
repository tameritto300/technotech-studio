"""اختبارات مسار الـ LLM: Gemini الأصلي + أي مزوّد متوافق مع OpenAI.

الغرض: نتأكد إن المفتاح اللي اتحط في Render بيتنادى صح، وإن أي فشل بيرجع
للقوالب الجاهزة بدل ما يوقف التطبيق.
"""
from __future__ import annotations

import json
import unittest
from unittest import mock

from ttstudio import script


class FakeResp:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            raise script.requests.HTTPError(f"HTTP {self.status_code}", response=self)

    def json(self):
        return self._payload


def setUpModule():
    """من غير نوم حقيقي في الاختبارات."""
    global _sleep
    _sleep = mock.patch.object(script.time, "sleep", lambda *_: None)
    _sleep.start()


def tearDownModule():
    _sleep.stop()


def cfg_with(base_url, model="gemini-3.5-flash-lite", key="test-key"):
    return {"llm": {"enabled": True, "base_url": base_url, "model": model, "api_key": key}}


SCRIPT = {"title": "عنوان", "hook": "هوك", "scenes": [{"text": "جملة", "headline": "كلمة"}],
          "short_scenes": [0], "cta": "اشترك", "hashtags": ["#تقنية"]}


class GeminiPathTest(unittest.TestCase):
    def test_uses_native_generate_content(self):
        payload = {"candidates": [{"content": {"parts": [{"text": json.dumps(SCRIPT, ensure_ascii=False)}]}}]}
        with mock.patch.object(script.requests, "post", return_value=FakeResp(payload)) as post:
            out = script._llm({"topic": "موبايلات"}, cfg_with("https://generativelanguage.googleapis.com/v1beta"))
        self.assertEqual(out["title"], "عنوان")
        url = post.call_args[0][0]
        self.assertEqual(url, "https://generativelanguage.googleapis.com/v1beta/models/gemini-3.5-flash-lite:generateContent")
        self.assertEqual(post.call_args[1]["headers"], {"x-goog-api-key": "test-key"})
        self.assertEqual(post.call_args[1]["json"]["generationConfig"]["responseMimeType"], "application/json")
        self.assertIn("systemInstruction", post.call_args[1]["json"])

    def test_openai_compat_suffix_is_stripped(self):
        payload = {"candidates": [{"content": {"parts": [{"text": json.dumps(SCRIPT, ensure_ascii=False)}]}}]}
        with mock.patch.object(script.requests, "post", return_value=FakeResp(payload)) as post:
            script._llm({"topic": "x"}, cfg_with("https://generativelanguage.googleapis.com/v1beta/openai"))
        self.assertTrue(post.call_args[0][0].endswith("/v1beta/models/gemini-3.5-flash-lite:generateContent"))

    def test_models_prefix_removed(self):
        payload = {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}
        with mock.patch.object(script.requests, "post", return_value=FakeResp(payload)) as post:
            script._llm({"topic": "x"}, cfg_with("https://generativelanguage.googleapis.com/v1beta",
                                                 model="models/gemini-3.5-flash"))
        self.assertIn("/models/gemini-3.5-flash:generateContent", post.call_args[0][0])

    def test_fenced_json_is_parsed(self):
        text = "```json\n" + json.dumps(SCRIPT, ensure_ascii=False) + "\n```"
        payload = {"candidates": [{"content": {"parts": [{"text": text}]}}]}
        with mock.patch.object(script.requests, "post", return_value=FakeResp(payload)):
            out = script._llm({"topic": "x"}, cfg_with("https://generativelanguage.googleapis.com/v1beta"))
        self.assertEqual(out["hook"], "هوك")

    def test_error_falls_back_to_template(self):
        with mock.patch.object(script.requests, "post", return_value=FakeResp({}, status=429)):
            out = script.build({"topic": "أسعار الموبايلات", "points": ["نقطة أولى"]},
                               cfg_with("https://generativelanguage.googleapis.com/v1beta"))
        self.assertEqual(out["topic"], "أسعار الموبايلات")
        self.assertTrue(out["scenes"])  # القالب اشتغل

    def test_no_key_means_template(self):
        cfg = {"llm": {"enabled": False, "base_url": "https://generativelanguage.googleapis.com/v1beta",
                       "model": "gemini-3.5-flash-lite", "api_key": ""}}
        with mock.patch.object(script.requests, "post") as post:
            script.build({"topic": "موضوع", "points": ["نقطة"]}, cfg)
        post.assert_not_called()


class OpenAIPathTest(unittest.TestCase):
    def test_openai_compatible_provider_still_works(self):
        payload = {"choices": [{"message": {"content": json.dumps(SCRIPT, ensure_ascii=False)}}]}
        with mock.patch.object(script.requests, "post", return_value=FakeResp(payload)) as post:
            out = script._llm({"topic": "x"}, cfg_with("https://api.openai.com/v1", model="gpt-4o-mini"))
        self.assertEqual(out["title"], "عنوان")
        self.assertTrue(post.call_args[0][0].endswith("/chat/completions"))
        self.assertIn("Authorization", post.call_args[1]["headers"])


if __name__ == "__main__":
    unittest.main()


class GeminiRetryTest(unittest.TestCase):
    """503 من موديل مشغول لازم يتعامل معاه بدل ما الفيديو يرجع للقالب."""

    def test_retry_then_success_same_model(self):
        good = FakeResp({"candidates": [{"content": {"parts": [{"text": json.dumps(SCRIPT, ensure_ascii=False)}]}}]})
        busy = FakeResp({}, status=503)
        with mock.patch.object(script.requests, "post", side_effect=[busy, good]) as post, \
                mock.patch.object(script.time, "sleep"):
            out = script._llm({"topic": "x"}, cfg_with("https://generativelanguage.googleapis.com/v1beta"))
        self.assertEqual(out["title"], "عنوان")
        self.assertEqual(post.call_count, 2)

    def test_falls_forward_to_next_model_when_model_stays_busy(self):
        good = FakeResp({"candidates": [{"content": {"parts": [{"text": json.dumps(SCRIPT, ensure_ascii=False)}]}}]})
        busy = FakeResp({}, status=503)
        with mock.patch.object(script.requests, "post", side_effect=[busy, busy, good]) as post, \
                mock.patch.object(script.time, "sleep"):
            out = script._llm({"topic": "x"}, cfg_with("https://generativelanguage.googleapis.com/v1beta"))
        self.assertEqual(out["title"], "عنوان")
        self.assertIn("gemini-flash-latest", post.call_args[0][0])

    def test_all_models_busy_falls_back_to_template(self):
        busy = FakeResp({}, status=503)
        with mock.patch.object(script.requests, "post", return_value=busy), \
                mock.patch.object(script.time, "sleep"):
            out = script.build({"topic": "موضوع", "points": ["نقطة"]},
                               cfg_with("https://generativelanguage.googleapis.com/v1beta"))
        self.assertEqual(out["topic"], "موضوع")
        self.assertTrue(out["scenes"])

    def test_auth_error_is_not_retried(self):
        bad = FakeResp({}, status=403)
        with mock.patch.object(script.requests, "post", return_value=bad) as post:
            out = script._llm({"topic": "x"}, cfg_with("https://generativelanguage.googleapis.com/v1beta"))
        self.assertIsNone(out)
        self.assertEqual(post.call_count, 1)
