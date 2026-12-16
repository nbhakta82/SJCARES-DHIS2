"""Content of the video "Registering a patient in the SJCARES Registry on DHIS2": chapters, beats, narration, screens.

Each chapter is a dict: title, tab (short label), html (the screen), beats (narration; beat n reveals every element with
data-step <= n, shows data-only == n, and highlights data-hl == n). A beat may be a (caption, spoken) pair.
Highlight boxes come from assets/screens/boxes.json, written by capture_screens.py (percent of the screenshot).
The screens are captures of a local test server with one made-up patient (SJC-000002 "Test Patient").
Never capture real patients: the video is meant to be shared.
"""
import json
from pathlib import Path

BOXES = json.loads((Path(__file__).resolve().parent / "assets" / "screens" / "boxes.json").read_text())
TEST = "Test server &mdash; made-up patient"


def box(shot, name, label, step, below=False, right=False):
    x, y, w, h = BOXES[shot][name]
    x, y = max(x, 0.3), max(y, 0.3)
    w, h = min(w, 99.4 - x), min(h, 99.4 - y)
    pos = "top:100%;margin-top:10px" if below else "bottom:100%;margin-bottom:10px"
    pos += ";right:-5px;left:auto" if right else ""
    return (f'<div class="hbox" data-only="{step}" style="left:{x}%;top:{y}%;width:{w}%;height:{h}%">'
            f'<span class="hlab" style="{pos}">{label}</span></div>')


def shot(img, marks="", step=None, title=TEST, crop=None, after=None):
    """crop=(x0, y0, w): show only the part of the screenshot from x0% across and y0% down, w% wide (zoomed to fit)."""
    attr = f' data-only="{step}"' if step else f' data-step="{after}"' if after else ""   # after: shown from that beat on, over the one before
    x0, y0, w = crop or (0, 0, 100)
    inner = (f'<div class="zoom" style="width:{10000 / w:.3f}%;transform:translate({-x0:.3f}%,{-y0:.3f}%)">'
             f'<img src="assets/screens/{img}.png">{marks}</div>')
    return (f'<div class="browser"{attr}><div class="win-bar"><i></i><i></i><i></i><span>{title}</span></div>'
            f'<div class="shot">{inner}</div></div>')


FORM = (0, 0, 72)        # the form column of a Capture page, without the empty right side


def steps(items):
    """items: (text, small, beat to highlight)"""
    lis = "".join(f'<li data-hl="{hl}"><b class="n">{i + 1}</b>{t}{f"<small>{s}</small>" if s else ""}</li>'
                  for i, (t, s, hl) in enumerate(items))
    return f'<ul class="steps">{lis}</ul>'


def two(left, right):
    return f'<div class="two"><div class="left">{left}</div><div class="right">{right}</div></div>'


def title_card(h1, h2, end=False):
    extra = ('<p class="by">Questions? Talk to <b>Nickhill Bhakta</b> &middot; St. Jude Global</p>' if end else
             '<p class="by">Nickhill Bhakta &middot; St. Jude Global</p>')
    toc = "" if end else "{TOC}"
    return (f'<img class="t-logo" src="assets/st-jude-global-logo.png" alt="St. Jude Global">'
            f'<div class="t-main"><span class="t-kicker">SJCARES Registry &middot; DHIS2</span><h1>{h1}</h1><h2>{h2}</h2>'
            f'<div class="t-rule"></div>{extra}</div>{toc}')


CH = []

# 1 Welcome -----------------------------------------------------------------------------------------
CH.append(dict(tab="Welcome", title="Welcome", kind="title",
    html=title_card("Registering a patient", "Registering and following a child with cancer, step by step"),
    beats=["Welcome. This short video shows how to register a child with cancer in the SJCARES Registry on DHIS2, "
           "and how to complete each form, from the first visit to yearly follow-up."]))

# 2 The registry ------------------------------------------------------------------------------------
CH.append(dict(tab="Registry", title="What the registry collects, and when", html="""
<p class="lead" data-step="1">A hospital-based childhood cancer registry: only the data that matters, kept simple for busy
hospitals. <b>Your hospital owns its data.</b></p>
<div class="timeline" data-step="2">
  <div class="tl" data-hl="2"><div class="dot">Day 0</div><h3>Register</h3><p>Who the patient is</p><small>First visit or admission</small></div>
  <div class="tl" data-hl="3"><div class="dot">3 mo</div><h3>Diagnosis &amp; Staging</h3><p>ICD-O-3 codes, Toronto stage</p><small>Within three months</small></div>
  <div class="tl" data-hl="3"><div class="dot">6 mo</div><h3>Treatment</h3><p>First treatment, or why not</p><small>When it is known</small></div>
  <div class="tl" data-hl="3"><div class="dot">Yearly</div><h3>Follow-Up</h3><p>Disease and vital status</p><small>Every 12 months</small></div>
</div>""", beats=[
    "The SJCARES Registry is a hospital-based childhood cancer registry. It collects only the information that matters, "
    "so busy hospitals can keep it up to date. Your hospital owns its data.",
    "On Day 0, the day the child first comes to your hospital, you register them.",
    "Within three months, you complete the Diagnosis and Staging forms. Then the Treatment form, and a Follow-Up every "
    "twelve months. DHIS2 schedules each form for you, so nothing is forgotten.",
]))

