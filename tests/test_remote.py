"""Optional Firefox smoke test. Set OPENROOM_TEST_BROWSER=1 after Playwright installation."""
import os
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

import pytest

pytestmark = pytest.mark.skipif(os.getenv("OPENROOM_TEST_BROWSER") != "1", reason="Requires built Remote and Playwright Firefox")

def test_responsive_remote(tmp_path):
    from playwright.sync_api import expect, sync_playwright

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    address = f"http://127.0.0.1:{port}"
    server = subprocess.Popen([sys.executable,"-m","uvicorn","core.main:app","--port",str(port)],
                              env={**os.environ,"OPENROOM_DB":str(tmp_path/"remote.sqlite3"),
                                   "OPENROOM_CONFIG_DIR":str(tmp_path/"config")})
    try:
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                with urllib.request.urlopen(address,timeout=2) as response:
                    assert response.status == 200
                break
            except (urllib.error.URLError, TimeoutError):
                if server.poll() is not None:
                    pytest.fail(f"Remote exited during startup with code {server.returncode}")
                time.sleep(0.1)
        else:
            pytest.fail("Remote did not start")
        with sync_playwright() as p:
            browser = p.firefox.launch()
            page = browser.new_page(viewport={"width":1280,"height":850})
            errors = []
            page.on("pageerror",lambda error:errors.append(str(error)))
            page.goto(address)
            expect(page.get_by_role("heading",name="Your library")).to_be_visible()
            page.get_by_role("button",name="DSP Studio").click()
            page.get_by_role("button",name="Add filter").click()
            gain = page.get_by_role("spinbutton",name="gain",exact=True)
            gain.press("Control+a")
            gain.press("Backspace")
            expect(gain).to_have_value("")
            gain.press_sequentially("-3.5")
            expect(gain).to_have_value("-3.5")
            gain.fill("5")
            expect(page.get_by_text("5 dB", exact=True)).to_be_visible()
            page.get_by_role("textbox", name="Profile name").fill("Test profile")
            page.get_by_role("button",name="Save EQ profile").click()
            expect(page.get_by_text("Test profile",exact=True)).to_be_visible()
            page.get_by_role("button", name="Room Seating", exact=True).click()
            width = page.get_by_role("spinbutton",name="width (m)")
            width.fill("")
            expect(width).to_have_value("")
            width.press_sequentially("0.75")
            width.press("Tab")
            expect(width).to_have_value("0.75")
            position = page.get_by_role("spinbutton",name="From left (%)")
            position.fill("")
            expect(position).to_have_value("")
            position.press("Tab")
            expect(position).to_have_value("27")
            page.get_by_role("button", name="Add listening position").click()
            page.get_by_role("button", name="Add listening position").click()
            page.get_by_label("Upload Seat 1 sweep").set_input_files({
                "name":"null.txt", "mimeType":"text/plain", "buffer":b"20 80\n50 60\n100 80\n300 80",
            })
            page.get_by_label("Upload Seat 2 sweep").set_input_files({
                "name":"flat.txt", "mimeType":"text/plain", "buffer":b"20 70\n300 70",
            })
            expect(page.locator(".seatbest strong")).to_have_text("Seat 2")
            page.set_viewport_size({"width":360,"height":780})
            page.get_by_role("button",name="Toggle navigation").click()
            page.get_by_role("button",name="Signal Path",exact=True).click()
            expect(page.get_by_text("Unverified",exact=True)).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth") == 360
            assert not errors
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=5)
