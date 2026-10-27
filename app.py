import json
import os
import socket
import threading
import time

import redis
from flask import Flask, jsonify, request

app = Flask(__name__)

r = redis.Redis(host=os.getenv("REDIS_HOST", "redis"), port=6379, decode_responses=True)

HOST = socket.gethostname()  # inside Swarm this is the container ID
MAX_WINDOWS = 20
TTL = 5  # a window counts as "open" while its heartbeat is fresh
SERVICE_TIME = float(os.getenv("SERVICE_TIME_SECONDS", "5"))

_lock = threading.Lock()
_slot = None


def key(n):
    return f"window:{n}"


def claim_window():
    """Each running container takes the lowest free window number (1, 2, 3, ...).
    The number is a Redis key that expires unless the container keeps renewing it,
    so when a container is stopped its window closes by itself."""
    global _slot
    with _lock:
        if _slot is not None and r.get(key(_slot)) == HOST:
            r.expire(key(_slot), TTL)
            return _slot
        _slot = None
        for n in range(1, MAX_WINDOWS + 1):
            current = r.get(key(n))
            if current == HOST:
                r.expire(key(n), TTL)
                _slot = n
                return n
            if current is None and r.set(key(n), HOST, nx=True, ex=TTL):
                _slot = n
                return n
        return None


def heartbeat():
    while True:
        try:
            claim_window()
        except redis.RedisError:
            pass
        time.sleep(1.5)


threading.Thread(target=heartbeat, daemon=True).start()


def build_state():
    values = r.mget([key(n) for n in range(1, MAX_WINDOWS + 1)])
    served = r.hgetall("served")
    serving = r.mget([f"serving:{n}" for n in range(1, MAX_WINDOWS + 1)])
    windows = [
        {
            "number": n,
            "container": host,
            "served": int(served.get(str(n), 0)),
            "serving": int(serving[n - 1]) if serving[n - 1] else None,
        }
        for n, host in enumerate(values, start=1)
        if host
    ]
    recent = [json.loads(x) for x in r.lrange("recent", 0, 7)]
    return {
        "windows": windows,
        "recent": recent,
        "total": int(r.get("ticket_counter") or 0),
        "waiting": r.llen("waiting"),
        "me": {"container": HOST},
    }


@app.after_request
def headers(resp):
    # New TCP connection per request, so the Swarm routing mesh can pick another replica each time.
    resp.headers["Connection"] = "close"
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.errorhandler(redis.exceptions.RedisError)
def redis_down(_):
    return jsonify(error="The database is not reachable yet"), 503


@app.get("/api/state")
def api_state():
    return jsonify(build_state())


def serve_tickets():
    while True:
        try:
            window = claim_window()
            if window is None:
                time.sleep(1)
                continue
            item = r.blpop("waiting", timeout=1)
            if item is None:
                continue
            ticket = json.loads(item[1])
            number = ticket["number"]
            generation = r.get("queue_generation") or "0"
            r.set(f"serving:{window}", number)
            time.sleep(SERVICE_TIME)
            if r.get("queue_generation") != generation:
                r.delete(f"serving:{window}")
                continue
            pipe = r.pipeline()
            pipe.hincrby("served", str(window), 1)
            pipe.lpush("recent", json.dumps({"ticket": number, "window": window}))
            pipe.ltrim("recent", 0, 7)
            pipe.delete(f"serving:{window}")
            pipe.execute()
        except (redis.RedisError, ValueError, KeyError, json.JSONDecodeError):
            time.sleep(1)


threading.Thread(target=serve_tickets, daemon=True).start()


@app.post("/api/ticket")
def api_ticket():
    number = r.incr("ticket_counter")
    r.rpush("waiting", json.dumps({"number": number}))
    state = build_state()
    state["ticket"] = {"number": number, "window": None, "container": HOST}
    return jsonify(state)


@app.post("/api/reset")
def api_reset():
    r.delete(
        "ticket_counter",
        "served",
        "recent",
        "waiting",
        *[f"serving:{n}" for n in range(1, MAX_WINDOWS + 1)],
    )
    r.incr("queue_generation")
    return jsonify(ok=True)


@app.get("/healthz")
def healthz():
    return "ok"


@app.get("/")
def index():
    return PAGE


PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>City Bank ticket desk</title>
<style>
  :root {
    --bg: #f3f5f7; --panel: #ffffff; --ink: #14263a; --muted: #5b6b7c; --line: #d3dbe3;
    --open: #0e7c7b; --led: #ffb703; --ledbg: #1b2430;
    --mono: ui-monospace, "SF Mono", "Cascadia Mono", Consolas, monospace;
    --sans: "Segoe UI", system-ui, -apple-system, "Helvetica Neue", sans-serif;
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--ink); font-family: var(--sans); line-height: 1.5; }
  main { max-width: 1000px; margin: 0 auto; padding: 36px 20px 56px; }
  h1 { font-size: clamp(28px, 4.5vw, 42px); line-height: 1.1; margin: 0 0 8px; letter-spacing: -0.02em; }
  .sub { color: var(--muted); margin: 0 0 28px; max-width: 64ch; }
  h2 { font-size: 16px; margin: 0 0 4px; }
  .note { color: var(--muted); font-size: 14px; margin: 0 0 14px; }

  .windows { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr)); gap: 12px; margin-bottom: 28px; }
  .win { background: var(--ledbg); color: #fff; border-radius: 8px; padding: 14px 16px; border: 3px solid transparent; }
  .win.you { border-color: var(--led); }
  .win .name { font-size: 15px; opacity: .85; }
  .win .count { font-family: var(--mono); font-size: 40px; color: var(--led); font-variant-numeric: tabular-nums; line-height: 1.1; }
  .win .meta { font-size: 13px; opacity: .8; }
  .win .cid { font-family: var(--mono); font-size: 11px; opacity: .55; margin-top: 6px; }

  .grid { display: grid; grid-template-columns: 1fr 1fr; gap: 20px; }
  @media (max-width: 760px) { .grid { grid-template-columns: 1fr; } }
  .card { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; padding: 20px; }

  button { font: inherit; border-radius: 6px; padding: 11px 16px; cursor: pointer; border: 1px solid var(--ink); }
  button:focus-visible { outline: 3px solid var(--open); outline-offset: 2px; }
  .primary { background: var(--ink); color: #fff; }
  .secondary { background: #fff; color: var(--ink); }
  .actions { display: flex; flex-wrap: wrap; gap: 10px; margin-bottom: 18px; }

  .stub { border: 2px dashed var(--line); border-radius: 8px; padding: 14px 16px; min-height: 96px; }
  .stub .big { font-family: var(--mono); font-size: 36px; font-weight: 600; }
  .stub .go { font-size: 18px; }
  ul { list-style: none; padding: 0; margin: 0; }
  li { display: flex; justify-content: space-between; padding: 8px 0; border-bottom: 1px solid var(--line); font-variant-numeric: tabular-nums; }
  li:last-child { border-bottom: 0; }
  .status { color: #a33; font-size: 14px; min-height: 20px; margin-top: 12px; }
</style>
</head>
<body>
<main>
  <h1>City Bank ticket desk</h1>
  <p class="sub">Take a ticket and join the queue. An open window serves one customer at a time. Ticket numbers come from one shared database, so they never repeat.</p>

  <h2 id="wtitle">Open windows</h2>
  <p class="note">Each window is one running copy of the web service. More windows means more customers can be served at once.</p>
  <section class="windows" id="windows"></section>

  <div class="grid">
    <section class="card">
      <h2>Customer</h2>
      <p class="note">Total tickets issued today: <b id="total">0</b></p>
      <div class="actions">
        <button class="primary" id="take">Take a ticket</button>
        <button class="secondary" id="rush">Send 30 customers</button>
        <button class="secondary" id="reset">Reset everything</button>
      </div>
      <div class="stub" id="stub"><span class="go">Press "Take a ticket" to get your number.</span></div>
    </section>
    <section class="card">
      <h2>Recently served</h2>
      <p class="note">Newest first</p>
      <ul id="recent"></ul>
    </section>
  </div>
  <div class="status" id="status" role="status"></div>
</main>

<script>
const $ = id => document.getElementById(id);
let myWindow = null;

function render(s) {
  $('wtitle').textContent = 'Open windows: ' + s.windows.length;
  $('windows').innerHTML = s.windows.map(w => `
    <div class="win ${w.number === myWindow ? 'you' : ''}">
      <div class="name">Window ${w.number}</div>
      <div class="count">${w.served}</div>
      <div class="meta">${w.serving ? `serving ticket #${w.serving}` : 'available'}</div>
      <div class="cid">container ${w.container}</div>
    </div>`).join('');
  $('total').textContent = s.total;
  $('recent').innerHTML = s.recent.length
    ? s.recent.map(t => `<li><span>Ticket #${t.ticket}</span><span>Window ${t.window}</span></li>`).join('')
    : '<li><span>No customers yet</span><span></span></li>';
  $('status').textContent = s.waiting ? `${s.waiting} customer${s.waiting === 1 ? '' : 's'} waiting` : '';
}

async function call(path, method) {
  const res = await fetch(path, {method, cache: 'no-store'});
  const data = await res.json();
  if (!res.ok) throw new Error(data.error || 'request failed');
  return data;
}

async function take() {
  const s = await call('/api/ticket', 'POST');
  myWindow = null;
  $('stub').innerHTML = `<div class="big">Ticket #${s.ticket.number}</div><div class="go">Please wait. You are in the queue.</div>`;
  render(s);
}

async function refresh() {
  try { render(await call('/api/state', 'GET')); }
  catch (e) { $('status').textContent = 'Waiting for the service: ' + e.message; }
}

$('take').onclick = () => take().catch(e => $('status').textContent = e.message);
$('rush').onclick = async () => {
  $('rush').disabled = true;
  try { for (let i = 0; i < 30; i++) { await take(); await new Promise(r => setTimeout(r, 80)); } }
  catch (e) { $('status').textContent = e.message; }
  $('rush').disabled = false;
};
$('reset').onclick = async () => {
  if (!confirm('Reset all tickets and counters?')) return;
  $('reset').disabled = true;
  try {
    await call('/api/reset', 'POST');
    myWindow = null;
    $('stub').innerHTML = '<span class="go">Press "Take a ticket" to get your number.</span>';
    await refresh();
  } catch (e) {
    $('status').textContent = e.message;
  }
  $('reset').disabled = false;
};

refresh();
setInterval(refresh, 1000);
</script>
</body>
</html>
"""

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=5000)