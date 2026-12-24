"""حالة المراجعة والكروت لازم تعيش بعد الريستارت (زي التوكنز)."""
from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ttstudio import statestore, store


class StateArchiveTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.arch = Path(self.tmp) / "arch"
        self.arch.mkdir()
        self.env = mock.patch.dict(os.environ, {"TT_ARCHIVE": "disk",
                                                "TT_ARCHIVE_DIR": str(self.arch)})
        self.env.start()
        self.data_dir = Path(self.tmp) / "data"
        self.data_dir.mkdir()
        self.patches = [
            mock.patch.object(store, "DATA", self.data_dir),
            mock.patch.object(store, "STATE_FILE", self.data_dir / "state.json"),
        ]
        for p in self.patches:
            p.start()
        statestore._last_push = 0.0

    def tearDown(self):
        for p in self.patches:
            p.stop()
        self.env.stop()

    def _wait_push(self):
        t = statestore._push_thread
        if t is not None:
            t.join(timeout=10)

    def test_round_trip_keeps_review_and_cards(self):
        data = store.load()
        data["review"]["proj-1"] = {"status": "تمت الموافقة", "at": "2026-12-24 16:17"}
        data["cards_ok"]["proj-1"] = {"ok": True, "at": "2026-12-24 16:17"}
        data["queue"].append({"id": "q1", "project": "proj-1", "status": "في طابور النشر"})
        statestore.save(data, force=True)
        self._wait_push()
        self.assertTrue((self.arch / "auth" / "state.json").exists())

        # الريستارت: القرص المؤقت ضاع
        store.STATE_FILE.unlink()
        back = statestore.restore()

        self.assertIn("review/proj-1", back)
        fresh = store.load()
        self.assertEqual(fresh["review"]["proj-1"]["status"], "تمت الموافقة")
        self.assertTrue(fresh["cards_ok"]["proj-1"]["ok"])
        self.assertEqual([i["id"] for i in fresh["queue"]], ["q1"])

    def test_local_newer_state_wins(self):
        data = store.load()
        data["review"]["proj-1"] = {"status": "تمت الموافقة", "at": "t1"}
        statestore.save(data, force=True)
        self._wait_push()

        cur = store.load()
        cur["review"]["proj-1"] = {"status": "مرفوض", "at": "t2"}
        with mock.patch.object(statestore, "_restoring", True):
            store.save(cur)

        back = statestore.restore()
        self.assertNotIn("review/proj-1", back)
        self.assertEqual(store.load()["review"]["proj-1"]["status"], "مرفوض")

    def test_no_archive_is_silent(self):
        with mock.patch.dict(os.environ, {"TT_ARCHIVE": ""}):
            self.assertFalse(statestore.save(store.load(), force=True))
            self.assertEqual(statestore.restore(), [])


if __name__ == "__main__":
    unittest.main()
