#!/usr/bin/env python3
"""Deadline Butler — a personal agent that lives on a Fly.io Sprite.

It keeps a persistent list of deadlines (free credits, hackathons,
subscriptions) on the Sprite's disk, wakes up to check what expires
soon, and files a reminder as a GitHub issue through a Sprites
connector. The GitHub token never enters the Sprite: the connector
gateway attaches it outside the sandbox.

Usage:
  butler.py check            # what expires in the next 48 hours?
  butler.py list             # everything, sorted by deadline
  butler.py add NAME ISO8601 # add a deadline
  butler.py remind REPO      # file a GitHub issue via the connector
  butler.py serve [PORT]     # tiny web UI with live countdowns
"""
import json, os, subprocess, sys, urllib.request
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
STORE = os.environ.get("BUTLER_STORE", os.path.join(HERE, "deadlines.json"))


def load():
    if os.path.exists(STORE):
        with open(STORE) as f:
            return json.load(f)
    return []


def save(items):
    with open(STORE, "w") as f:
        json.dump(items, f, indent=2, ensure_ascii=False)


def parse(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00"))


def enriched(items, now=None):
    now = now or datetime.now(timezone.utc)
    out = []
    for it in items:
        due = parse(it["due"])
        if due.tzinfo is None:
            due = due.replace(tzinfo=timezone.utc)
        hours = (due - now).total_seconds() / 3600
        out.append({**it, "hours_left": round(hours, 1),
                    "urgent": 0 <= hours <= 48, "overdue": hours < 0})
    return sorted(out, key=lambda x: x["hours_left"])


def human(hours):
    if hours < 0:
        return f"overdue by {-hours:.0f}h"
    if hours < 48:
        return f"{hours:.0f} hours left"
    return f"{hours/24:.1f} days left"


def summary(items):
    urgent = [i for i in items if i["urgent"]]
    overdue = [i for i in items if i["overdue"]]
    lines = []
    if overdue:
        lines.append("Already expired: " + ", ".join(i["name"] for i in overdue))
    if urgent:
        for i in urgent:
            lines.append(f"⚠️ {i['name']} — {human(i['hours_left'])}"
                         + (f" ({i['note']})" if i.get("note") else ""))
    if not lines:
        nxt = next((i for i in items if not i["overdue"]), None)
        lines.append("Nothing expires in the next 48 hours."
                     + (f" Next up: {nxt['name']} ({human(nxt['hours_left'])})." if nxt else ""))
    return "\n".join(lines)


def github_gateway():
    """Ask the Sprite for its GitHub connector gateway URL.

    Returns None outside a Sprite or when no connector is connected.
    The credential stays in Fly.io's control plane either way.
    """
    try:
        raw = subprocess.run(["sprite-env", "connectors", "find", "github"],
                             capture_output=True, text=True, timeout=20)
        data = json.loads(raw.stdout)
        conn = data.get("connector") or {}
        if data.get("match") == "connected":
            return conn.get("gateway_base_url")
    except Exception:
        pass
    return os.environ.get("GITHUB_GATEWAY_URL")


def remind(repo):
    items = enriched(load())
    text = summary(items)
    gw = github_gateway()
    if not gw:
        print("[no GitHub connector connected — printing instead]")
        print(text)
        return
    body = json.dumps({
        "title": f"⏰ Deadline Butler: {sum(i['urgent'] for i in items)} expiring within 48h",
        "body": text + "\n\nFiled by Deadline Butler, living on a Fly.io Sprite. "
                       "No GitHub token ever entered the sandbox.",
        "labels": ["deadline-butler"],
    }).encode()
    req = urllib.request.Request(
        f"{gw.rstrip('/')}/repos/{repo}/issues", data=body, method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/vnd.github+json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        issue = json.loads(r.read())
    print("Reminder filed:", issue.get("html_url"))


PAGE = """<!doctype html><meta charset=utf-8><title>Deadline Butler</title>
<style>body{font-family:system-ui;background:#10131a;color:#eee;max-width:640px;margin:40px auto;padding:0 16px}
.card{background:#1b2030;border-radius:12px;padding:14px 18px;margin:10px 0}
.urgent{border:2px solid #e8590c}.overdue{opacity:.45}
b{font-size:18px}.t{float:right;color:#ffb86b}</style>
<h1>⏰ Deadline Butler</h1><p>A personal agent living on a Fly.io Sprite.
It remembers every free credit and deadline so I don't have to.</p><div id=list></div>
<script>fetch('/api/check').then(r=>r.json()).then(d=>{
document.getElementById('list').innerHTML=d.items.map(i=>
`<div class="card ${i.urgent?'urgent':''} ${i.overdue?'overdue':''}">
<span class=t>${i.human}</span><b>${i.name}</b><br><small>${i.due} ${i.note||''}</small></div>`).join('')
+`<p>${d.summary.replaceAll('\\n','<br>')}</p>`})</script>"""


def serve(port):
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/api/check":
                items = enriched(load())
                for i in items:
                    i["human"] = human(i["hours_left"])
                payload = json.dumps({"items": items, "summary": summary(items)}).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
            else:
                payload = PAGE.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
        def log_message(self, *a):
            pass
    print(f"Deadline Butler serving on :{port}")
    HTTPServer(("0.0.0.0", port), H).serve_forever()


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    if cmd == "check":
        print(summary(enriched(load())))
    elif cmd == "list":
        for i in enriched(load()):
            print(f"{human(i['hours_left']):>18}  {i['name']}  ({i['due']})")
    elif cmd == "add":
        items = load()
        items.append({"name": sys.argv[2], "due": sys.argv[3],
                      "note": sys.argv[4] if len(sys.argv) > 4 else ""})
        save(items)
        print("Added:", sys.argv[2])
    elif cmd == "remind":
        remind(sys.argv[2])
    elif cmd == "serve":
        serve(int(sys.argv[2]) if len(sys.argv) > 2 else 8080)
    else:
        print(__doc__)
