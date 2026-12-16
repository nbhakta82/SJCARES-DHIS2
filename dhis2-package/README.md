# SJCARES Childhood Cancer Registry — DHIS2 Tracker package

A DHIS2 copy of the SJCARES core registry data collection tool, generated from the REDCap data
dictionary (`CAREREGREDCAP_DataDictionary_2026-09-02.csv`) with additional checks ported from the
TrialMaster specification (`CAREREG_TDS_06032025.xlsx`).

**Status: Draft 1.2, imported and tested on a local DHIS2 2.43.3 server.** Changes: [CHANGELOG.md](CHANGELOG.md). See "What has and has not been
tested" below.

## Files

| File | What it is |
|---|---|
| `sjcares_registry_metadata.json` | The package. Import this into DHIS2. |
| `variable_mapping.csv` | Every REDCap variable and the DHIS2 object it became (UID, code, value type, stage). |
| `program_rules.csv` | Every program rule: what it does, its DHIS2 condition, and the REDCap/TrialMaster logic it came from. |
| `build_report.txt` | Object counts and notes from the last build. |
| `build/generate_metadata.py` | Rebuilds the package from the REDCap dictionary. |
| `build/validate_package.py` | Offline checks (structure and logic equivalence against REDCap). |

## How the registry is modelled in DHIS2

One Tracker program, **SJCARES Childhood Cancer Registry**, on a tracked entity type **SJCARES Patient**.

| SJCARES form | DHIS2 | Notes |
|---|---|---|
| Essential Information, 01 Demographics | Enrollment (28 tracked entity attributes, 5 sections) | Enrollment date = Day 0. SJCARES ID is auto-generated (`SJC-000001`…). Medical Record Number is unique within a hospital. |
| 02 Diagnosis | Program stage, due day 90 | ICD-O-3 topography (330 codes) and morphology (764 codes). Once a topography is chosen, the morphology list shows only the codes that are valid for that site (SEER list), and the laterality options depend on whether the site is paired. ICCC-3 code and age at diagnosis are filled in automatically. |
| 03 Staging | Program stage, due day 90 | Toronto Tier 1 / Tier 2 fields appear according to the ICCC-3 code, as in REDCap. |
| 04 Treatment | Program stage, due day 182 | |
| Follow-Up Year 1–5 | One repeatable program stage, due day 365 then yearly | Add one event per year. Not limited to five years. |

Totals: 314 data elements, 83 option sets (2,116 options), 82 option groups, 533 program rules, 22 program indicators,
8 charts/tables and 1 dashboard.

### Dashboard

The package includes a starter dashboard, **SJCARES Registry overview** (Dashboard app): patients
registered, confirmed cancers, deaths and treatment abandonment (this year and the last 5 years),
cases by ICCC-3 main group, registrations by year, last known vital status, and a summary table.
Counts are patients by Day 0 date for the user's own organisation unit. Numbers appear only after
the analytics tables have been built (scheduled nightly on a production server, or **Data
Administration → Analytics Tables → Start export**).

### User training

`../tutorial/registering-a-patient.md` is a step-by-step guide with screenshots.
`../tutorial/SJCARES-DHIS2-Registering-a-Patient.mp4` is a 5-minute narrated video in 13 chapters,
with the St. Jude Global logo and a neural voice (Kokoro, run on the computer, nothing sent online).
Captions are in the MP4 and in `.srt`/`.vtt` files that can be translated. Open
`SJCARES-DHIS2-Registering-a-Patient-player.html` to watch it with a clickable chapter list.
The video is built the same way as the SHEENA training video: `../tutorial/source/scenes.py` holds
the words and screens, `capture_screens.py` re-captures the DHIS2 screens from the local test
server (made-up patient only), and `build_video.py` rebuilds everything.

### Conventions

- **Codes are the REDCap codes.** Option codes (`Y`/`N`, `9820-3`, `AFG`, …) are unchanged, and every
  data element code is `SJC_<REDCAP VARIABLE>`, so exports line up with REDCap exports.
- **Checkbox fields** become one yes-only data element per option, named like the REDCap export
  column (`exchem___8` → `SJC_EXCHEM___8`).
- **Single-choice "Not applicable / Not reported" radios** (`natidna`, `dmphn_na`, `dmeml_na`, `stgchk`)
  become yes-only tick boxes.
- **Long staging definitions.** DHIS2 option names are limited to 230 characters, so staging options
  show the short label ("Stage II") and the full definition is in the field's description (the
  information icon next to the field).
- **Required fields.** Fields that are always shown are compulsory in DHIS2. Fields that are
  required in REDCap but only shown conditionally are made mandatory *by program rule while they
  are shown* (DHIS2 would otherwise demand a value for a hidden field). Required checkbox groups
  are enforced by a rule ("At least one option must be selected").

### Logic that was carried over

- All REDCap branching logic (196 fields) as hide/show program rules.
- ICCC-3 extended classification, assigned from morphology + topography exactly as the REDCap
  formula does (first matching branch wins).