# 3 Log in ------------------------------------------------------------------------------------------
CH.append(dict(tab="Log in", title="Log in: the registry opens straight away", html=two(
    shot("login", step=1, title="Your DHIS2 address")
    + shot("list", box("list", "context", "Program and hospital", 2, below=True), step=2),
    steps([("Log in with your DHIS2 username and password", "Ask your administrator for an account", 1),
           ("The Capture app opens by itself", "It is set as the start page", 2),
           ("Check the program and your hospital", "SJCARES Childhood Cancer Registry", 2)])), beats=[
    "Open your DHIS2 address in a web browser, and log in with the username and password your administrator gave you.",
    "DHIS2 opens the Capture app straight away, because the registry sets it as the start page. At the top, check that "
    "the program is the SJCARES Childhood Cancer Registry and that your hospital is selected. Below is the list of "
    "patients registered at your hospital.",
]))

# 4 Search first ------------------------------------------------------------------------------------
CH.append(dict(tab="Search", title="Search first, so no child is registered twice", html=two(
    shot("search", box("search", "byid", "Search by SJCARES ID", 1, below=True)
         + box("search", "more", "Or by name and date of birth", 2, below=True)),
    steps([("Click Search", "Next to Create new", 1),
           ("Search by SJCARES ID or medical record number", None, 1),
           ("Or by name and date of birth", None, 2),
           ("Found? Open the existing record", "Not found? Register a new patient", 2)])), beats=[
    "Before you register a new patient, always search first. Click Search, and look for the child by SJCARES ID or by "
    "medical record number.",
    "You can also search by name and date of birth. If the child is already there, open the existing record. If not, "
    "you can register them from the results.",
]))

# 5 Register ----------------------------------------------------------------------------------------
CH.append(dict(tab="Register", title="Register the patient", html=two(
    shot("register", box("register", "create", "Create new", 1, below=True, right=True)
         + box("register", "day0", "Day 0", 2, below=True), step=1)
    + shot("register", box("register", "sjcid", "Filled in for you", 2, below=True), step=2, crop=FORM)
    + shot("register_na_before", box("register_na", "na", "Does not apply? Tick it", 3, below=True), step=3, crop=FORM)
    + shot("register_na_after", box("register_na_after", "na", "The field it replaces is hidden", 4, below=True), step=4, crop=FORM),
    steps([("Click Create new sjcares patient", None, 1),
           ("Enter Day 0", "SJCARES ID is created for you", 2),
           ("Fill in the details", "Red star = required", 3),
           ("Not applicable? Tick the box", "Then Save", 4)])), beats=[
    "If the child is not found, click Create new SJCARES patient.",
    "Enter Day 0, the date the child first presented or was admitted. The SJCARES ID is created for you, so you never "
    "have to make one up.",
    "Fill in the child's details. Fields with a red star are required. If something does not apply, such as a national "
    "ID, tick Not applicable.",
    "The field it replaces disappears, and is no longer required. When the form is finished, click Save.",
]))

# 6 Patient dashboard -------------------------------------------------------------------------------
CH.append(dict(tab="Dashboard", title="The patient's dashboard", html=two(
    shot("dashboard", box("dashboard", "newdx", "Start a form", 1, below=True)
         + box("dashboard", "profile", "The patient", 2, below=True, right=True)),
    steps([("Left: the four registry forms", "Diagnosis, Staging, Treatment, Follow-Up", 1),
           ("New event starts a form", "Click a row to open one", 1),
           ("Right: the patient's profile", None, 2)])), beats=[
    "After saving, you see the patient's dashboard. On the left are the four registry forms. To start one, click New "
    "event under that form. To open a form you have already started, click its row.",
    "On the right is the patient's profile and enrollment, with Day 0 and your hospital.",
]))

# 7 Diagnosis ---------------------------------------------------------------------------------------
CH.append(dict(tab="Diagnosis", title="Diagnosis", html=two(
    shot("diagnosis", box("diagnosis", "conf", "Confirmed cancer?", 1, below=True), crop=FORM)
    + shot("diagnosis", box("diagnosis", "top", "Type to search", 2)
           + box("diagnosis", "morph", "Type to search", 2, below=True)
           + box("diagnosis", "age", "Calculated", 3)
           + box("diagnosis", "iccc", "Assigned automatically", 3, below=True), crop=(0, 22, 72), after=2),
    steps([("Dates, and is the cancer confirmed?", None, 1),
           ("Topography and morphology", "Type a code or a word", 2),
           ("Age and ICCC-3 code are automatic", "Dates and site are checked as you go", 3)])), beats=[
    "In the Diagnosis form, enter the dates of the first symptoms and assessment, and whether the cancer diagnosis is "
    "confirmed.",
    "Then choose the topography and morphology. Just start typing a code or a word to search the ICD-O-3 lists.",
    "Two things happen automatically. Age at diagnosis is calculated, and the ICCC-3 code is assigned from the "
    "morphology and topography. If a date is out of order, or the site does not match the child's sex, DHIS2 tells "
    "you straight away.",
]))

