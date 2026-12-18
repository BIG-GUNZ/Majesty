import logging, os, threading
import yaml
from flask import Flask, jsonify, send_from_directory
from bot.service import Service

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
cfg = yaml.safe_load(open(os.environ.get("CONFIG", "config.yaml")))
data_dir = os.environ.get("DATA_DIR", "data")
cfg["arena"]["state_file"] = os.path.join(data_dir, "arena_state.json")
svc = Service(cfg)
svc.thread = threading.Thread(target=svc.loop, daemon=True)
svc.thread.start()
logging.getLogger('bot').info('Bot thread started')

app = Flask(__name__, static_folder="static")

@app.route("/")
def index():
    return send_from_directory("static", "index.html")

@app.route("/api/state")
def state():
    r = jsonify(svc.snapshot()); r.headers["Cache-Control"] = "no-store"; return r

@app.route("/healthz")
def health():
    return "ok"

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8000)))
