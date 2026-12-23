"""فحص اتصال المنصات: لازم يقول «مش متصل» بصراحة بدل ما يدّعي إنه شغال."""
from __future__ import annotations

import unittest
from unittest import mock

from ttstudio import connect


class ConnectTest(unittest.TestCase):
    def test_nothing_configured_is_honest(self):
        out = connect.check_all({})
        for k in ("youtube", "tiktok", "facebook"):
            self.assertFalse(out[k]["connected"])
            self.assertTrue(out[k]["error"])

    def test_facebook_returns_page_name_from_api(self):
        cfg = {"publish": {"facebook": {"page_id": "", "page_access_token": "T"}}}
        me = mock.Mock(status_code=200, json=lambda: {"id": "123", "name": "تكنو تك"})
        page = mock.Mock(status_code=200, json=lambda: {"name": "تكنو تك", "fan_count": 10})
        with mock.patch.object(connect.requests, "get", side_effect=[me, page]):
            out = connect.check_facebook(cfg)
        self.assertTrue(out["connected"])
        self.assertEqual(out["account"], "تكنو تك")
        self.assertTrue(out["can_post"])

    def test_facebook_rejected_token(self):
        cfg = {"publish": {"facebook": {"page_access_token": "bad"}}}
        bad = mock.Mock(status_code=400, json=lambda: {"error": {"message": "Invalid OAuth"}})
        with mock.patch.object(connect.requests, "get", return_value=bad):
            out = connect.check_facebook(cfg)
        self.assertFalse(out["connected"])
        self.assertIn("Invalid OAuth", out["error"])

    def test_youtube_lists_missing_parts(self):
        out = connect.check_youtube({"publish": {"youtube": {"client_id": "a"}}})
        self.assertIn("client_secret", out["error"])
        self.assertIn("refresh_token", out["error"])

    def test_youtube_resolves_channel_name(self):
        cfg = {"publish": {"youtube": {"client_id": "a", "client_secret": "b", "refresh_token": "c"}}}
        tok = mock.Mock(status_code=200, json=lambda: {"access_token": "AT"})
        ch = mock.Mock(status_code=200, json=lambda: {"items": [
            {"id": "UC1", "snippet": {"title": "تكنو تك"},
             "statistics": {"subscriberCount": "6", "videoCount": "12"}}]})
        with mock.patch.object(connect.requests, "post", return_value=tok), \
                mock.patch.object(connect.requests, "get", return_value=ch):
            out = connect.check_youtube(cfg)
        self.assertTrue(out["connected"])
        self.assertEqual(out["account"], "تكنو تك")
        self.assertTrue(out["can_upload"])

    def test_tiktok_resolves_display_name(self):
        cfg = {"publish": {"tiktok": {"access_token": "T"}}}
        r = mock.Mock(status_code=200, json=lambda: {"data": {"user": {
            "display_name": "تكنو تك", "follower_count": 16}}})
        with mock.patch.object(connect.requests, "get", return_value=r):
            out = connect.check_tiktok(cfg)
        self.assertTrue(out["connected"])
        self.assertEqual(out["account"], "تكنو تك")


if __name__ == "__main__":
    unittest.main()
