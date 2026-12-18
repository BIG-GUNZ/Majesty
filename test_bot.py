import sys, unittest
sys.path.insert(0, ".")
import pandas as pd, yaml
from bot.broker import PaperBroker
from bot.risk import position_size
from bot.data import SyntheticFeed
from bot.backtest import run_backtest, summarize

TS = pd.Timestamp("2024-01-01", tz="UTC")

class T(unittest.TestCase):
    def test_round_trip_profit(self):
        b = PaperBroker(10000, 0, 0)
        b.open("X", 10, 100, TS); b.close("X", 110, TS)
        self.assertAlmostEqual(b.cash, 10100)

    def test_short_profit(self):
        b = PaperBroker(10000, 0, 0)
        b.open("X", -10, 100, TS); t = b.close("X", 90, TS)
        self.assertAlmostEqual(b.cash, 10100); self.assertAlmostEqual(t["pnl"], 100)

    def test_fees_and_slippage_cost_money(self):
        b = PaperBroker(10000, 10, 5)
        b.open("X", 10, 100, TS); b.close("X", 100, TS)
        self.assertLess(b.cash, 10000)

    def test_stop_hit(self):
        b = PaperBroker(10000, 0, 0)
        b.open("X", 10, 100, TS, stop=98, take_profit=104)
        t = b.check_exits("X", TS, {"open": 100, "high": 101, "low": 97, "close": 99})
        self.assertEqual(t["reason"], "stop"); self.assertAlmostEqual(t["exit"], 98)

    def test_stop_gap_fills_at_open(self):
        b = PaperBroker(10000, 0, 0)
        b.open("X", 10, 100, TS, stop=98)
        t = b.check_exits("X", TS, {"open": 95, "high": 96, "low": 94, "close": 95})
        self.assertAlmostEqual(t["exit"], 95)

    def test_risk_sizing(self):
        # risk 1% of 10k = 100; stop 2% of 100 = 2/unit -> 50 units, cap 25% = 25 units
        self.assertAlmostEqual(position_size(10000, 100, 0.02, 0.01, 1.0), 50)
        self.assertAlmostEqual(position_size(10000, 100, 0.02, 0.01, 0.25), 25)

    def test_backtest_runs_all_strategies(self):
        cfg = yaml.safe_load(open("config.yaml"))
        df = SyntheticFeed().fetch(2000)
        for name, params in [("sma_cross", {"fast": 20, "slow": 50}), ("rsi_reversion", {}), ("breakout", {})]:
            cfg["strategy"] = {"name": name, "params": params}
            broker, curve, _ = run_backtest(cfg, df, "S")
            s = summarize(cfg, broker, curve, df)
            self.assertGreater(s["final_equity"], 0)
            self.assertFalse(broker.positions)

    def test_per_instrument_settings(self):
        from bot.engine import build
        cfg = yaml.safe_load(open("config.yaml"))
        broker, eng = build(cfg)
        self.assertEqual(broker.costs["EURUSD=X"], (0.0002, 0.0001))
        self.assertEqual(eng.sym_risk["BTC/USD"]["stop_loss_pct"], 0.03)
        self.assertEqual(type(eng.strategies["BTC/USD"]).__name__, "Breakout")
        self.assertEqual(type(eng.strategies["EURUSD=X"]).__name__, "RSIReversion")

    def test_arena_leaderboard(self):
        from bot.arena import backtest_arena
        cfg = yaml.safe_load(open("config.yaml"))
        cfg["instruments"] = cfg["instruments"][:1] + cfg["instruments"][3:4]
        cfg["arena"]["contenders"] = cfg["arena"]["contenders"][:3]
        cfg["arena"]["min_trades"] = 5
        lb = backtest_arena(cfg, True, 800).leaderboard()
        self.assertEqual(len(lb["contenders"]), 3)
        self.assertIn("crypto", lb["best_by_market"]); self.assertIn("forex", lb["best_by_market"])
        for r in lb["contenders"]:
            self.assertIn("score", r); self.assertIn("forex", r["markets"])

    def test_lightweight_feeds_parse(self):
        import bot.data as D
        kr = {"error": [], "result": {"XXBTZUSD": [[1700000000 + 3600 * i, "1", "2", "0.5", "1.5", "1", "10", 5] for i in range(5)], "last": 1}}
        yf = {"chart": {"result": [{"timestamp": [1700000000, 1700003600], "indicators": {"quote": [{"open": [1, None], "high": [2, 2], "low": [1, 1], "close": [1.5, 1.6], "volume": [None, None]}]}}]}}
        orig = D._get_json
        try:
            D._get_json = lambda url, timeout=15: kr if "kraken" in url else yf
            a = D.CCXTFeed(exchange="kraken", symbol="BTC/USD").fetch(3)
            b = D.YFinanceFeed(symbol="EURUSD=X").fetch(10)
        finally:
            D._get_json = orig
        self.assertEqual(len(a), 3); self.assertEqual(list(a.columns), ["open", "high", "low", "close", "volume"])
        self.assertEqual(len(b), 1)  # the row with a missing price is dropped

if __name__ == "__main__":
    unittest.main()
