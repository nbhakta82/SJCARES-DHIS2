# Changes

Newest first. The website shows this list.

## Draft 1.2 · 16 December 2026

- Laterality now depends on the topography (SEER manual 2026): paired sites offer only the paired-site options,
  "midline tumor" only where SEER allows it, and sites that are not paired are set to "Not a paired site"
  automatically. 2 option groups and 5 rules (533 rules in all). Checked against SEER and tested in the Capture app.
- Review workbook for clinicians: 19 points where TrialMaster, REDCap and SEER differ or are unclear, each with a
  recommendation, plus 27 proposed childhood site/morphology pairs that SEER blocks (not applied until approved).
- Approved pairs can be added on top of SEER through `build/morphology_additions.csv`.

## Draft 1.1 · 16 December 2026

- Morphology list now depends on the topography, as in TrialMaster: after a topography is chosen, only the
  morphologies valid for that site are offered, and a pair that does not fit shows an error. Uses the SEER ICD-O-3
  Site/Histology Validation List (2022): 80 option groups and 160 new rules (528 rules in all). Checked against SEER
  on all 252,120 pairs and tested in the Capture app.
- Cross-check of the TrialMaster topography/morphology filter against SEER added to the package
  (`Topography-Morphology-Crosscheck-TrialMaster-vs-SEER.xlsx`).
- Set-up fixes: the Mac/Linux installer and `load_sjcares.py` were tested from scratch and four problems fixed
  (installer stopping at the database step, port clashes, the start page after login, stopping the server).

## Draft 1.0 · 15 December 2026

- First release: the SJCARES core registry as a DHIS2 Tracker program (enrollment, Diagnosis, Staging, Treatment,
  yearly Follow-Up), built from the REDCap data dictionary with the TrialMaster checks.
- 314 data elements, 83 option sets (2,116 options), 368 program rules, 22 program indicators and the dashboard
  "SJCARES Registry overview".
- ICD-O-3 topography and morphology checks and automatic ICCC-3 code, checked against the REDCap logic
  (204,400 rule evaluations and 30,000 ICCC pairs, no differences).
- Local test server kit: Docker, Mac/Linux without Docker, and `load_sjcares.py` to install or update the registry.
- Training: written guide and a 5-minute narrated video with captions.
