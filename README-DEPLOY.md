# Majesty: put the bot and website online (free to start)

One app runs the paper-trading bot (6 strategies, $500 each, real prices) and serves the dashboard.
You open one link on any device. The bot keeps trading while your computer is off.

## Steps (about 20 minutes)
1. **GitHub:** create a free account at github.com, click New repository, name it `majesty`, make it Public.
   Click "uploading an existing file" and drag in everything from this folder (keep the `bot`, `static`
   and `tests` folders). Click Commit.
2. **Render:** create a free account at render.com using "Sign in with GitHub". Click New > Blueprint,
   choose the `majesty` repo, and click Apply. Wait for the build (3-5 minutes).
3. **Open your link:** Render shows a URL like `https://majesty-xxxx.onrender.com`. Open it.
   The dashboard fills in after the first price update (a minute or two).
4. **Keep it awake:** free services on Render sleep after 15 minutes without visitors, and a sleeping bot
   doesn't trade. Create a free account at uptimerobot.com, add a monitor of type HTTP(s) with your URL
   plus `/healthz`, and set it to check every 5 minutes.

## Know before you start
- **Free plan can reset the account.** Render's free plan has no permanent storage, so a restart
  (they happen a few times a month, and on every redeploy) wipes the bot's history and starts a fresh $500.
  Paid plans (from about $7/month) can add a disk that keeps it. Note your results before you go to bed.
- **Forex data can fail.** Yahoo often blocks cloud servers. If the forex rows under "Data feeds" show a red
  dot, crypto still trades normally. Tell me and I'll switch forex to a different data source.
- **Crypto data comes from Kraken** and forex from Yahoo, both fetched directly (no heavy libraries).
  If a feed shows red, the error text next to it says why.
- **Updating the app:** unzip the new version and drag everything into your GitHub repo again
  (Add file > Upload files), then Commit. Render redeploys by itself.
- Paper money only. Nothing here can place real trades.

## Run it on your own computer instead
    pip install -r requirements.txt
    python server.py        # then open http://localhost:8000
