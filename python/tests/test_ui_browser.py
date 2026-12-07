"""The settings page in a real browser (headless Chromium through Playwright), with the fake model.

Skipped when Playwright or its browser is not installed:
    pip install 'intelligent-model-router[browser]' && playwright install chromium
"""

from __future__ import annotations

import json
import threading
from pathlib import Path

import pytest

from intelligent_model_router.cli.page import launch_file
from intelligent_model_router.config import load_config
from intelligent_model_router.router import Router
from intelligent_model_router.ui.app import Settings
from intelligent_model_router.ui.server import Server

sync_api = pytest.importorskip("playwright.sync_api")
expect = sync_api.expect


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as err:  # noqa: BLE001 - the browser is an optional download
            pytest.skip(f"no browser for Playwright: {err}")
        yield b
        b.close()


@pytest.fixture
def site(tmp_path, monkeypatch):
    monkeypatch.setenv("IMR_ENGINE", "fake")
    env = {"IMR_CONFIG_HOME": str(tmp_path / "config"), "HOME": str(tmp_path / "home")}
    work = tmp_path / "work"
    work.mkdir()
    router = Router(config=load_config(use_files=False, env={}), cwd=work, env=env, log=False)
    srv = Server(Settings(work, env, router), port=0)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv, Path(env["IMR_CONFIG_HOME"]) / "config.json"
    srv.shutdown()
    srv.server_close()


def open_page(browser, url, **options):
    page = browser.new_page(**options)
    errors: list[str] = []
    page.on("console", lambda m: errors.append(m.text) if m.type in ("error", "warning") else None)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    page.wait_for_selector("#dots .dot")  # the sample prompts are scored: the page is fully drawn
    return page, errors


CONTRAST = """
(els) => {
  const rgb = (c) => c.match(/[\\d.]+/g).slice(0, 3).map(Number);
  const lum = ([r, g, b]) => {
    const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  };
  const ratio = (a, b) => {
    const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p);
    return (x + 0.05) / (y + 0.05);
  };
  return els.filter((el) => !el.classList.contains("narrow")).map((el) => {
    const s = getComputedStyle(el);
    return ratio(rgb(s.color), rgb(s.backgroundColor));
  });
}
"""


@pytest.mark.parametrize("scheme", ["light", "dark"])
def test_both_themes_draw_without_errors_and_label_text_is_readable(browser, site, scheme):
    srv, _ = site
    page, errors = open_page(browser, srv.url, color_scheme=scheme, viewport={"width": 1360, "height": 900})
    assert page.locator("#profiles [role=radio][aria-checked=true]").inner_text().startswith("Balanced")
    assert page.locator(".seg").count() == 4 and page.locator("[role=slider]").count() == 3
    ratios = page.locator(".seg").evaluate_all(CONTRAST)
    assert ratios and min(ratios) >= 4.5, ratios  # bold 13px text on each model's colour
    assert errors == []
    page.close()


def test_keyboard_moves_a_line_and_saving_writes_the_file(browser, site):
    srv, user_file = site
    page, errors = open_page(browser, srv.url, viewport={"width": 1360, "height": 900})
    handle = page.locator("[role=slider]").nth(1)  # between sonnet and opus
    before = float(handle.get_attribute("aria-valuenow"))
    handle.focus()
    # The ring is drawn round the value above the handle, where the eye already is.
    assert handle.locator(".handle-value").evaluate("(el) => getComputedStyle(el).outlineStyle") == "solid"
    for _ in range(5):
        page.keyboard.press("ArrowLeft")
    after = float(handle.get_attribute("aria-valuenow"))
    assert after == pytest.approx(before - 0.05, abs=0.001)
    page.keyboard.press("Shift+ArrowRight")  # five points at a time
    assert float(handle.get_attribute("aria-valuenow")) == pytest.approx(before, abs=0.001)
    page.keyboard.press("ArrowLeft")
    final = float(handle.get_attribute("aria-valuenow"))

    page.wait_for_selector("#savebar:not([hidden])")
    page.keyboard.press("Control+s")
    page.wait_for_selector("#review-dialog[open]")
    assert "tiers" in page.inner_text("#review-changes")
    assert not user_file.exists()  # nothing is written before Save
    page.click("#review-save")
    page.wait_for_selector("#toast:not([hidden])")
    saved = json.loads(user_file.read_text())
    assert "tiers" in saved
    assert page.locator("#savebar").is_hidden()
    assert float(page.locator("[role=slider]").nth(1).get_attribute("aria-valuenow")) == pytest.approx(final)

    page.click("#toast-undo")
    expect(page.locator("#toast-text")).to_contain_text("Undone")
    assert "tiers" not in json.loads(user_file.read_text())
    assert errors == []
    page.close()


def test_a_file_changed_outside_the_page_is_not_overwritten(browser, site):
    srv, user_file = site
    page, _ = open_page(browser, srv.url, viewport={"width": 1360, "height": 900})
    page.locator("#profiles [role=radio]").nth(2).click()  # Save money
    user_file.parent.mkdir(parents=True, exist_ok=True)
    user_file.write_text(json.dumps({"profile": "max-savings"}))  # imr config set, meanwhile
    page.click("#review")
    page.wait_for_selector("#review-dialog[open]")
    page.click("#review-save")
    page.wait_for_selector("#review-reload:not([hidden])")
    assert "changed outside this page" in page.inner_text("#review-error")
    assert json.loads(user_file.read_text()) == {"profile": "max-savings"}
    page.click("#review-reload")
    expect(page.locator("#review-dialog")).not_to_have_attribute("open", "")
    expect(page.locator("#profiles [role=radio][aria-checked=true]")).to_contain_text("Max savings")
    expect(page.locator("#savebar")).to_be_hidden()  # the page's edits were dropped for the file's
    page.close()


def test_try_a_prompt_with_a_rule(browser, site):
    srv, _ = site
    page, errors = open_page(browser, srv.url, viewport={"width": 1360, "height": 900})
    page.click("#add-rule")
    rule = page.locator("#rules li").first
    rule.locator("input").first.fill("lock-free")
    rule.locator("select").last.select_option("fable")
    page.fill("#try-text", "Design a lock-free queue")
    page.keyboard.press("Control+Enter")
    expect(page.locator("#try-result")).to_contain_text("fable")
    assert "rule" in page.inner_text("#try-result").lower()
    assert errors == []
    page.close()


def test_a_phone_sized_window_has_no_sideways_scroll(browser, site):
    srv, _ = site
    page, errors = open_page(browser, srv.url, viewport={"width": 390, "height": 844}, is_mobile=True)
    assert page.evaluate("document.documentElement.scrollWidth") <= 390
    assert errors == []
    page.close()


def test_the_launch_file_leads_to_the_page(browser, site, tmp_path):
    srv, _ = site
    page = browser.new_page()
    page.goto(launch_file(srv.url, tmp_path).as_uri())
    page.wait_for_url(srv.url)
    page.wait_for_selector("#dots .dot")
    page.close()
