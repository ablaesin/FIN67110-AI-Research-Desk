#!/usr/bin/env python3
"""Local Lab 05 page: run the joined desk and display its saved final report."""
from __future__ import annotations

import html
import re
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).parent
RUNS = ROOT / "runs"


def page(body: str) -> bytes:
    return f"""<!doctype html><html><head><meta charset='utf-8'><title>FIN 67110 Desk</title>
<style>body{{max-width:900px;margin:2rem auto;font:16px/1.5 system-ui}}input{{font:inherit}}pre{{white-space:pre-wrap;background:#f4f6f8;padding:1rem}}</style></head>
<body><h1>FIN 67110 One Desk</h1>
<form method='post'>
<p><label>Ticker <input name='ticker' pattern='[A-Za-z]{{1,6}}' required></label></p>
<p><label>Peers, comma-separated <input name='peers' placeholder='MSFT,ORCL,CRM'></label></p>
<p><label>Official close <input name='price' type='number' min='0.01' step='0.01' placeholder='123.45'></label>
<label>Close date <input name='price_date' type='date'></label></p>
<p><label>Close source <input name='price_source' placeholder='LSEG Workspace export'></label></p>
<button>Run desk</button></form>
<p>For a saved ticker, ticker alone reuses its recorded peer and price inputs. For a new ticker, enter all four fields above. The page runs the fixed-order command and keeps the saved run when a part fails.</p>{body}</body></html>""".encode()


class Handler(BaseHTTPRequestHandler):
    def respond(self, status: int, body: str) -> None:
        self.send_response(status); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(page(body))

    def do_GET(self) -> None:
        query = parse_qs(urlparse(self.path).query); run = query.get("run", [""])[0]
        target = RUNS / run / "final_report.md"
        if run and re.fullmatch(r"[a-z0-9_-]+", run) and target.exists():
            self.respond(200, "<h2>Final report</h2><pre>" + html.escape(target.read_text(encoding="utf-8")) + "</pre>")
        else: self.respond(200, "")

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length", "0")); data = parse_qs(self.rfile.read(length).decode())
        ticker = data.get("ticker", [""])[0].upper()
        if not re.fullmatch(r"[A-Z]{1,6}", ticker): self.respond(400, "<p>Use a 1–6 letter ticker.</p>"); return
        peers = data.get("peers", [""])[0].upper().replace(" ", "")
        price = data.get("price", [""])[0]
        price_date = data.get("price_date", [""])[0]
        price_source = data.get("price_source", [""])[0]
        supplied = (peers, price, price_date, price_source)
        if any(supplied) and not all(supplied):
            self.respond(400, "<p>For a new ticker, enter peers, official close, close date, and close source together.</p>"); return
        command = [sys.executable, str(ROOT / "one_desk.py"), ticker]
        if all(supplied):
            try:
                if float(price) <= 0: raise ValueError
            except ValueError:
                self.respond(400, "<p>Official close must be a positive number.</p>"); return
            if not re.fullmatch(r"[A-Z]{1,6}(,[A-Z]{1,6})+", peers):
                self.respond(400, "<p>Enter at least two 1–6 letter peer tickers, separated by commas.</p>"); return
            command += ["--peers", peers, "--price", price, "--price-date", price_date, "--price-source", price_source]
        completed = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
        output = html.escape(completed.stdout + completed.stderr)
        latest = max(RUNS.glob(f"{ticker.lower()}-*"), default=None, key=lambda path: path.stat().st_mtime)
        link = f"<p><a href='/?run={latest.name}'>Open final report</a></p>" if latest and (latest / "final_report.md").exists() else ""
        self.respond(200 if completed.returncode == 0 else 500, f"<h2>Desk output</h2><pre>{output}</pre>{link}")


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 8000), Handler)
    print("Open http://127.0.0.1:8000")
    server.serve_forever()
