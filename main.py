import argparse, logging, os, sys, yaml

def main():
    ap = argparse.ArgumentParser(description="Paper trading bot")
    ap.add_argument("command", choices=["backtest", "paper", "arena", "arena-backtest"])
    ap.add_argument("--config", default="config.yaml")
    ap.add_argument("--synthetic", action="store_true", help="backtest on fake data (offline test)")
    ap.add_argument("--bars", type=int, default=2000)
    args = ap.parse_args()
    cfg = yaml.safe_load(open(args.config))
    os.makedirs("logs", exist_ok=True)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler("logs/bot.log")])
    if args.command == "paper":
        from bot.runner import run_paper
        run_paper(cfg)
        return
    if args.command in ("arena", "arena-backtest"):
        from bot.arena import run_arena, backtest_arena
        if args.command == "arena":
            run_arena(cfg)
        else:
            logging.getLogger("bot").setLevel(logging.WARNING)
            backtest_arena(cfg, args.synthetic, args.bars).finish("arena.json")
        return
    from bot.backtest import run_backtest, summarize
    from bot.data import make_feed, SyntheticFeed
    logging.getLogger("bot").setLevel(logging.WARNING)
    insts = [{"source": "synthetic", "symbol": "SYNTH", "timeframe": "1h"}] if args.synthetic else cfg["instruments"]
    for inst in insts:
        df = make_feed(inst).fetch(args.bars)
        broker, curve, _ = run_backtest(cfg, df, inst["symbol"])
        print(f"\n=== {inst['symbol']} ({cfg['strategy']['name']}) ===")
        for k, v in summarize(cfg, broker, curve, df).items():
            print(f"{k:>16}: {v}")

if __name__ == "__main__":
    main()
