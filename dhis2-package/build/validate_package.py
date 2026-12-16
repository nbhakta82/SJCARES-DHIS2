#!/usr/bin/env python3
"""
Offline checks for the SJCARES DHIS2 package (no DHIS2 server needed).

  1. Structural checks on the metadata JSON (references, uniqueness, length limits,
     rule variables defined, balanced expressions).
  2. Logic equivalence: for every field with REDCap branching logic, the generated DHIS2
     "hide unless" condition is evaluated side by side with the original REDCap logic on
     thousands of simulated records. Also checks the ICCC-3 assignment rules against the
     REDCap @CALCTEXT formula.

Usage: python3 validate_package.py <redcap_data_dictionary.csv> <package_dir>
"""
import sys, os, json, re, random, collections

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import generate_metadata as G

src, pkg = sys.argv[1], sys.argv[2]
meta = json.load(open(os.path.join(pkg, "sjcares_registry_metadata.json"), encoding="utf-8"))
problems = []


def bad(msg):
    problems.append(msg)


# ------------------------------------------------------------------ 1. structure
ids = {}
for typ, objs in meta.items():
    for o in objs:
        if o["id"] in ids:
            bad("duplicate id %s (%s / %s)" % (o["id"], typ, ids[o["id"]]))
        ids[o["id"]] = typ
        if not re.match(r"^[A-Za-z][A-Za-z0-9]{10}$", o["id"]):
            bad("invalid uid %s" % o["id"])
for typ in ("programs", "programStages"):
    for o in meta[typ]:
        for k in ("programTrackedEntityAttributes", "programStageDataElements"):
            for sub in o.get(k, []):
                ids[sub["id"]] = k


def walk(o, path):
    if isinstance(o, dict):
        if set(o) == {"id"} and o["id"] not in ids:
            bad("dangling reference %s at %s" % (o["id"], path))
        for k, v in o.items():
            walk(v, path + "/" + k)
    elif isinstance(o, list):
        for v in o:
            walk(v, path)


for typ, objs in meta.items():
    for o in objs:
        walk(o, typ + ":" + o.get("name", o["id"]))
LIMITS = {"name": 230, "shortName": 50, "code": 50, "formName": 230}
for typ, objs in meta.items():
    for key in ("name", "shortName", "code"):
        seen = collections.Counter()
        for o in objs:
            if key in o:
                scope = o.get("optionSet", {}).get("id", "") if typ == "options" else ""
                scope += o.get("programStage", {}).get("id", "") if typ == "programStageSections" else ""
                seen[(scope, o[key].lower())] += 1
                if len(o[key]) > (230 if typ == "options" else LIMITS[key]):
                    bad("%s %s too long: %s" % (typ, key, o[key][:60]))
        for (scope, v), n in seen.items():
            if n > 1:
                bad("duplicate %s in %s: %s" % (key, typ, v))
    for o in objs:
        if "formName" in o and len(o["formName"]) > 230:
            bad("%s formName too long: %s" % (typ, o["formName"][:60]))
prv = {v["name"]: v for v in meta["programRuleVariables"]}
actions = {a["id"]: a for a in meta["programRuleActions"]}
stage_des = {s["id"]: {p["dataElement"]["id"] for p in s["programStageDataElements"]} for s in meta["programStages"]}
for r in meta["programRules"]:
    texts = [r["condition"]] + [actions[a["id"]].get("data") or "" for a in r["programRuleActions"]]
    for t in texts:
        for name in re.findall(r"[#A]\{([^}]+)\}", t):
            if name not in prv:
                bad("rule %s uses undefined variable %s" % (r["name"], name))
        if t.count("(") != t.count(")"):
            bad("unbalanced parentheses in rule %s" % r["name"])
    if "programStage" in r:
        for a in r["programRuleActions"]:
            de = actions[a["id"]].get("dataElement")
            if de and de["id"] not in stage_des[r["programStage"]["id"]]:
                bad("rule %s acts on a data element that is not in its stage" % r["name"])
