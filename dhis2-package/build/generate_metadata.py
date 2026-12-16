#!/usr/bin/env python3
"""
Build a DHIS2 Tracker metadata package for the SJCARES hospital-based childhood
cancer registry from the REDCap data dictionary (primary source) plus checks
ported from the TrialMaster specification.

Usage:
    python3 generate_metadata.py <redcap_data_dictionary.csv> <output_dir>

Outputs (in <output_dir>):
    sjcares_registry_metadata.json   - import with DHIS2 Import/Export app (or /api/metadata)
    variable_mapping.csv             - REDCap variable -> DHIS2 object
    program_rules.csv                - every program rule, its condition and its source logic
    build_report.txt                 - counts and notes from this build

Only the Python standard library is used.
"""
import csv, sys, re, html, json, hashlib, collections, os

csv.field_size_limit(sys.maxsize)
PREFIX = "SJC"
PROGRAM_NAME = "SJCARES Childhood Cancer Registry"

# --------------------------------------------------------------------------- helpers
ALPHA = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"
ALNUM = ALPHA + "0123456789"


def uid(*key):
    """Deterministic DHIS2 UID (11 chars, first is a letter) so rebuilds update in place."""
    h = int(hashlib.sha1(("sjcares|" + "|".join(map(str, key))).encode()).hexdigest(), 16)
    out = ALPHA[h % 52]
    h //= 52
    for _ in range(10):
        out += ALNUM[h % 62]
        h //= 62
    return out


