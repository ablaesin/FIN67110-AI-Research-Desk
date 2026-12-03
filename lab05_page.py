#!/usr/bin/env python3
"""Local Lab 05 page: run the joined desk and display its saved final report."""
from __future__ import annotations

import html
import re
import shutil
import subprocess
import sys
import tempfile
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).parent
RUNS = ROOT / "runs"
ARTIFACTS = {
    "final_report.md", "verified_report.md", "report.md", "worksheet.md",
    "evidence.json", "nodes/research_analyst.json", "nodes/financial_analyst.json",
    "nodes/investment_advisor.json", "nodes/strategy_manager.json", "nodes/verifier.json",
}


def page(body: str) -> bytes:
    return f"""<!doctype html><html><head><meta charset='utf-8'><title>FIN 67110 Desk</title>
<style>body{{max-width:900px;margin:2rem auto;font:16px/1.5 system-ui}}input{{font:inherit}}pre{{white-space:pre-wrap;background:#f4f6f8;padding:1rem}}</style></head>
<body><h1>FIN 67110 One Desk</h1>
<form method='post' enctype='multipart/form-data'>
<p><label>Ticker <input name='ticker' pattern='[A-Za-z]{{1,6}}' required></label></p>
<p><label>Peers, comma-separated <input name='peers' placeholder='MSFT,ORCL,CRM'></label></p>
<p><label>Official close <input name='price' type='number' min='0.01' step='0.01' placeholder='123.45'></label>
<label>Close date <input name='price_date' type='date'></label></p>
<p><label>Close source <input name='price_source' placeholder='LSEG Workspace export'></label></p>
<p><label>Optional LSEG market-data file <input name='market_file' type='file' accept='.csv,.xlsx'></label></p>
<button>Run desk</button></form>
<p>For a saved ticker, ticker alone reuses recorded inputs. For a new ticker, enter peers and either the official close, date, and source together, or one LSEG file. The file must identify one ticker or RIC series and is deleted after the run.</p>{body}</body></html>""".encode()


def run_folder(name: str) -> Path | None:
    # Run timestamps use uppercase T and Z (for example, ampx-20261203T223027Z).
    if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
        return None
    candidate = RUNS / name
    return candidate if candidate.is_dir() else None


def verification_error(folder: Path) -> str | None:
    """Return the final-hook reason, or None only for a verified saved report."""
    report = folder / "final_report.md"
    if not report.exists():
        return "The final report was not created; an earlier stage stopped."
    checked = subprocess.run(
        [sys.executable, str(ROOT / "skills" / "spinoff-worksheet" / "report_hook.py"), str(report)],
        cwd=ROOT, text=True, capture_output=True,
    )
    if checked.returncode == 0:
        return None
    return (checked.stderr or checked.stdout or "The final-report verification failed.").strip()


def artifact_links(folder: Path) -> str:
    links = []
    for relative in sorted(ARTIFACTS):
        if (folder / relative).is_file():
            links.append(f"<li><a href='/?run={folder.name}&amp;file={relative}'>{html.escape(relative)}</a></li>")
    return "<h3>Saved intermediate results</h3><ul>" + "".join(links) + "</ul>" if links else ""


def run_view(folder: Path) -> str:
    error = verification_error(folder)
    artifacts = artifact_links(folder)
    if error:
        return (f"<h2>Run saved, but final verification failed</h2><pre>{html.escape(error)}</pre>"
                f"<p>The report is not presented as verified. Review the saved evidence and intermediate results below.</p>{artifacts}")
    report = (folder / "final_report.md").read_text(encoding="utf-8")
    return f"<h2>Verified final report</h2><pre>{html.escape(report)}</pre>{artifacts}"