for s in meta["programStages"]:
    insec = [d["id"] for sec in meta["programStageSections"] if sec["programStage"]["id"] == s["id"] for d in sec["dataElements"]]
    if sorted(insec) != sorted(stage_des[s["id"]]):
        bad("stage %s: data elements and sections disagree" % s["name"])
print("structure: %d objects checked, %d problems" % (len(ids), len(problems)))

# ------------------------------------------------------------------ 2. logic equivalence
b = G.Build(src)
b.run(os.path.join(pkg, ".validate_tmp"))
rule_by_name = {r["name"]: r for r in b.meta["programRules"]}
random.seed(20261215)


def to_py(expr):
    e = re.sub(r"d2:hasValue\(([#A]\{[^}]+\})\)", r"hv(\1)", expr)
    e = re.sub(r"[#A]\{([^}]+)\}", r'v("\1")', e)
    e = e.replace("&&", " and ").replace("||", " or ")
    e = re.sub(r"!(?!=)", " not ", e)
    e = re.sub(r"\btrue\b", "True", e)
    e = re.sub(r"\bfalse\b", "False", e)
    return compile(e.strip(), "<rule>", "eval")


def rc_eval(n, rec):
    k = n[0]
    if k == "or":
        return any(rc_eval(c, rec) for c in n[1])
    if k == "and":
        return all(rc_eval(c, rec) for c in n[1])
    if k == "cmp":
        a, c = (n[2], n[3]) if n[2][0] == "var" else (n[3], n[2])
        val = rec.get((a[1], a[2]), "")
        cmpf = G.str_compare if a[1] in ("diagmorp", "diagtop") else G.rc_compare
        return cmpf(val, n[1], c[1])
    raise ValueError(k)


def iccc_of(m, t):
    i = b.morph.index(m)
    for code, cl in b.classes.items():
        if cl[t] >> i & 1:
            return code
    return ""


def prv_value(name, rec):
    base = re.sub(r"^(dx|stg|tx|fu|prev)_", "", name) if name not in b.F and name.split("___")[0] not in b.F else name
    if base == "diagiecc":
        m, t = rec.get(("diagmorp", None), ""), rec.get(("diagtop", None), "")
        return iccc_of(m, t) if m else ""
    if "___" in base:
        fld, opt = base.split("___")
        code = next(c for c, _ in b.F[fld]["choices"] if c.lower() == opt)
        return rec.get((fld, code), "0") == "1"
    f = b.F[base]
    val = rec.get((base, None), "")
    if f["kind"] == "single":
        return val != ""
    return val


def random_record(node):
    rec = {}

    def visit(n):
        if n[0] in ("or", "and"):
            for c in n[1]:
                visit(c)
        elif n[0] == "cmp":
            a, c = (n[2], n[3]) if n[2][0] == "var" else (n[3], n[2])
            key = (a[1], a[2])
            if key in rec:
                return
            f = b.F[a[1]]
            if a[2] is not None:
                rec[key] = random.choice(["0", "1", ""])
            elif f["choices"]:
                rec[key] = random.choice([c0 for c0, _ in f["choices"]] + ([""] if a[1] != "diagmorp" else []))
            else:
                rec[key] = random.choice(["", "x"])
            if random.random() < 0.5 and c[1] != "" and a[2] is None and (not f["choices"] or c[1] in [x for x, _ in f["choices"]]):
                rec[key] = c[1]     # bias towards the values the logic mentions
    visit(node)
    return rec


tested = mismatches = 0
for f in b.F.values():
    ctx = f["stage"]
    bl = b.BL_OVERRIDE.get(f["name"], f["bl"])
    if f["name"] not in b.vis or not bl:
        continue
    node = G.Parser(bl).parse()
    code = to_py(b.vis[f["name"]])
    n = 4000 if (G.node_vars(node) & b.ICD) else 400
    for _ in range(n):
        rec = random_record(node)
        want = rc_eval(node, rec)
        got = bool(eval(code, {"v": lambda name: prv_value(name, rec),
                               "hv": lambda x: x not in ("", None, False)}))
        tested += 1
        if want != got:
            mismatches += 1
            if mismatches <= 10:
                bad("logic mismatch for %s with %r: REDCap=%s DHIS2=%s" % (f["name"], rec, want, got))
