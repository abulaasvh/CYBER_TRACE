"""Playwright end-to-end smoke test for the static CYBERTRACE demo (frontend/out/).

Serves frontend/out/ over a local HTTP server, visits every route (including
/complaints/1, /complaints/50, /complaints/200), exercises all key interactions,
and fails on any console error, uncaught pageerror, or failed HTTP/network request.

Usage:
    scanner\\.venv\\Scripts\\python.exe scripts\\smoke_static_demo.py
"""

from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import sys
import threading

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT / "frontend" / "out"

ROUTES = [
    "/",
    "/complaints/",
    "/complaints/1/",
    "/complaints/50/",
    "/complaints/200/",
    "/graph/",
    "/campaigns/",
    "/investigation/",
    "/intelligence/",
    "/risk/",
    "/records/",
    "/verify/",
    "/reports/",
    "/how-it-works/",
]


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def main() -> None:
    if not OUT_DIR.exists():
        print(f"ERROR: {OUT_DIR} not found. Run npm run demo:build first.")
        sys.exit(1)

    handler = partial(QuietHandler, directory=str(OUT_DIR))
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    base_url = f"http://127.0.0.1:{port}"
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()

    console_errors: list[str] = []
    page_errors: list[str] = []
    failed_requests: list[str] = []

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            context = browser.new_context(accept_downloads=True)
            page = context.new_page()

            page.on(
                "console",
                lambda msg: console_errors.append(f"[{page.url}] {msg.text}")
                if msg.type == "error"
                else None,
            )
            page.on(
                "pageerror",
                lambda err: page_errors.append(f"[{page.url}] {err}"),
            )
            page.on(
                "response",
                lambda resp: failed_requests.append(
                    f"[{page.url}] HTTP {resp.status} {resp.url}"
                )
                if resp.status >= 400
                else None,
            )
            page.on(
                "requestfailed",
                lambda req: failed_requests.append(
                    f"[{page.url}] FAILED {req.url} ({req.failure})"
                ),
            )

            # 1. Visit every route and assert no error boundary & content rendered
            for route in ROUTES:
                page.goto(f"{base_url}{route}", wait_until="networkidle")
                body_text = page.inner_text("body")
                assert "Something went wrong in this demo view" not in body_text, (
                    f"Error boundary triggered on {route}"
                )
                assert "Application error" not in body_text, (
                    f"Application error on {route}"
                )
                print(f"  [OK] Route {route}")

            # 2. Guided Demo: Start & step through all 8 steps
            page.goto(f"{base_url}/", wait_until="networkidle")
            page.get_by_role("button", name="Start Guided Demo (8 Steps)").click()
            for step_idx in range(1, 9):
                tour = page.locator("aside[aria-label='Guided Demo Walkthrough']")
                tour.wait_for(state="visible")
                btn_name = "Finish" if step_idx == 8 else "Next"
                tour.get_by_role("button", name=btn_name).click()
                page.wait_for_timeout(200)
            print("  [OK] Guided Demo 8-step walkthrough")

            # 3. /complaints: Use sample file -> Confirm & Import -> Analyse selected
            page.goto(f"{base_url}/complaints/", wait_until="networkidle")
            page.get_by_role("button", name="Use sample file").click()
            page.get_by_text("Column Validation & Preview").wait_for(timeout=5000)
            page.get_by_role("button", name="Confirm & Import").click()
            page.get_by_text("imported").first.wait_for(timeout=5000)
            # Select first complaint checkbox and click Analyse selected
            checkboxes = page.locator("tbody input[type='checkbox']")
            checkboxes.first.check()
            page.get_by_role("button", name="Analyse selected").click()
            page.get_by_text("Extraction job").wait_for(timeout=5000)
            print("  [OK] /complaints: Use sample file, Confirm & Import, Analyse selected")

            # 4. /graph: wait for Cytoscape canvas & click a node and an edge
            page.goto(f"{base_url}/graph/", wait_until="networkidle")
            page.wait_for_function("() => Boolean(window.__cybertraceCy && window.__cybertraceCy.nodes().length > 0)")
            canvas = page.locator("canvas").last
            box = canvas.bounding_box()
            assert box is not None, "Graph canvas bounding box missing"

            node_pos = page.evaluate("""() => {
                const cy = window.__cybertraceCy;
                const n = cy.nodes().first();
                return n.renderedPosition();
            }""")
            page.mouse.click(box["x"] + node_pos["x"], box["y"] + node_pos["y"])
            page.wait_for_timeout(200)

            edge_pos = page.evaluate("""() => {
                const cy = window.__cybertraceCy;
                const e = cy.edges().first();
                return e.renderedMidpoint();
            }""")
            page.mouse.click(box["x"] + edge_pos["x"], box["y"] + edge_pos["y"])
            page.wait_for_timeout(200)
            print("  [OK] /graph: Cytoscape rendered, clicked a node and an edge")

            # 5. /investigation: Verify Integrity & Simulate Tampering
            page.goto(f"{base_url}/investigation/", wait_until="networkidle")
            page.get_by_role("button", name="Verify Integrity").click()
            page.get_by_text("Integrity verified").wait_for(timeout=5000)
            page.get_by_role("button", name="Simulate Tampering").click()
            page.get_by_text("Integrity alert").wait_for(timeout=5000)
            page.get_by_role("button", name="Restore Original Bytes").click()
            page.get_by_text("Integrity verified").wait_for(timeout=5000)
            print("  [OK] /investigation: Verify Integrity + Simulate Tampering")

            # 6. /risk: Untick a risk flag and confirm Verified Score appears
            page.goto(f"{base_url}/risk/", wait_until="networkidle")
            flag_boxes = page.locator("input[type='checkbox'][aria-label^='Confirm flag']")
            if flag_boxes.count() > 0:
                flag_boxes.first.click()
                page.get_by_text("Verified Score:").wait_for(timeout=5000)
                print("  [OK] /risk: Unticked risk flag & live-recomputed Verified Score")

            # 7. /verify: Confirm as Analyst -> Switch to Supervisor -> Approve for Notice
            page.goto(f"{base_url}/verify/", wait_until="networkidle")
            page.get_by_placeholder("Enter verification rationale").fill(
                "Verified fake investment scheme on invest-example.test during smoke test."
            )
            page.get_by_role("button", name="Accept AI (Confirm)").click()
            page.get_by_text("Saved: Confirmed").wait_for(timeout=5000)
            page.get_by_label("Actor Role").select_option("supervisor")
            page.get_by_role("button", name="Supervisor: Approve for Notice").click()
            page.get_by_text("Supervisor Approved").first.wait_for(timeout=5000)
            print("  [OK] /verify: Analyst confirm + Supervisor approve")

            # 8. /reports (client-side nav preserves in-memory demo state & supervisor role)
            page.get_by_role("link", name="8. Evidence & Notices").click()
            page.get_by_role("button", name="Verify Vault Integrity").wait_for(timeout=5000)
            page.get_by_role("button", name="Verify Vault Integrity").click()
            page.get_by_text("Vault Hash Chain Verified").wait_for(timeout=5000)
            page.get_by_role("button", name="Generate Draft PDF").click()
            page.get_by_text("Draft Notice Preview").wait_for(timeout=5000)

            with page.expect_download() as dl_csv:
                page.get_by_role("link", name="Download CSV").click()
            assert dl_csv.value.suggested_filename.endswith(".csv")

            with page.expect_download() as dl_xlsx:
                page.get_by_role("link", name="Download XLSX (with Red Flags Sheet)").click()
            assert dl_xlsx.value.suggested_filename.endswith(".xlsx")

            with page.expect_download() as dl_pdf:
                page.get_by_role("link", name="Download PDF").click()
            assert dl_pdf.value.suggested_filename.endswith(".pdf")
            print("  [OK] /reports: Vault check, Draft PDF generated, CSV/XLSX/PDF downloads")

            browser.close()
    finally:
        server.shutdown()

    if console_errors or page_errors or failed_requests:
        print("\nSMOKE TEST FAILED:")
        for e in console_errors:
            print("  CONSOLE ERROR:", e)
        for e in page_errors:
            print("  PAGE ERROR:", e)
        for e in failed_requests:
            print("  FAILED REQUEST:", e)
        sys.exit(1)

    print("\nPASS: Static demo Playwright smoke test passed with 0 console/page/network errors!")


if __name__ == "__main__":
    main()