def clean(s):
    s = re.sub(r"<br\s*/?>", " ", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ")
    return re.sub(r"\s+", " ", s).strip()


def ref(i):
    return {"id": i}


# --------------------------------------------------------------------------- REDCap logic parser
TOK = re.compile(r"""\s*(?:
 (?P<var>(?:\[[^\]]+\])+)|
 (?P<str>'[^']*'|"[^"]*")|
 (?P<num>-?\d+(?:\.\d+)?)|
 (?P<op><>|!=|<=|>=|=|<|>)|
 (?P<lp>\()|(?P<rp>\))|(?P<comma>,)|
 (?P<word>[A-Za-z_@]\w*)
)""", re.X)


def tokenize(s):
    pos, out = 0, []
    s = s.strip()
    while pos < len(s):
        m = TOK.match(s, pos)
        if not m or m.end() == pos:
            raise ValueError("cannot tokenize at: " + s[pos:pos + 40])
        pos = m.end()
        k = m.lastgroup
        v = m.group(k)
        if k == "word" and v.lower() in ("and", "or"):
            out.append((v.lower(), v))
        else:
            out.append((k, v))
    return out


class Parser:
    def __init__(self, text):
        self.t = tokenize(text)
        self.i = 0

    def peek(self):
        return self.t[self.i][0] if self.i < len(self.t) else None

    def take(self, kind=None):
        tok = self.t[self.i]
        if kind and tok[0] != kind:
            raise ValueError("expected %s got %s" % (kind, tok))
        self.i += 1
        return tok

    def parse(self):
        n = self.expr()
        if self.i != len(self.t):
            raise ValueError("trailing tokens: %r" % (self.t[self.i:self.i + 5],))
        return n

    def expr(self):
        items = [self.and_()]
        while self.peek() == "or":
            self.take()
            items.append(self.and_())
        return items[0] if len(items) == 1 else ("or", items)

    def and_(self):
        items = [self.cmp()]
        while self.peek() == "and":
            self.take()
            items.append(self.cmp())
        return items[0] if len(items) == 1 else ("and", items)

    def cmp(self):
        left = self.primary()
        if self.peek() == "op":
            op = self.take()[1]
            right = self.primary()
            op = {"=": "==", "<>": "!="}.get(op, op)
            return ("cmp", op, left, right)
        return left

    def primary(self):
        k = self.peek()
        if k == "lp":
            self.take()
            n = self.expr()
            self.take("rp")
            return n
        if k == "var":
            parts = re.findall(r"\[([^\]]+)\]", self.take()[1])
            m = re.match(r"^(\w+)\((\w+)\)$", parts[-1])
            if m:
                return ("var", m.group(1), m.group(2))
            return ("var", parts[-1], None)
        if k == "str":
            return ("const", self.take()[1][1:-1])
        if k == "num":
            return ("const", self.take()[1])
        if k == "word":
            name = self.take()[1]
            args = []
            self.take("lp")
            while self.peek() != "rp":
                args.append(self.expr())
                if self.peek() == "comma":
                    self.take()
            self.take("rp")
            return ("call", name.lower(), args)
        raise ValueError("unexpected token %r" % (self.t[self.i:self.i + 3],))


def node_vars(n):
    k = n[0]
    if k == "var":
        return {n[1]}
    if k in ("or", "and"):
        return set().union(*[node_vars(c) for c in n[1]])
    if k == "cmp":
        return node_vars(n[2]) | node_vars(n[3])
    if k == "call":
        return set().union(set(), *[node_vars(c) for c in n[2]])
    return set()


def rc_compare(a, op, b):
    """REDCap-style comparison: numeric when both sides are numbers, else string."""
    try:
        fa, fb = float(a), float(b)
        a, b = fa, fb
    except (TypeError, ValueError):
        a, b = str(a), str(b)
    return {"==": a == b, "!=": a != b, "<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]


def str_compare(a, op, b):
    a, b = str(a), str(b)
    return {"==": a == b, "!=": a != b, "<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]


# --------------------------------------------------------------------------- load dictionary
def load(path):
    rows = list(csv.reader(open(path, encoding="utf-8-sig", newline="")))[1:]
    fields = []
    for r in rows:
        r = r + [""] * (18 - len(r))
        choices = []
        if r[3] in ("radio", "dropdown", "checkbox") and r[5].strip():
            for ch in r[5].split("|"):
                code, _, lab = ch.strip().partition(",")
                choices.append((code.strip(), lab.strip()))
        fields.append(dict(name=r[0].strip(), form=r[1].strip(), section=clean(r[2]), type=r[3].strip(),
                           label=clean(r[4]), rawlabel=r[4], choices=choices, calc=r[5] if r[3] == "calc" else "",
                           note=clean(r[6]), vtype=r[7].strip(), bl=r[11].strip(), req=bool(r[12].strip()),
                           ident=bool(r[10].strip()), annot=r[17].strip()))
    return fields


# --------------------------------------------------------------------------- configuration
STAGES = collections.OrderedDict([
    ("diagnosis", dict(name="02 Diagnosis", form="diagnosis", days=90, repeat=False, pfx="dx",
                       date="Date diagnosis form completed")),
    ("stage", dict(name="03 Staging", form="stage", days=90, repeat=False, pfx="stg",
                   date="Date staging form completed")),
    ("treatment", dict(name="04 Treatment", form="treatment", days=182, repeat=False, pfx="tx",
                       date="Date treatment form completed")),
    ("followup", dict(name="05 Follow-Up (annual)", form="followup_3", days=365, repeat=True, pfx="fu",
                      date="Date of Follow Up")),
])
ENROLL_FORMS = ("essential_information", "demographics")

SKIP = {"version", "site_id", "date_created", "fudate", "diagiecc", "etgiecc", "age"}
SINGLE_CHOICE_AS_CHECKBOX = True
VALUE_TYPE_OVERRIDE = {"stgwbc": "NUMBER"}
LABEL_OVERRIDE = {
    "furemyn": "Has the patient achieved known/confirmed remission (no evidence of disease) since diagnosis / the last follow-up?",
    "fupprtx": "Treatment given (prior to patient missing therapy, if applicable)",
    "fucnty": "Contact information to update",
    "natidna": "National ID not applicable",
    "stgchk": "Peripheral white blood cell count not reported",
}
SECTION_STARTS = {
    "diagnosis": {"diagidat": "Key dates", "diagconf": "Diagnosis (ICD-O-3 / ICCC-3)", "diaghv": "HIV status",
                  "diagsrc": "Referral source and class of case", "diagname": "Place of diagnosis"},
    "stage": {"stgcnsyn": "Leukaemia (ICCC Ia, Ib)", "stglocmt_2a": "Hodgkin lymphoma (ICCC IIa)",
              "stglocmt_2n": "Non-Hodgkin lymphoma (ICCC IIb-IId)", "stglocmt_3ac": "CNS tumours (ICCC III)",
              "stglocmt_4": "Neuroblastoma (ICCC IV)", "stglocmt_5": "Retinoblastoma (ICCC V)",
              "stgchemo": "Solid tumours - extent of disease", "stg_6yl": "Renal tumours (ICCC VIa)",
              "stg2_7al": "Hepatoblastoma (ICCC VIIa)", "stg2_8l": "Bone tumours (ICCC VIIIa, VIIIc)",
              "stg_9l": "Soft tissue sarcomas (ICCC IX)", "stg_10_to": "Germ cell and gonadal tumours (ICCC Xc, Xd)",
              "stgcomm": "Comments"},
    "treatment": {"exatidat": "Referral and treatment intent", "cntname": "Other treating centre",
                  "extpt": "Palliative therapy and protocol", "extxo": "Treatments administered at other centre"},
    "followup": {"furest": "Disease status", "fuppryn": "Treatment since last data entry",
                 "cntname2": "Other treating centre", "extpt2": "Palliative therapies delivered",
                 "fulka": "Vital status", "fucodp": "Cause of death", "stctry": "Place of death",
                 "fucnt": "Contact information update", "add1_2": "Updated contact details",
                 "fucomm": "Comments"},
}
ENROLL_SECTIONS = [("Essential information", ["subjid", "fname", "lname", "aname", "dob", "sex"]),
                   ("Identifiers", ["natid", "natidna", "refid"]),
                   ("Address", ["add1", "add2", "add3", "add4", "dmcity", "dmstate", "dmcntry", "region"]),
                   ("Race and ethnicity", ["race", "ethnic"]),
                   ("Parent / primary caregiver and contact", None)]
OPTIONSET_NAMES = {"dmcntry": "Country (ISO 3166 alpha-3)", "diagtop": "ICD-O-3 Topography",
                   "diagmorp": "ICD-O-3 Morphology and behaviour", "fucodp": "Cause of death",
                   "fucodq": "Cause of death (quaternary list)", "race": "Race", "ethnic": "Ethnicity", "sex": "Gender"}
ICCC_NAMES = collections.OrderedDict([
    ("Ia", "Lymphoid leukaemias"), ("Ib", "Acute myeloid leukaemias"), ("Ic", "Chronic myeloproliferative diseases"),
    ("Id", "Myelodysplastic syndrome and other myeloproliferative diseases"),
    ("Ie", "Unspecified and other specified leukaemias"),
    ("IIa", "Hodgkin lymphomas"), ("IIb", "Non-Hodgkin lymphomas (except Burkitt lymphoma)"),
    ("IIc", "Burkitt lymphoma"), ("IId", "Miscellaneous lymphoreticular neoplasms"), ("IIe", "Unspecified lymphomas"),
    ("IIIa", "Ependymomas and choroid plexus tumour"), ("IIIb", "Astrocytomas"),
    ("IIIc", "Intracranial and intraspinal embryonal tumours"), ("IIId", "Other gliomas"),
    ("IIIe", "Other specified intracranial and intraspinal neoplasms"),
    ("IIIf", "Unspecified intracranial and intraspinal neoplasms"),
    ("IVa", "Neuroblastoma and ganglioneuroblastoma"), ("IVb", "Other peripheral nervous cell tumours"),
    ("V", "Retinoblastoma"),
    ("VIa", "Nephroblastoma and other nonepithelial renal tumours"), ("VIb", "Renal carcinomas"),
    ("VIc", "Unspecified malignant renal tumours"),
    ("VIIa", "Hepatoblastoma"), ("VIIb", "Hepatic carcinomas"), ("VIIc", "Unspecified malignant hepatic tumours"),
    ("VIIIa", "Osteosarcomas"), ("VIIIb", "Chondrosarcomas"), ("VIIIc", "Ewing tumour and related sarcomas of bone"),
    ("VIIId", "Other specified malignant bone tumours"), ("VIIIe", "Unspecified malignant bone tumours"),
    ("IXa", "Rhabdomyosarcomas"),
    ("IXb", "Fibrosarcomas, peripheral nerve sheath tumours and other fibrous neoplasms"),
    ("IXc", "Kaposi sarcoma"), ("IXd", "Other specified soft tissue sarcomas"),
    ("IXe", "Unspecified soft tissue sarcomas"),
    ("Xa", "Intracranial and intraspinal germ cell tumours"),
    ("Xb", "Malignant extracranial and extragonadal germ cell tumours"),
    ("Xc", "Malignant gonadal germ cell tumours"), ("Xd", "Gonadal carcinomas"),
    ("Xe", "Other and unspecified malignant gonadal tumours"),
    ("XIa", "Adrenocortical carcinomas"), ("XIb", "Thyroid carcinomas"), ("XIc", "Nasopharyngeal carcinomas"),
    ("XId", "Malignant melanomas"), ("XIe", "Skin carcinomas"), ("XIf", "Other and unspecified carcinomas"),
    ("XIIa", "Other specified malignant tumours"), ("XIIb", "Other unspecified malignant tumours"),
    ("NONE", "No ICCC Code"),
])
ICCC_GROUPS = collections.OrderedDict([
    ("I", "Leukaemias"), ("II", "Lymphomas"), ("III", "CNS neoplasms"), ("IV", "Neuroblastoma / peripheral nervous"),
    ("V", "Retinoblastoma"), ("VI", "Renal tumours"), ("VII", "Hepatic tumours"), ("VIII", "Bone tumours"),
    ("IX", "Soft tissue sarcomas"), ("X", "Germ cell and gonadal"), ("XI", "Carcinomas and melanomas"),
    ("XII", "Other and unspecified")])
ICCC_NO_STAGING = ["Ic", "Id", "Ie", "IIe", "VIc", "VIIc"]   # TrialMaster STGDIAG_DVA_1
MALE_ONLY_TOP_BLOCK = "510 511 512 518 519 529 530 531 538 539 540 541 542 543 548 549 559 569 570 571 572 573 574 577 578 579 589".split()
# Laterality: sites TrialMaster treats as paired but the SEER manual (2026) does not list. Until a clinician decides,
# the laterality list is left unrestricted for these (see the cross-check workbook, sheet "Review").
LATERALITY_UNDER_REVIEW = "090 091 300 340 413 414".split()
FEMALE_ONLY_TOP_BLOCK = "600 601 602 608 609 619 620 621 629 630 631 632 637 638 639".split()


# --------------------------------------------------------------------------- build
class Build:
    def __init__(self, src):
        self.raw = load(src)
        self.report = []
        self.meta = collections.OrderedDict((k, []) for k in (
            "options", "optionSets", "optionGroups", "trackedEntityAttributes", "trackedEntityTypes", "dataElements",
            "programs", "programSections", "programStages", "programStageSections", "programRuleVariables",
            "programRules", "programRuleActions", "programIndicators", "visualizations", "dashboards"))
        self.optionsets = {}       # content key -> dict(id, codes)
        self.F = collections.OrderedDict()   # field name -> field model (namespace used by rules)
        self.prv = collections.OrderedDict()
        self.rules = []
        self.mapping = []
        self.names = collections.defaultdict(set)
        self.program_id = uid("program")
        self.tet_id = uid("tet")
        self.stage_id = {k: uid("stage", k) for k in STAGES}

    # ----- naming
    def unique(self, kind, value, limit):
        value = value[:limit].strip()
        base, n = value, 2
        while value.lower() in self.names[kind]:
            suf = " %d" % n
            value = base[:limit - len(suf)] + suf
            n += 1
        self.names[kind].add(value.lower())
        return value

    # ----- option sets
    def optionset(self, fname, label, choices):
        key = tuple(choices)
        if key in self.optionsets:
            return self.optionsets[key]
        codes = [c for c, _ in choices]
        if codes == ["Y", "N"]:
            nm = "Yes / No"
        elif fname in OPTIONSET_NAMES:
            nm = OPTIONSET_NAMES[fname]
        else:
            nm = "%s - %s" % (fname, label)
        nm = self.unique("optionSet", "%s %s" % (PREFIX, nm), 230)
        osid = uid("optionset", nm)
        seen, legend, opts = set(), [], []
        for i, (code, lab) in enumerate(choices, 1):
            full = clean(lab)
            short = full
            first = clean(re.split(r"<br\s*/?>|•", lab)[0])
            if len(full) > 230 or (first and first != full and len(first) <= 60):
                short = first if first else full
                if len(short) > 230:
                    sent = short.split(". ")[0]
                    short = sent if len(sent) <= 230 else short[:229] + "…"
                legend.append("%s = %s" % (short, full))
            if short.lower() in seen:
                short = ("%s (%s)" % (short[:220], code))
            seen.add(short.lower())
            oid = uid("option", osid, code)
            opts.append(ref(oid))
            self.meta["options"].append(dict(id=oid, code=code, name=short, sortOrder=i, optionSet=ref(osid)))
        self.meta["optionSets"].append(dict(id=osid, name=nm, code=re.sub(r"\W+", "_", nm.upper())[:50],
                                             valueType="TEXT", options=opts, sharing={"public": "rw------"}))
        res = dict(id=osid, name=nm, codes=codes, legend=legend, maxlen=max(len(o) for o in seen))
        self.optionsets[key] = res
        return res

    # ----- field model
    def prepare(self):
        fu_form = STAGES["followup"]["form"]
        form_stage = {v["form"]: k for k, v in STAGES.items()}
        for f in self.raw:
            if f["form"] in ENROLL_FORMS:
                f["stage"] = "enroll"
            elif f["form"] in form_stage:
                f["stage"] = form_stage[f["form"]]
            else:
                continue
            if f["stage"] == "followup":
                f["rcname"] = f["name"]
                f["name"] = re.sub(r"_v\d+$", "", f["name"])
                f["bl"] = re.sub(r"(\w)_v\d+\b", r"\1", f["bl"]) if "_arm_1" not in f["bl"] else f["bl"]
            else:
                f["rcname"] = f["name"]
            if f["name"] in self.F:
                raise SystemExit("duplicate field name " + f["name"])
            f["label"] = LABEL_OVERRIDE.get(f["name"], f["label"]).rstrip(":").strip()
            f["hidden"] = "@HIDDEN" in f["annot"]
            self.F[f["name"]] = f
        # kinds
        for f in self.F.values():
            t = f["type"]
            if f["name"] in SKIP or f["hidden"]:
                f["kind"] = "skip"
            elif t == "descriptive":
                f["kind"] = "descriptive"
            elif t == "checkbox":
                f["kind"] = "checkbox"
            elif t in ("radio", "dropdown") and len(f["choices"]) == 1 and SINGLE_CHOICE_AS_CHECKBOX:
                f["kind"] = "single"
                f["vt"] = "TRUE_ONLY"
            elif t in ("radio", "dropdown"):
                f["kind"] = "option"
                f["vt"] = "TEXT"
            elif t == "notes":
                f["kind"], f["vt"] = "value", "LONG_TEXT"
            else:
                f["kind"] = "value"
                f["vt"] = {"date_dmy": "DATE", "email": "EMAIL"}.get(f["vtype"], "TEXT")
            if f["name"] in VALUE_TYPE_OVERRIDE:
                f["vt"] = VALUE_TYPE_OVERRIDE[f["name"]]
        self.F["subjid"]["kind"] = "value"
        self.F["subjid"]["vt"] = "TEXT"

    # ----- metadata objects for fields
    def describe(self, f, extra=None):
        parts = []
        if f["note"]:
            parts.append(f["note"])
        if extra:
            parts.append(extra)
        if f.get("os") and f["os"]["legend"]:
            parts.append("Definitions: " + " | ".join(f["os"]["legend"]))
        if f["ident"]:
            parts.append("Identifier (protected health information).")
        parts.append("Source variable: %s" % f["rcname"])
        return " ".join(parts)

    def render(self, f):
        if f["kind"] == "option" and f["type"] == "radio" and len(f["choices"]) <= 6 and f["os"]["maxlen"] <= 70:
            return {"DESKTOP": {"type": "VERTICAL_RADIOBUTTONS"}, "MOBILE": {"type": "VERTICAL_RADIOBUTTONS"}}
        return None

    def build_fields(self):
        stage_label = {"diagnosis": "Diagnosis", "stage": "Staging", "treatment": "Treatment", "followup": "Follow-Up"}
        pending_desc = {}
        for f in self.F.values():
            st = f["stage"]
            if f["kind"] in ("option",):
                f["os"] = self.optionset(f["name"], f["label"], f["choices"])
            if f["kind"] == "descriptive" and f["name"] == "stg2_7a":
                pending_desc["stg2_7al"] = pending_desc["stg2_7am"] = pending_desc["stg2_7au"] = f["label"]
        for f in self.F.values():
            st = f["stage"]
            if f["kind"] in ("skip", "descriptive"):
                if f["kind"] == "skip":
                    self.mapping.append([f["rcname"], f["form"], f["type"], "(not a separate object)", "", "", "", "",
                                         self.skip_note(f)])
                continue
            if st == "enroll":
                self.build_tea(f)
                continue
            if f["kind"] == "checkbox":
                f["items"] = []
                for code, lab in f["choices"]:
                    v = "%s___%s" % (f["name"], code.lower())
                    did = uid("de", v)
                    lab = clean(lab)
                    self.meta["dataElements"].append(dict(
                        id=did, name=self.unique("de", "%s %s - %s: %s [%s]" % (PREFIX, stage_label[st], f["label"][:120], lab[:60], v), 230),
                        shortName=self.unique("deshort", "%s %s %s" % (PREFIX, v, lab), 50), code=("%s_%s" % (PREFIX, v)).upper(),
                        formName=lab, valueType="TRUE_ONLY", domainType="TRACKER", aggregationType="NONE",
                        description="Checkbox option of '%s'. Source variable: %s___%s" % (f["label"], f["rcname"], code.lower()),
                        sharing={"public": "rw------"}))
                    f["items"].append(dict(var=v, id=did, vt="TRUE_ONLY"))
                    self.mapping.append(["%s___%s" % (f["rcname"], code.lower()), f["form"], "checkbox option", "dataElement", did,
                                         ("%s_%s" % (PREFIX, v)).upper(), lab, "TRUE_ONLY", STAGES[st]["name"]])
                continue
            did = uid("de", f["name"])
            de = dict(id=did, name=self.unique("de", "%s %s - %s [%s]" % (PREFIX, stage_label[st], f["label"][:180], f["name"]), 230),
                      shortName=self.unique("deshort", "%s %s %s" % (PREFIX, f["name"], f["label"]), 50),
                      code=("%s_%s" % (PREFIX, f["name"])).upper(), formName=f["label"] or f["name"], valueType=f["vt"],
                      domainType="TRACKER", aggregationType="NONE", description=self.describe(f, pending_desc.get(f["name"])),
                      sharing={"public": "rw------"})
            if f["kind"] == "option":
                de["optionSet"] = ref(f["os"]["id"])
            self.meta["dataElements"].append(de)
            f["items"] = [dict(var=f["name"], id=did, vt=f["vt"])]
            self.mapping.append([f["rcname"], f["form"], f["type"], "dataElement", did, de["code"], f["label"], f["vt"],
                                 STAGES[st]["name"] + (" | option set: " + f["os"]["name"] if f["kind"] == "option" else "")])

    def skip_note(self, f):
        return {"version": "instrument version stamp - not needed",
                "site_id": "replaced by the DHIS2 organisation unit",
                "date_created": "replaced by the enrollment date (Day 0)",
                "fudate": "replaced by the event date of the Follow-Up stage",
                "diagiecc": "see SJC_DIAGIECC (assigned by program rules)",
                "etgiecc": "see SJC_DIAGIECC (copied into Staging by program rule)",
                "age": "see SJC_AGE (assigned by program rule)"}.get(f["name"], "hidden in REDCap (@HIDDEN) - omitted")

    def build_tea(self, f):
        aid = uid("tea", f["name"])
        tea = dict(id=aid, name=self.unique("tea", "%s %s" % (PREFIX, f["label"]), 230),
                   shortName=self.unique("teashort", "%s %s" % (PREFIX, f["label"]), 50),
                   code=("%s_%s" % (PREFIX, f["name"])).upper(), formName=f["label"], valueType=f["vt"],
                   aggregationType="NONE", description=self.describe(f), sharing={"public": "rw------"})
        if f["kind"] == "option":
            tea["optionSet"] = ref(f["os"]["id"])
        if f["name"] == "subjid":
            tea.update(generated=True, unique=True, pattern='"SJC-" + SEQUENTIAL(######)')
        if f["name"] == "refid":
            tea.update(unique=True, orgunitScope=True)
        self.meta["trackedEntityAttributes"].append(tea)
        f["items"] = [dict(var=f["name"], id=aid, vt=f["vt"])]
        self.mapping.append([f["rcname"], f["form"], f["type"], "trackedEntityAttribute", aid, tea["code"], f["label"], f["vt"],
                             "Enrollment" + (" | option set: " + f["os"]["name"] if f["kind"] == "option" else "")])

    def extra_elements(self):
        """Derived elements that are calc fields in REDCap."""
        codes = list(ICCC_NAMES.items())
        os_ = self.optionset("iccc3", "ICCC-3", [(c, ("%s - %s" % (c, n)) if c != "NONE" else n) for c, n in codes])
        self.meta["optionSets"][-1]["name"] = "SJC ICCC-3 extended classification"
        self.iccc_os = os_
        self.X = {}
        defs = [("diagiecc", "ICCC3 Extended Classification Code", "TEXT", os_, "Diagnosis",
                 "Assigned automatically from ICD-O-3 morphology and topography. Source variables: diagiecc, etgiecc"),
                ("age", "Age at Diagnosis (years)", "INTEGER_ZERO_OR_POSITIVE", None, "Diagnosis",
                 "Assigned automatically from Date of Birth and Date of Diagnosis. Source variable: age"),
                ("furemstat", "Remission status at end of this follow-up (automatic)", "TEXT",
                 self.optionset("furemstat", "Remission status", [("REM", "In remission"), ("NOREM", "Not in remission")]),
                 "Follow-Up", "Derived by program rule from the disease status answers; used to decide which disease status "
                              "question the next annual follow-up asks (replaces the cross-event logic of the REDCap follow-up forms).")]
        for var, label, vt, os2, stl, desc in defs:
            did = uid("de", var)
            de = dict(id=did, name="%s %s - %s [%s]" % (PREFIX, stl, label, var), shortName=("%s %s %s" % (PREFIX, var, label))[:50],
                      code=("%s_%s" % (PREFIX, var)).upper(), formName=label, valueType=vt, domainType="TRACKER",
                      aggregationType="NONE", description=desc, sharing={"public": "rw------"})
            if os2:
                de["optionSet"] = ref(os2["id"])
            self.meta["dataElements"].append(de)
            self.X[var] = dict(var=var, id=did, vt=vt)
            self.mapping.append([var, "(derived)", "calc", "dataElement", did, de["code"], label, vt, desc])

    # ----- program rule variables
    def var(self, name, form_ctx, opt=None, mode=None):
        """Return the expression token for a variable as seen from stage `form_ctx`."""
        if name in self.X:
            item, st = self.X[name], {"diagiecc": "diagnosis", "age": "diagnosis", "furemstat": "followup"}[name]
        else:
            f = self.F[name]
            st = f["stage"]
            if f["kind"] == "checkbox":
                if opt is None:
                    raise ValueError("checkbox %s referenced without option" % name)
                item = next(i for i in f["items"] if i["var"] == "%s___%s" % (name, opt.lower()))
            else:
                item = f["items"][0]
        if st == "enroll":
            pname, src = item["var"], "TEI_ATTRIBUTE"
        elif mode == "prev":
            pname, src = "prev_" + item["var"], "DATAELEMENT_PREVIOUS_EVENT"
        elif st == form_ctx:
            pname, src = item["var"], "DATAELEMENT_CURRENT_EVENT"
        else:
            pname, src = "%s_%s" % (STAGES[st]["pfx"], item["var"]), "DATAELEMENT_NEWEST_EVENT_PROGRAM_STAGE"
        if pname not in self.prv:
            v = dict(id=uid("prv", pname), name=pname, program=ref(self.program_id), programRuleVariableSourceType=src,
                     useCodeForOptionSet=True, valueType=item["vt"])
            if src == "TEI_ATTRIBUTE":
                v["trackedEntityAttribute"] = ref(item["id"])
            else:
                v["dataElement"] = ref(item["id"])
            if src == "DATAELEMENT_NEWEST_EVENT_PROGRAM_STAGE":
                v["programStage"] = ref(self.stage_id[st])
            self.prv[pname] = v
        return ("A{%s}" if src == "TEI_ATTRIBUTE" else "#{%s}") % pname

    # ----- ICD-O-3 pair engine (morphology x topography)
    def init_pairs(self):
        self.morph = [c for c, _ in self.F["diagmorp"]["choices"]]
        self.tops = [c for c, _ in self.F["diagtop"]["choices"]] + [""]     # "" = topography not yet entered
        self.ALLM = (1 << len(self.morph)) - 1
        self._atom = {}
        raw = next(f for f in self.raw if f["rcname"] == "diagiecc")["annot"]
        body = raw[raw.index("@CALCTEXT(") + len("@CALCTEXT("):]
        node = Parser(body).expr()      # the REDCap formula has unbalanced trailing text; take the leading if(...) chain
        chain = []
        while node[0] == "call" and node[1] == "if":
            chain.append((node[2][0], node[2][1][1]))
            node = node[2][2]
        seen, fixed = set(), []
        for cond, val in chain:
            if val in seen and val == "IXc":
                val = "IXe"     # the REDCap formula labels the IXe branch 'IXc' (typo); corrected here
                self.report.append("NOTE: REDCap ICCC formula returns 'IXc' for the IXe branch; DHIS2 assigns 'IXe'.")
            if val == "No ICCC Code":
                continue
            seen.add(val)
            fixed.append((cond, val))
        remaining = {t: self.ALLM for t in self.tops}
        self.classes = collections.OrderedDict()
        for cond, val in fixed:
            ps = self.pairset(cond)
            self.classes[val] = {t: ps[t] & remaining[t] for t in self.tops}
            for t in self.tops:
                remaining[t] &= ~ps[t]
        self.classes["NONE"] = remaining
        unknown = set(self.classes) - set(ICCC_NAMES)
        if unknown:
            raise SystemExit("unknown ICCC codes in formula: %s" % unknown)

    def atom_mask(self, op, const):
        k = (op, const)
        if k not in self._atom:
            self._atom[k] = sum(1 << i for i, c in enumerate(self.morph) if str_compare(c, op, const))
        return self._atom[k]

    def eval_pairs(self, n, t):
        k = n[0]
        if k == "or":
            m = 0
            for c in n[1]:
                m |= self.eval_pairs(c, t)
            return m
        if k == "and":
            m = self.ALLM
            for c in n[1]:
                m &= self.eval_pairs(c, t)
                if not m:
                    break
            return m
        if k == "cmp":
            (_, name, _), const = (n[2], n[3][1]) if n[2][0] == "var" else (n[3], n[2][1])
            if name == "diagmorp":
                return self.atom_mask(n[1], const)
            return self.ALLM if str_compare(t, n[1], const) else 0
        raise ValueError("unsupported node in ICD-O expression: %r" % (k,))

    def pairset(self, node):
        return {t: self.eval_pairs(node, t) for t in self.tops}

    def codes_of(self, mask):
        return [c for i, c in enumerate(self.morph) if mask >> i & 1]

    def pairs_expr(self, ps, mv, tv, iccc=None):
        """Compact DHIS2 expression (string equality only) that is true exactly for the pairs in `ps`."""
        if not any(ps.values()):
            return "false"
        head = []
        if iccc:
            # ICCC classes that lie completely inside the set are tested through the stored ICCC code
            sel, union = [], {t: 0 for t in self.tops}
            for c, cl in self.classes.items():
                if any(cl.values()) and all(cl[t] & ~ps[t] == 0 for t in self.tops):
                    sel.append(c)
                    for t in self.tops:
                        union[t] |= cl[t]
            if sel:
                head.append("(" + " || ".join("%s == '%s'" % (iccc, c) for c in sel) + ")")
                ps = {t: ps[t] & ~union[t] for t in self.tops}
                if not any(ps.values()):
                    return head[0]
        real_tops = [t for t in self.tops if t != ""]

        def eq(v, codes, universe):
            codes = list(codes)
            if len(codes) == len(universe):
                return "d2:hasValue(%s)" % v
            if len(codes) > len(universe) / 2:
                comp = [c for c in universe if c not in set(codes)]
                return "(d2:hasValue(%s) && %s)" % (v, " && ".join("%s != '%s'" % (v, c) for c in comp))
            return "(" + " || ".join("%s == '%s'" % (v, c) for c in codes) + ")"

        def top_expr(ts):
            if len(ts) == len(self.tops):
                return None
            real = [t for t in ts if t != ""]
            bits = []
            if real:
                bits.append(eq(tv, real, real_tops))
            if "" in ts:
                bits.append("!d2:hasValue(%s)" % tv)
            return bits[0] if len(bits) == 1 else "(" + " || ".join(bits) + ")"

        def join(terms):
            return " || ".join("(%s)" % t for t in terms)

        # view 1: group topographies that share the same morphology set
        g1 = collections.OrderedDict()
        for t in self.tops:
            if ps[t]:
                g1.setdefault(ps[t], []).append(t)
        v1 = []
        for mask, ts in g1.items():
            m_expr = None if mask == self.ALLM else eq(mv, self.codes_of(mask), self.morph)
            v1.append(" && ".join(x for x in (top_expr(ts), m_expr) if x) or "d2:hasValue(%s)" % mv)
        # view 2: group morphologies that share the same topography set
        g2 = collections.OrderedDict()
        for i, c in enumerate(self.morph):
            ts = tuple(t for t in self.tops if ps[t] >> i & 1)
            if ts:
                g2.setdefault(ts, []).append(c)
        v2 = []
        for ts, ms in g2.items():
            v2.append(" && ".join(x for x in (top_expr(list(ts)), eq(mv, ms, self.morph)) if x))
        body = min(join(v1), join(v2), key=len)
        return "(" + " || ".join(head + [body]) + ")"

    # ----- REDCap -> DHIS2 expression translation
    ICD = {"diagmorp", "diagtop"}

    def tr(self, n, ctx):
        k = n[0]
        vs = node_vars(n)
        if vs and vs <= self.ICD and k in ("or", "and", "cmp") and not (k == "cmp" and n[1] in ("==", "!=") and "" in (n[2][1], n[3][1])):
            mv, tv = self.var("diagmorp", ctx), self.var("diagtop", ctx)
            iccc = None if ctx == "diagnosis" else self.var("diagiecc", ctx)
            e = self.pairs_expr(self.pairset(n), mv, tv, iccc)
            if iccc and mv in e:
                self.fallbacks += 1
            return e
        if k in ("or", "and"):
            icd = [c for c in n[1] if node_vars(c) and node_vars(c) <= self.ICD]
            rest = [c for c in n[1] if c not in icd]
            parts = []
            if len(icd) > 1:
                parts.append(self.tr((k, icd), ctx))
            elif icd:
                parts.append(self.tr(icd[0], ctx))
            parts += [self.tr(c, ctx) for c in rest]
            return "(" + (" || " if k == "or" else " && ").join(parts) + ")"
        if k == "cmp":
            op, a, b = n[1], n[2], n[3]
            if a[0] == "const" and b[0] == "var":
                a, b = b, a
                op = {"<": ">", ">": "<", "<=": ">=", ">=": "<="}.get(op, op)
            if a[0] != "var" or b[0] != "const":
                raise ValueError("unsupported comparison %r" % (n,))
            name, opt, const = a[1], a[2], b[1]
            f = self.F[name]
            if f["kind"] == "checkbox":
                tok = self.var(name, ctx, opt)
                truth = (const == "1") == (op == "==")
                return "%s == true" % tok if truth else "%s != true" % tok
            tok = self.var(name, ctx)
            if const == "":
                if f["kind"] == "single":
                    return ("%s != true" if op == "==" else "%s == true") % tok
                return ("!d2:hasValue(%s)" if op == "==" else "d2:hasValue(%s)") % tok
            if f["kind"] == "single":
                return ("%s == true" if op == "==" else "%s != true") % tok
            if op in ("==", "!="):
                return "%s %s '%s'" % (tok, op, const)
            if f["kind"] != "option":
                raise ValueError("range comparison on non-option field %s" % name)
            codes = [c for c, _ in f["choices"] if rc_compare(c, op, const)]
            return "(" + (" || ".join("%s == '%s'" % (tok, c) for c in codes) or "false") + ")"
        raise ValueError("unsupported node %r" % (k,))

    # ----- rules
    def add_rule(self, name, cond, actions, stage=None, priority=None, desc="", source=""):
        rid = uid("rule", name)
        r = dict(id=rid, name=self.unique("rule", "%s %s" % (PREFIX, name), 230), program=ref(self.program_id),
                 condition=cond, description=(desc or source)[:255], programRuleActions=[])
        if stage:
            r["programStage"] = ref(self.stage_id[stage])
        if priority is not None:
            r["priority"] = priority
        for i, a in enumerate(actions):
            aid = uid("action", name, i)
            act = dict(id=aid, programRule=ref(rid), programRuleActionType=a["type"])
            for k in ("content", "data", "location"):
                if a.get(k) is not None:
                    act[k] = a[k]
            if a.get("item"):
                act["trackedEntityAttribute" if a.get("tea") else "dataElement"] = ref(a["item"])
            if a.get("optionGroup"):
                act["optionGroup"] = ref(a["optionGroup"])
            self.meta["programRuleActions"].append(act)
            r["programRuleActions"].append(ref(aid))
        self.meta["programRules"].append(r)
        self.rules.append([r["name"], STAGES[stage]["name"] if stage else "Enrollment / all stages",
                           ", ".join(sorted({a["type"] for a in actions})), len(actions), cond, source])
        return r

    def conditional(self, f):
        return bool(f["bl"]) or f["name"] in self.BL_OVERRIDE

    def cond_required(self, f):
        return f["req"] and self.conditional(f) and f["kind"] in ("value", "option")

    def static_required(self, f):
        return f["req"] and not self.conditional(f) and f["kind"] in ("value", "option") and f["name"] != "subjid"

    def items_of(self, f):
        return [dict(item=i["id"], tea=f["stage"] == "enroll") for i in f.get("items", [])]

    BL_OVERRIDE = {
        "natid": "[natidna] = ''", "natidna": "[natid] = ''",
        "furest": None, "furemyn": None,       # handled in manual follow-up rules
    }

    def build_rules(self):
        self.fallbacks = 0
        self.vis = {}
        for ctx in ["enroll"] + list(STAGES):
            groups = collections.OrderedDict()
            for f in self.F.values():
                if f["stage"] != ctx or f["kind"] in ("skip",):
                    continue
                bl = self.BL_OVERRIDE.get(f["name"], f["bl"])
                if not bl or "datediff" in bl:
                    continue
                if f["kind"] == "descriptive":
                    if f["label"].upper().startswith("WARNING") or f["name"] in ("stg2_7a",) or f["name"].startswith("diagiecc_") \
                            or re.match(r"fupprtx.*_txt$", f["name"]):
                        continue
                cond = self.tr(Parser(bl).parse(), ctx)
                self.vis[f["name"]] = cond
                if f["kind"] == "descriptive":
                    self.add_rule("%s note %s" % (ctx, f["name"]), cond,
                                  [dict(type="DISPLAYTEXT", location="feedback", content=f["label"])],
                                  stage=None if ctx == "enroll" else ctx, source=bl)
                    continue
                groups.setdefault(cond, []).append(f)
            for cond, fs in groups.items():
                acts = []
                for f in fs:
                    acts += [dict(type="HIDEFIELD", **it) for it in self.items_of(f)]
                nm = fs[0]["name"] + ("" if len(fs) == 1 else " +%d" % (len(fs) - 1))
                self.add_rule("%s show-if %s" % (ctx, nm), "!(%s)" % cond, acts, stage=None if ctx == "enroll" else ctx,
                              desc="Hide [%s] unless: %s" % (", ".join(f["name"] for f in fs), fs[0]["bl"]),
                              source=self.BL_OVERRIDE.get(fs[0]["name"], fs[0]["bl"]))
                # required in REDCap only while shown: DHIS2 enforces static "compulsory" even on hidden
                # fields, so conditionally shown required fields are made mandatory by rule instead
                req = [f for f in fs if self.cond_required(f)]
                if req:
                    acts = []
                    for f in req:
                        acts += [dict(type="SETMANDATORYFIELD", **it) for it in self.items_of(f)]
                    nm = req[0]["name"] + ("" if len(req) == 1 else " +%d" % (len(req) - 1))
                    self.add_rule("%s required-if %s" % (ctx, nm), cond, acts, stage=None if ctx == "enroll" else ctx,
                                  desc="Required while shown: [%s]" % ", ".join(f["name"] for f in req),
                                  source="Required + branching logic: " + self.BL_OVERRIDE.get(req[0]["name"], req[0]["bl"]))
            # checkbox groups that are required: at least one option
            for f in self.F.values():
                if f["stage"] == ctx and f["kind"] == "checkbox" and f["req"]:
                    none = "!(" + " || ".join("%s == true" % self.var(f["name"], ctx, c) for c, _ in f["choices"]) + ")"
                    cond = none if f["name"] not in self.vis else "(%s) && %s" % (self.vis[f["name"]], none)
                    self.add_rule("%s required %s" % (ctx, f["name"]), cond,
                                  [dict(type="ERRORONCOMPLETE", content="At least one option must be selected: " + f["label"],
                                        item=f["items"][0]["id"])], stage=ctx, source="Required checkbox group")
            # character limits
            for f in self.F.values():
                m = re.search(r"@CHARLIMIT\s*=\s*(\d+)", f["annot"])
                if f["stage"] == ctx and m and f["kind"] == "value" and f["vt"] in ("TEXT", "LONG_TEXT"):
                    tok = self.var(f["name"], ctx)
                    self.add_rule("%s charlimit %s" % (ctx, f["name"]), "d2:hasValue(%s) && d2:length(%s) > %s" % (tok, tok, m.group(1)),
                                  [dict(type="SHOWERROR", content="Maximum %s characters." % m.group(1), **self.items_of(f)[0])],
                                  stage=None if ctx == "enroll" else ctx, source="@CHARLIMIT=" + m.group(1))
        self.manual_rules()

    def manual_rules(self):
        V = self.var
        F = self.F
        de = lambda n: (self.X[n]["id"] if n in self.X else F[n]["items"][0]["id"])
        R = self.add_rule
        # ---------------- enrollment
        R("enroll DOB before 1980", "d2:hasValue(A{dob}) && d2:daysBetween('1980-01-01', A{dob}) < 0",
          [dict(type="SHOWWARNING", content="Patient Date of Birth should not be prior to 1980. Please correct or verify.", item=de("dob"), tea=True)],
          source="TrialMaster DOB_VAL_1")
        V("dob", "enroll")
        for n in ("dmcity", "dmstate"):
            R("enroll text only %s" % n, "d2:hasValue(%s) && d2:validatePattern(%s, '.*[0-9].*')" % (V(n, "enroll"), V(n, "enroll")),
              [dict(type="SHOWWARNING", content="This field allows text only. Please correct.", item=de(n), tea=True)],
              source="TrialMaster DMCITY_VAL_2 / DMSTATE_VAL_2")
        # ---------------- diagnosis
        d = "diagnosis"
        dob, dx = V("dob", d), V("diagdat", d)
        R("diagnosis assign age", "d2:hasValue(%s) && d2:hasValue(%s) && d2:daysBetween(%s, %s) >= 0" % (dob, dx, dob, dx),
          [dict(type="ASSIGN", data="d2:yearsBetween(%s, %s)" % (dob, dx), item=de("age"))], stage=d, priority=1,
          source="REDCap calc [age]; TrialMaster AGE_DVA_1")
        R("diagnosis diagdat before DOB", "d2:hasValue(%s) && d2:hasValue(%s) && d2:daysBetween(%s, %s) < 0" % (dob, dx, dob, dx),
          [dict(type="SHOWERROR", content="Date of Diagnosis should not be before Date of Birth.", item=de("diagdat"))], stage=d,
          source="REDCap diagwarn_2")
        for other, txt, src in (("diagidat", "Date of Initial Onset of Cancer-Related Symptoms", "DIAGDAT_VAL_2"),
                                ("diagfdat", "Date of First Medical Assessment for Cancer Associated Symptoms", "DIAGDAT_VAL_3")):
            o = V(other, d)
            R("diagnosis diagdat before %s" % other, "d2:hasValue(%s) && d2:hasValue(%s) && d2:daysBetween(%s, %s) < 0" % (o, dx, o, dx),
              [dict(type="SHOWWARNING", content="Date should not be prior to %s. Please verify." % txt, item=de("diagdat"))], stage=d,
              source="TrialMaster " + src)
            R("diagnosis %s before DOB" % other, "d2:hasValue(%s) && d2:hasValue(%s) && d2:daysBetween(%s, %s) < 0" % (dob, o, dob, o),
              [dict(type="SHOWWARNING", content="Date should not be before Date of Birth. Please verify.", item=de(other))], stage=d,
              source="Consistency check (date before birth)")
        hv = V("diaghvda", d)
        R("diagnosis HIV test before DOB", "d2:hasValue(%s) && d2:hasValue(%s) && d2:daysBetween(%s, %s) < 0" % (dob, hv, dob, hv),
          [dict(type="SHOWWARNING", content="Date should not be before Date of Birth. Please verify.", item=de("diaghvda"))], stage=d,
          source="Consistency check (date before birth)")
        sex, top = V("sex", d), V("diagtop", d)
        blocked = "(%s == '1' && (%s)) || (%s == '2' && (%s))" % (
            sex, " || ".join("%s == '%s'" % (top, c) for c in MALE_ONLY_TOP_BLOCK),
            sex, " || ".join("%s == '%s'" % (top, c) for c in FEMALE_ONLY_TOP_BLOCK))
        R("diagnosis topography vs gender", blocked,
          [dict(type="SHOWERROR", content="The Topography selected is not valid based on subject's gender. Please verify and correct.", item=de("diagtop"))],
          stage=d, source="TrialMaster DIAGTOP_VAL_1")
        mv, tv = V("diagmorp", d), V("diagtop", d)
        for code, cl in self.classes.items():
            if not any(cl.values()):
                self.report.append("NOTE: ICCC class %s is never reached by any morphology/topography in the code lists." % code)
                continue
            R("diagnosis assign ICCC %s" % code, self.pairs_expr(cl, mv, tv),
              [dict(type="ASSIGN", data="'%s'" % code, item=de("diagiecc"))], stage=d, priority=1,
              source="REDCap @CALCTEXT [diagiecc] branch %s" % code)
        R("diagnosis clear ICCC", "!d2:hasValue(%s)" % mv, [dict(type="ASSIGN", data="''", item=de("diagiecc"))], stage=d, priority=1,
          source="REDCap @CALCTEXT [diagiecc]")
        # ---------------- not-confirmed warnings (REDCap stg_warn / ex_warn / fu_warn)
        for st in ("stage", "treatment", "followup"):
            c = "%s == 'N'" % V("diagconf", st)
            msg = "WARNING: Patient does not have a confirmed cancer diagnosis. Do not complete this form."
            R("%s not confirmed warning" % st, c, [dict(type="DISPLAYTEXT", location="feedback", content=msg),
                                                    dict(type="WARNINGONCOMPLETE", content=msg)], stage=st,
              source="REDCap stg_warn / ex_warn / fu_warn")
        # ---------------- staging
        s = "stage"
        icc = V("diagiecc", s)
        R("stage copy ICCC", "d2:hasValue(%s)" % icc, [dict(type="ASSIGN", data=icc, item=de("diagiecc"))], stage=s, priority=1,
          source="REDCap @CALCTEXT [etgiecc]")
        R("stage staging not applicable", "(" + " || ".join("%s == '%s'" % (icc, c) for c in ICCC_NO_STAGING) + ")",
          [dict(type="DISPLAYTEXT", location="feedback", content="Staging is not applicable for this ICCC-3 code.")], stage=s,
          source="TrialMaster STGDIAG_DVA_1")
        w = V("stgwbc", s)
        R("stage WBC range", "d2:hasValue(%s) && (%s > 2000000 || %s < 0)" % (w, w, w),
          [dict(type="SHOWERROR", content="WBC count value (mcL) is not within range. Please verify and correct.", item=de("stgwbc"))],
          stage=s, source="TrialMaster STGWBC_VAL_1")
        # ---------------- treatment
        t = "treatment"
        dob, dx = V("dob", t), V("diagdat", t)
        for n, lab in (("exatidat", "Date of Referral to Treatment Institution"), ("exstdat", "Date curative treatment started")):
            x = V(n, t)
            R("treatment %s before DOB" % n, "d2:hasValue(%s) && d2:hasValue(%s) && d2:daysBetween(%s, %s) < 0" % (dob, x, dob, x),
              [dict(type="SHOWERROR", content="Date cannot be prior to Date of Birth. Please correct.", item=de(n))], stage=t,
              source="Consistency check (date before birth)")
        x = V("exstdat", t)
        R("treatment start before diagnosis", "d2:hasValue(%s) && d2:hasValue(%s) && d2:daysBetween(%s, %s) < 0" % (dx, x, dx, x),
          [dict(type="SHOWWARNING", content="Date should not be prior to Date of Diagnosis. Please verify.", item=de("exstdat"))], stage=t,
          source="TrialMaster FUTXDAT_VAL_4 (same check applied to treatment start)")
        # ---------------- follow-up
        u = "followup"
        g = lambda n: V(n, u)
        rem = "(%s == 'Y' || (%s == 'Y' && %s != 'Y') || (%s == 'N' && %s == 'N') || (%s == 'Y' && %s != 'Y'))" % (
            g("furest"), g("furemyn"), g("furelyn"), g("furest"), g("furelyn"), g("furemyn2"), g("furelyn2"))
        answered = "(d2:hasValue(%s) || d2:hasValue(%s))" % (g("furest"), g("furemyn"))
        R("followup assign remission status REM", rem, [dict(type="ASSIGN", data="'REM'", item=de("furemstat"))], stage=u, priority=1,
          source="Derived (replaces REDCap cross-event follow-up logic)")
        R("followup assign remission status NOREM", "%s && !%s" % (answered, rem),
          [dict(type="ASSIGN", data="'NOREM'", item=de("furemstat"))], stage=u, priority=1,
          source="Derived (replaces REDCap cross-event follow-up logic)")
        R("followup clear remission status", "!%s" % answered, [dict(type="ASSIGN", data="''", item=de("furemstat"))], stage=u, priority=1,
          source="Derived (replaces REDCap cross-event follow-up logic)")
        prev = V("furemstat", u, mode="prev")
        conf = V("diagconf", u)
        R("followup show-if furest", "!(%s == 'REM')" % prev, [dict(type="HIDEFIELD", item=de("furest"))], stage=u,
          source="REDCap followup_2..5 [furest]: previous follow-up ended in remission")
        R("followup required-if furest", "%s == 'REM'" % prev, [dict(type="SETMANDATORYFIELD", item=de("furest"))], stage=u,
          source="REDCap followup_2..5 [furest] required while shown")
        R("followup required-if furemyn", "%s == 'Y' && %s != 'REM'" % (conf, prev), [dict(type="SETMANDATORYFIELD", item=de("furemyn"))], stage=u,
          source="REDCap [furemyn] required while shown")
        R("followup show-if furemyn", "!(%s == 'Y' && %s != 'REM')" % (conf, prev), [dict(type="HIDEFIELD", item=de("furemyn"))], stage=u,
          source="REDCap initial_followup [furemyn] (diagconf = Y) and followup_2..5 [furemyn] (previous follow-up not in remission)")
        R("followup date before diagnosis", "d2:hasValue(%s) && d2:daysBetween(%s, V{event_date}) < 0" % (g("diagdat"), g("diagdat")),
          [dict(type="DISPLAYTEXT", location="feedback", content="WARNING: Follow up date is before date of diagnosis."),
           dict(type="WARNINGONCOMPLETE", content="Follow up date is before date of diagnosis.")], stage=u, source="REDCap fu_warn_3")
        R("followup death certificate vs status", "%s == '7' && d2:hasValue(%s) && %s != '1'" % (g("fumeth"), g("fulka"), g("fulka")),
          [dict(type="SHOWERROR", content='Last known vital status is not "Dead". Please correct or verify.', item=de("fumeth"))], stage=u,
          source="TrialMaster FUMETH_VAL_1")
        dob, dx = g("dob"), g("diagdat")
        for n in ("furemdat", "fureldat", "furemdat2", "fureldat2", "fudthdat", "fudat"):
            x = g(n)
            R("followup %s before DOB" % n, "d2:hasValue(%s) && d2:hasValue(%s) && d2:daysBetween(%s, %s) < 0" % (dob, x, dob, x),
              [dict(type="SHOWERROR", content="Date cannot be prior to Date of Birth. Please correct.", item=de(n))], stage=u,
              source="TrialMaster FURELDAT_VAL_1 (applied to all follow-up dates)")
            R("followup %s before diagnosis" % n, "d2:hasValue(%s) && d2:hasValue(%s) && d2:daysBetween(%s, %s) < 0" % (dx, x, dx, x),
              [dict(type="SHOWWARNING", content="Date should not be prior to Date of Diagnosis. Please verify.", item=de(n))], stage=u,
              source="TrialMaster FURELDAT_VAL_4 / FUTXDAT_VAL_4 (applied to all follow-up dates)")
        for a, b, msg in (("furemdat", "fureldat", "Date of Relapse should not be prior to Date of Remission. Please verify."),
                          ("fureldat", "furemdat2", "Date of Remission should not be prior to the preceding Date of Relapse. Please verify."),
                          ("furemdat2", "fureldat2", "Date of Relapse should not be prior to Date of Remission. Please verify.")):
            R("followup %s before %s" % (b, a), "d2:hasValue(%s) && d2:hasValue(%s) && d2:daysBetween(%s, %s) < 0" % (g(a), g(b), g(a), g(b)),
              [dict(type="SHOWWARNING", content=msg, item=de(b))], stage=u, source="Consistency check (remission / relapse sequence)")
        for n, lab, src in (("exatidat", "Date of referral to treatment institution", "FUDTH_VAL_5"),
                            ("exstdat", "Date treatment started", "FUDTH_VAL_6")):
            R("followup death before %s" % n, "d2:hasValue(%s) && d2:hasValue(%s) && d2:daysBetween(%s, %s) < 0" % (g(n), g("fudthdat"), g(n), g("fudthdat")),
              [dict(type="SHOWWARNING", content="Date should not be prior to %s. Please verify." % lab, item=de("fudthdat"))], stage=u,
              source="TrialMaster " + src)

    # ----- program, stages, sections
    # ----- morphology list filtered by topography (SEER ICD-O-3 Site/Histology Validation List)
    def build_morph_filter(self):
        """One option group per SEER site group (groups with the same valid morphologies are merged), and per group:
        a rule that shows only those morphologies once the topography is chosen, and a rule that blocks a morphology
        that is not valid for the chosen topography (e.g. after the topography was changed)."""
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seer_site_morphology.csv")
        de = {d["code"]: d for d in self.meta["dataElements"]}
        top_de, morph_de = de[PREFIX + "_DIAGTOP"], de[PREFIX + "_DIAGMORP"]
        osid = morph_de["optionSet"]["id"]
        morph_opt = {o["code"]: o["id"] for o in self.meta["options"] if o["optionSet"]["id"] == osid}
        top_codes = [o["code"] for o in self.meta["options"] if o["optionSet"]["id"] == top_de["optionSet"]["id"]]
        # Pairs a clinician approved in addition to SEER (morphology_additions.csv, status "approved").
        extra = collections.defaultdict(set)
        add = os.path.join(os.path.dirname(os.path.abspath(__file__)), "morphology_additions.csv")
        n_extra = 0
        if os.path.exists(add):
            with open(add, encoding="utf-8") as fh:
                for row in csv.DictReader(fh):
                    if row["status"].strip().lower() == "approved":
                        t, mc = row["topography"].strip(), row["morphology"].strip().replace("/", "-")
                        if t not in top_codes or mc not in morph_opt:
                            raise SystemExit("morphology_additions.csv: unknown code in %s / %s" % (t, mc))
                        extra[t].add(mc)
                        n_extra += 1
        site_of, valid_of, order = {}, {}, []
        with open(src, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                nums = set()
                for part in row["seer_site_recode"].split(","):
                    a, _, b = part.strip().partition("-")
                    nums |= set(range(int(a[1:]), int(b[1:] if b else a[1:]) + 1))
                valid = {c.replace("/", "-") for c in row["valid_morphology_codes"].split()} & set(morph_opt)
                for t in sorted(c for c in top_codes if int(c) in nums):      # by number: REDCap stores C02.3 as "23"
                    site_of[t] = row["site_description"]
                    valid_of[t] = frozenset(valid | extra[t])
                    order.append(t)
        missing = [c for c in top_codes if c not in site_of]
        if missing:
            raise SystemExit("topography codes not covered by the SEER list: %s" % missing)
        groups = collections.OrderedDict()          # frozenset(valid morphology option codes) -> [site names, topographies]
        for t in order:
            g = groups.setdefault(valid_of[t], [[], set()])
            if site_of[t] not in g[0]:
                g[0].append(site_of[t])
            g[1].add(t)
        top_var, morph_var = self.var("diagtop", "diagnosis"), self.var("diagmorp", "diagnosis")
        for n, (valid, (sites, tops)) in enumerate(groups.items(), 1):
            label = " / ".join(s.title() for s in sites)
            gid = uid("optiongroup", "seer", *sorted(tops))
            self.meta["optionGroups"].append(dict(
                id=gid, name=self.unique("optionGroup", "%s SEER morphology - %s" % (PREFIX, label), 230),
                shortName=self.unique("optionGroupShort", "%s SEER morph %02d %s" % (PREFIX, n, label), 50),
                code="%s_SEER_MORPH_%02d" % (PREFIX, n), optionSet=ref(osid),
                options=[ref(morph_opt[c]) for c in sorted(valid)], sharing={"public": "rw------"}))
            in_site = "d2:hasValue(%s) && d2:validatePattern(%s, '^(%s)$')" % (top_var, top_var, "|".join(sorted(tops)))
            src_txt = "SEER ICD-O-3 Site/Histology Validation List (2022): %s" % label
            self.add_rule("dx SEER morphology list %02d" % n, in_site,
                          [dict(type="SHOWOPTIONGROUP", item=morph_de["id"], optionGroup=gid)],
                          stage="diagnosis", source=src_txt)
            self.add_rule("dx SEER morphology check %02d" % n,
                          "%s && d2:hasValue(%s) && !d2:validatePattern(%s, '^(%s)$')"
                          % (in_site, morph_var, morph_var, "|".join(sorted(valid))),
                          [dict(type="SHOWERROR", item=morph_de["id"],
                                content="This morphology is not on the SEER list of valid morphologies for this "
                                        "topography (%s). Check the topography and the morphology." % label.lower())],
                          stage="diagnosis", source=src_txt)
        self.report.append("morphology filter: %d SEER site groups -> %d option groups (%d topographies), "
                           "%d clinician-approved additions" % (len(set(site_of.values())), len(groups), len(site_of), n_extra))

    # ----- laterality options limited by topography (SEER Program Coding and Staging Manual 2026, "Laterality")
    def build_laterality_filter(self):
        """Paired sites (SEER table "Sites for Which Laterality Codes Must Be Recorded"): codes 1, 2, 3, 4, 9, plus 5
        (midline) only for the sites SEER names. Other sites: laterality is set to 0 "Not a paired site", as
        TrialMaster and SEER*DMS do. Sites in LATERALITY_UNDER_REVIEW are left unrestricted."""
        src = os.path.join(os.path.dirname(os.path.abspath(__file__)), "seer_laterality_sites.csv")
        de = {d["code"]: d for d in self.meta["dataElements"]}
        top_de, lat_de = de[PREFIX + "_DIAGTOP"], de[PREFIX + "_TUMLAT"]
        osid = lat_de["optionSet"]["id"]
        lat_opt = {o["code"]: o["id"] for o in self.meta["options"] if o["optionSet"]["id"] == osid}
        top_codes = [o["code"] for o in self.meta["options"] if o["optionSet"]["id"] == top_de["optionSet"]["id"]]
        paired, midline = set(), set()
        with open(src, encoding="utf-8") as fh:
            for row in csv.DictReader(fh):
                a, _, b = row["icd_o_3_codes"].partition("-")
                nums = set(range(int(a[1:]), int(b[1:] if b else a[1:]) + 1))
                (midline if row["midline_code_5_allowed"] == "yes" else paired).update(c for c in top_codes if int(c) in nums)
        review = set(LATERALITY_UNDER_REVIEW) & set(top_codes)
        if review & (paired | midline):
            raise SystemExit("laterality: a site under review is in the SEER table")
        unpaired = set(top_codes) - paired - midline - review
        top_var, lat_var = self.var("diagtop", "diagnosis"), self.var("tumlat", "diagnosis")
        src_txt = "SEER Program Coding and Staging Manual 2026, Laterality (TrialMaster TUMLAT_DCF_1 / TUMLAT_DVA_1)"
        in_set = lambda codes: "d2:hasValue(%s) && d2:validatePattern(%s, '^(%s)$')" % (top_var, top_var, "|".join(sorted(codes)))
        for key, label, codes, allowed in (
                ("paired", "paired site", paired, ["1", "2", "3", "4", "9"]),
                ("midline", "paired site where a midline tumour is possible", midline, ["1", "2", "3", "4", "5", "9"])):
            gid = uid("optiongroup", "laterality", key)
            self.meta["optionGroups"].append(dict(
                id=gid, name="%s Laterality - %s" % (PREFIX, label), shortName=("%s Laterality %s" % (PREFIX, key))[:50],
                code="%s_LATERALITY_%s" % (PREFIX, key.upper()), optionSet=ref(osid),
                options=[ref(lat_opt[c]) for c in allowed], sharing={"public": "rw------"}))
            self.add_rule("dx laterality list %s" % key, in_set(codes),
                          [dict(type="SHOWOPTIONGROUP", item=lat_de["id"], optionGroup=gid)], stage="diagnosis", source=src_txt)
            self.add_rule("dx laterality check %s" % key,
                          "%s && d2:hasValue(%s) && !d2:validatePattern(%s, '^(%s)$')"
                          % (in_set(codes), lat_var, lat_var, "|".join(allowed)),
                          [dict(type="SHOWERROR", item=lat_de["id"],
                                content="This laterality does not fit the topography: it is a paired site%s. Choose one of "
                                        "the options offered." % ("" if key == "midline" else
                                                                  ", and 'midline tumor' applies only to brain, cranial "
                                                                  "nerve, cerebral meninges and skin of face, scalp, neck "
                                                                  "and trunk sites"))],
                          stage="diagnosis", source=src_txt)
        self.add_rule("dx laterality not a paired site", in_set(unpaired),
                      [dict(type="ASSIGN", data="'0'", item=lat_de["id"])], stage="diagnosis", priority=1, source=src_txt)
        self.report.append("laterality filter: %d paired sites (%d of them with midline), %d not paired (set to 0), "
                           "%d under review (unrestricted)" % (len(paired | midline), len(midline), len(unpaired), len(review)))

    def build_program(self):
        # tracked entity type
        tet_attrs = ["subjid", "fname", "lname", "dob", "sex"]
        self.meta["trackedEntityTypes"].append(dict(
            id=self.tet_id, name="SJCARES Patient", shortName="SJCARES Patient", description="Child or adolescent registered in the SJCARES hospital-based cancer registry",
            featureType="NONE", allowAuditLog=True, minAttributesRequiredToSearch=1,
            trackedEntityTypeAttributes=[dict(trackedEntityAttribute=ref(self.F[n]["items"][0]["id"]), displayInList=True,
                                              mandatory=False, searchable=n != "sex") for n in tet_attrs],
            sharing={"public": "rwrw----"}))
        enroll = [f for f in self.F.values() if f["stage"] == "enroll" and f.get("items")]
        searchable = {"subjid", "fname", "lname", "dob", "natid", "refid", "dmphn"}
        in_list = {"subjid", "fname", "lname", "dob", "sex", "refid"}
        pteas = []
        for i, f in enumerate(enroll, 1):
            p = dict(id=uid("ptea", f["name"]), trackedEntityAttribute=ref(f["items"][0]["id"]), sortOrder=i,
                     mandatory=self.static_required(f), searchable=f["name"] in searchable,
                     displayInList=f["name"] in in_list, allowFutureDate=False)
            r = self.render(f)
            if r:
                p["renderType"] = r
            pteas.append(p)
        used = set()
        sections = []
        for i, (title, names) in enumerate(ENROLL_SECTIONS, 1):
            if names is None:
                names = [f["name"] for f in enroll if f["name"] not in used]
            used |= set(names)
            sid = uid("psection", title)
            sections.append(ref(sid))
            self.meta["programSections"].append(dict(id=sid, name=title, sortOrder=i, program=ref(self.program_id),
                                                     trackedEntityAttributes=[ref(self.F[n]["items"][0]["id"]) for n in names]))
        instr = {f["form"]: f["label"] for f in self.raw if f["type"] == "descriptive" and f["label"].startswith("Instructions")}
        stage_instr = {}
        for f in self.raw:
            if f["section"].startswith("Instructions"):
                stage_instr[f["form"]] = f["section"]
        raw_instr = {}
        for f in self.raw:
            if f["type"] == "descriptive" and clean(f["rawlabel"]).startswith("Instructions"):
                raw_instr.setdefault(f["form"], clean(f["rawlabel"]))
        self.meta["programs"].append(dict(
            id=self.program_id, name=PROGRAM_NAME, shortName="SJCARES Registry", code="SJCARES_REGISTRY",
            description="Hospital-based childhood cancer registry (SJCARES core registry data set). "
                        + raw_instr.get("essential_information", "") + " " + raw_instr.get("demographics", ""),
            programType="WITH_REGISTRATION", trackedEntityType=ref(self.tet_id), version=1,
            enrollmentDateLabel="Day 0 (date first presented / admitted)", displayIncidentDate=False,
            onlyEnrollOnce=False, selectEnrollmentDatesInFuture=False, selectIncidentDatesInFuture=False,
            displayFrontPageList=True, useFirstStageDuringRegistration=False, ignoreOverdueEvents=False,
            minAttributesRequiredToSearch=1, maxTeiCountToReturn=50, accessLevel="OPEN", featureType="NONE",
            expiryDays=0, completeEventsExpiryDays=0, openDaysAfterCoEndDate=0,
            programTrackedEntityAttributes=pteas, programSections=sections,
            programStages=[ref(i) for i in self.stage_id.values()], organisationUnits=[],
            sharing={"public": "rwrw----"}))
        report_des = {"diagconf", "diagdat", "diagmorp", "diagtop", "diagiecc", "age", "exgah", "exstdat", "fulka", "fudthdat",
                      "fudat", "furemstat", "stglocmt"}
        for order, (key, cfg) in enumerate(STAGES.items(), 1):
            psdes, sections, cur = [], [], None
            starts = SECTION_STARTS[key]
            fields = [f for f in self.F.values() if f["stage"] == key and f.get("items")]
            seq = []
            for f in fields:
                seq.append((f["name"], f, f["items"], self.static_required(f)))
                if key == "diagnosis" and f["name"] == "diagdat":
                    seq.append(("age", None, [self.X["age"]], False))
                if key == "diagnosis" and f["name"] == "diagmorp":
                    seq.append(("diagiecc", None, [self.X["diagiecc"]], False))
            if key == "stage":
                seq.insert(0, ("diagiecc", None, [self.X["diagiecc"]], False))
            if key == "followup":
                idx = next(i for i, s in enumerate(seq) if s[0] == "fuppryn")
                seq.insert(idx, ("furemstat", None, [self.X["furemstat"]], False))
            n = 0
            for name, f, items, comp in seq:
                if name in starts or cur is None:
                    cur = dict(id=uid("section", key, starts.get(name, "General")), name=starts.get(name, "ICCC-3 classification" if key == "stage" else "General"),
                               sortOrder=len(sections) + 1, programStage=ref(self.stage_id[key]), dataElements=[])
                    sections.append(cur)
                elif f is not None and f["kind"] == "checkbox":
                    cur = dict(id=uid("section", key, name), name=f["label"][:230], sortOrder=len(sections) + 1,
                               programStage=ref(self.stage_id[key]), dataElements=[])
                    sections.append(cur)
                for it in items:
                    n += 1
                    p = dict(id=uid("psde", key, it["var"]), dataElement=ref(it["id"]), compulsory=bool(comp), sortOrder=n,
                             displayInReports=name in report_des, allowFutureDate=False, allowProvidedElsewhere=False)
                    r = self.render(f) if f else None
                    if r:
                        p["renderType"] = r
                    psdes.append(p)
                    cur["dataElements"].append(ref(it["id"]))
            self.meta["programStageSections"] += sections
            desc = raw_instr.get(cfg["form"]) or stage_instr.get(cfg["form"]) or ""
            if key == "followup":
                desc = (raw_instr.get("initial_followup", "") + " Add one Follow-Up event per year (Year 1 to Year 5 and beyond).").strip()
            st = dict(id=self.stage_id[key], name=cfg["name"], description=desc, program=ref(self.program_id), sortOrder=order,
                      repeatable=cfg["repeat"], autoGenerateEvent=True, generatedByEnrollmentDate=True, minDaysFromStart=cfg["days"],
                      openAfterEnrollment=False, validationStrategy="ON_COMPLETE", executionDateLabel=cfg["date"],
                      dueDateLabel="Due date", blockEntryForm=False, hideDueDate=False, featureType="NONE",
                      enableUserAssignment=False, preGenerateUID=False, displayGenerateEventBox=cfg["repeat"],
                      programStageDataElements=psdes, programStageSections=[ref(s["id"]) for s in sections],
                      sharing={"public": "rwrw----"})
            if cfg["repeat"]:
                st["standardInterval"] = 365
            self.meta["programStages"].append(st)

    def build_indicators(self):
        sd = lambda stage, n: "#{%s.%s}" % (self.stage_id[stage], self.X[n]["id"] if n in self.X else self.F[n]["items"][0]["id"])
        bounds = lambda pid: [
            dict(id=uid("apb", pid, 1), analyticsPeriodBoundaryType="AFTER_START_OF_REPORTING_PERIOD", boundaryTarget="ENROLLMENT_DATE"),
            dict(id=uid("apb", pid, 2), analyticsPeriodBoundaryType="BEFORE_END_OF_REPORTING_PERIOD", boundaryTarget="ENROLLMENT_DATE")]
        iccc = sd("diagnosis", "diagiecc")
        items = [("Patients registered", None),
                 ("Confirmed cancer diagnosis", "%s == 'Y'" % sd("diagnosis", "diagconf")),
                 ("Not confirmed (non-cancer diagnosis)", "%s == 'N'" % sd("diagnosis", "diagconf")),
                 ("Curative treatment given entirely at site", "%s == '1'" % sd("treatment", "exgah")),
                 ("Upfront abandonment / refusal of curative treatment", "%s == '4'" % sd("treatment", "exrsn")),
                 ("Treatment abandonment at follow-up", "%s == '4'" % sd("followup", "futxrsn")),
                 ("Last known vital status - dead", "%s == '1'" % sd("followup", "fulka")),
                 ("Last known vital status - alive", "%s == '2'" % sd("followup", "fulka")),
                 ("Not seen since last follow-up", "%s == '4'" % sd("followup", "fulka")),
                 ("HIV positive", "%s == '1'" % sd("diagnosis", "diaghv"))]
        for g, gname in ICCC_GROUPS.items():
            codes = [c for c in ICCC_NAMES if re.match(r"^%s[a-f]?$" % g, c)]
            items.append(("ICCC %s %s" % (g, gname), " || ".join("%s == '%s'" % (iccc, c) for c in codes)))
        for i, (name, flt) in enumerate(items, 1):
            pid = uid("pi", name)
            self.pi = getattr(self, "pi", {})
            self.pi[name] = pid
            pi = dict(id=pid, name="%s %s" % (PREFIX, name), shortName=("%s %s" % (PREFIX, name))[:50],
                      code=("%s_PI_%02d" % (PREFIX, i)), program=ref(self.program_id), expression="V{enrollment_count}",
                      analyticsType="ENROLLMENT", aggregationType="COUNT", analyticsPeriodBoundaries=bounds(pid),
                      description="Count of enrollments (by Day 0 date)" + (" where: " + name if flt else ""),
                      sharing={"public": "rw------"})
            if flt:
                pi["filter"] = flt
            self.meta["programIndicators"].append(pi)

    def build_dashboard(self):
        """Starter dashboard: counts are enrollments by Day 0 date, for the user's organisation unit."""
        periods = {"thisYear": True, "last5Years": True}

        def viz(name, vtype, pis, layout):
            vid = uid("viz", name)
            cols, rows, flt = layout
            self.meta["visualizations"].append(dict(
                id=vid, name="%s %s" % (PREFIX, name), type=vtype,
                dataDimensionItems=[dict(dataDimensionItemType="PROGRAM_INDICATOR", programIndicator=ref(self.pi[n])) for n in pis],
                columnDimensions=cols, rowDimensions=rows, filterDimensions=flt,
                relativePeriods=periods, rawPeriods=["THIS_YEAR", "LAST_5_YEARS"],
                userOrganisationUnit=True, organisationUnits=[],
                hideEmptyRowItems="NONE", showData=True, regressionType="NONE", aggregationType="DEFAULT",
                completedOnly=False, skipRounding=False, digitGroupSeparator="SPACE", displayDensity="NORMAL",
                fontSize="NORMAL", sharing={"public": "rw------"}))
            return vid
        single = ([["dx"]], [], ["pe", "ou"])
        single = (["dx"], [], ["pe", "ou"])
        groups = ["ICCC %s %s" % (g, n) for g, n in ICCC_GROUPS.items()]
        items = [
            (viz("Patients registered (this year and last 5 years)", "SINGLE_VALUE", ["Patients registered"], single), 0, 0, 14, 12),
            (viz("Confirmed cancer diagnoses (this year and last 5 years)", "SINGLE_VALUE", ["Confirmed cancer diagnosis"], single), 14, 0, 15, 12),
            (viz("Deaths recorded at follow-up (this year and last 5 years)", "SINGLE_VALUE", ["Last known vital status - dead"], single), 29, 0, 14, 12),
            (viz("Treatment abandonment at follow-up (this year and last 5 years)", "SINGLE_VALUE", ["Treatment abandonment at follow-up"], single), 43, 0, 15, 12),
            (viz("Cases by ICCC-3 main group", "COLUMN", groups, (["ou"], ["dx"], ["pe"])), 0, 12, 58, 26),
            (viz("Patients registered by year", "COLUMN", ["Patients registered", "Confirmed cancer diagnosis"], (["dx"], ["pe"], ["ou"])), 0, 38, 29, 22),
            (viz("Last known vital status", "PIE", ["Last known vital status - alive", "Last known vital status - dead", "Not seen since last follow-up"],
                 (["dx"], [], ["pe", "ou"])), 29, 38, 29, 22),
            (viz("Registry summary table by year", "PIVOT_TABLE",
                 ["Patients registered", "Confirmed cancer diagnosis", "Not confirmed (non-cancer diagnosis)",
                  "Curative treatment given entirely at site", "Upfront abandonment / refusal of curative treatment",
                  "Treatment abandonment at follow-up", "Last known vital status - alive", "Last known vital status - dead",
                  "Not seen since last follow-up", "HIV positive"], (["pe"], ["dx"], ["ou"])), 0, 60, 58, 30),
        ]
        self.meta["dashboards"].append(dict(
            id=uid("dashboard"), name="SJCARES Registry overview",
            description="Starter dashboard. Counts are patients by Day 0 (enrollment) date for your organisation unit. "
                        "Numbers update after the analytics tables are refreshed.",
            dashboardItems=[dict(id=uid("dashitem", v), type="VISUALIZATION", visualization=ref(v), x=x, y=y, width=w, height=h,
                                 shape="NORMAL") for v, x, y, w, h in items],
            sharing={"public": "rw------"}))

    def run(self, outdir):
        self.prepare()
        self.build_fields()
        self.extra_elements()
        self.init_pairs()
        self.build_rules()
        self.build_morph_filter()
        self.build_laterality_filter()
        self.build_program()
        self.build_indicators()
        self.build_dashboard()
        self.meta["programRuleVariables"] = list(self.prv.values())
        os.makedirs(outdir, exist_ok=True)
        with open(os.path.join(outdir, "sjcares_registry_metadata.json"), "w", encoding="utf-8") as fh:
            json.dump(self.meta, fh, ensure_ascii=False, indent=1)
        with open(os.path.join(outdir, "variable_mapping.csv"), "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(["REDCap variable", "REDCap form", "REDCap type", "DHIS2 object", "DHIS2 UID", "DHIS2 code", "Label",
                        "Value type", "Where / notes"])
            w.writerows(self.mapping)
        with open(os.path.join(outdir, "program_rules.csv"), "w", newline="", encoding="utf-8-sig") as fh:
            w = csv.writer(fh)
            w.writerow(["Rule", "Applies to", "Action type(s)", "Number of actions", "DHIS2 condition", "Source logic"])
            w.writerows(self.rules)
        lines = ["%-28s %d" % (k, len(v)) for k, v in self.meta.items()]
        lines.append("staging/other conditions expressed on ICD-O codes instead of ICCC code: %d" % self.fallbacks)
        lines.append("longest rule condition (chars): %d" % max(len(r["condition"]) for r in self.meta["programRules"]))
        lines += self.report
        with open(os.path.join(outdir, "build_report.txt"), "w") as fh:
            fh.write("\n".join(lines) + "\n")
        print("\n".join(lines))
        return self


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    Build(sys.argv[1]).run(sys.argv[2])