print("branching logic: %d simulated evaluations over %d fields, %d mismatches" % (tested, len(b.vis), mismatches))

# ICCC assignment: exactly one rule fires and it matches the REDCap formula order
raw = next(x for x in b.raw if x["rcname"] == "diagiecc")["annot"]
node = G.Parser(raw[raw.index("@CALCTEXT(") + 10:]).expr()
chain = []
while node[0] == "call" and node[1] == "if":
    chain.append((node[2][0], node[2][1][1]))
    node = node[2][2]
assign = []
for r in b.meta["programRules"]:
    m = re.match(r"SJC diagnosis assign ICCC (\w+)$", r["name"])
    if m:
        assign.append((m.group(1), to_py(r["condition"])))
ic_bad = 0
N = 30000
for _ in range(N):
    m_, t_ = random.choice(b.morph), random.choice(b.tops)
    rec = {("diagmorp", None): m_, ("diagtop", None): t_}
    want = "NONE"
    for i, (cond, val) in enumerate(chain):
        if rc_eval(cond, rec):
            want = "IXe" if (val == "IXc" and i > [v for _, v in chain].index("IXc")) else val
            break
    if want == "No ICCC Code":
        want = "NONE"
    env = {"v": lambda name: rec[(name, None)], "hv": lambda x: x not in ("", None, False)}
    fired = [c for c, code in assign if eval(code, env)]
    if fired != [want]:
        ic_bad += 1
        if ic_bad <= 5:
            bad("ICCC mismatch for morph %s top %r: REDCap=%s DHIS2 rules fired=%s" % (m_, t_, want, fired))
print("ICCC-3 assignment: %d morphology/topography pairs checked, %d mismatches" % (N, ic_bad))

import shutil
shutil.rmtree(os.path.join(pkg, ".validate_tmp"), ignore_errors=True)
# ---------------------------------------------------------------- morphology filter (SEER)
# Re-derive, straight from seer_site_morphology.csv, which morphologies are valid for each topography, and compare
# with what the package's SHOWOPTIONGROUP and SHOWERROR rules allow, for every topography x morphology pair.
import csv as _csv
opt_by_id = {o["id"]: o for o in meta["options"]}
des = {d["code"]: d for d in meta["dataElements"]}
TOP = [o["code"] for o in meta["options"] if o["optionSet"]["id"] == des["SJC_DIAGTOP"]["optionSet"]["id"]]
MOR = [o["code"] for o in meta["options"] if o["optionSet"]["id"] == des["SJC_DIAGMORP"]["optionSet"]["id"]]
seer_valid = {}
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "seer_site_morphology.csv"), encoding="utf-8") as fh:
    for row in _csv.DictReader(fh):
        ms = {c.replace("/", "-") for c in row["valid_morphology_codes"].split()}
        for part in row["seer_site_recode"].split(","):
            a, _, b = part.strip().partition("-")
            for i in range(int(a[1:]), int(b[1:] if b else a[1:]) + 1):
                seer_valid[i] = ms
approved = collections.defaultdict(set)      # clinician-approved additions to SEER
_add = os.path.join(os.path.dirname(os.path.abspath(__file__)), "morphology_additions.csv")
if os.path.exists(_add):
    with open(_add, encoding="utf-8") as fh:
        for row in _csv.DictReader(fh):
            if row["status"].strip().lower() == "approved":
                approved[row["topography"].strip()].add(row["morphology"].strip().replace("/", "-"))
groups = {g["id"]: {opt_by_id[o["id"]]["code"] for o in g["options"]} for g in meta.get("optionGroups", [])}
shown, checks = collections.defaultdict(list), []
for r in meta["programRules"]:
    for a in r["programRuleActions"]:
        act = actions[a["id"]]
        m = re.search(r"d2:validatePattern\(#\{diagtop\}, '\^\(([^)]*)\)\$'\)", r["condition"])
        if act.get("dataElement", {}).get("id") != des["SJC_DIAGMORP"]["id"]:
            continue
        if act["programRuleActionType"] == "SHOWOPTIONGROUP" and m:
            for t in m.group(1).split("|"):
                shown[t].append(groups[act["optionGroup"]["id"]])
        if act["programRuleActionType"] == "SHOWERROR" and m and "diagmorp" in r["condition"]:
            mm = re.search(r"!d2:validatePattern\(#\{diagmorp\}, '\^\(([^)]*)\)\$'\)", r["condition"])
            checks.append((set(m.group(1).split("|")), set(mm.group(1).split("|"))))
