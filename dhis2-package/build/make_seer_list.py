#!/usr/bin/env python3
"""
Turn the SEER ICD-O-3 Site/Histology Validation List (Excel) into seer_site_morphology.csv,
which generate_metadata.py uses to filter the morphology list by topography.

Source: https://seer.cancer.gov/icd-o-3/  ->  sitetype.icdo3.d20220429.xlsx (version of 29 April 2022, the
last edition before the Cancer PathCHART list replaced it). SEER material is in the public domain.

Usage:  python3 make_seer_list.py sitetype.icdo3.d20220429.xlsx      (needs openpyxl)
Output: one row per SEER site group: site recode (topography ranges), description, valid morphology/behaviour codes.
"""
import sys, csv, os, collections
import openpyxl

ws = openpyxl.load_workbook(sys.argv[1], read_only=True).worksheets[0]
groups = collections.OrderedDict()
for r in list(ws.iter_rows(values_only=True))[1:]:
    if r[0]:
        groups.setdefault((str(r[0]).strip(), str(r[1]).strip()), []).append(str(r[4]).strip())
out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seer_site_morphology.csv")
with open(out, "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    w.writerow(["seer_site_recode", "site_description", "valid_morphology_codes"])
    for (rec, name), codes in groups.items():
        w.writerow([rec, name, " ".join(sorted(set(codes)))])
print("%d site groups, %d site/morphology pairs -> %s" % (len(groups), sum(len(set(c)) for c in groups.values()), out))
