"""Capture the DHIS2 screens used in the tutorial video, from the local test server, at 2x resolution.

    python capture_screens.py            # DHIS2 must be running at http://localhost:8080 (admin / district)

Writes assets/screens/*.png and assets/screens/boxes.json (where each highlighted element is, in percent of the
screen, so the red boxes in the video line up exactly). Uses the test patient SJC-000002 (made-up data only:
never capture real patients).
"""
import json
from pathlib import Path
from playwright.sync_api import sync_playwright

BASE = "http://localhost:8080"
OUT = Path(__file__).resolve().parent / "assets" / "screens"
VW, VH = 1280, 800
P, OU, TEI, ENR = "eMcSwmTFgh0", "SJCdemoHsp1", "SJCtestTei1", "SJCtestEnr1"
STAGE = {"dx": "I0X6bIX8pcP", "stg": "iCr0EC1PY3s", "tx": "x9rxhxLveau", "fu": "izrDOdojjFg"}
DASH = "RTHmQzc6N8k"
CAP = BASE + "/dhis-web-capture/index.html"
boxes = {}

CLICK_OPT = """([q, opt]) => {
  const labs = [...document.querySelectorAll('label')].filter(l => l.innerText.trim() === opt);
  for (const l of labs) { let n = l; for (let i = 0; i < 8 && n; i++) { n = n.parentElement;
    if (n && n.innerText.includes(q)) { l.click(); return true; } } }
  return false; }"""
FINDTXT = """const findTxt = (txt, exact) => { const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  let n; while ((n = w.nextNode())) { const v = n.nodeValue.trim(); if (!v) continue;
    if (exact ? v === txt : v.startsWith(txt)) { const r = n.parentElement.getBoundingClientRect(); if (r.width > 0 && r.height > 0) return n.parentElement; } }
  return null; };"""
ROW = """(txt) => { %s   // the form row (label + input) whose label is txt
  const el = findTxt(txt, false); if (!el) return null;
  let n = el; for (let i = 0; i < 12 && n; i++) { n = n.parentElement; if (!n) break; const r = n.getBoundingClientRect();
    if (r.width > 450 && r.height < 300 && n.querySelector('input, select, textarea, [role=combobox], [role=radio]')) return [r.left, r.top, r.width, r.height]; }
  const r = el.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }""" % FINDTXT
TEXTBOX = """(txt) => { %s
  let el = findTxt(txt, false);
  if (!el) { el = [...document.querySelectorAll('input')].find(e => e.value && e.value.startsWith(txt)); }
  if (!el) return null; el = el.closest('button, a') || el; const r = el.getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }""" % FINDTXT
SCROLL = """(txt) => { %s   // put the element 170px below the top of the app frame
  const el = findTxt(txt, true) || findTxt(txt, false); if (!el) return false;
  el.scrollIntoView({block: 'start'});
  let c = el.parentElement;
  while (c && !(c.scrollHeight > c.clientHeight + 5 && /(auto|scroll)/.test(getComputedStyle(c).overflowY))) c = c.parentElement;
  c = c || document.scrollingElement;
  c.scrollTop += el.getBoundingClientRect().top - 170; return true; }""" % FINDTXT
ONLY_ROW = """(txt) => { document.querySelectorAll('tbody tr').forEach(tr => { if (!tr.innerText.includes(txt)) tr.style.display = 'none'; }); }"""


def app_frame(page):
    for _ in range(80):
        for f in page.frames:
            if "dhis-web-capture" in f.url or "dhis-web-dashboard" in f.url:
                return f
        page.wait_for_timeout(250)
    return page.main_frame


def frame_offset(page, f):
    if f == page.main_frame:
        return 0, 0
    r = page.locator("iframe").first.bounding_box()
    return r["x"], r["y"]


def mark(page, f, shot, name, kind, txt, pad=6):
    js = ROW if kind == "row" else TEXTBOX
    r = f.evaluate(js, txt)
    if not r:
        print("  ! could not find", txt)
        return
    ox, oy = frame_offset(page, f)
    x, y, w, h = r[0] + ox - pad, r[1] + oy - pad, r[2] + 2 * pad, r[3] + 2 * pad
    boxes.setdefault(shot, {})[name] = [round(100 * x / VW, 2), round(100 * y / VH, 2), round(100 * w / VW, 2), round(100 * h / VH, 2)]


def go(page, url, wait_text, settle=2500):
    page.goto(url)
    f = app_frame(page)
    f.get_by_text(wait_text).first.wait_for(timeout=60000)
    page.wait_for_timeout(settle)
    return f


def edit_event(page, ev, wait_text):
    f = go(page, f"{CAP}#/enrollmentEventEdit?eventId={ev}&orgUnitId={OU}", "View event")
    f.get_by_role("button", name="Edit event").first.click()
    f.get_by_text(wait_text).first.wait_for(timeout=30000)
    page.wait_for_timeout(2000)
    return f


