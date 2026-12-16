#!/usr/bin/env python3
"""Install (or update) the SJCARES Registry in a DHIS2 server.

    python3 load_sjcares.py                          # local test server: http://localhost:8080, user admin
    python3 load_sjcares.py --demo-hospital          # also make "Demo Children's Hospital" to practise with
    python3 load_sjcares.py --server https://dhis2.myhospital.org --user myadmin --org-unit AbC123xYz45

What it does, in order:
  1. waits until the server answers;
  2. imports sjcares_registry_metadata.json: a dry run first, and the real import only if the dry run has no errors;
  3. gives the program to your hospital(s): --org-unit UID (repeat for several), and/or --demo-hospital;
     hospitals the program already had are kept, so running this again to update the registry is safe;
  4. makes Capture the page users land on after logging in (skip with --no-start-page);
  5. with --analytics, builds the analytics tables so the dashboard shows numbers (a few minutes).

Needs only Python 3 (no extra packages). The password is asked for, or read from the DHIS2_PASSWORD environment variable.
"""
import argparse, base64, getpass, json, os, sys, time, urllib.error, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
DEMO = {"id": "SJCdemoHsp1", "name": "Demo Children's Hospital", "shortName": "Demo Children's Hospital",
        "code": "DEMO_HOSP", "openingDate": "2020-01-01"}


class Api:
    def __init__(self, server, user, password):
        self.base = server.rstrip("/") + "/api"
        self.auth = "Basic " + base64.b64encode(f"{user}:{password}".encode()).decode()

    def call(self, method, path, body=None, ctype="application/json", timeout=600):
        if body is None:
            data = None
        elif isinstance(body, str):          # plain text (e.g. a system setting) is sent as is, not JSON-quoted
            data = body.encode()
        else:
            data = json.dumps(body).encode()
        headers = {"Authorization": self.auth, "Accept": "application/json"}
        if data is not None:
            headers["Content-Type"] = ctype
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                text = r.read().decode()
                status = r.status
        except urllib.error.HTTPError as e:
            text, status = e.read().decode(), e.code
        try:
            return status, json.loads(text) if text.strip() else {}
        except ValueError:
            return status, text


def wait(api, minutes):
    print(f"Waiting for {api.base[:-4]} ...", end="", flush=True)
    end = time.time() + 60 * minutes
    while time.time() < end:
        try:
            status, info = api.call("GET", "/system/info", timeout=20)
            if status == 200 and isinstance(info, dict):
                print(f" DHIS2 {info.get('version')} is up.")
                return info
            if status == 401:
                sys.exit("\nThe server refused the user name or password.")
        except (urllib.error.URLError, OSError):
            pass
        print(".", end="", flush=True)
        time.sleep(10)
    sys.exit(f"\nNo answer after {minutes} minutes. Is DHIS2 running? It takes 1 to 3 minutes to start.")


def report(resp, label):
    r = resp.get("response", resp) if isinstance(resp, dict) else {}
    errors = []
    for t in r.get("typeReports", []):
        for o in t.get("objectReports", []):
            for e in o.get("errorReports", []):
                errors.append(f"{t.get('klass', '').split('.')[-1]}: {e.get('message')}")
    print(f"  {label}: {r.get('status', '?')}  {r.get('stats', '')}")
    for e in errors[:15]:
        print("   -", e[:300])
    if len(errors) > 15:
        print(f"   ... and {len(errors) - 15} more")
    return r.get("status") in ("OK", "WARNING") and not errors


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--server", default="http://localhost:8080")
    a.add_argument("--user", default="admin")
    a.add_argument("--password", default=os.environ.get("DHIS2_PASSWORD"))
    a.add_argument("--metadata", default=str(HERE.parent / "sjcares_registry_metadata.json"))
    a.add_argument("--org-unit", action="append", default=[], metavar="UID", help="hospital organisation unit to give the program to")
    a.add_argument("--demo-hospital", action="store_true", help="create Demo Children's Hospital (for a test server)")
    a.add_argument("--no-start-page", action="store_true", help="do not make Capture the start page")
    a.add_argument("--analytics", action="store_true", help="build the analytics tables afterwards")
    a.add_argument("--wait", type=int, default=10, help="minutes to wait for the server (default 10)")
    o = a.parse_args()
    if o.password is None:
        o.password = getpass.getpass(f"Password for {o.user} (local test server: district): ") or "district"
    api = Api(o.server, o.user, o.password)
    wait(api, o.wait)

    meta = json.loads(Path(o.metadata).read_text(encoding="utf-8"))
    program = meta["programs"][0]
    ous = list(o.org_unit)
    if o.demo_hospital:
        status, resp = api.call("POST", "/metadata?importStrategy=CREATE_AND_UPDATE", {"organisationUnits": [DEMO]})
        print("Demo Children's Hospital:", "ready" if status == 200 else f"failed ({status}) {str(resp)[:300]}")
        ous.append(DEMO["id"])
    status, existing = api.call("GET", f"/programs/{program['id']}?fields=organisationUnits[id]")
    if status == 200:
        ous += [x["id"] for x in existing.get("organisationUnits", [])]
    ous = list(dict.fromkeys(ous))
    program["organisationUnits"] = [{"id": u} for u in ous]

    print(f"Importing {Path(o.metadata).name} (this takes a minute or two):")
    q = "/metadata?importStrategy=CREATE_AND_UPDATE&atomicMode=ALL&importMode="
    status, resp = api.call("POST", q + "VALIDATE", meta)
    if not report(resp, "dry run"):
        sys.exit("The dry run found problems, so nothing was changed. See the messages above.")
    status, resp = api.call("POST", q + "COMMIT", meta)
    if not report(resp, "import"):
        sys.exit("The import did not finish. See the messages above.")

    if o.demo_hospital:   # let this user enter and search patients in the demo hospital (keeps what the user had)
        status, me = api.call("GET", "/me?fields=id,organisationUnits[id],dataViewOrganisationUnits[id],teiSearchOrganisationUnits[id]")
        patch = []
        for f in ("organisationUnits", "dataViewOrganisationUnits", "teiSearchOrganisationUnits"):
            have = [x["id"] for x in me.get(f, [])]
            patch.append({"op": "add", "path": f"/{f}", "value": [{"id": u} for u in dict.fromkeys(have + [DEMO["id"]])]})
        status, _ = api.call("PATCH", f"/users/{me['id']}", patch, "application/json-patch+json")
        print(f"  {o.user} can now work in Demo Children's Hospital" if status in (200, 204) else f"  could not update the user ({status})")

    if not o.no_start_page:
        status, _ = api.call("POST", "/systemSettings/startModule", "dhis-web-capture", "text/plain")
        if status in (200, 201, 204):
            print("  Start page: Capture (users land in the registry after logging in)")
        else:   # older versions take the value as a query parameter
            status, _ = api.call("POST", "/systemSettings/startModule?value=dhis-web-capture")
            print("  Start page: Capture" if status in (200, 201, 204) else f"  could not set the start page ({status})")

    if o.analytics:
        status, resp = api.call("POST", "/resourceTables/analytics?skipEvents=false")
        print("  Analytics tables are being built in the background (Data Administration app shows progress)."
              if status in (200, 202) else f"  could not start analytics ({status})")

    if not ous:
        print("\nNote: the program is not assigned to any hospital yet. Run again with --org-unit UID, or assign it in "
              "Maintenance > Program > SJCARES Childhood Cancer Registry > Access.")
    print(f"\nDone. Open {o.server.rstrip('/')} and log in: the Capture app opens with the SJCARES Childhood Cancer Registry.")


if __name__ == "__main__":
    main()
