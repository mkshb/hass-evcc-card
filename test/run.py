#!/usr/bin/env python3
"""Headless render + interaction tests for evcc-card against the mock hass.

Usage:  python3 test/run.py [--headed] [--only NAME] [--browser chromium|webkit]
Serves the repo root over HTTP, opens test/harness.html in the browser, renders
every card mode (light + dark, screenshots in test/out/) and runs interaction
scenarios that assert on the recorded service calls. Exit code 1 on failure.

Browsers: chromium (default; Android WebView and desktop Chrome/Edge) and webkit
(Playwright's WebKit build: the engine of Safari and of the WKWebView the iOS
companion app renders the frontend in). The WebKit run is functional only, its
screenshots go to test/out/webkit/ and are not compared with images/ (text
rendering differs between engines).
"""
import argparse, datetime, http.server, json, math, os, re, socketserver, subprocess, sys, threading, time, urllib.parse
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape as xml_escape

ROOT = Path(__file__).resolve().parent.parent
OUT  = ROOT / "test" / "out"
MODES = ["loadpoint", "compact", "battery", "optimizer", "forecast", "vehicle", "site", "flow", "grid", "stats", "plan", "repeatplan", "priority", "debug"]
# What a mode needs beyond its name to show anything: the vehicle mode shows one
# vehicle per card, the loadpoint, compact and plan modes one charge point, and
# each asks which one when it is not told.
MODE_CONFIG = {"vehicle": {"vehicle": "ex30"}, "loadpoint": {"loadpoint": "openwb"},
               "compact": {"loadpoint": "openwb"}, "plan": {"loadpoint": "openwb"}}


def mode_config(mode, **extra):
    return {"mode": mode, **MODE_CONFIG.get(mode, {}), **extra}

# The browser clock is frozen at the capture time of the fixtures so every run
# renders the same pixels (hour labels, plan times, "current month"). Timezone
# and locale match the instance the fixtures came from.
# Browser: EVCC_CHROMIUM=<path> overrides, EVCC_CHROMIUM=bundled forces Playwright's own
# Chromium (`playwright install chromium`, what CI uses); otherwise the system Chromium
# (Debian) when present, else the bundled one.
_chromium = os.environ.get("EVCC_CHROMIUM") or ("/usr/bin/chromium" if os.path.exists("/usr/bin/chromium") else None)
BROWSER = {} if _chromium in (None, "bundled") else {"executable_path": _chromium}
BROWSERS = ("chromium", "webkit")


def launch(p, name="chromium", headed=False):
    """Launch the engine under test. The Chromium flags are Chromium-only (WebKit
    rejects unknown arguments); locale and timezone come from the context anyway."""
    if name == "webkit":
        return p.webkit.launch(headless=not headed)
    return p.chromium.launch(**BROWSER, headless=not headed, args=["--no-sandbox", "--lang=de-DE"])

# With an explicit offset: a naive time would be read in the host's timezone,
# i.e. 13:00 UTC on a CI runner instead of 13:00 Berlin.
FIXED_TIME = "2026-09-18T13:00:00+02:00"
TIMEZONE   = "Europe/Berlin"
LOCALE     = "de-DE"


class Quiet(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw): super().__init__(*a, directory=str(ROOT), **kw)
    def log_message(self, *a): pass


class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    daemon_threads = True


def serve():
    srv = Server(("127.0.0.1", 0), Quiet)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, srv.server_address[1]


def card_version():
    m = re.search(r'EVCC_CARD_VERSION\s*=\s*"([^"]+)"', (ROOT / "dist" / "evcc-card.js").read_text(encoding="utf-8"))
    return m.group(1) if m else "?"


class T:
    """Collects check results and writes report.md / report.json / junit.xml."""
    def __init__(self, suite="evcc-card tests", browser="chromium", frozen_time=FIXED_TIME):
        self.suite, self.browser, self.results, self.started, self.section = suite, browser, [], time.time(), ""
        self.frozen_time = frozen_time   # None for a run on the live clock (test/e2e.py)
        self.durations = {}              # group -> seconds, for the report
    def group(self, title):        self.section = title; print(f"\n[{title}]")
    def ok(self, name, detail=""):   self._add(True, name, detail);  print(f"  PASS {name}" + (f"  ({detail})" if detail else ""))
    def fail(self, name, detail=""): self._add(False, name, detail); print(f"  FAIL {name}  {detail}")
    def check(self, cond, name, detail=""): (self.ok if cond else self.fail)(name, detail)
    def _add(self, ok, name, detail): self.results.append({"ok": ok, "section": self.section, "name": name, "detail": str(detail)[:500]})
    @property
    def failed(self): return [r for r in self.results if not r["ok"]]

    def write_reports(self, out, screenshots=()):
        out = Path(out); out.mkdir(parents=True, exist_ok=True)
        passed, failed = len(self.results) - len(self.failed), len(self.failed)
        meta = {"suite": self.suite, "browser": self.browser, "card_version": card_version(), "run_at": datetime.datetime.now().isoformat(timespec="seconds"),
                "duration_s": round(time.time() - self.started, 1), "group_durations_s": self.durations, "fixed_browser_time": self.frozen_time, "passed": passed, "failed": failed}
        (out / "report.json").write_text(json.dumps({**meta, "results": self.results, "screenshots": [str(s) for s in screenshots]}, indent=1, ensure_ascii=False))
        lines = [f"# {self.suite}", "",
                 f"**{'FAILED' if failed else 'PASSED'}**: {passed} passed, {failed} failed", "",
                 f"- Card version: {meta['card_version']}", f"- Browser: {self.browser}", f"- Run at: {meta['run_at']} ({meta['duration_s']} s)"]
        lines += [f"- Browser clock frozen at: {self.frozen_time} {TIMEZONE}"] if self.frozen_time else ["- Browser clock: live"]
        lines += [""]
        if failed:
            lines += ["## Failures", ""] + [f"- **{r['section']}** / {r['name']}" + (f": {r['detail']}" if r['detail'] else "") for r in self.failed] + [""]
        lines += ["## All checks", "", "| Result | Section | Check | Detail |", "|---|---|---|---|"]
        # (no backslashes inside f-string expressions: Debian's Python 3.11 rejects them)
        cell = lambda v: str(v).replace("|", "&#124;")
        lines += [f"| {'PASS' if r['ok'] else 'FAIL'} | {cell(r['section'])} | {cell(r['name'])} | {cell(r['detail'])} |" for r in self.results]
        if screenshots:
            lines += ["", "## Screenshots", ""] + [f"- {s}" for s in screenshots]
        (out / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
        cases = "".join(
            f'  <testcase classname="{xml_escape(r["section"] or self.suite)}" name="{xml_escape(r["name"])}">'
            + (f'<failure message="{xml_escape(r["detail"])}"/>' if not r["ok"] else "") + "</testcase>\n" for r in self.results)
        (out / "junit.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<testsuite name="{xml_escape(self.suite)}" tests="{len(self.results)}" failures="{failed}" time="{meta["duration_s"]}">\n{cases}</testsuite>\n', encoding="utf-8")
        return out / "report.md"


# Pages are reused: one context per browser, a page taken from the pool by
# new_page() and handed back by done(). A fresh context per test cost a context
# start and a cold load of the bundle every time; within one context the bundle
# comes from the HTTP cache and V8 keeps its compiled code. done() navigates to
# about:blank, so no card, timer or listener of a test outlives it.
_pools = {}


def new_page(browser, width=480, height=900):
    pool = _pools.get(id(browser))
    if pool is None:
        ctx = browser.new_context(viewport={"width": width, "height": height}, timezone_id=TIMEZONE, locale=LOCALE)
        ctx.route("**/favicon.ico", lambda r: r.fulfill(status=204))
        pool = _pools[id(browser)] = {"ctx": ctx, "free": []}
    page = pool["free"].pop() if pool["free"] else pool["ctx"].new_page()
    page._evcc_pool = pool
    page.set_viewport_size({"width": width, "height": height})
    page.clock.set_fixed_time(FIXED_TIME)
    return page


def done(page):
    """Hands a test's page back to the pool: the listeners open_card attached
    removed, the browser storage of the harness emptied (the pages of a pool
    share it, and the card keeps its vehicle pictures there), the document
    replaced by about:blank."""
    for event, fn in getattr(page, "_evcc_listeners", []):
        page.remove_listener(event, fn)
    page._evcc_listeners = []
    try: page.evaluate("localStorage.clear()")
    except Exception: pass
    page.goto("about:blank")
    page._evcc_pool["free"].append(page)


def open_card(page, port, config=None, mode=None, dark=False, width=400, lang="de", ws=True, set=None, disable=None,
              rename=None, attrs=None, tariff=None, second=None, wsname=None, admin=True, drop=None,
              vehicle_device=True, optimizer=False, battery_ext=False, optimize=False, caps_version=None, caps_late=0, dynamic=False,
              automatic=None, move=None, energy_history=False):
    q = {"w": width, "lang": lang}
    if energy_history: q["eh"] = 1 if energy_history is True else energy_history
    if dynamic: q["dyn"] = 1 if dynamic is True else dynamic
    if caps_version: q["capsver"] = caps_version
    if caps_late: q["capslate"] = caps_late
    if optimizer: q["optimizer"] = 1 if optimizer is True else optimizer
    if battery_ext: q["battext"] = 1
    if optimize: q["optimize"] = 1
    if automatic: q["automatic"] = automatic
    if move: q["move"] = json.dumps(move)
    if not ws: q["ws"] = 0
    if not admin: q["admin"] = 0
    if drop: q["drop"] = ",".join(drop)
    if not vehicle_device: q["vd"] = 0
    if set:     q["set"] = ",".join(f"{k}:{v}" for k, v in set.items())
    if attrs:   q["attrs"] = json.dumps(attrs)
    if disable: q["disable"] = ",".join(disable)
    if rename:  q["rename"] = f"{rename[0]}:{rename[1]}"
    if tariff:  q["tariff"] = tariff
    if second:  q["second"] = json.dumps(second)
    if wsname:  q["wsname"] = wsname
    q["config"] = json.dumps(config if config is not None else mode_config(mode or "loadpoint"))
    if dark: q["dark"] = 1
    errors = []
    listeners = [("pageerror", lambda e: errors.append(f"pageerror: {e}")),
                 ("console",   lambda m: errors.append(f"console.{m.type}: {m.text}") if m.type == "error" else None),
                 ("response",  lambda r: errors.append(f"http {r.status}: {r.url}") if r.status >= 400 else None)]
    for event, fn in listeners:
        page.on(event, fn)
    page._evcc_listeners = getattr(page, "_evcc_listeners", []) + listeners
    page.goto(f"http://127.0.0.1:{port}/test/harness.html?{urllib.parse.urlencode(q)}")
    page.wait_for_function("window.__ready && window.__ready()", timeout=10000)
    settle(page)   # debounced render + capability probe + first WS fetches
    return errors


def settle(page):
    """Wait until the card is idle: no short timer or fetch pending and its DOM
    unchanged for 50 ms (window.__settle in harness.html). Replaces a fixed pause
    after anything that makes the card render."""
    if not page.evaluate("window.__settle()"):
        raise TimeoutError("card did not settle within 8 s")


def svc(page):
    return page.evaluate("window.__hass.serviceCalls")


def in_card(sel):
    return f"evcc-card {sel}"


def push_states(page, sets=None):
    """An update from HA: the given states (entity id: state), the PV power one
    up so there is always a change, then the render it starts, at once."""
    page.evaluate("""(sets) => { const st = { ...window.__hass.states };
        const id = 'sensor.evcc_pv_power'; st[id] = { ...st[id], state: String(Number(st[id].state) + 1) };
        for (const [k, v] of Object.entries(sets)) st[k] = { ...st[k], state: v };
        window.__hass.states = st; const c = window.__card; c.hass = { ...window.__hass, states: st };
        c._lastRenderKey = null; c._render(); }""", sets or {})
    page.wait_for_timeout(200)


def render_smoke(browser, port, t):
    t.group("render - all modes, light + dark")
    for mode in MODES:
        for dark in (False, True):
            page = new_page(browser, 480, 900)
            # The optimizer mode draws a plan only with a result to draw: the
            # recorded one, at the time it was recorded (see optimizer_mode).
            extra = {}
            if mode == "optimizer":
                page.clock.set_fixed_time(OPT_TIME)
                extra = {"optimizer": "plan"}
            errors = open_card(page, port, config=mode_config(mode), dark=dark, **extra)
            has_card = page.locator(in_card("ha-card")).count() > 0
            name = f"render {mode}{' dark' if dark else ''}"
            shot = OUT / f"{mode}{'-dark' if dark else ''}.png"
            page.locator("#host").screenshot(path=str(shot))
            t.check(has_card and not errors, name, "; ".join(errors)[:300])
            if mode == "optimizer":
                t.check(page.locator(in_card(".opt-chart")).count() == 1, f"optimizer{' dark' if dark else ''}: the plan, not a note")
            if mode == "stats" and not dark:
                bars = page.locator(in_card(".evcc-chart-wrap svg rect")).count()
                t.check(bars > 0, "stats: bar chart rendered from sessions", f"{bars} bars")
                t.check(page.locator(in_card(".stats-chart-loading")).count() == 0, "stats: no loading placeholder left")
            done(page)

    # The stylesheet is parsed once per page and adopted by every card, so a
    # render carries no <style> element and two cards share the same sheet.
    t.group("render - one shared stylesheet")
    page = new_page(browser, 480, 1200)
    errors = open_card(page, port, mode="loadpoint")
    sheets = page.evaluate("""() => {
      const a = window.__card, root = a.shadowRoot;
      const b = document.createElement('evcc-card');
      b.setConfig({ mode: 'site' }); document.getElementById('host').appendChild(b); b.hass = window.__hass;
      return new Promise(res => setTimeout(() => res({
        adopted: root.adoptedStyleSheets.length,
        inline:  root.querySelectorAll('style').length,
        shared:  b.shadowRoot.adoptedStyleSheets[0] === root.adoptedStyleSheets[0],
        rules:   root.adoptedStyleSheets[0]?.cssRules.length ?? 0,
        styled:  getComputedStyle(root.querySelector('.card-content')).paddingLeft,
      }), 600));
    }""")
    t.check(sheets["adopted"] == 1 and sheets["inline"] == 0, "a rendered card adopts one sheet and inlines no <style>", json.dumps(sheets))
    t.check(sheets["shared"] and sheets["rules"] > 100, "a second card shares the same parsed sheet", json.dumps(sheets))
    t.check(sheets["styled"] == "16px" and not errors, "the adopted sheet styles the card", json.dumps(sheets))
    # A re-render keeps the one sheet, it is not adopted twice.
    page.evaluate("() => { const c = window.__card; c._lastRenderKey = null; c._render(); c._render(); }")
    t.check(page.evaluate("window.__card.shadowRoot.adoptedStyleSheets.length") == 1, "re-renders keep a single adopted sheet")
    done(page)

    # A sensor without a value (evcc not reached) reads as nothing, not as 0 %
    # or NaN: the charge levels, the temperature of the heat pump and the
    # charging power, in every mode that shows them.
    t.group("render - values that are not there")
    gone = {"sensor.evcc_battery_soc": "unavailable", "sensor.evcc_openwb_vehicle_soc": "unavailable",
            "sensor.evcc_wp_vehicle_soc": "unknown", "sensor.evcc_openwb_charge_power": "unavailable"}
    text = lambda page: page.evaluate("window.__card.shadowRoot.textContent.replace(/\\s+/g, ' ')")
    for mode, bad, extra in (
            ("loadpoint", ["NaN", "56 %"], lambda p: p.locator(in_card('[data-live-type="soc-pct"]')).inner_text().strip().startswith("–")
                                                  and p.locator(in_card(".power-value")).inner_text().strip().startswith("–")),
            ("battery",   ["NaN", " von "], lambda p: p.locator(in_card(".batt-status-soc")).inner_text().strip() == "–"),
            ("flow",      ["NaN", " 0 % ", " 0 °C"], None),
            ("grid",      ["NaN", " · 0 %", " · 0 °C"], None),
            ("site",      ["NaN", " – 0 %", " – 0 °C"], None)):
        page = new_page(browser, 480, 1800)
        cfg = {"mode": mode, "loadpoint": "openwb"} if mode == "loadpoint" else {"mode": mode}
        errors = open_card(page, port, config=cfg, set=gone, battery_ext=(mode == "battery"))
        page.evaluate("() => window.__card._updateLiveValues()")
        txt = text(page)
        found = [b for b in bad if b in txt]
        t.check(not errors and not found and (extra is None or extra(page)),
                f"{mode}: a missing value shows no 0 % and no NaN", f"{found} {'; '.join(errors)[:120]} {txt[:240]}")
        done(page)

    # A lifetime counter without a number reads as a dash, not 0,0 kWh; a
    # missing counter keeps its row hidden.
    t.group("render - energy totals without a value")
    page = new_page(browser, 480, 1800)
    errors = open_card(page, port, config={"mode": "site"}, set={"sensor.evcc_pv_0_energy": "unavailable", "sensor.evcc_pv_energy": "unavailable"})
    rows = page.evaluate("""() => [...window.__card.shadowRoot.querySelectorAll('.site-row')]
      .filter(r => r.dataset.moreInfo && /_energy$/.test(r.dataset.moreInfo)).map(r => r.querySelector('.site-row-pw').textContent.trim())""")
    t.check(not errors and rows == ["–"], "an unavailable counter shows a dash", f"{rows} {errors}")
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "site"})
    rows = page.evaluate("""() => [...window.__card.shadowRoot.querySelectorAll('.site-row')]
      .filter(r => r.dataset.moreInfo && /_energy$/.test(r.dataset.moreInfo)).map(r => r.querySelector('.site-row-pw').textContent.trim())""")
    t.check(len(rows) == 1 and rows[0].endswith(" kWh") and rows[0] != "0,0 kWh" and rows[0] != "0.0 kWh", "a counter with a value shows it in kWh", str(rows))
    done(page)

    # evcc's battery_energy is what the battery gave, battery_return_energy what
    # it took in. ha-evcc creates both disabled, so the test enables them.
    page = new_page(browser, 480, 1800)
    errors = open_card(page, port, config={"mode": "site"})
    page.evaluate("""() => { const h = window.__hass, states = { ...h.states }, entities = { ...h.entities };
      for (const [id, state] of [["sensor.evcc_battery_energy", "900"], ["sensor.evcc_battery_return_energy", "1000"]]) {
        states[id] = { entity_id: id, state, attributes: { unit_of_measurement: "kWh" } };
        entities[id] = { entity_id: id, platform: "evcc_intg" };
      }
      h.states = states; h.entities = entities; window.__card.hass = { ...h }; }""")
    settle(page)
    rows = page.evaluate("""() => { const card = window.__card, out = [];
      card.addEventListener("hass-more-info", e => { e.stopPropagation(); out.at(-1).push(e.detail.entityId); });
      for (const r of card.shadowRoot.querySelectorAll('.site-row[data-more-info^="sensor.evcc_battery_"][data-more-info$="_energy"]')) {
        out.push([r.querySelector(".site-row-name").textContent.trim(), r.querySelector(".site-row-pw").textContent.trim()]);
        r.click();
      }
      return out; }""")
    t.check(not errors and rows == [["Batterie laden", "1000 kWh", "sensor.evcc_battery_return_energy"],
                                    ["Batterie entladen", "900 kWh", "sensor.evcc_battery_energy"]],
            "battery totals: charged is the return energy, discharged the energy, value and click alike", f"{rows} {errors}")
    done(page)

    # The range, the current and the SoC limits of a loadpoint without a
    # number: a dash for the range and the current, no marker at NaN.
    t.group("render - loadpoint values without a number")
    page = new_page(browser, 480, 1800)
    gone = {"sensor.evcc_openwb_vehicle_range": "unavailable", "sensor.evcc_openwb_charge_current": "unavailable",
            "number.evcc_openwb_limit_soc": "unavailable", "select.evcc_openwb_min_soc": "unavailable"}
    # without the phase currents, so the offered current shows
    errors = open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb"}, set=gone,
                       drop=[f"sensor.evcc_openwb_charge_currents_{i}" for i in range(3)])
    got = page.evaluate("""() => { const r = window.__card.shadowRoot;
      return { range: r.querySelector('[data-more-info="sensor.evcc_openwb_vehicle_range"]')?.textContent.trim() ?? null,
               current: r.querySelector('.power-current')?.textContent.trim() ?? null,
               markers: [...r.querySelectorAll('.soc-min-marker, .soc-limit-marker')].map(m => m.getAttribute('style')),
               nan: /NaN|unavailable/.test(r.textContent) || /NaN/.test(r.innerHTML) }; }""")
    t.check(not errors and got["range"] == "– km" and got["current"] == "– A" and not got["markers"] and not got["nan"],
            "a dash for range and current, no limit marker, no NaN anywhere", f"{got} {errors}")
    done(page)

    # The loadpoints are named with evcc's title wherever a mode lists them
    # (_loadpointTitle), not with the slug of their entity ids.
    t.group("render - loadpoint titles")
    for mode, sel in (("site", ".site-row-name"), ("grid", ".s2-chip-name"), ("flow", ".site-row-name")):
        page = new_page(browser, 480, 1800)
        errors = open_card(page, port, config={"mode": mode})
        page.wait_for_timeout(300)
        names = page.evaluate(f"[...window.__card.shadowRoot.querySelectorAll('{sel}')].map(e => e.textContent.trim())")
        starts = lambda p: any(x == p or x.startswith(p + " ") for x in names)
        t.check(not errors and starts("openWB") and starts("WP") and not starts("openwb") and not starts("wp"),
                f"{mode}: the loadpoints carry evcc's title", json.dumps(names))
        done(page)



def min_version(browser, port, t):
    """ha-evcc older than HA_EVCC_MIN_VERSION: the capabilities probe fails.

    The plan preview says which ha-evcc it needs in its place, the debug view
    names the minimum, and a current ha-evcc shows no such note.
    """
    t.group("min version - note on an ha-evcc without the WebSocket data API")
    page = new_page(browser, 480, 900)
    errors = open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, lang="en", ws=False)
    page.wait_for_timeout(300)
    note = page.locator(in_card(".plan-preview .plan-preview-info"))
    text = note.inner_text().strip() if note.count() else ""
    t.check("2026.6.4" in text and not errors, "plan preview names the required ha-evcc in its place", text or "; ".join(errors)[:300])
    t.check(page.locator(in_card(".plan-preview svg")).count() == 0, "no preview chart without the API")
    done(page)

    page = new_page(browser, 480, 900)
    errors = open_card(page, port, mode="debug", lang="en", ws=False)
    page.wait_for_timeout(300)
    body = page.locator(in_card("ha-card")).inner_text()
    t.check("older than 2026.6.4" in body and not errors, "debug view names the minimum ha-evcc", "found" if "older than 2026.6.4" in body else body[:200])
    report = page.evaluate("window.__card._buildDebugReport()") or ""
    t.check("older than 2026.6.4" in report, "debug report names the minimum ha-evcc", "found" if "older than 2026.6.4" in report else report[:200])
    done(page)

    page = new_page(browser, 480, 900)
    errors = open_card(page, port, config={"mode": "stats"}, lang="en", ws=False)
    page.wait_for_timeout(300)
    page.locator("#host").screenshot(path=str(OUT / "stats-too-old.png"))
    note = page.locator(in_card(".stats .stats-note"))
    text = note.inner_text().strip() if note.count() else ""
    t.check("2026.6.4" in text and not errors, "stats mode names the required ha-evcc in its place", text or "; ".join(errors)[:300])
    # Probing capabilities is how the card finds out the API is missing; asking
    # the recorder or a data command after that reply would be the bug.
    calls = [c["type"] for c in page.evaluate("window.__hass.wsCalls")]
    asked = [c for c in calls if c.startswith("recorder/") or (c.startswith("evcc_intg/") and c != "evcc_intg/capabilities")]
    t.check(not asked, "nothing but the capabilities is asked without the API", str(asked)[:200])
    done(page)

    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, config={"mode": "site"}, lang="en", ws=False)
    page.wait_for_timeout(300)
    page.locator("#host").screenshot(path=str(OUT / "site-footer-too-old.png"))
    foot = page.locator(in_card(".stats-footer .stats-note"))
    text = foot.inner_text().strip() if foot.count() else ""
    t.check("2026.6.4" in text and page.locator(in_card(".stats-footer .sf-items")).count() == 0 and not errors,
            "the footer under site names the required ha-evcc instead of figures", text or "; ".join(errors)[:300])
    done(page)

    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, config={"mode": "site", "stats_period": "none"}, lang="en", ws=False)
    page.wait_for_timeout(300)
    t.check(page.locator(in_card(".stats-footer")).count() == 0 and not errors, "stats_period: none hides the footer note too")
    done(page)

    # ha-evcc 2026.6.3 has the API but not the loadpoint list: the plan preview
    # cannot name the loadpoint and says so, the statistics work as they are.
    page = new_page(browser, 480, 900)
    errors = open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, lang="en", caps_version="2026.6.3")
    page.wait_for_timeout(300)
    note = page.locator(in_card(".plan-preview .plan-preview-info"))
    text = note.inner_text().strip() if note.count() else ""
    t.check("2026.6.4" in text and not errors, "2026.6.3: plan preview names the required ha-evcc", text or "; ".join(errors)[:300])
    calls = [c["type"] for c in page.evaluate("window.__hass.wsCalls")]
    t.check("evcc_intg/plan_preview" not in calls, "2026.6.3: no preview is asked for a guessed loadpoint", str(calls)[:200])
    done(page)

    # A guest vehicle plans in kWh on the loadpoint, which needs the evcc index.
    page = new_page(browser, 480, 900)
    errors = open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, lang="en", caps_version="2026.6.3",
                       set={"select.evcc_openwb_vehicle_name": "null"})
    page.locator(in_card("button.plan-btn.save")).click(); page.wait_for_timeout(300)
    svc = [c for c in page.evaluate("window.__hass.serviceCalls") if "plan" in c.get("service", "")]
    err = page.locator(in_card(".plan-error"))
    t.check(not svc and err.count() == 1 and not errors, "2026.6.3: a kWh plan writes nothing to a guessed loadpoint and says so",
            json.dumps(svc)[:200] or (err.inner_text() if err.count() else ""))
    # The note is plan state: it stays through the renders HA starts and ends
    # when the plan is changed or another vehicle comes.
    push_states(page)
    t.check(err.count() == 1, "the note stays through the next render", "gone")
    page.locator(in_card("button.plan-soc-val")).click()
    page.locator(in_card(".slider-edit-input")).fill("30"); page.locator(in_card("[data-edit-ok]")).click()
    page.wait_for_timeout(300)
    t.check(err.count() == 0, "a changed target ends the note", f"{err.count()} note(s)")
    page.locator(in_card("button.plan-btn.save")).click(); page.wait_for_timeout(300)
    t.check(err.count() == 1, "saved again, the note is back", f"{err.count()} note(s)")
    push_states(page, {"select.evcc_openwb_vehicle_name": "db:18"})
    t.check(err.count() == 0, "another vehicle at the loadpoint ends the note", f"{err.count()} note(s)")
    done(page)

    page = new_page(browser, 480, 900)
    errors = open_card(page, port, config={"mode": "stats"}, lang="en", caps_version="2026.6.3")
    page.wait_for_timeout(300)
    t.check(page.locator(in_card(".stats-note")).count() == 0 and page.locator(in_card(".stats-hero-val")).count() == 1 and not errors,
            "2026.6.3: the statistics work without a note", "; ".join(errors)[:200])
    page.evaluate("window.__card._render()")
    body = page.evaluate("window.__card._buildDebugReport()") or ""
    t.check("too old" in body and "Loadpoint index map: **missing**" in body, "2026.6.3: debug report flags the version and the missing index map",
            body[body.find("Integration version"):][:200])
    done(page)

    page = new_page(browser, 480, 900)
    errors = open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, lang="en")
    page.wait_for_timeout(300)
    t.check("2026.6.4" not in page.locator(in_card("ha-card")).inner_text() and not errors,
            "a current ha-evcc shows no version note", "; ".join(errors)[:300])
    done(page)

    # ha-evcc answers before its entry is set up, then without the loadpoint
    # list. A current ha-evcc is asked again until the list is there; one that
    # never has it (2026.6.3) is not.
    t.group("min version - loadpoint list missing at start")
    caps_calls = lambda page: page.evaluate("window.__hass.wsCalls.filter(m => m.type === 'evcc_intg/capabilities').length")
    retry_now  = """() => { const c = window.__card; clearTimeout(c._capsRetryTimer); c._capsRetryTimer = null;
        c._capsRetryMs = 50; c._scheduleCapsRetry(); }"""
    page = new_page(browser, 480, 900)
    errors = open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, lang="en", caps_late=1)
    page.wait_for_timeout(300)
    t.check(page.evaluate("Object.keys(window.__card._lpIndexMap).length") == 0 and page.evaluate("!!window.__card._capsRetryTimer"),
            "an answer without the list: no index map yet, a new probe is scheduled", "")
    page.evaluate(retry_now); page.wait_for_timeout(400)
    t.check(page.evaluate("window.__card._lpIndexMap.openwb") == 1 and caps_calls(page) == 2
            and not page.evaluate("!!window.__card._capsRetryTimer") and not errors,
            "the next probe brings the list, and the probing stops", f"{caps_calls(page)} probes, map {page.evaluate('window.__card._lpIndexMap')}")
    done(page)
    # A probe asked again that fails (a dropped connection) says nothing about
    # ha-evcc: the answer held stays, no "too old" note, and the next probe is
    # scheduled. A first probe that fails still marks ha-evcc too old (min_version).
    page = new_page(browser, 480, 900)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, lang="en", caps_late=1)
    page.wait_for_timeout(300)
    # The card holds a copy of hass after every mock update: both get the patch.
    page.evaluate("""() => { const orig = window.__hass.callWS.bind(window.__hass); let once = true;
        const ws = m => m.type === 'evcc_intg/capabilities' && once ? (once = false, window.__capsDropped = true, Promise.reject(new Error('dropped'))) : orig(m);
        window.__hass.callWS = ws; window.__card._hass.callWS = ws; }""")
    # The probe now; the one it schedules waits long enough to be seen pending.
    page.evaluate(retry_now); page.evaluate("window.__card._capsRetryMs = 60000"); page.wait_for_timeout(400)
    t.check(page.evaluate("window.__capsDropped === true")
            and not page.evaluate("window.__card._haEvccTooOld()") and page.evaluate("window.__card._caps.commands.length") > 0
            and page.evaluate("!!window.__card._capsRetryTimer"),
            "a failed probe asked again keeps the answer held and schedules the next",
            f"tooOld {page.evaluate('window.__card._haEvccTooOld()')}, commands {page.evaluate('window.__card._caps.commands.length')}")
    page.evaluate(retry_now); page.wait_for_timeout(400)
    t.check(page.evaluate("window.__card._lpIndexMap.openwb") == 1 and not page.evaluate("!!window.__card._capsRetryTimer"),
            "… and the probe after it brings the list", json.dumps(page.evaluate("window.__card._lpIndexMap")))
    done(page)
    page = new_page(browser, 480, 900)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, lang="en", caps_version="2026.6.3")
    page.wait_for_timeout(300)
    t.check(not page.evaluate("!!window.__card._capsRetryTimer") and caps_calls(page) == 1,
            "2026.6.3, which has no list at all, is not asked again", f"{caps_calls(page)} probes")
    # Without an entry id (registry not readable) the probe leaves entry_id
    # out: ha-evcc takes it as an optional string, null fails its schema.
    page.evaluate("() => { const c = window.__card; c._entryId = null; c._capsLoaded = false; c._capsLoading = null; c._loadCapabilities(); }")
    page.wait_for_timeout(300)
    last_probe = page.evaluate("window.__hass.wsCalls.filter(m => m.type === 'evcc_intg/capabilities').pop()")
    t.check(last_probe is not None and "entry_id" not in last_probe, "without an entry id the probe sends no entry_id: null", json.dumps(last_probe))
    done(page)


def vehicle_mode(browser, port, t):
    """Vehicle mode: one block per vehicle evcc knows, fed from the vehicle's own
    entities and, while it is connected, from the loadpoint it is plugged into."""
    UNPLUGGED = {"binary_sensor.evcc_openwb_connected": "off", "binary_sensor.evcc_openwb_charging": "off"}
    block = lambda slug: in_card(f'.vehicle-block[data-vehicle="{slug}"]')

    def card(**kw):
        page = new_page(browser, 480, 1400)
        kw.setdefault("config", {"mode": "vehicle", "vehicle": "ex30"})
        return page, open_card(page, port, **kw)

    # A loadpoint whose charge power is disabled in HA is still no vehicle:
    # its effective and vehicle limits must not turn it into "openwb_effective".
    t.group("vehicle - no vehicles out of a loadpoint")
    for dis in ([], ["sensor.evcc_openwb_charge_power", "sensor.evcc_wp_charge_power"]):
        page, errors = card(config={"mode": "vehicle"}, disable=dis)
        note = page.evaluate("window.__card.shadowRoot.querySelector('.empty')?.textContent.replace(/\\s+/g, ' ').trim() ?? ''")
        t.check(note.endswith("Verfügbare Fahrzeuge: ex30, id7") and not errors,
                f"the vehicles are ex30 and id7{', the charge power disabled' if dis else ''}", note)
        done(page)

    t.group("vehicle - the card's vehicle, value source and loadpoint")
    page, errors = card()
    slugs = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.vehicle-block')].map(b => b.dataset.vehicle)")
    t.check(slugs == ["ex30"] and not errors, "the card shows the one vehicle it is for", f"{slugs}; {'; '.join(errors)[:150]}")
    ex30 = page.locator(block("ex30"))
    t.check(ex30.locator(".lp-name").inner_text().strip().upper() == "EX30" and ex30.locator(".vehicle-lp").inner_text().strip() == "openWB",
            "the connected vehicle carries its evcc title and names its loadpoint", ex30.locator(".lp-header").inner_text())
    info = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.vehicle-block[data-vehicle=ex30] .soc-label-row [data-more-info]')].map(e => [e.dataset.moreInfo, e.textContent.trim()])")
    t.check(info == [["sensor.evcc_openwb_vehicle_soc", "56 %"], ["sensor.evcc_openwb_vehicle_range", "198 km"], ["sensor.evcc_openwb_vehicle_odometer", "11445 km"]],
            "connected: charge level, range and odometer are read from the loadpoint", json.dumps(info))
    rfold = ex30.locator('[data-vehicle-fold="rplan"]')
    t.check(ex30.locator(".rplan-row").count() == 0 and rfold.count() == 1 and "0 von 2 aktiv" in rfold.inner_text(),
            "the repeating plans are folded to one line that says how many are on", rfold.inner_text() if rfold.count() else "missing")
    rfold.click(); page.wait_for_timeout(200)
    t.check(ex30.locator(".rplan-row").count() == 2 and rfold.get_attribute("aria-expanded") == "true",
            "unfolded: the repeating plans of that vehicle, unavailable ones stay out", f"{ex30.locator('.rplan-row').count()} rows")
    totals = ex30.locator(".vehicle-totals .si-value").all_inner_texts()
    t.check(totals == ["2425 kWh", "308.32 €", "1459 h"], "the session totals of that vehicle", json.dumps(totals))
    ex30.locator(".rplan-row button.toggle").first.click()
    page.wait_for_timeout(200)
    calls = svc(page)
    t.check(calls and calls[-1] == {"domain": "switch", "service": "turn_on", "data": {"entity_id": "switch.evcc_ex30_repeating_plan_2"}},
            "switching a repeating plan calls switch.turn_on on the plan entity", json.dumps(calls[-1:]))
    done(page)

    # `loadpoint` belongs to the loadpoint modes; left in a vehicle card from
    # before, it must not hide the loadpoint the vehicle is plugged into.
    page, errors = card(config={"mode": "vehicle", "vehicle": "ex30", "loadpoint": "wp"})
    ex30 = page.locator(block("ex30"))
    t.check(not errors and ex30.locator(".vehicle-lp").count() == 1 and ex30.locator(".vehicle-lp").inner_text().strip() == "openWB",
            "a leftover loadpoint option does not hide the vehicle's loadpoint",
            f"{ex30.locator('.vehicle-lp').all_inner_texts()}; {'; '.join(errors)[:150]}")
    done(page)

    # The other vehicle, on a card of its own: evcc cannot reach it, so it has no
    # values, no plans and no totals, and says so instead of showing 0 %.
    page, errors = card(config={"mode": "vehicle", "vehicle": "id7"})
    id7 = page.locator(block("id7"))
    t.check(page.locator(block("ex30")).count() == 0 and id7.count() == 1 and not errors,
            "a second card shows the other vehicle and only that one", "")
    t.check(id7.locator(".lp-badge.ready").count() == 1 and id7.locator(".vehicle-lp").count() == 0
            and id7.locator(".soc-track").count() == 0 and "Keine aktuellen Daten" in id7.inner_text(),
            "a vehicle evcc cannot reach shows no 0 % bar but a hint", id7.inner_text()[:120])
    details = id7.locator(".vehicle-detail")
    t.check(id7.locator(".rplan-row").count() == 0 and id7.locator(".vehicle-totals").count() == 0
            and id7.locator(".vehicle-chips").count() == 0
            and details.count() == 1 and details.get_attribute("data-more-info") == "sensor.evcc_id7_vehicle_capacity",
            "no plans, no totals, no chips without a device; the details only with evcc's capacity", f"{details.count()} details")
    done(page)

    # ha-evcc suggests days for the total charge duration; 60.81 d are the same 1459 h.
    DUR = "sensor.evcc_cstotal_ex30_charging_sessions_vehicle_chargeduration"
    page, errors = card(set={DUR: "60.81"}, attrs={DUR: {"unit_of_measurement": "d"}})
    totals = page.locator(block("ex30")).locator(".vehicle-totals .si-value").all_inner_texts()
    t.check(totals[-1:] == ["1459 h"] and not errors, "the total charge duration is read in the unit HA reports it in", json.dumps(totals))
    done(page)

    page, errors = card(set=UNPLUGGED, vehicle_device=False)
    ex30 = page.locator(block("ex30"))
    info = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.vehicle-block[data-vehicle=ex30] .soc-label-row [data-more-info]')].map(e => [e.dataset.moreInfo, e.textContent.trim()])")
    t.check(info == [["sensor.evcc_ex30_configvehicle_soc", "52 %"], ["sensor.evcc_ex30_configvehicle_range", "184 km"], ["sensor.evcc_ex30_configvehicle_odometer", "11445 km"]],
            "unplugged: the values come from the vehicle's own sensors", json.dumps(info))
    t.check(ex30.locator(".lp-badge.ready").inner_text().strip() == "Nicht verbunden" and ex30.locator(".vehicle-lp").count() == 0 and not errors,
            "unplugged: badge says so, no loadpoint is named", ex30.locator(".lp-header").inner_text())
    cap = ex30.locator('.vehicle-detail[data-more-info="sensor.evcc_ex30_vehicle_capacity"]')
    t.check(cap.count() == 1 and "69" in cap.inner_text(), "without a device the details carry evcc's capacity",
            ex30.locator(".vehicle-details").last.inner_text() if ex30.locator(".vehicle-details").count() else "no details")
    done(page)
    # Unplugged but still assigned to its loadpoint: a limit set there is the
    # session limit of the next charge, as the loadpoint card shows it.
    page, errors = card(set={**UNPLUGGED, "sensor.evcc_openwb_effective_limit_soc": "70", "select.evcc_openwb_min_soc": "30"}, vehicle_device=False)
    ex30 = page.locator(block("ex30"))
    marker = (ex30.locator(".soc-limit-marker").get_attribute("style") or "").replace(" ", "")
    grey = page.evaluate("window.__card.shadowRoot.querySelector('.vehicle-block[data-vehicle=ex30] .soc-vehicle-limit-marker')?.style.left ?? null")
    track = ex30.locator(".soc-track").get_attribute("style") or ""
    t.check("left:70%" in marker and not errors, "unplugged at its loadpoint: the limit set at the loadpoint is the blue marker", marker)
    t.check(grey == "90%", "unplugged: the limit the vehicle reports is the grey marker, as at the loadpoint", str(grey))
    t.check("30%" in track and "70%" in track and "20%" not in track, "unplugged at its loadpoint: the loadpoint's minimum charge and limit tint the bar", track)
    done(page)
    # At no loadpoint: evcc's settings of the vehicle (ha-evcc 2026.11.2).
    ELSEWHERE = {"select.evcc_openwb_vehicle_name": {"vehicle": {"id": "id7", "name": "ID.7"}}}
    page, errors = card(set=UNPLUGGED, attrs=ELSEWHERE, vehicle_device=False)
    ex30 = page.locator(block("ex30"))
    marker = (ex30.locator(".soc-limit-marker").get_attribute("style") or "").replace(" ", "")
    track = ex30.locator(".soc-track").get_attribute("style") or ""
    t.check("left:80%" in marker and not errors, "at no loadpoint: the limit marker is evcc's limit of the vehicle", marker)
    t.check("20%" in track and "80%" in track, "at no loadpoint: evcc's minimum charge and limit of the vehicle tint the bar", track)
    done(page)
    # evcc without a limit of its own for the vehicle: no blue marker, the
    # vehicle's limit stays grey; the same limit twice is one marker
    page, errors = card(set={**UNPLUGGED, "sensor.evcc_ex30_limit_soc": "unknown"}, attrs=ELSEWHERE, vehicle_device=False)
    ex30 = page.locator(block("ex30"))
    t.check(ex30.locator(".soc-limit-marker").count() == 0 and ex30.locator(".soc-vehicle-limit-marker").count() == 1 and not errors,
            "at no loadpoint, no evcc limit: only the vehicle's limit", "")
    done(page)
    page, errors = card(set={**UNPLUGGED, "sensor.evcc_ex30_limit_soc": "90"}, attrs=ELSEWHERE, vehicle_device=False)
    ex30 = page.locator(block("ex30"))
    t.check(ex30.locator(".soc-limit-marker").count() == 1 and ex30.locator(".soc-vehicle-limit-marker").count() == 0,
            "at no loadpoint, both limits the same: one marker", "")
    done(page)
    # plugged in, the loadpoint leads: its limit and minimum, not the vehicle's settings
    page, errors = card(set={"select.evcc_openwb_min_soc": "30"}, vehicle_device=False)
    ex30 = page.locator(block("ex30"))
    marker = (ex30.locator(".soc-limit-marker").get_attribute("style") or "").replace(" ", "")
    track = ex30.locator(".soc-track").get_attribute("style") or ""
    t.check("left:90%" in marker and "30%" in track and "20%" not in track and not errors,
            "plugged in: limit and minimum charge from the loadpoint", f"{marker}; {track}")
    done(page)
    # The loadpoint's entities without a number (unavailable): evcc's settings
    # of the vehicle stand in, 80 % and 20 % in the fixture.
    page, errors = card(set={"sensor.evcc_openwb_effective_limit_soc": "unavailable", "select.evcc_openwb_min_soc": "unavailable"}, vehicle_device=False)
    ex30 = page.locator(block("ex30"))
    marker = (page.evaluate("window.__card.shadowRoot.querySelector('.vehicle-block[data-vehicle=ex30] .soc-limit-marker')?.getAttribute('style') ?? ''")).replace(" ", "")
    track = ex30.locator(".soc-track").get_attribute("style") or ""
    t.check("left:80%" in marker and "20%" in track and "80%" in track and not errors,
            "at the loadpoint, its limits without a number: the vehicle's settings stand in", f"{marker}; {track}")
    done(page)
    # A limit of 0 at the loadpoint is no limit: no marker, no stand-in.
    page, errors = card(set={"sensor.evcc_openwb_effective_limit_soc": "0"}, vehicle_device=False)
    ex30 = page.locator(block("ex30"))
    t.check(ex30.locator(".soc-limit-marker").count() == 0 and not errors, "at the loadpoint, a limit of 0: no marker", "")
    done(page)

    VL = "sensor.evcc_openwb_vehicle_limit_soc"
    vmark = lambda page: page.evaluate("window.__card.shadowRoot.querySelector('.vehicle-block[data-vehicle=ex30] .soc-vehicle-limit-marker')?.style.left ?? null")
    page, errors = card(set={VL: "80"})
    t.check(vmark(page) == "80%" and not errors, "plugged in: the limit set in the vehicle on the bar", str(vmark(page)))
    done(page)
    page, errors = card(set={**UNPLUGGED, VL: "80", "sensor.evcc_openwb_effective_limit_soc": "70"})
    t.check(vmark(page) == "90%", "unplugged: the loadpoint's reading does not apply, the vehicle's own does", str(vmark(page)))
    done(page)

    t.group("vehicle - device of the vehicle's own integration")
    VOLVO, DECOY = "f1c0de00volvoex30fixture000000001", "f1c0de00companionex30fixture00002"
    values = "[...window.__card.shadowRoot.querySelectorAll('.vehicle-block[data-vehicle=ex30] .soc-label-row [data-more-info]')].map(e => [e.dataset.moreInfo, e.textContent.trim()])"
    chips  = "[...window.__card.shadowRoot.querySelectorAll('.vehicle-block[data-vehicle=ex30] .vehicle-chip')].map(e => [e.className.replace('vehicle-chip', '').trim(), e.textContent.trim(), e.dataset.moreInfo || ''])"
    page, errors = card()
    link = page.evaluate("window.__card._vehicleLinkCache && window.__card._vehicleLinkCache.link")
    t.check((link or {}).get("deviceId") == VOLVO and not errors,
            "the device is found on its own: the integration's, not the companion app's of the same name", json.dumps(link and link["deviceId"]))
    info = page.evaluate(values)
    t.check([i[0] for i in info] == ["sensor.evcc_openwb_vehicle_soc", "sensor.evcc_openwb_vehicle_range", "sensor.evcc_openwb_vehicle_odometer"],
            "connected: evcc's loadpoint values still lead", json.dumps(info))
    got = page.evaluate(chips)
    t.check(got == [["ok", "Verriegelt", "lock.volvo_ex30_schloss"], ["warn", "Tankdeckel", "binary_sensor.volvo_ex30_tankdeckel"],
                    ["ok", "Keine Warnungen", ""], ["", "Zuhause", "device_tracker.volvo_ex30_standort"]],
            "chips: lock, the one open lid by name, thirty warning flags as one chip, location", json.dumps(got, ensure_ascii=False))
    details = page.locator(block("ex30")).locator(".vehicle-detail-list")
    t.check(details.count() == 1 and not details.is_visible(), "the remaining entities are folded away", "")
    page.locator(block("ex30")).locator("[data-vehicle-details]").click()
    page.wait_for_timeout(200)
    rows = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.vehicle-block[data-vehicle=ex30] .vehicle-detail')].map(e => [e.dataset.moreInfo, e.textContent.replace(/\\s+/g, ' ').trim()])")
    labels = dict(rows)
    t.check(page.locator(block("ex30")).locator(".vehicle-detail-list").is_visible()
            and labels.get("sensor.volvo_ex30_batteriekapazitat") == "Batteriekapazität 69 kWh"
            and labels.get("sensor.volvo_ex30_reichweite_bis_wartung") == "Reichweite bis Wartung 18525 km"
            and not any(i.startswith(("button.", "lock.", "device_tracker.")) or "bremsleuchte" in i for i in labels)
            and "sensor.volvo_ex30_batterie" not in labels,
            "unfolded: capacity and service values by their HA name, nothing shown twice, no unknown flags", json.dumps(rows[:4], ensure_ascii=False))
    done(page)

    page, errors = card(set=UNPLUGGED)
    info = page.evaluate(values)
    t.check(info == [["sensor.volvo_ex30_batterie", "72 %"], ["sensor.volvo_ex30_reichweite_bis_batterie_leer", "257 km"], ["sensor.volvo_ex30_kilometerstand", "11503 km"]],
            "unplugged: the value that changed last wins, here the integration's; range is not the distance to service", json.dumps(info))
    tip = page.locator(block("ex30")).locator(".soc-label-row [data-more-info]").first.get_attribute("title") or ""
    t.check("Aktualisiert" in tip and "Stunde" in tip, "the tooltip tells the age of a value", tip)
    done(page)

    # Plugged in, but evcc cannot reach the vehicle: the loadpoint reports 0 for
    # range and odometer, which must not hide the integration's readings.
    page, errors = card(set={"sensor.evcc_openwb_vehicle_range": "0", "sensor.evcc_openwb_vehicle_odometer": "0"})
    info = dict(page.evaluate(values))
    t.check(info.get("sensor.volvo_ex30_reichweite_bis_batterie_leer") == "257 km" and info.get("sensor.volvo_ex30_kilometerstand") == "11503 km"
            and "sensor.evcc_openwb_vehicle_range" not in info and not errors,
            "plugged in with 0 km from evcc: range and odometer come from the vehicle's integration", json.dumps(info))
    done(page)

    page, errors = card(set=dict(UNPLUGGED, **{"binary_sensor.volvo_ex30_reifen_vorne_links": "on", "lock.volvo_ex30_schloss": "unlocked"}))
    got = page.evaluate(chips)
    t.check(["warn", "Entriegelt", "lock.volvo_ex30_schloss"] in got and ["alert", "Reifen vorne links", "binary_sensor.volvo_ex30_reifen_vorne_links"] in got
            and not any(c[1] == "Keine Warnungen" for c in got),
            "a raised warning and an open lock get a chip of their own", json.dumps(got, ensure_ascii=False))
    done(page)

    for cfg, want, label in (({"vehicle": "ex30", "vehicle_device": False}, None, "vehicle_device: false switches the link off"),
                             ({"vehicle": "ex30", "vehicle_device": "none"}, None, "\"none\" leaves the card without a device"),
                             ({"vehicle": "ex30", "vehicle_device": DECOY}, DECOY, "a configured device overrides the search"),
                             ({"vehicle": "id7", "vehicle_device": VOLVO}, VOLVO, "a vehicle the search finds nothing for takes a configured device")):
        page, errors = card(config=dict({"mode": "vehicle"}, **cfg))
        link = page.evaluate("window.__card._vehicleLinkCache && window.__card._vehicleLinkCache.link")
        t.check((link or {}).get("deviceId", None) == want and not errors, label, json.dumps(link and link["deviceId"]))
        done(page)

    page, errors = card(set=UNPLUGGED)
    page.evaluate("""() => { const h = window.__hass; const id = "sensor.volvo_ex30_batterie";
      h.states = { ...h.states, [id]: { ...h.states[id], state: "80", last_updated: new Date().toISOString() } };
      window.__card.hass = { ...h }; }""")
    page.wait_for_timeout(600)
    soc = page.locator(block("ex30")).locator(".soc-label-row [data-more-info]").first.inner_text().strip()
    t.check(soc == "80 %", "a change of an entity without the evcc prefix reaches the card", soc)
    done(page)

    t.group("vehicle - what the vehicle is doing")
    AWAY = dict(UNPLUGGED, **{"sensor.volvo_ex30_status_des_ladeanschluss": "disconnected"})
    badge = lambda page: page.locator(block("ex30")).locator(".lp-badge").inner_text().strip()
    for st, want, label in (
        ({}, "Lädt", "charging at the loadpoint"),
        ({"binary_sensor.evcc_openwb_charging": "off"}, "Verbunden", "connected at the loadpoint"),
        (AWAY, "Parkt", "parked, told by the integration"),
        (dict(AWAY, **{"binary_sensor.volvo_ex30_motorstatus": "on"}), "Fährt", "driving"),
        (dict(AWAY, **{"sensor.volvo_ex30_ladestatus": "charging", "binary_sensor.volvo_ex30_motorstatus": "on"}), "Lädt",
         "charging away from home, told by the integration alone, beats the engine flag"),
        (UNPLUGGED, "Verbunden", "plugged in somewhere evcc does not see"),
    ):
        page, errors = card(set=st)
        got = badge(page)
        t.check(got == want and not errors, f"badge: {label}", got)
        done(page)
    page, errors = card(set=UNPLUGGED, vehicle_device=False)
    t.check(badge(page) == "Nicht verbunden", "without an integration the card does not claim to know: not connected", badge(page))
    done(page)

    # the remaining charging time, as in the header of the loadpoint (#187)
    page, errors = card()
    rem = page.locator(block("ex30")).locator(".lp-header .lp-remaining")
    t.check(rem.count() == 1 and rem.inner_text().strip() == "6 h 48 min" and rem.get_attribute("data-more-info") == "sensor.evcc_openwb_charge_remaining_duration",
            "charging: the remaining time in the header, opens its sensor", rem.inner_text() if rem.count() else "none")
    done(page)
    page, errors = card(set={"binary_sensor.evcc_openwb_charging": "off"})
    t.check(page.locator(block("ex30")).locator(".lp-remaining").count() == 0, "not charging: no remaining time")
    done(page)

    # the loadpoint's name: evcc's title from ha-evcc's capabilities; a device
    # that is not the loadpoint's own (older ha-evcc put a single loadpoint on
    # the main device) never names it (#187)
    page, errors = card()
    names = page.evaluate("""() => { const c = window.__card, h = window.__hass;
      const ents = { mode: "select.evcc_openwb_mode" };
      h.devices.main = { id: "main", name: "evcc ☀️🚘 Solar Charging [evcc]", name_by_user: null };
      h.entities["select.evcc_openwb_mode"] = { ...h.entities["select.evcc_openwb_mode"], device_id: "main" };
      const caps = c._loadpointTitle("openwb", ents);
      c._lpTitleMap = {};
      const main = c._loadpointTitle("openwb", ents);
      h.devices.main.name_by_user = "My evcc";
      const renamedMain = c._loadpointTitle("openwb", ents);
      h.devices.lp = { id: "lp", name: "evcc - Ladepunkt openWB [evcc]", name_by_user: "Wallbox" };
      h.entities["select.evcc_openwb_mode"].device_id = "lp";
      const renamedLp = c._loadpointTitle("openwb", ents);
      return { caps, main, renamedMain, renamedLp }; }""")
    t.check(names == {"caps": "openWB", "main": "openwb", "renamedMain": "openwb", "renamedLp": "Wallbox"},
            "loadpoint name: evcc title, never the main device, a renamed loadpoint device wins", json.dumps(names, ensure_ascii=False))
    done(page)

    t.group("vehicle - picture of the real car")
    PHOTO = "/test/fixtures/car.png"
    pic = lambda page, slug="ex30": page.evaluate(f"(() => {{ const i = window.__card.shadowRoot.querySelector('.vehicle-block[data-vehicle={slug}] .vehicle-image img'); return i ? {{ src: i.getAttribute('src'), alt: i.alt, loaded: i.complete && i.naturalWidth > 0 }} : null; }})()")
    page, errors = card()
    t.check(pic(page) is None, "without a picture the card draws no vehicle")
    done(page)
    page, errors = card(config={"mode": "vehicle", "vehicle": "ex30", "vehicle_image": PHOTO})
    page.wait_for_timeout(200)
    got = pic(page)
    t.check(got == {"src": PHOTO, "alt": "EX30", "loaded": True} and not errors,
            "the configured picture above the values", json.dumps(got))
    done(page)
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "vehicle", "vehicle": "ex30", "vehicle_image": "/test/fixtures/missing.png"})
    page.wait_for_timeout(400); settle(page)
    t.check(pic(page) is None, "a picture that does not load is dropped", json.dumps(pic(page)))
    done(page)

    MEDIA = "media-source://media_source/local/car.png"
    resolves = "window.__hass.wsCalls.filter(c => c.type === 'media_source/resolve_media').length"
    page, errors = card(config={"mode": "vehicle", "vehicle": "ex30", "vehicle_image": MEDIA})
    got = pic(page)
    t.check(got and got["src"] == "/test/fixtures/car.png?authSig=mock" and not errors,
            "a picture from the media library is shown through the signed address Home Assistant hands out", json.dumps(got))
    page.evaluate("window.__card._lastRenderKey = null; window.__card._render(); window.__card._render()")
    settle(page)
    t.check(page.evaluate(resolves) == 1, "the address is asked for once, not on every render", str(page.evaluate(resolves)))
    # The next page load starts with what the card kept: the signed address, so
    # the picture is in the first render without asking HA again and the
    # browser can take it from its cache, and the height the picture took, so
    # its place is kept free instead of the card jumping when it arrives.
    page.wait_for_timeout(300)
    kept = page.evaluate("JSON.parse(localStorage.getItem('evcc-card-vehicle-picture') || '{}')")
    entry = kept.get(MEDIA, {})
    t.check(entry.get("url") == "/test/fixtures/car.png?authSig=mock" and entry.get("height", 0) > 0,
            "the card keeps the signed address and the height the picture took", json.dumps(entry))
    first = page.evaluate("""async (media) => {
        const c = document.createElement('evcc-card');
        c.setConfig({ mode: 'vehicle', vehicle: 'ex30', vehicle_image: media });
        c.hass = window.__hass; document.body.appendChild(c);
        for (let i = 0; i < 40 && !c.shadowRoot.querySelector('.vehicle-block'); i++) await new Promise(r => setTimeout(r, 50));
        const box = c.shadowRoot.querySelector('.vehicle-image');
        return { src: box?.querySelector('img')?.getAttribute('src') ?? null, style: box?.getAttribute('style') ?? null,
                 lazy: box?.querySelector('img')?.getAttribute('loading') ?? null,
                 resolves: window.__hass.wsCalls.filter(c => c.type === 'media_source/resolve_media').length }; }""", MEDIA)
    t.check(first["src"] == "/test/fixtures/car.png?authSig=mock" and first["resolves"] == 1,
            "a card created later has the picture in its first render, without asking HA again", json.dumps(first))
    t.check(bool(re.fullmatch(r"min-height: \d+px", first["style"] or "")) and first["lazy"] is None,
            "its place is kept free, and the picture is not lazy loaded", json.dumps(first))
    done(page)
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "vehicle", "vehicle": "ex30", "vehicle_image": "media-source://media_source/local/gone.png"})
    t.check(pic(page) is None and page.evaluate(resolves) == 1, "a media item that cannot be resolved shows nothing and is not asked for on every render", json.dumps(pic(page)))
    # Right after a restart of HA the first request can fail for a picture that
    # is there: a few minutes later it is asked for again.
    page.evaluate("""() => { const c = window.__card, m = c._vehicleMedia['media-source://media_source/local/gone.png'];
        m.failedAt -= 6 * 60 * 1000; c._lastRenderKey = null; c._render(); }""")
    settle(page)
    t.check(page.evaluate(resolves) == 2, "a failed request is asked again after a few minutes, the picture is not dropped for good", str(page.evaluate(resolves)))
    done(page)

    # A configured picture that cannot be shown leaves the place to the one of
    # the vehicle's image entity.
    add_image = """() => { const h = window.__hass, id = 'image.volvo_ex30_bild';
        h.entities = { ...h.entities, [id]: { entity_id: id, platform: 'volvo', device_id: 'f1c0de00volvoex30fixture000000001' } };
        h.states = { ...h.states, [id]: { entity_id: id, state: '2026-09-18T10:00:00+00:00', attributes: { entity_picture: '/test/fixtures/car.png?token=abc' } } };
        window.__card.hass = { ...h }; }"""
    for image, label in (("/test/fixtures/missing.png", "a configured path that does not load"),
                         ("media-source://media_source/local/gone.png", "a media item that cannot be resolved")):
        page = new_page(browser, 480, 1400)
        open_card(page, port, config={"mode": "vehicle", "vehicle": "ex30", "vehicle_image": image})
        page.wait_for_timeout(400); settle(page)
        page.evaluate(add_image); page.wait_for_timeout(400); settle(page)
        got = pic(page)
        t.check(got and got["src"] == "/test/fixtures/car.png?token=abc", f"{label}: the picture of the image entity stands in", json.dumps(got))
        done(page)

    # A picture the vehicle's integration offers as an image entity is used on its own.
    page, errors = card()
    page.evaluate("""() => { const h = window.__hass, id = 'image.volvo_ex30_bild';
        h.entities = { ...h.entities, [id]: { entity_id: id, platform: 'volvo', device_id: 'f1c0de00volvoex30fixture000000001' } };
        h.states = { ...h.states, [id]: { entity_id: id, state: '2026-09-18T10:00:00+00:00', attributes: { entity_picture: '/test/fixtures/car.png?token=abc' } } };
        window.__card.hass = { ...h }; }""")
    settle(page)
    got = pic(page)
    t.check(got and got["src"] == "/test/fixtures/car.png?token=abc", "an image entity on the vehicle's device is the picture when none is configured", json.dumps(got))
    # Home Assistant changes the token of the picture's address every few
    # minutes: the height is kept under the address without it, one entry
    # that the next token finds again.
    try:
        page.wait_for_function("Object.keys(JSON.parse(localStorage.getItem('evcc-card-vehicle-picture') || '{}')).length > 0", timeout=5000)
    except Exception:
        pass
    kept = page.evaluate("JSON.parse(localStorage.getItem('evcc-card-vehicle-picture') || '{}')")
    page.evaluate("""() => { const h = window.__hass, id = 'image.volvo_ex30_bild';
        h.states = { ...h.states, [id]: { ...h.states[id], attributes: { entity_picture: '/test/fixtures/car.png?token=xyz' } } };
        window.__card.hass = { ...h }; }""")
    settle(page); page.wait_for_timeout(300)
    after = page.evaluate("JSON.parse(localStorage.getItem('evcc-card-vehicle-picture') || '{}')")
    box = page.evaluate("window.__card.shadowRoot.querySelector('.vehicle-image')?.getAttribute('style') ?? null")
    t.check(list(kept) == ["/test/fixtures/car.png"] and kept["/test/fixtures/car.png"].get("height", 0) > 0 and list(after) == list(kept)
            and (pic(page) or {}).get("src") == "/test/fixtures/car.png?token=xyz" and bool(re.fullmatch(r"min-height: \d+px", box or "")),
            "the picture of an image entity keeps its height under its address without the token", json.dumps({"kept": kept, "after": after, "box": box}))
    done(page)

    t.group("vehicle - pictures at the charge point and while charging")
    PLAIN, AT_LP, CHARGING = "/test/fixtures/car.png?p=plain", "/test/fixtures/car.png?p=connected", "/test/fixtures/car.png?p=charging"
    ALL = {"mode": "vehicle", "vehicle": "ex30", "vehicle_image": PLAIN, "vehicle_image_connected": AT_LP, "vehicle_image_charging": CHARGING}
    NOT_CHARGING = {"binary_sensor.evcc_openwb_charging": "off"}
    set_states = """(st) => { const h = window.__hass;
        h.states = { ...h.states, ...Object.fromEntries(Object.entries(st).map(([id, v]) => [id, { ...h.states[id], state: v }])) };
        window.__card.hass = { ...h }; }"""
    src = lambda page: (pic(page) or {}).get("src")
    for label, config, st, want in (
            ("charging at the loadpoint: the charging picture", ALL, None, CHARGING),
            ("plugged in, not charging: the picture at the charge point", ALL, NOT_CHARGING, AT_LP),
            ("not plugged in: the vehicle picture", ALL, UNPLUGGED, PLAIN),
            ("charging without a charging picture: the one at the charge point", {**ALL, "vehicle_image_charging": None}, None, AT_LP),
            ("charging with only the plain picture: that one", {**ALL, "vehicle_image_charging": None, "vehicle_image_connected": None}, None, PLAIN),
            ("plugged in with only a charging picture: the vehicle picture", {**ALL, "vehicle_image_connected": None}, NOT_CHARGING, PLAIN),
            ("a charging picture that does not load: the one at the charge point", {**ALL, "vehicle_image_charging": "/test/fixtures/missing.png"}, None, AT_LP)):
        page, errors = card(config={k: v for k, v in config.items() if v is not None}, set=st)
        # Under load the 404 of the missing picture takes longer than any fixed
        # pause: wait for the picture, up to five seconds, then see that it stays.
        try:
            page.wait_for_function("(want) => window.__card.shadowRoot.querySelector('.vehicle-image img')?.getAttribute('src') === want", arg=want, timeout=5000)
        except Exception:
            pass
        page.wait_for_timeout(300); settle(page)
        # the picture that does not load is the one 404 the browser reports
        errors = [e for e in errors if "missing.png" not in e and "status of 404" not in e]
        t.check(src(page) == want and not errors, label, f"{src(page)}; {'; '.join(errors)[:150]}")
        done(page)

    # The state changes under a running card: the same element takes the next
    # picture, which was fetched ahead, so nothing jumps or blinks.
    page, errors = card(config=ALL)
    page.wait_for_timeout(300)
    page.evaluate("window.__card.shadowRoot.querySelector('.vehicle-image img').__mark = 1")
    ahead = page.evaluate("[...window.__card._vehicleImagePreloaded]")
    t.check(sorted(ahead) == sorted([AT_LP, PLAIN]), "the pictures of the other states are fetched ahead", json.dumps(ahead))
    page.evaluate(set_states, NOT_CHARGING); settle(page)
    same = page.evaluate("window.__card.shadowRoot.querySelector('.vehicle-image img').__mark === 1")
    t.check(src(page) == AT_LP and same, "charging stops: the picture at the charge point, in the same element", src(page))
    page.evaluate(set_states, UNPLUGGED); settle(page)
    t.check(src(page) == PLAIN, "unplugged: the vehicle picture, whatever the vehicle's integration says", src(page))
    page.evaluate(set_states, {"binary_sensor.evcc_openwb_connected": "on", "binary_sensor.evcc_openwb_charging": "on"}); settle(page)
    t.check(src(page) == CHARGING and not errors, "plugged in and charging again: the charging picture", src(page))
    done(page)

    # Media items: all of them are resolved with the first render, so a change
    # of state needs no request; each picture keeps its own height.
    M_CHARGING, M_AT_LP = "media-source://media_source/local/car.png", "media-source://media_source/local/ex30_off.png"
    page, errors = card(config={"mode": "vehicle", "vehicle": "ex30", "vehicle_image_charging": M_CHARGING, "vehicle_image_connected": M_AT_LP})
    page.wait_for_timeout(300); settle(page)
    t.check(src(page) == "/test/fixtures/car.png?authSig=mock" and page.evaluate(resolves) == 2,
            "media items: the charging picture, and the one at the charge point resolved with it", f"{src(page)}, {page.evaluate(resolves)} request(s)")
    page.evaluate(set_states, NOT_CHARGING); settle(page)
    t.check(src(page) == "/test/fixtures/ex30_off.png?authSig=mock" and page.evaluate(resolves) == 2,
            "charging stops: the picture at the charge point at once, without a new request", f"{src(page)}, {page.evaluate(resolves)} request(s)")
    # Each picture is measured once it has loaded, which under load takes longer
    # than any fixed pause: wait for both heights, up to five seconds.
    try:
        page.wait_for_function("""([a, b]) => { const k = JSON.parse(localStorage.getItem('evcc-card-vehicle-picture') || '{}');
            return k[a]?.height > 0 && k[b]?.height > 0; }""", arg=[M_CHARGING, M_AT_LP], timeout=5000)
    except Exception:
        pass
    kept = page.evaluate("JSON.parse(localStorage.getItem('evcc-card-vehicle-picture') || '{}')")
    t.check(kept.get(M_CHARGING, {}).get("height", 0) > 0 and kept.get(M_AT_LP, {}).get("height", 0) > 0 and not errors,
            "each picture keeps the height it took", json.dumps({k: v.get("height") for k, v in kept.items()}))
    done(page)

    t.group("vehicle - commands (vehicle_actions)")
    LOCK = "lock.volvo_ex30_schloss"
    ex30 = lambda page: page.locator(block("ex30"))
    lockchip = lambda page: page.evaluate("""() => { const c = window.__card.shadowRoot.querySelector('.vehicle-block[data-vehicle=ex30] .vehicle-chip.ok, .vehicle-block[data-vehicle=ex30] .vehicle-chip.warn');
        return c ? { tag: c.tagName, text: c.textContent.trim(), cmd: c.dataset.vehicleCmd ?? null, disabled: !!c.disabled } : null; }""")
    page, errors = card()
    t.check(lockchip(page)["tag"] == "SPAN" and ex30(page).locator(".vehicle-actions").count() == 0,
            "without vehicle_actions the card only shows: lock chip without a command, no climate or action buttons", json.dumps(lockchip(page)))
    done(page)

    page, errors = card(config={"mode": "vehicle", "vehicle": "ex30", "vehicle_actions": True})
    t.check(lockchip(page) == {"tag": "BUTTON", "text": "Verriegelt", "cmd": "unlock", "disabled": False}, "with vehicle_actions the lock chip is the switch", json.dumps(lockchip(page)))
    ex30(page).locator("button.vehicle-chip").click(); page.wait_for_timeout(200)
    confirm = ex30(page).locator(".vehicle-confirm")
    t.check(confirm.count() == 1 and "Entriegeln?" in confirm.inner_text() and not svc(page), "unlocking asks first and sends nothing yet", confirm.inner_text() if confirm.count() else "no question")
    confirm.locator('[data-vehicle-confirm="no"]').click(); page.wait_for_timeout(200)
    t.check(ex30(page).locator(".vehicle-confirm").count() == 0 and not svc(page), "cancel sends nothing")
    ex30(page).locator("button.vehicle-chip").click(); page.wait_for_timeout(200)
    ex30(page).locator('[data-vehicle-confirm="yes"]').click(); page.wait_for_timeout(300)
    t.check(svc(page)[-1:] == [{"domain": "lock", "service": "unlock", "data": {"entity_id": LOCK}}], "yes → lock.unlock", json.dumps(svc(page)[-1:]))
    t.check(lockchip(page) == {"tag": "BUTTON", "text": "Wird entriegelt …", "cmd": "unlock", "disabled": True},
            "until HA reports the lock open, the chip says the command runs", json.dumps(lockchip(page), ensure_ascii=False))
    page.evaluate(f"""() => {{ const h = window.__hass; h.states = {{ ...h.states, '{LOCK}': {{ ...h.states['{LOCK}'], state: 'unlocked' }} }}; window.__card.hass = {{ ...h }}; }}""")
    settle(page)
    t.check(lockchip(page) == {"tag": "BUTTON", "text": "Entriegelt", "cmd": "lock", "disabled": False}, "HA reports it open: the chip offers to lock", json.dumps(lockchip(page)))
    ex30(page).locator("button.vehicle-chip").click(); page.wait_for_timeout(300)
    t.check(svc(page)[-1:] == [{"domain": "lock", "service": "lock", "data": {"entity_id": LOCK}}] and ex30(page).locator(".vehicle-confirm").count() == 0,
            "locking goes at once, without asking", json.dumps(svc(page)[-1:]))

    climate = ex30(page).locator(".vehicle-climate .vehicle-cmd-btn")
    t.check(climate.all_inner_texts() == ["Starten", "Stoppen"], "a start/stop pair of buttons: two buttons for the climate", json.dumps(climate.all_inner_texts()))
    climate.first.click(); page.wait_for_timeout(300)
    t.check(svc(page)[-1:] == [{"domain": "button", "service": "press", "data": {"entity_id": "button.volvo_ex30_klimatisierung_starten"}}]
            and ex30(page).locator(".vehicle-confirm").count() == 0, "starting the climate goes without asking", json.dumps(svc(page)[-1:]))

    acts = ex30(page).locator(".vehicle-actions-list .vehicle-cmd-btn")
    t.check(acts.count() == 3 and not acts.first.is_visible(), "the other buttons are folded away", str(acts.count()))
    ex30(page).locator("[data-vehicle-actions]").click(); page.wait_for_timeout(200)
    names = acts.all_inner_texts()
    t.check(names == ["Blinken", "Hupen", "Hupen & Blinken"] and acts.first.is_visible(), "unfolded: the buttons by their HA names", json.dumps(names, ensure_ascii=False))
    n = len(svc(page))
    acts.nth(1).click(); page.wait_for_timeout(200)
    t.check("Hupen?" in ex30(page).locator(".vehicle-confirm").inner_text() and len(svc(page)) == n, "every other button asks first")
    ex30(page).locator('[data-vehicle-confirm="yes"]').click(); page.wait_for_timeout(300)
    t.check(svc(page)[-1:] == [{"domain": "button", "service": "press", "data": {"entity_id": "button.volvo_ex30_hupen"}}], "yes → button.press", json.dumps(svc(page)[-1:]))
    t.check(not errors, "no console errors", "; ".join(errors)[:200])
    done(page)

    # A climate entity on the device: one button that follows its state, and a chip while it runs.
    page, errors = card(config={"mode": "vehicle", "vehicle": "ex30", "vehicle_actions": True})
    page.evaluate("""() => { const h = window.__hass, id = 'climate.volvo_ex30_klima';
        h.entities = { ...h.entities, [id]: { entity_id: id, platform: 'volvo', device_id: 'f1c0de00volvoex30fixture000000001' } };
        h.states = { ...h.states, [id]: { entity_id: id, state: 'off', attributes: {}, last_updated: new Date().toISOString() } };
        window.__card.hass = { ...h }; }""")
    settle(page)
    climate = ex30(page).locator(".vehicle-climate .vehicle-cmd-btn")
    t.check(climate.all_inner_texts() == ["Starten"], "a climate entity: one button, off → start", json.dumps(climate.all_inner_texts()))
    climate.first.click(); page.wait_for_timeout(300)
    t.check(svc(page)[-1:] == [{"domain": "climate", "service": "turn_on", "data": {"entity_id": "climate.volvo_ex30_klima"}}], "→ climate.turn_on", json.dumps(svc(page)[-1:]))
    page.evaluate("""() => { const h = window.__hass, id = 'climate.volvo_ex30_klima';
        h.states = { ...h.states, [id]: { ...h.states[id], state: 'heat_cool' } }; window.__card.hass = { ...h }; }""")
    settle(page)
    chips = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.vehicle-block[data-vehicle=ex30] .vehicle-chip')].map(c => c.textContent.trim())")
    t.check(climate.all_inner_texts() == ["Stoppen"] and "Klimatisierung an" in chips, "running: the button stops it, a chip says it runs", json.dumps([climate.all_inner_texts(), chips], ensure_ascii=False))
    done(page)

    # The sorting by class, unit and words is a guess, and a guess has to be
    # correctable: vehicle_entities names the entity of a role, switches a role
    # off and says which functions the card offers.
    t.group("vehicle - entities by hand (vehicle_entities)")
    SERVICE = "sensor.volvo_ex30_reichweite_bis_wartung"
    CHIPS   = "[...window.__card.shadowRoot.querySelectorAll('.vehicle-block[data-vehicle=ex30] .vehicle-chip')].map(e => [e.className.replace('vehicle-chip', '').trim(), e.textContent.trim(), e.dataset.moreInfo || ''])"
    page, errors = card(set=UNPLUGGED, config={"mode": "vehicle", "vehicle": "ex30", "vehicle_entities": {"range": SERVICE}})
    info = page.evaluate(values)
    t.check(info == [["sensor.volvo_ex30_batterie", "72 %"], [SERVICE, "18525 km"], ["sensor.volvo_ex30_kilometerstand", "11503 km"]]
            and not errors, "a configured entity takes its role, even one the sorting ruled out", json.dumps(info))
    done(page)

    page, errors = card(set=UNPLUGGED, config={"mode": "vehicle", "vehicle": "ex30", "vehicle_entities": {"soc": "none", "location": "none"}})
    info = page.evaluate(values)
    got  = page.evaluate(CHIPS)
    t.check(info == [["sensor.evcc_ex30_configvehicle_soc", "52 %"], ["sensor.volvo_ex30_reichweite_bis_batterie_leer", "257 km"],
                     ["sensor.volvo_ex30_kilometerstand", "11503 km"]]
            and not any(c[2] == "device_tracker.volvo_ex30_standort" for c in got),
            "a role switched off drops its chip and falls back to what evcc knows", json.dumps([info, got], ensure_ascii=False))
    page.locator(block("ex30")).locator("[data-vehicle-details]").click(); page.wait_for_timeout(200)
    rows = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.vehicle-block[data-vehicle=ex30] .vehicle-detail')].map(e => e.dataset.moreInfo)")
    t.check("sensor.volvo_ex30_batterie" in rows, "the entity the role let go turns up in the details", json.dumps(rows[:4]))
    done(page)

    # A vehicle the search finds no device for: the configuration alone gives it
    # values, and the card takes them like a device's.
    ID7 = "[...window.__card.shadowRoot.querySelectorAll('.vehicle-block[data-vehicle=id7] .soc-label-row [data-more-info]')].map(e => [e.dataset.moreInfo, e.textContent.trim()])"
    page, errors = card(set=UNPLUGGED, config={"mode": "vehicle", "vehicle": "id7", "vehicle_entities": {
        "soc": "sensor.volvo_ex30_batterie", "range": "sensor.volvo_ex30_reichweite_bis_batterie_leer"}})
    info = page.evaluate(ID7)
    t.check(info == [["sensor.volvo_ex30_batterie", "72 %"], ["sensor.volvo_ex30_reichweite_bis_batterie_leer", "257 km"]]
            and page.locator(block("id7")).locator(".vehicle-hint").count() == 0 and not errors,
            "a vehicle without a device shows what the configuration names, and needs no hint", json.dumps(info))
    done(page)

    page, errors = card(config={"mode": "vehicle", "vehicle": "ex30", "vehicle_actions": True,
                                "vehicle_entities": {"actions": ["button.volvo_ex30_hupen", "script.gibt_es_nicht"]}})
    ex30(page).locator("[data-vehicle-actions]").click(); page.wait_for_timeout(200)
    acts = ex30(page).locator(".vehicle-actions-list .vehicle-cmd-btn")
    t.check(acts.all_inner_texts() == ["Hupen"], "exactly the configured functions; one whose entity does not exist stays out",
            json.dumps(acts.all_inner_texts()))
    page.evaluate("""() => { const h = window.__hass, id = 'script.ex30_fenster_zu';
        h.entities = { ...h.entities, [id]: { entity_id: id, platform: 'script', device_id: null, name: 'Fenster zu' } };
        h.states = { ...h.states, [id]: { entity_id: id, state: 'off', attributes: {}, last_updated: new Date().toISOString() } };
        window.__card.hass = { ...h }; }""")
    page.evaluate("""() => { const c = window.__card, cfg = { ...c._config,
        vehicle_entities: { actions: ['button.volvo_ex30_hupen', 'script.ex30_fenster_zu'] } };
        c.setConfig(cfg); c.hass = { ...window.__hass }; }""")
    settle(page)
    acts = ex30(page).locator(".vehicle-actions-list .vehicle-cmd-btn")
    if not acts.first.is_visible(): ex30(page).locator("[data-vehicle-actions]").click(); page.wait_for_timeout(200)
    t.check(acts.all_inner_texts() == ["Hupen", "Fenster zu"], "a script is a function like a button, in the configured order",
            json.dumps(acts.all_inner_texts()))
    n = len(svc(page))
    acts.nth(1).click(); page.wait_for_timeout(200)
    ex30(page).locator('[data-vehicle-confirm="yes"]').click(); page.wait_for_timeout(300)
    t.check(svc(page)[n:] == [{"domain": "script", "service": "turn_on", "data": {"entity_id": "script.ex30_fenster_zu"}}],
            "a script is turned on, a button pressed", json.dumps(svc(page)[n:]))
    done(page)

    page, errors = card(config={"mode": "vehicle", "vehicle": "ex30", "vehicle_actions": True, "vehicle_entities": {"actions": []}})
    t.check(ex30(page).locator(".vehicle-actions-list").count() == 0 and ex30(page).locator(".vehicle-climate").count() == 1
            and not errors, "an empty list means no functions, the climate is none of them", "")
    done(page)

    # A switch in the lock role is switched, not locked: the service follows the
    # domain of the entity the configuration named.
    page, errors = card(config={"mode": "vehicle", "vehicle": "ex30", "vehicle_actions": True,
                                "vehicle_entities": {"lock": "switch.volvo_ex30_verriegelung"}})
    page.evaluate("""() => { const h = window.__hass, id = 'switch.volvo_ex30_verriegelung';
        h.entities = { ...h.entities, [id]: { entity_id: id, platform: 'volvo', device_id: 'f1c0de00volvoex30fixture000000001', name: 'Verriegelung' } };
        h.states = { ...h.states, [id]: { entity_id: id, state: 'on', attributes: {}, last_updated: new Date().toISOString() } };
        window.__card.hass = { ...h }; }""")
    settle(page)
    t.check(lockchip(page) == {"tag": "BUTTON", "text": "Verriegelt", "cmd": "unlock", "disabled": False},
            "a switch that is on reads as locked", json.dumps(lockchip(page)))
    n = len(svc(page))
    ex30(page).locator("button.vehicle-chip").click(); page.wait_for_timeout(200)
    ex30(page).locator('[data-vehicle-confirm="yes"]').click(); page.wait_for_timeout(300)
    t.check(svc(page)[n:] == [{"domain": "switch", "service": "turn_off", "data": {"entity_id": "switch.volvo_ex30_verriegelung"}}],
            "unlocking it turns the switch off", json.dumps(svc(page)[n:]))
    done(page)

    t.group("vehicle - charge plan while plugged in")
    entry = json.loads((ROOT / "test/fixtures/entity_registry.json").read_text(encoding="utf-8"))[0]["config_entry_id"]
    page, errors = card()
    fold = page.locator(block("ex30")).locator('[data-vehicle-fold="plan"]')
    plan = page.locator(block("ex30")).locator(".plan-block[data-lp]")
    previews = "window.__hass.wsCalls.filter(c => c.type === 'evcc_intg/plan_preview').length"
    t.check(fold.count() == 1 and plan.count() == 0 and "Kein Plan" in fold.inner_text() and page.evaluate(previews) == 0,
            "the plan is folded to one line (no plan yet), and folded it asks ha-evcc for no preview", fold.inner_text() if fold.count() else "missing")
    fold.click(); page.wait_for_timeout(300)
    t.check(plan.count() == 1 and plan.get_attribute("data-lp") == "openwb" and not errors,
            "unfolded, the vehicle plugged in at openwb gets the plan block of its loadpoint, also without a plan", "")
    page.evaluate("() => { window.__card._lastRenderKey = null; window.__card._render(); }"); page.wait_for_timeout(200)
    t.check(plan.count() == 1 and page.evaluate(previews) >= 1,
            "it stays unfolded through a render and now asks for the preview", f"{page.evaluate(previews)} preview call(s)")
    t.check(plan.locator("input.plan-time-input").count() == 1 and plan.locator("input.plan-soc-range").count() == 1
            and plan.locator("button.plan-btn.save").count() == 1 and plan.locator("button.plan-btn.delete").count() == 0,
            "with time, target and a save button, nothing to delete yet", "")
    t.check(plan.locator("select.plan-vehicle-select").count() == 0,
            "and no vehicle select: the card is about this vehicle and puts no other one on the loadpoint", "")
    soc = int(plan.locator("input.plan-soc-range").input_value())
    plan.locator("input.plan-time-input").fill("2030-01-04T07:00"); plan.locator("input.plan-time-input").dispatch_event("change")
    plan.locator("button.plan-btn.save").click(); page.wait_for_timeout(300)
    t.check(svc(page)[-1:] == [{"domain": "evcc_intg", "service": "set_vehicle_plan",
                                "data": {"vehicle": "db:18", "soc": soc, "startdate": "2030-01-04 07:00:00", "config_entry_id": entry}}],
            "save sets the plan of this vehicle (evcc_intg.set_vehicle_plan with its evcc id)", json.dumps(svc(page)[-1:]))
    done(page)

    page, errors = card(set={"sensor.evcc_openwb_effective_plan_time": "2030-01-04T06:00:00+00:00",
                             "sensor.evcc_openwb_effective_plan_soc": "70", "binary_sensor.evcc_openwb_plan_active": "on",
                             "sensor.evcc_openwb_vehicle_plans_time": "2030-01-04T06:00:00+00:00"})
    fold = page.locator(block("ex30")).locator('[data-vehicle-fold="plan"]')
    t.check(fold.locator(".plan-badge.active").count() == 1 and "70 %" in fold.inner_text() and ":00" in fold.inner_text(),
            "folded, the line says when, how far and that it charges by plan", fold.inner_text())
    fold.click(); page.wait_for_timeout(300)
    plan = page.locator(block("ex30")).locator(".plan-block[data-lp]")
    t.check(plan.locator("input.plan-time-input").count() == 1 and plan.locator("input.plan-time-input").input_value() == "2030-01-04T07:00"
            and "70 %" in plan.locator("button.plan-soc-val").inner_text() and not errors,
            "a running plan fills the fields and says it charges by plan", plan.inner_text()[:120])
    plan.locator("button.plan-btn.delete").click(); page.wait_for_timeout(300)
    t.check(svc(page)[-1:] == [{"domain": "evcc_intg", "service": "del_vehicle_plan", "data": {"vehicle": "db:18", "config_entry_id": entry}}],
            "delete removes the plan of this vehicle (evcc_intg.del_vehicle_plan)", json.dumps(svc(page)[-1:]))
    done(page)

    page, errors = card(attrs={"select.evcc_openwb_vehicle_name": {"vehicle": {"id": "ex30", "name": "EX30", "capacity": 0}}})
    page.locator(block("ex30")).locator('[data-vehicle-fold="plan"]').click(); page.wait_for_timeout(300)
    plan = page.locator(block("ex30")).locator(".plan-block[data-lp]")
    t.check(plan.locator('input.plan-soc-range[data-kind="energy"]').count() == 1 and "kWh" in plan.inner_text(),
            "a vehicle evcc plans in kWh gets the energy target, as in the plan mode", plan.inner_text()[:120] if plan.count() else "missing")
    done(page)

    page, errors = card(set=UNPLUGGED)
    t.check(page.locator(in_card('[data-vehicle-fold="plan"]')).count() == 0 and not errors,
            "unplugged there is no plan block: ha-evcc reports the plan only through the loadpoint", "")
    done(page)

    t.group("vehicle - registries that change while no state does")
    # HA delivers the states before the entity and device registries on page
    # load; the vehicle's device is found in the registries, so a new registry
    # has to reach the card even though no state moved.
    page, errors = card(set=UNPLUGGED)
    chips = lambda: page.locator(block("ex30")).locator(".vehicle-chip").count()
    before = chips()
    page.evaluate("""() => { const h = window.__hass; window.__reg = { entities: h.entities, devices: h.devices };
        window.__card.hass = { ...h, entities: {}, devices: {} }; }""")
    page.wait_for_timeout(700)
    without = chips()
    page.evaluate("() => { window.__card.hass = { ...window.__hass, ...window.__reg }; }")
    page.wait_for_timeout(700)
    t.check(before > 0 and without == 0 and chips() == before and not errors,
            "the device goes with its registry entry and comes back with it, with the same states", f"{before} -> {without} -> {chips()} chips")
    done(page)

    t.group("vehicle - which vehicle, missing data, second instance")
    # A card that does not name its vehicle: with one vehicle it is clear, with
    # several the card asks instead of picking one of them.
    for cfg, want, label in (({"mode": "vehicle", "vehicle": "id7"}, ["id7"], "the configured vehicle"),
                             ({"mode": "vehicle", "vehicle": "EX30"}, ["ex30"], "a name compared without case"),
                             ({"mode": "vehicle", "vehicles": ["id7"]}, ["id7"], "a list of one, the shape the mode started with")):
        page, errors = card(config=cfg)
        slugs = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.vehicle-block')].map(b => b.dataset.vehicle)")
        t.check(slugs == want and not errors, f"vehicle option: {label}", str(slugs))
        done(page)
    page, errors = card(config={"mode": "vehicle"})
    empty = page.locator(in_card(".empty")).inner_text()
    t.check(page.locator(in_card(".vehicle-block")).count() == 0 and "Wähle das Fahrzeug" in empty and "ex30" in empty and "id7" in empty and not errors,
            "with several vehicles and none named the card asks, naming the ones that exist", empty[:150])
    done(page)
    ID7_ALL = [e for e in json.loads((ROOT / "test/fixtures/states.json").read_text(encoding="utf-8")) if "id7" in e]
    page, errors = card(config={"mode": "vehicle"}, drop=ID7_ALL)
    slugs = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.vehicle-block')].map(b => b.dataset.vehicle)")
    t.check(slugs == ["ex30"] and not errors, "with one vehicle in the installation the card needs no name", str(slugs))
    done(page)
    page, errors = card(config={"mode": "vehicle", "vehicle": "tesla"})
    empty = page.locator(in_card(".empty")).inner_text()
    t.check("ex30" in empty and "id7" in empty and "tesla" in empty and "kennt evcc nicht" in empty and "Wähle das Fahrzeug" not in empty,
            "an unknown vehicle is said as such, naming the ones that exist, instead of asking to pick one", empty[:200])
    done(page)
    page, errors = card(config={"mode": "vehicle", "vehicle": "ex30", "title": "Mein Volvo"})
    t.check(page.locator(block("ex30")).locator(".lp-name").inner_text().strip().upper() == "MEIN VOLVO", "title names the vehicle", "")
    done(page)
    CONFIGVEHICLE = [f"sensor.evcc_ex30_configvehicle_{k}" for k in ("soc", "range", "odometer", "limitsoc")]
    page, errors = card(set=UNPLUGGED, vehicle_device=False, drop=CONFIGVEHICLE)
    ex30 = page.locator(block("ex30"))
    hint = ex30.locator(".vehicle-hint").inner_text() if ex30.count() else "missing"
    t.check(ex30.count() == 1 and "erweiterten Fahrzeugdaten" in hint and "Admin-Passwort" in hint and ex30.locator('[data-vehicle-fold="rplan"]').count() == 1
            and ex30.locator(".lp-disabled-warn").count() == 0 and not errors,
            "without the extended vehicle data the block stays, with a hint naming option and password", hint[:200])
    done(page)
    # evcc's settings of the vehicle are no readings: the loadpoint's sensors
    # that end alike make no vehicle of their own
    page, errors = card(config={"mode": "vehicle"})
    empty = page.locator(in_card(".empty")).inner_text()
    t.check("openwb" not in empty.lower() and "wp_" not in empty.lower(), "effective_limit_soc and vehicle_limit_soc of a loadpoint are no vehicle", empty[:200])
    done(page)
    page, errors = card(set=UNPLUGGED, vehicle_device=False, disable=CONFIGVEHICLE)
    hint = page.locator(block("ex30")).locator(".vehicle-hint").inner_text()
    t.check("deaktiviert" in hint and "Admin-Passwort" in hint and not errors,
            "sensors created but disabled: the hint says so, and that enabling needs the password", hint[:200])
    done(page)
    page, errors = card(second={"prefix": "evcc_demo_"})
    slugs = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.vehicle-block')].map(b => b.dataset.vehicle)")
    t.check(slugs == ["ex30"] and not errors, "the card stays on its own installation's vehicle", str(slugs))
    done(page)


def render_attrs():
    """RENDER_ATTRS as the source declares it, so the test cannot drift from it."""
    src = (ROOT / "src/core/constants.js").read_text(encoding="utf-8")
    m = re.search(r"export const RENDER_ATTRS = \[(.*?)\]", src, re.S)
    return sorted(re.findall(r'"([^"]+)"', m.group(1))) if m else []


def stats_period(browser, port, t):
    """`stats_period` steers the stats mode and the compact footer.

    The editor writes month/year/total/none, older dashboards may still carry
    30d/365d/thisYear, which land on the month or the year. Every value has to
    land on the period the user asked for.
    """
    # config value -> active scope tab of the stats mode
    CASES = [
        ("month",    "month"),
        ("year",     "year"),
        ("total",    "total"),
        ("none",     "month"),    # none only hides the footer
        ("30d",      "month"),
        ("365d",     "year"),
        ("thisYear", "year"),
        (None,       "month"),    # unconfigured: newest month
    ]
    active = """(() => { const el = window.__card.shadowRoot.querySelector('.stats-period-tab.active');
                         return el ? el.dataset.scope : null; })()"""

    t.group("stats_period - stats mode")
    for value, want in CASES:
        config = {"mode": "stats"}
        if value: config["stats_period"] = value
        page = new_page(browser, 480, 1200)
        errors = open_card(page, port, config=config)
        got = page.evaluate(active)
        t.check(got == want and not errors, f"stats_period: {value or '(unset)'} selects {want}",
                f"got {got}; {'; '.join(errors)[:120]}")
        done(page)

    # The compact footer under site/grid/flow carries the same period. `none`
    # is about this footer only, it never hides the tabs of the stats mode.
    loc = json.loads((ROOT / f"dist/locales/{LOCALE.split('-')[0]}.json").read_text(encoding="utf-8"))
    # config value -> label key of the footer, None where it is hidden
    FOOTER = [
        ("month",    "statsPeriodMonth"),
        ("year",     "statsPeriodYear"),
        ("total",    "statsPeriodTotal"),
        ("30d",      "statsPeriodMonth"),
        ("365d",     "statsPeriodYear"),
        ("thisYear", "statsPeriodYear"),
        (None,       "statsPeriodTotal"),
        ("none",     None),
    ]

    t.group("stats_period - compact footer")
    for value, want_key in FOOTER:
        config = {"mode": "site"}
        if value: config["stats_period"] = value
        page = new_page(browser, 480, 1600)
        errors = open_card(page, port, config=config)
        foot = page.locator(in_card(".stats-footer"))
        name = f"footer with stats_period {value or '(unset)'}"
        if want_key is None:
            t.check(foot.count() == 0 and not errors, f"{name}: hidden", f"found {foot.count()}")
        else:
            # the label is uppercased in CSS, so compare case-insensitively
            got = page.locator(in_card(".stats-footer .sf-period")).inner_text().strip()
            want = loc[want_key]
            t.check(got.casefold() == want.casefold() and not errors, f"{name}: says {want}", f"got {got}")
        done(page)

    # stats_exclude_loadpoints leaves the sessions of a loadpoint out of the
    # stats mode and of the footer. The config names the loadpoint by its key
    # (wp), the sessions by its evcc title (WP).
    t.group("stats_exclude_loadpoints - sessions left out")
    hero = "() => window.__card.shadowRoot.querySelector('.stats-hero-val')?.textContent.trim() || ''"
    groups = "() => [...window.__card.shadowRoot.querySelectorAll('.stats-group-name')].map(e => e.textContent.trim())"
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "stats", "stats_period": "total"})
    all_kwh, all_groups = page.evaluate(hero), page.evaluate(groups)
    done(page)
    page = new_page(browser, 480, 1400)
    errors += open_card(page, port, config={"mode": "stats", "stats_period": "total", "stats_exclude_loadpoints": ["wp"]})
    ex_kwh, ex_groups = page.evaluate(hero), page.evaluate(groups)
    t.check(all_kwh.startswith("2532") and ex_kwh.startswith("2431") and not errors,
            "stats: the excluded loadpoint's energy is not counted", f"{all_kwh} -> {ex_kwh}; {'; '.join(errors)[:120]}")
    t.check("WP" in all_groups and "WP" not in ex_groups, "stats: the excluded loadpoint leaves the breakdown", f"{all_groups} -> {ex_groups}")
    done(page)
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "site", "stats_exclude_loadpoints": ["wp"]})
    foot = page.locator(in_card(".stats-footer .sf-val")).first.inner_text().strip()
    t.check(foot.startswith("2431") and not errors, "footer: the excluded loadpoint is not counted", foot)
    done(page)

    # The period stepper runs across the turn of the year and stops at the
    # month of the first session (July 2025 in the fixture).
    t.group("stats - period stepper")
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "stats", "stats_period": "month"})
    goto = lambda y, m: page.evaluate(f"() => {{ const c = window.__card; c._statsYearSel = {y}; c._statsMonthSel = {m}; c._lastRenderKey = null; c._render(); }}")
    label = lambda: page.locator(in_card(".stats-step-label")).inner_text().strip()
    step = lambda d: (page.locator(in_card(f'.stats-step-btn[data-stats-step="{d}"]')).click(), page.wait_for_timeout(100))
    goto(2026, 0); step("prev")
    t.check(label() == "Dezember 2025", "back from January 2026 lands on December 2025", label())
    step("next")
    t.check(label() == "Januar 2026", "and forward again on January 2026", label())
    goto(2025, 6)
    prev = page.locator(in_card('.stats-step-btn[data-stats-step="prev"]'))
    t.check(label() == "Juli 2025" and prev.is_disabled() and not errors, "at the month of the first session the stepper stops", f"{label()}, prev disabled={prev.is_disabled()}")
    page.locator(in_card('.stats-period-tab[data-scope="year"]')).click(); page.wait_for_timeout(100)
    t.check(label() == "2025" and prev.is_disabled(), "the year scope steps whole years from the same selection", label())
    # The axis of small values: a step below 1 gets the decimals it needs, so
    # no two lines read the same, in the decimal mark of the language.
    axis = page.evaluate("""() => { const c = window.__card;
      const b = v => ({ total: v, seg: { total: v }, tick: false, labelStr: "", labelFull: "" });
      const html = c._renderSessionChart([b(0.12), b(0.07)], "cost", "EUR");
      const d = document.createElement("div"); d.innerHTML = html;
      return [...d.querySelectorAll("svg text")].map(e => e.textContent).filter(s => /^[0-9]/.test(s)); }""")
    t.check(axis == ["0,00", "0,05", "0,10", "0,15"], "an axis step of 0.05 reads 0,00 0,05 0,10 0,15", str(axis))
    done(page)


def stats_refresh(browser, port, t):
    """The stats mode on a page that stays open (review of 0.10.6): it fetches
    what is past its TTL although no state it reads moves, and shows the newest
    month until the user pages."""
    CALLS = "(t) => window.__hass.wsCalls.filter(m => m.type === t).length"
    SESS, HIST = "evcc_intg/sessions", "evcc_intg/energy_history"
    fast   = lambda page: page.evaluate("""() => { const c = window.__card; clearTimeout(c._statsRefreshTimer); c._statsRefreshTimer = null;
        c._statsRefreshMs = 100; c._statsScheduleRefresh(); }""")
    expire = lambda page: page.evaluate("() => { for (const v of Object.values(window.__card._wsCache)) v.ts -= 6 * 60e3; }")
    label  = lambda page: page.locator(in_card(".stats-step-label")).inner_text().strip()
    step   = lambda page, d: (page.locator(in_card(f'[data-stats-step="{d}"]')).click(), page.wait_for_timeout(50))
    # One more session, `created` then, in the list the card holds.
    def session(page, created):
        page.evaluate("""(created) => { const c = window.__card, e = c._wsCache["sessions::"];
            e.result = { data: { ...e.result.data, sessions: [...e.result.data.sessions, { ...e.result.data.sessions[0], created, finished: created }] } };
            e.ts = Date.now(); c._render(); }""", created)
        page.wait_for_timeout(50)

    for name, typ, eh in (("charging", SESS, False), ("heating", HIST, True)):
        t.group(f"stats_refresh - {name}")
        page = new_page(browser, 480, 1400)
        errors = open_card(page, port, mode="stats", energy_history=eh)
        if eh: page.locator(in_card('[data-stats-kind="heating"]')).click(); settle(page)
        n = page.evaluate(CALLS, typ)
        fast(page); page.wait_for_timeout(500)
        t.check(page.evaluate(CALLS, typ) == n, "data within its TTL: rendering asks for nothing", f"{page.evaluate(CALLS, typ)} vs {n}")
        page.locator(in_card(".evcc-bar")).first.hover(); page.wait_for_timeout(50)
        tip = lambda: page.evaluate("(() => { const e = window.__card.shadowRoot.querySelector('.evcc-chart-tooltip'); return e.hidden ? null : e.textContent; })()")
        shown = tip()
        expire(page); page.wait_for_timeout(900)
        want = n + (2 if eh else 1)
        t.check(page.evaluate(CALLS, typ) == want, "past its TTL it is fetched once, without a state that moved", f"{page.evaluate(CALLS, typ)} vs {want}")
        t.check(shown and tip() == shown and not errors, "the tooltip stays open meanwhile", f"{shown!r} {tip()!r} {'; '.join(errors)[:120]}")
        done(page)

    t.group("stats_refresh - when nothing is asked for")
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, mode="stats")
    n = page.evaluate(CALLS, SESS)
    page.evaluate("Object.defineProperty(document, 'hidden', { configurable: true, get: () => window.__hid })")
    page.evaluate("window.__hid = true"); fast(page); expire(page); page.wait_for_timeout(400)
    t.check(page.evaluate(CALLS, SESS) == n, "a hidden page asks for nothing")
    page.evaluate("() => { window.__card._hass = { ...window.__card._hass, connected: false }; window.__hid = false; }"); page.wait_for_timeout(400)
    t.check(page.evaluate(CALLS, SESS) == n, "nor does one without a connection to HA")
    page.evaluate("() => { window.__card._hass = { ...window.__card._hass, connected: true }; }"); page.wait_for_timeout(400)
    t.check(page.evaluate(CALLS, SESS) == n + 1, "connected and visible again it does", f"{page.evaluate(CALLS, SESS)} vs {n + 1}")
    page.evaluate("() => { const c = window.__card; window.__par = c.parentNode; c.remove(); }"); expire(page); page.wait_for_timeout(300)
    t.check(page.evaluate("!window.__card._statsRefreshTimer") and page.evaluate(CALLS, SESS) == n + 1, "a detached card has no timer")
    page.evaluate("window.__par.append(window.__card)"); page.wait_for_timeout(400)
    t.check(page.evaluate(CALLS, SESS) == n + 2, "mounted again it goes on", f"{page.evaluate(CALLS, SESS)} vs {n + 2}")
    page.evaluate("window.__card.setConfig({ mode: 'priority' })"); page.wait_for_timeout(300)
    t.check(page.evaluate("!window.__card._statsRefreshTimer") and not errors, "another mode ends it", "; ".join(errors)[:200])
    done(page)

    t.group("stats_refresh - the newest month and year")
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, mode="stats", lang="en")
    t.check(label(page) == "September 2026", "the card opens on the month of the last session", label(page))
    session(page, "2026-10-02T10:00:00+02:00")
    t.check(label(page) == "October 2026", "a session in the next month: the view moves on", label(page))
    step(page, "prev"); session(page, "2026-11-02T10:00:00+01:00")
    t.check(label(page) == "September 2026", "a month the user paged to stays", label(page))
    step(page, "next"); a = label(page); step(page, "next"); b = label(page)
    session(page, "2027-01-02T10:00:00+01:00")
    t.check([a, b, label(page)] == ["October 2026", "November 2026", "January 2027"], "paged back to the newest month it follows again, over the turn of the year", str([a, b, label(page)]))
    page.locator(in_card('[data-scope="year"]')).click(); page.wait_for_timeout(50)
    y = [label(page)]
    session(page, "2028-01-02T10:00:00+01:00"); y.append(label(page))
    step(page, "prev"); session(page, "2029-01-02T10:00:00+01:00"); y.append(label(page))
    t.check(y == ["2027", "2028", "2027"] and not errors, "the year does the same", str(y))
    done(page)


def stats_heating(browser, port, t):
    """The heating view of the stats mode (#224): with ha-evcc's energy_history
    the heating loadpoints are read from evcc's energy history and leave the
    charging view (sessions). The mock generates the history (test/mock-hass.js),
    the expected sums are computed here from the same formula."""
    import math
    from datetime import date, timedelta
    def wp(d):   # the heat pump of the mock, kWh per day, rounded like Math.round
        return math.floor((14 + 11 * math.cos(2 * math.pi * ((d.month - 1) * 30.4 + d.day - 15) / 365)) * 10 + 0.5) / 10
    days = [date(2025, 7, 1) + timedelta(n) for n in range((date(2026, 9, 18) - date(2025, 7, 1)).days + 1)]
    want = lambda pick: sum(wp(d) for d in days if pick(d))
    # like the card's kWh figures: whole above 100, else one decimal with a point
    shown = lambda v: str(math.floor(v + 0.5)) if v >= 100 else f"{v:.1f}"
    hero = lambda page: page.evaluate("() => window.__card.shadowRoot.querySelector('.stats-hero-val')?.firstChild?.textContent.trim() || ''")
    kinds = lambda page: page.evaluate("() => [...window.__card.shadowRoot.querySelectorAll('[data-stats-kind]')].map(b => b.dataset.statsKind + (b.classList.contains('active') ? '*' : ''))")
    calls = lambda page: page.evaluate("window.__hass.wsCalls.filter(c => c.type === 'evcc_intg/energy_history')")
    def kind(page, k):
        page.locator(in_card(f'[data-stats-kind="{k}"]')).click(); settle(page)
    def scope(page, k):
        page.locator(in_card(f'.stats-period-tab[data-scope="{k}"]')).click(); settle(page)

    t.group("stats_heating - without energy_history")
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "stats", "stats_period": "total"})
    t.check(kinds(page) == [] and hero(page).startswith("2532") and not errors,
            "an ha-evcc without the command: no switch, the heat pump's sessions count as before", f"{kinds(page)} {hero(page)}")
    done(page)

    t.group("stats_heating - charging view")
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "stats", "stats_period": "total"}, energy_history=True)
    t.check(kinds(page) == ["charging*", "heating"], "the switch shows charging first", str(kinds(page)))
    t.check(hero(page).startswith("2431") and not errors, "charging leaves the heating loadpoint's sessions out", f"{hero(page)}; {'; '.join(errors)[:120]}")
    groups = page.evaluate("() => [...window.__card.shadowRoot.querySelectorAll('.stats-group-name')].map(e => e.textContent.trim())")
    t.check("WP" not in groups, "and its breakdown too", str(groups))
    t.check(calls(page) == [], "the charging view asks for no energy history", str(calls(page)))
    done(page)
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "site"}, energy_history=True)
    foot = page.locator(in_card(".stats-footer .sf-val")).first.inner_text().strip()
    t.check(foot.startswith("2431") and not errors, "the footer under site counts charging only", foot)
    done(page)

    t.group("stats_heating - heating view")
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "stats", "stats_period": "month"}, energy_history=True)
    kind(page, "heating")
    t.check(kinds(page) == ["charging", "heating*"], "the switch turns to heating", str(kinds(page)))
    sep = want(lambda d: d.year == 2026 and d.month == 9)
    t.check(hero(page) == shown(sep), "month: the heat pump's energy of September 2026", f"{hero(page)} vs {shown(sep)}")
    label = page.locator(in_card(".stats-section-title")).first.inner_text().strip()
    bars = page.locator(in_card(".stats-chart-svg rect[fill='var(--primary-color)']")).count()
    t.check(bars == 18, "one bar per day up to today", f"{bars} bars, section {label}")
    c = calls(page)
    t.check(len(c) == 2 and {x["aggregate"] for x in c} == {"day", "month"} and all(x.get("group") == "loadpoint" for x in c),
            "two requests: the months since the start and the days of the month", json.dumps(c))
    day = next((x for x in c if x["aggregate"] == "day"), {})
    t.check(day.get("from") == "2026-08-31T00:00:00Z" and day.get("to") == "2026-10-02T00:00:00Z",
            "the days of the month with a day of margin on each side", json.dumps(day))
    # tooltip of a bar: the device and its energy
    page.locator(in_card('.evcc-bar[data-idx="0"]')).hover(); page.wait_for_timeout(50)
    tip = page.locator(in_card(".evcc-chart-tooltip")).inner_text()
    t.check("WP" in tip and shown(wp(date(2026, 9, 1))) in tip, "the tooltip names the device and the day's energy", tip.replace("\n", " "))
    page.locator(in_card('.stats-step-btn[data-stats-step="prev"]')).click(); settle(page)
    aug = want(lambda d: d.year == 2026 and d.month == 8)
    t.check(hero(page) == shown(aug), "a step back shows August", f"{hero(page)} vs {shown(aug)}")
    n = len(calls(page))
    page.locator(in_card('.stats-step-btn[data-stats-step="next"]')).click(); settle(page)
    t.check(len(calls(page)) == n and hero(page) == shown(sep), "and forward again from the cache", f"{len(calls(page))} vs {n}")
    scope(page, "year")
    y26 = want(lambda d: d.year == 2026)
    bars = page.locator(in_card(".stats-chart-svg rect[fill='var(--primary-color)']")).count()
    t.check(hero(page) == shown(y26) and bars == 9, "year: 2026 in nine month bars", f"{hero(page)} vs {shown(y26)}, {bars} bars")
    t.check(len(calls(page)) == n, "the year needs no request of its own", str(len(calls(page))))
    scope(page, "total")
    t.check(hero(page) == shown(want(lambda d: True)), "total: everything since July 2025", f"{hero(page)} vs {shown(want(lambda d: True))}")
    scope(page, "month")
    page.evaluate("() => { const c = window.__card; c._statsYearSel = 2025; c._statsMonthSel = 6; c._lastRenderKey = null; c._render(); }"); settle(page)
    prev = page.locator(in_card('.stats-step-btn[data-stats-step="prev"]'))
    t.check(prev.is_disabled() and hero(page) == shown(want(lambda d: d.year == 2025 and d.month == 7)),
            "the stepper stops at the first month of the history", f"disabled={prev.is_disabled()} {hero(page)}")
    page.evaluate("() => { const c = window.__card; c._statsYearSel = 2026; c._statsMonthSel = 11; c._lastRenderKey = null; c._render(); }"); settle(page)
    t.check(hero(page) == "0.0" and page.locator(in_card(".stats-chart-loading")).inner_text().strip() == "Keine Heizenergie",
            "a month without energy says so", hero(page))
    kind(page, "charging")
    t.check(page.locator(in_card(".stats-hero .stats-lbl")).first.inner_text().strip().lower() == "geladen gesamt" and not errors,
            "back to charging", "; ".join(errors)[:200])
    # evcc's calendar day, whatever the time zone of the browser
    filed = page.evaluate("""() => window.__card._heatSeries({ data: { series: [{ group: "loadpoint", title: "WP",
        data: [{ start: "2026-09-01T00:00:00+14:00", energy: 3 }, { start: "2026-08-31T00:00:00-12:00", energy: 4 }] },
        { group: "pv", title: "WP", data: [{ start: "2026-09-01T00:00:00Z", energy: 99 }] }] } })""")
    t.check(filed == [{"title": "WP", "slots": [{"y": 2026, "m": 8, "d": 1, "kwh": 3}, {"y": 2026, "m": 7, "d": 31, "kwh": 4}]}],
            "slots are filed under evcc's date, series of other groups are dropped", json.dumps(filed))
    done(page)

    t.group("stats_heating - which views exist")
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "stats", "stats_period": "total", "stats_exclude_loadpoints": ["wp"]}, energy_history=True)
    t.check(kinds(page) == [] and hero(page).startswith("2431") and calls(page) == [] and not errors,
            "the heat pump left out by the config: charging only", f"{kinds(page)} {hero(page)}")
    done(page)
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "stats", "stats_period": "total", "stats_exclude_loadpoints": ["openwb"]}, energy_history=True)
    t.check(kinds(page) == [] and hero(page) == shown(want(lambda d: True)) and not errors,
            "only a heating loadpoint left: the heating view without the switch", f"{kinds(page)} {hero(page)}")
    done(page)
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "stats", "stats_period": "month"}, energy_history="two")
    kind(page, "heating")
    rows = page.evaluate("() => [...window.__card.shadowRoot.querySelectorAll('.stats-group-row')].map(r => r.querySelector('.stats-group-name').textContent.trim() + ' ' + r.querySelector('.stats-group-val').textContent.trim())")
    legend = page.evaluate("() => [...window.__card.shadowRoot.querySelectorAll('.stats-legend .sl-item')].map(e => e.textContent.trim())")
    stab = sum(2.5 for n, d in enumerate(days) if n % 2 == 0 and d.year == 2026 and d.month == 9)
    t.check(rows == [f"WP {shown(sep)} kWh", f"Heizstab {shown(stab)} kWh"] and legend == ["WP", "Heizstab"] and not errors,
            "two heating devices: stacked, in the legend and by device", f"{rows} {legend}")
    t.check(hero(page) == shown(sep + stab), "the total adds both", f"{hero(page)} vs {shown(sep + stab)}")
    done(page)
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "stats", "stats_period": "month", "language": "en"}, energy_history="fail")
    kind(page, "heating")
    note = page.locator(in_card(".stats-note")).inner_text().strip() if page.locator(in_card(".stats-note")).count() else ""
    loc = json.loads((ROOT / "dist/locales/en.json").read_text(encoding="utf-8"))
    t.check(note == loc["statsUnavailable"], "a failed request: the note in place of the data", note)
    done(page)

    t.group("stats_heating - debug view")
    page = new_page(browser, 480, 2400)
    errors = open_card(page, port, config={"mode": "debug"}, energy_history=True)
    text = page.locator(in_card(".debug-section")).filter(has_text="WebSocket API").inner_text()
    line = next((l for l in text.splitlines() if l.startswith("energy history")), "")
    t.check(line == "energy history: 2 loadpoint series, heating: WP" and not errors, "the probe counts the series and names the heating device", line or text[:200])
    report = page.evaluate("() => window.__card._buildDebugReport(true)")
    rline = next((l for l in report.splitlines() if l.startswith("- energy history")), "")
    t.check(rline == "- energy history: 2 loadpoint series, heating: 1", "the masked report gives the number only", rline)
    done(page)


def renderkey(browser, port, t):
    """The render key decides whether a hass update reaches the DOM.

    It is built from the entity states, but the card renders from attributes as
    well: the options of a select, the bounds of a number, vehicle metadata. HA
    hands out a new state object for a pure attribute change, so those have to be
    part of the key or the card keeps showing the previous options and bounds.
    """
    t.group("renderkey - attribute changes reach the DOM")
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"})
    page.evaluate("""() => {
      const c = window.__card, orig = c._render.bind(c);
      window.__renders = 0;
      c._render = function (...a) { window.__renders++; return orig(...a); };
      // Push a new hass object the way HA does, after mutating the state table.
      window.__push = (mut) => {
        const st = { ...window.__hass.states };
        if (mut) mut(st);
        window.__hass.states = st;
        window.__card.hass = { ...window.__hass, states: st };
      };
    }""")
    # One state change first: straight after mount _lastRenderKey is still null,
    # which would make the next update render no matter what the key says.
    page.evaluate("""() => window.__push(st => {
      const id = 'sensor.evcc_openwb_charge_power';
      st[id] = { ...st[id], state: '4242' };
    })""")
    page.wait_for_timeout(900)
    t.check(page.evaluate("window.__card._lastRenderKey !== null"), "a state change primes the render key")

    # HA sets `hass` on every state change in the whole system. A change to a
    # foreign entity must cost the card nothing beyond an identity check per
    # evcc entity: the key is not built and nothing renders.
    page.evaluate("""() => {
      const c = window.__card, origKey = c._buildRenderKey.bind(c);
      window.__keys = 0;
      c._buildRenderKey = function (...a) { window.__keys++; return origKey(...a); };
    }""")
    page.evaluate("window.__renders = 0")
    page.evaluate("""() => window.__push(st => {
      st['sensor.foreign_temperature'] = { entity_id: 'sensor.foreign_temperature', state: '21.5', attributes: {} };
    })""")
    page.wait_for_timeout(500)
    # The new entity moves the count, so this one update rebuilds the id list; the next does not.
    page.evaluate("""() => window.__push(st => {
      st['sensor.foreign_temperature'] = { ...st['sensor.foreign_temperature'], state: '22.0' };
    })""")
    page.wait_for_timeout(500)
    keys_foreign = page.evaluate("window.__keys")
    page.evaluate("window.__keys = 0; window.__renders = 0")
    page.evaluate("""() => window.__push(st => {
      st['sensor.foreign_temperature'] = { ...st['sensor.foreign_temperature'], state: '22.5' };
    })""")
    page.wait_for_timeout(500)
    t.check(page.evaluate("window.__keys") == 0 and page.evaluate("window.__renders") == 0,
            "a foreign entity change builds no key and renders nothing",
            f"keys={page.evaluate('window.__keys')} renders={page.evaluate('window.__renders')} (first two updates: {keys_foreign} keys)")
    page.evaluate("window.__keys = 0; window.__renders = 0")
    page.evaluate("""() => window.__push(st => {
      const id = 'sensor.evcc_openwb_charge_power';
      st[id] = { ...st[id], state: '4343' };
    })""")
    page.wait_for_timeout(900)
    t.check(page.evaluate("window.__keys") >= 1 and page.evaluate("window.__renders") == 1,
            "an evcc entity change still builds the key and renders once",
            f"keys={page.evaluate('window.__keys')} renders={page.evaluate('window.__renders')}")
    # The same states table pushed again is no change either.
    page.evaluate("window.__keys = 0; window.__renders = 0")
    page.evaluate("() => { window.__card.hass = { ...window.__hass }; }")
    page.wait_for_timeout(500)
    t.check(page.evaluate("window.__keys") == 0, "the same states table pushed again builds no key", str(page.evaluate("window.__keys")))
    # A language change without any state change has to get through.
    page.evaluate("window.__keys = 0; window.__renders = 0")
    page.evaluate("() => { window.__card.hass = { ...window.__hass, language: 'en' }; }")
    page.wait_for_timeout(900)
    t.check(page.evaluate("window.__renders") == 1, "a language change alone renders", str(page.evaluate("window.__renders")))
    page.evaluate("() => { window.__card.hass = { ...window.__hass }; }")
    page.wait_for_timeout(900)

    # Only the entities the last render read count. This card shows openwb, so
    # the heating loadpoint moving is nothing to it, while the tariff sensor,
    # read past the discovery for the modes it offers without solar, is.
    def no_pv(on):
        # The first change after a new config renders once more: get it over with.
        page.evaluate("""(on) => { const c = window.__card; c.setConfig({ ...c._config, no_pv: on });
          window.__push(st => { const id = 'sensor.evcc_openwb_charge_power'; st[id] = { ...st[id], state: on ? '4344' : '4345' }; }); }""", on)
        page.wait_for_timeout(900)
    no_pv(True)
    reads = page.evaluate("[...window.__card._readIds]")
    t.check(0 < len(reads) < len(page.evaluate("window.__card._evccIds")) and "sensor.evcc_tariff_grid" in reads
            and not any("_wp_" in i for i in reads),
            "the render records what it read: openwb and the tariff sensor, not the heating loadpoint",
            f"{len(reads)} of {page.evaluate('window.__card._evccIds.length')} ids")
    page.evaluate("window.__keys = 0; window.__renders = 0")
    page.evaluate("""() => window.__push(st => {
      const id = 'sensor.evcc_wp_charge_power';
      st[id] = { ...st[id], state: '777' };
    })""")
    page.wait_for_timeout(600)
    t.check(page.evaluate("window.__keys") == 0 and page.evaluate("window.__renders") == 0,
            "a change on a loadpoint the card does not show renders nothing",
            f"keys={page.evaluate('window.__keys')} renders={page.evaluate('window.__renders')}")
    page.evaluate("window.__keys = 0; window.__renders = 0")
    page.evaluate("""() => window.__push(st => {
      const id = 'sensor.evcc_tariff_grid';
      st[id] = { ...st[id], state: '0.0001' };
    })""")
    page.wait_for_timeout(900)
    t.check(page.evaluate("window.__renders") == 1, "a change on the tariff sensor, read past the discovery, renders",
            str(page.evaluate("window.__renders")))
    no_pv(False)

    # An entity outside the evcc prefix that a render reads (the vehicle mode
    # reads the vehicle's own integration) is in the read set and has to be in
    # the key as well, or the key stays the same and the update is dropped.
    page.evaluate("""() => { const c = window.__card, orig = c._renderNow.bind(c);
        c._renderNow = function () { void this._hass.states['sensor.foreign_temperature']; return orig(); };
        c._lastRenderKey = null; c._render(); c._lastRenderKey = c._buildRenderKey(c._hass); }""")
    page.wait_for_timeout(100)
    page.evaluate("window.__keys = 0; window.__renders = 0")
    page.evaluate("""() => window.__push(st => {
      st['sensor.foreign_temperature'] = { ...st['sensor.foreign_temperature'], state: '23.0' };
    })""")
    page.wait_for_timeout(900)
    t.check(page.evaluate("window.__renders") == 1 and "sensor.foreign_temperature=23.0" in page.evaluate("window.__card._lastRenderKey"),
            "a foreign entity the render reads is in the key: its change renders",
            f"renders={page.evaluate('window.__renders')}")

    modes = lambda: page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.mode-btn')].map(x => x.dataset.value)")
    before = modes()
    page.evaluate("window.__renders = 0")
    page.evaluate("""() => window.__push(st => {
      const id = 'select.evcc_openwb_mode';
      st[id] = { ...st[id], state: 'pv', attributes: { ...st[id].attributes, options: ['off', 'pv', 'minpv', 'now'] } };
    })""")
    page.wait_for_timeout(900)
    t.check(page.evaluate("window.__renders") >= 1, "changed select options trigger a render", str(page.evaluate("window.__renders")))
    t.check(modes() != before and "minpv" in modes(), "the mode buttons follow the new options", f"{before} -> {modes()}")

    slider_max = lambda: page.evaluate("""(() => { const el = window.__card.shadowRoot
        .querySelector("input[data-entity='number.evcc_openwb_limit_soc']"); return el ? el.max : null; })()""")
    t.check(slider_max() == "100", "slider starts at the fixture's bound", str(slider_max()))
    page.evaluate("window.__renders = 0")
    page.evaluate("""() => window.__push(st => {
      const id = 'number.evcc_openwb_limit_soc';
      st[id] = { ...st[id], attributes: { ...st[id].attributes, max: 80 } };
    })""")
    page.wait_for_timeout(900)
    t.check(page.evaluate("window.__renders") >= 1, "a changed number bound triggers a render", str(page.evaluate("window.__renders")))
    t.check(slider_max() == "80", "the slider follows the new maximum", str(slider_max()))

    # The key is a saving measure: an update that changes nothing must stay cheap.
    page.evaluate("window.__renders = 0")
    for _ in range(4):
        page.evaluate("() => window.__push(null)")
        page.wait_for_timeout(250)
    t.check(page.evaluate("window.__renders") == 0, "an update without changes still renders nothing", str(page.evaluate("window.__renders")))
    t.check(not errors, "no console errors", "; ".join(errors)[:200])
    done(page)

    # Every attribute the card reads while rendering has to be in RENDER_ATTRS,
    # otherwise its changes are invisible again. Proxying the attribute objects
    # catches every access path, including destructuring and direct lookups.
    t.group("renderkey - RENDER_ATTRS is complete")
    declared = render_attrs()
    t.check(bool(declared), "RENDER_ATTRS is readable from the source", str(declared))
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "charge_current_settings": "expanded"})
    read = page.evaluate("""(modes) => {
      const c = window.__card, hass = window.__hass, reads = new Set();
      const states = Object.fromEntries(Object.entries(hass.states).map(([id, s]) => [id, {
        ...s,
        attributes: new Proxy(s.attributes ?? {}, {
          get(target, k) { if (typeof k === 'string') reads.add(k); return target[k]; },
          has(target, k) { if (typeof k === 'string') reads.add(k); return k in target; },
        }),
      }]));
      for (const cfg of modes) {
        c.setConfig({ ...cfg, charge_current_settings: 'expanded' });
        c.hass = { ...hass, states };
        c._lastRenderKey = null;
        c._render();
      }
      return [...reads];
    }""", [mode_config(m) for m in MODES])
    unknown = sorted(set(read) - set(declared))
    t.check(not unknown, "no attribute is read that the render key ignores", f"read {len(read)}, missing from RENDER_ATTRS: {unknown}")
    unused = sorted(set(declared) - set(read))
    t.check(not unused, "RENDER_ATTRS carries no attribute the card never reads", f"never read: {unused}")
    done(page)


def detach_mid_drag(browser, port, t):
    """A card taken off the page in the middle of a drag never sees its end."""
    t.group("lifecycle - detached while dragging")
    MOVE = """async sel => { const c = window.__card, host = c.parentNode;
      const el = c.shadowRoot.querySelector(sel);
      el.dispatchEvent(new PointerEvent("pointerdown", { bubbles: true, isPrimary: true, pointerId: 1, button: 0, clientY: 10 }));
      const held = c._inputBusy();
      if (el.type === "range") { el.value = el.min; el.dispatchEvent(new Event("input")); }
      host.removeChild(c); host.appendChild(c);
      await new Promise(r => setTimeout(r, 400));
      return { held, busy: c._inputBusy(), value: c.shadowRoot.querySelector(sel)?.value }; }"""
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb"})
    SOC = 'input[data-entity="number.evcc_openwb_limit_soc"]'
    got = page.evaluate(MOVE, SOC)
    t.check(got["held"] and not got["busy"] and got["value"] == "90" and not svc(page), "slider: free again, back on the state, nothing written", json.dumps(got))
    page.evaluate("""() => { const c = window.__card, id = 'number.evcc_openwb_limit_soc';
      const st = { ...window.__hass.states, [id]: { ...window.__hass.states[id], state: '70' } };
      window.__hass.states = st; c.hass = { ...window.__hass, states: st }; }"""); settle(page)
    t.check(page.locator(in_card(SOC)).input_value() == "70", "and it follows HA", page.locator(in_card(SOC)).input_value())
    t.check(not errors, "no console errors", "; ".join(errors)[:200])
    done(page)

    page = new_page(browser, 480, 900)
    errors = open_card(page, port, mode="priority")
    rows = lambda: page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.priority-row')].map(r => r.dataset.lp)")
    before = rows()
    got = page.evaluate(MOVE, ".priority-handle")
    left = page.evaluate("window.__card.shadowRoot.querySelectorAll('.priority-placeholder, .priority-dragging').length")
    t.check(got["held"] and not got["busy"] and rows() == before and left == 0 and page.evaluate("!window.__card._priorityDraft"),
            "priority: free again, the rows as they were, no draft", f"{json.dumps(got)} {before} {rows()} {left}")
    t.check(not errors, "no console errors", "; ".join(errors)[:200])
    done(page)


def late_registry(browser, port, t):
    """HA's entity registry arrives after the states, or changes alone."""
    t.group("instances - the registry comes after the states")
    for mode in ("priority", "site", "flow", "stats", "loadpoint", "vehicle"):
        page = new_page(browser, 480, 1400)
        errors = open_card(page, port, mode=mode, second={"prefix": "evcc_demo_"})
        got = page.evaluate("""async config => {
          const c = document.createElement("evcc-card"), h = window.__hass, wait = () => new Promise(r => setTimeout(r, 500));
          const lps = () => Object.keys(c._cachedEntities?.loadpoints ?? {}).filter(n => n.startsWith("demo_")).length;
          c.setConfig(config); c.hass = { ...h, entities: null }; document.body.appendChild(c); await wait();
          const early = lps();
          let drawn = 0; const now = c._renderNow; c._renderNow = function () { drawn++; return now.call(this); };
          c.hass = { ...h }; await wait();
          const late = lps(), renders = drawn;
          await wait(); await wait(); drawn = 0;            // answers to requests draw as well
          c.hass = { ...h }; await wait();
          const out = { early, late, renders, idle: drawn }; c.remove(); return out; }""", mode_config(mode))
        t.check(got["early"] > 0 and got["late"] == 0 and got["renders"] >= 1 and got["idle"] == 0 and not errors,
                f"{mode}: the other installation's charge points leave with the registry, the same one again draws nothing", json.dumps(got))
        done(page)

    t.group("renderkey - an entity renamed while the card did not look")
    page = new_page(browser, 480, 1200)
    open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb"})
    got = page.evaluate("""async () => { const c = window.__card, wait = () => new Promise(r => setTimeout(r, 500));
      const from = "sensor.evcc_openwb_charge_power", to = "sensor.evcc_neu_charge_power";
      const push = st => { window.__hass.states = st; c.hass = { ...window.__hass, states: st }; };
      c._inputFocused = c;                              // held, as with an open dropdown
      const st = { ...window.__hass.states }; st[to] = { ...st[from], entity_id: to }; delete st[from];
      push(st); c._inputFocused = null; push({ ...st }); await wait();
      return { old: c._evccIds.includes(from), now: c._evccIds.includes(to) }; }""")
    t.check(got == {"old": False, "now": True}, "the same number of entities, another one among them: the list is read again", json.dumps(got))
    done(page)


def select_hold(browser, port, t):
    """A select closed without a choice keeps the focus and reports nothing."""
    t.group("interaction - a select left focused lets the card go on")
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb"})
    page.evaluate("window.__card._selectHoldMs = 600")
    sel  = page.locator(in_card("select")).first
    busy = lambda: page.evaluate("window.__card._inputBusy()")
    def power(v):
        page.evaluate("""v => { const c = window.__card, id = 'sensor.evcc_openwb_charge_power';
          const st = { ...window.__hass.states, [id]: { ...window.__hass.states[id], state: v } };
          window.__hass.states = st; c.hass = { ...window.__hass, states: st }; }""", v)
    drawn = lambda v: page.evaluate("v => (window.__card._lastRenderKey || '').includes('openwb_charge_power=' + v) || window.__card._pendingRender === false", v)
    sel.focus(); held = busy(); power("4321"); page.wait_for_timeout(200)
    t.check(held and page.evaluate("window.__card._pendingRender"), "focused, the select holds the render back", "")
    page.wait_for_timeout(700)
    t.check(not busy() and drawn("4321") and page.evaluate("window.__card.shadowRoot.activeElement?.localName") == "select",
            "after a while the card goes on, and the select keeps the focus", "")
    sel.dispatch_event("pointerdown")
    t.check(busy(), "opened again it holds again", "")
    page.keyboard.press("Escape"); page.wait_for_timeout(700)
    t.check(not busy(), "and lets go again", "")
    page.keyboard.press("ArrowDown"); page.wait_for_timeout(50)
    t.check(not errors, "no console errors", "; ".join(errors)[:200])
    done(page)


def chart_first_width(browser, port, t):
    """A chart is drawn in its width on screen from the first render on, also scaled."""
    t.group("charts - the first drawing in a scaled card")
    for size in (None, "small", "medium", "large"):
        for mode in ("battery", "forecast", "optimizer"):
            page = new_page(browser, 700, 1400)
            if mode == "optimizer": page.clock.set_fixed_time(OPT_TIME)
            errors = open_card(page, port, config={"mode": mode}, **({"optimizer": "plan"} if mode == "optimizer" else {}))
            got = page.evaluate("""async config => { const c = document.createElement("evcc-card"); const w = [];
              const own = c._chartW; c._chartW = function (key) { const v = own.call(this, key); w.push([key, v, !!this._chartWidths?.[key]]); return v; };
              document.getElementById("host").style.width = "520px"; document.getElementById("host").appendChild(c);
              c.setConfig(config); c.hass = window.__hass; await new Promise(r => setTimeout(r, 900));
              const first = Object.fromEntries(w.filter(x => !x[2]).map(x => [x[0], x[1]]));
              const out = { first, real: c._chartWidths ?? {} }; c.remove(); return out; }""", mode_config(mode, **({"size": size} if size else {})))
            off = {k: (v, got["real"].get(k)) for k, v in got["first"].items() if k in got["real"] and abs(v - got["real"][k]) > 1}
            t.check(got["real"] and not off and not errors, f"{mode}, size {size}: drawn once, in the width it has", json.dumps(got))
            done(page)


def time_segments(browser, port, t):
    """The departure time with one segment emptied has no value, but still shows the rest."""
    t.group("plan - one segment of the departure time emptied")
    if t.browser != "chromium":
        t.ok("segments are typed in Chromium only", "WebKit on Linux has a plain text field"); return
    for after in ("stay", "render", "leave"):
        page = new_page(browser, 480, 1400)
        errors = open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"})
        page.evaluate("window.__alerts = []; window.alert = m => window.__alerts.push(m); null")
        field = page.locator(in_card("input.plan-time-input"))
        field.fill("2026-09-20T07:30"); page.wait_for_timeout(700)
        field.click(position={"x": 12, "y": 10})                    # the first segment, the month here
        page.keyboard.press("Backspace"); page.wait_for_timeout(100)
        state = lambda: page.evaluate("window.__card._planState.openwb.time")
        t.check(field.input_value() == "" and state() == "" and field.evaluate("i => i.validity.badInput"),
                f"{after}: without the month there is no time, and the field still shows the rest", f"{state()!r}")
        if after == "render": page.evaluate("window.__card._inputFocused = null; window.__card._render()")
        if after == "leave":
            page.keyboard.press("Tab"); page.keyboard.press("Tab"); page.keyboard.press("Tab"); page.keyboard.press("Tab"); page.keyboard.press("Tab")
            page.evaluate("window.__card.shadowRoot.activeElement?.blur()"); page.wait_for_timeout(100)
            t.check(field.evaluate("i => i.validity.badInput"), "leave: still so after the field was left", "")
            page.locator(in_card("button.plan-btn.save")).click(); page.wait_for_timeout(100)
            t.check(page.evaluate("window.__alerts.length") == 1 and not svc(page), "leave: saving asks for a time and writes nothing", page.evaluate("JSON.stringify([window.__alerts, window.__card._planState.openwb])") + json.dumps(svc(page)))
            field.click(position={"x": 12, "y": 10})
        page.keyboard.type("10"); page.wait_for_timeout(100)
        t.check(field.input_value() == "2026-10-20T07:30" and state() == "2026-10-20T07:30",
                f"{after}: typed anew it is complete, the other segments stayed", f"{field.input_value()!r} {state()!r}")
        t.check(not errors, f"{after}: no console errors", "; ".join(errors)[:200])
        done(page)


def boost_slider(browser, port, t):
    """The battery boost slider writes what was chosen, once."""
    t.group("slider - battery boost")
    BOOST = "select.evcc_openwb_battery_boost_limit"
    cfg   = {"mode": "loadpoint", "loadpoint": "openwb", "charge_current_settings": "expanded"}
    page  = new_page(browser, 480, 1600)
    errors = open_card(page, port, config=cfg, set={BOOST: "80"})
    input_ = page.locator(in_card("input[data-boost-entity]"))
    leave  = lambda: (page.evaluate("window.__card.shadowRoot.activeElement?.blur()"), page.wait_for_timeout(50))
    input_.focus(); leave()
    t.check(not svc(page), "focused and left: nothing is written", json.dumps(svc(page)))
    box = input_.bounding_box()
    page.mouse.click(box["x"] + box["width"] * .3, box["y"] + box["height"] / 2); leave()
    t.check(len(svc(page)) == 1 and svc(page)[0]["service"] == "select_option", "a click on the track writes once", json.dumps(svc(page)))
    settle(page); n = len(svc(page)); at = int(input_.input_value())
    input_.focus(); page.keyboard.press("ArrowRight"); page.wait_for_timeout(50)
    opt = lambda: int(svc(page)[-1]["data"]["option"])
    t.check(len(svc(page)) == n + 1 and opt() > at, "an arrow key writes the next step", f"{at} -> {json.dumps(svc(page)[-1:])}")
    page.keyboard.press("End"); page.keyboard.press("End"); leave()
    t.check(len(svc(page)) == n + 2 and opt() == 100, "End writes the highest, once; a key that moves nothing and leaving write nothing", json.dumps(svc(page)[n:]))
    t.check(not errors, "no console errors", "; ".join(errors)[:200])
    done(page)
    for state, want in (("unavailable", "–"), ("unknown", "Aus"), ("0", "0 %"), ("60", "60 %")):
        page = new_page(browser, 480, 1600)
        open_card(page, port, config=cfg, set={BOOST: state})
        got = page.locator(in_card("button.boost-val")).inner_text().strip()
        t.check(got.startswith(want) and "NaN" not in page.evaluate("window.__card.shadowRoot.innerHTML"), f"{state} reads {want}", got)
        done(page)


def plan_instances(browser, port, t):
    """Two installations can each have a charge point called openwb."""
    t.group("plan - a reset stays within its installation")
    page = new_page(browser, 480, 2400)
    errors = open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, second={"prefix": "evcc2_"})
    got = page.evaluate("""async () => {
      const wait = ms => new Promise(r => setTimeout(r, ms)), add = cfg => { const c = document.createElement("evcc-card");
        c.setConfig({ mode: "plan", loadpoint: "openwb", ...cfg }); c.hass = window.__hass; document.body.appendChild(c); return c; };
      const me = window.__card, twin = add({}), other = add({ prefix: "evcc2_" }); await wait(900);
      const edit = () => { for (const c of [me, twin, other]) Object.assign(c._planState.openwb, { soc: 35, dirty: true }); };
      const seen = () => [me, twin, other].map(c => c._planState.openwb.dirty);
      edit(); me._planReset({ lpName: "openwb", energy: null }); const mine = seen();
      edit(); other._planReset({ lpName: "openwb", energy: null }); const theirs = seen();
      const out = { mine, theirs, entries: [me._entryId, twin._entryId, other._entryId] };
      twin.remove(); other.remove(); return out; }""")
    t.check(got["entries"][0] == got["entries"][1] != got["entries"][2], "three cards, two installations", json.dumps(got["entries"]))
    t.check(got["mine"] == [False, False, True] and got["theirs"] == [True, True, False], "only the cards of the installation follow", json.dumps(got))
    t.check(not errors, "no console errors", "; ".join(errors)[:200])
    done(page)


def band_now(browser, port, t):
    """Grid charging that runs right now, read at now."""
    t.group("battery - grid charging that runs now")
    for name, last, limit, want in (("running", "on", None, "aktiv"), ("running, and planned to go on", "on", "9", "aktiv"),
                                    ("over, planned again", "off", "9", "geplant"), ("over", "off", None, None)):
        page = new_page(browser, 480, 1600)
        errors = open_card(page, port, mode="battery", battery_ext=True, optimizer=True,
                           set={"binary_sensor.evcc_battery_grid_charge_active": last, **({"number.evcc_battery_grid_charge_limit": limit} if limit else {"number.evcc_battery_grid_charge_limit": "unknown"})})
        got = page.evaluate("""async last => { const c = window.__card, id = "binary_sensor.evcc_battery_grid_charge_active", own = window.__hass.callWS.bind(window.__hass), h = 3600;
          const now = Date.now() / 1000;
          window.__hass.callWS = m => m.entity_ids?.[0] === id ? Promise.resolve({ [id]: [{ s: "off", lu: now - 30 * h }, { s: "on", lu: now - 3 * h }, ...(last === "off" ? [{ s: "off", lu: now - h }] : [])] }) : own(m);
          c._battHistCache = {}; c._render(); await new Promise(r => setTimeout(r, 300)); c._lastRenderKey = null; c._render();
          const read = () => { const d = [...c.shadowRoot.querySelectorAll(".batt-detail .opt-dk")].find(e => e.textContent === c._t("battTabGridCharge")); return d ? d.nextElementSibling.textContent : null; };
          const atNow = read(); c._battSelect(Date.now() - 2 * h * 1000); return { atNow, before: read() }; }""", last)
        t.check((got["atNow"] == want or (want is None and got["atNow"] == "–")) and got["before"] == "aktiv" and not errors, f"{name}: at now {want or 'nothing'}, two hours ago active", json.dumps(got, ensure_ascii=False))
        done(page)


def reading_line(browser, port, t):
    """A reading line left at now has to move on with the clock."""
    t.group("charts - the reading line follows now")
    pick = {"battery":   ("batt", "c._battSelect(c._battTimeAt(c.shadowRoot.querySelector('.batt-chart'), x('batt-chart', c._battLast.x(c._battLast.win.now OFF), c._battLast.W)))", "c._battSelected(c._battLast.win)", "c._battLast.win.now", 6 * 3600),
            "optimizer": ("opt",  "c._optSelect(c._optNow(c._optLast.m) OFF)", "c._optLast.sel", "c._optNow(c._optLast.m)", 4),
            "forecast":  ("fc",   "c._fcSelect(0 OFF)", "c._fcLast.sel", "0", 4)}
    for mode, (_, sel, at, now, off) in pick.items():
        for where in ("now", "later"):
            page = new_page(browser, 480, 1600)
            start = datetime.datetime.fromisoformat(OPT_TIME)
            page.clock.set_fixed_time(start)
            errors = open_card(page, port, mode=mode, **({"battery_ext": True, "optimizer": True} if mode == "battery" else {"optimizer": "plan"} if mode == "optimizer" else {}))
            js = lambda e: page.evaluate("() => { const c = window.__card; const x = (cls, px, W) => { const r = c.shadowRoot.querySelector('.' + cls).getBoundingClientRect(); return r.left + px / W * r.width; }; return " + e + "; }")
            js(sel.replace("OFF", "" if where == "now" else f"+ {off * 1000 if mode == 'battery' else off}"))
            when = lambda: js(at if mode == "battery" else f"({at} ?? 0, c._{_}Last.m.ts[{at}])")
            first = when()
            page.clock.set_fixed_time(start + datetime.timedelta(minutes=35))
            js("(c._lastRenderKey = null, c._render(), null)"); settle(page)
            is_now = js(f"{at} === {now}")
            if where == "now": t.check(is_now and when() > first and not errors, f"{mode}: picked at now, 35 minutes later it stands at the new now", f"{first} {when()}")
            else: t.check(not is_now and when() == first and not errors, f"{mode}: picked at another time it stays there", f"{first} {when()}")
            done(page)


def battery_plan_off(browser, port, t):
    """ha-evcc keeps the last plan after the optimizer was switched off."""
    t.group("battery - the optimizer switched off")
    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, mode="battery", battery_ext=True, optimizer=True, automatic="off")
    seen = lambda: page.evaluate("(() => { const c = window.__card, r = c.shadowRoot; return { site: !!c._cachedEntities.site.optimizer, curve: !!r.querySelector('.batt-chart-svg path[stroke-dasharray]'), ext: r.querySelectorAll('.batt-extreme').length > 0, end: c._battLast.win.end > c._battLast.win.now, soc: !!r.querySelector('.batt-chart-svg path') }; })()")
    on, off = {"site": True, "curve": True, "ext": True, "end": True, "soc": True}, {"site": True, "curve": False, "ext": False, "end": False, "soc": True}
    t.check(seen() == on, "on: the forecast is there", json.dumps(seen()))
    for state, want in (("off", off), ("unavailable", on), ("on", on)):
        page.evaluate("s => { const h = window.__hass, id = 'switch.evcc_optimizer'; h.states = { ...h.states, [id]: { ...h.states[id], state: s } }; window.__card.hass = { ...h }; }", state); settle(page)
        t.check(seen() == want, f"{state}: {'without it' if want is off else 'with it'}", json.dumps(seen()))
    t.group("battery - renders on its own")
    page.evaluate("""() => { const c = window.__card; window.__n = 0; const own = c._renderBatteryBlock; c._renderBatteryBlock = function (...a) { window.__n++; return own.apply(this, a); };
      clearTimeout(c._battRefreshTimer); c._battRefreshTimer = null; c._battRefreshMs = 100; c._lastRenderKey = null; c._render(); }""")
    page.wait_for_timeout(450); n = page.evaluate("window.__n")
    t.check(3 <= n <= 6, "a render each time the minute is over, no more", str(n))
    page.evaluate("window.__card.remove(); window.__n = 0"); page.wait_for_timeout(350)
    t.check(page.evaluate("window.__n") == 0, "off the page it rests", str(page.evaluate("window.__n")))
    page.evaluate("document.body.appendChild(window.__card)"); page.wait_for_timeout(350)
    t.check(page.evaluate("window.__n") >= 2 and not errors, "back on the page it goes on", str(page.evaluate("window.__n")) + "; ".join(errors)[:200])
    done(page)


def preview_scale(browser, port, t):
    """The bars of the plan preview rank by price, charging or not."""
    t.group("plan - the scale of the preview")
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"})
    draw = lambda prices, charge, fc=True: page.evaluate("""([prices, charge, fc]) => { const h = 3600000, t0 = Date.now() + h;
      const rate = i => ({ start: new Date(t0 + i * h).toISOString(), end: new Date(t0 + (i + 1) * h).toISOString(), value: prices[i] });
      const el = document.createElement("div"); el.innerHTML = window.__card._renderPlanPreviewChart(fc ? prices.map((_, i) => rate(i)) : [], charge.map(rate), {}, "");
      return [...el.querySelectorAll("rect")].map(r => +r.getAttribute("height")); }""", [prices, charge, fc])
    for name, prices, charge in (("charging in the cheapest slots", [.30, .10, .12, .40, .25], [1, 2]), ("charging in a dear slot", [.20, .60, .25, .22], [1])):
        hs = draw(prices, charge)
        rank = lambda v: sorted(range(len(v)), key=lambda i: v[i])
        t.check(len(hs) == len(prices) and rank(hs) == rank(prices) and min(hs) >= 10 and max(hs) == 52, f"{name}: the height follows the price", str(hs))
    t.check(len(set(draw([.3, .3, .3], [1]))) == 2, "one price for all: the charging slot is the higher one", str(draw([.3, .3, .3], [1])))
    hs = draw([.1, .2], [0, 1], False)
    t.check(hs[0] < hs[1], "without a tariff forecast the plan's own slots are scaled", str(hs))
    done(page)


def axis_zero(browser, port, t):
    """The zero line of the forecast chart."""
    t.group("forecast - the zero line reads 0")
    page = new_page(browser, 480, 1200)
    open_card(page, port, mode="forecast")
    got = page.evaluate("""() => { const c = window.__card, out = { minus: [], outside: [], zero: 0 };
      for (const factor of [100, 1]) for (let lo = -40; lo <= 5; lo++) for (const hi of [-.3, .1, .3, 1, 2.5, 7, 19, 33, 80]) {
        // in the unit shown, from hundredths of a cent to several steps of ten
        const a = lo / 50 / factor, b = Math.max(lo / 50, hi) / factor, s = c._fcScale([a, b], factor);
        const txt = s.lines.map(v => (v * factor).toLocaleString("de", { maximumFractionDigits: 2 }));
        if (txt.includes("-0")) out.minus.push([a, b]); if (txt.includes("0")) out.zero++;
        const eps = 1e-9; if (s.lines[0] > Math.min(a, b) + eps || s.lines.at(-1) < Math.max(a, b) - eps || Math.abs(s.lines[0] - s.bot) > eps || Math.abs(s.lines.at(-1) - s.top) > eps) out.outside.push([a, b]); }
      return out; }""")
    t.check(not got["minus"] and got["zero"] > 300, "no -0 in 828 ranges", f"{len(got['minus'])} {got['minus'][:3]} {got['zero']}")
    t.check(not got["outside"], "the lines span the values, from the base to the top", str(got["outside"][:4]))
    done(page)


def units(browser, port, t):
    """Home Assistant lets the user pick the unit of a power or an energy."""
    t.group("render - powers and energies in another unit")
    cases = (("site", {}), ("flow", {}), ("grid", {}), ("battery", {}), ("loadpoint", {"loadpoint": "openwb"}), ("vehicle", {"vehicle": "ex30"}))
    for mode, cfg in cases:
        seen = {}
        for name, scale in (("as reported", None), ("kW and MWh", {"W": ["kW", 1e-3], "kWh": ["MWh", 1e-3], "kW": ["W", 1e3]}), ("MW and Wh", {"W": ["MW", 1e-6], "kWh": ["Wh", 1e3], "kW": ["MW", 1e-3]})):
            page = new_page(browser, 480, 2400)
            errors = open_card(page, port, config={"mode": mode, **cfg}, battery_ext=mode == "battery", vehicle_device=mode == "vehicle",
                               set={"sensor.evcc_openwb_session_energy": "2.8", "sensor.evcc_openwb_charged_energy": "2.8"})
            page.evaluate("""scale => { const h = window.__hass, states = { ...h.states };
              if (scale) for (const [id, s] of Object.entries(states)) { const to = scale[s.attributes?.unit_of_measurement];
                if (!id.startsWith("sensor.evcc_") || !to || isNaN(parseFloat(s.state)) || /_charge_power$/.test(id)) continue;
                states[id] = { ...s, state: String(parseFloat(s.state) * to[1]), attributes: { ...s.attributes, unit_of_measurement: to[0] } }; }
              h.states = states; window.__card.hass = { ...h }; window.__card._lastRenderKey = null; window.__card._render(); }""", scale)
            settle(page)
            # A charging power shows its own unit in the loadpoint, so it stays as it is.
            seen[name] = page.evaluate("window.__card.shadowRoot.querySelector('ha-card').innerText.replace(/\\s+/g, ' ')")
            t.check(not errors, f"{mode}, {name}: renders", "; ".join(errors)[:200])
            done(page)
        want = seen["as reported"]
        for name in ("kW and MWh", "MW and Wh"):
            diff = [(a, b) for a, b in zip(want.split(), seen[name].split()) if a != b][:6]
            t.check(seen[name] == want and re.search(r"[1-9]", want), f"{mode}: {name} read the same", str(diff))


def no_values(browser, port, t):
    """evcc not reached: nothing is known, which is not 0."""
    P = ["sensor.evcc_pv_power", "sensor.evcc_pv_0_power", "sensor.evcc_pv_1_power", "sensor.evcc_grid_power", "sensor.evcc_home_power",
         "sensor.evcc_battery_power", "sensor.evcc_battery_0_power", "sensor.evcc_openwb_charge_power", "sensor.evcc_wp_charge_power"]
    t.group("site, flow, grid - powers that are not there")
    for state in ("unavailable", "unknown", "0"):
        gone = state != "0"
        for mode in ("site", "flow", "grid"):
            page = new_page(browser, 480, 1800)
            errors = open_card(page, port, config={"mode": mode}, set={id: state for id in P})
            got = page.evaluate("""() => { const r = window.__card.shadowRoot, t = s => [...r.querySelectorAll(s)].map(e => e.textContent.replace(/\\s+/g, " ").trim());
              return { vals: t(".site-section-total, .site-section:not(:last-child) .site-row-pw, .s2-chip-sub"), net: t(".s2-net-value, .s2-net-status, .s2-pv-badge") }; }""")
            powers = [v.split(" · ")[0] for v in got["vals"] if "kWh" not in v]
            t.check(len(powers) >= 4 and all((v == "–") if gone else v in ("0 W", "0.0 kW", "Ruhe") or v.startswith("0") for v in powers) and not errors,
                    f"{mode}, {state}: {'dashes' if gone else 'zeros'}", json.dumps(got, ensure_ascii=False))
            if mode == "grid":
                t.check(got["net"] == (["–", "nicht verfügbar", "– % Solar"] if gone else ["–", "Netzunabhängig", "0 % Solar"]), f"grid, {state}: the status", json.dumps(got["net"], ensure_ascii=False))
            done(page)
    t.group("slider - settings that are not there")
    page = new_page(browser, 480, 2000)
    errors = open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb", "charge_current_settings": "expanded"})
    read = lambda: page.evaluate("Object.fromEntries([...window.__card.shadowRoot.querySelectorAll('input[type=range][data-entity]')].map(i => [i.dataset.entity, i.nextElementSibling.textContent.trim()]))")
    was = read()
    page.evaluate("""ids => { const h = window.__hass, states = { ...h.states }; for (const id of ids) states[id] = { ...states[id], state: "unavailable" }; h.states = states; window.__card.hass = { ...h }; }""", list(was))
    settle(page); now = read()
    t.check(len(was) >= 4 and all(v != "–" for v in was.values()) and set(was) - set(now) <= {"number.evcc_openwb_solar_share"} and set(now.values()) == {"–"} and not errors, "each slider reads a dash while its entity is unavailable", json.dumps([was, now], ensure_ascii=False))
    done(page)


def pv_total(browser, port, t):
    """Several PV plants: evcc's total counts, the plants only stand in for it."""
    t.group("site - generation of several plants")
    P0, P1, ALL = "sensor.evcc_pv_0_energy", "sensor.evcc_pv_1_energy", "sensor.evcc_pv_energy"
    for name, vals, want in (("evcc's total", {P0: "100", P1: "50", ALL: "400"}, "400 kWh"), ("one plant without a counter", {P0: "100", ALL: "400"}, "400 kWh"),
                             ("no total", {P0: "100", P1: "50", ALL: None}, "150 kWh"), ("total unavailable", {P0: "100", P1: "50", ALL: "unavailable"}, "150 kWh"),
                             ("a plant unavailable too", {P0: "100", P1: "unavailable", ALL: "unavailable"}, "–")):
        page = new_page(browser, 480, 1800)
        errors = open_card(page, port, config={"mode": "site"})
        page.evaluate("""vals => { const h = window.__hass, states = { ...h.states }, entities = { ...h.entities };
          for (const [id, v] of Object.entries(vals)) { if (v === null) { delete states[id]; delete entities[id]; continue; }
            states[id] = { entity_id: id, state: v, attributes: { unit_of_measurement: "kWh" } }; entities[id] = { entity_id: id, platform: "evcc_intg" }; }
          h.states = states; h.entities = entities; window.__card.hass = { ...h }; }""", vals)
        settle(page)
        got = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.site-row')].filter(r => /pv.*_energy$/.test(r.dataset.moreInfo ?? '')).map(r => r.querySelector('.site-row-pw').textContent.trim())")
        t.check(got == [want] and not errors, f"{name}: {want}", str(got))
        done(page)


def smart_cost_active(browser, port, t):
    """evcc compares the limit with its planner tariff, not with the grid tariff."""
    t.group("loadpoint - smart cost limit active")
    for limit, on, tariff, want in (("0.25", "on", "0.40", True), ("0.25", "off", "0.10", False), ("0.25", "unavailable", "0.10", False),
                                    ("unknown", "on", "-0.05", False), ("-0.02", "on", "0.20", True)):
        page = new_page(browser, 480, 2000)
        errors = open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb"}, set={"number.evcc_openwb_smart_cost_limit": limit,
                           "binary_sensor.evcc_openwb_smart_cost_active": on, "sensor.evcc_tariff_grid": tariff})
        got = page.evaluate("""() => { const r = window.__card.shadowRoot; return [r.querySelector('.smart-cost-chip')?.classList.contains('active') ?? null, !!r.querySelector('[data-lp-smart-cost-section] .smart-active-hint')]; }""")
        t.check(got == [None if limit == "unknown" else want, want] and not errors, f"limit {limit}, evcc says {on}, grid tariff {tariff}: {'active' if want else 'not active'}", str(got))
        done(page)


def phase_countdown(browser, port, t):
    """A second phase switch with the same remaining time as the first."""
    t.group("loadpoint - a second phase countdown")
    for name, between in (("the action ended", {"phase_action": "inactive"}), ("the time ran out", {"phase_remaining": "0"})):
        page = new_page(browser, 480, 1600)
        start = datetime.datetime.fromisoformat(OPT_TIME)
        page.clock.set_fixed_time(start)
        errors = open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb"})
        n = [0]
        def put(**kw):
            n[0] += 1
            page.evaluate("""([vals, stamp]) => { const h = window.__hass, states = { ...h.states };
              for (const [k, v] of Object.entries(vals)) { const id = "sensor.evcc_openwb_" + k; if (states[id].state !== v) states[id] = { ...states[id], state: v, last_changed: stamp }; }
              h.states = states; window.__card.hass = { ...h }; window.__card._lastRenderKey = null; window.__card._render(); }""", [kw, f"t{n[0]}"])
            page.wait_for_timeout(80)
            return page.evaluate("(() => { const e = window.__card.shadowRoot.querySelector('.lp-action-chip.phase span'); return e ? (Date.parse(e.dataset.countdownTarget) - Date.now()) / 1000 : null; })()")
        at = lambda s: page.clock.set_fixed_time(start + datetime.timedelta(seconds=s))
        first = put(phase_action="scale1p", phase_remaining="90"); at(20); later = put()
        t.check(first == 90 and later == 70, f"{name}: the first counts down through a render", f"{first} {later}")
        at(60); gone = put(**between); at(100); again = put(phase_action="scale1p", phase_remaining="90")
        t.check(gone is None and again == 90 and not errors, f"{name}: the second runs its full time", f"{gone} {again}")
        done(page)


def negative_costs(browser, port, t):
    """Sessions that earned money."""
    t.group("stats - negative costs")
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, mode="stats")
    draw = lambda totals: page.evaluate("""totals => { const c = window.__card, el = document.createElement("div");
      el.innerHTML = c._renderSessionChart(totals.map((v, i) => ({ total: v, seg: { total: v }, labelStr: String(i), tick: false })), "cost", "€");
      const r = [...el.querySelectorAll("rect:not(.evcc-bar)")].map(e => ["y", "height"].map(a => +e.getAttribute(a)));
      const axis = [...el.querySelectorAll('text[text-anchor="end"]')].map(e => [e.textContent, +e.getAttribute("y") - 3]).slice(0, -1);
      return { r, axis, zero: axis.find(a => a[0] === "0" || /^0[.,]0+$/.test(a[0]))?.[1] }; }""", totals)
    for name, totals in (("mixed", [1.5, -0.8, 3]), ("only negative", [-0.4, -2]), ("tiny", [-0.02, 0.05])):
        g = draw(totals); z = g["zero"]
        ok = z is not None and len(g["r"]) == len(totals) and all(h > 0 and (abs(y - z) < .2 if v < 0 else abs(y + h - z) < .2) for (y, h), v in zip(g["r"], totals))
        t.check(ok and all(12 <= y and y + h <= 102.1 for y, h in g["r"]), f"{name}: each bar on its side of zero, inside the chart", json.dumps(g))
        ratio = [h / abs(v) for (y, h), v in zip(g["r"], totals)]
        t.check(max(ratio) / min(ratio) < 1.05, f"{name}: one scale", str(ratio))
    g = draw([0.5, 2])
    t.check(g["zero"] == 102 and len(g["axis"]) >= 3, "without them zero is the bottom line", json.dumps(g["axis"]))
    page.evaluate("""() => { const c = window.__card, own = c._renderSessionChart; c._renderSessionChart = function (b, m, cur, s) { b.forEach((x, i) => { x.total = i ? 1 : -0.5; x.seg = { total: x.total }; }); return own.call(this, b, "cost", "€", s); }; c._render(); }""")
    page.locator(in_card('.evcc-bar[data-idx="0"]')).hover(); page.wait_for_timeout(60)
    tip = page.locator(in_card(".evcc-chart-tooltip"))
    t.check(tip.is_visible() and "-0.50 €" in tip.inner_text() and not errors, "the tooltip names it", tip.inner_text() if tip.is_visible() else "hidden")
    done(page)


def charging_time(browser, port, t):
    """A short charging time is no 0 h."""
    t.group("stats, vehicle - charging time below an hour")
    DUR = "sensor.evcc_cstotal_ex30_charging_sessions_vehicle_chargeduration"
    for sec, want in ((0, "0 s"), (1200, "20 min"), (3540, "59 min"), (3600, "1 h"), (9000, "3 h")):
        page = new_page(browser, 480, 2000)
        errors = open_card(page, port, config={"mode": "vehicle", "vehicle": "ex30"}, set={DUR: str(sec)})
        veh = page.locator(in_card(f'.vehicle-totals [data-more-info="{DUR}"] .si-value')).inner_text().strip()
        stats = page.evaluate("""sec => { const c = window.__card, own = c._sessionStats; c._sessionStats = function (...a) { return { ...own.apply(this, a), seconds: sec }; };
          const s = [{ created: new Date().toISOString(), finished: new Date().toISOString(), chargedEnergy: 3, vehicle: "a", loadpoint: "b" }], el = document.createElement("div");
          el.innerHTML = c._renderStatsBlockSessions(s); return [...el.querySelectorAll(".stats-totals .si-label")].find(e => e.textContent === c._t("vehicleChargeDuration"))?.nextElementSibling.textContent; }""", sec)
        t.check(veh == want and stats == want and not errors, f"{sec} s: {want}", f"{veh} {stats} {errors}")
        done(page)


def heating_empty(browser, port, t):
    """ha-evcc answers an error of evcc with an empty list."""
    t.group("stats - an empty energy history")
    for name, scope, blank, want in (("everything empty", "total", "all", "note"), ("everything empty, a month", "month", "all", "note"),
                                     ("the month failed", "month", "day", "note"), ("nothing empty", "month", None, "chart"),
                                     ("a month without heating", "month", "quiet", "none")):
        page = new_page(browser, 480, 1600)
        open_card(page, port, config={"mode": "stats", "stats_period": scope}, energy_history=True)
        got = page.evaluate("""async ([blank]) => { const c = window.__card, h = window.__hass, own = h.callWS.bind(h), now = new Date();
          h.callWS = async m => { if (m.type !== "evcc_intg/energy_history") return own(m);
            if (blank === "all" || (blank === "day" && m.aggregate === "day") || (blank === "quiet" && m.aggregate === "day")) return { series: [] };
            const r = await own(m); if (blank === "quiet") for (const s of r.series) s.data = s.data.filter(d => { const x = new Date(d.start); return x.getMonth() !== now.getMonth() || x.getFullYear() !== now.getFullYear(); }); return r; };
          for (const k of Object.keys(c._wsCache)) delete c._wsCache[k];
          c._statsKind = "heating"; if (blank === "quiet") { c._statsYearSel = now.getFullYear(); c._statsMonthSel = now.getMonth(); }
          c._render(); await new Promise(r => setTimeout(r, 500)); c._render(); await new Promise(r => setTimeout(r, 300)); c._render();
          const r = c.shadowRoot; return { kind: c._statsKindCur(), note: r.querySelector(".stats-note")?.textContent ?? null, none: r.querySelector(".stats-chart-loading")?.textContent ?? null, chart: !!r.querySelector(".stats-chart-svg") }; }""", [blank])
        ok = {"note": got["note"] == "Statistik nicht verfügbar" and not got["chart"], "chart": got["chart"] and not got["note"],
              "none": got["none"] == "Keine Heizenergie" and not got["note"]}[want]
        t.check(got["kind"] == "heating" and ok, f"{name}: {want}", json.dumps(got, ensure_ascii=False))
        done(page)


def language_numbers(browser, port, t):
    """The configured language counts for numbers and times as well."""
    t.group("config - language of numbers and times")
    cases = (("loadpoint", {"loadpoint": "openwb"}), ("battery", {}), ("optimizer", {}), ("forecast", {}), ("plan", {"loadpoint": "openwb"}), ("stats", {"stats_period": "month"}), ("vehicle", {"vehicle": "ex30"}), ("grid", {}))
    for mode, cfg in cases:
        out = {}
        for name, hass, lang in (("set", "de", "en"), ("english", "en", None), ("german", "de", None)):
            page = new_page(browser, 480, 2600); page.clock.set_fixed_time(OPT_TIME)
            kw = {"optimizer": "plan"} if mode == "optimizer" else {"battery_ext": True, "optimizer": True} if mode == "battery" else {}
            errors = open_card(page, port, config={"mode": mode, **cfg, **({"language": lang} if lang else {})}, lang=hass,
                               set={"number.evcc_openwb_smart_cost_limit": "0.255"}, **kw)
            # HA itself names the vehicle of the select, in its own language.
            out[name] = page.evaluate("window.__card.shadowRoot.querySelector('ha-card').innerText.replace(/\\s+/g, ' ')")
            t.check(not errors, f"{mode}, {name}: renders", "; ".join(errors)[:200])
            done(page)
        diff = [(a, b) for a, b in zip(out["set"].split(), out["english"].split()) if a != b][:6]
        t.check(out["set"] == out["english"] and out["set"] != out["german"], f"{mode}: reads as in an English Home Assistant", str(diff))
    for lang in ("de_DE", "no such language", "x"):
        page = new_page(browser, 480, 1800)
        errors = open_card(page, port, config={"mode": "battery", "language": lang})
        t.check(not errors and page.locator(in_card(".batt-chart-svg")).count() == 1, f"language {lang!r}: the card renders", "; ".join(errors)[:200])
        done(page)


def chart_touch(browser, port, t):
    """The tooltip of the statistics chart, tapped."""
    t.group("stats - the tooltip by touch")
    ctx = browser.new_context(viewport={"width": 480, "height": 1400}, timezone_id=TIMEZONE, locale=LOCALE, has_touch=True)
    ctx.route("**/favicon.ico", lambda r: r.fulfill(status=204))
    page = ctx.new_page()
    errors = open_card(page, port, mode="stats"); page.wait_for_timeout(600)
    bars = page.evaluate("window.__card._statsChartData.buckets.map((b, i) => b.total > 0 ? i : -1).filter(i => i >= 0)")
    bar  = lambda i: page.locator(in_card(f'.evcc-bar[data-idx="{i}"]'))
    shown = lambda: page.evaluate("(() => { const e = window.__card.shadowRoot.querySelector('.evcc-chart-tooltip'); return e.hidden ? null : e.dataset.activeBar; })()")
    a, b = bars[0], bars[-1]
    steps = []
    for i in (a, a, a, b):
        bar(i).tap(); page.wait_for_timeout(80); steps.append(shown())
    t.check(steps == [f"i{a}", None, f"i{a}", f"i{b}"], "a tap shows it, another on the same bar hides it, one on another bar moves it", str(steps))
    bar(a).hover(); page.wait_for_timeout(50)
    t.check(shown() == f"i{a}" and not errors, "the mouse shows it on hover", str(shown()))
    ctx.close()


def plan_delete(browser, port, t):
    """A delete evcc or ha-evcc refuses has to be seen where it was asked for."""
    PLAN = {"sensor.evcc_openwb_effective_plan_time": "2026-09-19T08:00:00+00:00", "sensor.evcc_openwb_effective_plan_soc": "70",
            "sensor.evcc_openwb_vehicle_plans_time": "2026-09-19T08:00:00+00:00"}
    t.group("plan - a delete that fails")
    for kind in ("vehicle", "loadpoint", "no index"):
        page = new_page(browser, 480, 1600)
        open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, set=PLAN)
        page.evaluate("""kind => { const c = window.__card; window.__refuse = true;
          if (kind !== "vehicle") { const r = c._renderPlanBlock; c._renderPlanBlock = function (...a) { const h = r.apply(this, a); this._planState.openwb.vehicle = null; return h; }; c._render(); }
          if (kind === "no index") c._lpIndexMap = {};
          for (const name of ["_deleteVehiclePlan", "_deleteLoadpointPlan"]) { const own = c[name];
            c[name] = function (...a) { return window.__refuse ? Promise.reject(new Error("evcc says no")) : own.apply(this, a); }; } }""", kind)
        text  = lambda sel: page.evaluate("s => window.__card.shadowRoot.querySelector(s)?.textContent.trim() ?? null", sel)
        before = [text(".plan-badge"), text("button.plan-soc-val")]
        page.locator(in_card("button.plan-btn.delete")).click(); page.wait_for_timeout(100)
        err = text(".plan-error") or ""
        want = "evcc says no" if kind != "no index" else "zuordnen"
        t.check(want in err and [text(".plan-badge"), text("button.plan-soc-val")] == before, f"{kind}: the block says it, the plan stays", f"{err!r} {before}")
        if kind == "vehicle":
            page.evaluate("window.__refuse = false")
            page.locator(in_card("button.plan-btn.delete")).click(); page.wait_for_timeout(200)
            t.check(text(".plan-error") is None and svc(page)[-1]["service"] == "del_vehicle_plan", "the next one works and the note is gone", str(text(".plan-error")))
        done(page)


def priority_keys(browser, port, t):
    """The priority list without a pointer."""
    t.group("priority - by keyboard")
    O, W = "number.evcc_openwb_priority", "number.evcc_wp_priority"
    page = new_page(browser, 480, 700)
    errors = open_card(page, port, mode="priority")
    seen = lambda: page.evaluate("(() => { const r = window.__card.shadowRoot, h = r.activeElement; return [[...r.querySelectorAll('.priority-row')].map(e => e.dataset.lp).join(), h?.closest('.priority-row')?.dataset.lp ?? null, h?.getAttribute('aria-label') ?? null]; })()")
    page.locator(in_card('.priority-row[data-lp="wp"] .priority-handle')).focus()
    for key, order, place in (("ArrowDown", "openwb,wp", 2), ("ArrowUp", "wp,openwb", 1), ("ArrowUp", "wp,openwb", 1), ("End", "openwb,wp", 2), ("Home", "wp,openwb", 1)):
        page.keyboard.press(key); page.wait_for_timeout(60)
        got = seen()
        t.check(got[:2] == [order, "wp"] and f"Platz {place} von 2" in (got[2] or ""), f"{key}: {order}, the focus stays with the row", json.dumps(got, ensure_ascii=False))
    t.check(not svc(page), "nothing is written while it moves")
    page.keyboard.press("Enter"); page.keyboard.press(" "); page.wait_for_timeout(60)
    t.check(seen()[0] == "wp,openwb" and not svc(page), "Enter and Space do nothing", str(seen()))
    page.locator(in_card("[data-priority-apply]")).click(); page.wait_for_timeout(200)
    t.check({c["data"]["entity_id"]: c["data"]["value"] for c in svc(page)} == {W: 1, O: 0} and not errors, "apply writes the order", json.dumps(svc(page)))
    done(page)
    page = new_page(browser, 480, 700)
    open_card(page, port, mode="priority", set={W: "unavailable"})
    page.locator(in_card('.priority-row[data-lp="openwb"] .priority-handle')).focus(); page.keyboard.press("ArrowDown"); page.keyboard.press("Home"); page.wait_for_timeout(60)
    t.check(page.evaluate("window.__card._priorityDraft ?? null") is None, "a value missing: nothing moves", str(seen()))
    done(page)


def a11y(browser, port, t):
    """Every control says what it is, not only what it stands at."""
    t.group("accessibility - every control has a name")
    for cfg, kw in (({"mode": "loadpoint", "loadpoint": "openwb", "charge_current_settings": "expanded"}, {"set": {"select.evcc_openwb_battery_boost_limit": "80", "number.evcc_openwb_smart_cost_limit": "0.2"}}),
                    ({"mode": "compact", "loadpoint": "openwb"}, {}), ({"mode": "loadpoint", "loadpoint": "wp"}, {}), ({"mode": "battery"}, {"battery_ext": True, "optimizer": True, "automatic": "off"}), ({"mode": "optimizer"}, {"optimizer": True, "automatic": "off"}),
                    ({"mode": "forecast"}, {}), ({"mode": "vehicle", "vehicle": "ex30"}, {"vehicle_device": True}), ({"mode": "site"}, {}), ({"mode": "flow"}, {}), ({"mode": "grid"}, {}), ({"mode": "stats"}, {}),
                    ({"mode": "plan", "loadpoint": "openwb"}, {}), ({"mode": "repeatplan", "vehicle": "ex30"}, {}), ({"mode": "priority"}, {}), ({"mode": "debug"}, {})):
        page = new_page(browser, 480, 2600)
        errors = open_card(page, port, config=cfg, **kw)
        got = page.evaluate("""() => { const out = { n: 0, bare: [] }, r = window.__card.shadowRoot;
          for (const e of r.querySelectorAll("button, input, select, textarea, [role=button], [role=switch], [tabindex='0']")) {
            out.n++;
            const given = (e.getAttribute("aria-label") || e.getAttribute("title") || "").trim(), own = (e.closest("label") ?? e).textContent.replace(/\\s+/g, " ").trim();
            const state = e.matches("input, select, textarea, .toggle, .phase-btn, .batt-discharge-toggle") && !e.closest("label");
            if (!(state ? given : given || /[\\p{L}\\p{N}–]/u.test(own) || e.querySelector("title, [aria-label]"))) out.bare.push(e.outerHTML.slice(0, 110));
          } return out; }""")
        t.check(not got["bare"] and not errors, f"{cfg['mode']}: {got['n']} controls, each with a name", str(got["bare"][:5]))
        done(page)
    t.group("accessibility - a slider says its value")
    page = new_page(browser, 480, 2600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb", "charge_current_settings": "expanded"}, set={"select.evcc_openwb_battery_boost_limit": "80", "number.evcc_openwb_smart_cost_limit": "0.2"})
    pairs = lambda: page.evaluate("[...window.__card.shadowRoot.querySelectorAll('input[type=range]')].map(i => [i.getAttribute('aria-valuetext'), i.nextElementSibling.textContent.trim()])")
    first = pairs()
    page.evaluate("window.__card.shadowRoot.querySelectorAll('input[type=range]').forEach(i => { i.value = i.max; i.dispatchEvent(new Event('input')); })")
    second = pairs()
    t.check(len(first) >= 5 and all(a == b for a, b in first + second) and first != second, "the value as it is shown, at rest and while it moves", json.dumps([first, second], ensure_ascii=False))
    done(page)


def pressed_state(browser, port, t):
    """aria-pressed and aria-expanded say what the card draws."""
    t.group("accessibility - pressed and expanded")
    wrong = lambda page: page.evaluate("""() => { const out = [], r = window.__card.shadowRoot;
      for (const e of r.querySelectorAll(".compact-tab, .mode-btn, .pill-btn, .phase-btn, .stats-period-tab, .toggle, .boost-activate-btn, .current-toggle-btn")) {
        const on = e.classList.contains("active") || e.classList.contains("on"), a = e.getAttribute(e.matches(".current-toggle-btn") ? "aria-expanded" : "aria-pressed");
        if (a !== String(on)) out.push([e.className, a]); }
      for (const e of r.querySelectorAll('[data-action="toggle-site"]')) if (e.getAttribute("aria-expanded") !== String(r.querySelector(".site-table").style.display !== "none")) out.push([e.className]);
      return out; }""")
    for cfg, clicks, kw in (({"mode": "loadpoint", "loadpoint": "openwb"}, [".current-toggle-btn", ".mode-btn:not(.active)", ".phase-btn:not(.active)", ".boost-activate-btn", ".ac-btn:not(.active)", ".current-toggle-btn"], {"set": {"select.evcc_openwb_battery_boost_limit": "80"}}),
                            ({"mode": "compact", "loadpoint": "openwb"}, [".compact-tab:not(.active)", ".smart-cost-chip"], {"set": {"number.evcc_openwb_smart_cost_limit": "0.2"}}),
                            ({"mode": "stats"}, [".stats-period-tab:not(.active)"], {}), ({"mode": "plan", "loadpoint": "openwb"}, [".toggle"], {}), ({"mode": "repeatplan", "vehicle": "ex30"}, [".toggle"], {}),
                            ({"mode": "site"}, [".flow-wrap-clickable"], {}), ({"mode": "flow"}, [], {})):
        page = new_page(browser, 480, 2600)
        errors = open_card(page, port, config=cfg, **kw)
        bad = [("start", wrong(page))]
        for sel in clicks:
            el = page.locator(in_card(sel)).first
            if not el.count(): bad.append((sel, "missing")); continue
            page.evaluate("s => window.__card.shadowRoot.querySelector(s).click()", sel); bad.append((sel, wrong(page)))
            settle(page); bad.append((sel + " settled", wrong(page)))
        if cfg["mode"] == "flow": page.evaluate("window.__card._toggleSite()"); bad.append(("toggle", wrong(page)))
        t.check(not [b for b in bad if b[1]] and not errors, f"{cfg['mode']}: as drawn, at the start and after each click", json.dumps([b for b in bad if b[1]])[:300])
        done(page)
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb"})
    page.evaluate("() => { const c = window.__card; c._setSelectOption = () => Promise.reject(new Error('no')); c.shadowRoot.querySelector('.mode-btn:not(.active)').click(); }")
    page.wait_for_timeout(100)
    t.check(not wrong(page) and page.locator(in_card('.mode-btn[aria-pressed="true"]')).count() == 1, "a failed write puts the mark back", str(wrong(page)))
    done(page)


def price_labels(browser, port, t):
    """The axis labels of the price lane with prices close to zero."""
    t.group("optimizer - price labels close to zero")
    page = new_page(browser, 480, 1600); page.clock.set_fixed_time(OPT_TIME)
    open_card(page, port, mode="optimizer", optimizer="plan")
    labels = lambda lo, hi: page.evaluate("""([lo, hi]) => { const c = window.__card, { m, page, sel } = c._optLast, el = document.createElement("div");
      el.innerHTML = c._renderOptChart({ ...m, priceFixed: false, pN: m.pN.map((_, k) => k % 2 ? lo : hi) }, page, sel);
      return [...el.querySelector(".opt-chart-svg").querySelectorAll('text[text-anchor="end"]')].map(e => [e.textContent, +e.getAttribute("y"), +e.previousElementSibling.getAttribute("y1")]); }""", [lo, hi])
    for lo, hi, n, moved in ((-.004, .32, 3, True), (-.05, .34, 3, True), (-.2, .01, 3, True), (-.15, .30, 3, False), (.05, .3, 2, False), (-.3, -.1, 2, False)):
        got = labels(lo, hi); ys = sorted(y for _, y, _ in got)
        off = {s: abs(y - 3.85 - line) for s, y, line in got}
        t.check(len(got) == n and all(b - a >= 11 for a, b in zip(ys, ys[1:])) and (off["0"] > .2) == moved and off["0"] <= 12.1 and all(v <= .2 for s, v in off.items() if s != "0"),
                f"{lo} to {hi}: {n} labels, each readable", json.dumps(got))
    done(page)


def instance_switch(browser, port, t):
    """`prefix` set, changed and dropped again on a running card: the entities it
    shows and the entry id behind its plans always name the same installation."""
    t.group("instances - prefix and entry id move together")
    page = new_page(browser, 480, 1200)
    errors = open_card(page, port, config={"mode": "plan", "loadpoint": "openwb", "prefix": "evcc2_"}, second={"prefix": "evcc2_"})
    page.wait_for_timeout(300)
    now = lambda: page.evaluate("""() => { const c = window.__card; c._render();
      return { prefix: c._getPrefix(), entry: c._entryId, known: c._evccInstances.find(i => i.prefix === c._getPrefix())?.entryId }; }""")
    first = now()
    t.check(first["prefix"] == "evcc2_" and first["entry"] == first["known"], "a configured prefix brings its entry", json.dumps(first))
    page.evaluate("window.__card.setConfig({ mode: 'plan', loadpoint: 'openwb' })"); settle(page)
    plain = now()
    t.check(plain["prefix"] == "evcc_" and plain["entry"] == plain["known"] != first["entry"],
            "the prefix dropped: entities and entry go back to the first installation", json.dumps(plain))
    page.evaluate("window.__card.setConfig({ mode: 'plan', loadpoint: 'openwb', prefix: 'evcc2_' })"); settle(page)
    t.check(now() == first, "and with the prefix set again to the second", json.dumps(now()))

    # The config changes while the registry is still being read.
    for start, then, want in (("evcc2_", None, "evcc_"), (None, "evcc2_", "evcc2_")):
        got = page.evaluate("""async ([start, then]) => {
          const cfg = p => ({ mode: "plan", loadpoint: "openwb", ...(p ? { prefix: p } : {}) });
          const c = document.createElement("evcc-card"), h = window.__hass;
          let go; const gate = new Promise(r => { go = r; });
          const hass = { ...h, callWS: async m => { if (m.type === "config/entity_registry/list") await gate; return h.callWS(m); } };
          c.setConfig(cfg(start)); c.hass = hass; document.body.appendChild(c);
          await new Promise(r => setTimeout(r, 50));
          c.setConfig(cfg(then)); go();
          await new Promise(r => setTimeout(r, 600));
          const out = { prefix: c._getPrefix(), entry: c._entryId, known: c._evccInstances.find(i => i.prefix === c._getPrefix())?.entryId };
          c.remove(); return out; }""", [start, then])
        t.check(got["prefix"] == want and got["entry"] == got["known"], f"prefix {start} changed to {then} while the registry is read: {want} with its entry", json.dumps(got))
    t.check(not errors, "no console errors", "; ".join(errors)[:200])
    done(page)


def lifecycle(browser, port, t):
    """Detach the same card element and attach it again.

    Lovelace re-mounts a card on a view switch, a re-order or when leaving edit
    mode. Everything `disconnectedCallback` tears down has to be rebuilt in
    `connectedCallback`, otherwise the re-mounted card is only half alive: it
    stops reacting to `evcc-plan-reset`, and it is missing from the registry the
    inline handlers of the site and flow views resolve through.
    """
    t.group("lifecycle - unmount and re-mount")
    page = new_page(browser, 480, 1200)
    errors = open_card(page, port, config={"mode": "plan", "loadpoints": ["openwb"]})

    def plan_reset_works():
        """Mark the local plan state as edited, fire the event, report whether it follows HA again."""
        page.evaluate("""() => {
          window.__card._planState['openwb'] = { soc: 42, dirty: true };
          window.dispatchEvent(new CustomEvent('evcc-plan-reset', { detail: { lpName: 'openwb' } }));
        }""")
        page.wait_for_timeout(100)
        return page.evaluate("window.__card._planState['openwb']?.dirty") is False

    def remount():
        page.evaluate("""() => {
          const c = window.__card, host = c.parentNode;
          host.removeChild(c);
          window.__whileDetached = { interval: !!c._countdownInterval };
          host.appendChild(c);
        }""")
        page.wait_for_timeout(300)
        return page.evaluate("window.__whileDetached")

    t.check(plan_reset_works(), "mounted: evcc-plan-reset lets the plan inputs follow HA again")

    detached = remount()
    t.check(detached["interval"] is False, "detached: the countdown interval is stopped", json.dumps(detached))

    t.check(plan_reset_works(), "re-mounted: evcc-plan-reset is handled again")
    t.check(page.evaluate("!!window.__card._countdownInterval"), "re-mounted: the countdown interval runs again")

    # capabilities and entry_id survive on purpose: re-probing them on every
    # re-mount would be a backend call for nothing (see the traffic rules).
    t.check(page.evaluate("window.__card._capsLoaded"), "re-mounted: capabilities are still marked as loaded", "kept")
    n_before = len([c for c in page.evaluate("window.__hass.wsCalls") if c["type"] == "evcc_intg/capabilities"])
    remount()
    t.check(len([c for c in page.evaluate("window.__hass.wsCalls") if c["type"] == "evcc_intg/capabilities"]) == n_before,
            "re-mounting costs no extra backend call", f"{n_before} capabilities call(s) before and after")

    # The WebSocket caches survive a re-mount: a view switch neither refetches
    # the sessions behind the footer nor shows it in its loading state.
    page2 = new_page(browser, 480, 1400)
    open_card(page2, port, mode="site")
    page2.wait_for_timeout(800)
    footer = lambda: page2.evaluate("window.__card.shadowRoot.querySelector('.stats-footer')?.textContent.trim() || ''")
    sessions_calls = lambda: len([c for c in page2.evaluate("window.__hass.wsCalls") if c["type"] == "evcc_intg/sessions"])
    f_before, n_before = footer(), sessions_calls()
    page2.evaluate("""() => { const c = window.__card, host = c.parentNode; host.removeChild(c); host.appendChild(c); }""")
    page2.wait_for_timeout(800)
    t.check(n_before > 0 and sessions_calls() == n_before, "re-mount within the TTL fetches the sessions again: no",
            f"{n_before} sessions call(s) before, {sessions_calls()} after")
    t.check(f_before and footer() == f_before, "the footer keeps its figures over the re-mount", f"{f_before[:40]!r} -> {footer()[:40]!r}")
    done(page2)

    for _ in range(3): remount()
    t.check(page.evaluate("!!window.__card._countdownInterval") and not errors, "repeated re-mounts leave one live card behind",
            "; ".join(errors)[:200])

    # A hass update arms the 300 ms render timer; detaching inside that window
    # must cancel it (a render on a detached element would work against a DOM
    # nobody sees), and the re-mount must pick the update up again.
    # (an entity the plan mode reads: a change to one it does not show is no update to it)
    page.evaluate("""() => {
      const c = window.__card, host = c.parentNode, id = 'sensor.evcc_openwb_effective_plan_soc';
      const st = { ...window.__hass.states, [id]: { ...window.__hass.states[id], state: '5151' } };
      window.__hass.states = st; c.hass = { ...window.__hass, states: st };
      window.__armed = !!c._renderTimer;
      host.removeChild(c);
      window.__afterDetach = { timer: !!c._renderTimer };
    }""")
    page.wait_for_timeout(500)
    t.check(page.evaluate("window.__armed") and page.evaluate("window.__afterDetach.timer") is False,
            "detach cancels a pending render", json.dumps(page.evaluate("window.__afterDetach")))
    t.check("5151" not in (page.evaluate("window.__card._lastRenderKey") or ""), "no render ran on the detached element",
            str(page.evaluate("window.__card._lastRenderKey"))[:80])
    page.evaluate("() => document.getElementById('host').appendChild(window.__card)")
    page.wait_for_timeout(500)
    t.check("5151" in (page.evaluate("window.__card._lastRenderKey") or ""), "re-mount renders the update that was pending at detach")
    t.check(not errors, "no console errors across the re-mounts", "; ".join(errors)[:200])
    done(page)

    # What comes up while the card is off the page and moves no state: an answer
    # to a request, the refresh of a view that asks on a clock, a new config.
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, mode="stats"); page.wait_for_timeout(600)
    got = page.evaluate("""async () => {
      const c = window.__card, host = c.parentNode, wait = ms => new Promise(r => setTimeout(r, ms));
      let drawn = 0; const now = c._renderNow; c._renderNow = function () { drawn++; return now.call(this); };
      const out = {};
      // the first one settles the render key, which the answers before it did not touch
      host.removeChild(c); host.appendChild(c); await wait(500);
      drawn = 0; host.removeChild(c); host.appendChild(c); await wait(500); out.idle = drawn;
      c._wsRenderTimer = setTimeout(() => {}, 500); host.removeChild(c);
      drawn = 0; await wait(600); out.off = drawn;
      host.appendChild(c); out.answer = drawn;
      host.removeChild(c); drawn = 0; c._render(); c._render(); out.asked = drawn;
      host.appendChild(c); out.timer = drawn;
      host.removeChild(c); drawn = 0; c.setConfig({ mode: "grid" }); out.config = drawn;
      host.appendChild(c); out.shown = drawn > 0 && !!c.shadowRoot.querySelector(".s2-chip");
      return out; }""")
    t.check(got["idle"] == 0, "a re-mount with nothing missed draws nothing", json.dumps(got))
    t.check(got["off"] == 0 and got["answer"] == 1, "an answer whose render was cut off by the detach shows on the re-mount", json.dumps(got))
    t.check(got["asked"] == 0 and got["timer"] == 1, "a timer does not draw off the page, the re-mount does, once", json.dumps(got))
    t.check(got["config"] == 0 and got["shown"], "a config set off the page shows on the re-mount", json.dumps(got))
    t.check(not errors, "no console errors", "; ".join(errors)[:200])
    done(page)
    for mode, timer in (("forecast", "_fcRefreshTimer"), ("optimizer", "_optRefreshTimer")):
        page = new_page(browser, 480, 1400)
        if mode == "optimizer": page.clock.set_fixed_time(OPT_TIME)
        open_card(page, port, config={"mode": mode}, **({"optimizer": "plan"} if mode == "optimizer" else {})); page.wait_for_timeout(300)
        alive = page.evaluate("""async timer => { const c = window.__card, host = c.parentNode;
          const before = !!c[timer]; host.removeChild(c);
          clearTimeout(c[timer]); c[timer] = null; c._render();   // the clock runs out off the page
          host.appendChild(c); await new Promise(r => setTimeout(r, 400));
          return [before, !!c[timer]]; }""", timer)
        t.check(alive == [True, True], f"{mode}: the refresh goes on after a detach that outlasted it", str(alive))
        done(page)

    # The site and flow views fold their detail table on a click on the flow
    # graphic. That used to be an inline onclick through a global registry, which
    # a strict Content-Security-Policy blocks; now it is a data-action in the
    # delegation, and the markup must carry no inline handler at all.
    shown = lambda: page.evaluate("""(() => { const el = window.__card.shadowRoot.querySelector('.site-table');
                                             return el ? getComputedStyle(el).display !== 'none' : null; })()""")
    for mode, target in (("site", ".flow-wrap-clickable"), ("flow", ".sankey-wrap")):
        page = new_page(browser, 480, 1400)
        errors = open_card(page, port, mode=mode)
        inline = page.evaluate("window.__card.shadowRoot.querySelectorAll('[onclick]').length")
        t.check(inline == 0, f"{mode}: no inline handler in the markup", f"{inline} element(s) with onclick")
        before = shown()
        page.locator(in_card(target)).click(); page.wait_for_timeout(300)
        t.check(before is not None and shown() != before, f"{mode}: the toggle folds the table while mounted", f"{before} -> {shown()}")
        page.evaluate("""() => { const c = window.__card, host = c.parentNode; host.removeChild(c); host.appendChild(c); }""")
        page.wait_for_timeout(300)
        before = shown()
        page.locator(in_card(target)).click(); page.wait_for_timeout(300)
        t.check(shown() != before, f"{mode}: the toggle still works after a re-mount", f"{before} -> {shown()}")
        t.check(not errors, f"{mode}: no console errors around the toggle", "; ".join(errors)[:200])
        done(page)

    # In the flow view a click on a node opens more-info and must not fold the
    # table; the delegation keeps the two apart.
    page = new_page(browser, 480, 1400)
    open_card(page, port, mode="flow")
    page.evaluate("() => { window.__moreInfo = []; window.__card.addEventListener('hass-more-info', e => window.__moreInfo.push(e.detail.entityId)); }")
    before = shown()
    page.locator(in_card(".sankey-wrap [data-more-info]")).first.click(); page.wait_for_timeout(300)
    t.check(shown() == before and len(page.evaluate("window.__moreInfo")) == 1,
            "flow: a click on a node opens more-info and leaves the table alone",
            f"table {before} -> {shown()}, more-info={page.evaluate('window.__moreInfo')}")
    done(page)


def interactions(browser, port, t):
    t.group("interaction - direct input panel")
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"})
    t.check(not errors, "loadpoint openwb renders without errors", "; ".join(errors)[:300])

    # --- number slider (limit_soc: 20..100 step 5, state 90) -------------------------
    val = page.locator(in_card('input[data-entity="number.evcc_openwb_limit_soc"] + button.slider-val'))
    t.check(val.count() == 1, "limit_soc value is a tap target")
    val.click()
    panel = page.locator(in_card(".slider-edit"))
    t.check(panel.count() == 1, "panel opens on tap")
    field = panel.locator(".slider-edit-input")
    t.check(field.input_value() == "90", "field shows current value", field.input_value())
    panel.locator("[data-edit-inc]").click()
    t.check(field.input_value() == "95", "+ walks one step", field.input_value())
    panel.locator("[data-edit-inc]").click(); panel.locator("[data-edit-inc]").click()
    t.check(field.input_value() == "100", "+ clamps at max", field.input_value())
    field.fill("87"); panel.locator("[data-edit-ok]").click()
    calls = svc(page)
    t.check(calls and calls[-1]["domain"] == "number" and calls[-1]["data"]["value"] == 85,
            "typed 87 snaps to 85 and writes number.set_value", json.dumps(calls[-1:]))
    page.wait_for_timeout(600)
    t.check(page.locator(in_card(".slider-edit")).count() == 0, "panel closes after apply")
    t.check(page.locator(in_card('input[data-entity="number.evcc_openwb_limit_soc"] + button.slider-val')).inner_text().strip().startswith("85"),
            "value reflects the new state after re-render")

    # --- comma input + cancel via Escape ----------------------------------------
    page.locator(in_card('input[data-entity="number.evcc_openwb_limit_soc"] + button.slider-val')).click()
    field = page.locator(in_card(".slider-edit-input")); field.fill("92,4"); field.press("Enter")
    t.check(svc(page)[-1]["data"]["value"] == 90, "comma decimal parsed, snapped to grid", json.dumps(svc(page)[-1]))
    page.wait_for_timeout(400)
    n_before = len(svc(page))
    page.locator(in_card('input[data-entity="number.evcc_openwb_limit_soc"] + button.slider-val')).click()
    page.locator(in_card(".slider-edit-input")).press("Escape")
    t.check(page.locator(in_card(".slider-edit")).count() == 0 and len(svc(page)) == n_before, "Escape discards without a write")

    # --- select-backed slider (min_current: options incl. 0.125…, state 6) ---------
    page.locator(in_card('input[data-entity="select.evcc_openwb_min_current"] + button.slider-val')).click()
    panel = page.locator(in_card(".slider-edit")); field = panel.locator(".slider-edit-input")
    t.check(field.input_value() == "6", "select slider shows option value", field.input_value())
    panel.locator("[data-edit-dec]").click()
    t.check(field.input_value() == "5", "− walks to previous option", field.input_value())
    for _ in range(7): panel.locator("[data-edit-dec]").click()   # 5,4,3,2,1,0.5,0.25,0.125
    t.check(field.input_value() == "0.125", "− walks down through fractional options to the first", field.input_value())
    panel.locator("[data-edit-dec]").click()
    t.check(field.input_value() == "0.125", "− clamps at first option", field.input_value())
    panel.locator("[data-edit-ok]").click()
    c = svc(page)[-1]
    t.check(c["domain"] == "select" and c["data"]["option"] == "0.125", "writes select.select_option with option string", json.dumps(c))
    page.wait_for_timeout(500)

    # --- battery boost (select options 0..100 step 5, state 100 → label 'Aus') --------
    boost = page.locator(in_card("button.boost-val"))
    t.check(boost.count() == 1 and boost.inner_text().strip() == "Aus", "boost shows 'Aus' at 100", boost.inner_text())
    boost.click(); panel = page.locator(in_card(".slider-edit"))
    panel.locator("[data-edit-dec]").click(); panel.locator("[data-edit-dec]").click()
    t.check(panel.locator(".slider-edit-input").input_value() == "90", "boost − steps by 5", panel.locator(".slider-edit-input").input_value())
    panel.locator("[data-edit-ok]").click()
    c = svc(page)[-1]
    t.check(c["domain"] == "select" and c["data"]["entity_id"].endswith("battery_boost_limit") and c["data"]["option"] == "90",
            "boost apply writes nearest option", json.dumps(c))
    page.wait_for_timeout(500)
    t.check(page.locator(in_card("button.boost-val")).inner_text().strip() == "90 %", "boost label shows 90 %", page.locator(in_card("button.boost-val")).inner_text())

    # --- plan target (local state, no service call) --------------------------------
    n_before = len(svc(page))
    plan_val = page.locator(in_card("button.plan-soc-val"))
    t.check(plan_val.count() == 1, "plan target is a tap target")
    plan_val.click(); panel = page.locator(in_card(".slider-edit"))
    panel.locator(".slider-edit-input").fill("77"); panel.locator("[data-edit-ok]").click()
    soc = page.evaluate("window.__card._planState['openwb']?.soc")
    t.check(soc == 75 and len(svc(page)) == n_before, "plan target snaps to 75, stored locally, no service call", f"soc={soc}")
    t.check(page.locator(in_card("button.plan-soc-val")).inner_text().strip() == "75 %", "plan label updated")

    # --- keyboard on the range writes ---------------------------------------------
    n_before = len(svc(page))
    rng = page.locator(in_card('input[data-entity="number.evcc_openwb_limit_soc"]'))
    rng.focus(); rng.press("ArrowRight")
    t.check(len(svc(page)) == n_before + 1 and svc(page)[-1]["domain"] == "number", "arrow key on slider writes to HA", json.dumps(svc(page)[-1]))
    # A key that moves nothing (already at the bound) must not write the same value again.
    rng.press("Home"); page.wait_for_timeout(100)
    n_at_min = len(svc(page))
    rng.press("ArrowLeft"); rng.press("ArrowLeft"); page.wait_for_timeout(100)
    t.check(len(svc(page)) == n_at_min, "arrow key at the range bound writes nothing", f"{len(svc(page)) - n_at_min} extra call(s)")
    page.wait_for_timeout(500)

    # --- outside click closes the panel and the click still lands (gear toggle) ------
    page.locator(in_card('input[data-entity="number.evcc_openwb_limit_soc"] + button.slider-val')).click()
    t.check(page.locator(in_card(".slider-edit")).count() == 1, "panel open before outside click")
    gear = page.locator(in_card("button.current-toggle-btn"))
    expanded_before = page.locator(in_card(".current-block-body")).get_attribute("hidden") is None
    gear.click(); page.wait_for_timeout(300)
    expanded_after = page.locator(in_card(".current-block-body")).get_attribute("hidden") is None
    t.check(page.locator(in_card(".slider-edit")).count() == 0, "outside click closes panel")
    t.check(expanded_before != expanded_after, "gear click still toggles the block", f"{expanded_before}->{expanded_after}")
    editing = page.evaluate("window.__card._sliderEditing")
    t.check(editing is False, "editing flag cleared after outside close", str(editing))

    # --- a click outside the CARD closes the panel too ------------------------------------
    # Nothing else ever closes it (no blur, no timeout), and an open panel keeps
    # every hass update deferred, so a tap on the rest of the dashboard has to end it.
    page.locator(in_card('input[data-entity="number.evcc_openwb_limit_soc"] + button.slider-val')).click()
    t.check(page.locator(in_card(".slider-edit")).count() == 1, "panel open before a click outside the card")
    page.mouse.click(5, 5); page.wait_for_timeout(300)
    t.check(page.locator(in_card(".slider-edit")).count() == 0 and page.evaluate("window.__card._sliderEditing") is False,
            "a click outside the card closes the panel")

    # --- a hass update deferred by panel A is not lost when the same tap opens panel B ----
    page.evaluate("""() => {
      const c = window.__card, orig = c._render.bind(c);
      window.__renders = 0;
      c._render = function (...a) { window.__renders++; return orig(...a); };
    }""")
    page.locator(in_card('input[data-entity="number.evcc_openwb_limit_soc"] + button.slider-val')).click()
    page.evaluate("""() => { const id = 'sensor.evcc_openwb_charge_power';
      const st = { ...window.__hass.states, [id]: { ...window.__hass.states[id], state: '4343' } };
      window.__hass.states = st; window.__card.hass = { ...window.__hass, states: st }; }""")
    t.check(page.evaluate("window.__card._pendingRender") is True and page.evaluate("window.__renders") == 0,
            "hass update is deferred while panel A is open")
    page.locator(in_card('input[data-entity="select.evcc_openwb_min_soc"] + button.slider-val')).click(); page.wait_for_timeout(200)
    t.check(page.locator(in_card(".slider-edit")).count() == 1 and page.evaluate("window.__renders") == 0,
            "tapping another value swaps the panel without rendering in between",
            f"panels={page.locator(in_card('.slider-edit')).count()} renders={page.evaluate('window.__renders')}")
    t.check(page.evaluate("window.__card._pendingRender") is True, "the deferred update is still pending behind panel B")
    page.locator(in_card("[data-edit-cancel]")).click(); page.wait_for_timeout(200)
    t.check(page.evaluate("window.__renders") == 1, "closing panel B renders the deferred update", str(page.evaluate("window.__renders")))
    t.check(page.evaluate("window.__card._pendingRender") is False, "and nothing stays pending")
    done(page)

    # --- compact: tab switch closes the panel ------------------------------------------
    t.group("interaction - compact tab switch")
    page = new_page(browser, 480, 1200)
    open_card(page, port, config={"mode": "compact", "loadpoints": ["openwb"]})
    page.locator(in_card("button.compact-tab")).nth(1).click(); page.wait_for_timeout(200)
    page.locator(in_card('input[data-entity="number.evcc_openwb_limit_soc"] + button.slider-val')).click()
    t.check(page.locator(in_card(".slider-edit")).count() == 1, "panel opens in settings tab")
    page.locator(in_card("button.compact-tab")).nth(0).click(); page.wait_for_timeout(300)
    t.check(page.locator(in_card(".slider-edit")).count() == 0, "tab switch closes panel")
    t.check(page.locator(in_card("button.compact-tab.active")).get_attribute("data-tab") == "0", "tab switch still happened")
    t.check(page.evaluate("window.__card._sliderEditing") is False, "editing flag cleared")
    done(page)

    # The smart cost chip sits on the control tab, its limit in the settings
    # tab: a tap on it switches there and opens the limit, as the plan chip
    # switches to the plan tab.
    t.group("interaction - compact smart cost chip")
    page = new_page(browser, 480, 1200)
    errors = open_card(page, port, config={"mode": "compact", "loadpoints": ["openwb"]}, set={"number.evcc_openwb_smart_cost_limit": "0.25"})
    page.locator(in_card(".smart-cost-chip")).click(); page.wait_for_timeout(300)
    sec = in_card('[data-lp-smart-cost-section="openwb"]')
    t.check(page.locator(in_card("button.compact-tab.active")).get_attribute("data-tab") == "1" and page.locator(sec).is_visible() and not errors,
            "the chip switches to the settings tab and shows the limit",
            f"tab={page.locator(in_card('button.compact-tab.active')).get_attribute('data-tab')} visible={page.locator(sec).is_visible()} {'; '.join(errors)[:120]}")
    push_states(page); settle(page)
    t.check(page.locator(in_card("button.compact-tab.active")).get_attribute("data-tab") == "1" and page.locator(sec).is_visible(),
            "and stays there through the next render", "")
    page.locator(in_card('button.compact-tab[data-tab="0"]')).click(); page.wait_for_timeout(200)
    t.check(page.locator(in_card("button.compact-tab.active")).get_attribute("data-tab") == "0" and not page.locator(sec).is_visible(),
            "the control tab comes back with its own tab button", "")
    done(page)

    # --- plan preview via WebSocket fixture ------------------------------------------------
    t.group("interaction - plan preview")
    page = new_page(browser, 480, 1200)
    open_card(page, port, config={"mode": "plan", "loadpoints": ["openwb"]})
    page.locator(in_card("button.plan-soc-val")).click()
    page.locator(in_card(".slider-edit-input")).fill("80"); page.locator(in_card("[data-edit-ok]")).click()
    page.wait_for_timeout(1500)   # 500 ms debounce + fetch + render
    calls = [c for c in page.evaluate("window.__hass.wsCalls") if c["type"] == "evcc_intg/plan_preview"]
    # ha-evcc declares value as vol.Coerce(str), so the card sends it as a string.
    t.check(len(calls) >= 1 and calls[-1]["kind"] == "soc" and str(calls[-1]["value"]) == "80"
            and calls[-1]["loadpoint"] == 1 and "timestamp" in calls[-1],
            "plan target change requests plan_preview {loadpoint, kind, value, timestamp}", json.dumps(calls[-1:]))
    bars = page.locator(in_card(".plan-preview svg rect")).count()
    t.check(bars > 0 and page.locator(in_card(".plan-preview-value")).count() >= 2, "plan preview chart + duration/cost rendered", f"{bars} bars")
    # the fixture's 5477 s at 11000 W, in hours and minutes rather than m:ss
    dur = page.locator(in_card(".plan-preview-left .plan-preview-value")).inner_text().strip()
    t.check(dur == "1 h 31 min @ 11 kW", "plan preview duration reads in hours and minutes, no m:ss", dur)
    page.locator("#host").screenshot(path=str(OUT / "plan-preview.png"))
    # evcc computes the preview with the vehicle's current precondition, which
    # the request does not carry. A changed setting reported by HA has to fetch
    # the preview again and redraw the chart, without a page reload.
    n0 = len([c for c in page.evaluate("window.__hass.wsCalls") if c["type"] == "evcc_intg/plan_preview"])
    page.evaluate("""() => { const st = { ...window.__hass.states }, id = 'select.evcc_openwb_plan_strategy_precondition';
      st[id] = { ...st[id], state: '3600' }; window.__hass.states = st; window.__card.hass = { ...window.__hass, states: st }; }""")
    page.wait_for_timeout(1500)
    n1 = len([c for c in page.evaluate("window.__hass.wsCalls") if c["type"] == "evcc_intg/plan_preview"])
    t.check(n1 == n0 + 1, "a changed precondition fetches the preview again", f"{n0} -> {n1} plan_preview call(s)")
    t.check(page.locator(in_card(".plan-preview svg rect")).count() > 0 and page.locator(in_card(".plan-preview-loading")).count() == 0,
            "and the chart is drawn again from the new answer")
    # The same setting again is no reason to fetch: the key holds the settings, not the render count.
    page.evaluate("() => { window.__card._lastRenderKey = null; window.__card._render(); }"); page.wait_for_timeout(800)
    n2 = len([c for c in page.evaluate("window.__hass.wsCalls") if c["type"] == "evcc_intg/plan_preview"])
    t.check(n2 == n1, "a render with unchanged settings fetches nothing", f"{n1} -> {n2}")
    done(page)

    # evcc answers without a plan for three reasons, told apart by the duration (#226).
    # window.__plan replaces the plan answer, window.__gapH sets how long before the target the prices end.
    def empty_plan(answer, gap_h):
        """The preview with the prices ending gap_h hours before the target."""
        page = new_page(browser, 480, 1200)
        errors = open_card(page, port, config={"mode": "plan", "loadpoints": ["openwb"]})
        page.evaluate("""([answer, gapH]) => { const hass = window.__hass, ws = hass.callWS;
          window.__plan = answer; window.__gapH = gapH;
          hass.callWS = msg => ws(msg).then(r => {
            if (msg.type === 'evcc_intg/plan_preview') { window.__target = Date.parse(msg.timestamp); return window.__plan ?? r; }
            if (msg.type === 'evcc_intg/forecast' && msg.kind === 'grid') {
              const end = window.__target - window.__gapH * 3600000;
              return { ...r, rates: [{ start: new Date(end - 3600000).toISOString(), end: new Date(end).toISOString(), value: 0.3 }] };
            }
            return r; });
          const c = window.__card; c._wsCache = {}; c.hass = { ...hass }; }""", [answer, gap_h])
        page.locator(in_card("button.plan-soc-val")).click()
        page.locator(in_card(".slider-edit-input")).fill("80"); page.locator(in_card("[data-edit-ok]")).click()
        page.wait_for_timeout(1500); settle(page)
        return page, errors
    def previews(page):
        return len([c for c in page.evaluate("window.__hass.wsCalls") if c["type"] == "evcc_intg/plan_preview"])
    def new_prices(page, gap_h):
        """The forecast is due again and now ends gap_h hours before the target."""
        page.evaluate("g => { window.__gapH = g; delete window.__card._wsCache['forecast:grid']; }", gap_h)
        push_states(page); page.wait_for_timeout(1200); settle(page)
    loc = json.loads((ROOT / "dist/locales/de.json").read_text(encoding="utf-8"))
    base = {"power": 11000, "smartCostType": "price", "currency": "EUR"}
    text = lambda page: page.locator(in_card(".plan-preview")).inner_text()

    page, errors = empty_plan({**base, "duration": 0, "plan": None}, 7)
    t.check(loc["planPreviewNoCharge"] in text(page) and not errors, "no plan, duration 0: no charging needed", text(page))
    done(page)
    page, errors = empty_plan({"smartCostType": "price", "currency": "EUR"}, 7)
    t.check(loc["planPreviewError"] in text(page) and not errors, "no plan, no duration: preview unavailable", text(page))
    done(page)

    page, errors = empty_plan({**base, "duration": 10800, "plan": None}, 7)
    t.check(loc["planPreviewWaiting"] in text(page) and "3 h" in text(page) and loc["planPreviewNoCharge"] not in text(page) and not errors,
            "no plan, duration 3 h: waits for the prices and shows the duration", text(page))
    n0 = previews(page)
    push_states(page); settle(page)
    new_prices(page, 5)
    t.check(previews(page) == n0, "prices that still end too early ask for no preview", f"{n0} -> {previews(page)}")
    new_prices(page, 1)
    n1 = previews(page)
    push_states(page); settle(page); push_states(page); settle(page)
    t.check(n1 == n0 + 1 and previews(page) == n1 and loc["planPreviewWaiting"] in text(page),
            "prices that reach far enough ask once, also when evcc still has no plan", f"{n0} -> {n1} -> {previews(page)}")
    page.evaluate("window.__plan = null")   # evcc plans from here on
    new_prices(page, 0)
    t.check(previews(page) == n1 + 1 and page.locator(in_card(".plan-preview svg rect")).count() > 0 and loc["planPreviewWaiting"] not in text(page),
            "and the plan replaces the note once evcc has one", f"{n1} -> {previews(page)}: {text(page)[:80]}")
    done(page)

    # --- hide_settings + slider_steps ---------------------------------------------------
    t.group("config - hide_settings / slider_steps")
    page = new_page(browser, 480, 1200)
    all_keys = ["limit_soc", "min_soc", "phases", "max_current", "min_current", "battery_boost", "solar_share", "priority", "smart_cost_limit", "smart_feed_in_priority_limit"]
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "hide_settings": all_keys})
    t.check(page.locator(in_card(".current-block")).count() == 0, "all hidden: charge settings block gone")
    t.check(page.locator(in_card(".sliders")).count() == 0, "all hidden: soc sliders gone")
    done(page)
    page = new_page(browser, 480, 1200)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "hide_settings": ["priority", "phases"],
                                  "charge_current_settings": "expanded", "slider_steps": {"limit_soc": 10}})
    t.check(page.locator(in_card('input[data-entity="number.evcc_openwb_priority"]')).count() == 0, "priority hidden")
    t.check(page.locator(in_card(".phase-btn-group")).count() == 0, "phases hidden")
    t.check(page.locator(in_card('input[data-entity="select.evcc_openwb_max_current"]')).count() == 1, "max_current still shown")
    t.check(page.locator(in_card('input[data-entity="number.evcc_openwb_limit_soc"]')).get_attribute("step") == "10", "slider_steps overrides range step")
    page.locator(in_card('input[data-entity="number.evcc_openwb_limit_soc"] + button.slider-val')).click()
    panel = page.locator(in_card(".slider-edit")); v0 = panel.locator(".slider-edit-input").input_value()
    panel.locator("[data-edit-dec]").click(); v1 = panel.locator(".slider-edit-input").input_value()
    t.check(float(v0) - float(v1) == 10, "− uses the overridden step", f"{v0}->{v1}")
    page.locator("#host").screenshot(path=str(OUT / "panel-open.png"))
    done(page)

    # The key is the ha-evcc feature the entity was discovered under, matched
    # exactly: a short key must not steer every feature ending in it. And a step
    # on a select-backed slider cannot apply, which the card has to say out loud.
    page = new_page(browser, 480, 1200)
    warnings = []
    page.on("console", lambda m: warnings.append(m.text) if m.type == "warning" else None)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"],
                                  "charge_current_settings": "expanded",
                                  "slider_steps": {"soc": 3, "max_current": 2}})
    own = page.evaluate("window.__hass.states['number.evcc_openwb_limit_soc'].attributes.step")
    got = page.locator(in_card('input[data-entity="number.evcc_openwb_limit_soc"]')).get_attribute("step")
    t.check(got == str(own), "a short key does not reach a longer feature (soc leaves limit_soc alone)",
            f"step {got}, entity says {own}")
    t.check(page.locator(in_card('input[data-entity="select.evcc_openwb_max_current"]')).get_attribute("step") == "1",
            "a select-backed slider keeps walking option indexes")
    t.check(any("slider_steps.max_current" in w for w in warnings),
            "a step on a select-backed slider is reported in the console", "; ".join(warnings)[:200])
    t.check(not any("slider_steps.soc" in w for w in warnings),
            "a key that matches nothing stays quiet", "; ".join(warnings)[:200])
    done(page)

    # --- more-info on the header values (loadpoint and compact share the render) ---
    t.group("interaction - more-info on the loadpoint values")
    hook = "() => { window.__moreInfo = []; window.__card.addEventListener('hass-more-info', e => window.__moreInfo.push(e.detail.entityId)); }"
    expected = {
        ".power-value":                 "sensor.evcc_openwb_charge_power",
        ".power-current":               "sensor.evcc_openwb_charge_currents_0",
        '[data-live-type="soc-pct"]':   "sensor.evcc_openwb_vehicle_soc",
        ".lp-badge":                    "binary_sensor.evcc_openwb_charging",
        ".lp-remaining":                "sensor.evcc_openwb_charge_remaining_duration",
        ".session-item":                "sensor.evcc_openwb_session_energy",
    }
    for mode in ("loadpoint", "compact"):
        page = new_page(browser, 480, 1600)
        errors = open_card(page, port, config={"mode": mode, "loadpoints": ["openwb"]})
        page.evaluate(hook)
        for sel, entity in expected.items():
            el = page.locator(in_card(sel)).first
            if el.count() == 0:
                t.fail(f"{mode}: {sel} is rendered", "not found"); continue
            if mode == "compact" and sel == ".session-item":
                page.locator(in_card('button.compact-tab[data-tab="3"]')).click(); page.wait_for_timeout(100)
            attr = el.get_attribute("data-more-info")
            if attr != entity:
                t.fail(f"{mode}: {sel} carries the entity", f"data-more-info={attr}"); continue
            page.evaluate("() => { window.__moreInfo = []; }")
            el.click(force=True); page.wait_for_timeout(50)
            fired = page.evaluate("window.__moreInfo")
            t.check(fired == [entity], f"{mode}: a click on {sel} opens more-info of {entity}", json.dumps(fired))
        # The slider values keep their own action: no more-info on the tap target of a slider.
        t.check(page.locator(in_card("button.slider-val[data-more-info]")).count() == 0,
                f"{mode}: the slider values open the input panel, not more-info")
        t.check(not errors, f"{mode}: no console errors", "; ".join(errors)[:200])
        done(page)

    # Live updates of the power value and the SoC keep the attribute in place.
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]})
    page.evaluate("() => { const c = window.__card; c._updateLiveValues(); }")
    kept = page.evaluate("""() => ['.power-value', '[data-live-type="soc-pct"]']
        .map(s => window.__card.shadowRoot.querySelector(s)?.dataset.moreInfo)""")
    t.check(all(kept), "a live update leaves the more-info attribute on the value", json.dumps(kept))
    done(page)

    # --- mode buttons mark the pressed one at once ---------------------------------
    t.group("interaction - mode buttons")
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]})
    active = lambda: page.evaluate("window.__card.shadowRoot.querySelector('.mode-btn.active')?.dataset.value")
    before = active()
    # Synchronous click and read: no hass update, no render, no round trip in between.
    now = page.evaluate("""() => { const c = window.__card;
      c.shadowRoot.querySelector('button.mode-btn[data-value="now"]').click();
      return c.shadowRoot.querySelector('.mode-btn.active')?.dataset.value; }""")
    t.check(before != "now" and now == "now", "the pressed mode button is active before HA answers", f"{before} -> {now}")
    page.wait_for_timeout(600)
    t.check(active() == "now", "and stays active once the state comes back", active())
    # A failed service call gives the mark back to the previous button.
    # The card holds its own copy of the hass object, so the stub goes there.
    page.evaluate("() => { window.__card._hass.callService = () => Promise.reject(new Error('mock: refused')); }")
    warnings = []
    page.on("console", lambda m: warnings.append(m.text) if m.type == "warning" else None)
    page.evaluate("""() => window.__card.shadowRoot.querySelector('button.mode-btn[data-value="off"]').click()""")
    page.wait_for_timeout(100)
    t.check(active() == "now", "a refused call reverts to the previous mode button", active())
    t.check(any("select_option failed" in w for w in warnings), "and says so in the console", "; ".join(warnings)[:120])
    done(page)

    # Before HA answers, a render for some other value must not take the mark
    # away again: the pressed mode has to be what the template draws until the
    # state moves, on every control with an optimistic mark.
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"})
    page.evaluate("""() => { const c = window.__card;
      c._hass.callService = (d, s, data) => { window.__hass.serviceCalls.push({ domain: d, service: s, data }); return Promise.resolve(); };
      window.__push = (mut) => { const st = { ...window.__hass.states }; mut(st); window.__hass.states = st; c.hass = { ...window.__hass, states: st }; }; }""")
    page.locator(in_card('button.mode-btn[data-value="now"]')).click()
    page.locator(in_card('button.phase-btn[data-value="1"]')).click()
    page.evaluate("""() => window.__push(st => { const id = 'sensor.evcc_openwb_charge_power'; st[id] = { ...st[id], state: '9.9' }; })""")
    page.wait_for_timeout(600)
    r = page.evaluate("""() => { const r = window.__card.shadowRoot; return {
      mode: r.querySelector('.mode-btn.active')?.dataset.value, phase: r.querySelector('.phase-btn.active')?.dataset.value }; }""")
    t.check(r["mode"] == "now" and r["phase"] == "1", "a render before HA answers keeps the pressed mode and phase", json.dumps(r))
    # HA reports something other than the old state: that wins over the mark.
    page.evaluate("""() => window.__push(st => { const id = 'select.evcc_openwb_mode'; st[id] = { ...st[id], state: 'off' }; })""")
    page.wait_for_timeout(600)
    t.check(page.evaluate("window.__card.shadowRoot.querySelector('.mode-btn.active')?.dataset.value") == "off",
            "a state HA reports overrides the optimistic mark")
    done(page)

    # HA never answers: evcc changed back before ha-evcc read the value, or did
    # not take it. No state moves, so the expiry has to bring the render itself.
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]})
    before = active()
    page.evaluate("""() => { const c = window.__card; c._hass.callService = () => Promise.resolve();
      c.shadowRoot.querySelector('button.mode-btn[data-value="now"]').click(); }""")
    page.wait_for_timeout(600)
    marked = active()
    page.wait_for_timeout(6000)
    t.check(before != "now" and marked == "now" and active() == before,
            "without an answer from HA the pressed mode falls back once the mark expires", f"{before} -> {marked} -> {active()}")
    done(page)

    # The same for a select, whose shown value the morph leaves alone while its
    # markup says what it said before: once the mark is dropped (expired, the
    # call refused), the select shows the state HA reports again, also on a card
    # that was detached meanwhile. A late failure of an older call keeps the
    # mark of a newer one.
    sel_css = 'select.batt-inline-select[data-entity="select.evcc_priority_soc"]'
    shown = lambda: page.evaluate(f"window.__card.shadowRoot.querySelector('{sel_css}').value")
    pick  = lambda v: page.locator(in_card(sel_css)).first.select_option(v)
    def batt_page(call_js):
        p = new_page(browser, 480, 1600)
        open_card(p, port, mode="battery")
        p.evaluate("(js) => { const c = window.__card; c._expectMs = 400; c._hass.callService = new Function('return (' + js + ')')(); }", call_js)
        return p
    page = batt_page("() => Promise.resolve()")
    before = shown(); pick("30"); page.wait_for_timeout(100)
    marked = shown(); page.wait_for_timeout(700)
    t.check(before != "30" and marked == "30" and shown() == before,
            "a select without an answer from HA falls back once the mark expires", f"{before} -> {marked} -> {shown()}")
    done(page)
    page = batt_page("() => Promise.reject(new Error('refused'))")
    before = shown(); pick("30"); page.wait_for_timeout(150)
    t.check(shown() == before, "a refused call: the select falls back at once", f"{before} -> {shown()}")
    done(page)
    page = batt_page("() => Promise.resolve()")
    before = shown(); pick("30"); page.wait_for_timeout(100)
    page.evaluate("() => { const c = window.__card; window.__host = c.parentNode; window.__host.removeChild(c); }")
    page.wait_for_timeout(700)
    page.evaluate("() => window.__host.appendChild(window.__card)"); page.wait_for_timeout(300)
    t.check(shown() == before, "the mark expired while the card was detached: mounted again, it shows HA's state", f"{before} -> {shown()}")
    done(page)
    page = batt_page("() => { window.__n = (window.__n || 0) + 1; return window.__n === 1 ? new Promise((_, no) => setTimeout(() => no(new Error('late')), 200)) : Promise.resolve(); }")
    page.evaluate("() => { window.__card._expectMs = 3000; }")
    pick("30"); page.wait_for_timeout(50); pick("40"); page.wait_for_timeout(400)
    t.check(shown() == "40" and page.evaluate("window.__card._expected['select.evcc_priority_soc']?.value") == "40",
            "a late failure of an older call keeps the mark of the newer one", shown())
    done(page)

    # --- a focused input holds every render back ------------------------------------
    t.group("interaction - inputs hold the render")
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]})
    # The render is asked for directly, the way a WebSocket result or a plan
    # reset does, so the guard has to sit in _render() itself.
    same_after_render = lambda sel: page.evaluate("""(sel) => { const c = window.__card, before = c.shadowRoot.querySelector(sel);
        c._lastRenderKey = null; c._render();
        return { same: before === c.shadowRoot.querySelector(sel), pending: c._pendingRender }; }""", sel)
    page.locator(in_card("input.plan-time-input")).first.focus()
    r = same_after_render("input.plan-time-input")
    t.check(r["same"] and r["pending"], "a focused time input keeps its element through a render", json.dumps(r))
    page.evaluate("() => window.__card.shadowRoot.querySelector('input.plan-time-input').blur()")
    page.wait_for_timeout(50)
    r2 = page.evaluate("""() => { const c = window.__card; return { pending: c._pendingRender, focused: c._inputFocused }; }""")
    t.check(not r2["pending"] and r2["focused"] is None, "blur runs the deferred render and lifts the guard", json.dumps(r2))
    sel = page.locator(in_card("select.vehicle-select")).first
    if sel.count():
        sel.focus()
        r = same_after_render("select.vehicle-select")
        t.check(r["same"] and r["pending"], "a focused vehicle select keeps its element through a render", json.dumps(r))
        page.evaluate("""() => { const s = window.__card.shadowRoot.querySelector('select.vehicle-select');
            s.dispatchEvent(new Event('change', { bubbles: true })); }""")
        page.wait_for_timeout(700)
        t.check(page.evaluate("!window.__card._pendingRender && !window.__card._inputFocused"),
                "a change lifts the guard and the deferred render runs")
    else:
        t.fail("a focused vehicle select keeps its element through a render", "no vehicle select rendered")
    # A slider drag holds a direct render too, not only the hass setter.
    rng = page.locator(in_card('input[data-entity="number.evcc_openwb_limit_soc"]'))
    box = rng.bounding_box()
    page.mouse.move(box["x"] + 10, box["y"] + box["height"] / 2); page.mouse.down()
    r = same_after_render('input[data-entity="number.evcc_openwb_limit_soc"]')
    page.mouse.up(); page.wait_for_timeout(100)
    t.check(r["same"] and r["pending"], "a slider drag keeps its element through a direct render", json.dumps(r))
    t.check(page.evaluate("!window.__card._pendingRender && !window.__card._isDragging"), "pointerup runs the deferred render")
    # A re-mount with the guard still set must not stay deferred: detach clears it.
    page.locator(in_card("input.plan-time-input")).first.focus()
    page.evaluate("""() => { const c = window.__card, host = c.parentNode; host.removeChild(c); host.appendChild(c); }""")
    page.wait_for_timeout(500)
    t.check(page.evaluate("!window.__card._inputFocused && !window.__card._pendingRender"), "a re-mount clears the guard")
    done(page)

    # Regression: with a render pending while the dropdown is open, the pick
    # must reach HA as picked. The guard used to run the deferred render right
    # inside the change event, before the view's handler read the value, and
    # the morph had put the old state back by then.
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]})
    page.evaluate("""() => {
      const c = window.__card;
      // HA answers late: the call goes out, the state does not move.
      c._hass.callService = (d, s, data) => { window.__hass.serviceCalls.push({ domain: d, service: s, data }); return Promise.resolve(); };
      c.shadowRoot.querySelector('select.plan-precondition-select').focus();
      const st = { ...window.__hass.states }; const id = 'sensor.evcc_openwb_charge_power';
      st[id] = { ...st[id], state: '1.111' }; window.__hass.states = st; c.hass = { ...window.__hass, states: st };
      window.__hass.serviceCalls.length = 0;
    }""")
    t.check(page.evaluate("window.__card._pendingRender"), "a render is pending while the precondition select is open")
    page.locator(in_card("select.plan-precondition-select")).select_option("1800"); page.wait_for_timeout(300)
    call = page.evaluate("window.__hass.serviceCalls.find(c => c.service === 'select_option')")
    t.check(call and call["data"]["option"] == "1800", "the picked precondition is what goes to HA, not the old state", json.dumps(call))
    t.check(page.evaluate("window.__card.shadowRoot.querySelector('select.plan-precondition-select').value") == "1800",
            "and the select keeps showing the pick until HA reports it back")
    # The same for a typed time: the value the user set is what the plan state takes.
    page.evaluate("""() => { const c = window.__card; c.shadowRoot.querySelector('input.plan-time-input').focus();
      const st = { ...window.__hass.states }; const id = 'sensor.evcc_openwb_charge_power';
      st[id] = { ...st[id], state: '2.222' }; window.__hass.states = st; c.hass = { ...window.__hass, states: st }; }""")
    page.locator(in_card("input.plan-time-input")).fill("2026-09-19T07:30")
    page.evaluate("() => window.__card.shadowRoot.querySelector('input.plan-time-input').dispatchEvent(new Event('change', { bubbles: true }))")
    page.wait_for_timeout(300)
    t.check(page.evaluate("window.__card._planState.openwb?.time") == "2026-09-19T07:30",
            "a typed plan time survives the deferred render", str(page.evaluate("window.__card._planState.openwb?.time")))
    done(page)

    # --- the plan inputs follow HA until the user changes one --------------------
    # ha-evcc may report a saved plan only up to a minute later (it polls evcc).
    # The inputs neither jump back to the plan HA still reports nor stay apart
    # from evcc once it reports the new one.
    t.group("interaction - plan inputs follow HA")
    push = lambda ch: page.evaluate("""(ch) => { const st = { ...window.__hass.states };
      for (const [id, v] of Object.entries(ch)) st[id] = { ...st[id], state: v };
      window.__hass.states = st; window.__card.hass = { ...window.__hass, states: st }; }""", ch)
    time_in = lambda: page.locator(in_card("input.plan-time-input")).input_value()
    soc_in  = lambda: page.evaluate("window.__card._planState.openwb?.soc")
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "plan", "loadpoints": ["openwb"]})
    push({"sensor.evcc_openwb_effective_plan_time": "2026-09-20T06:00:00+02:00", "sensor.evcc_openwb_effective_plan_soc": "60"})
    page.wait_for_timeout(300)
    t.check(time_in() == "2026-09-20T06:00" and soc_in() == 60,
            "untouched inputs follow a plan that changes in evcc", f"{time_in()} {soc_in()}")
    page.locator(in_card("input.plan-time-input")).fill("2026-09-19T09:15"); page.wait_for_timeout(200)
    push({"sensor.evcc_openwb_effective_plan_soc": "70"}); page.wait_for_timeout(300)
    t.check(time_in() == "2026-09-19T09:15", "a typed time is not overwritten by a change from HA", time_in())
    page.locator(in_card("button.plan-btn.save")).click()
    page.wait_for_timeout(2500)
    t.check(time_in() == "2026-09-19T09:15", "saved, HA still on the old plan: the inputs keep the saved values", time_in())
    push({"sensor.evcc_openwb_effective_plan_time": "2026-09-19T09:15:00+02:00"}); page.wait_for_timeout(300)
    t.check(time_in() == "2026-09-19T09:15" and soc_in() == 70,
            "HA reports the saved plan: the inputs show it", f"{time_in()} {soc_in()}")
    push({"sensor.evcc_openwb_effective_plan_time": "2026-09-21T05:30:00+02:00"}); page.wait_for_timeout(300)
    t.check(time_in() == "2026-09-21T05:30", "and follow HA again after the save", time_in())
    done(page)

    # --- the charging bar outlives the render, so its pulse just goes on --------------
    t.group("interaction - charging pulse")
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]})
    r = page.evaluate("""() => { const c = window.__card;
        const before = c.shadowRoot.querySelector('.soc-fill.charging'); const a0 = before?.getAnimations()[0];
        c._lastRenderKey = null; c._render();
        const after = c.shadowRoot.querySelector('.soc-fill.charging');
        return { same: before === after, sameAnim: !!a0 && after.getAnimations()[0] === a0, state: a0?.playState }; }""")
    t.check(r["same"] and r["sameAnim"] and r["state"] == "running",
            "a re-render keeps the charging bar and its running pulse animation", json.dumps(r))
    done(page)


def slider_touch(browser, port, t):
    """A finger that comes down on a slider to scroll the page. The browser moves
    the thumb, then ends the touch with pointercancel: the card must not stay
    locked, write nothing and show the state again. Chromium gets real touches
    (CDP), WebKit the events Chromium was seen to send."""
    t.group("slider touch - scrolling over a slider")
    real = t.browser == "chromium"
    root = "window.__card.shadowRoot"
    lp   = {"mode": "loadpoint", "loadpoint": "openwb"}
    plan = {"mode": "plan", "loadpoint": "openwb"}
    lim, soc = "number.evcc_openwb_limit_soc", "input.plan-soc-range"
    boost    = "select.evcc_openwb_battery_boost_limit"

    def finger(page, sel, dx, dy):
        """One swipe on the slider, its panel unfolded, from just beside the thumb,
        so the touch moves the value before the browser decides. Returns the
        pointer events that ended it and whether the value moved."""
        x, y = page.evaluate("""(sel) => { const i = %s.querySelector(sel);
            document.body.style.height = "5000px";
            for (let e = i; e; e = e.parentElement) if (getComputedStyle(e).display === "none") e.style.display = "block";
            window.__ev = []; window.__moved = false; i.addEventListener("input", () => { window.__moved = true; });
            for (const n of ["pointerup", "pointercancel"]) i.addEventListener(n, () => window.__ev.push(n));
            const r = i.getBoundingClientRect(), f = (i.value - i.min) / (i.max - i.min);
            return [r.x + 8 + (f - .1) * (r.width - 16), r.y + r.height / 2]; }""" % root, sel)
        if not real:
            page.evaluate("""([sel, up]) => { const i = %s.querySelector(sel), fire = n => i.dispatchEvent(new PointerEvent(n, { bubbles: true, pointerType: "touch" }));
                fire("pointerdown"); i.value = Number(i.value) - 5; i.dispatchEvent(new Event("input", { bubbles: true }));
                fire(up ? "pointerup" : "pointercancel"); }""" % root, [sel, dx != 0])
        else:
            cdp   = page.context.new_cdp_session(page)
            touch = lambda kind, *pts: cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": a, "y": b} for a, b in pts]})
            touch("touchStart", (x, y))
            for i in range(1, 10):
                touch("touchMove", (x + i * dx, y + i * dy)); page.wait_for_timeout(16)
            touch("touchEnd")
            cdp.detach()
        settle(page)
        return page.evaluate("[...new Set(window.__ev), window.__moved]")

    shown = lambda page, sel: page.evaluate("(sel) => { const i = %s.querySelector(sel); return [i.value, i.nextElementSibling.textContent.trim()]; }" % root, sel)
    for name, cfg, sel, sets in (("limit", lp, f'input[data-entity="{lim}"]', {}),
                                 ("boost", lp, "input[data-boost-entity]", {boost: "80"}),
                                 ("plan target", plan, soc, {})):
        page = new_page(browser, 480, 1400)
        errors = open_card(page, port, config=cfg, set=sets)
        target = lambda: page.evaluate("(() => { const s = window.__card._planState.openwb; return s ? [s.soc, !!s.dirty] : null; })()")
        was, plan_was = shown(page, sel), target()
        ev = finger(page, sel, 0, -12)
        t.check(ev[0] == "pointercancel" and len(ev) == 2 and not page.evaluate("window.__card._isDragging"), f"{name}: scrolling ends the drag", str(ev))
        t.check(ev[-1], f"{name}: the touch had moved the value", str(ev))
        t.check(shown(page, sel) == was and target() == plan_was, f"{name}: slider and value are back on the state",
                f"{was} {plan_was} -> {shown(page, sel)} {target()}")
        t.check(svc(page) == [], f"{name}: scrolling writes nothing", json.dumps(svc(page)))
        # The card lives on: a change in HA is drawn.
        page.evaluate("""() => { const h = window.__hass, m = "select.evcc_openwb_mode";
            h.states = { ...h.states, [m]: { ...h.states[m], state: "off" } }; window.__card.hass = { ...h, states: h.states }; }""")
        settle(page); page.wait_for_timeout(350)
        t.check(page.evaluate("!window.__card._pendingRender && !window.__card._inputBusy()"), f"{name}: the next change in HA renders")
        if cfg is lp:
            t.check(page.evaluate(f"{root}.querySelector('button.mode-btn.active')?.dataset.value") == "off", f"{name}: the new mode is drawn")
        # A sideways drag still is a choice, written once.
        ev = finger(page, sel, -8, 0)
        now = shown(page, sel)
        t.check(ev == ["pointerup", True] and now != was, f"{name}: a sideways drag moves the slider", f"{ev} {was} -> {now}")
        if name == "plan target":
            t.check(target() == [int(now[0]), True] and svc(page) == [], "plan target: the drag sets the target", str(target()))
        else:
            t.check(len(svc(page)) == 1 and str(svc(page)[0]["data"].get("value", svc(page)[0]["data"].get("option"))) == now[0],
                    f"{name}: the drag is written once", json.dumps(svc(page)))
        t.check(not errors, f"{name}: no console errors", "; ".join(errors)[:200])
        done(page)

    # A target the user had chosen before survives the scrolling, and one that
    # another card's plan reset has emptied meanwhile is not brought back.
    page = new_page(browser, 480, 1400)
    open_card(page, port, config=plan)
    drag = """(between) => { const c = window.__card, i = c.shadowRoot.querySelector("input.plan-soc-range"), st = c._planState.openwb;
        st.soc = 70; st.dirty = true; c._lastRenderKey = null; c._render();
        const fire = n => i.dispatchEvent(new PointerEvent(n, { bubbles: true, pointerType: "touch" }));
        fire("pointerdown"); i.value = 65; i.dispatchEvent(new Event("input", { bubbles: true }));
        if (between) window.dispatchEvent(new CustomEvent("evcc-plan-reset", { detail: { lpName: "openwb", cleared: true } }));
        const during = st.soc; fire("pointercancel");
        const s = c._planState.openwb; return [during, s.soc, !!s.dirty, i.value]; }"""
    got = page.evaluate(drag, False)
    t.check(got == [65, 70, True, "70"], "plan target: a choice made before the scrolling stays", str(got))
    got = page.evaluate(drag, True)
    t.check(got[0] is None and got[1] not in (65, 70) and got[2] is False and got[3] == str(got[1]), "plan target: a plan deleted meanwhile is not undone", str(got))
    done(page)


def price_display(browser, port, t):
    """Prices per kWh read in the currency's subunit, as evcc shows them: the
    limit sliders, their direct input, the chip and the session price."""
    t.group("interaction - prices in ct")
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"},
                       set={"number.evcc_openwb_smart_cost_limit": "0.25"})
    t.check(not errors, "renders without errors", "; ".join(errors)[:300])
    val = page.locator(in_card('input[data-entity="number.evcc_openwb_smart_cost_limit"] + button.slider-val'))
    t.check(val.inner_text().strip() == "25,0 ct/kWh", "the price limit shows in ct with one decimal", val.inner_text())
    chip = page.locator(in_card(".smart-cost-chip")).inner_text()
    t.check("25,0 ct/kWh" in chip, "and the chip says the same", chip)
    session = page.locator(in_card(".session-item")).all_inner_texts()
    t.check(any("8,5 ct" in x for x in session), "the session price per kWh in ct", json.dumps(session))
    # the range input itself stays in the entity's unit, the label follows it
    page.locator(in_card('input[data-entity="number.evcc_openwb_smart_cost_limit"]')).evaluate(
        "el => { el.value = '0.305'; el.dispatchEvent(new Event('input')); }")
    t.check(val.inner_text().strip() == "30,5 ct/kWh", "dragging updates the label in ct", val.inner_text())

    val.click()
    panel = page.locator(in_card(".slider-edit")); field = panel.locator(".slider-edit-input")
    t.check(field.input_value() == "25,0" and panel.locator(".slider-edit-unit").inner_text() == "ct/kWh",
            "direct input in ct", f"{field.input_value()} {panel.locator('.slider-edit-unit').inner_text()}")
    panel.locator("[data-edit-inc]").click()
    t.check(field.input_value() == "25,5", "+ walks the step in ct (0.005 €/kWh = 0,5 ct)", field.input_value())
    page.evaluate("() => { window.__hass.serviceCalls.length = 0; }")
    field.fill("21,3"); panel.locator("[data-edit-ok]").click()
    call = [c for c in svc(page) if c["domain"] == "number"]
    t.check(call == [{"domain": "number", "service": "set_value",
                      "data": {"entity_id": "number.evcc_openwb_smart_cost_limit", "value": 0.215}}],
            "typed 21,3 ct snaps to 21,5 and writes 0.215 €/kWh", json.dumps(call))
    done(page)

    # A currency whose limits run into the thousands of its subunit: the field
    # of the direct input is read back, so it carries no digit grouping.
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"},
              set={"number.evcc_openwb_smart_cost_limit": "10"},
              attrs={"number.evcc_openwb_smart_cost_limit": {"unit_of_measurement": "SEK/kWh", "min": -5, "max": 20, "step": 0.01}})
    val = page.locator(in_card('input[data-entity="number.evcc_openwb_smart_cost_limit"] + button.slider-val'))
    t.check(val.inner_text().strip() == "1.000,0 öre/kWh", "10 SEK/kWh reads as 1.000,0 öre/kWh", val.inner_text())
    val.click()
    field = page.locator(in_card(".slider-edit-input"))
    t.check(field.input_value() == "1000,0", "the direct input shows it without a group separator", field.input_value())
    page.evaluate("() => { window.__hass.serviceCalls.length = 0; }")
    page.locator(in_card("[data-edit-ok]")).click()
    call = [c for c in svc(page) if c["domain"] == "number"]
    t.check(call == [{"domain": "number", "service": "set_value",
                      "data": {"entity_id": "number.evcc_openwb_smart_cost_limit", "value": 10}}],
            "and OK writes the value back unchanged", json.dumps(call))
    done(page)


def editor(browser, port, t):
    """The visual editor writes the whole card config on every change.

    Two rules matter for a Lovelace editor and neither is visible in the card:
    a change must emit the complete config (not a patch), and setting a field
    back to its default must drop the key again instead of writing an empty
    string into the dashboard YAML.
    """
    t.group("editor - config emission")
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint"})

    def mount(config):
        page.evaluate("""async (config) => {
          document.querySelectorAll("evcc-card-editor").forEach(e => e.remove());
          const ed = document.createElement("evcc-card-editor");
          window.__cfg = [];
          // JSON round trip: exactly what survives into the stored dashboard config,
          // so a key set to undefined disappears here the way it does in YAML.
          ed.addEventListener("config-changed", e => window.__cfg.push(JSON.parse(JSON.stringify(e.detail.config))));
          ed.setConfig(config);
          ed.hass = window.__hass;
          document.body.appendChild(ed);
          await new Promise(r => setTimeout(r, 900));
        }""", config)

    last  = lambda: page.evaluate("window.__cfg.length ? window.__cfg[window.__cfg.length - 1] : {}")
    count = lambda: page.evaluate("window.__cfg.length")
    fld   = lambda sel: page.locator(f"evcc-card-editor {sel}")
    fm    = lambda name: page.locator(f'evcc-card-editor ha-form [data-name="{name}"]')
    cb    = lambda field, lp: page.locator(f'evcc-card-editor ha-form input[data-name="{field}"][value="{lp}"]')

    mount({"mode": "loadpoint", "hide_settings": ["priority"]})
    boxes = page.evaluate("""() => {
      const b = [...document.querySelector("evcc-card-editor").shadowRoot.querySelectorAll('ha-form input[data-name="hide_settings"]')];
      return { count: b.length, checked: b.filter(x => x.checked).map(x => x.value) };
    }""")
    t.check(boxes["count"] == 10 and boxes["checked"] == ["priority"], "existing config is reflected in the checkboxes", json.dumps(boxes))
    t.check(count() == 0, "mounting alone emits nothing", f"{count()} events")

    # --- free text ---------------------------------------------------------------
    form_before = page.evaluate("window.__form = document.querySelector('evcc-card-editor').shadowRoot.querySelector('ha-form'), !!window.__form")
    fm("title").fill("Garage")
    t.check(last().get("title") == "Garage", "title input writes config.title", json.dumps(last()))
    t.check(last().get("mode") == "loadpoint" and last().get("hide_settings") == ["priority"],
            "the emitted config is complete, not just the changed key", json.dumps(last()))
    before = count()
    fm("title").press_sequentially(" 2")
    t.check(last().get("title") == "Garage 2" and count() == before + 1 and fm("title").input_value() == "Garage 2",
            "typing on keeps the space between the words, the space alone writes nothing", f"{json.dumps(last())}, {count() - before} events")
    t.check(form_before and page.evaluate("document.querySelector('evcc-card-editor').shadowRoot.querySelector('ha-form') === window.__form"),
            "HA's form is the same element after the changes, so focus and an open section survive", "")
    fm("title").fill("   ")
    t.check("title" not in last(), "a blank title drops the key instead of storing an empty string", json.dumps(last()))

    # --- sections ----------------------------------------------------------------
    # Display options and language/size sit in folded panels after the fields
    # that pick what the card is for. The panels are flattened, so their fields
    # write top level keys, and the title counts what is set inside.
    sec = lambda name: fld(f'ha-form details[data-section="section_{name}"]')
    order = page.evaluate("""() => [...document.querySelector("evcc-card-editor").shadowRoot.querySelector("ha-form").children]
      .map(e => e.dataset.section || e.dataset.field)""")
    t.check(order[-2:] == ["section_content", "slider_steps"],
            "the panels follow the top fields: content, then advanced", json.dumps(order))
    t.check(page.evaluate("""() => { const r = document.querySelector("evcc-card-editor").shadowRoot;
      return r.querySelector(".form-look").querySelector('ha-form details[data-section="section_look"]') !== null
        && r.querySelector(".form-look").nextElementSibling === r.querySelector(".form-disabled"); }"""),
            "language and size come last, only the disabled entities follow", "")
    t.check(sec("look").locator('[data-name="language"]').count() == 1 and sec("look").locator('[data-name="size"]').count() == 1
            and sec("content").locator('[data-name="hide_settings"]').count() > 0,
            "language and size, and the display options, sit in their panels", "")
    t.check(fld('ha-form > [data-field="mode"]').count() == 1 and fld('ha-form > [data-field="loadpoint"]').count() == 1,
            "mode and loadpoint stay on top", "")
    t.check(re.search(r"\(1 \w+\)$", sec("content").locator("summary").inner_text()) and not sec("look").locator("summary").inner_text().endswith(")"),
            "a panel title counts the options set in it", f"{sec('content').locator('summary').inner_text()!r} / {sec('look').locator('summary').inner_text()!r}")
    for name in ("content", "look"):
        sec(name).locator("summary").first.click()

    # --- selects -----------------------------------------------------------------
    for sel, value in (("language", "en"), ("size", "large"),
                       ("charge_current_settings", "expanded")):
        before = count()
        fm(sel).select_option(value)
        t.check(last().get(sel) == value and count() == before + 1,
                f"{sel} writes config.{sel} in one event", json.dumps({k: last().get(k) for k in (sel,)}))
    for sel in ("language", "size"):
        fm(sel).select_option("__unset")
        t.check(sel not in last(), f"{sel} back to its default drops the key", json.dumps(last()))

    # --- checkbox groups ---------------------------------------------------------
    # The loadpoint list belongs to the priority mode, no_plan is a switch once
    # the card has its loadpoint (below).
    t.check(fld('ha-form [data-name="no_pv"]').count() == 0, "no_pv has no field, it stays a YAML option", "")
    t.check(fld('ha-form [data-name="no_plan"]').count() == 0, "no no_plan field before the card has its loadpoint", "")
    for field, a, b in (("hide_settings", "min_soc", "phases"),):
        cb(field, a).check()
        t.check(last().get(field, [])[-1:] == [a], f"{field}: checking {a} appends it", json.dumps(last().get(field)))
        cb(field, b).check()
        got = last().get(field, [])
        t.check(a in got and b in got, f"{field}: a second box adds to the list", json.dumps(got))
        cb(field, a).uncheck()
        t.check(a not in last().get(field, []) and b in last().get(field, []),
                f"{field}: unchecking removes only that entry", json.dumps(last().get(field)))
    cb("hide_settings", "phases").uncheck()
    cb("hide_settings", "priority").uncheck()
    t.check("hide_settings" not in last(), "emptying a checkbox group drops the key", json.dumps(last()))

    # --- one loadpoint per card ----------------------------------------------------
    # The loadpoint and plan modes pick one loadpoint, like the vehicle mode;
    # no_plan / no_pv become switches that write true.
    lp = fm("loadpoint")
    opts = lp.locator("option").evaluate_all("os => os.map(o => o.value)")
    t.check(opts == ["__unset", "openwb", "wp"] and fm("loadpoints").count() == 0,
            "the loadpoint mode offers one loadpoint", json.dumps(opts))
    t.check(lp.locator('option[value="__unset"]').inner_text() == "Ladepunkt wählen",
            "with several nothing is preselected, the first option asks to pick one", lp.locator('option[value="__unset"]').inner_text())
    t.check(fld(".deprecated").count() == 0, "no note about several loadpoints any more", "")
    lp.select_option("openwb")
    t.check(last().get("loadpoint") == "openwb" and "loadpoints" not in last(), "a pick writes config.loadpoint", json.dumps(last()))
    t.check(fm("disabled_loadpoints").count() == 0 and fld('ha-form input[type=checkbox][data-name="no_plan"]').count() == 1,
            "for one loadpoint: no disabled_loadpoints, no_plan is a single switch", "")
    t.check(fld('ha-form [data-name="no_pv"]').count() == 0, "no no_pv switch either", "")
    fm("no_plan").check()
    t.check(last().get("no_plan") is True, "the switch writes no_plan: true", json.dumps(last()))
    fm("no_plan").uncheck()
    t.check("no_plan" not in last(), "and off drops it again", json.dumps(last()))
    mount({"mode": "loadpoint", "no_plan": ["openwb"], "no_pv": ["wp"]})
    fm("loadpoint").select_option("wp")
    t.check(last().get("loadpoint") == "wp" and "no_plan" not in last() and last().get("no_pv") is True,
            "picking one turns the lists of names into its switches", json.dumps(last()))
    # The one loadpoint disabled in evcc: hide would empty the card, so the
    # choice how to treat it is offered again.
    wp_off = """(on) => { const h = window.__hass, id = "binary_sensor.evcc_wp_disabled_in_config";
      h.states = { ...h.states, [id]: { ...h.states[id], state: on ? "on" : "off" } }; }"""
    page.evaluate(wp_off, True)
    mount({"mode": "loadpoint", "loadpoint": "wp"})
    t.check(fm("disabled_loadpoints").count() == 1, "for one loadpoint disabled in evcc, disabled_loadpoints is offered", "")
    # Offered only where it changes the card: the loadpoint and compact modes
    # with the loadpoint they would draw disabled in evcc.
    offered = lambda: fm("disabled_loadpoints").count() == 1
    LP_MODES = ("loadpoint", "compact", "plan", "priority")
    OTHERS = ("site", "flow", "grid", "battery", "optimizer", "forecast", "vehicle", "stats", "repeatplan", "debug")
    got = {}
    for mode in LP_MODES:
        for lp in (None, "openwb", "wp"):
            mount({"mode": mode, **({"loadpoint": lp} if lp else {})})
            got[f"{mode} {lp}"] = offered()
    for mode in OTHERS:
        mount({"mode": mode}); got[mode] = offered()
    t.check([k for k, v in got.items() if v] == ["loadpoint wp", "compact wp"],
            "disabled_loadpoints is offered for a disabled loadpoint in the loadpoint and compact modes only", json.dumps(got))
    # Kept through modes that do not offer it.
    mount({"mode": "loadpoint", "loadpoint": "wp"})
    fld('ha-form details[data-section="section_content"]').evaluate("d => { d.open = true; }")
    fm("disabled_loadpoints").select_option("dim")
    for mode in ("plan", "compact"):
        fm("mode").select_option(mode); page.wait_for_timeout(200)
    t.check(last() == {"mode": "compact", "loadpoint": "wp", "disabled_loadpoints": "dim"} and fm("disabled_loadpoints").input_value() == "dim",
            "a value set stays through a mode that does not offer it", json.dumps(last()))
    fm("disabled_loadpoints").select_option("__unset")
    t.check("disabled_loadpoints" not in last(), "disabled_loadpoints back to its default drops the key", json.dumps(last()))
    page.evaluate(wp_off.replace("evcc_wp", "evcc_openwb"), True)
    got = {}
    for mode in LP_MODES:
        mount({"mode": mode}); got[mode] = offered()
    t.check(got == {"loadpoint": True, "compact": True, "plan": False, "priority": False},
            "with every loadpoint disabled and none picked it is offered as well", json.dumps(got))
    page.evaluate(wp_off.replace("evcc_wp", "evcc_openwb"), False)
    page.evaluate(wp_off, False)
    mount({"mode": "loadpoint", "loadpoints": "openwb"})
    t.check(fm("loadpoint").input_value() == "openwb" and count() == 0, "the shorthand of one shows as that loadpoint, not rewritten", fm("loadpoint").input_value())
    mount({"mode": "loadpoint", "loadpoint": "openwb"})
    fm("mode").select_option("compact")
    t.check(last().get("loadpoint") == "openwb" and "loadpoints" not in last(), "the compact mode keeps the one loadpoint", json.dumps(last()))
    fm("mode").select_option("priority")
    t.check(last().get("loadpoints") == ["openwb"] and "loadpoint" not in last(), "to the priority mode the loadpoint becomes a list of one", json.dumps(last()))
    fm("mode").select_option("plan")
    t.check(last().get("loadpoint") == "openwb" and "loadpoints" not in last(), "and back to one loadpoint per card", json.dumps(last()))
    mount({"mode": "priority", "loadpoints": ["openwb", "wp"]})
    fm("mode").select_option("compact")
    t.check("loadpoints" not in last() and "loadpoint" not in last(),
            "a list of several from the priority mode does not follow into a mode for one", json.dumps(last()))
    t.check(fm("loadpoint").input_value() == "__unset" and fm("loadpoints").count() == 0,
            "the compact mode then asks for its loadpoint", fm("loadpoint").input_value())
    fm("loadpoint").select_option("wp")
    t.check(last().get("loadpoint") == "wp" and "loadpoints" not in last(), "and a pick writes config.loadpoint", json.dumps(last()))
    mount({"mode": "priority"})
    cb("loadpoints", "openwb").check()
    t.check(last().get("loadpoints") == ["openwb"], "the priority mode keeps the list of loadpoints", json.dumps(last()))
    # A loadpoint from YAML stands for the list of one: shown checked, and the
    # first change writes the list without it ("not both").
    mount({"mode": "priority", "loadpoint": "wp"})
    t.check(cb("loadpoints", "wp").is_checked() and count() == 0,
            "a loadpoint from YAML shows checked in the priority list, without rewriting it", "")
    cb("loadpoints", "openwb").check()
    t.check(sorted(last().get("loadpoints") or []) == ["openwb", "wp"] and "loadpoint" not in last(),
            "a change writes the list and drops the loadpoint", json.dumps(last()))
    mount({"mode": "loadpoint", "loadpoint": "wp"})
    fm("mode").select_option("vehicle"); page.wait_for_timeout(300)
    t.check(last().get("mode") == "vehicle" and "loadpoint" not in last() and "loadpoints" not in last(),
            "a mode without a loadpoint field drops the loadpoint of the mode before", json.dumps(last()))
    mount({"mode": "loadpoint"})

    # --- mode switch re-renders the form -----------------------------------------
    # --- advanced: slider steps, folded away ---------------------------------------
    t.check(fld('ha-form details[data-section="slider_steps"]').count() == 1
            and fld('ha-form details[data-section="slider_steps"] [data-name^="slider_steps."]').count() == 4
            and fm("slider_steps.min_soc").count() == 0,
            "the advanced section holds a step field per number slider, none for the min SoC select", "")
    fld('ha-form details[data-section="slider_steps"] summary').click()
    before = count()
    fm("slider_steps.smart_cost_limit").fill("0")
    t.check(count() == before and fm("slider_steps.smart_cost_limit").input_value() == "0",
            "a 0 on the way to 0.01 writes nothing and stays in the field", f"{count() - before} events, {fm('slider_steps.smart_cost_limit').input_value()!r}")
    fm("slider_steps.smart_cost_limit").fill("0.01")
    t.check(last().get("slider_steps") == {"smart_cost_limit": 0.01}, "a step writes config.slider_steps.<slider>", json.dumps(last()))
    fm("slider_steps.limit_soc").fill("5")
    t.check(last().get("slider_steps") == {"smart_cost_limit": 0.01, "limit_soc": 5}, "a second step adds to the map", json.dumps(last()))
    for key in ("smart_cost_limit", "limit_soc"):
        fm(f"slider_steps.{key}").fill("")
    t.check("slider_steps" not in last(), "emptied, the steps drop the option", json.dumps(last()))
    mount({"mode": "loadpoint", "slider_steps": {"limit_soc": 5, "max_current": 2}})
    t.check(fm("slider_steps.limit_soc").input_value() == "5" and count() == 0, "a configured step shows in its field", fm("slider_steps.limit_soc").input_value())
    fld('ha-form details[data-section="slider_steps"] summary').click()
    fm("slider_steps.priority").fill("2")
    t.check(last().get("slider_steps") == {"max_current": 2, "limit_soc": 5, "priority": 2},
            "a key without a field in the editor stays in the map", json.dumps(last()))

    # --- mode switch re-renders the form -----------------------------------------
    fm("mode").select_option("site")
    page.wait_for_timeout(400)
    t.check(last().get("mode") == "site", "mode select writes config.mode", json.dumps(last().get("mode")))
    t.check(fm("site_details").count() == 1 and fm("charge_current_settings").count() == 0
            and fld('ha-form details[data-section="slider_steps"]').count() == 0,
            "the form re-renders with the fields of the new mode",
            f"site_details={fm('site_details').count()} charge_current={fm('charge_current_settings').count()}")
    sec("content").locator("summary").first.click()
    fm("site_details").select_option("collapsed")
    t.check(last().get("site_details") == "collapsed", "site_details writes config.site_details", json.dumps(last()))
    fm("stats_period").select_option("month")
    t.check(last().get("stats_period") == "month", "stats_period writes config.stats_period", json.dumps(last()))
    fm("stats_period").select_option("__unset")
    t.check("stats_period" not in last(), "stats_period back to its default drops the key", json.dumps(last()))
    cb("stats_exclude_loadpoints", "wp").check()
    t.check(last().get("stats_exclude_loadpoints") == ["wp"], "stats_exclude_loadpoints: checking a loadpoint writes it", json.dumps(last()))
    cb("stats_exclude_loadpoints", "wp").uncheck()
    t.check("stats_exclude_loadpoints" not in last(), "stats_exclude_loadpoints: emptied, the key goes", json.dumps(last()))

    # sections of the forecast: all checked while unset, everything checked writes nothing
    mount({"mode": "forecast"})
    sec("content").locator("summary").first.click()
    checked = page.evaluate("""() => [...document.querySelector("evcc-card-editor").shadowRoot.querySelectorAll('ha-form input[data-name="sections"]')]
      .map(x => [x.value, x.checked])""")
    t.check(checked == [["solar", True], ["price", True], ["co2", True]], "sections: unset, all three checked in drawing order", json.dumps(checked))
    cb("sections", "co2").uncheck()
    t.check(last().get("sections") == ["solar", "price"] and last().get("mode") == "forecast", "sections: unchecking CO₂ writes the rest", json.dumps(last()))
    cb("sections", "co2").check()
    t.check("sections" not in last(), "sections: all checked again, the key goes", json.dumps(last()))
    done(page)

    # --- stats_period: what the editor shows must be what the card does ----------
    # Unconfigured, the card follows the default of its mode; the editor says so
    # instead of preselecting an option. A legacy value keeps its own meaning and
    # is offered as such, rather than silently displaying a neighbouring one.
    t.group("editor - stats_period reflects the card")
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "stats"})
    STATS   = "document.querySelector('evcc-card-editor').shadowRoot.querySelector('ha-form [data-name=stats_period]')"
    sel_val = lambda: page.evaluate(f"{STATS}.value")
    opts    = lambda: page.evaluate(f"[...{STATS}.options].map(o => o.value)")
    loc_ed  = json.loads((ROOT / "dist/locales/en.json").read_text(encoding="utf-8"))
    for mode, default_key in (("stats", "statsPeriodMonth"), ("site", "editorStatsPeriodTotal")):
        mount({"mode": mode, "language": "en"})
        want = loc_ed["editorStatsPeriodDefault"].replace("{val}", loc_ed[default_key])
        got  = page.evaluate(f"""() => {{ const s = {STATS};
                                        return {{ value: s.value, label: s.options[s.selectedIndex].textContent.trim() }}; }}""")
        t.check(got["value"] == "__unset" and got["label"] == want,
                f"{mode}: unconfigured shows \"{want}\", not a preselected period", json.dumps(got))
        t.check(count() == 0, f"{mode}: showing the default emits nothing", f"{count()} events")
    for value, shown in (("30d", "month"), ("365d", "year"), ("thisYear", "year")):
        mount({"mode": "stats", "language": "en", "stats_period": value})
        t.check(sel_val() == shown and opts() == ["__unset", "month", "year", "total", "none"],
                f"older value {value} shows as {shown} in the editor", f"value {sel_val()} in {opts()}")
        t.check(count() == 0, f"older value {value} is not rewritten on open", json.dumps(page.evaluate("window.__cfg")))

    # One vehicle per repeatplan card, like the vehicle mode.
    fm("mode").select_option("repeatplan")
    page.wait_for_timeout(400)
    rv = lambda: fm("vehicle").locator("option").evaluate_all("os => os.map(o => o.value)")
    t.check(rv() == ["__unset", "ex30", "id7"] and fm("repeating_plan_vehicles").count() == 0,
            "repeatplan offers one vehicle out of those discovered", json.dumps(rv()))
    t.check(fm("vehicle").locator('option[value="__unset"]').inner_text() in ("Fahrzeug wählen", "Pick a vehicle"),
            "with several nothing is preselected, the first option asks to pick one", fm("vehicle").locator('option[value="__unset"]').inner_text())
    fm("vehicle").select_option("ex30")
    t.check(last().get("vehicle") == "ex30" and "repeating_plan_vehicles" not in last(), "a pick writes config.vehicle", json.dumps(last()))

    mount({"mode": "repeatplan", "repeating_plan_vehicles": "EX30"})
    t.check(fm("vehicle").input_value() == "ex30" and count() == 0,
            "a single name from before shows as that vehicle, without case and without rewriting it", fm("vehicle").input_value())
    mount({"mode": "plan", "repeating_plan_vehicles": ["id7"]})
    fm("mode").select_option("repeatplan")
    t.check(last().get("vehicle") == "id7" and "repeating_plan_vehicles" not in last(), "to the repeatplan mode a list of one becomes its vehicle", json.dumps(last()))
    mount({"mode": "repeatplan"})

    fm("mode").select_option("vehicle")
    page.wait_for_timeout(400)
    veh = fm("vehicle")
    t.check(veh.count() == 1 and fm("repeating_plan_vehicles").count() == 0
            and veh.locator("option").count() == 3,
            "the vehicle mode asks which vehicle the card is for, one option per discovered vehicle",
            f"{veh.count()} select, {veh.locator('option').count()} options")
    t.check(veh.input_value() == "__unset" and veh.locator("option").first.get_attribute("value") == "__unset",
            "with several vehicles nothing is preselected, the first option asks to pick one",
            veh.locator("option").first.inner_text())
    t.check(fld("select[data-vehicle-device]").count() == 0 and fld("[data-vehicle-map]").count() == 0
            and fld("input[data-vehicle-image]").count() == 0,
            "and the settings of a vehicle stay away until one is chosen", "")
    veh.select_option("id7")
    t.check(last().get("vehicle") == "id7" and last().get("mode") == "vehicle" and "vehicles" not in last(),
            "the choice writes config.vehicle", json.dumps(last()))
    t.check(fld("select[data-vehicle-device]").count() == 1 and fld("input[data-vehicle-image]").count() == 3,
            "now the device, the mapping and the three pictures belong to that vehicle", "")
    mount({"mode": "vehicle", "vehicles": "EX30"})
    t.check(fm("vehicle").input_value().lower() == "ex30" and count() == 0,
            "the list of one the mode started with is shown as that vehicle, without case and without rewriting it",
            fm("vehicle").input_value())
    fm("vehicle").select_option("__unset")
    t.check("vehicle" not in last() and "vehicles" not in last(), "back to automatic drops the old list as well", json.dumps(last()))
    # A list of two refused on a repeatplan card, moved to the vehicle mode:
    # the list must not stay beside the vehicle picked there ("not both").
    mount({"mode": "repeatplan", "repeating_plan_vehicles": ["ex30", "id7"]})
    fm("mode").select_option("vehicle"); page.wait_for_timeout(300)
    t.check(last().get("mode") == "vehicle" and "repeating_plan_vehicles" not in last(),
            "a mode other than repeatplan drops the vehicle list", json.dumps(last()))
    mount({"mode": "vehicle", "repeating_plan_vehicles": ["ex30", "id7"]})
    fm("vehicle").select_option("id7")
    t.check(last().get("vehicle") == "id7" and "repeating_plan_vehicles" not in last(),
            "a vehicle picked beside a leftover list drops the list", json.dumps(last()))
    # A list of several from before 0.10.0: the card refuses it, so the editor
    # selects none of them. The first name shown as picked could not be picked,
    # as choosing what a select already shows changes nothing.
    takes = lambda: page.evaluate("""(c) => { try { document.createElement("evcc-card").setConfig(c); return true; }
      catch (e) { return e.message; } }""", last())
    for mode, key, field, names in (("loadpoint", "loadpoints", "loadpoint", ["openwb", "wp"]), ("compact", "loadpoints", "loadpoint", ["openwb", "wp"]),
                                    ("plan", "loadpoints", "loadpoint", ["openwb", "wp"]),
                                    ("repeatplan", "repeating_plan_vehicles", "vehicle", ["ex30", "id7"])):
        for name in names:
            mount({"mode": mode, key: names})
            t.check(fm(field).input_value() == "__unset" and count() == 0,
                    f"{mode}: a list of several selects none and is not rewritten", f"{fm(field).input_value()}, {count()} events")
            fm(field).select_option(name); page.wait_for_timeout(200)
            t.check(last() == {"mode": mode, field: name} and takes() is True,
                    f"{mode}: {name} from the list is picked directly and the card takes it", f"{json.dumps(last())} {takes()}")
        mount({"mode": mode, key: names[:1]})
        t.check(fm(field).input_value() == names[0] and count() == 0,
                f"{mode}: a list of one still shows as that one, not rewritten", fm(field).input_value())
    # The device, the pictures and the mapping belong to the vehicle they were
    # set for. The repeatplan mode does not show them, but a vehicle picked there
    # must not take them along: back in the vehicle mode the card named ID7
    # would unlock the EX30.
    OWN = {"vehicle_device": "f1c0de00volvoex30fixture000000001", "vehicle_image": "/local/ex30.png",
           "vehicle_image_connected": "/local/ex30_p.png", "vehicle_image_charging": "/local/ex30_c.png",
           "vehicle_entities": {"lock": "lock.volvo_ex30_schloss"}}
    kept = lambda: {k: v for k, v in last().items() if k in OWN}
    for mode in ("repeatplan", "vehicle"):
        mount({"mode": mode, "vehicle": "ex30", "title": "Auto", "vehicle_actions": True, **OWN})
        fm("vehicle").select_option("id7"); page.wait_for_timeout(300)
        t.check(last() == {"mode": mode, "vehicle": "id7", "title": "Auto", "vehicle_actions": True},
                f"another vehicle in the {mode} mode drops what was set for the one before, and nothing else", json.dumps(last()))
    mount({"mode": "vehicle", "vehicle": "ex30", **OWN})
    fm("mode").select_option("repeatplan"); page.wait_for_timeout(300)
    there = kept()
    fm("title").fill("Pläne"); page.wait_for_timeout(300)
    titled = kept()
    fm("mode").select_option("vehicle"); page.wait_for_timeout(300)
    t.check(there == OWN and titled == OWN and kept() == OWN and last().get("vehicle") == "ex30",
            "the same vehicle keeps its settings through the repeatplan mode and back", json.dumps(last()))
    mount({"mode": "repeatplan", "vehicle": "ex30", "vehicle_actions": True, **OWN})
    fm("vehicle").select_option("id7"); page.wait_for_timeout(300)
    fm("mode").select_option("vehicle"); page.wait_for_timeout(300)
    locks = page.evaluate("""async (config) => {
      const c = document.createElement("evcc-card");
      c.setConfig(config); c.hass = window.__hass; document.body.appendChild(c);
      await new Promise(r => setTimeout(r, 900));
      const r = c.shadowRoot, out = { slug: r.querySelector(".vehicle-block")?.dataset.vehicle, ex30: r.innerHTML.includes("volvo_ex30") };
      c.remove(); return out; }""", last())
    t.check(locks == {"slug": "id7", "ex30": False}, "the card for the vehicle picked there offers nothing of the other car", json.dumps(locks))

    mount({"mode": "vehicle", "vehicle": "ex30", "vehicle_image_charging": "/local/ex30_c.png"})
    # Device and pictures sit in folded panels below the form, closed at first,
    # their titles counting what is set inside.
    panel = lambda key: fld(f'details[data-panel="{key}"]')
    t.check(panel("vehicle_device").count() == 1 and panel("vehicle_images").count() == 1
            and not panel("vehicle_device").evaluate("d => d.open") and not panel("vehicle_images").evaluate("d => d.open"),
            "device and pictures are folded panels, closed at first", "")
    t.check(re.search(r"\(1 \w+\)$", panel("vehicle_images").locator("summary").inner_text())
            and not panel("vehicle_device").locator("summary").inner_text().endswith(")"),
            "a panel title counts the pictures set in it",
            f"{panel('vehicle_images').locator('summary').inner_text()!r} / {panel('vehicle_device').locator('summary').inner_text()!r}")
    for key in ("vehicle_device", "vehicle_images"):
        panel(key).locator("summary").click()
    page.wait_for_timeout(100)
    fld('[data-vehicle-image-clear="vehicle_image_charging"]').click()
    t.check("vehicle_image_charging" not in last() and panel("vehicle_device").evaluate("d => d.open")
            and panel("vehicle_images").evaluate("d => d.open"),
            "an open panel stays open when a change renders the editor again", json.dumps(last()))
    dev = fld("select[data-vehicle-device]")
    auto = dev.locator("option").first.inner_text()
    t.check(dev.count() == 1 and "Volvo EX30" in auto and dev.input_value() == "",
            "one device select, the automatic option names the device it found", auto)
    dev.select_option("f1c0de00companionex30fixture00002")
    t.check(last().get("vehicle_device") == "f1c0de00companionex30fixture00002", "a picked device writes config.vehicle_device", json.dumps(last()))
    dev.select_option("none")
    t.check(last().get("vehicle_device") == "none", "no device writes \"none\"", json.dumps(last()))
    dev.select_option("")
    t.check("vehicle_device" not in last(), "back to automatic drops the key again", json.dumps(last()))
    t.check(fld("ha-selector").count() == 0, "without HA's selector element the text field stands alone", "")
    img = fld('input[data-vehicle-image="vehicle_image"]')
    img.fill("/local/ex30.png"); img.dispatch_event("change")
    t.check(last().get("vehicle_image") == "/local/ex30.png", "a picture path writes config.vehicle_image", json.dumps(last()))
    clear = fld('[data-vehicle-image-clear="vehicle_image"]')
    t.check(clear.is_visible(), "a set picture has a remove button", "")
    clear.click()
    t.check("vehicle_image" not in last() and img.input_value() == "" and not clear.is_visible(),
            "the remove button drops the picture, empties the field and hides itself", json.dumps(last()))
    img.fill("/local/ex30.png"); img.dispatch_event("change")
    t.check(clear.is_visible(), "a path written by hand brings the remove button back", "")
    img.focus(); img.fill("")
    t.check("vehicle_image" not in last() and not clear.is_visible()
            and page.evaluate("document.querySelector('evcc-card-editor').shadowRoot.activeElement?.id") == "vehicle-image",
            "emptying the field removes the picture at once, without leaving it", json.dumps(last()))
    img.fill("javascript:alert(1)"); img.dispatch_event("change")
    t.check("vehicle_image" not in last(), "a path the card would reject is not written", json.dumps(last()))
    # A typo must not cost the picture that was there: the config keeps it, the
    # text stays to be corrected, and a note says why it was not taken.
    IMAGES = ("vehicle_image", "vehicle_image_connected", "vehicle_image_charging")
    ifld = lambda key: fld(f'input[data-vehicle-image="{key}"]')
    note = lambda key: fld(f'#{key.replace("_", "-")}-invalid').inner_text()
    rerender = "document.querySelector('evcc-card-editor')._render()"
    for key in IMAGES:
        old = {"mode": "vehicle", "vehicle": "ex30", key: "/local/alt.png"}
        mount(old)
        fld('details[data-panel="vehicle_images"]').evaluate("d => { d.open = true; }")
        quiet = note(key) == "" and ifld(key).get_attribute("aria-invalid") is None
        for bad in ("local/neu.png", "http:/x/neu.png", "/local/neu auto.png", "javascript:alert(1)"):
            ifld(key).fill(bad); ifld(key).dispatch_event("change")
            t.check(quiet and count() == 0 and ifld(key).input_value() == bad and note(key).startswith("Nicht übernommen")
                    and ifld(key).get_attribute("aria-invalid") == "true",
                    f"{key}: {bad} is not taken, the picture stays, text and note show", f"{count()} events, {ifld(key).input_value()!r}, {note(key)!r}")
        page.evaluate(rerender)
        t.check(ifld(key).input_value() == "javascript:alert(1)" and note(key) != "" and count() == 0,
                f"{key}: text and note survive a re-render", ifld(key).input_value())
        ifld(key).fill("/local/neu.png"); ifld(key).dispatch_event("change")
        t.check(last() == {**old, key: "/local/neu.png"} and note(key) == "" and ifld(key).get_attribute("aria-invalid") is None,
                f"{key}: the corrected path is written and the note goes", json.dumps(last()))
        ifld(key).fill("local/x.png"); ifld(key).dispatch_event("change")
        ifld(key).fill("")
        t.check(key not in last() and note(key) == "", f"{key}: emptying the field removes picture and note", json.dumps(last()))
        page.evaluate(rerender)
        t.check(ifld(key).input_value() == "", f"{key}: and nothing of it comes back", ifld(key).input_value())
    for old in ({"vehicle_image": "/local/alt.png"}, {}):
        mount({"mode": "vehicle", "vehicle": "ex30", **old})
        ifld("vehicle_image").evaluate("i => { i.value = 'local/x.png'; i.dispatchEvent(new Event('change')); }")
        fm("vehicle").select_option("id7"); page.wait_for_timeout(200)
        t.check(last() == {"mode": "vehicle", "vehicle": "id7"} and ifld("vehicle_image").input_value() == "",
                "another vehicle does not take over the text that was refused", f"{json.dumps(last())} {ifld('vehicle_image').input_value()!r}")
    mount({"mode": "vehicle", "vehicle": "ex30", "vehicle_image": "/local/alt.png"})
    ifld("vehicle_image").evaluate("i => { i.value = 'local/x.png'; i.dispatchEvent(new Event('change')); }")
    page.evaluate("document.querySelector('evcc-card-editor').setConfig({ mode: 'vehicle', vehicle: 'ex30', vehicle_image: '/local/yaml.png' })")
    t.check(ifld("vehicle_image").input_value() == "/local/yaml.png", "a picture changed in the YAML replaces the refused text", ifld("vehicle_image").input_value())
    mount({"mode": "vehicle", "vehicle": "ex30"})
    fld('details[data-panel="vehicle_images"]').evaluate("d => { d.open = true; }")
    # Home Assistant's media selector, stood in for by an element that keeps what it is given.
    page.evaluate("""() => { if (!customElements.get("ha-selector")) customElements.define("ha-selector", class extends HTMLElement {}); }""")
    page.wait_for_timeout(300)
    pick = "document.querySelector('evcc-card-editor').shadowRoot.querySelector('[data-vehicle-media=\"vehicle_image\"] ha-selector')"
    t.check(page.evaluate(f"(() => {{ const p = {pick}; return !!p && JSON.stringify(p.selector) === JSON.stringify({{media: {{accept: ['image/*']}}}}) && !!p.hass && p.value === undefined; }})()"),
            "once it is defined the picture is picked with HA's media selector, narrowed to images", "")
    page.evaluate(f"{pick}.dispatchEvent(new CustomEvent('value-changed', {{ detail: {{ value: {{ media_content_id: 'media-source://media_source/local/ex30.png', media_content_type: 'image/png' }} }} }}))")
    t.check(last().get("vehicle_image") == "media-source://media_source/local/ex30.png", "a picked media item writes config.vehicle_image", json.dumps(last()))
    t.check(page.evaluate(f"{pick}.value && {pick}.value.media_content_id") == "media-source://media_source/local/ex30.png"
            and fld('input[data-vehicle-image="vehicle_image"]').input_value() == "media-source://media_source/local/ex30.png",
            "the pick shows in the selector and in the text field", "")
    page.evaluate(f"{pick}.dispatchEvent(new CustomEvent('value-changed', {{ detail: {{ value: undefined }} }}))")
    t.check("vehicle_image" not in last(), "clearing the selector drops the key again", json.dumps(last()))
    page.evaluate(f"{pick}.dispatchEvent(new CustomEvent('value-changed', {{ detail: {{ value: {{ media_content_id: 'media-source://media_source/local/ex30.png', media_content_type: 'image/png' }} }} }}))")
    fld('[data-vehicle-image-clear="vehicle_image"]').click()
    ifld("vehicle_image").fill("local/x.png"); ifld("vehicle_image").dispatch_event("change")
    page.evaluate(f"{pick}.dispatchEvent(new CustomEvent('value-changed', {{ detail: {{ value: {{ media_content_id: 'media-source://media_source/local/ex30.png', media_content_type: 'image/png' }} }} }}))")
    t.check(ifld("vehicle_image").input_value() == "media-source://media_source/local/ex30.png" and note("vehicle_image") == "",
            "a pick from the media replaces the refused text", ifld("vehicle_image").input_value())
    fld('[data-vehicle-image-clear="vehicle_image"]').click()
    t.check("vehicle_image" not in last() and page.evaluate(f"{pick}.value") is None,
            "the remove button also empties the media selector", json.dumps(last()))
    for key in ("vehicle_image_connected", "vehicle_image_charging"):
        field = fld(f'input[data-vehicle-image="{key}"]')
        field.fill("/local/ex30_lp.png"); field.dispatch_event("change")
        t.check(last().get(key) == "/local/ex30_lp.png" and "vehicle_image" not in last(), f"its own field writes config.{key}", json.dumps(last()))
        fld(f'[data-vehicle-image-clear="{key}"]').click()
        t.check(key not in last(), f"and its remove button drops {key} again", json.dumps(last()))
    cpick = "document.querySelector('evcc-card-editor').shadowRoot.querySelector('[data-vehicle-media=\"vehicle_image_charging\"] ha-selector')"
    page.evaluate(f"{cpick}.dispatchEvent(new CustomEvent('value-changed', {{ detail: {{ value: {{ media_content_id: 'media-source://media_source/local/ex30.png', media_content_type: 'image/png' }} }} }}))")
    t.check(last().get("vehicle_image_charging") == "media-source://media_source/local/ex30.png" and "vehicle_image" not in last(),
            "the charging picture has its own media selector", json.dumps(last()))
    fld('ha-form details[data-section="section_content"] summary').click()
    fm("vehicle_actions").check()
    t.check(last().get("vehicle_actions") is True, "the checkbox writes vehicle_actions: true", json.dumps(last()))
    fm("vehicle_actions").uncheck()
    t.check("vehicle_actions" not in last(), "unchecked, the key is dropped again", json.dumps(last()))
    done(page)


def contracts(browser, port, t):
    """Every writing control must call the right HA service with the right payload."""
    t.group("contracts - writing actions and their service calls")
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"})
    last = lambda: svc(page)[-1]
    exp  = lambda domain, service, data: {"domain": domain, "service": service, "data": data}
    # the plan services name the ha-evcc instance the card shows (config_entry_id),
    # so a plan never lands on another evcc when two instances are configured
    entry = json.loads((ROOT / "test/fixtures/entity_registry.json").read_text(encoding="utf-8"))[0]["config_entry_id"]

    # releasing a slider writes through the same path as the arrow keys
    def drag_to_end(sel):
        el  = page.locator(in_card(sel))
        box = el.bounding_box()
        el.click(position={"x": box["width"] - 1, "y": box["height"] / 2})
        page.wait_for_timeout(400)

    drag_to_end('input[data-entity="number.evcc_openwb_limit_soc"]')
    t.check(last() == exp("number", "set_value", {"entity_id": "number.evcc_openwb_limit_soc", "value": 100}),
            "slider released at the max → number.set_value 100", json.dumps(last()))
    el = page.locator(in_card('input[data-entity="number.evcc_openwb_solar_share"]'))
    el.click(position={"x": 1, "y": el.bounding_box()["height"] / 2}); page.wait_for_timeout(400)
    t.check(last() == exp("number", "set_value", {"entity_id": "number.evcc_openwb_solar_share", "value": 0}),
            "solar share released at the start → number.set_value 0 (ha-evcc writes 0 to evcc)", json.dumps(last()))
    drag_to_end('input[data-entity="select.evcc_openwb_min_current"]')
    t.check(last() == exp("select", "select_option", {"entity_id": "select.evcc_openwb_min_current", "option": "16"}),
            "select slider released at the max → select.select_option 16", json.dumps(last()))

    page.locator(in_card('button.mode-btn[data-value="now"]')).click(); page.wait_for_timeout(400)
    t.check(last() == exp("select", "select_option", {"entity_id": "select.evcc_openwb_mode", "option": "now"}),
            "mode button → select.select_option mode=now", json.dumps(last()))
    page.locator(in_card('button.phase-btn[data-value="3"]')).click(); page.wait_for_timeout(400)
    t.check(last() == exp("select", "select_option", {"entity_id": "select.evcc_openwb_phases_configured", "option": "3"}),
            "phase button → select.select_option phases_configured=3", json.dumps(last()))
    page.locator(in_card('.alwayscharge-row button.ac-btn[data-value="once"]')).click(); page.wait_for_timeout(400)
    t.check(last() == exp("select", "select_option", {"entity_id": "select.evcc_openwb_always_charge", "option": "once"}),
            "always charge button → select.select_option always_charge=once", json.dumps(last()))
    page.locator(in_card('button.smart-cost-clear-btn[data-entity="button.evcc_openwb_smart_cost_limit"]')).click()
    t.check(last() == exp("button", "press", {"entity_id": "button.evcc_openwb_smart_cost_limit"}),
            "clear limit → button.press smart_cost_limit", json.dumps(last()))
    page.locator(in_card('button.smart-cost-clear-btn[data-entity="button.evcc_openwb_smart_feed_in_priority_limit"]')).click()
    t.check(last() == exp("button", "press", {"entity_id": "button.evcc_openwb_smart_feed_in_priority_limit"}),
            "clear feed-in limit → button.press", json.dumps(last()))
    # An unset limit reads "unknown": "none" next to the slider, and a clear
    # shows it at once, before HA reports the state.
    val_of = lambda pg, ent: pg.evaluate(f"() => window.__card.shadowRoot.querySelector('input[data-entity=\"{ent}\"]')?.nextElementSibling?.textContent.trim()")
    t.check(val_of(page, "number.evcc_openwb_smart_cost_limit") == "keine" and val_of(page, "number.evcc_openwb_smart_feed_in_priority_limit") == "keine",
            "cleared, both limits read keine at once", f"{val_of(page, 'number.evcc_openwb_smart_cost_limit')!r} {val_of(page, 'number.evcc_openwb_smart_feed_in_priority_limit')!r}")
    page2 = new_page(browser, 480, 1800)
    open_card(page2, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"},
              set={"number.evcc_openwb_smart_cost_limit": "unknown", "number.evcc_openwb_smart_feed_in_priority_limit": "unknown"})
    t.check(val_of(page2, "number.evcc_openwb_smart_cost_limit") == "keine" and val_of(page2, "number.evcc_openwb_smart_feed_in_priority_limit") == "keine",
            "an unset limit reads keine, not 0,0 ct", f"{val_of(page2, 'number.evcc_openwb_smart_cost_limit')!r}")
    # Unavailable (evcc not reached) says nothing about the limit: a dash, not keine.
    page2.evaluate("""() => { const st = { ...window.__hass.states };
        for (const id of ['number.evcc_openwb_smart_cost_limit', 'number.evcc_openwb_smart_feed_in_priority_limit']) st[id] = { ...st[id], state: 'unavailable' };
        window.__hass.states = st; window.__card.hass = { ...window.__hass, states: st }; }""")
    page2.wait_for_timeout(500)
    t.check(val_of(page2, "number.evcc_openwb_smart_cost_limit") == "–" and val_of(page2, "number.evcc_openwb_smart_feed_in_priority_limit") == "–",
            "an unavailable limit reads a dash, not keine", f"{val_of(page2, 'number.evcc_openwb_smart_cost_limit')!r} {val_of(page2, 'number.evcc_openwb_smart_feed_in_priority_limit')!r}")
    done(page2)
    # page2 was a tab of the same context: page is back in front, or Chromium
    # throttles its animation frames and a click never finds the element stable.
    page.bring_to_front()
    page.locator(in_card('button.toggle[data-entity="switch.evcc_openwb_plan_strategy_continuous"]')).click(); page.wait_for_timeout(400)
    t.check(last() == exp("switch", "turn_on", {"entity_id": "switch.evcc_openwb_plan_strategy_continuous"}),
            "continuous charging (off) → switch.turn_on", json.dumps(last()))
    page.locator(in_card("select.plan-precondition-select")).select_option("1800"); page.wait_for_timeout(400)
    t.check(last() == exp("select", "select_option", {"entity_id": "select.evcc_openwb_plan_strategy_precondition", "option": "1800"}),
            "preconditioning → select.select_option 1800", json.dumps(last()))
    page.locator(in_card("select.vehicle-select")).select_option("db:38"); page.wait_for_timeout(400)
    t.check(last() == exp("select", "select_option", {"entity_id": "select.evcc_openwb_vehicle_name", "option": "db:38"}),
            "vehicle select → select.select_option vehicle_name=db:38", json.dumps(last()))
    page.locator(in_card("select.vehicle-select")).select_option("null"); page.wait_for_timeout(400)
    t.check(last() == exp("select", "select_option", {"entity_id": "select.evcc_openwb_vehicle_name", "option": "null"}),
            "vehicle select: guest vehicle → select.select_option vehicle_name=null", json.dumps(last()))
    page.locator(in_card("select.vehicle-select")).select_option("db:18"); page.wait_for_timeout(400)

    # plan save: vehicle db:18, soc via panel, time via the datetime-local input
    page.locator(in_card("button.plan-soc-val")).click()
    page.locator(in_card(".slider-edit-input")).fill("80"); page.locator(in_card("[data-edit-ok]")).click()
    page.locator(in_card("input.plan-time-input")).fill("2026-09-19T07:00"); page.wait_for_timeout(300)
    page.locator(in_card("button.plan-btn.save")).click(); page.wait_for_timeout(400)
    t.check(last() == exp("evcc_intg", "set_vehicle_plan", {"vehicle": "db:18", "soc": 80, "startdate": "2026-09-19 07:00:00", "config_entry_id": entry}),
            "set plan → evcc_intg.set_vehicle_plan {vehicle, soc, startdate}", json.dumps(last()))
    # The badge a save sets holds while HA still reports no plan, through the
    # renders in between, and at most 90 s; HA's own report ends it.
    badge_text = lambda: page.locator(in_card(".plan-badge")).inner_text().strip()
    held = lambda: page.evaluate("window.__card._planState.openwb.badge")
    push_states(page)
    t.check(badge_text() == "Geplant", "after a save the badge says Geplant until HA reports", badge_text())
    page.evaluate("window.__card._planState.openwb.badge.ts -= 91000")
    push_states(page)
    t.check(badge_text() == "Kein Plan" and held() is None, "90 s on, HA's report names the badge again", f"{badge_text()} {held()}")
    push_states(page, {"sensor.evcc_openwb_effective_plan_time": "2030-01-04T07:00:00+01:00",
                       "sensor.evcc_openwb_vehicle_plans_time": "2030-01-04T07:00:00+01:00"})
    t.check(badge_text() == "Geplant" and held() is None, "a plan reported by HA reads Geplant", f"{badge_text()} {held()}")
    # Saving a plan HA already reports holds no badge of its own: a plan that
    # starts to charge reads so at once.
    page.locator(in_card("button.plan-btn.save")).click(); page.wait_for_timeout(400)
    t.check(held() is None and badge_text() == "Geplant", "saved again, the badge stays HA's", f"{badge_text()} {held()}")
    push_states(page, {"binary_sensor.evcc_openwb_plan_active": "on"})
    t.check(badge_text() == "Lädt nach Plan", "saved again and the plan starts: Lädt nach Plan", badge_text())
    # A delete holds Kein Plan while HA still reports the plan, and lets go
    # when HA reports the change.
    page.locator(in_card("button.plan-btn.delete")).click(); page.wait_for_timeout(400)
    push_states(page)
    t.check(badge_text() == "Kein Plan", "after a delete the badge says Kein Plan until HA reports", badge_text())
    push_states(page, {"binary_sensor.evcc_openwb_plan_active": "off", "sensor.evcc_openwb_effective_plan_time": "unknown",
                       "sensor.evcc_openwb_vehicle_plans_time": "unknown"})
    t.check(badge_text() == "Kein Plan" and held() is None, "HA reports the delete: the badge is HA's again", f"{badge_text()} {held()}")
    done(page)

    # The 90 s end needs no render from HA: a card whose entities stand still
    # drops the badge on its own. A badge saved later keeps its own time, and
    # a card taken off the page meanwhile shows HA's report when it is back.
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"})
    page.evaluate("window.__card._planBadgeMs = 600")
    page.locator(in_card("select.vehicle-select")).select_option("db:18"); page.wait_for_timeout(400)
    page.locator(in_card("input.plan-time-input")).fill("2026-09-19T07:00"); page.wait_for_timeout(300)
    page.locator(in_card("button.plan-btn.save")).click(); page.wait_for_timeout(100)
    t.check(badge_text() == "Geplant", "a save holds Geplant", badge_text())
    page.wait_for_timeout(800)
    t.check(badge_text() == "Kein Plan" and held() is None, "the hold ends after its time on a card nothing renders", f"{badge_text()} {held()}")
    page.locator(in_card("button.plan-btn.save")).click(); page.wait_for_timeout(350)
    page.locator(in_card("button.plan-btn.save")).click(); page.wait_for_timeout(400)
    t.check(badge_text() == "Geplant", "the timer of an earlier save leaves a later badge alone", badge_text())
    page.wait_for_timeout(400)
    t.check(badge_text() == "Kein Plan", "the later badge ends on its own time", badge_text())
    page.locator(in_card("button.plan-btn.save")).click(); page.wait_for_timeout(100)
    page.evaluate("() => { const c = window.__card; window.__host = c.parentNode; window.__host.removeChild(c); }")
    page.wait_for_timeout(800)
    page.evaluate("() => window.__host.appendChild(window.__card)"); page.wait_for_timeout(400)
    t.check(badge_text() == "Kein Plan" and held() is None, "the hold ended while the card was detached: mounted again, it reads Kein Plan", f"{badge_text()} {held()}")
    done(page)

    # The browser in New York, HA in Berlin (the mock's time_zone): ha-evcc reads
    # startdate on HA's clock, so 07:00 picked in New York goes out as 13:00.
    ctx = browser.new_context(viewport={"width": 480, "height": 1600}, timezone_id="America/New_York", locale=LOCALE)
    page = ctx.new_page()
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"})
    page.locator(in_card("select.vehicle-select")).select_option("db:18"); page.wait_for_timeout(400)
    page.locator(in_card("input.plan-time-input")).fill("2030-01-04T07:00"); page.wait_for_timeout(300)
    page.locator(in_card("button.plan-btn.save")).click(); page.wait_for_timeout(400)
    sent = last()
    t.check(sent.get("service") == "set_vehicle_plan" and sent["data"].get("startdate") == "2030-01-04 13:00:00",
            "browser and HA in different time zones: startdate on HA's clock (07:00 New York → 13:00 Berlin)", json.dumps(sent))
    ctx.close()

    # evcc offers plan targets from 5 to 100 % (PlanStaticSettings.vue): a plan
    # of 10 % from evcc stands at 10, and 10 can be set.
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]},
              set={"sensor.evcc_openwb_effective_plan_soc": "10", "sensor.evcc_openwb_effective_plan_time": "2026-09-19T07:00:00+02:00"})
    t.check(page.locator(in_card("input.plan-soc-range")).input_value() == "10", "a plan of 10 % stands at 10 on the slider",
            page.locator(in_card("input.plan-soc-range")).input_value())
    page.locator(in_card("button.plan-soc-val")).click()
    page.locator(in_card(".slider-edit-input")).fill("10"); page.locator(in_card("[data-edit-ok]")).click()
    page.locator(in_card("button.plan-btn.save")).click(); page.wait_for_timeout(400)
    t.check(last().get("service") == "set_vehicle_plan" and last()["data"].get("soc") == 10,
            "a plan target of 10 % goes out as 10", json.dumps(last()))
    done(page)

    # evcc refuses a plan in the past and ha-evcc says so only in a response the
    # card does not read: the plan cannot be set then, like in evcc. The clock
    # of the page stands at 2026-09-18 13:00.
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"})
    n = len(svc(page))
    save = page.locator(in_card("button.plan-btn.save"))
    page.locator(in_card("input.plan-time-input")).fill("2026-09-18T12:00"); page.wait_for_timeout(300)
    t.check(save.is_disabled() and page.locator(in_card(".plan-past")).count() == 1,
            "a target time in the past locks the plan button and says why", page.locator(in_card(".plan-block")).inner_text()[:200])
    page.locator(in_card("input.plan-time-input")).fill("2026-09-18T14:00"); page.wait_for_timeout(300)
    t.check(not save.is_disabled() and page.locator(in_card(".plan-past")).count() == 0,
            "a time ahead of now unlocks it again", "")
    settle(page)   # the preview of the new time still renders, and would lock the button before the click
    page.clock.set_fixed_time("2026-09-18T15:00:00+02:00")
    save.click(); page.wait_for_timeout(400)
    t.check(len(svc(page)) == n and page.locator(in_card(".plan-past")).count() == 1,
            "a time that passed while the card showed it: the click sends nothing and the note appears",
            json.dumps(svc(page)[n:]))
    done(page)

    # The time the card fills in (tomorrow 07:00) passes on a card left open
    # overnight: the next render fills it anew instead of locking the button.
    # A time typed stays, with the note.
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"})
    save = page.locator(in_card("button.plan-btn.save"))
    tin = page.locator(in_card("input.plan-time-input"))
    first = tin.input_value()
    page.clock.set_fixed_time("2026-09-19T08:00:00+02:00")
    push_states(page)
    t.check(first == "2026-09-19T07:00" and tin.input_value() == "2026-09-20T07:00" and not save.is_disabled()
            and page.locator(in_card(".plan-past")).count() == 0,
            "a filled-in time that passed is filled anew: tomorrow 07:00, the button free", f"{first} -> {tin.input_value()}")
    tin.fill("2026-09-19T09:00"); page.wait_for_timeout(300)
    page.clock.set_fixed_time("2026-09-19T10:00:00+02:00")
    push_states(page)
    t.check(tin.input_value() == "2026-09-19T09:00" and save.is_disabled() and page.locator(in_card(".plan-past")).count() == 1,
            "a typed time that passed stays, with the note and the button locked", tin.input_value())
    done(page)

    # plan delete needs a plan of the vehicle's own → state override
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "plan", "loadpoints": ["openwb"]}, set={"binary_sensor.evcc_openwb_plan_active": "on",
              "sensor.evcc_openwb_vehicle_plans_time": "2026-09-19T07:00:00+02:00"})
    t.check(page.locator(in_card("button.plan-btn.delete")).count() == 1, "delete button shown while a plan is active")
    page.locator(in_card("button.plan-btn.delete")).click(); page.wait_for_timeout(300)
    t.check(last() == exp("evcc_intg", "del_vehicle_plan", {"vehicle": "db:18", "config_entry_id": entry}), "delete plan → evcc_intg.del_vehicle_plan", json.dumps(last()))
    done(page)

    # A guest vehicle (vehicle select on "null") has no plan of its own: evcc plans
    # it on the loadpoint with an energy target in kWh. ha-evcc's set_plan() only
    # takes integers for the loadpoint index and the energy and drops anything
    # else without an error, so the payload has to be exactly this.
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "plan", "loadpoints": ["openwb"]}, set={"select.evcc_openwb_vehicle_name": "null"})
    rng = page.evaluate("""(() => { const r = window.__card.shadowRoot.querySelector('input.plan-soc-range');
        return r ? [r.dataset.kind, r.min, r.max, r.step].join(' ') : null; })()""")
    t.check(rng == "energy 1 100 1", "guest vehicle: the plan target is in kWh, 1 to 100 in steps of 1", repr(rng))
    page.locator(in_card("button.plan-soc-val")).click()
    page.locator(in_card(".slider-edit-input")).fill("25"); page.locator(in_card("[data-edit-ok]")).click()
    page.locator(in_card("input.plan-time-input")).fill("2026-09-19T07:00"); page.wait_for_timeout(300)
    label = page.locator(in_card("button.plan-soc-val")).inner_text().strip()
    page.wait_for_timeout(800)   # 500 ms preview debounce
    previews = [c for c in page.evaluate("window.__hass.wsCalls") if c["type"] == "evcc_intg/plan_preview"]
    t.check(bool(previews) and previews[-1]["kind"] == "energy" and str(previews[-1]["value"]) == "25",
            "guest vehicle: the plan preview asks for kind energy with the kWh target", json.dumps(previews[-1:]))
    page.locator(in_card("button.plan-btn.save")).click(); page.wait_for_timeout(400)
    badge = page.locator(in_card(".plan-badge.planned")).count()
    t.check(last() == exp("evcc_intg", "set_loadpoint_plan", {"loadpoint": 1, "energy": 25, "startdate": "2026-09-19 07:00:00", "config_entry_id": entry})
            and label == "25 kWh" and badge == 1,
            "guest vehicle: set plan → evcc_intg.set_loadpoint_plan {loadpoint, energy, startdate}",
            f"{json.dumps(last())} label={label!r} badge={badge}")
    done(page)

    # A vehicle that reports no SoC (evcc feature "Offline") is planned in kWh as
    # well, up to its capacity, and its plan lives on the loadpoint too.
    offline = {"select.evcc_openwb_vehicle_name": {"vehicle": {"capacity": 69, "evccName": "db:18", "id": "ex30", "name": "EX30",
               "originObject": {"capacity": 69, "features": ["Offline"], "title": "EX30"}}}}
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "plan", "loadpoints": ["openwb"]}, attrs=offline,
              set={"sensor.evcc_openwb_vehicle_soc": "0", "binary_sensor.evcc_openwb_plan_active": "on"})
    rng = page.evaluate("""(() => { const r = window.__card.shadowRoot.querySelector('input.plan-soc-range');
        return r ? [r.dataset.kind, r.max].join(' ') : null; })()""")
    t.check(rng == "energy 69", "vehicle without SoC: the plan target is in kWh up to its capacity", repr(rng))
    page.locator(in_card("input.plan-time-input")).fill("2026-09-19T07:00"); page.wait_for_timeout(300)
    page.locator(in_card("button.plan-btn.save")).click(); page.wait_for_timeout(400)
    t.check(last()["service"] == "set_loadpoint_plan" and last()["data"]["loadpoint"] == 1,
            "vehicle without SoC: set plan → evcc_intg.set_loadpoint_plan", json.dumps(last()))
    page.locator(in_card("button.plan-btn.delete")).click(); page.wait_for_timeout(300)
    t.check(last() == exp("evcc_intg", "del_loadpoint_plan", {"loadpoint": 1, "config_entry_id": entry}),
            "vehicle without SoC: delete plan → evcc_intg.del_loadpoint_plan", json.dumps(last()))
    done(page)

    # ha-evcc's "null" is no vehicle assigned: with a car plugged in that is evcc's
    # guest vehicle, named so in the header and picked in the vehicle select;
    # unplugged it reads "no vehicle" and the header carries no name.
    picked = lambda page: page.evaluate("""(() => { const s = window.__card.shadowRoot.querySelector('select.vehicle-select, select.plan-vehicle-select');
        return s ? s.value + '=' + s.selectedOptions[0].textContent.trim() : null; })()""")
    name = lambda page: page.evaluate("""(() => { const r = window.__card.shadowRoot, s = r.querySelector('select.vehicle-select');
        if (s) return s.selectedOptions[0]?.textContent.trim() ?? null;
        const n = r.querySelector('.vehicle-name'); return n ? n.textContent.trim() : null; })()""")
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]},
              set={"select.evcc_openwb_vehicle_name": "null", "sensor.evcc_openwb_vehicle_soc": "0"})
    t.check(name(page) == "Gastfahrzeug" and picked(page) == "null=Gastfahrzeug",
            "guest vehicle: header and vehicle select read Gastfahrzeug", f"{name(page)!r} {picked(page)!r}")
    # Without a SoC evcc shows the energy charged and an energy limit (Vehicles/
    # Soc.vue, LimitEnergySelect): no SoC, no SoC markers, no SoC sliders.
    head = page.evaluate("""(() => { const r = window.__card.shadowRoot;
        return { row: r.querySelector('.soc-label-row')?.textContent.replace(/\\s+/g, ' ').trim(),
                 socMarkers: r.querySelectorAll('.soc-min-marker').length,
                 energyBar: r.querySelectorAll('.energy-track').length,
                 sliders: [...r.querySelectorAll('.sliders .slider-row')].map(x => x.querySelector('label').textContent.trim()
                          + '=' + x.querySelector('.slider-val').textContent.trim()) }; })()""")
    t.check("%" not in head["row"] and "Geladen 2.8 kWh" in head["row"] and head["socMarkers"] == 0 and head["energyBar"] == 1
            and head["sliders"] == ["Ladelimit=keins"],
            "guest vehicle: energy charged instead of a SoC, the energy limit instead of the SoC sliders", json.dumps(head))
    page.screenshot(path=str(OUT / "guest-vehicle.png"))
    done(page)
    # a SoC above zero (a charger that reads it) keeps the SoC view, as in evcc
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]}, set={"select.evcc_openwb_vehicle_name": "null"})
    row = page.evaluate("window.__card.shadowRoot.querySelector('.soc-label-row')?.textContent.replace(/\\s+/g, ' ').trim()")
    t.check("56 %" in (row or "") and page.locator(in_card(".energy-track")).count() == 0,
            "guest vehicle with a SoC from the charger: the SoC view stays", repr(row))
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "plan", "loadpoints": ["openwb"]},
              set={"select.evcc_openwb_vehicle_name": "null", "binary_sensor.evcc_openwb_connected": "off"})
    t.check(picked(page) == "null=Kein Fahrzeug", "no car plugged in: the vehicle select reads Kein Fahrzeug", repr(picked(page)))
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]},
              set={"select.evcc_openwb_vehicle_name": "null", "binary_sensor.evcc_openwb_connected": "off"})
    t.check(name(page) == "Kein Fahrzeug", "no car plugged in: the header offers the vehicles, Kein Fahrzeug picked (#221)", repr(name(page)))
    done(page)

    # #221: the vehicle is picked where it is named, as in evcc, also without
    # the plan block. Loadpoint and compact have no second select in the plan
    # block, the plan mode keeps its own; a heating loadpoint and a loadpoint
    # without any vehicle in evcc show the name as before.
    t.group("contracts - vehicle select in the header (#221)")
    opts = lambda page: page.evaluate("""(() => { const s = window.__card.shadowRoot.querySelector('select.vehicle-select');
        return s ? [...s.options].map(o => o.value + '=' + o.textContent.trim()) : null; })()""")
    for mode in ("loadpoint", "compact"):
        page = new_page(browser, 480, 1800)
        errors = open_card(page, port, config={"mode": mode, "loadpoint": "openwb", "no_plan": True})
        got = opts(page)
        t.check(not errors and got and len(got) == 3 and got[0] == "null=Gastfahrzeug" and got[1].startswith("db:18=")
                and page.locator(in_card(".plan-block")).count() == 0,
                f"{mode} with no_plan: the vehicle select sits in the header", json.dumps(got))
        page.locator(in_card("select.vehicle-select")).select_option("db:38"); page.wait_for_timeout(400)
        t.check(last() == exp("select", "select_option", {"entity_id": "select.evcc_openwb_vehicle_name", "option": "db:38"}),
                f"{mode}: a pick assigns the vehicle in evcc", json.dumps(last()))
        # The state is the new vehicle at once, the attributes still the old
        # one's: the header must not put the old name on the new vehicle.
        picked_name = page.locator(in_card(".vehicle-pick-name")).inner_text().strip()
        t.check(picked_name != "EX30", f"{mode}: right after the pick the old vehicle's name is not shown", picked_name)
        if mode == "compact":
            tabs = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('button.compact-tab')].map(b => b.dataset.tab)")
            t.check(tabs == ["0", "1", "3"], "compact with no_plan: no empty plan tab", json.dumps(tabs))
            # The tab after the missing one is marked by its number, not its place.
            page.locator(in_card('button.compact-tab[data-tab="3"]')).click(); page.wait_for_timeout(100)
            got = page.evaluate("""(() => { const r = window.__card.shadowRoot;
                return { active: [...r.querySelectorAll('button.compact-tab.active')].map(b => b.dataset.tab),
                         shown: [...r.querySelectorAll('.compact-panel')].map((p, i) => p.hidden ? null : i).filter(i => i !== null) }; })()""")
            t.check(got == {"active": ["3"], "shown": [3]}, "compact with no_plan: the session tab is marked and shown", json.dumps(got))
        done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb"})
    t.check(page.locator(in_card(".plan-block")).count() == 1 and page.locator(in_card("select.plan-vehicle-select")).count() == 0
            and page.locator(in_card("select.vehicle-select")).count() == 1,
            "loadpoint with the plan block: one vehicle select, in the header", "")
    done(page)
    # A vehicle picked in the card is a value HA has not reported yet: the
    # vehicle's attributes, the plan sensors and evcc's preview still belong to
    # the vehicle before. The plan block keeps what it shows, locked, and asks
    # for no preview; HA's answer fills it once with the new vehicle's targets
    # and one preview goes out for them. HA answers here only when the test
    # says so (window.__answer), with the attributes ha-evcc sends along.
    PICK_JS = """() => { const c = window.__card;
      window.__hass.callService = (d, s, data) => { window.__hass.serviceCalls.push({ domain: d, service: s, data }); return Promise.resolve(); };
      c._hass = { ...c._hass, callService: window.__hass.callService };
      window.__answer = (vid, veh) => { const st = { ...window.__hass.states }, id = 'select.evcc_openwb_vehicle_name';
        st[id] = { ...st[id], state: vid, attributes: { ...st[id].attributes, vehicle: veh } };
        window.__hass.states = st; c.hass = { ...window.__hass, states: st }; c._lastRenderKey = null; c._render(); };
      window.__pick = (sel, v) => { const r = c.shadowRoot, s = r.querySelector(sel);
        s.value = v; s.dispatchEvent(new Event('change', { bubbles: true }));
        const st = c._planState.openwb, q = x => r.querySelector(x);
        return { vehicle: st.vehicle, dirty: st.dirty, soc: st.soc, time: st.time, kind: st.kind,
                 shown: s.value, input: q('input.plan-soc-range')?.value ?? null,
                 locked: ['input.plan-time-input', 'input.plan-soc-range', 'button.plan-soc-val', 'button.plan-btn.save',
                          'select.plan-precondition-select', 'button.toggle[data-entity$="plan_strategy_continuous"]']
                         .every(x => q(x)?.disabled === true),
                 picker: q('select.plan-vehicle-select')?.disabled ?? null,
                 loading: !!q('.plan-preview-loading') }; }; }"""
    VEH_B = {"capacity": 50, "evccName": "db:38", "id": "b", "limitSoc": 70, "name": "Zoe", "originObject": {"capacity": 50, "limitSoc": 70}}
    VEH_A = {"capacity": 69, "evccName": "db:18", "id": "ex30", "limitSoc": 90, "name": "EX30", "originObject": {"capacity": 69, "limitSoc": 90}}
    plan_now = lambda page: page.evaluate("""(() => { const c = window.__card, r = c.shadowRoot, st = c._planState.openwb;
        return { vehicle: st.vehicle, dirty: st.dirty, soc: st.soc, time: st.time, input: r.querySelector('input.plan-soc-range')?.value ?? null,
                 label: r.querySelector('button.plan-soc-val')?.textContent.trim() ?? null,
                 locked: !!r.querySelector('input.plan-time-input')?.disabled || !!r.querySelector('button.plan-btn.save')?.disabled,
                 shown: (r.querySelector('select.vehicle-select') || r.querySelector('select.plan-vehicle-select'))?.value }; })()""")
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb"})
    page.evaluate(PICK_JS)
    previews = lambda: [c for c in page.evaluate("window.__hass.wsCalls") if c["type"] == "evcc_intg/plan_preview"]
    page.locator(in_card("button.plan-soc-val")).click()
    page.locator(in_card(".slider-edit-input")).fill("55"); page.locator(in_card("[data-edit-ok]")).click()
    page.wait_for_timeout(900)
    n0 = len(previews())
    got = page.evaluate("window.__pick('select.vehicle-select', 'db:38')")
    t.check(got["shown"] == "db:38" and got["vehicle"] == "db:18" and got["dirty"] is True and got["soc"] == 55 and got["input"] == "55"
            and got["locked"] and got["loading"],
            "a vehicle picked in the header, HA not answered yet: the block keeps its values, locked, the preview waits", json.dumps(got))
    page.wait_for_timeout(900)
    t.check(len(previews()) == n0, "… and asks evcc for no preview meanwhile", json.dumps(previews()[n0:])[:300])
    page.evaluate("([v, b]) => window.__answer(v, b)", ["db:38", VEH_B])
    got = plan_now(page)
    t.check(got["vehicle"] == "db:38" and got["dirty"] is False and got["soc"] == 70 and got["input"] == "70" and not got["locked"],
            "HA reports the vehicle: the block fills with its targets (its limit 70 %) and is free again", json.dumps(got))
    page.wait_for_timeout(900)
    push_states(page); page.wait_for_timeout(700)
    new = previews()[n0:]
    t.check(len(new) == 1 and str(new[0].get("value")) == "70" and plan_now(page)["soc"] == 70,
            "… one preview goes out for them, no second fill after", json.dumps(new)[:300])
    # The same by keyboard on the slider, and back to a vehicle whose target
    # equals what the slider showed before the key: the slider follows the
    # target the card sets, it does not keep the value typed.
    page.locator(in_card("input.plan-soc-range")).focus(); page.keyboard.press("ArrowLeft"); page.wait_for_timeout(100)
    typed = page.evaluate("window.__card._planState.openwb.soc")
    page.evaluate("window.__pick('select.vehicle-select', 'db:18')")
    page.evaluate("([v, b]) => window.__answer(v, b)", ["db:18", {**VEH_A, "limitSoc": 70}])
    got2 = plan_now(page)
    t.check(typed == 65 and got2["soc"] == 70 and got2["input"] == "70" and got2["label"] == "70 %",
            "a key on the plan slider, then another vehicle with the target shown before: the slider shows that target",
            json.dumps({"typed": typed, **got2}))
    done(page)

    # No answer from HA (the note expires) or a call that fails: the select is
    # back on the vehicle before, the block free again with what it showed.
    for case, js in (("no answer", "() => { window.__card._expectMs = 400; }"),
                     ("a failed call", "() => { window.__card._hass.callService = () => Promise.reject(new Error('mock: refused')); }")):
        page = new_page(browser, 480, 1800)
        open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb"})
        page.evaluate(PICK_JS); page.evaluate(js)
        page.locator(in_card("button.plan-soc-val")).click()
        page.locator(in_card(".slider-edit-input")).fill("55"); page.locator(in_card("[data-edit-ok]")).click()
        page.wait_for_timeout(900)
        n0 = len(previews())
        page.evaluate("window.__pick('select.vehicle-select', 'db:38')")
        page.wait_for_timeout(900)
        got = plan_now(page)
        t.check(got["shown"] == "db:18" and got["vehicle"] == "db:18" and got["soc"] == 55 and got["dirty"] is True and not got["locked"]
                and len(previews()) == n0,
                f"a pick with {case}: the select is back, the block free with the values typed", json.dumps(got))
        done(page)

    # The plan select of the plan mode renders the pick at once (it did not)
    # and waits for HA the same way.
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"})
    page.evaluate(PICK_JS)
    got = page.evaluate("window.__pick('select.plan-vehicle-select', 'db:38')")
    t.check(got["shown"] == "db:38" and got["vehicle"] == "db:18" and got["soc"] == 90 and got["locked"] and got["picker"] is False and got["loading"],
            "plan mode: a vehicle picked in its select shows at once, the block locked until HA answers", json.dumps(got))
    page.evaluate("([v, b]) => window.__answer(v, b)", ["db:38", VEH_B])
    got = plan_now(page)
    t.check(got["shown"] == "db:38" and got["vehicle"] == "db:38" and got["soc"] == 70 and not got["locked"],
            "plan mode: HA's answer fills the block with the new vehicle's targets", json.dumps(got))
    done(page)

    # Next to it: a vehicle changed in evcc fills at once as before; a plan
    # reset during a pick leaves a block with values; a block first rendered
    # during a pick still fills from HA's answer; the same target and time of
    # another vehicle is another preview.
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb"})
    page.evaluate(PICK_JS)
    page.wait_for_timeout(900)
    n0 = len(previews())
    page.evaluate("([v, b]) => window.__answer(v, b)", ["db:38", {**VEH_B, "limitSoc": 90}])
    got = plan_now(page)
    t.check(got["vehicle"] == "db:38" and got["soc"] == 90 and not got["locked"],
            "a vehicle changed in evcc: the same render fills the block", json.dumps(got))
    page.wait_for_timeout(900)
    new = previews()[n0:]
    t.check(len(new) == 1 and str(new[0].get("value")) == "90",
            "the same target and time for another vehicle: a preview of its own", json.dumps(new)[:300])
    page.evaluate("window.__pick('select.vehicle-select', 'db:18')")
    page.evaluate("""() => window.dispatchEvent(new CustomEvent('evcc-plan-reset', { detail: { lpName: 'openwb', energy: null, cleared: true } }))""")
    got = plan_now(page)
    t.check(got["soc"] is not None and got["time"] and got["input"] == str(got["soc"]) and got["locked"],
            "a plan reset during a pick: the block keeps values, still locked", json.dumps(got))
    page.evaluate("() => { const c = window.__card; delete c._planState.openwb; c._lastRenderKey = null; c._render(); }")
    page.evaluate("([v, b]) => window.__answer(v, b)", ["db:18", {**VEH_A, "limitSoc": 60}])
    got = plan_now(page)
    t.check(got["vehicle"] == "db:18" and got["soc"] == 60 and not got["locked"],
            "a block first rendered during a pick fills from HA's answer", json.dumps(got))
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"})
    t.check(page.locator(in_card("select.plan-vehicle-select")).count() == 1, "the plan mode keeps its vehicle select", "")
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "loadpoint", "loadpoint": "wp"})
    t.check(page.locator(in_card("select.vehicle-select")).count() == 0, "a heating loadpoint has no vehicle to pick", "")
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb"},
              attrs={"select.evcc_openwb_vehicle_name": {"options": ["null", "db:18"]}}, set={"select.evcc_openwb_vehicle_name": "db:18"})
    t.check(page.locator(in_card("select.vehicle-select")).count() == 1, "one vehicle in evcc is enough for the select, as in evcc", "")
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb"},
              attrs={"select.evcc_openwb_vehicle_name": {"options": ["null"]}})
    t.check(page.locator(in_card("select.vehicle-select")).count() == 0, "no vehicle in evcc: nothing to pick", "")
    done(page)

    # evcc's effective plan names the next repeating plan too, which no delete
    # service touches: delete only for a plan of the vehicle's own.
    future = {"sensor.evcc_openwb_effective_plan_time": "2026-09-19T07:00:00+02:00", "sensor.evcc_openwb_effective_plan_soc": "80"}
    for own, want, label in ((None, 0, "only a repeating plan: no delete button"),
                             ("2026-09-19T07:00:00+02:00", 1, "a plan of the vehicle's own: delete")):
        page = new_page(browser, 480, 1800)
        st = dict(future, **({"sensor.evcc_openwb_vehicle_plans_time": own} if own else {}))
        open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb"}, set=st)
        t.check(page.locator(in_card("button.plan-btn.delete")).count() == want and page.locator(in_card(".plan-badge")).inner_text().strip() == "Geplant",
                label, f"{page.locator(in_card('button.plan-btn.delete')).count()} button(s)")
        done(page)
    # A plan of its own deleted beside a repeating plan: HA still reports the
    # repeating one as the plan. The badge says Kein Plan until HA reports the
    # delete, then names the repeating plan at once, not after 90 s.
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb"},
              set=dict(future, **{"sensor.evcc_openwb_vehicle_plans_time": "2026-09-19T09:00:00+02:00"}))
    badge_text = lambda: page.locator(in_card(".plan-badge")).inner_text().strip()
    page.locator(in_card("button.plan-btn.delete")).click(); page.wait_for_timeout(400)
    push_states(page)
    t.check(badge_text() == "Kein Plan", "own plan deleted: Kein Plan until HA reports", badge_text())
    push_states(page, {"sensor.evcc_openwb_vehicle_plans_time": "unknown"})
    t.check(badge_text() == "Geplant", "HA reports the delete, the repeating plan stays: Geplant at once", badge_text())
    done(page)
    # In English the preview names the weekday in English; the plan mode says
    # "current" while the loadpoint charges.
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, lang="en")
    page.wait_for_timeout(500)
    marker = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.plan-preview svg text')].map(e => e.textContent).find(x => /\\d\\d:\\d\\d$/.test(x) && x.includes(','))") or ""
    session = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.session-title')].map(e => e.textContent.trim())")
    t.check(marker.split(",")[0] in ("Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"), "the preview names the weekday in the card's language", marker)
    t.check(any("Current" in x or "current" in x for x in session), "the plan mode says current while the loadpoint charges", json.dumps(session))
    done(page)

    # Deleting needs no kWh target, only the 1-based evcc loadpoint index, which the
    # card resolves through the loadpoint list of the capabilities command.
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "plan", "loadpoints": ["openwb"]},
              set={"select.evcc_openwb_vehicle_name": "null", "binary_sensor.evcc_openwb_plan_active": "on"})
    page.locator(in_card("button.plan-btn.delete")).click(); page.wait_for_timeout(300)
    t.check(last() == exp("evcc_intg", "del_loadpoint_plan", {"loadpoint": 1, "config_entry_id": entry}),
            "guest vehicle: delete plan → evcc_intg.del_loadpoint_plan with the loadpoint index", json.dumps(last()))
    done(page)

    # battery boost chip is only offered while the boost limit is below 100 %
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]}, set={"select.evcc_openwb_battery_boost_limit": "80"})
    page.locator(in_card('button.boost-activate-btn[data-entity="switch.evcc_openwb_battery_boost"]')).click(); page.wait_for_timeout(300)
    t.check(last() == exp("switch", "turn_on", {"entity_id": "switch.evcc_openwb_battery_boost"}),
            "battery boost chip (off, limit 80 %) → switch.turn_on", json.dumps(last()))
    done(page)

    # battery mode
    page = new_page(browser, 480, 900)
    open_card(page, port, mode="battery")
    page.locator(in_card('button.batt-discharge-toggle[data-entity="switch.evcc_battery_discharge_control"]')).click(); page.wait_for_timeout(300)
    t.check(last() == exp("switch", "turn_off", {"entity_id": "switch.evcc_battery_discharge_control"}),
            "discharge control (on) → switch.turn_off", json.dumps(last()))
    # the battery block renders its selects in more than one tab panel → take the visible first one
    page.locator(in_card('select.batt-inline-select[data-entity="select.evcc_priority_soc"]')).first.select_option("30"); page.wait_for_timeout(300)
    t.check(last() == exp("select", "select_option", {"entity_id": "select.evcc_priority_soc", "option": "30"}),
            "priority soc → select.select_option 30", json.dumps(last()))
    done(page)

    # the battery limits with the entities proposed to ha-evcc: grid charging is
    # switched on with the tariff of the moment and off through its clear button;
    # grid discharging is allowed and its limit set in one step, and only
    # disallowed again (evcc drops the limit itself)
    tab = lambda key: (page.locator(in_card(f'button.batt-tab[data-batt-tab="{key}"]')).click(), settle(page))
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True)
    tab("charge")
    page.locator(in_card('[data-batt-limit="charge"]')).click(); page.wait_for_timeout(300)
    t.check(last() == exp("number", "set_value", {"entity_id": "number.evcc_battery_grid_charge_limit", "value": 0.2}),
            "grid charging on → number.set_value one step below the current tariff (0.2021 → 0.2 at step 0.005)", json.dumps(last()))
    tab("discharge")
    n = len(svc(page))
    page.locator(in_card("[data-batt-discharge]")).click(); page.wait_for_timeout(400)
    calls = svc(page)[n:]
    t.check(calls == [exp("switch", "turn_on", {"entity_id": "switch.evcc_battery_grid_discharge"}),
                      exp("number", "set_value", {"entity_id": "number.evcc_battery_grid_discharge_limit", "value": 0.085})],
            "grid discharging on → switch.turn_on, then the feed-in limit one step above the feed-in rate (0.081 → 0.085)", json.dumps(calls))
    done(page)
    # Rounded to the nearest step, 0.2034 became 0.205: at or above the rate,
    # where evcc charges the battery from the grid at once.
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, ws=False, set={"sensor.evcc_tariff_grid": "0.2034"})
    tab("charge")
    page.locator(in_card('[data-batt-limit="charge"]')).click(); page.wait_for_timeout(300)
    t.check(last() == exp("number", "set_value", {"entity_id": "number.evcc_battery_grid_charge_limit", "value": 0.2}),
            "grid charging on never starts at or above the tariff (0.2034 → 0.2, not 0.205)", json.dumps(last()))
    done(page)
    # A step set in slider_steps is the step the slider walks: the start sits on it.
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "battery", "slider_steps": {"battery_grid_charge_limit": 0.02}}, battery_ext=True)
    tab("charge")
    page.locator(in_card('[data-batt-limit="charge"]')).click(); page.wait_for_timeout(300)
    t.check(last() == exp("number", "set_value", {"entity_id": "number.evcc_battery_grid_charge_limit", "value": 0.2}),
            "with slider_steps 0.02: one step of 0.02 below the tariff (0.2021 → 0.2)", json.dumps(last()))
    done(page)
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "battery", "slider_steps": {"battery_grid_charge_limit": 0.03}}, battery_ext=True)
    tab("charge")
    page.locator(in_card('[data-batt-limit="charge"]')).click(); page.wait_for_timeout(300)
    t.check(last() == exp("number", "set_value", {"entity_id": "number.evcc_battery_grid_charge_limit", "value": 0.18}),
            "with slider_steps 0.03: on the slider's grid below the tariff (0.2021 → 0.18, not 0.2)", json.dumps(last()))
    done(page)
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, set={"number.evcc_battery_grid_charge_limit": "0.21",
              "switch.evcc_battery_grid_discharge": "on", "number.evcc_battery_grid_discharge_limit": "0.1"})
    tab("charge")
    page.locator(in_card('[data-batt-limit="charge"]')).click(); page.wait_for_timeout(300)
    t.check(last() == exp("button", "press", {"entity_id": "button.evcc_battery_grid_charge_limit"}),
            "grid charging off → button.press on the clear button", json.dumps(last()))
    t.check(page.locator(in_card('input[data-entity="number.evcc_battery_grid_charge_limit"]')).count() == 0,
            "the slider goes at once, before HA reports the cleared limit")
    tab("discharge")
    n = len(svc(page))
    page.locator(in_card("[data-batt-discharge]")).click(); page.wait_for_timeout(400)
    calls = svc(page)[n:]
    t.check(calls == [exp("switch", "turn_off", {"entity_id": "switch.evcc_battery_grid_discharge"})],
            "grid discharging off → only switch.turn_off, evcc drops the limit", json.dumps(calls))
    t.check(page.locator(in_card('input[data-entity="number.evcc_battery_grid_discharge_limit"]')).count() == 0,
            "the feed-in limit goes at once")
    done(page)

    # a disabled clear button of a smart cost limit is enabled in the entity registry
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"},
              disable=["button.evcc_openwb_smart_cost_limit"])
    page.locator(in_card(".lp-disabled-warn")).click(); page.wait_for_timeout(300)
    page.locator(in_card('button.disabled-enable[data-enable-entity="button.evcc_openwb_smart_cost_limit"]')).click(); page.wait_for_timeout(300)
    ws_last = page.evaluate("window.__hass.wsCalls.at(-1)")
    t.check(ws_last == {"type": "config/entity_registry/update", "entity_id": "button.evcc_openwb_smart_cost_limit", "disabled_by": None},
            "enable clear button → config/entity_registry/update disabled_by=null", json.dumps(ws_last))
    done(page)


def tariff_modes(browser, port, t):
    """no_pv mode sets and the co2 tariff variant.

    A loadpoint without solar mirrors evcc's Mode.vue: the smart mode stays only
    while a dynamic tariff is available. On the legacy mode set of evcc before
    0.316 the PV modes disappear and 'pv' is relabelled as the smart mode.
    Which tariff sensor decides that depends on whether evcc runs on prices or
    on a co2 signal, which the card reads from the smart cost limit's unit.
    """
    t.group("tariff - no_pv mode sets")
    modes = lambda page: page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.mode-btn')].map(b => b.dataset.value)")
    # The fixture is evcc 0.316 with its real 'smart' mode; the legacy set of
    # older evcc versions is put on the entity per case.
    legacy = {"select.evcc_openwb_mode": {"options": ["off", "pv", "minpv", "now"]}}

    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]})
    t.check(modes(page) == ["off", "smart", "now"], "with solar: the mode set as offered", str(modes(page)))
    # the always-charge companion sits under the buttons while the mode is smart ...
    ac = lambda: page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.alwayscharge-row .ac-btn')].map(b => b.dataset.value + (b.classList.contains('active') ? '*' : ''))")
    t.check(ac() == ["off*", "on", "once"], "smart mode: the always-charge row with its three options", str(ac()))
    # ... and goes with the entity ha-evcc marks unavailable in any other mode
    page.evaluate("""() => {
      const st = { ...window.__hass.states };
      st['select.evcc_openwb_mode'] = { ...st['select.evcc_openwb_mode'], state: 'now' };
      st['select.evcc_openwb_always_charge'] = { ...st['select.evcc_openwb_always_charge'], state: 'unavailable' };
      window.__hass.states = st;
      window.__card.hass = { ...window.__hass, states: st };
    }""")
    page.wait_for_timeout(900)
    t.check(ac() == [], "another mode: the always-charge row is gone", str(ac()))
    done(page)

    # a real smart mode + no_pv: Mode.vue keeps Smart while a tariff is available and drops it otherwise
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "no_pv": ["openwb"]},
              set={"select.evcc_openwb_mode": "off"})
    got = modes(page)
    t.check(got == ["off", "smart", "now"], "no_pv with a price tariff: the offered smart mode stays", str(got))
    done(page)
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "no_pv": ["openwb"]},
              set={"sensor.evcc_tariff_grid": "unknown", "select.evcc_openwb_mode": "off"})
    got = modes(page)
    t.check(got == ["off", "now"], "no_pv without a tariff: the smart mode is dropped", str(got))
    done(page)
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb", "no_pv": True},
              set={"sensor.evcc_tariff_grid": "unknown", "select.evcc_openwb_mode": "off"})
    got = modes(page)
    t.check(got == ["off", "now"], "no_pv: true on a card for one loadpoint does the same", str(got))
    done(page)

    t.group("tariff - no_pv on the legacy mode set")
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]}, attrs=legacy, set={"select.evcc_openwb_mode": "pv"})
    t.check(modes(page) == ["off", "pv", "minpv", "now"], "with solar: the full legacy set", str(modes(page)))
    done(page)

    # no_pv + a valid price tariff → [off, smart, now]; 'pv' carries the smart label
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "no_pv": ["openwb"]},
              attrs=legacy, set={"select.evcc_openwb_mode": "pv"})
    got = modes(page)
    t.check(got == ["off", "pv", "now"], "no_pv with a price tariff: minpv is dropped", str(got))
    smart_label = page.evaluate("window.__card._t('modeSmart')")
    label = page.evaluate("window.__card.shadowRoot.querySelector('.mode-btn[data-value=\"pv\"] .mode-label').textContent.trim()")
    t.check(label == smart_label, "no_pv: the pv button is relabelled as the smart mode", f"{label!r} vs {smart_label!r}")
    done(page)

    # no_pv without any tariff → [off, now]
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "no_pv": ["openwb"]},
              attrs=legacy, set={"sensor.evcc_tariff_grid": "unknown", "select.evcc_openwb_mode": "off"})
    got = modes(page)
    t.check(got == ["off", "now"], "no_pv without a tariff: no smart mode either", str(got))
    done(page)

    t.group("tariff - co2 signal instead of prices")
    # The unit on the smart cost limit is what tells the card to read tariff_co2
    # rather than tariff_grid; with a valid co2 value the smart mode comes back.
    co2_attrs = {"number.evcc_openwb_smart_cost_limit": {"unit_of_measurement": "g/kWh"}, **legacy}
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "no_pv": ["openwb"]},
              attrs=co2_attrs, tariff="co2",
              set={"sensor.evcc_tariff_grid": "unknown", "sensor.evcc_tariff_co2": "310", "select.evcc_openwb_mode": "off"})
    got = modes(page)
    t.check(got == ["off", "pv", "now"], "co2 tariff: the smart mode is read from tariff_co2, not tariff_grid", str(got))
    done(page)

    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "no_pv": ["openwb"]},
              attrs=co2_attrs, tariff="co2",
              set={"sensor.evcc_tariff_grid": "0.202", "sensor.evcc_tariff_co2": "unknown", "select.evcc_openwb_mode": "off"})
    got = modes(page)
    t.check(got == ["off", "now"], "co2 tariff: a valid price sensor does not stand in for a missing co2 value", str(got))
    done(page)

    # Plan preview: units, label and the forecast it draws behind the plan all switch
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "plan", "loadpoints": ["openwb"]}, tariff="co2")
    page.locator(in_card("button.plan-soc-val")).click()
    page.locator(in_card(".slider-edit-input")).fill("80"); page.locator(in_card("[data-edit-ok]")).click()
    page.wait_for_timeout(1500)
    header = page.locator(in_card(".plan-preview-header")).inner_text()
    t.check("g/kWh" in header and "\u20ac" not in header, "co2 plan preview is priced in g/kWh, not currency", " ".join(header.split())[:160])
    avg = re.search(r"([\d.,]+)\s*g/kWh", header)
    # The fixture's co2 curve runs 180..420 g/kWh; a price average would be well below 10.
    t.check(bool(avg) and 180 <= float(avg.group(1).replace(",", ".")) <= 420,
            "the average is computed from the co2 values, not the price ones", avg.group(0) if avg else header[:80])
    bars = page.locator(in_card(".plan-preview svg rect")).count()
    t.check(bars > 0 and not errors, "co2 plan preview still renders a chart", f"{bars} bars; {'; '.join(errors)[:150]}")
    page.locator("#host").screenshot(path=str(OUT / "plan-preview-co2.png"))
    done(page)

    # Counter-check on the same fixtures: as a price tariff it is currency again.
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "plan", "loadpoints": ["openwb"]})
    page.locator(in_card("button.plan-soc-val")).click()
    page.locator(in_card(".slider-edit-input")).fill("80"); page.locator(in_card("[data-edit-ok]")).click()
    page.wait_for_timeout(1500)
    header = page.locator(in_card(".plan-preview-header")).inner_text()
    t.check("ct/kWh" in header and "g/kWh" not in header, "price tariff reads in ct per kWh, as evcc shows it", " ".join(header.split())[:160])
    done(page)


def traffic(browser, port, t):
    """Plan preview traffic rules promised to ha-evcc: idle = zero calls, a drag = one call."""
    t.group("traffic - plan preview backend calls")
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "plan", "loadpoints": ["openwb"]})
    count = lambda typ: len([c for c in page.evaluate("window.__hass.wsCalls") if c["type"] == typ])
    fc0, s0 = count("evcc_intg/forecast"), count("evcc_intg/sessions")
    p0 = count("evcc_intg/plan_preview")
    t.check(p0 == 1, "first render primes exactly one plan_preview for the default target", str(p0))
    page.locator(in_card("button.plan-soc-val")).click()
    page.locator(in_card(".slider-edit-input")).fill("80"); page.locator(in_card("[data-edit-ok]")).click()
    page.wait_for_timeout(1500)
    t.check(count("evcc_intg/plan_preview") == p0 + 1, "one target change → exactly one plan_preview call", str(count("evcc_intg/plan_preview")))
    # idle: 8 hass updates over ~3.5 s must not trigger any backend call
    for _ in range(8):
        page.evaluate("window.__card.hass = { ...window.__hass, states: { ...window.__hass.states } }"); page.wait_for_timeout(420)
    t.check(count("evcc_intg/plan_preview") == p0 + 1, "idle with hass updates → no further plan_preview calls", str(count("evcc_intg/plan_preview")))
    t.check(count("evcc_intg/forecast") == fc0 and count("evcc_intg/sessions") == s0, "idle → no further forecast/sessions calls",
            f"forecast {fc0}->{count('evcc_intg/forecast')}, sessions {s0}->{count('evcc_intg/sessions')}")
    # same value again (re-apply 80) must hit the cache, not the backend
    page.locator(in_card("button.plan-soc-val")).click(); page.locator(in_card("[data-edit-ok]")).click(); page.wait_for_timeout(1200)
    t.check(count("evcc_intg/plan_preview") == p0 + 1, "re-applying the same target → served from cache", str(count("evcc_intg/plan_preview")))
    # drag the plan slider through several values → one call on release
    rng = page.locator(in_card("input.plan-soc-range")); box = rng.bounding_box()
    y = box["y"] + box["height"] / 2
    page.mouse.move(box["x"] + box["width"] * 0.75, y); page.mouse.down()
    for i in range(1, 9): page.mouse.move(box["x"] + box["width"] * (0.75 - i * 0.06), y); page.wait_for_timeout(60)
    page.mouse.up(); page.wait_for_timeout(1500)
    t.check(count("evcc_intg/plan_preview") == p0 + 2, "slider drag over 8 positions → exactly one more plan_preview call", str(count("evcc_intg/plan_preview")))
    # A time typed segment by segment changes the input once per segment, and
    # each change renders (the note on a time in the past): those renders ask
    # for nothing, the debounce asks once, for the time the input ends on.
    previews = lambda: [c for c in page.evaluate("window.__hass.wsCalls") if c["type"] == "evcc_intg/plan_preview"]
    n0 = len(previews())
    inp = page.locator(in_card("input.plan-time-input"))
    for v in ["2030-01-04T07:00", "2030-01-05T07:00", "2030-01-05T08:00", "2030-01-05T08:30"]:
        inp.fill(v); page.wait_for_timeout(80)
    t.check(len(previews()) == n0, "a time typed in four steps → no call while the debounce waits", str(len(previews()) - n0))
    page.wait_for_timeout(900)
    want = page.evaluate("new Date('2030-01-05T08:30').toISOString()")
    got = previews()
    t.check(len(got) == n0 + 1 and got[-1].get("timestamp") == want,
            "… then exactly one plan_preview, for the time the input ends on", json.dumps(got[n0:])[:300])
    # A render while the debounce waits (a hass update) asks for nothing either.
    inp.fill("2030-01-06T09:00"); page.wait_for_timeout(50)
    page.evaluate("() => { const c = window.__card; c._lastRenderKey = null; c._render(); }")
    t.check(len(previews()) == n0 + 1, "a render while the debounce waits → no call", str(len(previews()) - n0))
    page.wait_for_timeout(900)
    t.check(len(previews()) == n0 + 2, "… the debounce asks once", str(len(previews()) - n0))
    # Once the debounce has run, the render primes again what the cache lacks:
    # the pending mark is gone, not left standing.
    page.evaluate("""() => { const c = window.__card;
      for (const k of Object.keys(c._wsCache)) if (k.startsWith('plan:')) delete c._wsCache[k];
      c._lastRenderKey = null; c._render(); }""")
    t.check(len(previews()) == n0 + 3, "after the debounce a render primes a missing preview again", str(len(previews()) - n0))
    done(page)


def prio_drag(page, lp, onto, cancel=False):
    """Drags a row of the priority list to the top of another one."""
    hb = page.locator(in_card(f'.priority-row[data-lp="{lp}"] .priority-handle')).bounding_box()
    tb = page.locator(in_card(f'.priority-row[data-lp="{onto}"]')).bounding_box()
    x, y = hb["x"] + hb["width"] / 2, hb["y"] + hb["height"] / 2
    page.mouse.move(x, y); page.mouse.down()
    dy = 2 if lp == onto else (tb["y"] + (4 if tb["y"] < y else tb["height"] - 4)) - y
    page.mouse.move(x, y + dy, steps=6)
    if cancel:
        page.evaluate("""() => { const d = window.__card._priorityDragging;
          d.handle.dispatchEvent(new PointerEvent('pointercancel', { pointerId: d.pointerId, isPrimary: true })); }""")
    page.mouse.up(); settle(page)


def priority_dnd(browser, port, t):
    """Regression for #170: drag & drop reorder in priority mode, then apply."""
    t.group("priority - drag and drop (#170)")
    page = new_page(browser, 480, 700)
    errors = open_card(page, port, mode="priority")
    order = lambda: page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.priority-row')].map(r => r.dataset.lp)")
    t.check(order() == ["openwb", "wp"], "initial order by priority", str(order()))
    handle = page.locator(in_card('.priority-row[data-lp="wp"] .priority-handle')); hb = handle.bounding_box()
    target = page.locator(in_card('.priority-row[data-lp="openwb"]')).bounding_box()
    x, y0 = hb["x"] + hb["width"] / 2, hb["y"] + hb["height"] / 2
    y1 = target["y"] + 4
    page.mouse.move(x, y0); page.mouse.down()
    jitter = []
    for i in range(1, 11):
        page.mouse.move(x, y0 + (y1 - y0) * i / 10); page.wait_for_timeout(30)
        jitter.append(page.evaluate("(() => { const r = window.__card.shadowRoot.querySelector('.priority-row.priority-dragging'); return r ? r.getBoundingClientRect().top : null; })()"))
    steps = [b - a for a, b in zip(jitter, jitter[1:]) if a is not None and b is not None]
    t.check(all(d <= 0.5 for d in steps), "dragged row moves monotonically with the pointer (no jitter)", f"top deltas: {[round(d, 1) for d in steps]}")
    t.check(page.locator(in_card(".priority-placeholder")).count() == 1, "placeholder present during drag")
    page.mouse.up(); page.wait_for_timeout(400)
    t.check(order() == ["wp", "openwb"], "row dropped at the top → new order", str(order()))
    t.check(page.locator(in_card(".priority-target.changed")).count() == 2, "both targets marked as changed")
    page.locator(in_card("[data-priority-apply]")).click(); page.wait_for_timeout(400)
    calls = {c["data"]["entity_id"]: c["data"]["value"] for c in svc(page) if c["domain"] == "number"}
    t.check(calls == {"number.evcc_wp_priority": 1, "number.evcc_openwb_priority": 0}, "apply → number.set_value wp=1, openwb=0", json.dumps(calls))
    t.check(not errors, "no console errors during drag", "; ".join(errors)[:200])
    marked = lambda: page.locator(in_card(".priority-target.changed")).count()
    applyOff = lambda: page.locator(in_card("[data-priority-apply]")).is_disabled()
    t.check(marked() == 0 and applyOff(), "the applied values read as current while HA has not answered", f"{marked()} marked")
    push_states(page, {"number.evcc_wp_priority": "1", "number.evcc_openwb_priority": "0"}); settle(page)
    t.check(marked() == 0 and applyOff() and order() == ["wp", "openwb"], "HA confirms them: nothing marked, the order stays", f"{marked()} marked {order()}")
    # Confirmed, the order is no longer the user's: the list follows evcc again.
    push_states(page, {"number.evcc_wp_priority": "0", "number.evcc_openwb_priority": "1"}); settle(page)
    t.check(marked() == 0 and applyOff() and order() == ["openwb", "wp"], "a priority changed in evcc afterwards moves the row, nothing to apply", f"{marked()} marked {order()}")
    done(page)

    # A value evcc does not take: HA never reports it, the note runs out and
    # the row shows the change again, ready to apply once more.
    t.group("priority - applied value that never arrives")
    page = new_page(browser, 480, 700)
    errors = open_card(page, port, mode="priority")
    page.evaluate("""() => { const c = window.__card; c._expectMs = 400;
      // HA takes the call, evcc never reports the value: nothing comes back.
      c._hass.callService = (domain, service, data) => { window.__hass.serviceCalls.push({ domain, service, data }); return Promise.resolve(); };
    }""")
    prio_drag(page, "wp", "openwb")
    t.check(marked() == 2 and not applyOff(), "a new order marks both rows", f"{marked()} marked")
    page.locator(in_card("[data-priority-apply]")).click(); page.wait_for_timeout(100)
    t.check(marked() == 0 and applyOff(), "applied: nothing marked", f"{marked()} marked")
    page.wait_for_timeout(700); settle(page)
    t.check(marked() == 2 and not applyOff() and not errors, "without an answer from HA both rows are marked again", f"{marked()} marked {'; '.join(errors)[:120]}")
    page.locator(in_card("[data-priority-reset]")).click(); settle(page)
    t.check(order() == ["openwb", "wp"] and marked() == 0 and applyOff(), "reset goes back to the order in HA", f"{order()} {marked()} marked")
    done(page)

    # Only a drag makes a draft (review of 0.10.6): the list used to keep the
    # order of its first render and offered to write it.
    t.group("priority - the list follows HA until a row is dragged")
    O, W = "number.evcc_openwb_priority", "number.evcc_wp_priority"
    shown = lambda: page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.priority-row')].map(r => r.dataset.lp + ' ' + r.querySelector('.priority-target').textContent.trim())")
    resetOff = lambda: page.locator(in_card("[data-priority-reset]")).is_disabled()
    writes = lambda: [c for c in svc(page) if c["domain"] == "number"]
    push = lambda sets: (push_states(page, sets), settle(page))
    def state(want, apply_off, name):
        t.check(shown() == want and applyOff() == apply_off, name, f"{shown()} apply {'off' if applyOff() else 'on'}")

    page = new_page(browser, 480, 700)
    errors = open_card(page, port, mode="priority", set={O: "unavailable", W: "unavailable"})
    state(["openwb –", "wp –"], True, "without values the rows read a dash and nothing can be applied")
    prio_drag(page, "wp", "openwb")
    t.check(order() == ["openwb", "wp"] and page.evaluate("!window.__card._isDragging && !window.__card._priorityDraft"), "nor dragged", str(order()))
    push({W: "1"})
    state(["openwb –", "wp 1"], True, "one value of two is not enough, the rows stay")
    push({O: "0"})
    state(["wp 1", "openwb 0"], True, "all values there: the order of HA, nothing to apply")
    push({O: "5", W: "3"})
    state(["openwb 5", "wp 3"], True, "values with gaps show as they are")
    push({O: "0", W: "0"})
    state(["openwb 0", "wp 0"], True, "equal values are no change")

    prio_drag(page, "wp", "wp")
    t.check(page.evaluate("!window.__card._priorityDraft") and applyOff(), "a row dropped where it was makes no draft", str(shown()))
    prio_drag(page, "wp", "openwb", cancel=True)
    state(["openwb 0", "wp 0"], True, "a drag the browser cancels leaves the list as it was")
    t.check(page.evaluate("!window.__card._isDragging && !window.__card._priorityDragging") and page.locator(in_card(".priority-placeholder, .priority-dragging")).count() == 0, "and the card is free again")

    prio_drag(page, "wp", "openwb")
    state(["wp 1(0)", "openwb 0"], False, "a drag makes the draft")
    prio_drag(page, "openwb", "wp", cancel=True)
    state(["wp 1(0)", "openwb 0"], False, "a cancelled second drag keeps it")
    push({O: "4"})
    state(["wp 1(0)", "openwb 0(4)"], False, "a change in evcc shows against the draft")
    push({O: "unavailable"})
    state(["wp 1(0)", "openwb –"], True, "a value HA loses locks the draft")
    t.check(not resetOff(), "which can still be reset")
    page.evaluate("() => { const c = window.__card; return c._priorityApply(c._currentVisible()); }")
    t.check(writes() == [], "and nothing is written meanwhile", json.dumps(writes()))
    push({O: "4"})
    state(["wp 1(0)", "openwb 0(4)"], False, "with the value back the draft is there again")
    push({O: "0", W: "1"})
    t.check(page.evaluate("!window.__card._priorityDraft") and applyOff() and order() == ["wp", "openwb"], "evcc reaches the draft on its own: it is done", str(shown()))

    # Applied, but only one of the two values arrives.
    push({O: "1", W: "0"}); prio_drag(page, "wp", "openwb")
    page.evaluate("""() => { const c = window.__card; c._expectMs = 1500;
      c._hass.callService = (domain, service, data) => { window.__hass.serviceCalls.push({ domain, service, data }); return Promise.resolve(); }; }""")
    page.locator(in_card("[data-priority-apply]")).click()
    push({W: "1"})
    t.check(page.evaluate("!!window.__card._priorityDraft") and applyOff(), "one value confirmed: the draft waits for the other", str(shown()))
    page.wait_for_timeout(1700); settle(page)
    state(["wp 1", "openwb 0(1)"], False, "the other never arrives: only that row is marked")

    # Applied again, now HA answers with both, a while after the call.
    page.locator(in_card("[data-priority-apply]")).click(); page.wait_for_timeout(100)
    t.check(page.evaluate("!!window.__card._priorityDraft") and applyOff(), "applied again: the draft waits for HA", str(shown()))
    push({O: "0"})
    t.check(page.evaluate("!window.__card._priorityDraft") and applyOff(), "HA has every value: the draft is done", str(shown()))
    push({O: "2"})
    state(["openwb 2", "wp 1"], True, "from then on the list follows evcc")

    # The same loadpoints under other entity ids are not the ones dragged.
    prio_drag(page, "wp", "openwb")
    page.evaluate("() => { window.__card._priorityDraft.signature = 'openwb=number.demo_openwb_priority|wp=number.demo_wp_priority'; window.__card._lastRenderKey = null; window.__card._render(); }")
    t.check(page.evaluate("!window.__card._priorityDraft") and applyOff(), "a draft of another instance is dropped", str(shown()))
    t.check(not errors, "no console errors", "; ".join(errors)[:200])
    done(page)


LANGS = ["de", "en", "es", "fr", "hr", "it", "nl", "pl", "pt"]

def locales(browser, port, t):
    """Locale files are complete and no raw translation key reaches the DOM."""
    t.group("locales - key parity and untranslated keys")
    ref = json.loads((ROOT / "dist/locales/en.json").read_text(encoding="utf-8"))
    for lang in LANGS:
        d = json.loads((ROOT / f"dist/locales/{lang}.json").read_text(encoding="utf-8"))
        missing, extra = sorted(set(ref) - set(d)), sorted(set(d) - set(ref))
        t.check(not missing and not extra, f"{lang}.json has the same keys as en.json", f"missing {missing[:5]} extra {extra[:5]}")
    index = json.loads((ROOT / "dist/locales/index.json").read_text(encoding="utf-8"))
    t.check(sorted(index) == sorted(LANGS), "locales/index.json lists every language", str(index))
    hook = """() => { const proto = customElements.get('evcc-card').prototype; if (proto.__wrapped) return;
        const orig = proto._t; proto.__wrapped = true; window.__missingKeys = new Set();
        proto._t = function(k, ...a) { const v = orig.call(this, k, ...a); if (v === k) window.__missingKeys.add(k); return v; }; }"""
    for lang in LANGS:
        missing = set()
        for cfg in ({"mode": "loadpoint", "charge_current_settings": "expanded"}, {"mode": "stats"}, {"mode": "battery"}, {"mode": "site"}):
            page = new_page(browser, 480, 1800)
            open_card(page, port, config=cfg, lang=lang)
            page.evaluate(hook); page.evaluate("window.__card._lastRenderKey = null; window.__card._render()")   # renders synchronously
            missing |= set(page.evaluate("[...window.__missingKeys]"))
            done(page)
        t.check(not missing, f"{lang}: no untranslated keys rendered", str(sorted(missing))[:200])


def discovery(browser, port, t):
    """Entity discovery variants: custom prefix, disabled loadpoints, heating loadpoints, disabled entities."""
    t.group("discovery - prefix, disabled and heating loadpoints")
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]}, rename=("evcc_", "myevcc_"))
    t.check(page.locator(in_card('button.mode-btn[data-entity="select.myevcc_openwb_mode"]')).count() > 0 and not errors,
            "custom prefix myevcc_ detected from the registry", "; ".join(errors)[:200])
    done(page)

    # A second installation whose prefix extends the first one: "evcc demo" next
    # to "evcc". Every demo entity id starts with evcc_ too, and the production
    # card would read the demo loadpoints as "demo_openwb" and "demo_wp". A card
    # without `loadpoint` lists the loadpoints it found and asks to pick one.
    listed = lambda page: page.locator(in_card(".empty code")).inner_text().strip() if page.locator(in_card(".empty code")).count() else ""
    for cfg, label in (({"mode": "loadpoint"}, "the production card offers only its own two loadpoints"),
                       ({"mode": "loadpoint", "prefix": "evcc_demo_"}, "the demo card offers the two demo loadpoints")):
        page = new_page(browser, 480, 1800)
        errors = open_card(page, port, config=cfg, second={"prefix": "evcc_demo_"})
        if "prefix" not in cfg: page.locator("#host").screenshot(path=str(OUT / "loadpoint-pick-one.png"))
        got = listed(page)
        t.check(got == "openwb, wp" and not errors, f"prefix evcc_ next to evcc_demo_: {label}", f"{got!r}; {'; '.join(errors)[:120]}")
        done(page)
    for cfg, label in (({"mode": "loadpoint", "loadpoint": "openwb"}, "the production card"),
                       ({"mode": "loadpoint", "loadpoint": "openwb", "prefix": "evcc_demo_"}, "the demo card")):
        page = new_page(browser, 480, 1800)
        errors = open_card(page, port, config=cfg, second={"prefix": "evcc_demo_"})
        modes = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('button.mode-btn')].map(b => b.dataset.entity)")
        own = cfg.get("prefix", "evcc_")
        clean = bool(modes) and all(m.startswith(f"select.{own}") and (own != "evcc_" or not m.startswith("select.evcc_demo_")) for m in modes)
        t.check(clean and not errors, f"prefix evcc_ next to evcc_demo_: {label} controls its own openwb", f"{sorted(set(modes))[:4]}; {'; '.join(errors)[:120]}")
        done(page)

    # Repeating plans, the vehicles the repeatplan editor offers and the entity
    # count of the debug view: the same with the demo installation next to it.
    probe = """() => { const c = window.__card, e = document.createElement('evcc-card-editor');
        e.hass = window.__hass; e.setConfig({ mode: 'repeatplan' });
        return { plans: c._discoverRepeatingPlans().map(g => g.slug).sort(), editor: e._availableVehicleSlugs,
                 count: c._evccEntityCount('evcc_') }; }"""
    seen = {}
    for second in (None, {"prefix": "evcc_demo_"}):
        page = new_page(browser, 480, 1800)
        errors = open_card(page, port, config={"mode": "repeatplan"}, second=second)
        seen[bool(second)] = page.evaluate(probe)
        done(page)
    alone, beside = seen[False], seen[True]
    t.check(alone["plans"] and beside["plans"] == alone["plans"],
            "prefix evcc_ next to evcc_demo_: the repeatplan card finds only its own vehicles", json.dumps(beside["plans"]))
    t.check(alone["editor"] and beside["editor"] == alone["editor"],
            "prefix evcc_ next to evcc_demo_: the repeatplan editor offers only its own vehicles", json.dumps(beside["editor"]))
    t.check(alone["count"] > 0 and beside["count"] == alone["count"],
            "prefix evcc_ next to evcc_demo_: the debug view counts only its own entities", f"{alone['count']} alone, {beside['count']} beside")

    # An entity of someone else whose id only looks like ha-evcc's: a template
    # sensor "sensor.evcc_optimizer_1_battery_suggested_charge_power" ends in
    # _charge_power and would turn up as a third loadpoint. Without a unique id
    # it is missing from the registry, with one it carries its own platform.
    for platform, label in ((None, "not in the registry"), ("template", "registered by another platform")):
        page = new_page(browser, 480, 1800)
        errors = open_card(page, port, config={"mode": "loadpoint"})
        page.evaluate("""platform => { const h = window.__hass, id = 'sensor.evcc_optimizer_1_battery_suggested_charge_power';
            if (platform) h.entities = { ...h.entities, [id]: { entity_id: id, platform } };
            h.states = { ...h.states, [id]: { entity_id: id, state: '3000', attributes: { unit_of_measurement: 'W' } } };
            window.__card.hass = { ...h }; }""", platform)
        settle(page)
        got = listed(page)
        t.check(got == "openwb, wp" and not errors, f"an evcc_-named entity {label} is no loadpoint", f"{got!r}; {'; '.join(errors)[:120]}")
        done(page)
    # The card's own loadpoint disabled in evcc: hidden, dimmed or shown.
    for opt, want_rows, want_badge in (("hide", 0, 0), ("dim", 1, 1), ("show", 1, 0)):
        page = new_page(browser, 480, 1800)
        open_card(page, port, config={"mode": "loadpoint", "loadpoint": "wp", "disabled_loadpoints": opt}, set={"binary_sensor.evcc_wp_disabled_in_config": "on"})
        rows, badge = page.locator(in_card(".loadpoint")).count(), page.locator(in_card(".lp-badge.disabled")).count()
        t.check(rows == want_rows and badge == want_badge, f"disabled_loadpoints: {opt} → {want_rows} loadpoint(s), {want_badge} disabled badge", f"rows={rows} badge={badge}")
        done(page)
    # Without `loadpoint` the card takes the only loadpoint evcc has enabled.
    page = new_page(browser, 480, 1800)
    errors = open_card(page, port, config={"mode": "loadpoint", "disabled_loadpoints": "dim"}, set={"binary_sensor.evcc_wp_disabled_in_config": "on"})
    lps = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('button.mode-btn')].map(b => b.dataset.entity.split('_')[1])")
    t.check(set(lps) == {"openwb"} and page.locator(in_card(".lp-badge.disabled")).count() == 0 and not errors,
            "without loadpoint the card takes the only enabled one", json.dumps(sorted(set(lps))))
    done(page)
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["wp"]})
    labels = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.slider-row label')].map(l => l.textContent.trim())")
    t.check("Ziel-Temperatur" in labels and page.locator(in_card(".plan-block")).count() == 0,
            "heating loadpoint: temperature label, no charge plan block", str(labels))
    # evcc labels a continuous device Normal / Smart / Boost (chargeModeLabel.ts)
    mode_labels = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.mode-btn')].map(b => b.dataset.value + '=' + b.querySelector('.mode-label').textContent.trim())")
    t.check(mode_labels == ["off=Normal", "smart=Smart", "now=Boost"],
            "heating loadpoint: the modes read Normal / Smart / Boost", str(mode_labels))
    done(page)
    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]})
    mode_labels = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('.mode-btn')].map(b => b.dataset.value + '=' + b.querySelector('.mode-label').textContent.trim())")
    t.check(mode_labels == ["off=Aus", "smart=Smart", "now=Schnell"],
            "charge point: the modes keep Off / Smart / Fast", str(mode_labels))
    done(page)

    # The fixture carries the whole plan entity set for the heating loadpoint, but
    # idle: plan_active off, every plan timestamp unknown. A card that simply has no
    # data to show would pass the check above, so run it again with a plan that is
    # running. ha-evcc reports the target as a temperature, the EV plan UI does not
    # apply to it and must stay away, in the loadpoint mode and in the plan mode,
    # where the block is rendered with force=true.
    heating_plan = {"binary_sensor.evcc_wp_plan_active":      "on",
                    "sensor.evcc_wp_effective_plan_soc":      "55",
                    "sensor.evcc_wp_effective_plan_time":     "2026-09-19T07:00:00+00:00",
                    "sensor.evcc_wp_plan_projected_start":    "2026-09-19T03:30:00+00:00",
                    "sensor.evcc_wp_plan_projected_end":      "2026-09-19T07:00:00+00:00"}
    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["wp"]}, set=heating_plan)
    t.check(page.locator(in_card(".plan-block")).count() == 0 and not errors,
            "heating loadpoint with an active plan: still no charge plan block", "; ".join(errors)[:200])
    done(page)

    page = new_page(browser, 480, 1400)
    errors = open_card(page, port, config={"mode": "plan", "loadpoints": ["wp"]}, set=heating_plan)
    previews = [c for c in page.evaluate("window.__hass.wsCalls") if c["type"] == "evcc_intg/plan_preview"]
    t.check(page.locator(in_card(".plan-block")).count() == 0 and page.locator(in_card(".loadpoint")).count() == 0
            and not previews and not errors,
            "plan mode on a heating loadpoint: no block, no plan_preview call",
            f"previews={len(previews)}; " + "; ".join(errors)[:200])
    done(page)

    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"},
              disable=["number.evcc_openwb_smart_cost_limit", "number.evcc_openwb_smart_feed_in_priority_limit"])
    t.check(page.locator(in_card(".smart-cost-section")).count() == 0 and page.locator(in_card(".current-block")).count() == 1,
            "disabled limit entities: sections absent, block still rendered")
    done(page)

    # --- two ha-evcc config entries ------------------------------------------------
    # ha-evcc derives the entity prefix from the config entry title, so a second
    # evcc instance brings a second prefix AND a second entry id. Prefix and entry
    # id have to come from the same entry, otherwise the card shows one
    # installation and asks the other one for forecast, sessions and plan previews.
    t.group("discovery - two ha-evcc instances")
    first_entry = json.loads((ROOT / "test/fixtures/entity_registry.json").read_text(encoding="utf-8"))[0]["config_entry_id"]
    SECOND = "SECOND_ENTRY_ID"
    second_first = {"prefix": "evcc2_", "entryId": SECOND, "first": True}
    second_last  = {"prefix": "evcc2_", "entryId": SECOND}

    def detected(config, second):
        page = new_page(browser, 480, 1200)
        errors = open_card(page, port, config=config, second=second)
        out = {
            "prefix": page.evaluate("window.__card._getPrefix()"),
            "entryId": page.evaluate("window.__card._entryId"),
            "wsEntryIds": sorted({c.get("entry_id") for c in page.evaluate("window.__hass.wsCalls")
                                  if str(c["type"]).startswith("evcc_intg/") and c.get("entry_id")}),
            "errors": errors,
        }
        done(page)
        return out

    d = detected({"mode": "loadpoint"}, None)
    t.check(d["prefix"] == "evcc_" and d["entryId"] == first_entry,
            "a single instance is unchanged", json.dumps({k: d[k] for k in ("prefix", "entryId")}))

    d = detected({"mode": "loadpoint"}, second_last)
    t.check(d["prefix"] == "evcc_" and d["entryId"] == first_entry,
            "two instances, no configured prefix: the first registry entry wins", json.dumps({k: d[k] for k in ("prefix", "entryId")}))

    d = detected({"mode": "loadpoint", "prefix": "evcc2_"}, second_last)
    t.check(d["prefix"] == "evcc2_" and d["entryId"] == SECOND,
            "configured prefix picks the entry id of the same instance", json.dumps({k: d[k] for k in ("prefix", "entryId")}))
    t.check(d["wsEntryIds"] == [SECOND],
            "the WebSocket commands address that instance, not the other one", json.dumps(d["wsEntryIds"]))

    d = detected({"mode": "loadpoint", "prefix": "evcc_"}, second_first)
    t.check(d["prefix"] == "evcc_" and d["entryId"] == first_entry,
            "registry order does not decide when a prefix is configured", json.dumps({k: d[k] for k in ("prefix", "entryId")}))
    t.check(d["wsEntryIds"] == [first_entry],
            "and the WebSocket commands follow the configured instance", json.dumps(d["wsEntryIds"]))
    t.check(not d["errors"], "no console errors with two instances present", "; ".join(d["errors"])[:200])

    # The registry is probed once. A prefix set afterwards (editor, YAML reload)
    # must still move the entry id along, or the entities come from one
    # installation and forecast/sessions/plan previews from the other.
    page = new_page(browser, 480, 1200)
    errors = open_card(page, port, config={"mode": "loadpoint"}, second=second_last)
    page.evaluate("() => { window.__hass.wsCalls.length = 0; window.__card.setConfig({ mode: 'loadpoint', prefix: 'evcc2_' }); }")
    page.wait_for_timeout(900)
    after = {
        "prefix": page.evaluate("window.__card._getPrefix()"),
        "entryId": page.evaluate("window.__card._entryId"),
        "wsEntryIds": sorted({c.get("entry_id") for c in page.evaluate("window.__hass.wsCalls")
                              if str(c["type"]).startswith("evcc_intg/") and c.get("entry_id")}),
        "probes": len([c for c in page.evaluate("window.__hass.wsCalls") if c["type"] == "config/entity_registry/list"]),
    }
    t.check(after["prefix"] == "evcc2_" and after["entryId"] == SECOND,
            "a prefix configured after the probe re-selects the entry id", json.dumps({k: after[k] for k in ("prefix", "entryId")}))
    t.check(after["wsEntryIds"] == [SECOND], "and the WebSocket commands switch to that entry", json.dumps(after["wsEntryIds"]))
    t.check(after["probes"] == 0, "without a second registry call", str(after["probes"]))
    t.check(not errors, "no console errors across the prefix change", "; ".join(errors)[:200])
    done(page)


def stable_height(browser, port, t):
    """flow, grid and site keep their height while the power moves: a dashboard
    reflows every time a card changes its height. Rows and chips of what the
    installation has stay, without power dimmed; grid and battery change side
    (table) or say the direction (grid mode); the Sankey diagram has a fixed
    height per installation."""
    t.group("stable height - flow, grid, site")
    states = {
        "night":   {"sensor.evcc_pv_power": "0", "sensor.evcc_grid_power": "800", "sensor.evcc_battery_power": "600", "sensor.evcc_home_power": "1400",
                    "sensor.evcc_openwb_charge_power": "0", "sensor.evcc_wp_charge_power": "0"},
        "noon":    {"sensor.evcc_pv_power": "8000", "sensor.evcc_grid_power": "-3000", "sensor.evcc_battery_power": "-2500", "sensor.evcc_home_power": "2500",
                    "sensor.evcc_openwb_charge_power": "0", "sensor.evcc_wp_charge_power": "0"},
        "busy":    {"sensor.evcc_pv_power": "9000", "sensor.evcc_grid_power": "1500", "sensor.evcc_battery_power": "1000", "sensor.evcc_home_power": "800",
                    "sensor.evcc_openwb_charge_power": "11000", "sensor.evcc_wp_charge_power": "2000"},
        "quiet":   {"sensor.evcc_pv_power": "500", "sensor.evcc_grid_power": "0", "sensor.evcc_battery_power": "0", "sensor.evcc_home_power": "500",
                    "sensor.evcc_openwb_charge_power": "0", "sensor.evcc_wp_charge_power": "0"},
    }
    for mode in ("flow", "grid", "site"):
        # grid: grid and battery name the direction, the longer label may wrap
        # their section on a card of about 400 px or less (WebKit's wider
        # glyphs already do at 400 px)
        for width in ((520,) if mode == "grid" else (300, 400)):
            heights = {}
            for name, st in states.items():
                page = new_page(browser, 480, 1400)
                open_card(page, port, mode=mode, set=st, width=width)
                heights[name] = page.evaluate("Math.round(document.querySelector('evcc-card').getBoundingClientRect().height)")
                done(page)
            t.check(len(set(heights.values())) == 1, f"{mode} at {width} px: the same height in every state", json.dumps(heights))

    # the table: idle rows dimmed, grid and battery on the side the power flows
    page = new_page(browser, 480, 1400)
    rows = lambda sec: page.locator(in_card(f".site-section >> nth={sec}")).locator(".site-row").evaluate_all(
        "els => els.map(e => [e.querySelector('.site-row-name').textContent.trim(), e.classList.contains('site-row-idle')])")
    open_card(page, port, mode="site", set=states["noon"])
    out = dict(rows(1))
    t.check(out.get("Einspeisung") is False and any(k.startswith("Batterie laden") for k in out),
            "exporting and charging: grid and battery among the consumers", json.dumps(out))
    t.check(out.get("Ladepunkt") is True and any(k.startswith("openWB") and v for k, v in out.items()),
            "loadpoints without power stay, dimmed", json.dumps(out))
    open_card(page, port, mode="site", set=states["quiet"])
    inn = dict(rows(0))
    t.check(inn.get("Netz") is True and any(k.startswith("Batterie –") and v for k, v in inn.items()),
            "idle grid and battery: in the generation section, dimmed", json.dumps(inn))
    done(page)

    # grid mode: a section of its own for grid and battery
    page = new_page(browser, 480, 1400)
    open_card(page, port, mode="grid", set=states["noon"] | {"sensor.evcc_battery_1_power": "0", "sensor.evcc_battery_1_soc": "0"})
    labels = page.locator(in_card(".s2-section-label")).all_inner_texts()
    t.check([l.upper() for l in labels] == ["ERZEUGUNG", "NETZ & BATTERIE", "VERBRAUCH"], "grid mode: three sections", str(labels))
    stack = page.locator(in_card(".s2-section >> nth=1")).locator(".s2-chip").all_inner_texts()
    t.check(len(stack) == 3 and "Einspeisung" in stack[0] and "entlädt 2.9 kW · 30 %" in stack[1] and "bereit" in stack[2],
            "grid and battery say the direction, each battery too", str(stack))
    t.check(page.locator(in_card(".s2-section >> nth=2")).locator(".s2-chip.s2-idle").count() == 2, "idle loadpoints dimmed")
    open_card(page, port, mode="grid", set=states["night"] | {"sensor.evcc_pv_power": "0"})
    t.check(page.locator(in_card(".s2-pv-badge")).count() == 1, "the solar share badge stays")
    done(page)

    # ha-evcc creates battery_0 to battery_3 up front: an index without values is no battery
    gone = {"sensor.evcc_battery_1_power": "unknown", "sensor.evcc_battery_1_soc": "unknown"}
    page = new_page(browser, 480, 1400)
    open_card(page, port, mode="site", set=states["noon"] | gone)
    names = page.locator(in_card(".site-row-name")).all_inner_texts()
    t.check(not any(n.startswith("Batterie 1") or n.startswith("Batterie 2") for n in names),
            "table: a battery index without values is left out, one battery has no sub-rows", str(names))
    open_card(page, port, mode="grid", set=states["noon"] | gone)
    stack = page.locator(in_card(".s2-section >> nth=1")).locator(".s2-chip").all_inner_texts()
    t.check(len(stack) == 2 and stack[1].startswith("Batterie laden"), "grid mode: one battery chip", str(stack))
    done(page)


def flow_labels(browser, port, t):
    """Flow labels must stay readable when the bands get thin.

    Sankey nodes have a minimum height, so with small values the node centres
    move closer together than the labels are tall and the texts print on top of
    each other. The check is geometric: on each side, no label box may reach
    into the one below it.
    """
    # Everything below a tenth of a kW, on both sides: PV and grid feeding a
    # house, a car, a heating loadpoint (which carries a temperature sub-label)
    # and the home battery (which carries a SoC). pv_power and battery_power
    # have per-device counterparts in the fixture, which the flow block sums up
    # in their place, so those carry the small values as well.
    SMALL = {"sensor.evcc_pv_power": "120", "sensor.evcc_pv_0_power": "50", "sensor.evcc_pv_1_power": "70",
             "sensor.evcc_grid_power": "90", "sensor.evcc_home_power": "70",
             "sensor.evcc_battery_power": "-60", "sensor.evcc_battery_0_power": "-60",
             "sensor.evcc_openwb_charge_power": "0.08", "sensor.evcc_wp_charge_power": "0.03"}
    # Label boxes in SVG user units, per side: producers are the right-aligned
    # texts, consumers the left-aligned ones.
    boxes = """(() => {
      const svg = window.__card.shadowRoot.querySelector('.sankey-wrap svg');
      const by = { end: [], start: [] };
      for (const el of svg.querySelectorAll('text')) {
        const b = el.getBBox();
        (by[el.getAttribute('text-anchor')] ?? []).push({ text: el.textContent.trim(), top: b.y, bottom: b.y + b.height });
      }
      for (const k of Object.keys(by)) by[k].sort((a, b) => a.top - b.top);
      return by; })()"""

    for label, overrides in (("default fixture", None), ("small values", SMALL)):
        t.group(f"flow - label spacing, {label}")
        page = new_page(browser, 480, 1200)
        errors = open_card(page, port, config={"mode": "flow"}, set=overrides)
        got = page.evaluate(boxes)
        for side, name in (("end", "producers"), ("start", "consumers")):
            rows = got[side]
            overlaps = [f'{rows[i]["text"]} / {rows[i + 1]["text"]}'
                        for i in range(len(rows) - 1) if rows[i + 1]["top"] < rows[i]["bottom"]]
            t.check(len(rows) >= 2 and not overlaps and not errors,
                    f"{label}: {name} labels keep their distance",
                    f"{len(rows)} labels, overlapping: {overlaps}; {'; '.join(errors)[:120]}")
        page.locator("#host").screenshot(path=str(OUT / f"flow-{'small' if overrides else 'default'}.png"))
        done(page)


def card_api(browser, port, t):
    """The methods Home Assistant expects on a custom card.

    getCardSize() feeds the masonry layout (one unit is 50 px). Without it HA
    assumes a single row for everything from the compact line to a debug dump.
    The numbers live in CARD_SIZES; the checks pin the contract, not the values:
    never 0, never undefined, larger for a taller mode, and dropping the blocks
    a configuration switches off.
    """
    t.group("cardapi - getCardSize")
    page = new_page(browser, 480, 2400)
    errors = open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]})

    # A rendered card reports its own height. Anything else is an estimate that a
    # configuration can invalidate: `site_details: collapsed` and
    # `stats_period: none` together take a site card from 12 units down to 3, and
    # a card that reports 12 while being 3 tall leaves a gap in the sections grid.
    MEASURED = [
        ({"mode": "site"}, "site, everything shown"),
        ({"mode": "site", "site_details": "collapsed", "stats_period": "none"}, "site, table and footer off"),
        ({"mode": "flow", "site_details": "collapsed", "stats_period": "none"}, "flow, table and footer off"),
        ({"mode": "grid", "stats_period": "none", "size": "medium"}, "grid, scaled up"),
        ({"mode": "loadpoint", "loadpoints": ["openwb"], "size": "medium"}, "a scaled loadpoint"),
        ({"mode": "debug"}, "debug"),
    ]
    sizes = {}
    for cfg, label in MEASURED:
        p2 = new_page(browser, 480, 2400)
        open_card(p2, port, config=cfg)
        real = p2.locator(in_card("ha-card")).bounding_box()["height"] / 50
        size = p2.evaluate("window.__card.getCardSize()")
        sizes[label] = size
        t.check(size >= real - 0.01 and size - real < 1.5,
                f"the reported size matches the rendered height: {label}",
                f"gemeldet={size} real={real:.1f}")
        done(p2)

    # While the translations load, the shadow root holds the loading placeholder,
    # an ha-card of about 70 px. A relayout in that moment must get the estimate,
    # not a measurement of the placeholder.
    ph = page.evaluate("""(() => {
      const c = window.__card;
      c._translationsReady = false; c.shadowRoot.innerHTML = ""; c._render();
      const placeholder = c.shadowRoot.querySelector("ha-card .loading") !== null;
      const during = c.getCardSize();
      const estimate = c._estimatedCardSize();
      c._translationsReady = true; c._lastRenderKey = null; c._render();
      return { placeholder, during, estimate, after: c.getCardSize() };
    })()""")
    t.check(ph["placeholder"] and ph["during"] == ph["estimate"] and ph["estimate"] > 2,
            "the loading placeholder is not measured, the estimate answers instead", json.dumps(ph))
    t.check(sizes["site, table and footer off"] * 2 < sizes["site, everything shown"],
            "a collapsed site card reports a fraction of the full one", json.dumps(sizes))

    # The estimate only has to carry the moment before the first render, but it
    # must not be wildly off either, and it must answer without hass.
    est = page.evaluate("""(() => {
      const out = {};
      for (const [name, cfg] of [
        ["site",           { mode: "site" }],
        ["site collapsed", { mode: "site", site_details: "collapsed", stats_period: "none" }],
        ["flow",           { mode: "flow" }],
        ["loadpoint",      { mode: "loadpoint", loadpoints: ["openwb"] }],
        ["compact",        { mode: "compact" }],
        ["debug",          { mode: "debug" }],
      ]) {
        const c = document.createElement("evcc-card");
        c.setConfig(cfg);
        out[name] = c.getCardSize();
      }
      return out;
    })()""")
    bad = {m: v for m, v in est.items() if not isinstance(v, (int, float)) or v < 1}
    t.check(not bad, "an unrendered card estimates a usable size for every config",
            f"unbrauchbar: {bad}" if bad else json.dumps(est))
    t.check(est["site collapsed"] < est["site"], "the estimate drops the table and the footer when they are off",
            json.dumps(est))
    t.check(est["compact"] < est["loadpoint"], "one loadpoint per card: the compact estimate stays below the loadpoint one",
            json.dumps(est))
    t.check(not errors, "no console errors while sizing", "; ".join(errors)[:200])

    t.group("cardapi - card picker registration")
    entry = page.evaluate("""(() => (window.customCards || []).find(c => c.type === "evcc-card") || null)()""")
    t.check(entry is not None, "the card registers itself in window.customCards", json.dumps(entry))
    if entry:
        missing = [k for k in ("type", "name", "description", "documentationURL") if not entry.get(k)]
        t.check(not missing, "the picker entry carries name, description and a documentation link",
                f"fehlt: {missing}" if missing else entry.get("documentationURL"))
        t.check(entry.get("preview") is True, "the picker renders a live preview", json.dumps(entry.get("preview")))

    # The preview runs on any instance, including one without ha-evcc at all.
    # It must draw the empty state rather than throw, or the picker breaks.
    stub = new_page(browser, 480, 900)
    stub_errors = open_card(stub, port, config={**page.evaluate("window.__card.constructor.getStubConfig()"),
                                                "prefix": "no_evcc_here_"})
    drawn = stub.locator(in_card("ha-card")).count() > 0
    t.check(drawn and not stub_errors, "the stub config renders without any evcc entity present",
            "; ".join(stub_errors)[:200] or f"ha-card={drawn}")
    done(stub)

    stubs = page.evaluate("""(() => { const C = window.__card.constructor, h = window.__hass;
      return { none: C.getStubConfig(), here: C.getStubConfig(h),
               one: C.getStubConfig({ ...h, entities: Object.fromEntries(Object.entries(h.entities).filter(([id]) => !id.includes("_wp_"))),
                                         states: Object.fromEntries(Object.entries(h.states).filter(([id]) => !id.includes("_wp_"))) }),
               off: C.getStubConfig({ ...h, states: { ...h.states, "binary_sensor.evcc_openwb_disabled_in_config":
                                         { ...h.states["binary_sensor.evcc_openwb_disabled_in_config"], state: "on" } } }) }; })()""")
    t.check(stubs["none"] == {"mode": "loadpoint"}, "without hass the stub is the plain loadpoint card", json.dumps(stubs["none"]))
    t.check(stubs["here"] == {"mode": "loadpoint", "loadpoint": "openwb"}, "with several loadpoints a new card starts on the first", json.dumps(stubs["here"]))
    t.check(stubs["one"] == {"mode": "loadpoint"}, "with one loadpoint it is left to the card", json.dumps(stubs["one"]))
    t.check(stubs["off"] == {"mode": "loadpoint", "loadpoint": "wp"}, "a loadpoint disabled in evcc is passed over", json.dumps(stubs["off"]))

    t.group("cardapi - getEntitySuggestion")
    sug = page.evaluate("""(() => {
      const fn = (window.customCards || []).find(c => c.type === "evcc-card")?.getEntitySuggestion;
      if (!fn) return { missing: true };
      const hass = window.__hass;
      return {
        loadpoint: fn(hass, "sensor.evcc_openwb_charge_power"),
        site:      fn(hass, "sensor.evcc_grid_power"),
        foreign:   fn(hass, "sensor.some_other_integration_power"),
        unknown:   fn(hass, "sensor.evcc_openwb_not_a_feature"),
        meter:     fn(hass, "switch.evcc_ex30_repeating_plan_2"),
      };
    })()""")
    t.check(not sug.get("missing"), "the picker entry carries getEntitySuggestion")
    if not sug.get("missing"):
        lp = sug["loadpoint"] or []
        ok_lp = (isinstance(lp, list) and len(lp) >= 1
                 and all(s["config"]["type"] == "custom:evcc-card" and s.get("label") for s in lp)
                 and lp[0]["config"]["mode"] == "loadpoint"
                 and all(s["config"].get("loadpoint") == "openwb" and "loadpoints" not in s["config"] for s in lp))
        t.check(ok_lp, "a loadpoint entity suggests the card with that loadpoint filled in", json.dumps(lp)[:250])
        site = sug["site"] or []
        ok_site = (isinstance(site, list) and len(site) >= 1
                   and {s["config"]["mode"] for s in site} == {"site", "flow"}
                   and all("loadpoints" not in s["config"] for s in site))
        t.check(ok_site, "a site entity suggests the site and flow views", json.dumps(site)[:250])
        t.check(sug["foreign"] is None, "an entity of another integration is not ours", json.dumps(sug["foreign"]))
        t.check(sug["unknown"] is None, "an evcc-looking entity that is no known feature is refused",
                json.dumps(sug["unknown"]))
        # Vehicle entities and named meters have no loadpoint; discovery files
        # them under meters, and they are site data for the picker.
        meter = sug["meter"] or []
        ok_meter = (isinstance(meter, list) and {s["config"]["mode"] for s in meter} == {"site", "flow"}
                    and all("loadpoints" not in s["config"] for s in meter))
        t.check(ok_meter, "a vehicle entity, filed under meters, suggests the site views", json.dumps(meter)[:250])

    # A second installation with its own prefix has to end up in the config.
    second = new_page(browser, 480, 900)
    open_card(second, port, config={"mode": "loadpoint"}, second={"prefix": "evcc2_"})
    pref = second.evaluate("""(() => {
      const fn = (window.customCards || []).find(c => c.type === "evcc-card")?.getEntitySuggestion;
      const hit = fn(window.__hass, "sensor.evcc2_openwb_charge_power");
      return hit ? hit[0].config : null;
    })()""")
    t.check(pref and pref.get("prefix") == "evcc2_", "a second installation carries its prefix into the config",
            json.dumps(pref))
    done(second)

    # Without a prefix the card takes the first entry of the registry, so an
    # entity of `evcc_` listed second has to name its installation too.
    second = new_page(browser, 480, 900)
    open_card(second, port, config={"mode": "loadpoint"}, second={"prefix": "evcc2_", "first": True})
    named = second.evaluate("""async () => {
      const fn  = window.customCards.find(c => c.type === "evcc-card").getEntitySuggestion;
      const out = {};
      for (const [key, id] of [["lp", "sensor.evcc_openwb_charge_power"], ["site", "sensor.evcc_grid_power"]]) {
        const config = fn(window.__hass, id)[0].config;
        const card = document.createElement("evcc-card");
        card.setConfig(config); card.hass = window.__hass; document.body.appendChild(card);
        await new Promise(r => setTimeout(r, 400));
        out[key] = { prefix: config.prefix, shown: card._getPrefix(), entry: card._entryId };
        card.remove();
      }
      return { ...out, plain: window.__card._getPrefix() };
    }""")
    t.check(named["plain"] == "evcc2_" and all(named[k]["prefix"] == "evcc_" and named[k]["shown"] == "evcc_" for k in ("lp", "site")),
            "with two installations a suggestion for evcc_ names it, whichever the registry lists first", json.dumps(named))
    done(second)

    # ha-evcc slugifies the config entry title into the prefix, so a two-word
    # title gives a prefix with an underscore of its own. Cut from the id alone,
    # "my_evcc_openwb_charge_power" would read as prefix "my_" plus loadpoint
    # "evcc_openwb"; the installed prefixes from hass.entities settle it.
    second = new_page(browser, 480, 900)
    open_card(second, port, config={"mode": "loadpoint"}, second={"prefix": "my_evcc_"})
    multi = second.evaluate("""(() => {
      const fn = (window.customCards || []).find(c => c.type === "evcc-card")?.getEntitySuggestion;
      const lp   = fn(window.__hass, "sensor.my_evcc_openwb_charge_power");
      const site = fn(window.__hass, "sensor.my_evcc_grid_power");
      return { lp: lp ? lp[0].config : null, site: site ? site[0].config : null };
    })()""")
    ok_multi = (multi["lp"] and multi["lp"].get("prefix") == "my_evcc_" and multi["lp"].get("loadpoint") == "openwb"
                and multi["site"] and multi["site"].get("prefix") == "my_evcc_" and "loadpoints" not in multi["site"])
    t.check(ok_multi, "a prefix with an underscore of its own is not cut short", json.dumps(multi))
    done(second)

    t.group("cardapi - getGridOptions")
    grid = page.evaluate("""(() => {
      const out = {};
      for (const mode of ["loadpoint","compact","plan","repeatplan","priority","site","flow","grid","stats","battery","optimizer","forecast","debug"]) {
        window.__card.setConfig({ mode, loadpoints: ["openwb"] });
        out[mode] = window.__card.getGridOptions();
      }
      return out;
    })()""")
    # A declared row count fits the card into the 56 px raster of the sections
    # grid. This card's height is not fixed, so too many rows leave an empty area
    # under it and too few let the content run into the card below: no mode may
    # declare rows at all.
    with_rows = {m: g for m, g in grid.items() if {"rows", "min_rows", "max_rows"} & set(g)}
    t.check(not with_rows, "no mode pins itself to a row count", f"mit rows: {with_rows}" if with_rows else "keine")
    bad = {m: g for m, g in grid.items()
           if not (1 <= g.get("min_columns", 1) <= g.get("columns", 12) <= 12)}
    t.check(not bad, "the column limits stay inside the 12 column section",
            f"unbrauchbar: {bad}" if bad else json.dumps(grid["flow"]))
    # The layout editor resizes in steps of three columns; a limit off that
    # raster reads as the next step up for everyone who drags the handle.
    off = {m: g for m, g in grid.items()
           if any(g.get(k, 3) % 3 for k in ("min_columns", "max_columns", "columns") if isinstance(g.get(k, 3), int))}
    t.check(not off, "the column limits sit on the 3 column steps of the layout editor",
            f"daneben: {off}" if off else "alle Vielfache von 3")

    done(page)


def setconfig(browser, port, t):
    """setConfig() rejects a configuration the card cannot render.

    Home Assistant catches the exception and shows its error card with the
    message, which is the only way a typo in the YAML becomes visible: before
    this, an unknown mode fell through to the loadpoint view and an invalid size
    was silently deleted.
    """
    VALID = [
        ({}, "an empty config"),
        ({"mode": "loadpoint", "loadpoints": ["openwb"]}, "a list of one loadpoint from before"),
        ({"mode": "priority", "loadpoints": ["openwb", "wp"]}, "a list of loadpoints in the priority mode"),
        ({"mode": "repeatplan", "repeating_plan_vehicles": ["id7"]}, "a list of one vehicle from before"),
        ({"mode": "flow", "size": "large"}, "a known size"),
        ({"stats_period": "month"}, "a current stats_period"),
        ({"stats_period": "365d"}, "a legacy stats_period"),
        ({"disabled_loadpoints": "dim"}, "a known disabled_loadpoints"),
        ({"stats_exclude_loadpoints": ["wp"]}, "a loadpoint left out of the statistics"),
        ({"loadpoints": "openwb"}, "a single loadpoint as a string"),
        ({"mode": "loadpoint", "loadpoint": "openwb", "no_plan": True, "no_pv": True}, "one loadpoint, no_plan and no_pv as switches"),
        ({"no_plan": ["openwb"], "no_pv": "wp"}, "no_plan and no_pv as lists"),
        ({"prefix": "evcc2_", "language": "en"}, "prefix and language"),
        ({"mode": "vehicle", "vehicle": "ex30", "vehicle_actions": True, "vehicle_device": "none"}, "the vehicle mode options"),
        ({"mode": "vehicle", "vehicle_device": False}, "vehicle_device: false"),
        ({"mode": "vehicle", "vehicles": ["ex30"]}, "a list of one, the shape the mode started with"),
        ({"mode": "vehicle", "vehicle_image": "media-source://media_source/local/ex30.png"}, "a picture from the media library"),
        ({"mode": "vehicle", "vehicle_image_connected": "/local/ex30_lp.png", "vehicle_image_charging": "media-source://media_source/local/ex30.png"},
         "pictures at the charge point and while charging"),
        ({"mode": "vehicle", "vehicle_entities": {"soc": "sensor.a", "location": "none", "actions": ["button.b"]}}, "the entity mapping"),
        ({"slider_steps": {"limit_soc": 5, "smart_cost_limit": 0.01}}, "slider steps"),
        ({"slider_steps": {"smart_cost_limit": "0.005"}}, "a slider step written as a string"),
        ({"slider_steps": {"limit_soc": "5 %"}}, "a slider step with its unit, read like the slider reads it"),
        ({"slider_steps": {"min_soc": None}}, "an empty slider step"),
        ({"mode": "forecast", "sections": ["price", "solar"]}, "forecast sections as a list"),
        ({"mode": "forecast", "sections": "price"}, "a single forecast section"),
    ]
    INVALID = [
        ({"mode": "quatsch"}, "mode", "an unknown mode"),
        ({"mode": "site2"}, "mode: grid", "the former mode name site2, pointing to grid"),
        ({"loadpoints": ["openwb", "wp"]}, "loadpoint: openwb and a card per charge point", "several loadpoints on a card of the default mode"),
        ({"mode": "compact", "loadpoints": ["openwb", "wp"]}, "mode compact shows one charge point", "several loadpoints on a compact card"),
        ({"mode": "plan", "loadpoints": ["wp", "openwb"]}, "loadpoint: wp", "several loadpoints on a plan card, the first one suggested"),
        ({"mode": "repeatplan", "repeating_plan_vehicles": ["ex30", "id7"]}, "vehicle: ex30 and a card per vehicle", "several vehicles on a repeatplan card"),
        ({"size": "huge"}, "size", "an unknown size"),
        ({"mode": "forecast", "sections": ["price", "wind"]}, "sections \"wind\"", "an unknown forecast section"),
        ({"disabled_loadpoints": "maybe"}, "disabled_loadpoints", "an unknown disabled_loadpoints"),
        ({"stats_period": "weekly"}, "stats_period", "an unknown stats_period"),
        ({"stats_exclude_loadpoints": "wp"}, "stats_exclude_loadpoints", "stats_exclude_loadpoints as a string"),
        ({"stats_exclude_loadpoints": [""]}, "stats_exclude_loadpoints", "a blank loadpoint to leave out"),
        ({"prefix": ""}, "prefix", "an empty prefix"),
        ({"prefix": 5}, "prefix", "a numeric prefix"),
        ({"language": ""}, "language", "an empty language"),
        ({"loadpoints": []}, "loadpoints", "an empty loadpoint list"),
        ({"loadpoints": [""]}, "loadpoints", "a blank loadpoint name"),
        ({"loadpoints": 5}, "loadpoints", "a numeric loadpoints"),
        ({"loadpoint": ""}, "loadpoint", "an empty loadpoint"),
        ({"loadpoint": "openwb", "loadpoints": ["wp"]}, "not both", "loadpoint and loadpoints together"),
        ({"no_plan": 5}, "no_plan", "a numeric no_plan"),
        ({"vehicles": []}, "vehicles", "an empty vehicle list"),
        ({"vehicles": ["ex30", "id7"]}, "one vehicle", "several vehicles in one card"),
        ({"vehicle": ""}, "vehicle", "an empty vehicle name"),
        ({"mode": "repeatplan", "vehicle": "ex30", "repeating_plan_vehicles": ["id7"]}, "not both", "vehicle and repeating_plan_vehicles together"),
        ({"vehicle_actions": "yes"}, "vehicle_actions", "vehicle_actions not a boolean"),
        ({"vehicle_devices": {"ex30": "none"}}, "vehicle_devices", "the map of devices per vehicle the mode started with"),
        ({"vehicle_images": {"ex30": "/local/a.png"}}, "vehicle_images", "the map of pictures per vehicle"),
        ({"vehicle_device": 5}, "vehicle_device", "a numeric device"),
        ({"vehicle_image": "javascript:alert(1)"}, "vehicle_image", "a picture with another scheme"),
        ({"vehicle_image_connected": "javascript:alert(1)"}, "vehicle_image_connected", "a picture at the charge point with another scheme"),
        ({"vehicle_image_charging": 5}, "vehicle_image_charging", "a numeric picture while charging"),
        ({"vehicle_entities": {"ex30": {"soc": "sensor.a"}}}, "vehicle_entities", "the mapping per vehicle the mode started with"),
        ({"vehicle_entities": {"soc": "not an entity"}}, "vehicle_entities", "a role that is no entity id"),
        ({"slider_steps": [5]}, "slider_steps", "slider steps as a list"),
        ({"slider_steps": {"limit_soc": 0}}, "slider_steps", "a slider step of 0"),
        ({"slider_steps": {"limit_soc": "fast"}}, "slider_steps", "a slider step that is no number"),
    ]

    t.group("setconfig - invalid configuration is rejected")
    page = new_page(browser, 480, 900)
    errors = open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]})
    probe = """((cfg) => {
      const c = document.createElement("evcc-card");
      try { c.setConfig(cfg); return { threw: false }; }
      catch (e) { return { threw: true, message: String(e && e.message || e) }; }
    })"""
    for cfg, label in VALID:
        r = page.evaluate(probe, cfg)
        t.check(not r["threw"], f"accepted: {label}", r.get("message", "")[:150])
    for cfg, key, label in INVALID:
        r = page.evaluate(probe, cfg)
        ok = r["threw"] and key in r.get("message", "")
        t.check(ok, f"rejected: {label}", r.get("message", "(kein Fehler)")[:150])

    # The rejected config must not have been applied on the way out.
    kept = page.evaluate("""(() => {
      const before = window.__card._config.mode;
      try { window.__card.setConfig({ mode: "quatsch" }); } catch (e) {}
      return { before, after: window.__card._config.mode };
    })()""")
    t.check(kept["before"] == kept["after"], "a rejected config leaves the card on the previous one", json.dumps(kept))
    t.check(not errors, "no console errors", "; ".join(errors)[:200])
    done(page)

    # repeatplan shows one vehicle with `vehicle`, compared without case.
    t.group("setconfig - repeatplan for one vehicle")
    blocks = {}
    # A plan for the id7 as well, so two vehicles have plans.
    id7 = {"switch.evcc_id7_repeating_plan_2": "on"}
    id7_attrs = {"switch.evcc_id7_repeating_plan_2": {"weekdays": [1, 2, 3], "time": "07:30", "soc": 80}}
    for key, cfg, extra in (("all", {}, False), ("one", {"vehicle": "EX30"}, False), ("other", {"vehicle": "id7"}, False),
                            ("two", {}, True), ("two, one", {"vehicle": "id7"}, True)):
        page = new_page(browser, 480, 900)
        errors = open_card(page, port, config={"mode": "repeatplan", **cfg}, set=id7 if extra else None, attrs=id7_attrs if extra else None)
        empty = page.locator(in_card(".empty"))
        blocks[key] = page.locator(in_card(".loadpoint .lp-name")).all_inner_texts() or [empty.inner_text().strip() if empty.count() else "(nothing)"]
        t.check(not errors, f"{key}: no console errors", "; ".join(errors)[:200])
        done(page)
    # Only the EX30 of the mock has a scheduled plan, the id7's stay unavailable.
    t.check(blocks["all"] == ["EX30"], "without a vehicle the only vehicle with plans is drawn", json.dumps(blocks))
    t.check(blocks["one"] == ["EX30"] and blocks["other"] != ["EX30"], "vehicle: EX30 draws that one, vehicle: id7 nothing of the EX30", json.dumps(blocks))
    t.check("ex30, id7" in blocks["two"][0] and len(blocks["two"]) == 1,
            "two vehicles with plans and none picked: the card asks for one and lists them", json.dumps(blocks))
    t.check(len(blocks["two, one"]) == 1 and blocks["two, one"][0] != "EX30" and "ex30" not in blocks["two, one"][0],
            "two vehicles with plans, vehicle: id7 draws only the id7", json.dumps(blocks))


def widths(browser, port, t):
    """Narrow and wide cards: the input panel stays inside the card, no console errors."""
    t.group("widths - responsive layout")
    # 334 px is nine columns of a section, the floor getGridOptions reports as
    # min_columns; below roughly 272 px the card runs over its own edge.
    for w in (334, 650):
        page = new_page(browser, w + 40, 1600)
        errors = open_card(page, port, width=w, config={"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"})
        page.locator(in_card('input[data-entity="number.evcc_openwb_smart_cost_limit"] + button.slider-val')).click(); page.wait_for_timeout(150)
        card, panel = page.locator(in_card("ha-card")).bounding_box(), page.locator(in_card(".slider-edit")).bounding_box()
        inside = panel["x"] >= card["x"] and panel["x"] + panel["width"] <= card["x"] + card["width"] + 0.5
        scroll = page.evaluate("(() => { const c = window.__card.shadowRoot.querySelector('ha-card'); return c.scrollWidth - c.clientWidth; })()")
        page.locator("#host").screenshot(path=str(OUT / f"width-{w}.png"))
        t.check(inside and scroll <= 0 and not errors, f"{w} px: input panel inside the card, no horizontal overflow", f"overflow={scroll}; {'; '.join(errors)[:150]}")
        done(page)


def editor_vehicle_map(browser, port, t):
    """The entity mapping per vehicle: which entity fills a role and which functions
    the card offers. Two ways into it, because Home Assistant loads its own
    selector element on demand: the plain select stands in until it is there, and
    once it is, every role gets HA's entity picker with its search."""
    SERVICE = "sensor.volvo_ex30_reichweite_bis_wartung"
    ROLES   = 14
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "vehicle", "vehicle": "ex30"})

    def mount(config):
        page.evaluate("""async (config) => {
          document.querySelectorAll("evcc-card-editor").forEach(e => e.remove());
          const ed = document.createElement("evcc-card-editor");
          window.__cfg = [];
          ed.addEventListener("config-changed", e => window.__cfg.push(JSON.parse(JSON.stringify(e.detail.config))));
          ed.setConfig(config);
          ed.hass = window.__hass;
          document.body.appendChild(ed);
          await new Promise(r => setTimeout(r, 900));
        }""", config)

    last  = lambda: page.evaluate("window.__cfg.length ? window.__cfg[window.__cfg.length - 1] : {}")
    count = lambda: page.evaluate("window.__cfg.length")
    fld   = lambda sel: page.locator(f"evcc-card-editor {sel}")
    role  = lambda r: fld(f'select[data-vehicle-role][data-role="{r}"]')
    inEd  = lambda js: page.evaluate("() => { const r = document.querySelector('evcc-card-editor').shadowRoot; return (%s); }" % js)

    # --- without HA's selector element: the select stands in ----------------------
    t.group("editor - vehicle mapping, the select that stands in")
    mount({"mode": "vehicle", "vehicle": "ex30"})
    fld('details[data-panel="vehicle_device"] summary').click()
    t.check(fld("[data-vehicle-map]").count() == 1 and role("soc").count() == 0,
            "the mapping of a vehicle is folded away", "")
    fld("[data-vehicle-map]").click(); page.wait_for_timeout(300)
    t.check(fld("select[data-vehicle-role]").count() == ROLES and count() == 0,
            "unfolded: a field per role, and unfolding writes nothing",
            f"{fld('select[data-vehicle-role]').count()} selects, {count()} events")
    auto = role("odometer").locator("option").first.inner_text()
    t.check("sensor.volvo_ex30_kilometerstand" in auto, "the automatic option names the entity the card found by itself", auto)
    opts = inEd("""[...r.querySelectorAll('select[data-vehicle-role][data-role="soc"] option')].map(o => o.value)""")
    t.check("sensor.volvo_ex30_batterie" in opts and "sensor.volvo_ex30_kilometerstand" not in opts and "lock.volvo_ex30_schloss" not in opts,
            "a role is only offered entities that could fill it", json.dumps(opts[:6]))
    groups = inEd("""[...r.querySelectorAll('select[data-vehicle-role][data-role="soc"] optgroup')].map(g => g.label)""")
    t.check(groups[:1] == ["Volvo EX30"] and len(groups) == 2, "the entities of the vehicle's device come first", json.dumps(groups))

    role("odometer").select_option(SERVICE); page.wait_for_timeout(300)
    t.check(last().get("vehicle_entities") == {"odometer": SERVICE},
            "a picked entity writes config.vehicle_entities", json.dumps(last()))
    role("location").select_option("none"); page.wait_for_timeout(300)
    t.check(last().get("vehicle_entities") == {"odometer": SERVICE, "location": "none"},
            "\"do not show\" writes none for that role", json.dumps(last()))
    t.check("2" in fld("[data-vehicle-map]").inner_text(), "the folded mapping says how much is set",
            fld("[data-vehicle-map]").inner_text())
    role("odometer").select_option(""); page.wait_for_timeout(300)
    t.check(last().get("vehicle_entities") == {"location": "none"}, "back to automatic drops the role", json.dumps(last()))

    off = fld('[data-vehicle-role-none][data-role="location"]')
    t.check(off.get_attribute("aria-pressed") == "true", "the button beside the field shows a role switched off", str(off.get_attribute("aria-pressed")))
    off.click(); page.wait_for_timeout(300)
    t.check("vehicle_entities" not in last(), "pressed again it goes back to automatic, and the last role gone the option goes too", json.dumps(last()))
    fld('[data-vehicle-role-none][data-role="soc"]').click(); page.wait_for_timeout(300)
    t.check(last().get("vehicle_entities") == {"soc": "none"}, "and it switches a role off without the select", json.dumps(last()))
    fld('[data-vehicle-role-none][data-role="soc"]').click(); page.wait_for_timeout(300)

    funcs = lambda: inEd("""[...r.querySelectorAll('[data-vehicle-func-remove]')].map(b => b.dataset.entity)""")
    t.check(funcs() == ["button.volvo_ex30_blinken", "button.volvo_ex30_hupen", "button.volvo_ex30_hupen_blinken"],
            "the functions list shows the buttons of the device, the climate ones left out", json.dumps(funcs()))
    free = inEd("""[...r.querySelectorAll('select[data-vehicle-func-add] option')].map(o => o.value)""")
    t.check("button.volvo_ex30_hupen" not in free and "button.volvo_ex30_klimatisierung_starten" in free,
            "what is already listed is not offered again", json.dumps(free[:5]))
    fld('[data-vehicle-func-remove][data-entity="button.volvo_ex30_hupen"]').click(); page.wait_for_timeout(300)
    t.check(last().get("vehicle_entities") == {"actions": ["button.volvo_ex30_blinken", "button.volvo_ex30_hupen_blinken"]}
            and funcs() == ["button.volvo_ex30_blinken", "button.volvo_ex30_hupen_blinken"],
            "removing one writes the list that stays", json.dumps(last()))
    fld('select[data-vehicle-func-add]').select_option("button.volvo_ex30_hupen"); page.wait_for_timeout(300)
    t.check(last()["vehicle_entities"]["actions"] == ["button.volvo_ex30_blinken", "button.volvo_ex30_hupen_blinken", "button.volvo_ex30_hupen"],
            "an added entity goes to the end of the list", json.dumps(last()))

    # --- with HA's selector element: the entity picker and its search -------------
    # Stood in for by an element that keeps what it is given, as the media picker
    # is; what matters is that the card hands it the right entities.
    t.group("editor - vehicle mapping through HA's entity picker")
    mount({"mode": "vehicle", "vehicle": "ex30"})
    fld('details[data-panel="vehicle_device"] summary').click()
    fld("[data-vehicle-map]").click(); page.wait_for_timeout(300)
    page.evaluate("""() => { if (!customElements.get("ha-selector")) customElements.define("ha-selector", class extends HTMLElement {}); }""")
    page.wait_for_timeout(500)
    pick = lambda r: f"""r.querySelector('[data-vehicle-role-pick][data-role="{r}"] ha-selector')"""
    t.check(fld("[data-vehicle-role-pick] ha-selector").count() == ROLES and role("soc").count() == 0
            and count() == 0, "once it is there every role gets the picker and no select stays",
            f"{fld('[data-vehicle-role-pick] ha-selector').count()} pickers, {role('soc').count()} selects, {count()} events")
    got = inEd("""(p => ({ ids: p.selector.entity.include_entities, label: p.label, helper: p.helper,
                           value: p.value ?? null, disabled: !!p.disabled }))(%s)""" % pick("soc"))
    t.check(got["value"] is None and "sensor.volvo_ex30_batterie" in got["ids"]
            and not any(i.startswith(("lock.", "button.")) for i in got["ids"]),
            "the picker is handed exactly the entities that fit the role, and starts empty", json.dumps(got)[:200])
    t.check(got["label"] == "Ladestand" and "sensor.volvo_ex30_batterie" in got["helper"] and not got["disabled"],
            "it is labelled with the role and says underneath what the card takes by itself", json.dumps(got)[:200])

    page.evaluate("""() => { const r = document.querySelector('evcc-card-editor').shadowRoot;
        r.querySelector('[data-vehicle-role-pick][data-role="odometer"] ha-selector')
         .dispatchEvent(new CustomEvent('value-changed', { detail: { value: 'sensor.volvo_ex30_reichweite_bis_wartung' } })); }""")
    page.wait_for_timeout(400)
    t.check(last().get("vehicle_entities") == {"odometer": SERVICE},
            "an entity picked in the picker writes config.vehicle_entities", json.dumps(last()))
    t.check(inEd("%s.value" % pick("odometer")) == SERVICE, "and shows in the field", str(inEd("%s.value" % pick("odometer"))))
    fld('[data-vehicle-role-none][data-role="odometer"]').click(); page.wait_for_timeout(400)
    t.check(last().get("vehicle_entities") == {"odometer": "none"}
            and inEd("!!%s.disabled" % pick("odometer")) is True,
            "switching the role off empties the field and disables it", json.dumps(last()))
    fld('[data-vehicle-role-none][data-role="odometer"]').click(); page.wait_for_timeout(400)
    t.check("vehicle_entities" not in last(), "and back to automatic drops the option", json.dumps(last()))

    page.evaluate("""() => { const r = document.querySelector('evcc-card-editor').shadowRoot;
        r.querySelector('[data-vehicle-func-pick] ha-selector')
         .dispatchEvent(new CustomEvent('value-changed', { detail: { value: 'button.volvo_ex30_klimatisierung_starten' } })); }""")
    page.wait_for_timeout(400)
    t.check(last()["vehicle_entities"]["actions"] == ["button.volvo_ex30_blinken", "button.volvo_ex30_hupen",
                                                             "button.volvo_ex30_hupen_blinken", "button.volvo_ex30_klimatisierung_starten"],
            "a function added through the picker goes to the end of the list", json.dumps(last()))
    free = inEd("""r.querySelector('[data-vehicle-func-pick] ha-selector').selector.entity.include_entities""")
    t.check(not any(f in free for f in last()["vehicle_entities"]["actions"]),
            "the functions already listed stay out of the picker", json.dumps(free[:5]))

    mount({"mode": "vehicle", "vehicle": "ex30", "vehicle_entities": {"soc": "sensor.volvo_ex30_batterie"}})
    fld('details[data-panel="vehicle_device"] summary').click()
    fld("[data-vehicle-map]").click(); page.wait_for_timeout(400)
    t.check(inEd("%s.value" % pick("soc")) == "sensor.volvo_ex30_batterie" and count() == 0,
            "a configured mapping shows up in its field, unchanged", str(inEd("%s.value" % pick("soc"))))
    done(page)


def editor_focus(browser, port, t):
    """The parts below the form are built anew on a change. The focus stays on the
    control that was used, or goes to its neighbour when that control is gone,
    with the config handed back at once, a little later, or not at all."""
    t.group("editor - keyboard focus in the vehicle section")
    page = new_page(browser, 480, 2400)
    open_card(page, port, config={"mode": "vehicle", "vehicle": "ex30"})

    def mount(config, back):
        page.evaluate("""async ([config, back]) => {
          document.querySelectorAll("evcc-card-editor").forEach(e => e.remove());
          const ed = document.createElement("evcc-card-editor");
          window.__cfg = [];
          ed.addEventListener("config-changed", e => {
            const c = JSON.parse(JSON.stringify(e.detail.config)); window.__cfg.push(c);
            if (back === "sync") ed.setConfig(c);
            if (back === "later") Promise.resolve().then(() => ed.setConfig(c));
          });
          ed._vehicleMapOpen = true;
          ed._panelsOpen = { vehicle_device: true, vehicle_images: true };
          ed.setConfig(config);
          ed.hass = window.__hass;
          document.body.appendChild(ed);
          await new Promise(r => setTimeout(r, 500));
        }""", [config, back])

    last = lambda: page.evaluate("window.__cfg.length ? window.__cfg[window.__cfg.length - 1] : {}")
    fld  = lambda sel: page.locator(f"evcc-card-editor {sel}")
    at   = lambda sel: page.evaluate("""s => !!document.querySelector('evcc-card-editor').shadowRoot.activeElement?.matches(s)""", sel)
    now  = lambda: page.evaluate("""() => document.querySelector('evcc-card-editor').shadowRoot.activeElement?.outerHTML.slice(0, 160) ?? "nothing" """)
    base = {"mode": "vehicle", "vehicle": "ex30", "vehicle_image": "/local/a.png"}
    REMOVE = lambda n: f'[data-vehicle-func-remove][data-entity="button.volvo_ex30_{n}"]'

    for back in ("sync", "later", "none"):
        for sel, value in (("select[data-vehicle-device]", "none"), ('select[data-vehicle-role][data-role="soc"]', "none"),
                           ("select[data-vehicle-func-add]", "button.volvo_ex30_klimatisierung_starten")):
            mount(base, back)
            fld(sel).focus(); fld(sel).select_option(value); page.wait_for_timeout(50)
            t.check(last() and at(sel), f"{back}: {sel} keeps the focus", now())
        for sel in ('[data-vehicle-role-none][data-role="soc"]', "[data-vehicle-map]"):
            mount(base, back)
            fld(sel).focus(); page.keyboard.press("Enter"); page.wait_for_timeout(50)
            t.check(at(sel), f"{back}: {sel} keeps the focus", now())

        mount(base, back)
        fld(REMOVE("blinken")).focus()
        for gone, then in (("blinken", REMOVE("hupen")), ("hupen", REMOVE("hupen_blinken")), ("hupen_blinken", "[data-vehicle-func-add]")):
            page.keyboard.press("Enter"); page.wait_for_timeout(50)
            t.check(at(then), f"{back}: {gone} removed, the focus goes on to {then}", now())
        mount(base, back)
        fld(REMOVE("hupen_blinken")).focus(); page.keyboard.press("Enter"); page.wait_for_timeout(50)
        t.check(at(REMOVE("hupen")), f"{back}: the end of the list removed, the focus goes to the one before", now())

        IMAGE, CLEAR = 'input[data-vehicle-image="vehicle_image"]', '[data-vehicle-image-clear="vehicle_image"]'
        mount(base, back)
        fld(CLEAR).focus(); page.keyboard.press("Enter"); page.wait_for_timeout(50)
        t.check("vehicle_image" not in last() and at(IMAGE), f"{back}: a removed picture hands the focus to its field", now())
        mount(base, back)
        fld(CLEAR).click(); page.wait_for_timeout(50)
        t.check("vehicle_image" not in last() and not at(IMAGE), f"{back}: removed with the pointer it does not, no keyboard comes up", now())

        # Tab: the change comes while the focus is moving.
        mount(base, back)
        fld(IMAGE).focus(); fld(IMAGE).fill("/local/b.png"); page.keyboard.press("Tab"); page.wait_for_timeout(50)
        t.check(last().get("vehicle_image") == "/local/b.png" and at(CLEAR), f"{back}: Tab out of a changed path arrives at the next control", now())
        mount(base, back)
        fld(IMAGE).focus(); fld(IMAGE).fill("/local/b.png"); page.keyboard.press("Shift+Tab"); page.wait_for_timeout(50)
        t.check(last().get("vehicle_image") == "/local/b.png" and at("summary"), f"{back}: and Shift+Tab at the one before", now())

    # A path that fills an empty picture: the title of the panel follows.
    mount({"mode": "vehicle", "vehicle": "ex30"}, "sync")
    fld('input[data-vehicle-image="vehicle_image"]').fill("/local/b.png"); page.keyboard.press("Tab"); page.wait_for_timeout(50)
    title = fld('details[data-panel="vehicle_images"] > summary').inner_text()
    t.check(re.search(r"\(1 \w+\)$", title), "the render that waited still comes", title)

    # A render nobody asked for takes nothing from elsewhere.
    mount(base, "none")
    page.evaluate("""() => { const i = document.createElement("input"); i.id = "outside"; document.body.appendChild(i); i.focus();
                             document.querySelector("evcc-card-editor")._render(); }""")
    t.check(page.evaluate("document.activeElement.id") == "outside", "a focus outside the editor stays there", "")
    fld('ha-form [data-name="title"]').focus()
    page.evaluate("document.querySelector('evcc-card-editor')._render()")
    t.check(at("ha-form") or at('[data-name="title"]'), "a focus in HA's form stays there", now())

    # HA's pickers are built anew as well and get it back through focus().
    page.evaluate("""() => customElements.define("ha-selector", class extends HTMLElement {
      connectedCallback() { this.tabIndex = 0; } })""")
    mount(base, "sync")
    for slot, value in (('[data-vehicle-role-pick][data-role="odometer"]', "sensor.volvo_ex30_reichweite_bis_wartung"),
                        ("[data-vehicle-func-pick]", "button.volvo_ex30_klimatisierung_starten")):
        fld(f"{slot} > ha-selector").focus()
        fld(f"{slot} > ha-selector").evaluate("(p, value) => p.dispatchEvent(new CustomEvent('value-changed', { detail: { value } }))", value)
        t.check(at(f"{slot} > ha-selector"), f"the picker in {slot} keeps the focus", now())
    done(page)

    # HA's entity picker ignores focus(), and its button comes a moment later.
    page = new_page(browser, 480, 2400)
    open_card(page, port, config={"mode": "vehicle", "vehicle": "ex30"})
    page.evaluate("""() => { customElements.define("x-picker", class extends HTMLElement {
        connectedCallback() { setTimeout(() => { this.attachShadow({ mode: "open" }).innerHTML = "<div><button>pick</button></div>"; }, 120); } });
      customElements.define("ha-selector", class extends HTMLElement {
        connectedCallback() { if (!this.shadowRoot) this.attachShadow({ mode: "open" }).innerHTML = "<x-picker></x-picker>"; }
        focus() {} }); }""")
    SLOT = '[data-vehicle-role-pick][data-role="odometer"] > ha-selector'
    pick = lambda: page.evaluate("""(sel) => { const p = document.querySelector("evcc-card-editor").shadowRoot.querySelector(sel);
      p.shadowRoot.firstChild.shadowRoot.querySelector("button").focus();
      p.dispatchEvent(new CustomEvent("value-changed", { detail: { value: "sensor.volvo_ex30_reichweite_bis_wartung" } })); }""", SLOT)
    mount(base, "sync"); pick(); page.wait_for_timeout(400)
    t.check(at(SLOT), "a picker that ignores focus(): its button gets it", now())
    mount(base, "sync"); pick(); page.evaluate("document.querySelector('evcc-card-editor')._render()"); page.wait_for_timeout(400)
    t.check(at(SLOT), "also with another render before the button is there", now())
    mount(base, "sync"); pick(); fld("[data-vehicle-map]").focus(); page.wait_for_timeout(400)
    t.check(at("[data-vehicle-map]"), "a focus that went on meanwhile is left alone", now())
    mount(base, "sync"); pick(); page.evaluate("document.querySelector('evcc-card-editor').remove()"); page.wait_for_timeout(400)
    t.check(page.evaluate("document.activeElement === document.body"), "an editor closed meanwhile asks for nothing", "")
    done(page)


def editor_instances(browser, port, t):
    """With two ha-evcc entries the editor offers the instance; with one it does not."""
    t.group("editor - instance selection")

    def mount(page, config):
        page.evaluate("""async (config) => {
          document.querySelectorAll("evcc-card-editor").forEach(e => e.remove());
          const ed = document.createElement("evcc-card-editor");
          window.__cfg = [];
          ed.addEventListener("config-changed", e => window.__cfg.push(JSON.parse(JSON.stringify(e.detail.config))));
          ed.setConfig(config);
          ed.hass = window.__hass;
          document.body.appendChild(ed);
          await new Promise(r => setTimeout(r, 900));
        }""", config)
    last = lambda page: page.evaluate("window.__cfg.length ? window.__cfg[window.__cfg.length - 1] : {}")
    opts = lambda page: page.evaluate("""() => { const s = document.querySelector('evcc-card-editor').shadowRoot.querySelector('ha-form [data-name=prefix]');
      return s ? [...s.options].map(o => o.value) : null; }""")

    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint"})
    mount(page, {"mode": "loadpoint"})
    t.check(opts(page) is None, "one ha-evcc entry: no instance field", json.dumps(opts(page)))
    done(page)

    page = new_page(browser, 480, 1400)
    open_card(page, port, config={"mode": "loadpoint"}, second={"prefix": "evcc_demo_"})
    mount(page, {"mode": "loadpoint", "loadpoints": ["openwb"]})
    t.check(opts(page) == ["evcc_", "evcc_demo_"], "two entries: the instance field lists both prefixes", json.dumps(opts(page)))
    sel = page.locator('evcc-card-editor ha-form [data-name="prefix"]')
    sel.select_option("evcc_demo_"); page.wait_for_timeout(200)
    got = last(page)
    t.check(got.get("prefix") == "evcc_demo_" and "loadpoints" not in got,
            "picking the second instance writes its prefix and clears the loadpoint filter", json.dumps(got))
    t.check(page.evaluate("document.querySelector('evcc-card-editor').shadowRoot.querySelector('ha-form [data-name=prefix]').value") == "evcc_demo_",
            "the field keeps the selection after the re-render")
    page.locator('evcc-card-editor ha-form [data-name="prefix"]').select_option("evcc_"); page.wait_for_timeout(200)
    got = last(page)
    t.check("prefix" not in got, "picking the first instance drops the prefix again (auto-detection)", json.dumps(got))
    mount(page, {"mode": "loadpoint", "prefix": "evcc_demo_"})
    t.check(page.evaluate("document.querySelector('evcc-card-editor').shadowRoot.querySelector('ha-form [data-name=prefix]').value") == "evcc_demo_",
            "a configured prefix is preselected")
    # The loadpoints the statistics leave out are names of the old instance too.
    mount(page, {"mode": "stats", "stats_exclude_loadpoints": ["wp"]})
    sel.select_option("evcc_demo_"); page.wait_for_timeout(200)
    got = last(page)
    t.check(got.get("prefix") == "evcc_demo_" and "stats_exclude_loadpoints" not in got and got.get("mode") == "stats",
            "an instance switch clears the loadpoints the statistics leave out", json.dumps(got))
    # So is the vehicle, and with it everything set for it.
    mount(page, {"mode": "vehicle", "vehicle": "ex30", "vehicle_device": "none", "vehicle_image": "/local/a.png", "vehicle_image_connected": "/local/b.png",
                 "vehicle_image_charging": "/local/c.png", "vehicle_entities": {"lock": "lock.volvo_ex30_schloss"}, "vehicle_actions": True, "title": "Auto"})
    sel.select_option("evcc_demo_"); page.wait_for_timeout(200)
    got = last(page)
    t.check(got == {"mode": "vehicle", "prefix": "evcc_demo_", "vehicle_actions": True, "title": "Auto"},
            "an instance switch clears the vehicle and what was set for it", json.dumps(got))
    done(page)


def morph(browser, port, t):
    """A render morphs the live DOM instead of replacing it: elements that are
    still rendered keep their identity, and with it focus, hover, a running
    animation, the chart tooltip and their listeners; only what is new is
    inserted and wired, only what is gone is removed."""
    t.group("morph - a render keeps the elements that stay")
    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"})
    page.evaluate("""() => {
      window.__push = (mut) => {
        const st = { ...window.__hass.states };
        if (mut) mut(st);
        window.__hass.states = st;
        window.__card.hass = { ...window.__hass, states: st };
      };
    }""")
    ident = lambda: page.evaluate("""() => { const r = window.__card.shadowRoot; window.__ids = window.__ids || new Map();
        const sels = ['ha-card', '.power-value', '.soc-fill', 'button.mode-btn[data-value="now"]', 'input[data-entity="number.evcc_openwb_limit_soc"]', '.lp-badge'];
        return sels.map(s => { const el = r.querySelector(s); const known = window.__ids.get(s); window.__ids.set(s, el); return [s, !!el, known === el]; }); }""")
    ident()
    # A value change: the power text moves, nothing else.
    page.evaluate("""() => window.__push(st => { const id = 'sensor.evcc_openwb_charge_power'; st[id] = { ...st[id], state: '4.2' }; })""")
    page.wait_for_timeout(600)
    same = ident()
    power = page.evaluate("window.__card.shadowRoot.querySelector('.power-value').textContent.trim()")
    t.check(all(found and kept for _, found, kept in same), "a value change keeps every element in place", json.dumps(same))
    t.check(power.startswith("4.2"), "and the changed value is in the old element", power)

    # Focus survives, so does the keyboard position.
    page.locator(in_card('button.mode-btn[data-value="now"]')).focus()
    page.evaluate("""() => window.__push(st => { const id = 'sensor.evcc_openwb_charge_power'; st[id] = { ...st[id], state: '4.3' }; })""")
    page.wait_for_timeout(600)
    focused = page.evaluate("window.__card.shadowRoot.activeElement?.dataset.value")
    t.check(focused == "now", "a focused button keeps the focus through an update", str(focused))

    # Listeners are bound once: three renders, one click, one service call.
    page.evaluate("""() => { for (let i = 0; i < 3; i++) { window.__card._lastRenderKey = null; window.__card._render(); } window.__hass.serviceCalls.length = 0; }""")
    page.locator(in_card('button.mode-btn[data-value="off"]')).click(); page.wait_for_timeout(200)
    calls = page.evaluate("window.__hass.serviceCalls.filter(c => c.domain === 'select').length")
    t.check(calls == 1, "after three renders a click fires its handler once", f"{calls} select_option call(s)")

    # Structure: the remaining time appears and disappears with charging, the
    # badge next to it stays the same element and reads the new state.
    badge_before = page.evaluate("window.__card.shadowRoot.querySelector('.lp-badge')")
    page.evaluate("""() => window.__push(st => {
      const c = 'binary_sensor.evcc_openwb_charging'; st[c] = { ...st[c], state: 'off' };
    })""")
    page.wait_for_timeout(600)
    r = page.evaluate("""() => { const r = window.__card.shadowRoot;
      return { remaining: !!r.querySelector('.lp-remaining'), badge: r.querySelector('.lp-badge')?.className, connected: r.querySelector('.lp-badge')?.dataset.moreInfo }; }""")
    t.check(not r["remaining"] and "connected" in (r["badge"] or "") and r["connected"] == "binary_sensor.evcc_openwb_connected",
            "charging off: the remaining time leaves, the badge switches to connected", json.dumps(r))
    page.evaluate("""() => window.__push(st => {
      const c = 'binary_sensor.evcc_openwb_charging'; st[c] = { ...st[c], state: 'on' };
    })""")
    page.wait_for_timeout(600)
    r = page.evaluate("""() => { const r = window.__card.shadowRoot; const h = r.querySelector('.lp-header');
      return { order: [...h.children].map(e => e.className.split(' ')[0]), badge: r.querySelector('.lp-badge')?.className }; }""")
    t.check(r["order"] == ["lp-name", "lp-remaining", "lp-badge"] and "charging" in r["badge"],
            "charging on: the remaining time is inserted before the badge, in order", json.dumps(r))
    # A newly inserted element gets its listeners: the remaining time opens more-info.
    page.evaluate("() => { window.__moreInfo = []; window.__card.addEventListener('hass-more-info', e => window.__moreInfo.push(e.detail.entityId)); }")
    page.locator(in_card(".lp-remaining")).click(force=True); page.wait_for_timeout(50)
    t.check(page.evaluate("window.__moreInfo") == ["sensor.evcc_openwb_charge_remaining_duration"],
            "an element inserted by the morph is wired like any other", json.dumps(page.evaluate("window.__moreInfo")))

    # The rendered DOM equals what a plain innerHTML assignment would produce.
    diff = page.evaluate("""() => { const c = window.__card, r = c.shadowRoot;
      const live = r.innerHTML;
      const tpl = document.createElement('template');
      const orig = c.shadowRoot; // render the same markup fresh into a detached host
      const host = document.createElement('div'); const sr = host.attachShadow({ mode: 'open' });
      const saved = c.shadowRoot;
      // reuse the card's renderer on a scratch root: swap the root, render, swap back
      Object.defineProperty(c, 'shadowRoot', { value: sr, configurable: true });
      c._lastRenderKey = null; c._renderNow();
      Object.defineProperty(c, 'shadowRoot', { value: saved, configurable: true });
      const norm = s => s.replace(/\\s+/g, ' ').replace(/ data-morph-keep/g, '');
      return norm(sr.innerHTML) === norm(live) ? null : { live: norm(live).slice(0, 200), fresh: norm(sr.innerHTML).slice(0, 200) }; }""")
    t.check(diff is None and not errors, "the morphed DOM equals a fresh render of the same markup", json.dumps(diff)[:300] if diff else "; ".join(errors)[:200])
    done(page)

    # The chart tooltip is written at runtime and marked to be left alone.
    t.group("morph - the chart tooltip survives")
    page = new_page(browser, 480, 1200)
    open_card(page, port, mode="stats")
    page.locator(in_card(".evcc-bar")).first.hover(); page.wait_for_timeout(100)
    shown = page.evaluate("() => { const tt = window.__card.shadowRoot.querySelector('.evcc-chart-tooltip'); return !tt.hidden && tt.textContent.length > 0; }")
    page.evaluate("() => { window.__card._lastRenderKey = null; window.__card._render(); }")
    still = page.evaluate("() => { const tt = window.__card.shadowRoot.querySelector('.evcc-chart-tooltip'); return !tt.hidden && tt.textContent.length > 0; }")
    t.check(shown and still, "an open tooltip stays open through a render", f"before={shown} after={still}")
    done(page)


def keyboard(browser, port, t):
    """Every clickable element is reachable with Tab and fires on Enter or Space;
    without a language from HA the card and the editor fall back to English."""
    t.group("keyboard - focus and activation")
    NON_NATIVE = "[data-more-info], [data-action], [data-lp-current-toggle], [data-lp-smart-cost-open]"
    unreachable = lambda page: page.evaluate("""(sel) => [...window.__card.shadowRoot.querySelectorAll(sel)]
        .filter(el => !el.matches('button, input, select, textarea, a[href]'))
        .filter(el => el.getAttribute('tabindex') !== '0' || el.getAttribute('role') !== 'button')
        .map(el => el.tagName + (el.className.baseVal ?? el.className ? '.' + (el.className.baseVal ?? el.className) : '')).slice(0, 5)""", NON_NATIVE)
    hook = "() => { window.__moreInfo = []; window.__card.addEventListener('hass-more-info', e => window.__moreInfo.push(e.detail.entityId)); }"

    for mode in ("loadpoint", "site", "flow", "battery", "grid"):
        page = new_page(browser, 480, 1600)
        errors = open_card(page, port, mode=mode)
        left = unreachable(page)
        t.check(not left and not errors, f"{mode}: every non-native click target is focusable with the button role", f"unreachable: {left}; {'; '.join(errors)[:100]}")
        done(page)

    # Enter and Space on a focused more-info row fire the event a click would
    # (the site view has them as plain divs; the loadpoint view uses buttons).
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="site")
    page.evaluate(hook)
    row = page.locator(in_card("div[data-more-info]")).first
    row.focus(); page.keyboard.press("Enter"); page.keyboard.press(" ")
    fired = page.evaluate("window.__moreInfo")
    t.check(len(fired) == 2 and all(fired), "site: Enter and Space on a focused row open more-info", json.dumps(fired))
    done(page)

    # The SVG nodes of the flow view are focusable too, and the site toggle folds on Space.
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="flow")
    page.evaluate(hook)
    page.locator(in_card("g[data-more-info]")).first.focus(); page.keyboard.press("Enter")
    t.check(len(page.evaluate("window.__moreInfo")) == 1, "flow: Enter on a focused SVG node opens more-info", json.dumps(page.evaluate("window.__moreInfo")))
    shown = lambda: page.evaluate("(() => { const el = window.__card.shadowRoot.querySelector('.site-table'); return el ? getComputedStyle(el).display !== 'none' : null; })()")
    before = shown()
    page.locator(in_card(".sankey-wrap")).focus(); page.keyboard.press(" "); page.wait_for_timeout(200)
    t.check(before is not None and shown() != before, "flow: Space on the focused graphic folds the table", f"{before} -> {shown()}")
    done(page)

    # An element that stays while the entity behind it goes: no button, no
    # tab stop, no event without an entity, and all of it back with the entity.
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="site")
    got = page.evaluate("""async () => { const c = window.__card, host = c.shadowRoot.querySelector(".card-content"), out = [];
      const now = c._renderNow; let row = true;
      c.addEventListener("hass-more-info", e => out.push(e.detail.entityId ?? "no entity"));
      const styles = c._styleTag; c._styleTag = function () { return styles.call(this) + `<p class="probe"${row ? ' data-more-info="sensor.evcc_pv_power"' : ""}>x</p>`; };
      const el = () => c.shadowRoot.querySelector("p.probe"), seen = () => [el().getAttribute("role"), el().getAttribute("tabindex")].join();
      c._render(); const first = el(); out.push(seen()); el().click();
      row = false; c._render(); out.push(seen()); el().click();
      row = true;  c._render(); out.push(seen()); el().click();
      out.push(first === el()); return out; }""")
    t.check(got == ["button,0", "sensor.evcc_pv_power", ",", "button,0", "sensor.evcc_pv_power", True],
            "an element without its entity is no button any more, and one again with it", json.dumps(got))
    done(page)

    t.group("keyboard - language fallback")
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="loadpoint")
    label = lambda: page.locator(in_card('button.mode-btn[data-value="off"] .mode-label')).first.inner_text().strip()
    t.check(label() == "Aus", "with hass.language de the card is German", label())
    page.evaluate("() => { const c = window.__card; c.hass = { ...window.__hass, language: undefined, locale: {} }; c._lastRenderKey = null; c._render(); }")
    page.wait_for_timeout(200)
    t.check(label() == "Off", "without a language from HA the card falls back to English", label())
    done(page)

    # The chart labels of the statistics follow the same rule: the year scope
    # prints month names, and without a language from HA they are English.
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="stats")
    months = lambda: page.evaluate("""() => { const c = window.__card; c._statsScope = 'year'; c._lastRenderKey = null; c._render();
        return [...c.shadowRoot.querySelectorAll('.evcc-chart-wrap text')].map(t => t.textContent.trim()); }""")
    de = months()
    t.check("Dez" in de or "Mär" in de, "stats: with hass.language de the month labels are German", json.dumps(de)[:120])
    page.evaluate("() => { const c = window.__card; c.hass = { ...window.__hass, language: undefined, locale: {} }; }")
    page.wait_for_timeout(200)
    en = months()
    t.check(("Dec" in en or "Mar" in en) and "Dez" not in en, "stats: without a language from HA the month labels are English", json.dumps(en)[:120])
    t.check(page.evaluate("window.__card._statsLang()") == "en", "stats: _statsLang() falls back to en")
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="loadpoint")
    ed = page.evaluate("""async () => {
      const ed = document.createElement('evcc-card-editor'); ed.setConfig({ mode: 'loadpoint' });
      ed.hass = { ...window.__hass, language: undefined, locale: {} }; document.body.appendChild(ed);
      await new Promise(r => setTimeout(r, 700));
      return ed.shadowRoot.querySelector('ha-form [data-label-for=mode]')?.textContent.trim();
    }""")
    t.check(ed == "Mode", "without a language from HA the editor falls back to English", str(ed))
    done(page)


def escaping(browser, port, t):
    """Names from HA and from evcc reach the DOM as text, never as markup.

    Loadpoint and vehicle titles, device titles, units and the currency are all
    free text in an evcc/HA configuration, and the card builds its DOM from
    template literals. Every case below puts a payload into one of those and
    asserts that the card renders it verbatim and creates no element from it.
    """
    TEXT = 'Garage <img src=x onerror="window.__xss=1">'
    ATTR = 'Zoe" onmouseover="window.__xss=1'
    # (name, config, open_card kwargs, selector whose text has to carry the payload)
    CASES = [
        ("card title",       {"mode": "loadpoint", "loadpoints": ["openwb"], "title": TEXT}, {}, ".lp-name"),
        ("vehicle title",    {"mode": "loadpoint", "loadpoints": ["openwb"]},
         {"attrs": {"select.evcc_openwb_vehicle_name": {"vehicle": {"name": TEXT}}}}, ".vehicle-pick"),
        ("charge power unit", {"mode": "loadpoint", "loadpoints": ["openwb"]},
         {"attrs": {"sensor.evcc_openwb_charge_power": {"unit_of_measurement": TEXT}}}, ".power-value"),
        # A unit per kWh is read as a currency and shown with the value (fmtPrice).
        ("session price unit", {"mode": "loadpoint", "loadpoints": ["openwb"]},
         {"attrs": {"sensor.evcc_openwb_session_price_per_kwh": {"unit_of_measurement": TEXT + "/kWh"}}}, ".session-block"),
        ("loadpoint title",  {"mode": "site"},
         {"attrs": {"select.evcc_openwb_mode": {"loadpoint_title": TEXT}}}, ".site-table"),
        ("pv device title",  {"mode": "site"},
         {"attrs": {"sensor.evcc_pv_1_power": {"title": TEXT}}}, ".site-block"),
        # The stats show no session names; their currency comes from the unit
        # of the grid tariff (the forecast is not asked for, see _statsCurrency).
        ("stats currency",   {"mode": "stats"},
         {"attrs": {"sensor.evcc_tariff_grid": {"unit_of_measurement": TEXT + "/kWh"}}}, ".stats"),
        ("config dump",      {"mode": "debug", "title": TEXT}, {}, ".debug-yaml"),
        # An attribute payload: the vehicle ids become <option value="…">.
        ("vehicle option id", {"mode": "plan", "loadpoints": ["openwb"]},
         {"attrs": {"select.evcc_openwb_vehicle_name": {"options": ["null", "db:18", ATTR]}}}, ".plan-vehicle-select"),
    ]

    t.group("escaping - untrusted names stay text")
    for name, config, kwargs, sel in CASES:
        payload = ATTR if name == "vehicle option id" else TEXT
        page = new_page(browser, 480, 1800)
        errors = open_card(page, port, config=config, **kwargs)
        injected = page.evaluate("""() => {
            const r = window.__card.shadowRoot;
            return { nodes: r.querySelectorAll('img, script, [onerror], [onmouseover]').length,
                     flag: window.__xss ?? null,
                     text: r.textContent,
                     html: r.innerHTML }; }""")
        where = page.locator(in_card(sel))
        shown = payload in (where.first.inner_text() if where.count() else "") \
                or payload in injected["text"] \
                or (name == "vehicle option id" and payload in page.evaluate(
                    "() => [...window.__card.shadowRoot.querySelectorAll('option')].map(o => o.value).join('|')"))
        t.check(injected["nodes"] == 0 and injected["flag"] is None and shown and not errors,
                f"{name}: rendered as text, no element created",
                f"nodes={injected['nodes']} flag={injected['flag']} shown={shown}; {'; '.join(errors)[:120]}")
        done(page)


def unit(browser, port, t):
    """Pure functions from src/utils, executed in node.

    No browser is involved (the signature is the one every group has). Each file
    runs on its own so a failure names the module it came from; node's junit
    reporter gives one testcase per `test()`, which is fed into the same report
    as the browser checks.
    """
    files = sorted((ROOT / "test" / "unit").glob("*.test.mjs"))
    if not files:
        t.group("unit - pure functions")
        t.fail("unit test files found", f"none in {ROOT / 'test/unit'}")
        return
    for f in files:
        t.group(f"unit - {f.stem.replace('.test', '')}")
        try:
            p = subprocess.run(["node", "--test", "--test-reporter=junit", str(f)],
                               cwd=str(ROOT), capture_output=True, text=True, timeout=120)
        except FileNotFoundError:
            t.fail("node available for the unit tests", "node not found in PATH")
            return
        except subprocess.TimeoutExpired:
            t.fail(f"{f.name} completes", "timed out after 120 s")
            continue
        try:
            cases = list(ET.fromstring(p.stdout).iter("testcase"))
        except ET.ParseError as e:
            t.fail(f"{f.name} reports junit", f"{e}; stdout={p.stdout[:150]} stderr={p.stderr[:150]}")
            continue
        for c in cases:
            failure = c.find("failure")
            detail = "" if failure is None else (failure.get("message") or failure.text or "").strip()
            t.check(failure is None, c.get("name", "?"), " ".join(detail.split())[:300])
        if not cases:
            t.fail(f"{f.name} contains tests", f"no testcase in the report; stderr={p.stderr[:200]}")


def hints(browser, port, t):
    """The chips under the loadpoint header, as in evcc's vehicle status: the
    charge plan (start, running until, late) and the minimum charge, plus the
    PV and phase timers, which show only while there is time to count down.
    The fixture clock stands at 2026-09-18 13:00 Europe/Berlin."""
    chips = lambda page: page.evaluate("""() => [...window.__card.shadowRoot.querySelectorAll('.lp-action-chip')]
        .filter(c => !c.hidden).map(c => c.className.replace('lp-action-chip', '').trim() + ': ' + c.textContent.trim().replace(/\\s+/g, ' '))""")
    plan = lambda page: [c for c in chips(page) if c.startswith("plan")]
    # Changes states on the open card, as HA does with an update.
    update = lambda page, st: page.evaluate("""(set) => { const st = { ...window.__hass.states };
        for (const [id, v] of Object.entries(set)) st[id] = { ...st[id], state: v };
        window.__hass.states = st; window.__card.hass = { ...window.__hass, states: st }; }""", st)
    lp = {"mode": "loadpoint", "loadpoints": ["openwb"]}
    planned = {"sensor.evcc_openwb_plan_projected_start": "2026-09-19T02:00:00+02:00",
               "sensor.evcc_openwb_plan_projected_end":   "2026-09-19T06:30:00+02:00",
               "sensor.evcc_openwb_effective_plan_time":  "2026-09-19T07:00:00+02:00"}
    running = {"binary_sensor.evcc_openwb_plan_active": "on",
               "sensor.evcc_openwb_plan_projected_start": "2026-09-18T12:00:00+02:00",
               "sensor.evcc_openwb_plan_projected_end":   "2026-09-18T16:30:00+02:00",
               "sensor.evcc_openwb_effective_plan_time":  "2026-09-18T17:00:00+02:00"}

    t.group("hints - charge plan")
    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, config=lp)
    t.check(plan(page) == [], "no plan: no plan chip", str(chips(page)))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set=planned)
    got = plan(page)
    t.check(got == ["plan: Ladeplan startet Sa., 02:00"], "a plan for tomorrow: start with the weekday", str(got))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set={**planned, "sensor.evcc_openwb_plan_projected_start": "2026-09-18T15:00:00+02:00"})
    got = plan(page)
    t.check(got == ["plan: Ladeplan startet 15:00"], "a plan starting today: the time alone", str(got))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set=running)
    got = plan(page)
    t.check(got == ["plan: Ladeplan aktiv bis 16:30"], "a running plan: until its projected end", str(got))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set={**running, "sensor.evcc_openwb_plan_projected_end": "2026-09-18T18:20:00+02:00"})
    got = plan(page)
    t.check(got == ["plan late: Zielzeit wird 1 h 20 min später erreicht"], "projected end after the target: the late warning", str(got))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set={**planned, "sensor.evcc_openwb_plan_projected_end": "2026-09-19T07:00:30+02:00"})
    got = plan(page)
    t.check(got == ["plan: Ladeplan startet Sa., 02:00"], "half a minute past the target is rounding, no warning", str(got))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config={**lp, "no_plan": ["openwb"]}, set=planned)
    t.check(plan(page) == [], "no_plan: no plan chip either", str(chips(page)))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoint": "openwb", "no_plan": True}, set=planned)
    t.check(plan(page) == [] and page.evaluate("window.__card.shadowRoot.querySelectorAll('.loadpoint').length") == 1,
            "loadpoint: openwb draws that one, no_plan: true hides its plan", str(chips(page)))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["wp"]},
              set={"binary_sensor.evcc_wp_plan_active": "on", "sensor.evcc_wp_plan_projected_end": "2026-09-18T16:30:00+02:00"})
    t.check(plan(page) == [], "heating loadpoint: no EV plan, no plan chip", str(chips(page)))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set={**planned, "sensor.evcc_openwb_plan_projected_start": "2026-09-18T12:00:00+02:00"})
    t.check(plan(page) == [], "a start that has passed without the plan running: no chip", str(chips(page)))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set={**planned, "sensor.evcc_openwb_plan_projected_start": "2026-09-18T13:00:03+02:00"})
    t.check(plan(page) == ["plan: Ladeplan startet 13:00"], "a start seconds ahead: the chip", str(chips(page)))
    page.clock.set_fixed_time("2026-09-18T13:00:05+02:00")
    page.wait_for_timeout(1300)   # no render in between, only the countdown tick
    got = plan(page)
    t.check(got == [], "the start passes without a render: the chip leaves", str(got))
    got = [c.split(":")[0] for c in chips(page)]
    t.check(got == ["pv"], "the timer next to it stays, and with it the row", str(chips(page)))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set=planned, disable=["sensor.evcc_openwb_effective_plan_soc"])
    t.check(plan(page) == [], "a start reported, but no plan block to jump to: no chip", str(chips(page)))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set=running, lang="en")
    got = plan(page)
    t.check(got == ["plan: Charging plan active until 04:30 PM"], "text and clock follow the card language", str(got))
    done(page)

    t.group("hints - the plan chip jumps to the plan")
    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set=planned)
    role = page.evaluate("window.__card.shadowRoot.querySelector('.lp-action-chip.plan').getAttribute('role')")
    t.check(role == "button", "the plan chip is a keyboard target", str(role))
    page.locator(in_card(".lp-action-chip.plan")).click()
    page.wait_for_timeout(100)
    lit = lambda: page.evaluate("window.__card.shadowRoot.querySelector('.plan-block[data-lp=\"openwb\"]').getAnimations().length")
    t.check(lit() == 1, "loadpoint mode: a tap highlights the plan block", str(lit()))
    update(page, {"sensor.evcc_openwb_charge_power": "4.2"})
    page.wait_for_timeout(600)
    t.check(lit() == 1, "and the highlight outlasts the next render", str(lit()))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "compact", "loadpoints": ["openwb"]}, set=planned)
    t.check(len(plan(page)) == 1, "compact mode: the plan chip sits above the tabs", str(chips(page)))
    page.locator(in_card(".lp-action-chip.plan")).click()
    page.wait_for_timeout(600)
    tab = page.evaluate("window.__card.shadowRoot.querySelector('button.compact-tab.active')?.dataset.tab")
    visible = page.evaluate("!!window.__card.shadowRoot.querySelector('.plan-block[data-lp=\"openwb\"]')?.offsetParent")
    t.check(tab == "2" and visible, "compact mode: a tap switches to the plan tab", f"tab={tab} visible={visible}")
    done(page)

    t.group("hints - minimum charge")
    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set={"select.evcc_openwb_min_soc": "80"})
    got = [c for c in chips(page) if c.startswith("minsoc")]
    t.check(got == ["minsoc: Mindestladung bis 80 %"], "SoC below the minimum while connected: the minimum charge", str(got))
    role = page.evaluate("window.__card.shadowRoot.querySelector('.lp-action-chip.minsoc').dataset.moreInfo")
    t.check(role == "select.evcc_openwb_min_soc", "and a tap opens the minimum SoC entity", str(role))
    done(page)

    for case, st in (("minimum 0", {"select.evcc_openwb_min_soc": "0"}),
                     ("mode Off", {"select.evcc_openwb_min_soc": "80", "select.evcc_openwb_mode": "off"}),
                     ("SoC above the minimum", {"select.evcc_openwb_min_soc": "40"}),
                     ("not connected", {"select.evcc_openwb_min_soc": "80", "binary_sensor.evcc_openwb_connected": "off", "binary_sensor.evcc_openwb_charging": "off"})):
        page = new_page(browser, 480, 1600)
        open_card(page, port, config=lp, set=st)
        got = [c for c in chips(page) if c.startswith("minsoc")]
        t.check(got == [], f"{case}: no minimum charge chip", str(got))
        done(page)

    t.group("hints - timers only while they count")
    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set={"sensor.evcc_openwb_pv_remaining": "unknown"})
    got = [c for c in chips(page) if c.startswith("pv")]
    t.check(got == [], "pv action without a remaining time: no chip and no dash", str(got))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set={"sensor.evcc_openwb_pv_remaining": "2026-09-18T13:02:00+02:00"})
    got = [c for c in chips(page) if c.startswith("pv")]
    t.check(got == ["pv: PV-Laden aus in 2:00"], "pv action with a remaining time: the countdown", str(got))
    page.clock.set_fixed_time("2026-09-18T13:02:05+02:00")
    page.wait_for_timeout(1300)   # the countdown ticks once a second
    got = [c for c in chips(page) if c.startswith("pv")]
    t.check(got == [], "a run-out countdown leaves", str(got))
    height = page.evaluate("window.__card.shadowRoot.querySelector('.lp-action-row')?.getBoundingClientRect().height ?? 0")
    t.check(height == 0, "and, as the last chip, takes its row with it", str(height))
    done(page)

    t.group("hints - the chips stay through a render")
    page = new_page(browser, 480, 1600)
    errors += open_card(page, port, config=lp, set={**planned, "select.evcc_openwb_min_soc": "80"})
    page.evaluate("""() => { const r = window.__card.shadowRoot; window.__chips = [...r.querySelectorAll('.lp-action-chip')];
        const st = { ...window.__hass.states }; const id = 'sensor.evcc_openwb_charge_power';
        st[id] = { ...st[id], state: '4.2' }; window.__hass.states = st; window.__card.hass = { ...window.__hass, states: st }; }""")
    page.wait_for_timeout(600)
    kept = page.evaluate("() => { const now = [...window.__card.shadowRoot.querySelectorAll('.lp-action-chip')]; return now.length === window.__chips.length && now.every((c, i) => c === window.__chips[i]); }")
    t.check(kept, "a value change keeps the plan and minimum chips in place", str(kept))
    t.check(not errors, "no console errors", "; ".join(errors)[:300])
    done(page)

    t.group("hints - a chip that leaves takes its role and listener along")
    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, config=lp, set={"select.evcc_openwb_min_soc": "80", "sensor.evcc_openwb_pv_action": "inactive",
                                                   "sensor.evcc_openwb_phase_action": "scale1p", "sensor.evcc_openwb_phase_remaining": "90"})
    t.check([c.split(":")[0] for c in chips(page)] == ["minsoc", "phase"], "minimum charge and phase timer", str(chips(page)))
    page.evaluate("window.__phase = window.__card.shadowRoot.querySelector('.lp-action-chip.phase')")
    update(page, {"select.evcc_openwb_min_soc": "0"})
    page.wait_for_timeout(600)
    got = page.evaluate("""() => { const c = window.__card.shadowRoot.querySelector('.lp-action-chip.phase');
        return { same: c === window.__phase, role: c.getAttribute('role'), info: c.dataset.moreInfo ?? null }; }""")
    t.check(got == {"same": True, "role": None, "info": None}, "the phase chip keeps its own element, no button role, no more-info", str(got))
    done(page)

    page = new_page(browser, 480, 1600)
    errors += open_card(page, port, config={"mode": "compact", "loadpoints": ["openwb"]}, set={**planned, "select.evcc_openwb_min_soc": "80"})
    update(page, {"sensor.evcc_openwb_plan_projected_start": "unknown"})
    page.wait_for_timeout(600)
    page.evaluate("window.__opened = []; window.__card.addEventListener('hass-more-info', e => window.__opened.push(e.detail.entityId))")
    page.locator(in_card(".lp-action-chip.minsoc")).click()
    page.wait_for_timeout(300)
    got = page.evaluate("({ tab: window.__card.shadowRoot.querySelector('button.compact-tab.active')?.dataset.tab, opened: window.__opened })")
    t.check(got == {"tab": "0", "opened": ["select.evcc_openwb_min_soc"]}, "the minimum chip after a plan chip: more-info only, no jump to the plan tab", str(got))
    t.check(not errors, "no console errors", "; ".join(errors)[:300])
    done(page)

    t.group("hints - vehicle limit")
    VL = "sensor.evcc_openwb_vehicle_limit_soc"
    limit = lambda page: [c for c in chips(page) if c.startswith("vehiclelimit")]
    marker = lambda page: page.evaluate("""() => { const m = window.__card.shadowRoot.querySelector('.loadpoint .soc-vehicle-limit-marker');
        return m ? { left: m.style.left, active: m.classList.contains('active') } : null; }""")
    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, config=lp)
    t.check(limit(page) == [], "vehicle limit equal to the loadpoint limit: no chip", str(chips(page)))
    t.check(marker(page) is None, "and no marker: ha-evcc reports the effective limit when the vehicle has none", str(marker(page)))
    done(page)

    # ha-evcc's stand-in for "no limit in the vehicle" while a plan aims above evcc's limit
    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set={**planned, VL: "80", "number.evcc_openwb_limit_soc": "80",
                                          "sensor.evcc_openwb_effective_limit_soc": "80", "sensor.evcc_openwb_effective_plan_soc": "90"})
    warn = page.evaluate("window.__card.shadowRoot.querySelector('.plan-block[data-lp=\"openwb\"] .plan-warning')?.textContent.trim() ?? null")
    t.check(limit(page) == [] and warn is None, "no limit in the vehicle, plan above evcc's limit: no vehicle limit warning", f"{chips(page)} {warn}")
    done(page)

    page = new_page(browser, 480, 1600)
    errors += open_card(page, port, config=lp, set={VL: "80"})
    t.check(limit(page) == ["vehiclelimit: Fahrzeuglimit 80 %"], "vehicle limit below the loadpoint limit: the chip", str(chips(page)))
    info = page.evaluate("window.__card.shadowRoot.querySelector('.lp-action-chip.vehiclelimit').dataset.moreInfo")
    t.check(info == VL, "and a tap opens the sensor", str(info))
    t.check(marker(page) == {"left": "80%", "active": True}, "the marker on the SoC bar, strong below it", str(marker(page)))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set={VL: "80", "sensor.evcc_openwb_vehicle_soc": "79.5", "binary_sensor.evcc_openwb_charging": "off"})
    t.check(limit(page) == ["vehiclelimit: Fahrzeuglimit 80 % erreicht"], "SoC at the limit without charging: reached", str(chips(page)))
    t.check(marker(page) == {"left": "80%", "active": True}, "79.5 % is still below the marker", str(marker(page)))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set={VL: "80", "sensor.evcc_openwb_vehicle_soc": "85"})
    t.check(marker(page) == {"left": "80%", "active": False}, "SoC above the limit: the marker fades", str(marker(page)))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set={**planned, VL: "80", "sensor.evcc_openwb_effective_plan_soc": "90"})
    t.check(limit(page) == ["vehiclelimit warn: Fahrzeuglimit 80 % unter dem Ladeziel"], "plan above the vehicle limit: the warning", str(chips(page)))
    got = page.evaluate("""() => { const c = window.__card.shadowRoot.querySelector('.lp-action-chip.vehiclelimit');
        return { jump: c.dataset.lpPlanOpen ?? null, info: c.dataset.moreInfo ?? null,
                 warn: window.__card.shadowRoot.querySelector('.plan-block[data-lp="openwb"] .plan-warning')?.textContent.trim() ?? null }; }""")
    t.check(got == {"jump": "openwb", "info": None, "warn": "Fahrzeuglimit 80 % unter dem Ladeziel"}, "it jumps to the plan, which warns as well", str(got))
    page.locator(in_card(".lp-action-chip.vehiclelimit")).click()
    page.wait_for_timeout(100)
    lit = page.evaluate("window.__card.shadowRoot.querySelector('.plan-block[data-lp=\"openwb\"]').getAnimations().length")
    t.check(lit == 1, "a tap highlights the plan block", str(lit))
    done(page)

    # since evcc 0.317 the status shows the limit whether a vehicle is connected
    # or not, as the marker on the SoC bar always did
    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set={VL: "80", "binary_sensor.evcc_openwb_connected": "off", "binary_sensor.evcc_openwb_charging": "off"})
    t.check(limit(page) == ["vehiclelimit: Fahrzeuglimit 80 %"] and marker(page) is not None,
            "not connected: the chip, as the marker", f"{chips(page)} {marker(page)}")
    done(page)

    for case, st in (("limit 0 (none)", {VL: "0"}),
                     ("limit unknown", {VL: "unknown"})):
        page = new_page(browser, 480, 1600)
        open_card(page, port, config=lp, set=st)
        t.check(limit(page) == [], f"{case}: no vehicle limit chip", str(chips(page)))
        done(page)

    page = new_page(browser, 480, 1600)
    errors += open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["wp"]})
    t.check(limit(page) == [], "heating loadpoint without a limit of its own (ha-evcc reports evcc's): no chip", str(chips(page)))
    done(page)

    page = new_page(browser, 480, 1600)
    errors += open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["wp"]},
                        set={"sensor.evcc_wp_vehicle_limit_soc": "55", "sensor.evcc_wp_effective_plan_soc": "58"})
    t.check(limit(page) == ["vehiclelimit: Heizungslimit 55 °C"], "heating loadpoint: the heater limit as a temperature", str(chips(page)))
    warn = page.evaluate("window.__card.shadowRoot.querySelectorAll('.plan-warning').length")
    t.check(warn == 0, "and no plan warning, heating loadpoints have no plan block", str(warn))
    t.check(not errors, "no console errors", "; ".join(errors)[:300])
    done(page)


def disabled_entities(browser, port, t):
    """ha-evcc creates some entities disabled although a control of the card
    depends on them, the clear buttons of the limits above all: without one a
    limit, once set, could not be removed, so the card offers the limit only
    with its button. A missing one shows as a warning triangle in the loadpoint
    header for administrators; the debug view and the editor list the disabled
    entities and enable them in the registry."""
    cfg = {"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"}
    btn   = "button.evcc_openwb_smart_cost_limit"
    fi    = "number.evcc_openwb_smart_feed_in_priority_limit"
    fibtn = "button.evcc_openwb_smart_feed_in_priority_limit"
    limit = {"number.evcc_openwb_smart_cost_limit": "0.25"}   # a set limit, so the chip shows
    view = lambda page: page.evaluate("""() => { const r = window.__card.shadowRoot, s = r.querySelector('[data-lp-smart-cost-section]');
        const d = r.getElementById('debug-disabled');
        return { slider: !!s?.querySelector('input[data-entity="number.evcc_openwb_smart_cost_limit"]'),
                 clear: !!s?.querySelector('button.smart-cost-clear-btn'),
                 chip: !!r.querySelector('.smart-cost-chip'),
                 feedIn: !!r.querySelector('input[data-entity="number.evcc_openwb_smart_feed_in_priority_limit"]'),
                 warn: r.querySelector('.lp-disabled-warn')?.getAttribute('title') ?? null,
                 debug: !!r.querySelector('.debug'), back: !!r.querySelector('.debug-back'),
                 rows: d ? [...d.querySelectorAll('.disabled-row')].map(li => ({
                   id: li.querySelector('.disabled-id').textContent, what: li.querySelector('.disabled-what')?.textContent.trim() ?? null,
                   status: li.querySelector('.disabled-status')?.textContent.trim() ?? null,
                   enable: !!li.querySelector('.disabled-enable') })) : null,
                 all: d?.querySelector('.disabled-enable-all')?.dataset.enableEntities ?? null,
                 intro: d?.querySelector('.disabled-intro')?.textContent.trim() ?? null }; }""")
    updates = lambda page: page.evaluate("window.__hass.wsCalls.filter(c => c.type === 'config/entity_registry/update')")

    t.group("disabled entities - the limit only with its clear button")
    page = new_page(browser, 480, 1800)
    errors = open_card(page, port, config=cfg, set=limit)
    got = view(page)
    t.check(got["slider"] and got["clear"] and got["chip"] and got["warn"] is None, "clear button there: slider, clear button and chip, no triangle", str(got))
    done(page)

    page = new_page(browser, 480, 1800)
    open_card(page, port, config=cfg, set=limit, drop=[btn, fibtn])
    got = view(page)
    t.check(not got["slider"] and not got["chip"] and not got["feedIn"] and got["warn"] is None,
            "no clear button in ha-evcc at all: no limit and nothing to enable", str(got))
    done(page)

    # #207: a plan in kWh (guest vehicle, no SoC) reads its saved target from
    # plan_energy, which ha-evcc creates disabled. The triangle names it while
    # the plan block plans in kWh, in the plan mode too, and the card keeps the
    # target it sent instead of falling back to 10 kWh.
    t.group("disabled entities - kWh plan target (#207)")
    pe    = "sensor.evcc_openwb_plan_energy"
    guest = {"select.evcc_openwb_vehicle_name": "null", "binary_sensor.evcc_openwb_plan_active": "on"}
    warn  = lambda page: page.evaluate("window.__card.shadowRoot.querySelector('.lp-disabled-warn')?.getAttribute('title') ?? null")
    for label, config, st, want in (
            ("loadpoint mode, guest vehicle", {"mode": "loadpoint", "loadpoint": "openwb"}, guest, True),
            ("plan mode, guest vehicle", {"mode": "plan", "loadpoint": "openwb"}, guest, True),
            ("loadpoint mode, vehicle with SoC", {"mode": "loadpoint", "loadpoint": "openwb"}, {}, False),
            ("loadpoint mode, guest vehicle, no_plan", {"mode": "loadpoint", "loadpoint": "openwb", "no_plan": True}, guest, False)):
        page = new_page(browser, 480, 1800)
        errors = open_card(page, port, config=config, set=st, disable=[pe], lang="en")
        got = warn(page)
        ok = ("Plan target for vehicles without SoC" in (got or "")) if want else ("Plan target" not in (got or ""))
        t.check(ok and not errors, f"{label}: {'the triangle names' if want else 'no triangle for'} plan_energy", repr(got))
        done(page)

    page = new_page(browser, 480, 1800)
    errors = open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, set=guest, disable=[pe])
    page.evaluate("() => { window.__card._planState.openwb.energy = 23; }")
    page.locator(in_card("button.plan-btn.save")).click()
    page.wait_for_timeout(1800); settle(page)
    sent = [c for c in svc(page) if c.get("service") == "set_loadpoint_plan"]
    shown = page.locator(in_card("button.plan-soc-val")).inner_text().strip()
    t.check(sent and sent[-1]["data"].get("energy") == 23, "the kWh plan goes out with 23 kWh", json.dumps(sent[-1:] )[:200])
    t.check(shown == "23 kWh" and not errors, "after saving the plan block keeps 23 kWh, not 10 kWh", shown)
    page.locator(in_card("button.plan-btn.delete")).click()
    page.wait_for_timeout(1800); settle(page)
    shown = page.locator(in_card("button.plan-soc-val")).inner_text().strip()
    t.check(shown == "10 kWh", "after deleting the plan it starts from 10 kWh again", shown)
    done(page)

    t.group("disabled entities - triangle, debug view and enabling")
    page = new_page(browser, 480, 1800)
    errors += open_card(page, port, config=cfg, set=limit, disable=[btn])
    got = view(page)
    t.check(not got["slider"] and not got["clear"] and not got["chip"], "clear button disabled: no slider, no chip", str(got))
    t.check(got["feedIn"], "the feed-in limit with its own clear button stays", str(got))
    t.check(got["warn"] == "Deaktivierte Entitäten: Preislimit (Button „Limit löschen“)", "a warning triangle in the header names what is missing", str(got["warn"]))
    page.locator(in_card(".lp-disabled-warn")).click(); page.wait_for_timeout(300)
    got = view(page)
    t.check(got["debug"] and got["back"], "the triangle opens the debug view, with a way back", str(got))
    needed = [r for r in got["rows"] or [] if r["what"]]
    t.check(needed == [{"id": btn, "what": "Preislimit (Button „Limit löschen“) openwb", "status": None, "enable": True}],
            "the list names the needed entity with its loadpoint and a switch", json.dumps(got["rows"], ensure_ascii=False))
    page.locator(in_card(f'button.disabled-enable[data-enable-entity="{btn}"]')).click(); page.wait_for_timeout(300)
    t.check(updates(page) == [{"type": "config/entity_registry/update", "entity_id": btn, "disabled_by": None}],
            "enable → config/entity_registry/update disabled_by=null", json.dumps(updates(page)))
    got = view(page)
    row = next((r for r in got["rows"] or [] if r["id"] == btn), None)
    t.check(row and row["status"] == "Aktiviert. Home Assistant lädt ha-evcc in etwa 30 s neu." and not row["enable"],
            "after enabling: the reload HA announced, no second switch", str(row))
    page.locator(in_card(".debug-back")).click(); page.wait_for_timeout(300)
    got = view(page)
    t.check(not got["debug"] and got["warn"] is None, "back on the loadpoint, the triangle is gone while HA reloads", str(got))
    # HA reloads ha-evcc, the button gets its state
    page.evaluate("""(id) => { const st = { ...window.__hass.states, [id]: { entity_id: id, state: "unknown", attributes: {} } };
        window.__hass.states = st; window.__card.hass = { ...window.__hass, states: st }; }""", btn)
    page.wait_for_timeout(600)
    got = view(page)
    t.check(got["slider"] and got["clear"] and got["chip"] and got["warn"] is None, "after the reload: the limit is back", str(got))
    t.check(not errors, "no console errors", "; ".join(errors)[:300])
    done(page)

    # the feed-in limit ships disabled together with its clear button
    page = new_page(browser, 480, 1800)
    open_card(page, port, config=cfg, disable=[fi, fibtn])
    got = view(page)
    t.check(not got["feedIn"] and got["warn"] and "Einspeisepriorität-Limit, Einspeisepriorität-Limit (Button" in got["warn"],
            "slider and clear button of the feed-in limit disabled: both in the triangle", str(got["warn"]))
    page.locator(in_card(".lp-disabled-warn")).click(); page.wait_for_timeout(300)
    got = view(page)
    t.check(got["all"] == f"{fibtn},{fi}", "enable all offers the needed ones", str(got["all"]))
    page.locator(in_card("button.disabled-enable-all")).click(); page.wait_for_timeout(300)
    t.check(sorted(u["entity_id"] for u in updates(page)) == sorted([fi, fibtn]), "enable all → one registry update each", json.dumps(updates(page)))
    done(page)

    # the phase current sensors: named once, no hint under the power row any more
    page = new_page(browser, 480, 1800)
    open_card(page, port, config=cfg, disable=[f"sensor.evcc_openwb_charge_currents_{i}" for i in range(3)])
    got = view(page)
    t.check(got["warn"] == "Deaktivierte Entitäten: Stromwerte je Phase", "phase currents disabled: named once in the triangle", str(got["warn"]))
    t.check(page.locator(in_card(".power-currents-hint")).count() == 0, "and no hint under the power row", "")
    done(page)

    t.group("disabled entities - who sees the triangle")
    page = new_page(browser, 480, 1800)
    open_card(page, port, config=cfg, disable=[btn], admin=False)
    got = view(page)
    t.check(got["warn"] is None, "no administrator: no triangle", str(got))
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={**cfg, "mode": "debug"}, disable=[btn], admin=False)
    got = view(page)
    t.check((got["intro"] or "").endswith("Aktivieren kann sie ein Administrator unter Einstellungen, Entitäten.")
            and not any(r["enable"] for r in got["rows"] or []) and got["all"] is None,
            "no administrator: the debug view names who can enable them, no switches", str(got))
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={**cfg, "hide_disabled_hint": True}, disable=[btn])
    t.check(view(page)["warn"] is None, "hide_disabled_hint: no triangle", "")
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={**cfg, "hide_settings": ["smart_cost_limit"]}, disable=[btn])
    t.check(view(page)["warn"] is None, "a hidden setting needs nothing: no triangle", "")
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "compact", "loadpoints": ["openwb"]}, disable=[btn])
    t.check(view(page)["warn"] is not None, "the compact header carries the triangle too", "")
    done(page)

    t.group("disabled entities - vehicle sensors")
    CONFIGVEHICLE = [f"sensor.evcc_ex30_configvehicle_{k}" for k in ("soc", "range", "odometer", "limitsoc")]
    warn = lambda page, slug: page.evaluate(f"window.__card.shadowRoot.querySelector('.vehicle-block[data-vehicle={slug}] .lp-disabled-warn')?.getAttribute('title') ?? null")
    page = new_page(browser, 480, 1800)
    errors = open_card(page, port, config={"mode": "vehicle", "vehicle": "ex30"}, disable=CONFIGVEHICLE, vehicle_device=False)
    t.check(warn(page, "ex30") == "Deaktivierte Entitäten: Fahrzeugwerte ohne Ladepunkt (Ladestand, Reichweite, Kilometerstand)",
            "disabled vehicle sensors: a triangle in the vehicle header", str(warn(page, "ex30")))
    page.locator(in_card('.vehicle-block[data-vehicle="ex30"] .lp-disabled-warn')).click(); page.wait_for_timeout(300)
    got = view(page)
    needed = sorted(r["id"] for r in got["rows"] or [] if r["what"] == "Fahrzeugwerte ohne Ladepunkt (Ladestand, Reichweite, Kilometerstand) ex30")
    t.check(got["debug"] and needed == sorted(CONFIGVEHICLE) and got["all"] and sorted(got["all"].split(",")) == sorted(CONFIGVEHICLE),
            "the debug view lists them as needed, named with the vehicle, with enable all", json.dumps(got["rows"], ensure_ascii=False)[:300])
    t.check(not errors, "no console errors", "; ".join(errors)[:300])
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "vehicle", "vehicle": "ex30"}, disable=CONFIGVEHICLE)
    t.check(warn(page, "ex30") is None, "a vehicle linked to its own device needs no triangle", str(warn(page, "ex30")))
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "vehicle", "vehicle": "ex30"}, disable=CONFIGVEHICLE, vehicle_device=False, admin=False)
    t.check(warn(page, "ex30") is None, "no administrator: no triangle on the vehicle either", "")
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]}, disable=CONFIGVEHICLE, vehicle_device=False)
    t.check(view(page)["warn"] is None, "the loadpoint header ignores the vehicle sensors", str(view(page)["warn"]))
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "debug"}, disable=CONFIGVEHICLE, vehicle_device=False)
    rows = view(page)["rows"] or []
    t.check(sorted(r["id"] for r in rows if r["id"] in CONFIGVEHICLE) == sorted(CONFIGVEHICLE) and not any(r["what"] for r in rows if r["id"] in CONFIGVEHICLE),
            "outside a vehicle card the vehicle sensors are listed, but not as needed", json.dumps(rows, ensure_ascii=False)[:300])
    done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "vehicle", "vehicle": "ex30", "vehicle_entities": {"lock": "lock.volvo_ex30_schloss"}},
              disable=CONFIGVEHICLE, vehicle_device=False)
    t.check(warn(page, "ex30") is not None,
            "one role set by hand is no device: charge level, range and odometer still need the sensors, the triangle stays", str(warn(page, "ex30")))
    done(page)

    t.group("disabled entities - editor")
    page = new_page(browser, 480, 1800)
    open_card(page, port, config=cfg, disable=[btn])
    mount = lambda config: page.evaluate("""async (config) => {
      document.querySelectorAll("evcc-card-editor").forEach(e => e.remove());
      const ed = document.createElement("evcc-card-editor");
      window.__cfg = [];
      ed.addEventListener("config-changed", e => window.__cfg.push(JSON.parse(JSON.stringify(e.detail.config))));
      ed.setConfig(config);
      ed.hass = window.__hass;
      document.body.appendChild(ed);
      await new Promise(r => setTimeout(r, 900));
    }""", config)
    ed     = lambda sel: page.locator(f"evcc-card-editor {sel}")
    listed = lambda: page.evaluate("""() => [...document.querySelector("evcc-card-editor").shadowRoot.querySelectorAll('[data-panel="disabled"] code.disabled-id')]
      .map(c => c.textContent)""")
    # The editor names what this card's triangles point at, and nothing of
    # the registry's other disabled entities: those are the same in every card.
    mount({"mode": "loadpoint"})
    t.check(listed() == [btn] and ed("details.disabled-optional").count() == 0,
            "the editor lists only what this card misses, no optional list", json.dumps(listed()))
    panel = ed('details[data-panel="disabled"]')
    t.check(page.evaluate("""() => { const r = document.querySelector("evcc-card-editor").shadowRoot;
              return r.querySelector(".form").lastElementChild === r.querySelector(".form-disabled"); }""")
            and not panel.evaluate("d => d.open") and panel.locator(":scope > summary .panel-icon svg").count() == 1
            and panel.locator(":scope > summary").inner_text().endswith("(1)"),
            "last, folded, the warning triangle and the count in its title", panel.locator(":scope > summary").inner_text())
    panel.locator(":scope > summary").click()
    ed(f'button.disabled-enable[data-enable-entity="{btn}"]').click(); page.wait_for_timeout(300)
    t.check([u["entity_id"] for u in updates(page)] == [btn], "the editor enables it in the registry", json.dumps(updates(page)))
    t.check("30 s" in (ed(".disabled-status").first.text_content() or ""), "and shows the reload", ed(".disabled-status").first.text_content())
    for config, why in (({"mode": "loadpoint", "hide_settings": ["smart_cost_limit"]}, "its control hidden through hide_settings"),
                        ({"mode": "loadpoint", "loadpoints": ["wp"]}, "a card for another loadpoint"),
                        ({"mode": "battery"}, "the battery mode"),
                        ({"mode": "site"}, "a mode without a triangle")):
        mount(config)
        t.check(btn not in listed(), f"not listed for {why}", json.dumps(listed()))
    mount({"mode": "site"})
    t.check(ed('ha-form [data-name="hide_disabled_hint"]').count() == 0, "a mode without a triangle has no switch for it", "")
    for mode in ("plan", "battery", "optimizer", "vehicle", "compact"):
        mount({"mode": mode})
        t.check(ed('ha-form [data-name="hide_disabled_hint"]').count() == 1, f"the {mode} mode draws a triangle and has the switch", "")
    mount({"mode": "loadpoint"})
    t.check(ed('ha-form details[data-section="section_content"] [data-name="hide_disabled_hint"]').count() == 1,
            "the switch for the triangle sits in the content panel", "")
    ed('ha-form details[data-section="section_content"] summary').click()
    ed('ha-form [data-name="hide_disabled_hint"]').check(); page.wait_for_timeout(100)
    cfgs = page.evaluate("window.__cfg")
    t.check(cfgs and cfgs[-1].get("hide_disabled_hint") is True, "the checkbox writes hide_disabled_hint", json.dumps(cfgs[-1:] if cfgs else []))
    ed('ha-form [data-name="hide_disabled_hint"]').uncheck(); page.wait_for_timeout(100)
    cfgs = page.evaluate("window.__cfg")
    t.check("hide_disabled_hint" not in cfgs[-1], "unchecked, the key is dropped again", json.dumps(cfgs[-1]))
    done(page)


def solar_share(browser, port, t):
    """evcc's solar share (0.316, ha-evcc 2026.9.5) in the charge settings: the
    slider with evcc's wording below it, locked while a power threshold is set."""
    t.group("solar share")
    lp  = {"mode": "loadpoint", "loadpoints": ["openwb"], "charge_current_settings": "expanded"}
    sel = 'input[data-entity="number.evcc_openwb_solar_share"]'
    got = lambda page, lpn="openwb": page.evaluate("""(id) => { const i = window.__card.shadowRoot.querySelector(`input[data-entity="${id}"]`);
        if (!i) return null; const sec = i.closest('.solar-share-section');
        return { value: i.value, step: i.step, disabled: i.disabled, edit: i.nextElementSibling.disabled,
                 label: i.nextElementSibling.textContent.trim(), hint: sec.querySelector('.setting-hint').textContent.trim() }; }""",
        f"number.evcc_{lpn}_solar_share")

    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, config=lp)
    g = got(page)
    t.check(g == {"value": "100", "step": "10", "disabled": False, "edit": False, "label": "100 %",
                  "hint": "Laden startet, sobald der Überschuss die minimale Ladeleistung deckt."},
            "100 %: the slider, evcc's text for a full share", str(g))
    order = page.evaluate("""() => [...window.__card.shadowRoot.querySelector('.current-block-body').children]
        .map(c => c.matches('hr') ? '|' : c.classList.contains('solar-share-section') ? 'solar'
                : c.querySelector('[data-boost-entity]') ? 'boost' : 'other')""")
    i = order.index("solar")
    t.check(order[i - 2:i + 3] == ["other", "|", "solar", "|", "boost"], "between the currents and battery boost, as in evcc", str(order))
    el = page.locator(in_card(sel))
    el.click(position={"x": 1, "y": el.bounding_box()["height"] / 2}); page.wait_for_timeout(400)
    g = got(page)
    t.check(g["label"] == "0 %" and g["hint"] == "Laden startet, sobald etwas Überschuss verfügbar ist.",
            "released at 0 %: value and text follow at once, before HA answers", str(g))
    t.check(not errors, "no console errors", "; ".join(errors)[:300])
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set={"number.evcc_openwb_solar_share": "30"}, lang="en")
    g = got(page)
    t.check(g["hint"] == "At least 30 % of the minimum charging power must come from solar.", "30 %: the share in the text, card language", str(g))
    done(page)

    for case, st in (("enable threshold", {"number.evcc_openwb_enable_threshold": "-1200"}),
                     ("disable threshold", {"number.evcc_openwb_disable_threshold": "10"})):
        page = new_page(browser, 480, 1600)
        open_card(page, port, config=lp, set=st)
        g = got(page)
        t.check(g and g["disabled"] and g["edit"] and g["hint"].startswith("Leistungsbasierte Ladeschwellen sind konfiguriert"),
                f"{case} set: locked with evcc's hint, no direct input", str(g))
        done(page)

    # ha-evcc creates no solar share for an integrated device (the heat pump);
    # a heating device on a plain charger (a heating rod on a switched socket)
    # gets one, and evcc's heating wording with it.
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={**lp, "loadpoints": ["wp"]})
    t.check(got(page, "wp") is None, "integrated heat pump: ha-evcc has no solar share, no slider")
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config=lp, set={"number.evcc_openwb_solar_share": "50"},
              attrs={"sensor.evcc_openwb_effective_plan_soc": {"unit_of_measurement": "°C", "device_class": "temperature"}})
    g = got(page)
    t.check(g and g["hint"] == "Mindestens 50 % der minimalen Heizleistung muss aus Solarstrom stammen.",
            "heating loadpoint: evcc's heating text", str(g))
    done(page)

    for case, cfg, st, dis in (("hide_settings", {**lp, "hide_settings": ["solar_share"]}, None, None),
                               ("no_pv", {**lp, "no_pv": ["openwb"]}, None, None),
                               ("no value from evcc", lp, {"number.evcc_openwb_solar_share": "unavailable"}, None),
                               ("no entity (ha-evcc before 2026.9.5)", lp, None, ["number.evcc_openwb_solar_share"])):
        page = new_page(browser, 480, 1600)
        open_card(page, port, config=cfg, set=st, drop=dis)
        t.check(page.locator(in_card(sel)).count() == 0, f"{case}: no solar share slider")
        done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, config={**lp, "hide_settings": ["limit_soc", "min_soc", "phases", "max_current", "min_current", "battery_boost", "priority", "smart_cost_limit", "smart_feed_in_priority_limit"]})
    n = page.evaluate("window.__card.shadowRoot.querySelectorAll('.current-block-body > *').length")
    t.check(n == 1 and page.locator(in_card(sel)).count() == 1, "the only setting left: the block stays, no divider", str(n))
    done(page)


# The optimizer mode runs on a recorded optimizer result (test/fixtures/ws/
# optimizer.json), so the browser clock stands at the time it was recorded.
OPT_TIME = "2026-11-03T20:47:00+01:00"


def optimizer_mode(browser, port, t):
    def opt_page(variant="plan", height=1600, time=OPT_TIME, **kw):
        page = new_page(browser, 480, height)
        page.clock.set_fixed_time(time)
        errors = open_card(page, port, config=kw.pop("config", {"mode": "optimizer"}), optimizer=variant, **kw)
        return page, errors
    text = lambda page, sel: page.evaluate(f"() => [...window.__card.shadowRoot.querySelectorAll({json.dumps(sel)})].map(e => e.textContent.replace(/\\s+/g, ' ').trim())")
    click = lambda page, sel: (page.evaluate(f"() => window.__card.shadowRoot.querySelector({json.dumps(sel)}).click()"), settle(page))

    t.group("optimizer - header, summary and pages")
    page, errors = opt_page(battery_ext=True, optimize=True)
    t.check(not errors, "renders a recorded plan without errors", "; ".join(errors)[:300])
    t.check(text(page, ".opt-status") == ["Optimal"], "the status of the run", str(text(page, ".opt-status")))
    btn = page.locator(in_card(".optimizer-block button.batt-recompute"))
    t.check(btn.count() == 1 and btn.get_attribute("aria-label") == "Plan neu berechnen", "the recompute button, labelled for the plan")
    meta = text(page, ".opt-meta span")
    t.check(meta[:2] == ["Plan von 20:45", "Netzkosten 2,68 €"], "plan time and grid costs of the plan", str(meta))
    t.check(len(meta) == 3 and meta[2].startswith("Bezug 20,2") and "Einspeisung 8,1" in meta[2], "a fixed price stands in the header", str(meta))
    rows = text(page, ".opt-row")
    t.check(len(rows) == 2 and rows[0].startswith("SpeicherEntladen bis 21:15") and "danach Leer" in rows[0]
            and "Höchststand (voll) morgen 14:30 · Tiefststand (leer) 21:15" in rows[0], "the battery: action now, until when, what then, highest and lowest", rows[0] if rows else "")
    t.check(len(rows) == 2 and rows[1] == "openWB (EX30)Laden morgen 11:30 bis 12:00 bis 2,2 kW · 51 → 52 %", "the vehicle: its charge window, power and SoC", rows[1] if len(rows) > 1 else "")
    lanes = text(page, ".opt-lane-name")
    t.check("Strompreis" not in lanes and lanes[:3] == ["Leistung", "Speicher", "openWB (EX30)"], "no price lane for a fixed price; power, battery, vehicle", str(lanes))
    t.check(text(page, ".opt-step-label") == ["Heute"] and page.locator(in_card("button.opt-step[data-opt-step='-1']")).is_disabled(), "the first page is today, no page before it")
    t.check(text(page, ".opt-dt") == ["Di 20:45 bis 21:00"], "the running slot is selected", str(text(page, ".opt-dt")))
    click(page, "button.opt-step[data-opt-step='1']")
    t.check(text(page, ".opt-step-label") == ["Morgen"] and page.locator(in_card("button.opt-step[data-opt-step='1']")).is_disabled(), "the next page is tomorrow, the last one")
    t.check(text(page, ".opt-dt") == ["Mi 00:00 bis 00:15"], "a new page selects its first slot", str(text(page, ".opt-dt")))
    areas = page.evaluate("() => [...window.__card.shadowRoot.querySelectorAll('.opt-bars')].map(e => e.dataset.series)")
    t.check(areas == ["demand:0", "demand:1", "vehicle:0", "battery:0", "battery:0"], "tomorrow: consumption, vehicle, battery charging above and discharging below zero", str(areas))
    t.check(page.evaluate("() => [...window.__card.shadowRoot.querySelectorAll('.opt-line')].map(e => e.dataset.series)") == ["pv", "grid"], "solar and grid as lines")

    # The pointer and the arrow keys move the selection; a render keeps it.
    # The pointer aims at the middle of the slot: WebKit moves the mouse in
    # whole pixels, and a quarter hour is only a few pixels wide here.
    # The chart is drawn in pixels: its plot starts at the grid lines' left end
    # and runs to 4 px before the right edge.
    box = page.locator(in_card(".opt-chart")).bounding_box()
    ml, vw = page.evaluate("() => { const s = window.__card.shadowRoot.querySelector('.opt-chart-svg'); return [+s.querySelector('line[stroke-width=\"0.5\"]').getAttribute('x1'), s.viewBox.baseVal.width]; }")
    page.mouse.move(box["x"] + box["width"] * (ml + (12 * 3600 + 450) / 86400 * (vw - ml - 4)) / vw, box["y"] + 40)
    t.check(text(page, ".opt-dt") == ["Mi 12:00 bis 12:15"], "the mouse over the chart picks its slot", str(text(page, ".opt-dt")))
    vals = text(page, ".opt-detail .opt-dv")
    t.check(vals == ["3,5 kW", "1,4 kW", "0 kW", "Laden mit PV · +2,1 kW · 67 %", "lädt nicht · 52 %"], "the values of that slot", str(vals))
    page.locator(in_card(".opt-chart")).focus()
    page.keyboard.press("ArrowRight")
    t.check(text(page, ".opt-dt") == ["Mi 12:15 bis 12:30"], "the arrow key moves on by a slot", str(text(page, ".opt-dt")))
    page.keyboard.press("End")
    t.check(text(page, ".opt-dt") == ["Mi 23:45 bis 00:00"], "End jumps to the last slot of the page", str(text(page, ".opt-dt")))
    page.evaluate("() => { const c = window.__card; c._lastRenderKey = null; c._render(); }")
    settle(page)
    t.check(text(page, ".opt-dt") == ["Mi 23:45 bis 00:00"] and text(page, ".opt-step-label") == ["Morgen"], "a render keeps page and slot")

    t.group("optimizer - automatic control")
    page2, errors = opt_page(automatic="full")
    t.check(not errors, "renders with the automatic control", "; ".join(errors)[:300])
    sel = page2.locator(in_card(".opt-auto select"))
    t.check(sel.count() == 1 and sel.input_value() == "full"
            and page2.evaluate("() => [...window.__card.shadowRoot.querySelectorAll('.opt-auto option')].map(o => o.textContent)") == ["Aus", "Hausbatterie", "Hausbatterie & Ladepunkte"],
            "the level as a select, evcc's three levels")
    t.check("startet und stoppt das Laden" in page2.locator(in_card(".opt-auto-desc")).inner_text(), "what the level does", page2.locator(in_card(".opt-auto-desc")).inner_text())
    sel.select_option("battery"); settle(page2)
    call = [c for c in svc(page2) if c["service"] == "select_option"]
    t.check(call and call[-1]["data"] == {"entity_id": "select.evcc_optimizer_automatic", "option": "battery"}, "a level writes the select", json.dumps(call)[-200:])
    t.check(page2.locator(in_card(".opt-chart")).count() == 1, "the plan stays below it")
    done(page2)
    page2, errors = opt_page(automatic="disabled")
    t.check(not errors and text(page2, ".opt-note") == ["Der Optimizer in evcc ist ausgeschaltet."] and page2.locator(in_card(".opt-chart")).count() == 0,
            "the optimizer switched off: a note instead of the plan", str(text(page2, ".opt-note")))
    click(page2, "button.batt-discharge-toggle[data-entity='switch.evcc_optimizer']")
    call = [c for c in svc(page2) if c["domain"] == "switch"]
    t.check(call and call[-1]["service"] == "turn_on" and call[-1]["data"] == {"entity_id": "switch.evcc_optimizer"}, "its switch turns it on", json.dumps(call)[-200:])
    done(page2)
    # evcc not reached: HA reports the switch unavailable, which says nothing
    # about the optimizer, so the plan stays and no switch is offered.
    page2, errors = opt_page(automatic="full", set={"switch.evcc_optimizer": "unavailable"})
    t.check(not errors and "Der Optimizer in evcc ist ausgeschaltet." not in text(page2, ".opt-note") and page2.locator(in_card(".opt-chart")).count() == 1
            and page2.locator(in_card("button.batt-discharge-toggle[data-entity='switch.evcc_optimizer']")).count() == 0,
            "the optimizer switch unavailable: the plan stays, no note that it is off", str(text(page2, ".opt-note")))
    done(page2)
    # Switched on, the optimizer computes its first plan at once, the way the
    # grid limits do: evcc's optimize button where ha-evcc has it, else the
    # plan is asked for again after a few seconds. Switched off, nothing runs.
    opt_calls = lambda p: p.evaluate("window.__hass.wsCalls.filter(m => m.type === 'evcc_intg/optimizer').length")
    page2, errors = opt_page(automatic="disabled", battery_ext=True, optimize=True)
    click(page2, "button.batt-discharge-toggle[data-entity='switch.evcc_optimizer']"); page2.wait_for_timeout(500)
    calls = [(c["domain"], c["service"], c["data"].get("entity_id")) for c in svc(page2)]
    t.check(calls[-2:] == [("switch", "turn_on", "switch.evcc_optimizer"), ("button", "press", "button.evcc_optimize")],
            "switched on with evcc's optimize button: the button is pressed", json.dumps(calls[-3:]))
    done(page2)
    page2, errors = opt_page(automatic="disabled")
    click(page2, "button.batt-discharge-toggle[data-entity='switch.evcc_optimizer']"); page2.wait_for_timeout(500)
    n = opt_calls(page2)
    page2.wait_for_timeout(3200)
    t.check(opt_calls(page2) > n and not any(c["domain"] == "button" for c in svc(page2)),
            "switched on without the button: the plan is asked for again after a few seconds, not from the cache", f"{n} -> {opt_calls(page2)}")
    done(page2)
    page2, errors = opt_page(automatic="full", battery_ext=True, optimize=True)
    n = opt_calls(page2)
    page2.evaluate("window.__card._toggleEntity('switch', 'switch.evcc_optimizer', true)"); page2.wait_for_timeout(3600)
    t.check(not any(c["domain"] == "button" for c in svc(page2)) and opt_calls(page2) == n,
            "switched off: no optimize run and no extra request", f"{n} -> {opt_calls(page2)}, {json.dumps(svc(page2)[-2:])}")
    done(page2)
    t.check(page.locator(in_card(".opt-auto")).count() == 0, "without ha-evcc's select no automatic control")

    t.group("optimizer - legend")
    legend = text(page, "button.opt-leg")
    t.check(legend == ["Haus", "WP", "openWB (EX30)", "Speicher", "PV-Prognose", "Netz"], "the power lane's entries are buttons", str(legend))
    t.check(text(page, ".opt-legend > span") == ["Laden mit PV", "Entladen"], "the colours of the battery band are no buttons", str(text(page, ".opt-legend > span")))
    scale = lambda: page.evaluate("() => [...window.__card.shadowRoot.querySelectorAll('.opt-chart-svg text')].map(e => e.textContent).find(x => x.endsWith(' kW'))")
    kw = scale()
    for name in ("Haus", "WP", "PV-Prognose"):
        page.evaluate(f"() => [...window.__card.shadowRoot.querySelectorAll('button.opt-leg')].find(b => b.textContent.trim() === {json.dumps(name)}).click()")
        settle(page)
    pressed = page.evaluate("() => [...window.__card.shadowRoot.querySelectorAll('button.opt-leg')].map(b => b.getAttribute('aria-pressed'))")
    t.check(pressed == ["false", "false", "true", "true", "false", "true"], "a click hides the series, the button says so", str(pressed))
    t.check(page.evaluate("() => [...window.__card.shadowRoot.querySelectorAll('.opt-bars, .opt-line')].map(e => e.dataset.series)") == ["vehicle:0", "battery:0", "battery:0", "grid"],
            "their areas and lines are gone", str(page.evaluate("() => [...window.__card.shadowRoot.querySelectorAll('.opt-bars, .opt-line')].map(e => e.dataset.series)")))
    t.check(kw == "4 kW" and scale() == "3 kW", "the scale follows what is left", f"{kw} -> {scale()}")
    # Nothing left below zero: the axis starts at 0, written 0, not -0.
    page2, _ = opt_page()
    for name in ("WP", "openWB (EX30)", "Speicher", "PV-Prognose", "Netz"):
        page2.evaluate(f"() => [...window.__card.shadowRoot.querySelectorAll('button.opt-leg')].find(b => b.textContent.trim() === {json.dumps(name)}).click()")
        settle(page2)
    labels = page2.evaluate("() => [...window.__card.shadowRoot.querySelectorAll('.opt-chart-svg text')].map(e => e.textContent.trim())")
    t.check("0" in labels and not any(x.startswith("-0") or x.startswith("−0") for x in labels),
            "a power lane without negative values starts its axis at 0, not -0", str(labels[:12]))
    done(page2)
    t.check("Verbrauch" in text(page, ".opt-detail .opt-dk"), "the values under the chart keep every series")
    page.evaluate("() => { const c = window.__card; c._lastRenderKey = null; c._render(); }")
    settle(page)
    t.check(page.locator(in_card("button.opt-leg[aria-pressed='false']")).count() == 3, "a render keeps them hidden")
    page.evaluate("() => [...window.__card.shadowRoot.querySelectorAll('button.opt-leg')][0].click()")
    settle(page)
    t.check(page.locator(in_card("button.opt-leg[aria-pressed='false']")).count() == 2, "a second click shows it again")

    t.group("optimizer - list")
    click(page, "button.opt-seg-btn[data-opt-view='list']")
    evs = text(page, ".opt-ev")
    t.check(len(evs) == 7 and evs[0] == "jetzt Speicher entlädt bis 21:15 · 15 → 10 %", "seven changes, the first one now", str(evs[:2]))
    t.check(evs[3] == "11:30 openWB (EX30) lädt bis 12:00 · bis 2,2 kW · 51 → 52 %", "the vehicle's charge window among them", evs[3] if len(evs) > 3 else "")
    t.check(text(page, ".opt-ev-day") == ["Heute", "Morgen"], "grouped by day", str(text(page, ".opt-ev-day")))
    t.check(page.locator(in_card(".opt-stepper")).count() == 0 and page.locator(in_card(".opt-chart")).count() == 0, "the list shows all days, no pages, no chart")
    t.check(page.evaluate("localStorage.getItem('evcc-card-optimizer-view')") == '{"evcc_":"list"}', "the view is remembered per instance")
    page.evaluate("() => [...window.__card.shadowRoot.querySelectorAll('button.opt-ev')][3].click()")
    settle(page)
    t.check(text(page, ".opt-step-label") == ["Morgen"] and text(page, ".opt-dt") == ["Mi 11:30 bis 11:45"], "an entry opens the chart on its day and slot",
            f"{text(page, '.opt-step-label')} {text(page, '.opt-dt')}")
    done(page)

    t.group("optimizer - recompute and triangle")
    page, _ = opt_page(battery_ext=True, optimize=True)
    page.locator(in_card("button.batt-recompute")).click(); page.wait_for_timeout(200)
    presses = [c for c in svc(page) if c["domain"] == "button"]
    t.check(presses == [{"domain": "button", "service": "press", "data": {"entity_id": "button.evcc_optimize"}}], "a click presses button.evcc_optimize", json.dumps(presses))
    done(page)
    page, _ = opt_page()
    t.check(page.locator(in_card("button.batt-recompute")).count() == 0, "without the button entity, no recompute button")
    done(page)
    page, _ = opt_page(battery_ext=True, optimize=True, disable=["button.evcc_optimize"])
    t.check(page.locator(in_card(".optimizer-block .lp-disabled-warn")).count() == 1, "a disabled optimize button: the triangle in the header")
    # A plan without a home battery (vehicles only) is a plan all the same.
    page.evaluate("""() => { const c = window.__card, d = c._wsCache.optimizer.result.data;
      d.evopt = JSON.parse(JSON.stringify(d.evopt));
      d.evopt.details.batteryDetails = d.evopt.details.batteryDetails.map(b => b.type === "battery" ? { ...b, type: "vehicle" } : b);
      d.batteryForecast = null; c._lastRenderKey = null; c._render(); }""")
    settle(page)
    t.check(page.evaluate("window.__card._battForecast()") is None and page.locator(in_card(".optimizer-block .lp-disabled-warn")).count() == 1,
            "and without a home battery in the plan as well", "")
    done(page)
    # The battery mode, by contrast, shows nothing of the optimizer without a
    # forecast of the home battery: no triangle for it either.
    page, _ = opt_page(battery_ext=True, optimize=True, disable=["button.evcc_optimize"], config={"mode": "battery"})
    page.evaluate("""() => { const c = window.__card, d = c._wsCache.optimizer.result.data;
      d.evopt = JSON.parse(JSON.stringify(d.evopt));
      d.evopt.details.batteryDetails = d.evopt.details.batteryDetails.map(b => b.type === "battery" ? { ...b, type: "vehicle" } : b);
      d.batteryForecast = null; c._lastRenderKey = null; c._render(); }""")
    settle(page)
    t.check(page.locator(in_card(".battery-block .lp-disabled-warn")).count() == 0,
            "the battery mode without a forecast of the home battery: no triangle for the optimize button", "")
    done(page)

    t.group("optimizer - price and goal")
    page, errors = opt_page("plan,price,goal")
    lanes = text(page, ".opt-lane-name")
    t.check(lanes[:2] == ["Strompreis", "Leistung"] and not errors, "a changing price gets a lane on top", str(lanes))
    t.check(len(text(page, ".opt-meta span")) == 2, "and no fixed price in the header", str(text(page, ".opt-meta span")))
    t.check("Ziel 80 % bis morgen 07:00" in text(page, ".opt-row")[1], "the vehicle's target in the summary", text(page, ".opt-row")[1])
    click(page, "button.opt-step[data-opt-step='1']")
    t.check(page.locator(in_card(".opt-chart-svg circle")).count() == 1, "the target as a dot on its day")
    t.check(text(page, ".opt-detail .opt-dk")[0] == "Strompreis", "the price of the slot under the chart", str(text(page, ".opt-detail .opt-dk")[:1]))
    done(page)

    t.group("optimizer - negative prices")
    page, errors = opt_page("plan,price,negative")
    price = lambda: page.evaluate("""() => {
      const svg = window.__card.shadowRoot.querySelector('.opt-chart-svg');
      const zero = [...svg.querySelectorAll('text')].find(e => e.textContent === '0');
      const zy = parseFloat(zero.previousElementSibling.getAttribute('y1'));
      const bars = [...svg.querySelectorAll('rect.opt-price-bar')];
      return { labels: [...svg.querySelectorAll('text')].map(e => e.textContent),
               below: bars.filter(r => Math.abs(parseFloat(r.getAttribute('y')) - zy) < 0.1).length,
               above: bars.filter(r => Math.abs(parseFloat(r.getAttribute('y')) + parseFloat(r.getAttribute('height')) - zy) < 0.1).length };
    }""")
    got = price()
    t.check(got["labels"] == ["34,0", "0", "-5,0"] and not errors, "the price axis reaches below zero, over the whole plan", json.dumps(got))
    t.check(got["below"] == 0 and got["above"] > 0, "today: every bar above the zero line", json.dumps(got))
    click(page, "button.opt-step[data-opt-step='1']")
    got = price()
    t.check(got["below"] == 8, "tomorrow 12 to 14 h: eight bars below the zero line", json.dumps(got))
    done(page)

    t.group("optimizer - a plan computed a while ago")
    # The plan starts at 20:45; at 21:20 its first two slots are over.
    page, errors = opt_page(time="2026-11-03T21:20:00+01:00")
    rows = text(page, ".opt-row")
    t.check(not errors and rows[:1] == ["SpeicherLeer bis morgen 08:15 danach Laden mit PV · Höchststand (voll) morgen 14:30"],
            "the summary starts at the running slot, the lowest SoC at 21:15 is over", rows[0] if rows else "")
    t.check(text(page, ".opt-dt") == ["Di 21:15 bis 21:30"], "the running slot is selected", str(text(page, ".opt-dt")))
    page.locator(in_card(".opt-chart")).focus()
    page.keyboard.press("ArrowRight")
    t.check(text(page, ".opt-dt") == ["Di 21:30 bis 21:45"], "the arrow key moves on from the running slot", str(text(page, ".opt-dt")))
    click(page, "button.opt-seg-btn[data-opt-view='list']")
    evs = text(page, ".opt-ev")
    t.check(evs[:2] == ["jetzt Speicher ist leer (10 %) bis 08:15", "08:15 Speicher lädt mit PV bis 14:30 · 10 → 100 %"] and len(evs) == 6,
            "the list starts now, the discharging until 21:15 is gone", str(evs[:2]))
    done(page)

    t.group("optimizer - without a plan")
    for variant, kw, want, name in (
        ("plan,off", {}, "Der Optimizer in evcc ist aus oder hat noch keinen Plan berechnet.", "optimizer off: says so"),
        (False, {}, "Die Optimizer-Ansicht braucht ha-evcc 2026.10.1 oder neuer.", "ha-evcc without the optimizer command: names the version"),
        ("plan", {"caps_version": "2026.6.3"}, "Die Optimizer-Ansicht braucht ha-evcc 2026.10.1 oder neuer.", "ha-evcc below the minimum: names the version"),
    ):
        page, errors = opt_page(variant, **kw)
        t.check(text(page, ".opt-note") == [want] and not errors, name, f"{text(page, '.opt-note')} {errors}")
        done(page)

    # Partial results: no request part, no home battery, no vehicle, a vehicle
    # without capacity. Nothing may crash or print NaN or undefined.
    page, _ = opt_page()
    got = page.evaluate("""() => {
      const c = window.__card, base = JSON.parse(c._wsCache.optimizer.json).data, out = {};
      const cases = {
        noReq:     d => { delete d.evopt.req; },
        noHome:    d => { d.evopt.res.batteries.pop(); d.evopt.details.batteryDetails.pop(); d.evopt.req.batteries.pop(); },
        noVehicle: d => { d.evopt.res.batteries.shift(); d.evopt.details.batteryDetails.shift(); d.evopt.req.batteries.shift(); },
        noCap:     d => { d.evopt.details.batteryDetails[0].capacity = 0; },
        noDemand:  d => { delete d.evopt.details.demandDetails; },
        empty:     d => { d.evopt.details.timestamp = []; },
      };
      for (const [name, fn] of Object.entries(cases)) {
        const d = JSON.parse(JSON.stringify(base)); fn(d);
        c._wsCache.optimizer = { ts: Date.now(), result: { data: d }, json: name };
        c._lastRenderKey = null; c._render();
        const txt = c.shadowRoot.querySelector('.optimizer-block')?.textContent || '';
        const svg = c.shadowRoot.querySelector('.opt-chart-svg')?.outerHTML || '';
        out[name] = { bad: /NaN|undefined|null/.test(txt + svg), note: c.shadowRoot.querySelector('.opt-note')?.textContent || null,
                      rows: c.shadowRoot.querySelectorAll('.opt-row').length };
      }
      return out;
    }""")
    t.check(not any(v["bad"] for v in got.values()), "partial results print no NaN, undefined or null", json.dumps(got))
    t.check(got["noHome"]["rows"] == 1 and got["noVehicle"]["rows"] == 1 and got["noReq"]["rows"] == 2, "a missing battery or vehicle leaves its row out", json.dumps(got))
    t.check(got["empty"]["note"] == "Der Optimizer in evcc ist aus oder hat noch keinen Plan berechnet.", "a result without slots counts as no plan", json.dumps(got["empty"]))
    done(page)


def battery_mode(browser, port, t):
    """The battery mode: SoC history from the HA recorder, what the optimizer adds
    on its own when ha-evcc offers it, and the grid charge/discharge limits."""
    t.group("battery - history, optimizer, grid limits")
    now = datetime.datetime.fromisoformat(FIXED_TIME).timestamp() * 1000
    # the SoC's requests; the grid sensors of the bands are asked for apart
    hist_calls = lambda page: [m for m in page.evaluate("window.__hass.wsCalls") if m["type"] == "history/history_during_period"
                               and m.get("entity_ids") == ["sensor.evcc_battery_soc"]]
    ms = lambda iso: datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp() * 1000

    # without the optimizer: two days back to now, read from the recorder
    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, mode="battery")
    calls = hist_calls(page)
    c = calls[-1] if calls else {}
    t.check(not errors, "renders without errors", "; ".join(errors))
    t.check(c.get("entity_ids") == ["sensor.evcc_battery_soc"] and c.get("minimal_response") and c.get("no_attributes"),
            "history of the battery SoC, minimal and without attributes", json.dumps(c))
    t.check(c and ms(c["start_time"]) == now - 48 * 3600e3 and ms(c["end_time"]) == now,
            "window: 48 h back to now", json.dumps(c))
    t.check(page.locator(in_card(".batt-chart-svg path[stroke-dasharray]")).count() == 0, "no forecast line without the optimizer")
    # readability (#203): the weekdays on the axis bold, the numbers not; the
    # stepper as bold as the section title
    labels = page.evaluate("""() => [...document.querySelector('evcc-card').shadowRoot.querySelectorAll('.batt-chart-svg text')]
        .map(e => ({ s: e.textContent, bold: e.getAttribute('font-weight') === '600' }))""")
    days = [l["s"] for l in labels if not l["s"].isdigit()]
    t.check(days == ["Do", "Fr"] and all(l["bold"] != l["s"].isdigit() for l in labels),
            "axis: weekdays bold, hours and percent not", json.dumps(labels))
    weights = page.evaluate("""() => ['.batt-section-title', '.batt-step-label'].map(s =>
        getComputedStyle(document.querySelector('evcc-card').shadowRoot.querySelector(s)).fontWeight)""")
    t.check(weights == ["600", "600"], "stepper label as bold as the section title", json.dumps(weights))
    t.check(not any(m["type"] == "evcc_intg/optimizer" for m in page.evaluate("window.__hass.wsCalls")),
            "no optimizer request when ha-evcc does not offer it")
    t.check(page.locator(in_card(".batt-optimizer")).count() == 0, "no optimizer row")
    t.check(page.locator(in_card('button.batt-step[data-batt-step="1"]')).is_disabled(), "cannot page into the future")
    page.locator(in_card('button.batt-step[data-batt-step="-1"]')).click(); settle(page)
    c = hist_calls(page)[-1]
    t.check(ms(c["start_time"]) == now - 72 * 3600e3 and ms(c["end_time"]) == now - 24 * 3600e3,
            "one day back: the window moves by 24 h", json.dumps(c))
    t.check("1" in page.locator(in_card(".batt-step-label")).inner_text(), "stepper says how far back",
            page.locator(in_card(".batt-step-label")).inner_text())
    ds = page.evaluate("""() => document.querySelector('evcc-card')._battDownsample(
        [{t: 0, v: 50}, {t: 60000, v: 0}, {t: 73000, v: 50}, {t: 600000, v: 60}], 300000)""")
    t.check(len(ds) == 3 and abs(ds[0]["v"] - (50 * 60 + 0 * 13 + 50 * 227) / 300) < 0.01 and ds[1]["v"] == 50 and ds[2] == {"t": 600000, "v": 60},
            "history: time-weighted 5 min means, a 13 s drop to 0 % is only a dent, the last state kept", json.dumps(ds))
    dense = page.evaluate("""() => document.querySelector('evcc-card')._battDownsample(
        Array.from({length: 57600}, (_, i) => ({t: i * 3000, v: i % 100})), 300000).length""")
    t.check(dense <= 600, "48 h of states every 3 s become at most one point per 5 min", str(dense))
    t.check(page.locator(in_card(".batt-stat-val")).nth(1).inner_text() == "entlädt 2,9 kW",
            "power in the HA language (2,9) and evcc's sign (positive discharges)", page.locator(in_card(".batt-stat-val")).nth(1).inner_text())
    done(page)

    # hide_soc_chart: no chart and no recorder query, the status and the settings stay
    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, config={"mode": "battery", "hide_soc_chart": True}, optimizer=True)
    t.check(not errors, "hide_soc_chart: renders without errors", "; ".join(errors))
    t.check(page.locator(in_card(".batt-chart")).count() == 0 and page.locator(in_card(".batt-stepper")).count() == 0,
            "hide_soc_chart: no chart, no day stepper")
    t.check(not hist_calls(page), "hide_soc_chart: the recorder is not asked")
    t.check(page.locator(in_card(".batt-status")).count() == 1 and page.locator(in_card(".batt-extreme")).count() == 2
            and page.locator(in_card("button.batt-tab")).count() >= 1,
            "hide_soc_chart: status with highest/lowest and the settings tabs stay")
    done(page)

    # The history cache stays bounded, the window that reaches "now" in it:
    # paging through many days drops the windows fetched longest ago.
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery")
    got = page.evaluate("""async () => { const c = window.__card, H = 3600e3, now = Date.now();
      const live = `sensor.evcc_battery_soc|${Math.floor(c._battWindow(false).start / H)}`;
      for (let i = 0; i < 45; i++) c._battHistCache[`sensor.old|${i}`] = { ts: now - 1000 + i, points: [], end: now - (i + 2) * 24 * H };
      c._battHistCache[live].mark = 1;
      c._battHistory('sensor.evcc_battery_soc', now - 10 * 24 * H, now - 8 * 24 * H);
      await new Promise(r => setTimeout(r, 300));
      const keys = Object.keys(c._battHistCache);
      return { live: c._battHistCache[live]?.mark === 1, n: keys.length, oldest: keys.includes('sensor.old|0'), newest: keys.includes('sensor.old|44') }; }""")
    t.check(got["live"] and got["n"] <= 40 and not got["oldest"] and got["newest"],
            "a full cache drops the windows fetched longest ago and keeps the one reaching now", json.dumps(got))
    done(page)

    # Charging and discharging both due: evcc charges (core/site_battery.go),
    # so the future discharge band gives way where the charge band lies.
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, set={"switch.evcc_battery_grid_discharge": "on",
              "number.evcc_battery_grid_charge_limit": "0.2", "number.evcc_battery_grid_discharge_limit": "0.1"})
    bands = page.evaluate("""() => { const c = window.__card, H = 3600e3, now = Date.now();
      const r = (h0, h1, v) => ({ start: new Date(now + h0 * H).toISOString(), end: new Date(now + h1 * H).toISOString(), value: v });
      const rates = { planner: [r(1, 3, 0.15), r(3, 6, 0.3)], feedin: [r(2, 5, 0.12)] };
      c._wsForecast = kind => rates[kind] ? { data: { rates: rates[kind] } } : null;
      return c._battGridBands(c._cachedEntities.site, { start: now - 24 * H, end: now + 24 * H, now })
        .filter(b => b.future).map(b => [b.kind, (b.s - now) / H, (b.e - now) / H]); }""")
    t.check(sorted(bands) == [["charge", 1, 3], ["discharge", 3, 5]], "the discharge band gives way where the charge band lies", json.dumps(bands))
    done(page)

    # A window in the past: the recorder lists changes only, the last one
    # holds to the end of the window, so the line runs there, not to the
    # moment of that change.
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery")
    end = page.evaluate("""() => { const c = window.__card, H = 3600e3;
      c._battHistOffset = -1;
      const win = c._battWindow(false);
      c._battHistCache[`sensor.evcc_battery_soc|${Math.floor(win.start / H)}`] = { ts: Date.now(), end: win.end,
        points: [{ t: win.start + H, v: 40 }, { t: win.end - 6 * H, v: 55 }] };
      c._lastRenderKey = null; c._render();
      const pts = c._battLast.points;
      return { last: pts[pts.length - 1], end: win.end }; }""")
    t.check(end["last"] == {"t": end["end"], "v": 55}, "a past window: the last state holds to its end", json.dumps(end))
    done(page)

    # At the full hour the live window gets a new cache key. While the recorder
    # answers for it, the hour before stands in: the curve must not blink away.
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery")
    soc_line = lambda: page.locator(in_card('.batt-chart-svg path[stroke="var(--evcc-blue)"]:not([stroke-dasharray])')).count()
    before = soc_line()
    page.evaluate("""() => {
      const h = window.__card._hass, orig = h.callWS.bind(h);
      h.callWS = msg => msg.type === "history/history_during_period" ? (window.__hass.wsCalls.push(msg), new Promise(() => {})) : orig(msg);
    }""")
    page.clock.set_fixed_time("2026-09-18T14:00:00+02:00")
    page.evaluate("() => { const c = window.__card; c._lastRenderKey = null; c._render(); }")
    t.check(before == 1 and soc_line() == 1 and len(hist_calls(page)) >= 2,
            "full hour: the SoC curve stays while the new window loads", f"{before} -> {soc_line()}, {len(hist_calls(page))} requests")
    done(page)
    # A window paged back moves with the clock too: at the full hour it stays
    # as well, not empty until the recorder answers.
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery")
    page.locator(in_card('button.batt-step[data-batt-step="-1"]')).click(); settle(page)
    page.wait_for_timeout(300); settle(page)
    soc_line = lambda: page.locator(in_card('.batt-chart-svg path[stroke="var(--evcc-blue)"]:not([stroke-dasharray])')).count()
    before = soc_line()
    page.evaluate("""() => {
      const h = window.__card._hass, orig = h.callWS.bind(h);
      h.callWS = msg => msg.type === "history/history_during_period" ? (window.__hass.wsCalls.push(msg), new Promise(() => {})) : orig(msg);
    }""")
    page.clock.set_fixed_time("2026-09-18T14:00:00+02:00")
    page.evaluate("() => { const c = window.__card; c._lastRenderKey = null; c._render(); }")
    t.check(before == 1 and soc_line() == 1, "full hour, a day back: the SoC curve stays while the new window loads", f"{before} -> {soc_line()}")
    done(page)

    # with the optimizer: a day back to a day ahead, the forecast dashed, highest/lowest
    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, mode="battery", optimizer=True, set={"sensor.evcc_battery_soc": "83", "sensor.evcc_battery_0_soc": "83"})
    opt = [m for m in page.evaluate("window.__hass.wsCalls") if m["type"] == "evcc_intg/optimizer"]
    t.check(not errors, "optimizer: renders without errors", "; ".join(errors))
    t.check(len(opt) >= 1 and opt[0].get("entry_id"), "optimizer requested for the card's ha-evcc entry", json.dumps(opt[:1]))
    c = hist_calls(page)[-1]
    t.check(ms(c["start_time"]) == now - 24 * 3600e3 and ms(c["end_time"]) == now,
            "with a forecast the history covers the day before now", json.dumps(c))
    t.check(page.locator(in_card(".batt-chart-svg path[stroke-dasharray]")).count() == 1, "forecast drawn as a dashed line")
    first = page.evaluate("document.querySelector('evcc-card')._battForecast().series[0].v")
    t.check(round(first) == 83, "forecast from the home battery only, the vehicle left out (83 %, not the car's 60 %)", str(first))
    ext = page.locator(in_card(".batt-extreme")).all_inner_texts()
    t.check(len(ext) == 2 and "voll" in ext[0] and "Tiefststand" in ext[1], "highest and lowest from batteryForecast", str(ext))

    # The reading line, as in the forecast and optimizer modes: it stands at
    # now with the live value, follows the mouse on quarter hours, reads the
    # history before now and the forecast after it, and takes the arrow keys.
    t.group("battery - reading line")
    detail = lambda: " | ".join(page.locator(in_card(".batt-detail > span")).all_inner_texts())
    cur_x = lambda: float(page.locator(in_card(".batt-cursor")).get_attribute("x1"))
    t.check(detail().startswith("Fr 13:00") and "jetzt" in detail() and "Ladestand | 83 %" in detail(),
            "unpicked: now, with the live state of charge", detail())
    x_now = cur_x()
    box = page.locator(in_card(".batt-chart")).bounding_box()
    page.mouse.move(box["x"] + box["width"] * 0.2, box["y"] + box["height"] / 2); page.wait_for_timeout(100)
    d = detail()
    t.check(cur_x() < x_now and "vor " in d and "Ladestand | " in d and d.split("\n")[0].endswith((":00", ":15", ":30", ":45")),
            "the mouse before now: a quarter hour of the history", d)
    page.mouse.move(box["x"] + box["width"] * 0.8, box["y"] + box["height"] / 2); page.wait_for_timeout(100)
    d = detail()
    t.check(cur_x() > x_now and "in " in d and "Prognose | " in d and d.split(" | ")[2].endswith(" %"),
            "the mouse after now: the forecast", d)
    t.check(page.locator(in_card(".batt-cursor-dot")).get_attribute("visibility") == "visible", "a dot marks the value on the curve")
    page.evaluate("() => { window.__moreInfo = []; window.__card.addEventListener('hass-more-info', e => window.__moreInfo.push(e.detail.entityId)); }")
    page.mouse.click(box["x"] + box["width"] * 0.3, box["y"] + box["height"] / 2); page.wait_for_timeout(100)
    picked = detail()
    t.check(page.evaluate("window.__moreInfo") == [], "a click on the chart sets the line, no more-info", str(page.evaluate("window.__moreInfo")))
    page.mouse.move(0, 0)
    page.evaluate("window.__card.hass = { ...window.__hass, states: { ...window.__hass.states } }"); settle(page)
    t.check(detail() == picked, "the picked time stays through a render", f"{picked} -> {detail()}")
    page.evaluate("() => { const c = window.__card; c._battSel = null; c._render(); }"); settle(page)
    page.locator(in_card(".batt-chart")).focus()
    page.keyboard.press("ArrowLeft"); page.wait_for_timeout(50)
    t.check(detail().startswith("Fr 12:45") and "vor 15 min" in detail(), "arrow left: a quarter hour back", detail())
    page.keyboard.press("Shift+ArrowLeft"); page.wait_for_timeout(50)
    t.check(detail().startswith("Fr 12:00"), "Shift: an hour", detail())
    page.keyboard.press("End"); page.wait_for_timeout(50)
    t.check(detail().startswith("Sa 13:00") and "in 24 h" in detail() and "Prognose" in detail(), "End: the end of the window, in the forecast", detail())
    page.keyboard.press("Home"); page.wait_for_timeout(50)
    t.check(detail().startswith("Do 13:00") and "vor 24 h" in detail(), "Home: the start of the window", detail())
    # with a forecast the window a day back ends at now, two days back a day before it
    for _ in range(2): page.locator(in_card('button.batt-step[data-batt-step="-1"]')).click(); settle(page)
    t.check(detail().startswith("Do 13:00") and "Ladestand" in detail(), "paging: the line at the end of that window", detail())
    done(page)

    # the forecast is asked for again after 30 s; an unchanged answer draws
    # nothing, a changed one renders once; a write of the grid charge limit or
    # grid discharging asks again after 3 and 10 s, any other write does not
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", optimizer=True, battery_ext=True)
    page.evaluate("""() => { const c = window.__card, orig = c._render.bind(c);
      window.__renders = 0; c._render = function (...a) { window.__renders++; return orig(...a); }; }""")
    calls = lambda: sum(1 for m in page.evaluate("window.__hass.wsCalls") if m["type"] == "evcc_intg/optimizer")
    age = lambda s: page.evaluate(f"() => {{ const c = window.__card; c._wsCache.optimizer.ts = Date.now() - {s * 1000}; c._battForecast(); }}")
    n = calls(); age(20); page.wait_for_timeout(700)
    t.check(calls() == n, "forecast younger than 30 s: not asked for again")
    age(31); page.wait_for_timeout(700)
    t.check(calls() == n + 1, "forecast older than 30 s: asked for again", f"{n} -> {calls()}")
    t.check(page.evaluate("window.__renders") == 0, "an unchanged answer renders nothing", str(page.evaluate("window.__renders")))
    page.evaluate("""() => { const h = window.__card._hass, orig = h.callWS.bind(h);
      h.callWS = msg => msg.type !== "evcc_intg/optimizer" ? orig(msg)
        : orig(msg).then(d => ({ ...d, batteryForecast: { ...d.batteryForecast, lowest: null } })); }""")
    age(31); page.wait_for_timeout(700)
    t.check(page.evaluate("window.__renders") == 1, "a changed answer renders once", str(page.evaluate("window.__renders")))
    t.check(page.locator(in_card(".batt-extreme")).count() == 1, "and shows the new forecast (no lowest any more)")
    n = calls()
    page.evaluate("window.__card._setNumberValue('number.evcc_residual_power', 100)")
    page.wait_for_timeout(3500)
    t.check(calls() == n, "a write of another setting asks for no forecast", f"{n} -> {calls()}")
    page.evaluate("window.__card._setNumberValue('number.evcc_battery_grid_charge_limit', 0.25)")
    page.wait_for_timeout(1000)
    t.check(calls() == n, "grid charge limit written: not asked for at once (evcc is still computing)")
    page.wait_for_timeout(2500)
    t.check(calls() == n + 1, "asked for again 3 s after the write", f"{n} -> {calls()}")
    page.wait_for_timeout(7000)
    t.check(calls() == n + 2, "and once more after 10 s", f"{n} -> {calls()}")
    n = calls()
    page.evaluate("() => { window.__card._hass.callService = () => Promise.reject(new Error('mock: refused')); }")
    page.evaluate("window.__card._toggleEntity('switch', 'switch.evcc_battery_grid_discharge', false).catch(() => {})")
    page.wait_for_timeout(3500)
    t.check(calls() == n, "a refused write asks for no forecast", f"{n} -> {calls()}")
    done(page)

    # evcc's "optimize" button (proposed to ha-evcc): only with the entity and a
    # running optimizer; a press turns its icon until a new forecast is in, and
    # a write of the grid charge limit presses it
    for opt, optimize, want in ((True, False, 0), (False, True, 0), (True, True, 1)):
        page = new_page(browser, 480, 1600)
        open_card(page, port, mode="battery", optimizer=opt, battery_ext=True, optimize=optimize)
        t.check(page.locator(in_card("button.batt-recompute")).count() == want,
                f"recompute button {'shown' if want else 'hidden'} (optimizer {opt}, button entity {optimize})")
        done(page)
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", optimizer=True, battery_ext=True, optimize=True)
    btn = page.locator(in_card("button.batt-recompute"))
    t.check(btn.get_attribute("aria-label") == "Prognose neu berechnen", "recompute button labelled", str(btn.get_attribute("aria-label")))
    presses = lambda: [c for c in page.evaluate("window.__hass.serviceCalls") if c["domain"] == "button"]
    n = calls()
    btn.click(); page.wait_for_timeout(200)
    t.check(presses() == [{"domain": "button", "service": "press", "data": {"entity_id": "button.evcc_optimize"}}],
            "a click presses button.evcc_optimize", json.dumps(presses()))
    t.check("busy" in (btn.get_attribute("class") or "") and btn.is_disabled(), "the icon turns while evcc computes, the button is locked")
    page.evaluate("""() => { const h = window.__card._hass, orig = h.callWS.bind(h);
      h.callWS = msg => msg.type !== "evcc_intg/optimizer" ? orig(msg)
        : orig(msg).then(d => ({ ...d, batteryForecast: { ...d.batteryForecast, lowest: null } })); }""")
    page.wait_for_timeout(3700)
    t.check(calls() == n + 1, "asked for the forecast 3 s after the press", f"{n} -> {calls()}")
    t.check("busy" not in (btn.get_attribute("class") or "") and not btn.is_disabled(), "a new forecast stops the turning")
    done(page)
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", optimizer=True, battery_ext=True, optimize=True)
    page.evaluate("window.__card._setNumberValue('number.evcc_battery_grid_charge_limit', 0.25)")
    page.wait_for_timeout(300)
    got = [c["data"].get("entity_id") for c in page.evaluate("window.__hass.serviceCalls")]
    t.check(got == ["number.evcc_battery_grid_charge_limit", "button.evcc_optimize"], "grid charge limit written, then optimize pressed", str(got))
    t.check("busy" in (page.locator(in_card("button.batt-recompute")).get_attribute("class") or ""), "and the icon turns")
    done(page)
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", optimizer=True, battery_ext=True, optimize=True)
    page.evaluate("() => { window.__card._hass.callService = () => Promise.reject(new Error('mock: refused')); }")
    page.locator(in_card("button.batt-recompute")).click(); page.wait_for_timeout(300)
    t.check("busy" not in (page.locator(in_card("button.batt-recompute")).get_attribute("class") or ""), "a refused press stops the turning at once")
    done(page)
    for opt, want in ((True, 1), (False, 0)):
        page = new_page(browser, 480, 1600)
        open_card(page, port, mode="battery", optimizer=opt, battery_ext=True, optimize=True, disable=["button.evcc_optimize"])
        t.check(page.locator(in_card(".battery-block .lp-disabled-warn")).count() == want,
                f"disabled optimize button: {'triangle' if opt else 'no triangle'} {'with' if opt else 'without'} a running optimizer")
        done(page)

    # the suggestion shows only when it differs from what the battery does (actionable)
    for actionable in (True, False):
        page = new_page(browser, 480, 1600)
        open_card(page, port, mode="battery", attrs={"sensor.evcc_battery_0_soc": {"suggestion": {"action": "hold", "charge": 0, "discharge": 0, "actionable": actionable}}})
        chip = page.locator(in_card(".batt-suggestion"))
        t.check((chip.count() == 1 and "Entladen verhindern" in chip.inner_text()) if actionable else chip.count() == 0,
                f"suggestion {'shown' if actionable else 'hidden'} with actionable={actionable}")
        done(page)
    # evcc 0.320 calls it holddischarge (evcc #36103): the same chip
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", attrs={"sensor.evcc_battery_0_soc": {"suggestion": {"action": "holddischarge", "actionable": True}}})
    chip = page.locator(in_card(".batt-suggestion"))
    t.check(chip.count() == 1 and "Entladen verhindern" in chip.inner_text(), "holddischarge reads as hold")
    done(page)

    # two batteries: one row each, each with its own suggestion
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", set={"sensor.evcc_battery_1_soc": "64", "sensor.evcc_battery_1_power": "-1200"},
              attrs={"sensor.evcc_battery_1_soc": {"suggestion": {"action": "charge", "actionable": True}}})
    t.check(page.locator(in_card(".batt-dev-row")).count() == 2, "a row per battery")
    t.check(page.locator(in_card(".batt-dev-row")).nth(1).locator(".batt-suggestion").count() == 1, "the suggestion sits at its battery")
    done(page)

    # the values open HA's more-info dialog, as at the loadpoint
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, set={"number.evcc_battery_grid_charge_limit": "0.21", "binary_sensor.evcc_battery_grid_charge_active": "on",
              "sensor.evcc_battery_1_soc": "64", "sensor.evcc_battery_1_power": "-1200"},
              attrs={"sensor.evcc_battery_1_soc": {"suggestion": {"action": "charge", "actionable": True}}})
    page.evaluate("() => { window.__moreInfo = []; window.__card.addEventListener('hass-more-info', e => window.__moreInfo.push(e.detail.entityId)); }")
    tab = lambda key: (page.locator(in_card(f'button.batt-tab[data-batt-tab="{key}"]')).click(), settle(page))
    targets = [(None, ".batt-status-soc", "sensor.evcc_battery_soc"), (None, ".batt-stat >> nth=0", "sensor.evcc_battery_capacity"),
               (None, ".batt-stat >> nth=1", "sensor.evcc_battery_power"), (None, ".batt-section-title", "sensor.evcc_battery_soc"),
               (None, ".batt-dev-soc >> nth=1", "sensor.evcc_battery_1_soc"), (None, ".batt-dev-power >> nth=1", "sensor.evcc_battery_1_power"),
               (None, ".batt-suggestion", "sensor.evcc_battery_1_soc"),
               (None, ".batt-text-title >> nth=0", "select.evcc_priority_soc"), (None, ".batt-text-title >> nth=1", "select.evcc_buffer_soc"),
               (None, ".batt-switch-desc", "switch.evcc_battery_discharge_control"),
               ("charge", ".batt-switch-desc", "number.evcc_battery_grid_charge_limit"),
               ("charge", ".batt-chip.active", "binary_sensor.evcc_battery_grid_charge_active"),
               ("discharge", ".batt-switch-desc", "switch.evcc_battery_grid_discharge")]
    for key, sel, eid in targets:
        if key: tab(key)
        page.evaluate("() => { window.__moreInfo = []; }")
        page.locator(in_card(sel)).first.click(); page.wait_for_timeout(100)
        got = page.evaluate("window.__moreInfo")
        t.check(got == [eid], f"more-info: {key or 'usage'} {sel} → {eid}", str(got))
    t.check(page.locator(in_card(".batt-status-soc")).get_attribute("role") == "button"
            and page.locator(in_card(".batt-status-soc")).get_attribute("tabindex") == "0", "more-info targets are keyboard buttons")
    page.evaluate("() => { window.__moreInfo = []; }")
    page.locator(in_card(".batt-status-soc")).focus(); page.keyboard.press("Enter"); page.wait_for_timeout(100)
    t.check(page.evaluate("window.__moreInfo") == ["sensor.evcc_battery_soc"], "Enter opens more-info", str(page.evaluate("window.__moreInfo")))
    done(page)

    # the tariff columns are the selector of the limit: hovering shows time and
    # price in the legend, a click writes that price, rounded away from the
    # column (up for charging, down for discharging) so the column that was
    # clicked stays inside the limit
    snap = lambda v, down: round(-0.5 + (math.floor((v + 0.5) / 0.005 + 1e-9) if down else math.ceil((v + 0.5) / 0.005 - 1e-9)) * 0.005, 6)
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, set={"number.evcc_battery_grid_charge_limit": "0.21"})
    page.locator(in_card('button.batt-tab[data-batt-tab="charge"]')).click(); settle(page)
    chart = page.locator(in_card(".batt-slots.pick")).first
    t.check(chart.count() == 1, "grid charging: the chart selects the limit")
    legend = chart.locator(".batt-slots-legend").inner_text()
    t.check("Netzpreise" in legend and re.search(r"\d+,\d \u2013 \d+,\d ct/kWh", legend) is not None,
            "the legend gives the range in ct with one decimal, the unit once", legend)
    t.check(chart.locator("line.batt-slots-limit").count() == 1, "the limit draws as a line")
    slot = chart.locator(".batt-slot").nth(8)
    slot.hover(); page.wait_for_timeout(80)
    info = chart.locator(".batt-slots-pick").inner_text()
    t.check(":" in info and "20,2 ct/kWh" in info, "hovering a column shows its time and price", info)
    v = float(slot.get_attribute("data-v"))
    page.evaluate("() => { window.__hass.serviceCalls.length = 0; }")
    slot.click(); settle(page)
    call = [c for c in svc(page) if c["domain"] == "number"]
    t.check(call == [{"domain": "number", "service": "set_value",
                      "data": {"entity_id": "number.evcc_battery_grid_charge_limit", "value": snap(v, False)}}],
            f"a click writes the column's price rounded up ({snap(v, False)})", str(call))
    t.check(snap(v, False) >= v, "the charge limit lands at or above the column", str((v, snap(v, False))))
    t.check(chart.locator(".batt-slots-pick").inner_text() == "", "the readout clears after the click")
    done(page)

    # on a touch screen the first tap only shows the price, the second writes
    # it; every tap fires pointerover first, as a browser does
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, set={"number.evcc_battery_grid_charge_limit": "0.21"})
    page.locator(in_card('button.batt-tab[data-batt-tab="charge"]')).click(); settle(page)
    page.evaluate("() => { window.__hass.serviceCalls.length = 0; }")
    tap = """el => { for (const type of ['pointerover', 'pointerdown']) el.dispatchEvent(new PointerEvent(type, { bubbles: true, pointerType: 'touch' }));
                     el.dispatchEvent(new MouseEvent('click', { bubbles: true })); }"""
    hit = page.locator(in_card(".batt-slots.pick .batt-slot")).nth(8).locator(".batt-slot-hit")
    hit.evaluate(tap)
    first = [c for c in svc(page) if c["domain"] == "number"]
    shown = page.locator(in_card(".batt-slots.pick .batt-slots-pick")).inner_text()
    t.check(not first and "ct/kWh" in shown, "touch: the first tap shows the price and writes nothing", f"{first} {shown}")
    hit.evaluate(tap); settle(page)
    second = [c for c in svc(page) if c["domain"] == "number"]
    t.check(len(second) == 1, "touch: the second tap on the same column writes it", str(second))
    done(page)

    # The legend notes the tapped column; after a switch to the other chart the
    # same column number must not count as the second tap, and a chart that
    # stops being the selector keeps no tab stop and no button roles.
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, set={"number.evcc_battery_grid_charge_limit": "0.21",
              "switch.evcc_battery_grid_discharge": "on", "number.evcc_battery_grid_discharge_limit": "0.1"})
    page.locator(in_card('button.batt-tab[data-batt-tab="charge"]')).click(); settle(page)
    page.evaluate("() => { window.__hass.serviceCalls.length = 0; }")
    page.locator(in_card(".batt-slots.pick .batt-slot")).nth(8).locator(".batt-slot-hit").evaluate(tap)
    page.locator(in_card('button.batt-tab[data-batt-tab="discharge"]')).click(); settle(page)
    chart = page.locator(in_card('.batt-slots.pick[data-pick-id="number.evcc_battery_grid_discharge_limit"]'))
    t.check(chart.count() == 1 and chart.locator(".batt-slots-pick").inner_text() == "",
            "another chart: the readout of the one before is gone", chart.locator(".batt-slots-pick").inner_text() if chart.count() else "no chart")
    chart.locator(".batt-slot").nth(8).locator(".batt-slot-hit").evaluate(tap)
    t.check(not [c for c in svc(page) if c["domain"] == "number"] and "ct/kWh" in chart.locator(".batt-slots-pick").inner_text(),
            "touch: the same column in the other chart only shows its price", json.dumps(svc(page)))
    page.locator(in_card("[data-batt-discharge]")).click(); settle(page)
    stale = page.evaluate("""() => { const r = window.__card.shadowRoot, box = r.querySelector('.batt-slots');
        return { tab: box?.getAttribute('tabindex') ?? null, roles: r.querySelectorAll('.batt-slots [role="button"]').length,
                 pick: !!box?.classList.contains('pick') }; }""")
    t.check(stale == {"tab": None, "roles": 0, "pick": False},
            "the chart no longer picks: no tab stop and no button roles left", json.dumps(stale))
    done(page)

    # without a pointer: the chart is one tab stop, the arrow keys walk the
    # columns and show their price, Enter writes the one in focus
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, set={"number.evcc_battery_grid_charge_limit": "0.21"})
    page.locator(in_card('button.batt-tab[data-batt-tab="charge"]')).click(); settle(page)
    chart = page.locator(in_card(".batt-slots.pick")).first
    stops = (chart.get_attribute("tabindex"), chart.locator(".batt-slot").first.get_attribute("tabindex"))
    t.check(stops == ("0", "-1"), "the chart is the tab stop, its columns are out of the tab order", str(stops))
    chart.focus()
    page.keyboard.press("ArrowRight"); page.keyboard.press("ArrowRight")
    info = chart.locator(".batt-slots-pick").inner_text()
    t.check("ct/kWh" in info, "the arrow keys show the column in focus", info)
    page.evaluate("() => { window.__hass.serviceCalls.length = 0; }")
    page.keyboard.press("Enter"); settle(page)
    call = [c for c in svc(page) if c["domain"] == "number"]
    t.check(len(call) == 1 and call[0]["data"]["entity_id"] == "number.evcc_battery_grid_charge_limit",
            "Enter writes the price of the column in focus", str(call))
    done(page)

    # the same with the limit switched off: the click sets it and switches it on
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, set={"number.evcc_battery_grid_charge_limit": "unknown"})
    page.locator(in_card('button.batt-tab[data-batt-tab="charge"]')).click(); settle(page)
    chart = page.locator(in_card(".batt-slots.pick")).first
    t.check(chart.locator("line.batt-slots-limit").count() == 0, "no limit, no line")
    chart.locator(".batt-slot").nth(8).click(); settle(page)
    call = [c for c in svc(page) if c["domain"] == "number"]
    t.check(len(call) == 1 and call[0]["data"]["entity_id"] == "number.evcc_battery_grid_charge_limit",
            "a click switches an unset limit on", str(call))
    done(page)

    # grid discharging: the feed-in columns round the other way, and without
    # discharging allowed evcc takes no limit, so the columns select nothing
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True,
              set={"switch.evcc_battery_grid_discharge": "on", "number.evcc_battery_grid_discharge_limit": "0.09"})
    page.locator(in_card('button.batt-tab[data-batt-tab="discharge"]')).click(); settle(page)
    chart = page.locator(in_card(".batt-slots.pick")).first
    t.check(chart.count() == 1, "grid discharging: the chart selects the limit")
    slot = chart.locator(".batt-slot").nth(8)
    v = float(slot.get_attribute("data-v"))
    page.evaluate("() => { window.__hass.serviceCalls.length = 0; }")
    slot.click(); settle(page)
    call = [c for c in svc(page) if c["domain"] == "number"]
    t.check(call == [{"domain": "number", "service": "set_value",
                      "data": {"entity_id": "number.evcc_battery_grid_discharge_limit", "value": snap(v, True)}}],
            f"a click writes the column's price rounded down ({snap(v, True)})", str(call))
    t.check(snap(v, True) <= v, "the feed-in limit lands at or below the column", str((v, snap(v, True))))
    done(page)

    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, set={"switch.evcc_battery_grid_discharge": "off"})
    page.locator(in_card('button.batt-tab[data-batt-tab="discharge"]')).click(); settle(page)
    t.check(page.locator(in_card(".batt-slots")).count() == 1
            and page.locator(in_card(".batt-slots.pick")).count() == 0,
            "discharging not allowed: the columns select nothing")
    done(page)

    # grid charging and discharging as bands behind the SoC curve: the past
    # from the recorder (the mock charges from 1 to 4 and discharges from 18
    # to 19), the future from the tariff against the limit, fainter
    bands = lambda page: page.locator(in_card(".batt-chart rect.batt-band")).evaluate_all(
        "els => els.map(e => e.getAttribute('class'))")
    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, mode="battery", battery_ext=True, optimizer=True,
                       set={"number.evcc_battery_grid_charge_limit": "0.21", "switch.evcc_battery_grid_discharge": "on",
                            "number.evcc_battery_grid_discharge_limit": "0.09"})
    got = bands(page)
    t.check(not errors, "bands: renders without errors", "; ".join(errors)[:200])
    t.check("batt-band charge" in got and "batt-band discharge" in got, "the past: grid charging and discharging from the recorder", json.dumps(sorted(set(got))))
    # The flat fixture tariff (20.21 ct) lies under the charge limit all day:
    # charging is due throughout, and evcc charges rather than discharges.
    t.check("batt-band charge future" in got and "batt-band discharge future" not in got,
            "the future: the slots that meet the charge limit, discharging gives way to them", json.dumps(sorted(set(got))))
    legend = page.locator(in_card(".batt-band-legend")).inner_text()
    t.check("Netzladen" in legend and "Netzentladen" in legend, "a legend names both", legend)
    curve = page.locator(in_card(".batt-chart svg > *")).evaluate_all("els => els.findIndex(e => e.tagName === 'path')")
    first_band = page.locator(in_card(".batt-chart svg > *")).evaluate_all("els => els.findIndex(e => e.classList.contains('batt-band'))")
    t.check(0 <= first_band < curve, "the bands lie behind the curve", f"{first_band} {curve}")
    done(page)
    # a charge limit under the tariff: nothing to charge, the feed-in slots
    # over the discharge limit lie ahead
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, optimizer=True,
              set={"number.evcc_battery_grid_charge_limit": "0.19", "switch.evcc_battery_grid_discharge": "on",
                   "number.evcc_battery_grid_discharge_limit": "0.09"})
    got = bands(page)
    t.check("batt-band discharge future" in got and "batt-band charge future" not in got,
            "the future: the slots that meet the discharge limit", json.dumps(sorted(set(got))))
    done(page)

    # without a limit and with discharging not allowed nothing lies ahead;
    # without a forecast the chart ends at now, the past stays
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, optimizer=True,
              set={"number.evcc_battery_grid_charge_limit": "unknown", "switch.evcc_battery_grid_discharge": "off"})
    got = bands(page)
    t.check(got and not any("future" in c for c in got), "no limit: only the past", json.dumps(sorted(set(got))))
    done(page)
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", set={"number.evcc_battery_grid_charge_limit": "0.21"})
    got = bands(page)
    t.check("batt-band charge" in got and not any("future" in c for c in got), "no forecast: the past only", json.dumps(sorted(set(got))))
    done(page)

    t.group("battery - optimizer automatic control")
    # evcc's automatic control (ha-evcc 2026.11.2): evcc refuses the discharge
    # lock and the grid charge limit (409) and the optimizer decides in place
    # of both limits; grid discharging stays the opt-in it was
    limits = {"number.evcc_battery_grid_charge_limit": "0.21", "switch.evcc_battery_grid_discharge": "on",
              "number.evcc_battery_grid_discharge_limit": "0.09", "switch.evcc_battery_discharge_control": "on"}
    lock_sel = "button.batt-discharge-toggle[data-entity='switch.evcc_battery_discharge_control']"
    for level in ("battery", "full"):
        page = new_page(browser, 480, 1600)
        errors = open_card(page, port, mode="battery", battery_ext=True, optimizer=True, automatic=level, set=limits)
        t.check(not errors, f"automatic {level}: renders without errors", "; ".join(errors)[:200])
        got = bands(page)
        t.check(got and not any("future" in c for c in got), f"automatic {level}: the past bands only, the limits no longer say what lies ahead", json.dumps(sorted(set(got))))
        lock = page.locator(in_card(lock_sel))
        t.check(lock.is_disabled() and lock.get_attribute("aria-checked") == "false", f"automatic {level}: the discharge lock shows off and is disabled")
        hint = page.locator(in_card(".batt-auto-hint"))
        t.check(hint.count() == 1 and "Durch automatische Steuerung deaktiviert" in hint.inner_text(), f"automatic {level}: evcc's note under it")
        page.evaluate(f"() => window.__card.shadowRoot.querySelector({json.dumps(lock_sel)}).click()")
        settle(page)
        t.check(not [c for c in svc(page) if c["domain"] == "switch"], f"automatic {level}: a click writes nothing", json.dumps(svc(page))[:200])
        page.locator(in_card('button.batt-tab[data-batt-tab="charge"]')).click(); settle(page)
        body = lambda sel: page.locator(in_card(f".batt-tab-body {sel}")).count()
        t.check(body(".batt-auto-hint") == 1 and body(".batt-slots") == 1 and body(".batt-slots.pick") == 0
                and body("line.batt-slots-limit") == 0 and body(".slider-row") == 0 and body("button.batt-discharge-toggle") == 0,
                f"automatic {level}: grid charging shows the note and the tariff, no switch, slider, limit line or selector")
        page.locator(in_card('button.batt-tab[data-batt-tab="discharge"]')).click(); settle(page)
        allow = page.locator(in_card("button.batt-discharge-toggle[data-batt-discharge]"))
        t.check(allow.count() == 1 and not allow.is_disabled() and body(".batt-auto-hint") == 0 and body(".slider-row") == 1,
                f"automatic {level}: grid discharging unchanged, as in evcc")
        done(page)
    # level off: everything as without the select
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, optimizer=True, automatic="off", set=limits)
    lock = page.locator(in_card(lock_sel))
    t.check(not lock.is_disabled() and lock.get_attribute("aria-checked") == "true" and page.locator(in_card(".batt-auto-hint")).count() == 0,
            "automatic off: the discharge lock as it is")
    t.check(any("future" in c for c in bands(page)), "automatic off: the future bands from the limits")
    done(page)
    # a running optimizer with the select disabled: the triangle names it
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, optimizer=True, optimize=True, automatic="off", disable=["select.evcc_optimizer_automatic"])
    warn = page.locator(in_card(".battery-block .lp-disabled-warn"))
    t.check(warn.count() == 1 and "Automatische Steuerung" in (warn.get_attribute("title") or ""), "disabled automatic control: the triangle names it", warn.get_attribute("title") if warn.count() else "")
    done(page)
    # automatic control on, its select disabled: ha-evcc reports the grid
    # charge limit unavailable, the card cannot say why
    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, mode="battery", battery_ext=True, optimizer=True, automatic="full", disable=["select.evcc_optimizer_automatic"])
    t.check(not errors, "unavailable grid charge limit: renders without errors", "; ".join(errors)[:200])
    page.locator(in_card('button.batt-tab[data-batt-tab="charge"]')).click(); settle(page)
    body = lambda sel: page.locator(in_card(f".batt-tab-body {sel}")).count()
    t.check(body(".batt-switch-row.locked") == 1 and body(".batt-slots") == 1 and body(".batt-auto-hint") == 0
            and body(".slider-row") == 0 and body("button.batt-discharge-toggle") == 0 and body(".batt-slots.pick") == 0,
            "unavailable grid charge limit: the sentence and the tariff, no controls, no note without the select")
    done(page)

    # priority and buffer SoC: a line each in the chart, and their values in
    # the settings in the same colour, which is what explains the lines; a
    # value of 0 or 100 has no line and keeps the usual colour
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", set={"select.evcc_priority_soc": "50", "select.evcc_buffer_soc": "80"})
    refs = page.locator(in_card(".batt-chart line.batt-ref")).evaluate_all("els => els.map(e => [e.getAttribute('class'), e.getAttribute('stroke')])")
    t.check(refs == [["batt-ref priority", "var(--batt-priority)"], ["batt-ref buffer", "var(--batt-buffer)"]],
            "a line for the priority and one for the buffer SoC", json.dumps(refs))
    dashes = page.locator(in_card(".batt-chart line.batt-ref")).evaluate_all("els => els.map(e => e.getAttribute('stroke-dasharray'))")
    t.check(len(dashes) == 2 and all(dashes) and dashes[0] != dashes[1],
            "the two lines differ in their dash pattern, not only in colour", json.dumps(dashes))
    sel = lambda id: page.locator(in_card(f'select.batt-inline-select[data-entity="{id}"]'))
    t.check("priority" in sel("select.evcc_priority_soc").get_attribute("class")
            and "buffer" in sel("select.evcc_buffer_soc").get_attribute("class"),
            "the values in the text carry the colour of their line")
    colors = [sel(id).evaluate("e => getComputedStyle(e).color") for id in ("select.evcc_priority_soc", "select.evcc_buffer_soc")]
    t.check(colors[0] != colors[1], "two different colours", json.dumps(colors))
    order = page.locator(in_card(".batt-chart svg > *")).evaluate_all(
        "els => [els.findIndex(e => e.classList.contains('batt-ref')), els.findIndex(e => e.tagName === 'path')]")
    t.check(0 <= order[0] < order[1], "the lines lie behind the curve", json.dumps(order))
    done(page)
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", set={"select.evcc_priority_soc": "0", "select.evcc_buffer_soc": "100"})
    t.check(page.locator(in_card(".batt-chart line.batt-ref")).count() == 0, "0 and 100: no lines")
    t.check(page.locator(in_card("select.batt-inline-select.priority, select.batt-inline-select.buffer")).count() == 0,
            "and the values keep the usual colour")
    done(page)

    # the tab picked last comes back when the card is opened again, per ha-evcc
    # instance; one that is not offered any more, or storage that fails, leaves
    # the view at the first tab
    page = new_page(browser, 480, 1600)
    active = lambda: page.locator(in_card("button.batt-tab.active")).get_attribute("data-batt-tab")
    open_card(page, port, mode="battery", battery_ext=True)
    t.check(active() == "usage", "no tab remembered: usage first")
    page.locator(in_card('button.batt-tab[data-batt-tab="discharge"]')).click(); settle(page)
    stored = page.evaluate("JSON.parse(localStorage.getItem('evcc-card-battery-tab'))")
    t.check(stored == {"evcc_": "discharge"}, "the picked tab is stored per prefix", json.dumps(stored))
    open_card(page, port, mode="battery", battery_ext=True)
    t.check(active() == "discharge", "opened again: the remembered tab", str(active()))
    open_card(page, port, mode="battery")
    t.check(active() == "usage", "remembered tab no longer offered: the first one", str(active()))
    page.evaluate("localStorage.setItem('evcc-card-battery-tab', '{broken')")
    open_card(page, port, mode="battery", battery_ext=True)
    t.check(active() == "usage", "unreadable storage: the first tab", str(active()))
    page.evaluate("() => { Storage.prototype.setItem = () => { throw new Error('quota'); }; }")
    page.locator(in_card('button.batt-tab[data-batt-tab="charge"]')).click(); settle(page)
    t.check(active() == "charge", "storage that refuses the write: the tab still switches", str(active()))
    done(page)

    # the settings as tabs, as in evcc: usage first, a tab only for what ha-evcc provides
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery")
    tabs = page.locator(in_card("button.batt-tab")).evaluate_all("els => els.map(e => e.dataset.battTab)")
    t.check(tabs == ["usage", "charge"], "upstream ha-evcc: tabs usage and grid charging, no grid discharging", str(tabs))
    t.check("Wohin geht der Überschuss zuerst?" in page.locator(in_card(".batt-tab-body")).inner_text(), "usage tab first, with evcc's wording")
    t.check("verhindern" in page.locator(in_card(".batt-switch-desc")).inner_text(), "the discharge lock says what it does",
            page.locator(in_card(".batt-switch-desc")).inner_text())
    page.locator(in_card('button.batt-tab[data-batt-tab="charge"]')).click(); settle(page)
    t.check(page.locator(in_card("[data-batt-limit]")).count() == 0, "upstream ha-evcc: no grid charging switch")
    t.check(page.locator(in_card('input[data-entity="number.evcc_battery_grid_charge_limit"]')).count() == 1, "upstream ha-evcc: the limit slider")
    t.check(page.locator(in_card(".slider-val")).inner_text().strip() == "keine", "a limit that is not set reads 'keine', not 0",
            page.locator(in_card(".slider-val")).inner_text())
    t.check(page.locator(in_card('button.batt-tab[data-batt-tab="charge"]')).get_attribute("aria-selected") == "true", "the chosen tab is marked")
    done(page)

    # evcc reads a buffer SoC of 0 as "no buffer" (100 %); ha-evcc then reports unknown
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", set={"select.evcc_buffer_soc": "unknown"})
    body = page.locator(in_card(".batt-tab-body")).inner_text()
    t.check("Batterie als Ladepuffer" in body and "Setze einen Wert unter" in body, "buffer without a value: shown as no buffer, as in evcc", body[:200])
    done(page)

    # with the proposed entities: a switch per function, the limit only while it is on
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True)
    tabs = page.locator(in_card("button.batt-tab")).evaluate_all("els => els.map(e => e.dataset.battTab)")
    t.check(tabs == ["usage", "charge", "discharge"], "with grid discharge entities: three tabs", str(tabs))
    page.locator(in_card('button.batt-tab[data-batt-tab="charge"]')).click(); settle(page)
    t.check(page.locator(in_card('[data-batt-limit="charge"]')).get_attribute("aria-checked") == "false", "grid charging off without a limit")
    t.check(page.locator(in_card('input[data-entity="number.evcc_battery_grid_charge_limit"]')).count() == 0, "no slider while no limit is set")
    page.locator(in_card('button.batt-tab[data-batt-tab="discharge"]')).click(); settle(page)
    t.check(page.locator(in_card("[data-batt-discharge]")).get_attribute("aria-checked") == "false", "grid discharging off")
    t.check(page.locator(in_card('input[data-entity="number.evcc_battery_grid_discharge_limit"]')).count() == 0, "no feed-in limit while discharging into the grid is off")
    fills = lambda: page.locator(in_card(".batt-slots-svg .batt-slot-bar")).evaluate_all("els => [...new Set(els.map(e => e.getAttribute('fill')))]")
    t.check("Einspeisetarif" in page.locator(in_card(".batt-slots-legend")).inner_text(),
            "grid discharging off: the feed-in rates of the next 24 h, as grid charging shows the grid rates")
    t.check(fills() == ["var(--secondary-text-color,#888)"], "and nothing highlighted while it is off", str(fills()))
    done(page)
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, set={"number.evcc_battery_grid_charge_limit": "0.21", "switch.evcc_battery_grid_discharge": "on"})
    page.locator(in_card('button.batt-tab[data-batt-tab="charge"]')).click(); settle(page)
    t.check(page.locator(in_card('[data-batt-limit="charge"]')).get_attribute("aria-checked") == "true", "grid charging on with a limit")
    t.check(page.locator(in_card('input[data-entity="number.evcc_battery_grid_charge_limit"]')).count() == 1, "slider while a limit is set")
    t.check("24 h" in page.locator(in_card(".batt-active-row")).inner_text(), "active time of the next 24 h", page.locator(in_card(".batt-active-row")).inner_text())
    page.locator(in_card('button.batt-tab[data-batt-tab="discharge"]')).click(); settle(page)
    t.check(page.locator(in_card("[data-batt-discharge]")).count() == 1 and page.locator(in_card("[data-batt-limit]")).count() == 0,
            "grid discharging: one switch, no second one for the limit")
    t.check(page.locator(in_card('input[data-entity="number.evcc_battery_grid_discharge_limit"]')).count() == 1, "feed-in limit while discharging into the grid is allowed")
    t.check(page.locator(in_card(".slider-val")).inner_text().strip() == "keine", "allowed without a limit: the slider reads 'keine'")
    done(page)
    # the slots that meet a limit: green for charging, amber for discharging, as in evcc
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, set={"number.evcc_battery_grid_charge_limit": "2.0",
              "switch.evcc_battery_grid_discharge": "on", "number.evcc_battery_grid_discharge_limit": "-0.5"})
    fills = lambda: page.locator(in_card(".batt-slots-svg .batt-slot-bar")).evaluate_all("els => [...new Set(els.map(e => e.getAttribute('fill')))]")
    page.locator(in_card('button.batt-tab[data-batt-tab="charge"]')).click(); settle(page)
    t.check("var(--evcc-green)" in fills() and "var(--evcc-amber)" not in fills(), "grid charging: green slots", str(fills()))
    page.locator(in_card('button.batt-tab[data-batt-tab="discharge"]')).click(); settle(page)
    t.check("var(--evcc-amber)" in fills() and "var(--evcc-green)" not in fills(), "grid discharging: amber slots", str(fills()))
    done(page)

    # entities an older or newer ha-evcc left in the registry: HA keeps them as
    # unavailable and restored, the card offers no control for them
    restored = {"state": "unavailable"}
    gone = ["switch.evcc_battery_grid_discharge", "binary_sensor.evcc_battery_grid_discharge_active",
            "number.evcc_battery_grid_discharge_limit", "button.evcc_battery_grid_discharge_limit", "button.evcc_battery_grid_charge_limit"]
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, set={e: "unavailable" for e in gone}, attrs={e: {"restored": True} for e in gone})
    tabs = page.locator(in_card("button.batt-tab")).evaluate_all("els => els.map(e => e.dataset.battTab)")
    t.check(tabs == ["usage", "charge"], "orphaned grid discharge entities: no tab for them", str(tabs))
    page.locator(in_card('button.batt-tab[data-batt-tab="charge"]')).click(); settle(page)
    t.check(page.locator(in_card("[data-batt-limit]")).count() == 0, "orphaned clear button: no grid charging switch, the slider instead")
    done(page)

    # a disabled clear button: warning triangle in the battery header, not at the loadpoints
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", battery_ext=True, disable=["button.evcc_battery_grid_charge_limit"])
    t.check(page.locator(in_card(".battery-block .lp-disabled-warn")).count() == 1, "triangle in the battery header for the disabled clear button")
    done(page)
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "loadpoint", "loadpoints": ["openwb"]}, battery_ext=True, disable=["button.evcc_battery_grid_charge_limit"])
    t.check(page.locator(in_card(".lp-disabled-warn")).count() == 0, "no triangle at a loadpoint for the battery's clear button")
    done(page)

    # #211: without its SoC the battery mode is no empty frame but says why,
    # with the way into the debug view; a disabled SoC sensor gets the triangle.
    note = lambda page: " ".join(page.locator(in_card(".battery-block .empty p")).first.inner_text().split())
    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, mode="battery", drop=["sensor.evcc_battery_soc"])
    t.check(not errors and note(page) == "Keine Hausbatterie gefunden." and page.locator(in_card(".battery-block .lp-name")).inner_text().strip() == "HAUSBATTERIE",
            "no SoC sensor: the title and a note instead of an empty card", f"{note(page)} {errors}")
    t.check(page.locator(in_card(".battery-block .lp-disabled-warn")).count() == 0, "no SoC sensor at all: no triangle")
    page.locator(in_card('.battery-block button[data-action="open-debug"]')).click(); settle(page)
    t.check(page.locator(in_card(".debug-section")).count() > 0, "the note opens the debug view")
    done(page)
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", disable=["sensor.evcc_battery_soc"])
    t.check(note(page) == "Der Ladestand der Hausbatterie ist in Home Assistant deaktiviert: sensor.evcc_battery_soc",
            "a disabled SoC sensor: the note names it", note(page))
    warn = page.locator(in_card(".battery-block .lp-disabled-warn"))
    t.check(warn.count() == 1 and "Ladestand der Hausbatterie" in (warn.get_attribute("title") or ""), "and the triangle points at it", warn.get_attribute("title") if warn.count() else "")
    warn.click(); page.wait_for_timeout(300)
    t.check(page.locator(in_card('#debug-disabled button.disabled-enable[data-enable-entity="sensor.evcc_battery_soc"]')).count() == 1,
            "the triangle opens the list with a switch for it")
    done(page)
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", disable=["sensor.evcc_battery_soc"], admin=False)
    t.check(page.locator(in_card(".lp-disabled-warn")).count() == 0 and "deaktiviert" in note(page),
            "not an administrator: the note, no triangle", note(page))
    done(page)
    # renamed by hand in HA: the note says to what, the card looks for ha-evcc's id
    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, mode="battery", move={"sensor.evcc_battery_soc": "sensor.hausbatterie_soc"})
    t.check(not errors and note(page) == "Der Ladestand der Hausbatterie wurde in Home Assistant in sensor.hausbatterie_soc umbenannt. Die Karte sucht sensor.evcc_battery_soc.",
            "a renamed SoC sensor: the note names the new id and the one the card looks for", note(page))
    done(page)

    # The debug view and report: the status of each mode's required entity
    # (#211), the mode of the card it was opened from first.
    t.group("debug - required entity per mode")
    req = lambda page: page.evaluate("[...window.__card.shadowRoot.querySelectorAll('#debug-required li')].map(li => [li.dataset.mode, li.dataset.status, li.textContent.replace(/\\s+/g, ' ').trim()])")
    report = lambda page, mask=False: page.evaluate(f"window.__card._buildDebugReport({'true' if mask else 'false'})") or ""
    line = lambda rep: next((l for l in rep.split("\n") if l.startswith("- `battery`:")), "")
    cases = [
        ({}, "ok", "gefunden", "found (`30`)"),
        ({"disable": ["sensor.evcc_battery_soc"]}, "disabled", "In Home Assistant deaktiviert", "**disabled** in the entity registry"),
        ({"move": {"sensor.evcc_battery_soc": "sensor.hausbatterie_soc"}}, "renamed", "Heißt jetzt sensor.hausbatterie_soc", "**renamed** to `sensor.hausbatterie_soc`"),
        ({"drop": ["sensor.evcc_battery_soc"]}, "missing", "ha-evcc hat sie nicht angelegt", "**missing** (not in the entity registry)"),
        ({"set": {"sensor.evcc_battery_soc": "unavailable"}}, "unavailable", "nicht verfügbar", "**unavailable**"),
    ]
    for kw, status, view_text, report_text in cases:
        page = new_page(browser, 480, 1600)
        errors = open_card(page, port, mode="debug", **kw)
        got = req(page)
        t.check(not errors and got and got[0][:2] == ["battery", status] and view_text in got[0][2],
                f"{status}: the view says so", json.dumps(got)[:300])
        t.check(report_text in line(report(page)), f"{status}: the report says so", line(report(page)))
        done(page)
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="debug", move={"sensor.evcc_battery_soc": "sensor.hausbatterie_soc"})
    t.check("hausbatterie" not in line(report(page, mask=True)) and "renamed** to `sensor.…`" in line(report(page, mask=True)),
            "masked report: the new id is left out", line(report(page, mask=True)))
    done(page)

    # Masked, the configuration names no loadpoint, vehicle, picture address or
    # entity of the vehicle's integration, and a loadpoint has the same mask in
    # the configuration and in the table.
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="debug")
    page.evaluate("""() => { window.__card._debugReturn = { mode: 'vehicle', title: 'Mein Auto', vehicle: 'ex30', vehicles: ['id7'],
        repeating_plan_vehicles: ['EX30'], loadpoints: ['openwb', 'wp'], no_plan: ['wp'], no_pv: true, stats_exclude_loadpoints: ['wp'],
        vehicle_image: 'https://home.example.org/ex30.png', vehicle_image_connected: '/local/ex30-plugged.png',
        vehicle_entities: { location: 'device_tracker.volvo_ex30_standort', actions: ['button.volvo_ex30_flash'] } }; }""")
    rep = report(page, mask=True)
    cfg = rep.split("**Card configuration**", 1)[-1].split("```", 2)[1] if "**Card configuration**" in rep else ""
    leaks = [w for w in ("ex30", "id7", "example.org", "volvo", "mein auto", "openwb", "wp\n", "- wp") if w in cfg.lower()]
    t.check(cfg and not leaks, "masked report: the configuration names no loadpoint, vehicle, picture or vehicle entity",
            f"leaks {leaks}: {cfg[:400]}")
    t.check("vehicle: vehicle_1" in cfg and "- vehicle_2" in cfg and "repeating_plan_vehicles:\n  - vehicle_1" in cfg
            and '"location":"device_tracker.***"' in cfg and "no_pv: true" in cfg,
            "masked report: vehicles as vehicle_N (EX30 and ex30 alike), entity ids keep their domain, true stays", cfg[:400])
    t.check("no_plan:\n  - lp_2" in cfg and "stats_exclude_loadpoints:\n  - lp_2" in cfg and "loadpoints:\n  - lp_1\n  - lp_2" in cfg
            and "| `lp_2` |" in rep,
            "masked report: one mask per loadpoint, in the configuration and the table alike", cfg[:400])
    done(page)
    # Without a clipboard (HA over http) the report stays in a text field to
    # copy by hand. Field and note keep through the renders that follow, the
    # mask toggle builds the field anew, a copy that works removes it.
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="debug")
    page.evaluate("""() => Object.defineProperty(navigator, 'clipboard', { configurable: true,
        value: { writeText: () => Promise.reject(new Error('no clipboard')) } })""")
    page.locator(in_card(".debug-copy-btn")).click(); page.wait_for_timeout(300)
    push_states(page)
    ta = page.locator(in_card("textarea.debug-fallback-ta"))
    toast = page.locator(in_card(".debug-toast:not([hidden])"))
    t.check(ta.count() == 1 and ta.input_value().startswith("<details>") and "openwb" in ta.input_value() and toast.count() == 1,
            "no clipboard: the report field and the note stay through a render", f"{ta.count()} field(s), {toast.count()} note(s)")
    page.locator(in_card(".debug-mask-toggle")).check(); page.wait_for_timeout(200)
    t.check(ta.count() == 1 and ta.input_value().startswith("<details>") and "openwb" not in ta.input_value(),
            "names masked: the field holds the masked report", ta.input_value()[:200] if ta.count() else "no field")
    page.locator(in_card(".debug-mask-toggle")).uncheck(); page.wait_for_timeout(200)
    t.check(ta.count() == 1 and "openwb" in ta.input_value(), "unmasked again: the field names the loadpoint", f"{ta.count()} field(s)")
    page.evaluate("""() => Object.defineProperty(navigator, 'clipboard', { configurable: true,
        value: { writeText: () => Promise.resolve() } })""")
    page.locator(in_card(".debug-copy-btn")).click(); page.wait_for_timeout(300)
    t.check(ta.count() == 0 and page.locator(in_card(".debug-toast.ok:not([hidden])")).count() == 1,
            "a copy that works removes the field and says so", f"{ta.count()} field(s)")
    page.wait_for_timeout(3000)
    t.check(toast.count() == 0, "the note goes after 3 s", f"{toast.count()} note(s)")
    done(page)
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="debug", drop=["sensor.evcc_battery_soc"])
    page.evaluate("window.__card._registryRead = false; window.__card._lastRenderKey = null; window.__card._render()")
    settle(page)
    got = req(page)
    t.check(got and "nur ein Administrator" in got[0][2] and "may also be disabled or renamed" in line(report(page)),
            "registry not readable: missing, maybe disabled or renamed", json.dumps(got)[:200])
    done(page)
    # opened from a battery card through its note: the battery mode leads
    page = new_page(browser, 480, 1600)
    open_card(page, port, mode="battery", drop=["sensor.evcc_battery_soc"])
    page.locator(in_card('.battery-block button[data-action="open-debug"]')).click(); settle(page)
    got = req(page)
    t.check(got and got[0][:2] == ["battery", "missing"], "the debug view opened from the battery note shows its status", json.dumps(got)[:200])
    done(page)

# The forecast mode on a dynamic tariff (test/mock-hass.js `dynamic`): prices
# by time of day, known until the end of tomorrow. The clock stands on a
# Friday evening, so the rest of today joins tomorrow's page.
FC_TIME   = "2026-09-18T20:15:00+02:00"
FC_LIMITS = {"number.evcc_openwb_smart_cost_limit": 0.22, "number.evcc_battery_grid_charge_limit": 0.18}


def forecast_mode(browser, port, t):
    def fc_page(time=FC_TIME, **kw):
        page = new_page(browser, 480, 1200)
        page.clock.set_fixed_time(time)
        errors = open_card(page, port, config=kw.pop("config", {"mode": "forecast"}), **kw)
        return page, errors
    text = lambda page, sel: page.evaluate(f"() => [...window.__card.shadowRoot.querySelectorAll({json.dumps(sel)})].map(e => e.textContent.replace(/\\s+/g, ' ').trim())")
    click = lambda page, sel: (page.evaluate(f"() => window.__card.shadowRoot.querySelector({json.dumps(sel)}).click()"), settle(page))
    count = lambda page, sel: page.locator(in_card(sel)).count()
    kinds = lambda page: sorted({c.get("kind") for c in page.evaluate("window.__hass.wsCalls") if c["type"] == "evcc_intg/forecast"})

    t.group("forecast - header")
    page, errors = fc_page(dynamic=True, set=FC_LIMITS)
    t.check(not errors, "renders without errors", "; ".join(errors)[:300])
    t.check(text(page, ".fc-now") == ["36,4ct"], "the price now, large", str(text(page, ".fc-now")))
    stats = text(page, "button.fc-jump.batt-stat")
    t.check(stats == ["Tiefstwert17,0 ct · morgen 11:00", "Höchstwert37,2 ct · 20:45"], "lowest and highest price ahead with their time", str(stats))
    t.check(text(page, ".fc-chip") == ["Jetzt teuer"], "the chip says how the price now ranks", str(text(page, ".fc-chip")))
    t.check(text(page, "button.fc-hint") == ["günstig ab morgen 00:00 · in 3 h 45 min"], "when it turns cheap, and how long until then", str(text(page, "button.fc-hint")))

    t.group("forecast - chart and pages")
    t.check(text(page, ".opt-step-label") == ["Heute und morgen"], "a short rest of today joins tomorrow", str(text(page, ".opt-step-label")))
    t.check(page.locator(in_card('button.fc-step[data-fc-step="-1"]')).is_disabled(), "no page before the first")
    t.check([n.split("heute")[0] for n in text(page, ".opt-lane-name")] == ["PV-Prognose", "Strompreis"], "the solar forecast on top, the price below", str(text(page, ".opt-lane-name")))
    bars, cheap = count(page, ".fc-bar"), count(page, ".fc-bar.fc-cheap")
    t.check(bars == 111, "a bar per quarter hour from now to the end of tomorrow", str(bars))
    t.check(30 <= cheap <= 45, "about a third of them green", f"{cheap} of {bars}")
    t.check(count(page, "line.fc-limit-smart") == 1 and count(page, "line.fc-limit-batt") == 1, "the smart cost limit and the grid charge limit as lines")
    leg = page.evaluate("() => [...window.__card.shadowRoot.querySelectorAll('.fc-leg-limit')].map(e => [e.dataset.moreInfo, e.textContent.trim()])")
    t.check(leg == [["number.evcc_openwb_smart_cost_limit", "Smart-Laden 22,0 ct"], ["number.evcc_battery_grid_charge_limit", "Speicher-Netzladen 18,0 ct"]],
            "the limits in the legend with their value, opening their entity", str(leg))
    pv = text(page, ".fc-lane-sub")
    t.check(len(pv) == 1 and pv[0].startswith("heute noch ") and " · morgen " in pv[0], "the solar energy of the days on the page", str(pv))
    # The price goes on to the end of the day after tomorrow, the solar
    # forecast ends tomorrow at noon: tomorrow is not a whole day of it.
    sums = page.evaluate("""() => { const c = window.__card, H = 3600e3, Q = 15 * 60e3;
      const t0 = Math.floor(Date.now() / Q) * Q, day = new Date(); day.setHours(0, 0, 0, 0);
      const d1 = day.getTime() + 24 * H, d3 = d1 + 48 * H;
      const rates = (e, v) => { const out = []; for (let t = t0; t < e; t += Q) out.push({ start: new Date(t).toISOString(), end: new Date(t + Q).toISOString(), value: v }); return out; };
      const m = c._fcModel({ rates: rates(d3, 0.3) }, null, { rates: rates(d1 + 12 * H, 1000) }, null, t0);
      return c._fcPages(m).map(p => c._fcSolarSums(m, p)); }""")
    t.check(len(sums) == 2 and sums[0].startswith("heute noch ") and "morgen" not in sums[0] and sums[1] == "",
            "a day the solar forecast ends in has no sum, also when the price goes on", str(sums))
    det = text(page, ".fc-detail .opt-dt")
    t.check(det == ["Fr 20:15 bis 20:30jetzt"], "the values of now under the chart", str(det))

    # The lowest price opens its slot; the arrow keys walk on from there.
    click(page, "button.fc-jump.batt-stat")
    t.check(text(page, ".fc-detail .opt-dt") == ["Sa 11:00 bis 11:15in 14 h 45 min"], "the lowest price shows its slot", str(text(page, ".fc-detail .opt-dt")))
    page.locator(in_card(".fc-chart")).focus()
    page.keyboard.press("ArrowRight")
    t.check(text(page, ".fc-detail .opt-dt") == ["Sa 11:15 bis 11:30in 15 h"], "the arrow keys move the cursor", str(text(page, ".fc-detail .opt-dt")))
    vals = text(page, ".fc-detail .opt-dv")
    t.check(len(vals) == 3 and vals[1] == "17,4 ct/kWh" and vals[2].endswith("ct/kWh"), "solar, grid price and feed-in of the slot", str(vals))

    click(page, 'button.fc-step[data-fc-step="1"]')
    t.check(text(page, ".opt-step-label") == ["Sonntag"], "the next page is the next day", str(text(page, ".opt-step-label")))
    t.check(count(page, ".fc-bar") == 0 and "noch keine Preise" in page.locator(in_card(".fc-chart")).inner_text(), "a day without prices says so in the price lane")
    t.check(text(page, ".fc-detail .opt-dv")[1] == "noch kein Preis", "and in the values", str(text(page, ".fc-detail .opt-dv")))
    done(page)

    t.group("forecast - limits and tariffs")
    page, _ = fc_page(dynamic=True, set=FC_LIMITS, attrs={"number.evcc_openwb_smart_cost_limit": {"unit_of_measurement": "g/kWh"}})
    t.check(count(page, "line.fc-limit-smart") == 0 and count(page, "line.fc-limit-batt") == 1, "a CO₂ limit is no line on the price, and without a CO₂ lane none at all")
    done(page)
    page, _ = fc_page(dynamic=True)
    t.check(count(page, ".fc-limit") == 0 and count(page, ".fc-leg-limit") == 0, "limits that are not set draw nothing")
    done(page)
    page, errors = fc_page(time="2026-09-18T12:00:00+02:00", dynamic=True)
    t.check(text(page, ".fc-chip") == ["Jetzt günstig"] and text(page, ".batt-optimizer span:last-child") == ["günstig bis 17:00 · noch 5 h"],
            "cheap now: until when", f"{text(page, '.fc-chip')} {text(page, '.batt-optimizer span:last-child')}")
    t.check(text(page, ".opt-step-label") == ["Heute"], "a long rest of today keeps its own page", str(text(page, ".opt-step-label")))
    done(page)
    page, errors = fc_page()
    t.check(not errors and count(page, ".fc-bar") == 0 and count(page, "button.fc-jump") == 0 and count(page, ".fc-chip") == 0,
            "a fixed price: no price lane, no lowest and highest", "; ".join(errors)[:300])
    t.check(text(page, ".fc-now") == ["20,2ct"] and len(text(page, ".opt-lane-name")) == 1 and text(page, ".opt-lane-name")[0].startswith("PV-Prognose"), "the price now, then the solar forecast alone",
            f"{text(page, '.fc-now')} {text(page, '.opt-lane-name')}")
    done(page)

    t.group("forecast - CO₂")
    co2 = {"number.evcc_openwb_smart_cost_limit": {"unit_of_measurement": "g/kWh"}}
    page, errors = fc_page(dynamic=True, tariff="co2", set={**FC_LIMITS, "number.evcc_openwb_smart_cost_limit": 250}, attrs=co2)
    lanes = [n.split("heute")[0] for n in text(page, ".opt-lane-name")]
    t.check(not errors and lanes == ["PV-Prognose", "Strompreis", "CO₂-Intensität"], "evcc optimizes for CO₂: a lane for it under the price", f"{lanes} {errors}")
    where = page.evaluate("""() => [...window.__card.shadowRoot.querySelectorAll('.opt-lane')].map(l => [l.querySelectorAll('line.fc-limit-smart').length, l.querySelectorAll('line.fc-limit-batt').length])""")
    t.check(where == [[0, 0], [0, 1], [1, 0]], "the limit in g/kWh on the CO₂ lane, the grid charge limit in a price on the price lane", str(where))
    t.check(count(page, ".opt-lane:nth-child(3) .fc-bar.fc-cheap") > 0, "the cleanest third green")
    leg = text(page, ".fc-leg-limit")
    t.check("Smart-Laden 250 g" in leg and "Speicher-Netzladen 18,0 ct" in leg, "each limit in the legend in its unit", str(leg))
    rows = text(page, ".fc-detail .opt-dk")
    t.check(rows[:3] == ["PV-Prognose", "Strompreis", "CO₂-Intensität"] and text(page, ".fc-detail .opt-dv")[2].endswith(" g/kWh"), "the CO₂ value of the slot under the chart", f"{rows} {text(page, '.fc-detail .opt-dv')}")
    done(page)
    page, _ = fc_page(dynamic=True)
    t.check("CO₂-Intensität" not in text(page, ".opt-lane-name"), "evcc optimizes for the price: no CO₂ lane", str(text(page, ".opt-lane-name")))
    done(page)

    # The bar lanes span the range of their values (#206): above zero they start
    # a round step below the lowest, as evcc's price chart with zoom, and name
    # the lowest and highest value of the page in a tag above its bar.
    t.group("forecast - a fixed tariff with cheaper nights")
    # 28.1 ct from 05:00 to midnight, the dearest price and more than two
    # thirds of the slots: it is the middle, the nights are the cheap ones (#213).
    page, errors = fc_page(dynamic="fixed")
    t.check(not errors and text(page, ".fc-chip") != ["Jetzt günstig"], "28.1 ct now is not cheap", f"{text(page, '.fc-chip')} {errors}")
    t.check(text(page, "button.fc-hint") == ["günstig ab morgen 00:00 · in 3 h 45 min"], "cheap from midnight", str(text(page, "button.fc-hint")))
    # The page runs from 20:15 to the end of tomorrow: slot 15 is midnight.
    green = page.evaluate("""() => [...window.__card.shadowRoot.querySelectorAll('.opt-lane')[1].querySelectorAll('.fc-bar')]
        .map((b, k) => b.classList.contains('fc-cheap') ? k : -1).filter(k => k >= 0)""")
    t.check(green == list(range(15, 35)), "green from 00:00 to 05:00 and nowhere else, 28.1 ct included", str(green))
    done(page)

    t.group("forecast - scale and tags")
    # The grid line labels of lane i, bottom up, and its tags as [class, text, x, y, w].
    axis = lambda page, i: page.evaluate(f"""() => [...window.__card.shadowRoot.querySelectorAll('.opt-lane')[{i}]
        .querySelectorAll('svg > text[text-anchor=end]')].map(e => e.textContent)""")
    tags = lambda page, i: page.evaluate(f"""() => [...window.__card.shadowRoot.querySelectorAll('.opt-lane')[{i}].querySelectorAll('.fc-tag')]
        .map(g => {{ const r = g.querySelector('rect'), w = g.ownerSVGElement.viewBox.baseVal.width;
          return [g.classList[1], g.textContent, +r.getAttribute('x'), +r.getAttribute('y'), +r.getAttribute('width'), w]; }})""")
    page, errors = fc_page(dynamic="high")
    t.check(not errors and axis(page, 1) == ["30", "40", "50", "60 ct"], "prices from 39 to 59 ct: the lane runs from 30 to 60 ct, not from 0", f"{axis(page, 1)} {errors}")
    tg = tags(page, 1)
    t.check([g[:2] for g in tg] == [["fc-tag-min", "39,0 ct"], ["fc-tag-max", "59,2 ct"]], "the lowest and the highest price of the page in a tag", str(tg))
    t.check(all(20 <= x and x + w <= W and y >= 0 for _, _, x, y, w, W in tg), "the tags stay inside the chart, also the one at its left edge", str(tg))
    rect = page.evaluate("""() => { const l = window.__card.shadowRoot.querySelectorAll('.opt-lane')[1];
        const bars = [...l.querySelectorAll('.fc-bar')].map(b => +b.getAttribute('y') + +b.getAttribute('height'));
        return [Math.min(...bars), Math.max(...bars)]; }""")
    t.check(abs(rect[0] - rect[1]) < 0.2, "every bar grows from the bottom of the lane", str(rect))
    click(page, 'button.fc-step[data-fc-step="1"]')
    t.check(tags(page, 1) == [], "a page without prices has no tags", str(tags(page, 1)))
    done(page)
    page, _ = fc_page(dynamic=True, set=FC_LIMITS)
    t.check(axis(page, 1) == ["10", "20", "30", "40 ct"], "the limits count for the range: 17 to 37 ct with limits at 18 and 22 ct", str(axis(page, 1)))
    done(page)
    page, _ = fc_page(dynamic=True, set={**FC_LIMITS, "number.evcc_openwb_smart_cost_limit": 0.05})
    t.check(axis(page, 1) == ["0", "10", "20", "30", "40 ct"], "a limit far below the prices widens the lane down to it", str(axis(page, 1)))
    done(page)
    # A tag covers no bar and not the other tag, on every page (#213): the
    # rectangles of the bars it spans end below it.
    clash = lambda page, i: page.evaluate(f"""() => {{
        const l = window.__card.shadowRoot.querySelectorAll('.opt-lane')[{i}];
        const box = e => ({{ x: +e.getAttribute('x'), y: +e.getAttribute('y'), w: +e.getAttribute('width'), h: +e.getAttribute('height') }});
        const hit = (a, b) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
        const tags = [...l.querySelectorAll('.fc-tag rect')].map(box), bars = [...l.querySelectorAll('.fc-bar')].map(box);
        return [tags.length, tags.flatMap(t => bars.filter(b => hit(t, b))).length, tags.length == 2 && hit(tags[0], tags[1])]; }}""")
    for variant in ("fixed", "high", "negative", True):
        page, errors = fc_page(dynamic=variant)
        seen = []
        for _ in range(3):
            seen.append(clash(page, 1))
            click(page, 'button.fc-step[data-fc-step="1"]')
        t.check(not errors and any(n == 2 for n, _, _ in seen) and all(c == 0 and not o for _, c, o in seen),
                f"tariff {variant}: the tags cover no bar and not each other", str(seen))
        done(page)
    # At 23:45 the dearest price is the first slot and the cheapest the next
    # one: the tags would meet at the left edge, the lowest moves aside.
    page, errors = fc_page(time="2026-09-18T23:45:00+02:00", dynamic="fixed")
    tg, seen = tags(page, 1), clash(page, 1)
    t.check(not errors and [g[:2] for g in tg] == [["fc-tag-min", "10,0 ct"], ["fc-tag-max", "28,1 ct"]] and seen[1:] == [0, False],
            "the dearest slot right before the cheapest: both tags, apart, over no bar", f"{tg} {seen}")
    done(page)

    page, errors = fc_page(dynamic="negative")
    t.check(not errors and axis(page, 1) == ["-20", "0", "20", "40 ct"], "prices below zero keep the zero line", f"{axis(page, 1)} {errors}")
    t.check([g[:2] for g in tags(page, 1)] == [["fc-tag-min", "-3,0 ct"], ["fc-tag-max", "37,2 ct"]], "and name the lowest one below zero", str(tags(page, 1)))
    done(page)
    # The chart is drawn in its width on screen, so its text keeps one size:
    # 11 px on a narrow card as on a wide one, and again after a resize.
    px = lambda page: page.evaluate("""() => { const svg = window.__card.shadowRoot.querySelector('.fc-chart-svg');
        const label = svg.querySelector('text'), r = svg.getBoundingClientRect();
        return [svg.viewBox.baseVal.width, Math.round(r.width), +label.getAttribute('font-size') * r.width / svg.viewBox.baseVal.width]; }""")
    # Before the first measurement the card's width less its padding and the
    # border of ha-card stands in. Without a ResizeObserver that is all there
    # is: it must already be the width on screen, or every chart is drawn
    # twice, and a check right after loading can catch the first drawing.
    # A context of its own: the init script would stay with a pooled page.
    ctx = browser.new_context(viewport={"width": 480, "height": 1200}, timezone_id=TIMEZONE, locale=LOCALE)
    page = ctx.new_page()
    page.clock.set_fixed_time(FC_TIME)
    page.add_init_script("delete window.ResizeObserver")
    open_card(page, port, config={"mode": "forecast"}, dynamic=True, width=334)
    vw, rw, _ = px(page)
    t.check(vw == rw, "unmeasured: the first drawing already has the width on screen", f"viewBox {vw}, on screen {rw}")
    ctx.close()
    for width in (334, 600):
        page, errors = fc_page(dynamic=True, width=width)
        vw, rw, font = px(page)
        t.check(not errors and abs(vw - rw) <= 1 and abs(font - 11) < 0.2, f"card {width} px: the chart drawn 1:1, its text 11 px", f"viewBox {vw}, on screen {rw}, text {font:.1f} px {errors}")
        if width == 600:
            page.evaluate("document.getElementById('host').style.setProperty('--w', '420px')")
            page.wait_for_function("() => { const s = window.__card.shadowRoot.querySelector('.fc-chart-svg'); return Math.abs(s.viewBox.baseVal.width - s.getBoundingClientRect().width) <= 1; }", timeout=3000)
            settle(page)
            vw2, rw2, font2 = px(page)
            t.check(vw2 < vw and abs(vw2 - rw2) <= 1 and abs(font2 - 11) < 0.2, "a narrower card draws the chart again in its new width", f"viewBox {vw} -> {vw2}, on screen {rw2}, text {font2:.1f} px")
            page.mouse.move(*page.evaluate("""() => { const r = window.__card.shadowRoot.querySelector('.fc-chart-svg:last-of-type').getBoundingClientRect(); return [r.right - 3, r.top + r.height / 2]; }"""))
            settle(page)
            t.check(text(page, ".fc-detail .opt-dt")[0].startswith("Sa 23:45"), "and the pointer finds the slot under it in the new geometry", str(text(page, ".fc-detail .opt-dt")))
        done(page)

    page, _ = fc_page(dynamic=True, tariff="co2", attrs=co2)
    tg = tags(page, 2)
    t.check([g[0] for g in tg] == ["fc-tag-min", "fc-tag-max"] and all(g[1].endswith(" g") for g in tg), "the CO₂ lane names its lowest and highest value in g", str(tg))
    done(page)

    t.group("forecast - sections")
    page, errors = fc_page(dynamic=True, set=FC_LIMITS, config={"mode": "forecast", "sections": ["solar"]})
    t.check(not errors and count(page, ".fc-now") == 0 and count(page, ".fc-bar") == 0 and [n.split("heute")[0] for n in text(page, ".opt-lane-name")] == ["PV-Prognose"],
            "solar only: no price header, no price lane", f"{text(page, '.opt-lane-name')} {errors}")
    t.check(text(page, ".fc-detail .opt-dk") == ["PV-Prognose"], "and only solar under the chart", str(text(page, ".fc-detail .opt-dk")))
    t.check(kinds(page) == ["solar"], "solar only: asks ha-evcc for the solar forecast alone", str(kinds(page)))
    done(page)
    page, _ = fc_page(dynamic=True, tariff="co2", config={"mode": "forecast", "sections": ["price", "co2"]})
    t.check(text(page, ".opt-lane-name") == ["Strompreis", "CO₂-Intensität"] and text(page, ".fc-now") == ["36,4ct"],
            "price and CO₂: the header and both lanes, no solar", str(text(page, ".opt-lane-name")))
    t.check(kinds(page) == ["feedin", "grid", "planner"], "price and CO₂: no solar forecast asked for", str(kinds(page)))
    done(page)
    # #214: a card with the price alone must not ask for the solar forecast,
    # ha-evcc would keep fetching it from evcc in the background.
    page, errors = fc_page(dynamic=True, config={"mode": "forecast", "sections": ["price"]})
    t.check(not errors and text(page, ".fc-now") == ["36,4ct"] and text(page, ".opt-lane-name") == ["Strompreis"],
            "price only: the header and the price lane", f"{text(page, '.opt-lane-name')} {errors}")
    t.check(kinds(page) == ["feedin", "grid"], "price only: asks for grid and feed-in, not solar or planner", str(kinds(page)))
    done(page)
    # A fixed price has no lane of its own: with nothing else to draw, the
    # header stands alone instead of an empty timeline.
    page, errors = fc_page(config={"mode": "forecast", "sections": ["price"]})
    t.check(not errors and count(page, ".fc-now") == 1 and count(page, ".opt-section") == 0 and count(page, ".fc-chart") == 0,
            "a fixed price alone: the header, no empty timeline", f"now={count(page, '.fc-now')} sections={count(page, '.opt-section')} {errors}")
    done(page)
    page, errors = fc_page(config={"mode": "forecast"})
    t.check(not errors and count(page, ".opt-section") == 1 and text(page, ".opt-lane-name")[0].startswith("PV-Prognose"),
            "a fixed price with the solar forecast: the timeline with the solar lane", str(text(page, ".opt-lane-name")))
    done(page)
    page, _ = fc_page(config={"mode": "loadpoint"})
    t.check(kinds(page) == [], "a mode without a forecast asks for none", str(kinds(page)))
    done(page)
    # The currency of the stats and the optimizer comes from the cache or the
    # unit of the tariff sensor: a request would put the grid tariff into
    # ha-evcc's refresh for good.
    for mode in ("stats", "optimizer"):
        page, errors = fc_page(config={"mode": mode}, optimizer="plan", battery_ext=True)
        shown = " ".join(page.evaluate("window.__card.shadowRoot.textContent").split())
        t.check(not errors and kinds(page) == [] and "€" in shown,
                f"the {mode} mode shows € and asks for no tariff", f"{kinds(page)} {shown[:120]} {errors}")
        done(page)
    page, _ = fc_page(config={"mode": "forecast", "sections": []})
    t.check(text(page, ".opt-note") == ["Für die Vorhersage ist kein Bereich ausgewählt."], "an empty list says so", str(text(page, ".opt-note")))
    done(page)

    t.group("forecast - without a forecast")
    for kw, want, name in (
        ({"caps_version": "2026.6.3"}, "Die Vorhersage braucht ha-evcc 2026.6.4 oder neuer.", "ha-evcc below the minimum: names the version"),
        ({"ws": False}, "Die Vorhersage braucht ha-evcc 2026.6.4 oder neuer.", "ha-evcc without the data API: names the version"),
    ):
        page, errors = fc_page(**kw)
        t.check(text(page, ".opt-note") == [want], name, f"{text(page, '.opt-note')} {errors}")
        done(page)
    # Rates that lie behind or carry nothing usable draw a note, no NaN.
    page, _ = fc_page()
    got = page.evaluate("""() => {
      const c = window.__card;
      for (const k of ["grid", "solar", "feedin"]) {
        const e = c._wsCache["forecast:" + k];
        e.result = { data: { ...e.result.data, rates: [{ start: "2020-01-01T00:00:00Z", end: "2020-01-01T00:15:00Z", value: 1 }, { start: "x", end: null, value: "y" }] } };
        e.ts = Date.now();
      }
      c._render();
      return c.shadowRoot.querySelector(".fc-block").textContent.replace(/\\s+/g, " ").trim();
    }""")
    t.check(got.endswith("evcc hat keine Vorhersage für die nächsten Stunden.") and "NaN" not in got and "undefined" not in got, "old or broken rates: a note", got)
    done(page)


def plan_block(browser, port, t):
    """The plan block between a change and HA's answer: values HA loses for a
    moment, a delete HA has not reported yet, a reset while the card is off
    the page, the preview a pending input asks for, and whose previews a
    reset drops."""
    previews = lambda page: [c for c in page.evaluate("window.__hass.wsCalls") if c["type"] == "evcc_intg/plan_preview"]
    soc_val  = lambda page: page.locator(in_card("button.plan-soc-val")).inner_text().strip()
    time_val = lambda page: page.locator(in_card("input.plan-time-input")).input_value()
    PLAN = {"sensor.evcc_openwb_effective_plan_time": "2026-09-19T08:00:00+00:00", "sensor.evcc_openwb_effective_plan_soc": "70",
            "sensor.evcc_openwb_vehicle_plans_time": "2026-09-19T08:00:00+00:00"}

    t.group("plan - a value HA loses for a moment")
    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, set=PLAN)
    settle(page); page.wait_for_timeout(700)
    before = (soc_val(page), time_val(page), len(previews(page)))
    gone = {k: "unavailable" for k in PLAN}
    push_states(page, gone); settle(page)
    during = (soc_val(page), time_val(page))
    push_states(page, PLAN); settle(page); page.wait_for_timeout(700)
    after = (soc_val(page), time_val(page), len(previews(page)))
    t.check(before[:2] == ("70 %", "2026-09-19T10:00") and during == before[:2] and after == before and not errors,
            "the inputs stay while the plan is unavailable, and its return fills nothing anew nor asks for a preview", f"{before} {during} {after}")
    done(page)
    # A block that starts while the plan is unavailable fills once it is there.
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, set={k: "unavailable" for k in PLAN})
    push_states(page, PLAN); settle(page)
    t.check((soc_val(page), time_val(page)) == ("70 %", "2026-09-19T10:00"), "a block started without the plan fills once HA has it",
            f"{soc_val(page)} {time_val(page)}")
    done(page)

    t.group("plan - deleted, HA not reporting it yet")
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, set={**PLAN, "binary_sensor.evcc_openwb_plan_active": "on"})
    settle(page); page.wait_for_timeout(700)
    t.check(soc_val(page) == "70 %" and time_val(page) == "2026-09-19T10:00", "the plan fills the inputs", f"{soc_val(page)} {time_val(page)}")
    page.locator(in_card("button.plan-btn.delete")).click(); page.wait_for_timeout(300); settle(page)
    page.wait_for_timeout(700)
    last = previews(page)[-1] if previews(page) else {}
    t.check(soc_val(page) == "90 %" and time_val(page) == "2026-09-19T07:00" and str(last.get("value")) == "90",
            "after the delete the inputs are those of no plan (the vehicle's limit) and so is the preview, not the plan just deleted",
            f"{soc_val(page)} {time_val(page)} {json.dumps(last)}")
    push_states(page); settle(page)
    t.check(soc_val(page) == "90 %", "and stay so while HA still reports the plan", soc_val(page))
    push_states(page, {"binary_sensor.evcc_openwb_plan_active": "off", "sensor.evcc_openwb_effective_plan_time": "unknown",
                       "sensor.evcc_openwb_effective_plan_soc": "0", "sensor.evcc_openwb_vehicle_plans_time": "unknown"}); settle(page)
    t.check(soc_val(page) == "90 %" and time_val(page) == "2026-09-19T07:00", "HA reports the delete: the same values", f"{soc_val(page)} {time_val(page)}")
    done(page)
    # evcc keeps the plan (the delete did not take): after 90 s the badge lets
    # go, and the inputs show the plan HA reports again.
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, set={**PLAN, "binary_sensor.evcc_openwb_plan_active": "on"})
    page.evaluate("() => { window.__card._planBadgeMs = 2000; }")
    page.locator(in_card("button.plan-btn.delete")).click(); page.wait_for_timeout(300)
    during = soc_val(page)
    page.wait_for_timeout(2200); settle(page)
    t.check(during == "90 %" and soc_val(page) == "70 %" and time_val(page) == "2026-09-19T10:00",
            "a delete evcc does not take: after the badge the inputs show the plan again", f"{during} -> {soc_val(page)} {time_val(page)}")
    done(page)

    # Deleted, then a new plan saved before HA reported the delete: the inputs
    # keep the plan just saved, not the deleted one HA still reports.
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, set={**PLAN, "binary_sensor.evcc_openwb_plan_active": "on"})
    page.locator(in_card("button.plan-btn.delete")).click(); page.wait_for_timeout(300); settle(page)
    page.locator(in_card("input.plan-time-input")).fill("2026-09-19T12:00"); page.locator(in_card("input.plan-time-input")).dispatch_event("change")
    page.wait_for_timeout(200)
    page.locator(in_card("button.plan-btn.save")).click(); page.wait_for_timeout(400); settle(page)
    push_states(page); settle(page)
    t.check(time_val(page) == "2026-09-19T12:00" and soc_val(page) == "90 %",
            "a plan saved after a delete keeps its inputs while HA still reports the deleted one", f"{soc_val(page)} {time_val(page)}")
    done(page)

    # A source entity that stays unavailable for good (restored by HA after
    # ha-evcc stopped creating it) does not stop the inputs following HA.
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, set={**PLAN, "sensor.evcc_openwb_effective_limit_soc": "unavailable"})
    t.check(soc_val(page) == "70 %", "the plan fills the inputs, a source unavailable", soc_val(page))
    push_states(page, {"sensor.evcc_openwb_effective_plan_soc": "60", "sensor.evcc_openwb_effective_plan_time": "2026-09-19T09:00:00+00:00",
                       "sensor.evcc_openwb_vehicle_plans_time": "2026-09-19T09:00:00+00:00"}); settle(page)
    t.check(soc_val(page) == "60 %" and time_val(page) == "2026-09-19T11:00",
            "a plan changed in evcc reaches the inputs although one source stays unavailable", f"{soc_val(page)} {time_val(page)}")
    done(page)

    t.group("plan - a reset while the card is off the page")
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, set=PLAN)
    page.evaluate("""() => { const c = window.__card;
      c._planState.openwb.soc = 33; c._planState.openwb.dirty = true; c._planEnergySent.openwb = 12;
      c._lastRenderKey = null; c._render();
      // as after a render from HA: the key of the states it drew
      c._lastRenderKey = c._buildRenderKey(c._hass);
      window.__shown = c.shadowRoot.querySelector('button.plan-soc-val').textContent.trim();
      window.__host = c.parentNode; window.__host.removeChild(c);
      c._planReset({ lpName: 'openwb', energy: null, cleared: true }); }""")
    off = page.evaluate("() => { const s = window.__card._planState.openwb; return { shown: window.__shown, soc: s.soc, dirty: s.dirty, sent: window.__card._planEnergySent.openwb ?? null }; }")
    page.evaluate("() => window.__host.appendChild(window.__card)"); settle(page)
    t.check(off == {"shown": "33 %", "soc": None, "dirty": False, "sent": None} and soc_val(page) == "70 %",
            "the detached card resets itself and shows it when it is back", f"{off} {soc_val(page)}")
    done(page)

    t.group("plan - a pending preview asks for what the inputs say then")
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, set=PLAN)
    settle(page); page.wait_for_timeout(700)
    n = len(previews(page))
    page.evaluate("() => { const c = window.__card; c._requestPlanPreview('openwb'); c._planState.openwb.time = null; }")
    page.wait_for_timeout(800)
    sent = previews(page)[n:]
    t.check(not any(str(c.get("timestamp", "")).startswith("1970") for c in sent) and not sent,
            "inputs emptied while the preview waited: no preview for 1970, none at all", json.dumps(sent))
    done(page)

    # A plan setting written (precondition): evcc computes the preview with the
    # settings it holds, so the preview under the new setting is asked for once
    # HA reports it, not before (it would be the old one under the new key).
    t.group("plan - a setting written, the preview once HA reports it")
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, set=PLAN)
    settle(page); page.wait_for_timeout(700)
    page.evaluate("""() => { const c = window.__card;
      c._hass.callService = (domain, service, data) => { window.__hass.serviceCalls.push({ domain, service, data }); return Promise.resolve(); }; }""")
    n = len(previews(page))
    sel = page.locator(in_card("select.plan-precondition-select"))
    new = next(o for o in sel.evaluate("s => [...s.options].map(o => o.value)") if o != sel.input_value())
    sel.select_option(new)
    page.wait_for_timeout(1000); settle(page)
    before = len(previews(page)) - n
    push_states(page, {"select.evcc_openwb_plan_strategy_precondition": new}); settle(page)
    page.wait_for_timeout(700); settle(page)
    t.check(before == 0 and len(previews(page)) - n == 1, "no preview while HA has not reported the setting, one once it has",
            f"{before} before, {len(previews(page)) - n} after")
    done(page)

    # Save and delete sit below the preview. The loading note was lower than the
    # chart, so they moved up and down again around every new preview, and a
    # click pressed before and released after that move was lost.
    t.group("plan - the buttons stay put while a preview loads")
    WATCH = """() => { const r = window.__card.shadowRoot; window.__tops = new Set(); window.__loads = 0;
      const f = () => { const b = r.querySelector("button.plan-btn.save"); if (b) window.__tops.add(b.getBoundingClientRect().top);
        if (r.querySelector(".plan-preview-loading")) window.__loads++; window.__watch = requestAnimationFrame(f); };
      cancelAnimationFrame(window.__watch); f(); }"""
    seen = lambda page: page.evaluate("({ tops: [...window.__tops], loads: window.__loads })")
    still = lambda s: len(s["tops"]) == 1 and s["loads"] > 0
    def change_time(page):
        page.locator(in_card("input.plan-time-input")).fill("2026-09-19T09:30")
        page.locator(in_card("input.plan-time-input")).dispatch_event("change")
    def change_target(page):
        page.locator(in_card("input.plan-soc-range")).focus(); page.keyboard.press("ArrowLeft")
    for width, extra in ((400, {}), (280, {}), (400, {"size": "large"})):
        page = new_page(browser, 700, 1800)
        open_card(page, port, config={"mode": "plan", "loadpoint": "openwb", **extra}, width=width, set={**PLAN, "binary_sensor.evcc_openwb_plan_active": "on"})
        settle(page); page.wait_for_timeout(700)
        for what, act in (("a save", lambda p: p.locator(in_card("button.plan-btn.save")).click()), ("another time", change_time),
                          ("another target", change_target), ("a delete", lambda p: p.locator(in_card("button.plan-btn.delete")).click())):
            page.evaluate(WATCH); act(page)
            page.wait_for_function("window.__loads > 0 && !!window.__card.shadowRoot.querySelector('.plan-preview > svg rect')")
            page.wait_for_timeout(700)
            got = seen(page)
            t.check(still(got) and page.locator(in_card(".plan-preview svg rect")).count() > 0, f"{width} px {extra or ''}: the buttons do not move through {what}", json.dumps(got))
        # A preview without a chart keeps its own height, and so does the first
        # one, which has nothing before it to go by.
        heights = page.evaluate("""() => { const c = window.__card, r = c.shadowRoot, h = () => r.querySelector(".plan-preview").offsetHeight;
          const read = c._wsPlanPreviewCached, draw = () => { c._lastRenderKey = null; c._render(); return h(); };
          const out = { chart: h() };
          c._planPreviewShown = {}; c._wsPlanPreviewCached = () => null; out.first = draw();
          c._wsPlanPreviewCached = () => ({ error: "x" }); out.error = draw();
          c._wsPlanPreviewCached = () => null; out.errorLoading = draw();
          c._wsPlanPreviewCached = read; draw(); return out; }""")
        t.check(heights["first"] == heights["chart"] or width < 400 and abs(heights["first"] - heights["chart"]) <= 16,
                f"{width} px {extra or ''}: the first loading note takes the space of a chart", json.dumps(heights))
        t.check(heights["error"] == heights["errorLoading"] < heights["chart"], f"{width} px {extra or ''}: after a short note it stays that short", json.dumps(heights))
        done(page)
    page = new_page(browser, 480, 1800)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, set={**PLAN, "binary_sensor.evcc_openwb_plan_active": "on"})
    settle(page); page.wait_for_timeout(700)
    # The answer is held back until the button is pressed, so the chart returns
    # between press and release however fast the machine is.
    page.evaluate("""() => { const c = window.__card, read = c._wsPlanPreviewCached; window.__hold = true;
      c._wsPlanPreviewCached = function (...a) { return window.__hold ? null : read.apply(this, a); };
      window.__draw = () => { c._lastRenderKey = null; c._render(); }; }""")
    page.locator(in_card("button.plan-btn.save")).click()
    page.wait_for_function("!!window.__card.shadowRoot.querySelector('.plan-preview-loading')")
    note = page.evaluate("""() => { const r = window.__card.shadowRoot, s = r.querySelector(".plan-preview-space");
      return { loading: !!r.querySelector(".plan-preview-loading"), hidden: s && getComputedStyle(s).visibility, aria: s?.getAttribute("aria-hidden"),
               text: r.querySelector(".plan-preview").innerText.trim() }; }""")
    t.check(note["loading"] and note["hidden"] == "hidden" and note["aria"] == "true" and note["text"] == json.loads((ROOT / "dist/locales/de.json").read_text())["planPreviewLoading"],
            "while it loads only the note shows, the preview before is neither seen nor read out", json.dumps(note))
    box = page.locator(in_card("button.plan-btn.delete")).bounding_box()
    page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
    page.mouse.down(); held = page.locator(in_card(".plan-preview-loading")).count()
    page.evaluate("window.__hold = false; window.__draw()")
    page.wait_for_function("!!window.__card.shadowRoot.querySelector('.plan-preview > svg rect')")
    page.mouse.up(); page.wait_for_timeout(200)
    calls = [c["service"] for c in svc(page)]
    t.check(held == 1 and calls[-1].startswith("del_"), "a click on delete held while the chart comes back still deletes", f"{held} {calls}")
    done(page)

    t.group("plan - a reset drops the previews of its loadpoint only")
    page = new_page(browser, 480, 1600)
    open_card(page, port, config={"mode": "plan", "loadpoint": "openwb"}, set=PLAN)
    settle(page); page.wait_for_timeout(700)
    kept = page.evaluate("""() => { const c = window.__card;
      c._wsCache['plan:{"loadpoint":2,"kind":"soc","value":"80","timestamp":"x"}|'] = { ts: Date.now(), result: { data: {} } };
      window.dispatchEvent(new CustomEvent('evcc-plan-reset', { detail: { lpName: 'openwb' } }));
      return Object.keys(c._wsCache).filter(k => k.startsWith('plan:')); }""")
    t.check(kept == ['plan:{"loadpoint":2,"kind":"soc","value":"80","timestamp":"x"}|'], "a reset of openwb keeps the preview of loadpoint 2", json.dumps(kept))
    done(page)


def debug_view(browser, port, t):
    """The debug view: the way in from the empty state and back, what it lists
    as orphan, a loadpoint disabled in evcc, open lists through a render."""
    t.group("debug - from the empty state and back")
    page = new_page(browser, 480, 1600)
    errors = open_card(page, port, config={"mode": "loadpoint", "loadpoint": "gibtsnicht"})
    page.locator(in_card('button[data-action="open-debug"]')).click(); settle(page)
    t.check(page.locator(in_card(".debug-back")).count() == 1 and page.locator(in_card(".debug-cfg-note")).count() == 1 and not errors,
            "the empty state leads into the debug view with the way back and the note on the configuration", "")
    t.check("loadpoint: gibtsnicht" in page.evaluate("window.__card._buildDebugReport(false)"),
            "the report names the configuration of the card it came from", "")
    page.evaluate("() => window.__card.shadowRoot.querySelector('.debug-back')?.click()"); settle(page)
    t.check(page.locator(in_card('button[data-action="open-debug"]')).count() == 1 and page.locator(in_card(".debug-section")).count() == 0,
            "back: the card as it was", "")
    page.evaluate("() => window.__card.shadowRoot.querySelector('button[data-action=\"open-debug\"]')?.click()"); settle(page)
    page.evaluate("() => { const c = window.__card; c.setConfig({ mode: 'debug' }); c._lastRenderKey = null; c._render(); }"); settle(page)
    rep = page.evaluate("window.__card._buildDebugReport(false)")
    t.check(page.locator(in_card(".debug-back")).count() == 0 and page.locator(in_card(".debug-cfg-note")).count() == 0
            and "gibtsnicht" not in rep and "restored from empty state" not in rep,
            "a new configuration ends the way back and the note", rep.split("**Card configuration**")[-1][:120])
    done(page)

    t.group("debug - orphans and loadpoints")
    page = new_page(browser, 480, 1800)
    errors = open_card(page, port, mode="debug", set={"binary_sensor.evcc_wp_disabled_in_config": "on"})
    orphans = page.evaluate("""() => [...window.__card.shadowRoot.querySelectorAll('.debug-list li')]
      .filter(li => li.querySelector('.debug-pill.warn')).map(li => li.querySelector('code').textContent)""")
    t.check(not errors and "ex30" not in orphans and "id7" not in orphans, "the vehicles are no orphans", str(orphans))
    rep = page.evaluate("window.__card._buildDebugReport(false)")
    meters = rep.split("**Meters / orphan groups**", 1)[-1].split("**", 1)[0]
    t.check("ex30" not in meters and "id7" not in meters, "the report lists no vehicle as an orphan", meters[:200])
    wp = page.evaluate("""() => { const li = [...window.__card.shadowRoot.querySelectorAll('.debug-list li')].find(l => l.querySelector('code')?.textContent === 'wp');
      return li ? { pills: [...li.querySelectorAll('.debug-pill')].map(p => [p.className, p.textContent.trim()]), missing: !!li.querySelector('.debug-missing') } : null; }""")
    t.check(wp == {"pills": [["debug-pill info", "in evcc deaktiviert"]], "missing": False},
            "a loadpoint disabled in evcc: says so, nothing counted as missing", json.dumps(wp))
    t.check("| `wp` | disabled in evcc |" in rep, "and the report says so too", next((l for l in rep.split("\n") if l.startswith("| `wp`")), ""))
    done(page)

    t.group("debug - an open list stays open")
    page = new_page(browser, 480, 1800)
    open_card(page, port, mode="debug")
    keys = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('details.debug-missing-opt')].map(d => d.dataset.key ?? null)")
    if not keys or keys[0] is None:
        t.fail("the lists of missing optional entities carry a key to open", str(keys))
    else:
        page.locator(in_card(f'details.debug-missing-opt[data-key="{keys[0]}"] summary')).click(); page.wait_for_timeout(100)
        push_states(page); settle(page)
        page.evaluate("() => { const c = window.__card; c._lastRenderKey = null; c._render(); }"); settle(page)
        still = page.evaluate("[...window.__card.shadowRoot.querySelectorAll('details.debug-missing-opt')].filter(d => d.open).map(d => d.dataset.key)")
        t.check(still == [keys[0]], "the list opened stays open through a render, and only that one", f"{keys} {still}")
    done(page)


GROUPS = {"unit": unit, "render": render_smoke, "min_version": min_version, "stats_period": stats_period, "stats_refresh": stats_refresh, "stats_heating": stats_heating, "renderkey": renderkey, "lifecycle": lifecycle, "instance_switch": instance_switch, "price_labels": price_labels, "pressed": pressed_state, "a11y": a11y, "priority_keys": priority_keys, "plan_delete": plan_delete, "chart_touch": chart_touch, "language_numbers": language_numbers, "heating_empty": heating_empty, "charging_time": charging_time, "negative_costs": negative_costs, "phase_countdown": phase_countdown, "smart_cost_active": smart_cost_active, "pv_total": pv_total, "no_values": no_values, "units": units, "axis_zero": axis_zero, "preview_scale": preview_scale, "battery_plan_off": battery_plan_off, "reading_line": reading_line, "band_now": band_now, "plan_instances": plan_instances, "boost": boost_slider, "time_segments": time_segments, "chart_first": chart_first_width, "select_hold": select_hold, "late_registry": late_registry, "detach_drag": detach_mid_drag, "interaction": interactions, "slider_touch": slider_touch, "prices": price_display, "editor": editor, "editor_vehicle_map": editor_vehicle_map, "editor_focus": editor_focus, "editor_instances": editor_instances, "keyboard": keyboard, "morph": morph, "escaping": escaping, "contracts": contracts,
          "tariff": tariff_modes, "traffic": traffic, "priority": priority_dnd, "locales": locales, "discovery": discovery,
          "flow": flow_labels, "cardapi": card_api, "setconfig": setconfig, "widths": widths, "hints": hints, "disabled": disabled_entities, "solar_share": solar_share, "vehicle": vehicle_mode, "battery": battery_mode, "optimizer": optimizer_mode, "forecast": forecast_mode, "stable_height": stable_height, "debug": debug_view, "plan": plan_block}


# The groups that take longest go to the workers first, so the run is not left
# waiting for one of them at the end. Measured on the full run; a group missing
# here simply queues after these.
SLOW_FIRST = ["battery", "contracts", "priority", "editor", "plan", "interaction", "hints", "vehicle", "render", "disabled"]

_worker = {}


def _init_worker(browser_name, headed, out):
    """One browser per worker process, started once and used for every group it runs."""
    global OUT
    OUT = out
    from playwright.sync_api import sync_playwright
    _worker["pw"] = sync_playwright().start()
    _worker["browser"] = launch(_worker["pw"], browser_name, headed)


def _run_group(name, port, browser_name):
    """Runs one group in a worker; returns its printed output, results and duration."""
    import contextlib, io
    t = T(browser=browser_name)
    buf, t0 = io.StringIO(), time.time()
    with contextlib.redirect_stdout(buf):
        try: GROUPS[name](_worker["browser"], port, t)
        except Exception as e:   # a crashed group must not hide the other groups' results
            t.fail(f"{name}: group crashed", f"{type(e).__name__}: {str(e)[:300]}")
    return buf.getvalue(), t.results, time.time() - t0


def main():
    global OUT
    ap = argparse.ArgumentParser(); ap.add_argument("--headed", action="store_true")
    ap.add_argument("--only", action="append", choices=list(GROUPS), help="run only these groups (repeatable)")
    ap.add_argument("--browser", choices=BROWSERS, default=os.environ.get("EVCC_BROWSER", "chromium"),
                    help="engine under test (default: chromium, or $EVCC_BROWSER)")
    ap.add_argument("-j", "--jobs", type=int, default=int(os.environ.get("EVCC_JOBS", 0)) or os.cpu_count() or 1,
                    help="groups run in parallel, one browser each (default: CPU count, or $EVCC_JOBS)")
    a = ap.parse_args()
    if a.browser != "chromium": OUT = OUT / a.browser     # keep the Chromium reports and shots apart
    OUT.mkdir(parents=True, exist_ok=True)
    srv, port = serve()
    t = T(f"evcc-card tests ({a.browser})", browser=a.browser)
    names = [n for n in GROUPS if not a.only or n in a.only]
    jobs  = max(1, min(a.jobs, len(names)))
    if a.headed: jobs = 1   # one visible browser to watch

    # Workers are spawned, not forked: Playwright's driver must not be shared
    # with a child. Each group's output is printed in the usual order once it is
    # complete, whatever order the workers finish in.
    import multiprocessing
    order = sorted(names, key=lambda n: SLOW_FIRST.index(n) if n in SLOW_FIRST else len(SLOW_FIRST))
    with multiprocessing.get_context("spawn").Pool(jobs, _init_worker, (a.browser, a.headed, OUT)) as pool:
        pending = {n: pool.apply_async(_run_group, (n, port, a.browser)) for n in order}
        for name in names:
            output, results, secs = pending[name].get()
            print(output, end="")
            print(f"  ({secs:.1f} s)", file=sys.stderr)
            t.durations[name] = round(secs, 1)
            t.results.extend(results)
    srv.shutdown()
    report = t.write_reports(OUT, sorted(p.name for p in OUT.glob("*.png")))
    print(f"\n{len(t.results) - len(t.failed)} passed, {len(t.failed)} failed in {time.time() - t.started:.0f} s with {jobs} "
          f"worker{'s' if jobs > 1 else ''}  (report: {report}, screenshots in {OUT})")
    sys.exit(1 if t.failed else 0)


if __name__ == "__main__":
    main()
