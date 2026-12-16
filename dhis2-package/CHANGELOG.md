# Changes

Newest first. The website shows this list.

## Draft 1.0 · 15 December 2026

- First release: the SJCARES core registry as a DHIS2 Tracker program (enrollment, Diagnosis, Staging, Treatment,
  yearly Follow-Up), built from the REDCap data dictionary with the TrialMaster checks.
- 314 data elements, 83 option sets (2,116 options), 368 program rules, 22 program indicators and the dashboard
  "SJCARES Registry overview".
- ICD-O-3 topography and morphology checks and automatic ICCC-3 code, checked against the REDCap logic
  (204,400 rule evaluations and 30,000 ICCC pairs, no differences).
- Local test server kit: Docker, Mac/Linux without Docker, and `load_sjcares.py` to install or update the registry.
- Training: written guide and a 5-minute narrated video with captions.