- Age at diagnosis.
- **Morphology filtered by topography** (new in Draft 1.1). TrialMaster limits the morphology list according to the
  topography. DHIS2 does the same, using the SEER ICD-O-3 Site/Histology Validation List (29 April 2022) instead of
  the TrialMaster groups: 80 option groups (one per SEER site group) and 160 rules. Choosing a topography narrows the
  morphology list to the SEER-valid codes for that site (for example 140 of 764 for long bones, 161 for retina), and a
  morphology that does not fit the topography shows an error in the form. The TrialMaster filter was compared with
  SEER first; it is looser (it offers about 530 extra morphologies per site) and it blocks 691 SEER-valid pairs,
  including infantile fibrosarcoma at 13 sites. Details:
  [Topography-Morphology-Crosscheck-TrialMaster-vs-SEER.xlsx](Topography-Morphology-Crosscheck-TrialMaster-vs-SEER.xlsx).
  SEER is strict: a rare pair that SEER accepts only with an override cannot be chosen. To switch the filter off,
  delete the rules named "SJC dx SEER morphology ..." in Maintenance. The list comes from
  `build/seer_site_morphology.csv` (made by `build/make_seer_list.py`).
  SEER alone is too strict for childhood cancer: of 169 typical childhood pairs it blocks 14 (for example
  extraosseous Ewing sarcoma in soft tissue and sacrococcygeal germ cell tumours). Pairs a clinician approves are
  added on top of SEER through `build/morphology_additions.csv`: set `status` to `approved` and rebuild. 27 pairs are
  proposed there and none is applied yet.
- **Laterality limited by topography** (new in Draft 1.2), following the SEER Program Coding and Staging Manual 2026
  (`build/seer_laterality_sites.csv`). Paired sites offer right, left, one side unspecified, bilateral and no
  information; "midline tumor" is offered only for the 13 brain, cranial nerve, meninges and skin sites SEER names;
  "Not a paired site" is not offered. For the 253 sites that are not paired, laterality is set to "Not a paired site"
  and locked, as in TrialMaster. Six sites that TrialMaster treats as paired but SEER does not list (090, 091, 300,
  340, 413, 414) keep all options until a clinician decides (`LATERALITY_UNDER_REVIEW` in the generator).
- **Points for clinical review** are listed with a recommendation each in the cross-check workbook (sheets "Review"
  and "Proposed additions").
- Warnings shown in REDCap (not-confirmed diagnosis, date of diagnosis before birth, follow-up
  before diagnosis) and the cause-of-death guidance notes (shown in the feedback panel).
- From TrialMaster: date of birth before 1980, diagnosis date vs onset / first assessment dates,
  topography vs gender, WBC range, "death certificate" source requires vital status Dead, death
  date vs referral / treatment start, text-only city and state, character limits, staging "not
  applicable" ICCC codes.

### Deliberate differences from the REDCap project

1. **Follow-up is one repeatable stage** instead of five separate forms. REDCap years 2–5 look at
   the previous year's answers to decide whether to ask "still in remission?" or "achieved
   remission?". Here each follow-up stores a derived field, *Remission status at end of this
   follow-up*, and the next follow-up reads it. This gives the same behaviour for years 2–5 and
   keeps working after year 5.
2. **Date of Follow Up** is the event date of the follow-up stage; **Site ID** is the DHIS2
   organisation unit; **Date Created** is the enrollment date.
3. **Future dates** are blocked by DHIS2 itself rather than by a warning.
4. The REDCap ICCC formula returns `IXc` for the IXe branch (a typo in the formula). DHIS2 assigns `IXe`.
5. The two `@HIDDEN` REDCap fields (`furemyn3`, `furemdat3`) are omitted.
6. TrialMaster's duplicate-patient prompt is replaced by DHIS2's built-in search-before-register.
7. TrialMaster's exception that skips the pre-1980 date of birth check for Armenia is not carried over (the check is a warning, not a block).

Code lists are copied verbatim, including spellings in the source such as "ARGINTINA", "ANARTICA",
"ASTRALIA", "BAHAMAS - AHS" and "Toranto Tier 2+". Correct them in the REDCap dictionary and
rebuild, or edit them in DHIS2 Maintenance.

## Try it on your own computer

`local-setup/` makes a private DHIS2 test server and loads the registry into it:

- **Docker** (Windows, Mac, Linux): `cd local-setup/docker && docker compose up -d`
- **Mac or Linux without Docker** (no administrator rights needed): `bash local-setup/install-dhis2-mac-linux.sh`,
  then `~/dhis2-local/start-dhis2.sh`
  (it stops with a clear message if ports 5433, 8080 or 8005 are taken; set `PG_PORT`, `WEB_PORT` and
  `SHUTDOWN_PORT` to run a second copy)
- Then, for either: `python3 local-setup/load_sjcares.py --demo-hospital --analytics` and open
  http://localhost:8080 (user `admin`, password `district`).

