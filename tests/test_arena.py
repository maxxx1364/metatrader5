import copy
import json
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from arena import cards
from arena.report import parse_report
from arena.systems import evaluate, load_config, rank, score

FIXTURE = Path(__file__).parent / "fixtures" / "mt5_report_sample.html"
CRIT = load_config()["criteria"]
OK = {k: True for k in ("rules_defined", "codable", "no_repaint", "reproducible")}
GOOD_BT = {"profit_factor": 1.6, "max_drawdown_pct": 10, "recovery_factor": 3,
           "total_trades": 250, "years": 3}


def system(**tests):
    return {"id": "x", "name": "X", "stage1": dict(OK), "tests": tests}


class ReportTest(unittest.TestCase):
    def test_parses_utf16_mt5_report(self):
        m = parse_report(FIXTURE)
        self.assertEqual(m["profit_factor"], 1.5)
        self.assertEqual(m["max_drawdown_pct"], 11.2)
        self.assertEqual(m["total_trades"], 217)
        self.assertEqual(m["win_rate_pct"], 45.16)
        self.assertEqual(m["net_profit_pct"], 43.13)
        self.assertEqual(m["years"], 3.0)


class PersianReportTest(unittest.TestCase):
    def test_parses_persian_terminal_report(self):
        m = parse_report(FIXTURE.with_name("mt5_report_persian.html"))
        self.assertEqual(m["profit_factor"], 1.75)
        self.assertEqual(m["total_trades"], 1204)
        self.assertEqual(m["initial_deposit"], 3000.0)
        self.assertEqual(m["net_profit_pct"], 50.0)
        self.assertEqual(m["max_drawdown_pct"], 12.5)
        self.assertEqual(m["win_rate_pct"], 41.53)
        self.assertEqual(m["history_quality"], "99% تیکتهای واقعی")


class EvaluateTest(unittest.TestCase):
    def test_stage1_pending_and_rejected(self):
        s = system()
        s["stage1"]["codable"] = None
        self.assertEqual(evaluate(s, CRIT).status, "stage1")
        s["stage1"]["no_repaint"] = False
        self.assertEqual(evaluate(s, CRIT).status, "rejected_stage1")

    def test_full_path_to_approved(self):
        s = system()
        self.assertEqual(evaluate(s, CRIT).status, "stage2")
        s["tests"]["backtest"] = dict(GOOD_BT)
        self.assertEqual(evaluate(s, CRIT).status, "stage2")
        s["tests"]["out_of_sample"] = {"profit_factor": 1.4}
        self.assertEqual(evaluate(s, CRIT).status, "forward")
        s["tests"]["forward"] = {"profit_factor": 1.2, "max_drawdown_pct": 5, "weeks": 6}
        self.assertEqual(evaluate(s, CRIT).status, "approved")

    def test_weak_out_of_sample_is_conditional(self):
        s = system(backtest=dict(GOOD_BT), out_of_sample={"profit_factor": 1.15},
                   forward={"profit_factor": 1.1, "weeks": 5})
        self.assertEqual(evaluate(s, CRIT).status, "conditional")

    def test_high_drawdown_rejected_with_zero_score(self):
        s = system(backtest=dict(GOOD_BT, max_drawdown_pct=60))
        v = evaluate(s, CRIT)
        self.assertEqual(v.status, "rejected_stage2")
        self.assertEqual(score(s, v), 0)

    def test_ranking_puts_approved_first(self):
        approved = system(backtest=dict(GOOD_BT), out_of_sample={"profit_factor": 1.4},
                          forward={"profit_factor": 1.2, "weeks": 6})
        better_bt_only = system(backtest=dict(GOOD_BT, profit_factor=2.5))
        approved["id"], better_bt_only["id"] = "a", "b"
        entries = rank([better_bt_only, approved], CRIT)
        self.assertEqual([e.id for e in entries], ["a", "b"])


class InsufficientDataTest(unittest.TestCase):
    def test_short_backtest_is_not_rejected(self):
        s = system(backtest=dict(GOOD_BT, years=1.9))
        v = evaluate(s, CRIT)
        self.assertEqual(v.status, "stage2")
        self.assertTrue(v.warnings)


class CardsTest(unittest.TestCase):
    def test_all_cards_render(self):
        cfg = load_config()
        s = system(backtest=dict(GOOD_BT))
        entries = rank([s, copy.deepcopy(s) | {"id": "y"}], CRIT)
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp)
            cards.system_card(entries[0], cfg, out / "s.png")
            cards.leaderboard_cards(entries, cfg, out, "today")
            cards.prop_cards(cfg, out)
            self.assertEqual(len(list(out.glob("*.png"))), 6)


class PostsTest(unittest.TestCase):
    def test_launch_content_renders(self):
        from arena import posts

        content = Path(__file__).resolve().parent.parent / "content" / "launch.json"
        with tempfile.TemporaryDirectory() as tmp:
            made = posts.render_content(content, load_config(), Path(tmp), video=False)
            self.assertTrue(made)
            self.assertEqual(len(list(Path(tmp).glob("*/caption.txt"))), 9)


class FakeSession:
    def __init__(self):
        self.calls = []

    def post(self, url, data=None, files=None, timeout=None):
        method = url.rsplit("/", 1)[-1]
        self.calls.append((method, data, sorted((files or {}).keys())))

        class R:
            status_code = 200

            @staticmethod
            def json():
                return {"ok": True, "result": [{}] if method == "sendMediaGroup" else {}}
        return R()


class TelegramTest(unittest.TestCase):
    def setUp(self):
        import os
        self._env = dict(os.environ)
        os.environ["TELEGRAM_BOT_TOKEN"] = "123:test"
        os.environ["TELEGRAM_CHAT_ID"] = "@test_channel"

    def tearDown(self):
        import os
        os.environ.clear()
        os.environ.update(self._env)

    def test_album_with_long_caption_overflows_to_text(self):
        from arena import telegram as tg
        with tempfile.TemporaryDirectory() as tmp:
            imgs = []
            for i in range(3):
                p = Path(tmp) / f"slide-0{i}.png"
                Image.new("RGB", (10, 10)).save(p)
                imgs.append(p)
            fake = FakeSession()
            tg.send_photos(imgs, "خط\n" * 600, session=fake)
        methods = [c[0] for c in fake.calls]
        self.assertEqual(methods, ["sendMediaGroup", "sendMessage"])
        media = json.loads(fake.calls[0][1]["media"])
        self.assertLessEqual(len(media[0]["caption"]), tg.CAPTION_LIMIT)

    def test_video_post_uses_jpeg_thumbnail(self):
        from arena import telegram as tg
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "x.mp4").write_bytes(b"0")
            Image.new("RGB", (1080, 1350)).save(d / "cover.png")
            (d / "caption.txt").write_text("سلام", encoding="utf-8")
            fake = FakeSession()
            tg.publish_post_dir(d, session=fake)
        self.assertEqual(fake.calls[0][0], "sendVideo")
        self.assertEqual(fake.calls[0][2], ["thumbnail", "video"])

    def test_missing_config_is_clear_error(self):
        import os
        from arena import telegram as tg
        del os.environ["TELEGRAM_BOT_TOKEN"]
        with self.assertRaises(tg.TelegramError):
            tg.check(session=FakeSession())


if __name__ == "__main__":
    unittest.main()