def snap(page, name):
    page.screenshot(path=str(OUT / f"{name}.png"))
    print("  saved", name)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome")
        # login page, before signing in
        ctx = b.new_context(viewport={"width": VW, "height": VH}, device_scale_factor=2)
        page = ctx.new_page()
        page.goto(BASE + "/dhis-web-login/")
        page.wait_for_timeout(4000)
        snap(page, "login")
        ctx.close()

        ctx = b.new_context(viewport={"width": VW, "height": VH}, device_scale_factor=2)
        ctx.request.post(BASE + "/api/auth/login", data={"username": "admin", "password": "district"})
        page = ctx.new_page()
        page.on("dialog", lambda d: d.accept())

        f = go(page, f"{CAP}#/?orgUnitId={OU}&programId={P}", "SJC-000002")
        f.evaluate(ONLY_ROW, "SJC-000002")   # show only the made-up test patient
        page.wait_for_timeout(300)
        mark(page, f, "list", "context", "text", "SJCARES Childhood Cancer Registry")
        mark(page, f, "list", "row", "text", "SJC-000002")
        snap(page, "list")

        f = go(page, f"{CAP}#/search?orgUnitId={OU}&programId={P}", "Search by SJCARES ID")
        mark(page, f, "search", "byid", "row", "SJCARES ID")
        mark(page, f, "search", "more", "text", "Search by attributes")
        snap(page, "search")

        f = go(page, f"{CAP}#/new?orgUnitId={OU}&programId={P}", "Save sjcares patient")
        mark(page, f, "register", "create", "text", "Create new sjcares patient")
        mark(page, f, "register", "day0", "row", "Day 0 (date first presented")
        mark(page, f, "register", "sjcid", "row", "SJCARES ID")
        snap(page, "register")
        f.evaluate(SCROLL, "Identifiers")
        page.wait_for_timeout(800)
        mark(page, f, "register_na", "na", "row", "National ID not applicable")
        mark(page, f, "register_na", "natid", "row", "National ID Number")
        snap(page, "register_na_before")
        f.evaluate(CLICK_OPT, ["National ID not applicable", "Yes"])
        page.wait_for_timeout(2000)
        f.evaluate(SCROLL, "Identifiers")
        page.wait_for_timeout(600)
        mark(page, f, "register_na_after", "na", "row", "National ID not applicable")
        snap(page, "register_na_after")

        f = go(page, f"{CAP}#/enrollment?enrollmentId={ENR}&orgUnitId={OU}&programId={P}&teiId={TEI}", "02 Diagnosis")
        mark(page, f, "dashboard", "newdx", "text", "New 02 Diagnosis event")
        mark(page, f, "dashboard", "profile", "text", "SJCARES Patient profile")
        snap(page, "dashboard")

        f = edit_event(page, "SJCtestEvDx", "Morphology")
        f.evaluate(SCROLL, "Diagnosis (ICD-O-3 / ICCC-3)")
        page.wait_for_timeout(800)
        for n, t in (("conf", "Does patient have a confirmed"), ("top", "Topography / Site"), ("morph", "Morphology"),
                     ("age", "Age at Diagnosis"), ("iccc", "ICCC3 Extended Classification")):
            mark(page, f, "diagnosis", n, "row", t)
        snap(page, "diagnosis")

        f = edit_event(page, "SJCtestEvSt", "Toronto Tier 1")
        f.evaluate(SCROLL, "Leukaemia (ICCC Ia, Ib)")
        page.wait_for_timeout(800)
        mark(page, f, "staging", "cns", "row", "Is there central nervous system")
        mark(page, f, "staging", "tier1", "row", "Toronto Tier 1")
        snap(page, "staging")

        f = go(page, f"{CAP}#/enrollmentEventNew?enrollmentId={ENR}&orgUnitId={OU}&programId={P}&stageId={STAGE['tx']}&teiId={TEI}",
               "Treatment with curative intent")
        f.evaluate(CLICK_OPT, ["curative intent given ENTIRELY", "Yes"])
        page.wait_for_timeout(1500)
        f.evaluate(CLICK_OPT, ["Chemotherapy", "Yes"])
        page.wait_for_timeout(2000)
        f.evaluate(SCROLL, "Referral and treatment intent")
        page.wait_for_timeout(800)
        mark(page, f, "treatment", "gah", "row", "Treatment with curative intent")
        mark(page, f, "treatment", "types", "text", "Treatment Administered Since Diagnosis Check all that apply")
        snap(page, "treatment")

        f = go(page, f"{CAP}#/enrollmentEventNew?enrollmentId={ENR}&orgUnitId={OU}&programId={P}&stageId={STAGE['fu']}&teiId={TEI}",
               "Last Known Vital Status")
        f.evaluate(CLICK_OPT, ["STILL in remission", "Yes"])
        page.wait_for_timeout(1500)
        f.evaluate(CLICK_OPT, ["Last Known Vital Status", "Alive"])
        page.wait_for_timeout(2000)
        f.evaluate(SCROLL, "Disease status")
        page.wait_for_timeout(800)
        mark(page, f, "followup", "still", "row", "Is the patient STILL in remission")
        mark(page, f, "followup", "remstat", "row", "Remission status at end")
        mark(page, f, "followup", "vital", "row", "Last Known Vital Status")
        snap(page, "followup")

        page.goto(f"{BASE}/dhis-web-dashboard/index.html#/{DASH}")
        f = app_frame(page)
        f.get_by_text("SJCARES Registry overview").first.wait_for(timeout=60000)
        page.wait_for_timeout(9000)
        mark(page, f, "regdash", "title", "text", "SJCARES Registry overview")
        snap(page, "regdash")
        b.close()
    (OUT / "boxes.json").write_text(json.dumps(boxes, indent=1))
    print("boxes:", {k: list(v) for k, v in boxes.items()})


if __name__ == "__main__":
    main()