# 8 Staging -----------------------------------------------------------------------------------------
CH.append(dict(tab="Staging", title="Staging, with the Toronto guidelines", html=two(
    shot("staging", box("staging", "cns", "Only this cancer's questions", 1, below=True)
         + box("staging", "tier1", "Toronto Tier 1", 2, below=True), crop=FORM),
    steps([("Only the questions for this cancer appear", "Chosen from the ICCC-3 code", 1),
           ("Answer Toronto Tier 1, then Tier 2", "Definitions behind the (i) icon", 2)])), beats=[
    "The Staging form shows only the questions for this child's cancer, based on the ICCC-3 code. A child with "
    "leukaemia sees the central nervous system and white cell count questions.",
    "Answer Toronto Tier 1, then the Tier 2 question if one appears. The full definitions are behind the small "
    "information icon.",
]))

# 9 Treatment ---------------------------------------------------------------------------------------
CH.append(dict(tab="Treatment", title="Treatment", html=two(
    shot("treatment", box("treatment", "gah", "Entirely at your site?", 1, below=True), crop=FORM)
    + shot("treatment", box("treatment", "types", "Tick all that apply", 2), crop=(0, 30, 72), step=2),
    steps([("Curative treatment entirely at your site?", "No: choose the reason", 1),
           ("Yes: start date and treatments given", "Chemotherapy, radiation, surgery, transplant", 2)])), beats=[
    "The Treatment form records the first treatment. Say whether curative treatment was given entirely at your "
    "hospital. If not, choose the reason, including treatment at another centre, or abandonment.",
    "If yes, add the start date and tick each treatment given: chemotherapy, radiation, surgery, transplant, and "
    "palliative care.",
]))

# 10 Follow-up --------------------------------------------------------------------------------------
CH.append(dict(tab="Follow-Up", title="Follow-Up, once a year", html=two(
    shot("followup", box("followup", "still", "Remembers last year", 1, below=True)
         + box("followup", "remstat", "Calculated", 2, below=True), crop=FORM, step=None)
    + shot("followup", box("followup", "vital", "Vital status", 3), crop=(0, 32, 72), step=3),
    steps([("Add one Follow-Up every year", "Disease status, treatment, vital status", 1),
           ("Remission status is worked out for you", None, 2),
           ("Dead? Cause and date appear", None, 3)])), beats=[
    "Every year, add one Follow-Up. From the second year, the form remembers last year's answer. If the child was in "
    "remission, it simply asks whether they are still in remission.",
    "The remission status at the end of the year is worked out for you, and carried into next year's form.",
    "Then record any treatment since the last follow-up, including abandonment, and the child's vital status. If the "
    "child has died, the questions on the cause and date of death appear.",
]))

# 11 Checks and saving ------------------------------------------------------------------------------
CH.append(dict(tab="Checks", title="Checks, saving and completing", html="""
<div class="cards">
  <div class="card" data-step="1" data-hl="1"><h3>Red message: an error</h3><p>Fix it before the form can be completed,
  such as dates in the wrong order.</p></div>
  <div class="card" data-step="1" data-hl="1"><h3>Yellow message: a warning</h3><p>Check the value. If it is right, you
  can keep it.</p></div>
  <div class="card" data-step="2" data-hl="2"><h3>Need to stop?</h3><p>Save without completing, and come back later.</p></div>
  <div class="card" data-step="2" data-hl="2"><h3>Finished?</h3><p>Tick Complete and save. Never put names or other
  identifiers in comment boxes.</p></div>
</div>""", beats=[
    "The registry checks your entries as you type. A red message is an error, and must be fixed before the form can be "
    "completed. A yellow message is a warning: check the value, and keep it if it is right.",
    "If you need to stop, save without completing, and come back later. When a form is finished, tick Complete and "
    "save. And never put names or other identifiers in comment boxes.",
]))

# 12 Your numbers -----------------------------------------------------------------------------------
CH.append(dict(tab="Numbers", title="See your hospital's numbers", html=two(
    shot("regdash", box("regdash", "title", "SJCARES Registry overview", 1, below=True)),
    steps([("Open the Dashboard app", "From the apps menu", 1),
           ("Registrations, deaths, abandonment", None, 1),
           ("Cases by ICCC-3 group", "Refreshed when analytics runs", 1)])), beats=[
    "Finally, open the Dashboard app to see your hospital's registry at a glance: patients registered, confirmed "
    "cancers, deaths and abandonment, and cases by ICCC-3 group. These numbers can support your hospital's quality "
    "improvement.",
]))

# 13 Questions --------------------------------------------------------------------------------------
CH.append(dict(tab="Questions", title="Questions", kind="title",
    html=title_card("Thank you", "Search first &middot; Register on Day 0 &middot; One Follow-Up every year", end=True),
    beats=["Search first, register on Day 0, and add one follow-up every year. Thank you for keeping your hospital's "
           "registry up to date. If you have questions, talk to Nickhill Bhakta."]))
