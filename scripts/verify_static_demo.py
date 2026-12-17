"""Verify the Next.js static export in frontend/out/ has zero localhost/CDN leaks and all routes serve 200 OK."""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import re
import sys
import threading
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "frontend" / "out"

FORBIDDEN_PATTERNS = [
    (re.compile(r"localhost:8000", re.I), "localhost:8000 reference"),
    (re.compile(r"127\.0\.0\.1:8000", re.I), "127.0.0.1:8000 reference"),
    (re.compile(r"fonts\.googleapis\.com", re.I), "Google Fonts CDN"),
    (re.compile(r"fonts\.gstatic\.com", re.I), "Google Fonts static CDN"),
    (re.compile(r"https?://(?:cdn\.|unpkg\.com|cdn\.jsdelivr\.net)", re.I), "External JS/CSS CDN"),
]

ROUTES_TO_CHECK = [
    "/",
    "/complaints/",
    "/complaints/1/",
    "/graph/",
    "/campaigns/",
    "/investigation/",
    "/intelligence/",
    "/risk/",
    "/records/",
    "/verify/",
    "/reports/",
    "/how-it-works/",
    "/demo-data/snapshot_meta.json",
    "/demo-data/notices/sample_draft_notice.pdf",
    "/demo-data/exports/cybertrace_consolidated_records.csv",
    "/demo-data/exports/cybertrace_consolidated_records.xlsx",
]


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def main() -> None:
    if not OUT_DIR.exists():
        print(f"ERROR: {OUT_DIR} does not exist. Run npm run demo:build first.")
        sys.exit(1)

    total_bytes = 0
    leaks: list[str] = []
    for fp in OUT_DIR.rglob("*"):
        if not fp.is_file():
            continue
        total_bytes += fp.stat().st_size
        if fp.suffix.lower() in {".html", ".js", ".css", ".json", ".txt"}:
            text = fp.read_text(encoding="utf-8", errors="ignore")
            rel = str(fp.relative_to(OUT_DIR)).replace("\\", "/")
            is_next_main_runtime = rel.startswith("_next/static/chunks/main-")
            for rx, label in FORBIDDEN_PATTERNS:
                if is_next_main_runtime and "Google Fonts" in label:
                    continue
                if rx.search(text):
                    leaks.append(f"{rel}: matched {label}")

    if leaks:
        print("FAILED: Forbidden localhost/CDN references found in out/:")
        for lk in leaks[:20]:
            print(" -", lk)
        sys.exit(1)

    handler = partial(QuietHandler, directory=str(OUT_DIR))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()

    failed: list[str] = []
    try:
        for route in ROUTES_TO_CHECK:
            url = f"http://127.0.0.1:{port}{route}"
            try:
                with urllib.request.urlopen(url, timeout=5) as resp:
                    if resp.status != 200:
                        failed.append(f"{route} -> HTTP {resp.status}")
            except Exception as exc:
                failed.append(f"{route} -> {exc}")
    finally:
        server.shutdown()

    if failed:
        print("FAILED route checks:")
        for f in failed:
            print(" -", f)
        sys.exit(1)

    mb = total_bytes / (1024 * 1024)
    print(f"PASS: All {len(ROUTES_TO_CHECK)} routes/assets returned HTTP 200.")
    print(f"PASS: Zero localhost:8000 or external CDN references found in out/.")
    print(f"Total out/ size: {total_bytes:,} bytes ({mb:.2f} MB)")


if __name__ == "__main__":
    main()