pairs = wrong = 0
for t in TOP:
    if len(shown[t]) != 1:
        bad("topography %s is shown %d morphology groups (expected 1)" % (t, len(shown[t])))
        continue
    for mcode in MOR:
        pairs += 1
        ok_seer = mcode in seer_valid.get(int(t), set()) or mcode in approved[t]
        ok_list = mcode in shown[t][0]
        blocked = any(t in ts and mcode not in ms for ts, ms in checks)
        if ok_list != ok_seer or blocked == ok_seer:
            wrong += 1
            if wrong <= 5:
                bad("SEER filter disagrees for topography %s, morphology %s" % (t, mcode))
print("morphology filter: %d topography x morphology pairs checked against SEER (+%d approved additions), %d mismatches"
      % (pairs, sum(len(v) for v in approved.values()), wrong))

# ---------------------------------------------------------------- laterality filter (SEER)
# Re-derive from seer_laterality_sites.csv what each topography should allow and compare with the package's rules.
LAT = [o["code"] for o in meta["options"] if o["optionSet"]["id"] == des["SJC_TUMLAT"]["optionSet"]["id"]]
lat_id = des["SJC_TUMLAT"]["id"]
want = {}
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "seer_laterality_sites.csv"), encoding="utf-8") as fh:
    for row in _csv.DictReader(fh):
        a, _, b = row["icd_o_3_codes"].partition("-")
        for i in range(int(a[1:]), int(b[1:] if b else a[1:]) + 1):
            want[i] = {"1", "2", "3", "4", "9"} | ({"5"} if row["midline_code_5_allowed"] == "yes" else set())
lat_show, lat_err, lat_assign = collections.defaultdict(list), [], set()
for r in meta["programRules"]:
    m = re.search(r"d2:validatePattern\(#\{diagtop\}, '\^\(([^)]*)\)\$'\)", r["condition"])
    for a in r["programRuleActions"]:
        act = actions[a["id"]]
        if not m or act.get("dataElement", {}).get("id") != lat_id:
            continue
        tops = set(m.group(1).split("|"))
        if act["programRuleActionType"] == "SHOWOPTIONGROUP":
            for t in tops:
                lat_show[t].append(groups[act["optionGroup"]["id"]])
        elif act["programRuleActionType"] == "SHOWERROR":
            mm = re.search(r"!d2:validatePattern\(#\{tumlat\}, '\^\(([^)]*)\)\$'\)", r["condition"])
            lat_err.append((tops, set(mm.group(1).split("|"))))
        elif act["programRuleActionType"] == "ASSIGN" and act["data"] == "'0'":
            lat_assign |= tops
lpairs = lwrong = 0
for t in TOP:
    review = t in G.LATERALITY_UNDER_REVIEW
    exp = want.get(int(t))
    for v in LAT:
        lpairs += 1
        offered = v in lat_show[t][0] if len(lat_show[t]) == 1 else (not lat_show[t])
        blocked = any(t in ts and v not in ok for ts, ok in lat_err)
        if review:
            ok = offered and not blocked and t not in lat_assign and not lat_show[t]
        elif exp is None:
            ok = t in lat_assign and not lat_show[t] and not blocked
        else:
            ok = t not in lat_assign and len(lat_show[t]) == 1 and offered == (v in exp) and blocked == (v not in exp)
        if not ok:
            lwrong += 1
            if lwrong <= 5:
                bad("laterality filter disagrees with SEER for topography %s, laterality %s" % (t, v))
print("laterality filter: %d topography x laterality pairs checked against SEER, %d mismatches" % (lpairs, lwrong))

print("\nRESULT: %s" % ("OK - no problems found" if not problems else "%d PROBLEM(S)" % len(problems)))
for p in problems[:40]:
    print(" -", p)
sys.exit(1 if problems else 0)
