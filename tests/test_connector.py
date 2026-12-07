import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "connectors" / "arena-social"))

from common import PublishLog  # noqa: E402

HOUR = 3600


class PublishLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.log = PublishLog(Path(self.tmp.name) / "log.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_min_gap_between_posts(self):
        self.log.record("a", "instagram", "x", now=1000)
        self.assertEqual(self.log.instagram_wait(3, 60, now=1000 + 10 * 60), 50 * 60)
        self.assertEqual(self.log.instagram_wait(3, 60, now=1000 + HOUR), 0)

    def test_daily_cap(self):
        for i in range(3):
            self.log.record(f"p{i}", "instagram", "x", now=i * 2 * HOUR)
        wait = self.log.instagram_wait(3, 60, now=6 * HOUR)
        self.assertEqual(wait, 24 * HOUR - 6 * HOUR)
        self.assertEqual(self.log.instagram_wait(3, 60, now=25 * HOUR), 0)

    def test_published_is_remembered_across_loads(self):
        self.log.record("a", "telegram", "17", now=5)
        again = PublishLog(self.log.path)
        self.assertEqual(again.published("a", "telegram")["ref"], "17")
        self.assertIsNone(again.published("a", "instagram"))


if __name__ == "__main__":
    unittest.main()


class LoginLockTest(unittest.TestCase):
    def test_one_attempt_then_wait(self):
        import os
        import sys
        import tempfile
        from pathlib import Path

        sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "connectors" / "arena-social"))
        with tempfile.TemporaryDirectory() as tmp:
            old = os.environ.get("ARENA_SOCIAL_HOME")
            os.environ["ARENA_SOCIAL_HOME"] = tmp
            try:
                import login
                self.assertEqual(login.locked_for(1000), 0)
                login.record_failure(1000)
                self.assertEqual(login.locked_for(1000 + 600), 3000)
                self.assertEqual(login.locked_for(1000 + 3600), 0)
                login.clear_failure()
                self.assertEqual(login.locked_for(1000), 0)
            finally:
                if old is None:
                    os.environ.pop("ARENA_SOCIAL_HOME")
                else:
                    os.environ["ARENA_SOCIAL_HOME"] = old