def submitted_form(handler: BaseHTTPRequestHandler) -> tuple[dict[str, str], tuple[str, bytes] | None]:
    length = int(handler.headers.get("Content-Length", "0"))
    body = handler.rfile.read(length)
    content_type = handler.headers.get("Content-Type", "")
    if content_type.startswith("application/x-www-form-urlencoded"):
        return {key: values[0] for key, values in parse_qs(body.decode()).items()}, None
    if not content_type.startswith("multipart/form-data"):
        raise ValueError("Use a form submission with optional CSV/XLSX market data.")
    message = BytesParser(policy=policy.default).parsebytes(b"Content-Type: " + content_type.encode() + b"\r\n\r\n" + body)
    fields, upload = {}, None
    for part in message.iter_parts():
        name = part.get_param("name", header="content-disposition")
        if not name: continue
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if filename:
            if name == "market_file" and payload:
                upload = (Path(filename).name, payload)
        else:
            fields[name] = payload.decode("utf-8", errors="replace")
    return fields, upload


class Handler(BaseHTTPRequestHandler):
    def respond(self, status: int, body: str) -> None:
        self.send_response(status); self.send_header("Content-Type", "text/html; charset=utf-8"); self.end_headers(); self.wfile.write(page(body))

    def do_GET(self) -> None:
        query = parse_qs(urlparse(self.path).query); folder = run_folder(query.get("run", [""])[0])
        requested_file = query.get("file", [""])[0]
        if folder and requested_file in ARTIFACTS and (folder / requested_file).is_file():
            self.respond(200, f"<h2>{html.escape(requested_file)}</h2><pre>" +
                         html.escape((folder / requested_file).read_text(encoding="utf-8")) + "</pre>" +
                         f"<p><a href='/?run={folder.name}'>Return to run</a></p>")
        elif folder:
            self.respond(200, run_view(folder))
        else:
            self.respond(200, "")

    def do_POST(self) -> None:
        temporary = None
        temporary_directory = None
        try:
            data, upload = submitted_form(self)
            ticker = data.get("ticker", "").upper()
            if not re.fullmatch(r"[A-Z]{1,6}", ticker): self.respond(400, "<p>Use a 1–6 letter ticker.</p>"); return
            peers = data.get("peers", "").upper().replace(" ", "")
            price, price_date, price_source = data.get("price", ""), data.get("price_date", ""), data.get("price_source", "")
            manual = (price, price_date, price_source)
            if upload and any(manual): self.respond(400, "<p>Use either an LSEG file or a manual close, date, and source.</p>"); return
            if any(manual) and not all(manual): self.respond(400, "<p>Enter the manual close, date, and source together.</p>"); return
            if peers and not re.fullmatch(r"[A-Z]{1,6}(,[A-Z]{1,6})+", peers): self.respond(400, "<p>Enter at least two 1–6 letter peer tickers, separated by commas.</p>"); return
            command = [sys.executable, str(ROOT / "one_desk.py"), ticker]
            if peers: command += ["--peers", peers]
            if upload:
                suffix = Path(upload[0]).suffix.lower()
                if suffix not in {".csv", ".xlsx"}: self.respond(400, "<p>Market data must be a CSV or XLSX file.</p>"); return
                temporary_directory = Path(tempfile.mkdtemp(prefix="fin67110-market-"))
                temporary = temporary_directory / upload[0]
                temporary.write_bytes(upload[1])
                command += ["--market-file", str(temporary)]
            elif all(manual):
                try:
                    if float(price) <= 0: raise ValueError
                except ValueError:
                    self.respond(400, "<p>Official close must be a positive number.</p>"); return
                command += ["--price", price, "--price-date", price_date, "--price-source", price_source]
            completed = subprocess.run(command, cwd=ROOT, text=True, capture_output=True)
            output = html.escape(completed.stdout + completed.stderr)
            latest = max((path for path in RUNS.glob(f"{ticker.lower()}-*") if path.is_dir()), default=None, key=lambda path: path.stat().st_mtime)
            link = f"<p><a href='/?run={latest.name}'>Open run results</a></p>" if latest else ""
            self.respond(200 if completed.returncode == 0 else 500, f"<h2>Desk output</h2><pre>{output}</pre>{link}")
        except ValueError as error:
            self.respond(400, f"<p>{html.escape(str(error))}</p>")
        finally:
            if temporary_directory: shutil.rmtree(temporary_directory, ignore_errors=True)


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 8000), Handler)
    print("Open http://127.0.0.1:8000")
    server.serve_forever()
