"""اختبارات وضع كتابة السكربت: Gemini ولا انستنكت.

المهم هنا: في وضع انستنكت مفيش أي نداء للموديل، وفي وضع Gemini لو فشل
مفيش رجوع صامت للقالب.
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ttstudio import agentqueue, script


def cfg(mode, key="k"):
    return {"llm": {"enabled": True, "mode": mode, "api_key": key,
                    "base_url": "https://generativelanguage.googleapis.com/v1beta",
                    "model": "gemini-3.5-flash-lite"}}


SPEC = {"topic": "شاحن سريع", "title": "شاحن سريع", "points": ["نقطة"], "sources": []}


class ModeTest(unittest.TestCase):
    def test_instinct_mode_never_calls_the_model(self):
        with mock.patch.object(script.requests, "post") as post:
            with self.assertRaises(script.NeedsAgent):
                script.build(SPEC, cfg("instinct"))
        post.assert_not_called()

    def test_instinct_mode_raises_even_without_key(self):
        with self.assertRaises(script.NeedsAgent):
            script.build(SPEC, cfg("instinct", key=""))

    def test_gemini_failure_does_not_fall_back_to_template(self):
        bad = mock.Mock(status_code=403)
        bad.raise_for_status.side_effect = script.requests.HTTPError("403", response=bad)
        with mock.patch.object(script.requests, "post", return_value=bad):
            with self.assertRaises(script.LLMFailed):
                script.build(SPEC, cfg("gemini"))

    def test_default_mode_is_gemini(self):
        self.assertEqual(script.mode({"llm": {}}), "gemini")
        self.assertEqual(script.mode({}), "gemini")
        self.assertEqual(script.mode({"llm": {"mode": "حاجة غريبة"}}), "gemini")


class AgentQueueTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(setattr, agentqueue, "DATA", agentqueue.DATA)
        self.addCleanup(setattr, agentqueue, "FILE", agentqueue.FILE)
        agentqueue.DATA = Path(self.tmp.name)
        agentqueue.FILE = Path(self.tmp.name) / "agent_requests.json"

    def test_add_list_and_complete(self):
        req = agentqueue.add("proj-1", SPEC, platform="tiktok", fmt="short",
                             cards=["/files/proj-1/cards/1.png"], angle="سعر")
        self.assertTrue(req["id"].startswith("req-"))
        self.assertEqual(req["topic"], "شاحن سريع")
        self.assertEqual(req["platform"], "tiktok")
        self.assertEqual(req["cards"], ["/files/proj-1/cards/1.png"])
        self.assertEqual(len(agentqueue.pending()), 1)
        self.assertEqual(agentqueue.by_project("proj-1")["id"], req["id"])

        done = agentqueue.complete(req["id"], {"title": "عنوان", "by": "instinct"})
        self.assertEqual(done["status"], "done")
        self.assertEqual(agentqueue.pending(), [])
        self.assertIsNone(agentqueue.by_project("proj-1"))

    def test_no_duplicate_pending_per_project(self):
        a = agentqueue.add("proj-2", SPEC)
        b = agentqueue.add("proj-2", SPEC)
        self.assertEqual(a["id"], b["id"])
        self.assertEqual(len(agentqueue.pending()), 1)

    def test_request_carries_what_the_agent_needs(self):
        req = agentqueue.add("proj-3", {**SPEC, "angle": "ليه أغلى؟",
                                        "sources": ["https://example.com"],
                                        "images": ["/files/proj-3/images/a.jpg"]})
        for field in ("topic", "title", "points", "sources", "platform", "format", "cards",
                      "angle", "images"):
            self.assertIn(field, req)
        self.assertEqual(req["sources"], ["https://example.com"])
        self.assertEqual(req["angle"], "ليه أغلى؟")

    def test_file_survives_reload(self):
        agentqueue.add("proj-4", SPEC)
        raw = json.loads(agentqueue.FILE.read_text("utf-8"))
        self.assertEqual(raw[0]["project"], "proj-4")


if __name__ == "__main__":
    unittest.main()