`load_sjcares.py` also installs or updates the registry on a real server:
`python3 local-setup/load_sjcares.py --server https://your-dhis2 --user youradmin --org-unit <hospital UID>`
(a dry run first; hospitals already assigned are kept; Capture becomes the start page).

## Installing in a DHIS2 instance

Built for DHIS2 2.40 or later (developed against 43.3).

1. Log in as a user with metadata import rights. Open **Import/Export → Metadata import**.
2. Choose `sjcares_registry_metadata.json`, format JSON. Run a **dry run** first, then import.
3. **Maintenance → Program → SJCARES Childhood Cancer Registry → Access**: assign the hospital's
   organisation unit(s).
4. Review **sharing**. The package imports with public read/write so an administrator can see it
   straight away. Before entering real patients, restrict the program, its stages and the tracked
   entity type to your registry user groups.
5. Give registry users a role with the Capture app and Tracker data entry authorities.
6. Make Capture the page users land on after login: **System Settings → Appearance → Start page →
   Capture** (or `POST /api/systemSettings/startModule` with the value `dhis-web-capture`). Users
   who can only use Capture can also be given it as their own start page under
   **Users → Edit → Settings**. Capture remembers the last program and hospital each user picked.
7. Open **Capture**, pick the hospital and the program, and register a test patient.

Names, national ID, medical record number, address, phone and e-mail are identifiers. Treat the
instance as holding protected health information: HTTPS, restricted sharing, and your
institution's hosting and backup rules apply.

## Rebuilding after a dictionary change

```bash
python3 build/generate_metadata.py ../CAREREGREDCAP_DataDictionary_2026-09-02.csv .
```

```bash
python3 build/validate_package.py ../CAREREGREDCAP_DataDictionary_2026-09-02.csv .
```

UIDs are derived from variable names, so re-importing a rebuilt package updates the existing
objects instead of creating duplicates.

## What has and has not been tested

Offline, with `validate_package.py`:

- Every reference in the JSON resolves; names, short names and codes are unique and within DHIS2
  length limits; every rule variable is defined.
- For each of the 196 fields with branching logic, the DHIS2 condition and the REDCap logic give
  the same answer on 204,400 simulated records.
- The ICCC-3 rules agree with the REDCap formula on 30,000 morphology/topography pairs, with
  exactly one rule firing each time.
- The morphology filter agrees with the SEER list on all 252,120 topography x morphology pairs, and the laterality
  rules agree with the SEER table on all 2,310 topography x laterality pairs.

On a local DHIS2 2.43.3 server (PostgreSQL 19, Tomcat 11):

- The package imports cleanly (dry run and real import, no errors or warnings).
- DHIS2's own expression checker accepts all 368 rule conditions of Draft 1.0 and all 55 assignment expressions
  (not re-run for the 160 filter rules of Draft 1.1; those were tested in the Capture app, next line).
- Morphology filter in the Capture app (Draft 1.1, fresh server): long bone topography offers 140 morphologies
  (osteosarcoma yes, retinoblastoma no); changing the topography to retina shows the error on the osteosarcoma
  already entered and offers 161 morphologies (retinoblastoma yes, osteosarcoma no). Both counts match SEER.
- Laterality in the Capture app (Draft 1.2, fresh server): long bone offers 5 options (no "not paired", no
  "midline"); frontal lobe offers 6 (with "midline"); liver is set to "Not a paired site" and locked; nasal cavity
  (under review) offers all 7; changing to retina with "Not a paired site" entered shows an error.
- These checks are not enforced when data is sent straight to the DHIS2 API instead of typed in Capture: in a test the server
  accepted a mismatched pair, and also a male patient with an ovary topography (a Draft 1.0 rule), so "show error"
  rules should be treated as form checks only until that is understood.
- In the Capture app, with one test patient (ALL, morphology 9820/3):
  - Registration: sections, auto-generated SJCARES ID, and "not applicable" tick boxes hiding the
    national ID and phone fields.
  - Diagnosis: ICCC-3 code (Ia) and age at diagnosis are calculated and overwrite wrong stored values.
  - Staging: only the leukaemia questions appear; other disease sections are hidden.
  - Treatment: answering "curative intent at your site = Yes" reveals start date, protocol and the
    treatment check lists.
  - Follow-up: the second follow-up asks "STILL in remission?" because the first ended in
    remission; answering No reveals the relapse question; vital status Dead reveals date, cause
    and place of death; completing with required fields empty is blocked.

Not tested, or known limits:

- Only one disease pathway (leukaemia) was clicked through by hand. The other staging pathways
  rest on the offline logic comparison, not on manual data entry.
- Program rules did not fire when records were sent straight to the DHIS2 API instead of through
  Capture (an out-of-range WBC and a wrong ICCC code were accepted). Data entered through Capture
  is checked; data loaded by API or bulk import should be validated separately. The cause was not
  investigated.
- Program indicators and the dashboard were checked with one test patient (counts of 1 and 0 as expected); not tested with realistic volumes.
- The Android Capture app was not tested.
- Form speed felt normal on a laptop with one patient; it was not measured on slow connections.
