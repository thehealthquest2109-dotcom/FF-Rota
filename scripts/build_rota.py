#!/usr/bin/env python3
"""
Rebuilds the locked rota (rota.json) from the two Google Sheets
(FOH Rota 2026 and Classes Rota 2026).

  python scripts/build_rota.py                  # fetch from Google, update rota.json
  python scripts/build_rota.py --check          # fetch + report, change nothing
  python scripts/build_rota.py --offline f.json # use saved sheet data (testing)

Needs GOOGLE_SERVICE_ACCOUNT_JSON in the environment (the whole key file contents)
unless --offline is used. The rota is locked before it is saved (see seal.py). If nothing has
changed since the last update, the file is left alone. This project and its run logs are public, so nothing printed
here may name a member of staff. Exits 0 on success and non-zero (with a plain-English message) if the sheets look wrong.
"""
import argparse, datetime as dt, hashlib, hmac, json, os, re, sys

import seal

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
INDEX = os.path.join(ROOT, "index.html")
CONFIG = os.path.join(ROOT, "scripts", "rota_config.json")

MONTHS = ["january", "february", "march", "april", "may", "june", "july",
          "august", "september", "october", "november", "december"]
TIME = r"(\d{1,2}):(\d{2})"
RANGE = re.compile(TIME + r"\s*-\s*" + TIME)


class RotaError(Exception):
    pass


def hhmm(h, m):
    return f"{int(h):02d}:{int(m):02d}"


def parse_wc(text):
    m = re.search(r"Week commencing\s+(\d{1,2})/(\d{1,2})/(\d{4})", text)
    if not m:
        raise RotaError(f"Cannot read the date in '{text}'. Expected 'Week commencing dd/mm/yyyy'.")
    d = dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    return d - dt.timedelta(days=d.weekday())  # the Monday of that week


def day_columns(header, monday, where):
    """Map column index -> date for a header row, checking the day numbers agree."""
    cols = {}
    for j in range(1, 8):
        cell = header[j].strip() if j < len(header) else ""
        m = re.match(r"[A-Za-z]{3}\w*\s+(\d{1,2})", cell)
        if not m:
            continue
        d = monday + dt.timedelta(days=j - 1)
        if d.day != int(m.group(1)):
            raise RotaError(f"{where}: column header '{cell}' does not match the week commencing "
                            f"{(monday).strftime('%d/%m/%Y')} (expected day {d.day}). The sheet layout may have changed.")
        cols[j] = d
    return cols


# ---------------------------------------------------------------- FOH

def parse_foh_cell(cell):
    """-> (list of (a, b, type), lock_up_bool)"""
    c = cell.strip()
    if not c or c.upper() in ("X", "N.A.", "N/A"):
        return [], False
    run = bool(re.search(r"run\s*club", c, re.I))
    found = list(RANGE.finditer(c))
    # "8:30-9:30 Run Club 13:00-16:00": only the time right before the words is run club, the rest is the desk
    named = [bool(re.match(r"\s*run\s*club", c[m.end():], re.I)) for m in found]
    spans = [(hhmm(*m.group(1, 2)), hhmm(*m.group(3, 4)), "r" if run and (n or not any(named)) else "f")
             for m, n in zip(found, named)]
    lock = bool(re.search(r"\bclose\b", c, re.I))
    return spans, lock


def parse_foh(tabs, cfg):
    by_sheet = {p["sheet"]: p for p in cfg["people"] if p.get("sheet")}
    ignore = set(cfg["ignore"])
    shifts = {}
    unknown = []    # (date, tab, row) for people missing from the config
    close_tmp = []  # (date, person_id) lock-ups resolved later (needs holiday hours)
    for tab, rows in tabs:
        monday = cols = None
        for row_no, r in enumerate(rows, 1):
            first = r[0].strip() if r else ""
            if first.startswith("Week commencing"):
                monday, cols = parse_wc(first), None
            elif first == "Name":
                if monday is None:
                    raise RotaError(f"FOH tab '{tab}': a 'Name' header appears before any 'Week commencing' line.")
                cols = day_columns(r, monday, f"FOH tab '{tab}'")
            elif first.startswith("Total"):
                cols = None
            elif cols and first and first not in ignore and short(first) not in ignore:
                p = by_sheet.get(first) or by_sheet.get(short(first))
                for j, d in cols.items():
                    cell = r[j] if j < len(r) else ""
                    spans, lock = parse_foh_cell(cell)
                    if not spans and not lock:
                        continue
                    if p is None:
                        unknown.append((d, tab, row_no))
                        continue
                    for a, b, t in spans:
                        shifts.setdefault(d, []).append({"t": t, "a": a, "b": b, "id": p["id"]})
                    if lock:
                        close_tmp.append((d, p["id"]))
    return shifts, close_tmp, unknown


# ---------------------------------------------------------------- classes

def parse_classes(tabs):
    out = {}  # (date, dept) -> list ; later tabs replace earlier ones for a date they actually fill
    for tab, dept, rows in tabs:
        found = {}
        monday = cols = None
        in_slots = False
        for r in rows:
            first = r[0].strip() if r else ""
            if first.startswith("Week commencing"):
                monday, cols, in_slots = parse_wc(first), None, False
            elif first == "Time":
                if monday is None:
                    raise RotaError(f"Classes tab '{tab}': a 'Time' header appears before any 'Week commencing' line.")
                cols, in_slots = day_columns(r, monday, f"Classes tab '{tab}'"), True
                # headers like 'Mon 30th (in Nov tab)' still parse; a bare 'Mon' (no number) is skipped
                if not cols:  # fall back to plain Mon..Sun order
                    cols = {j: monday + dt.timedelta(days=j - 1) for j in range(1, 8)}
            elif in_slots and RANGE.fullmatch(first.replace(" ", "")):
                a1, a2, b1, b2 = RANGE.fullmatch(first.replace(" ", "")).groups()
                a, b = hhmm(a1, a2), hhmm(b1, b2)
                for j, d in cols.items():
                    cell = r[j] if j < len(r) else ""
                    for part in cell.split("|"):
                        part = part.strip()
                        if not part:
                            continue
                        name, by = (part.rsplit(" - ", 1) + [""])[:2] if " - " in part else (part, "")
                        found.setdefault(d, []).append(
                            {"d": dept, "a": a, "b": b, "n": name.strip().upper(), "by": by.strip()})
            else:
                in_slots = False if first.startswith("Total") or not first else in_slots
        for d, items in found.items():
            out[(d, dept)] = items
    classes = {}
    for (d, _), items in out.items():
        classes.setdefault(d, []).extend(items)
    return classes


# ---------------------------------------------------------------- assemble

def read_index():
    return open(INDEX, encoding="utf-8").read()


def holidays(html):
    m = re.search(r"HOL=(\{.*?\})\s*[,;\n]", html)
    if not m:
        raise RotaError("Could not find the holiday opening hours (HOL=...) in index.html.")
    return json.loads(m.group(1).replace("'", '"'))


def build(foh_tabs, class_tabs, cfg, html, today):
    shifts, locks, unknown = parse_foh(foh_tabs, cfg)
    window_start = today.replace(day=1)
    for d, tab, row_no in unknown:
        if d >= window_start:
            raise RotaError(
                f"FOH tab '{tab}' row {row_no}: someone has a shift on {d:%a %d %b} but is not in "
                f"scripts/rota_config.json. Add them to 'people' (to show them in the app) or to "
                f"'ignore' (to leave them off).")
    hol = holidays(html)
    for d, pid in locks:
        h = hol.get(d.isoformat(), "none")
        if h is None:
            continue  # gym shut that day
        close = h[1] if h != "none" else cfg["normal_close"][str(d.weekday())]
        shifts.setdefault(d, []).append({"t": "k", "a": close, "b": close, "id": pid})

    if not shifts:
        raise RotaError("No shifts were found in the FOH rota. Refusing to publish an empty rota.")

    start = max(today.replace(day=1), min(shifts))
    # Run club is put in months ahead, so on its own it does not mean that a week is ready to show.
    end = max((d for d, v in shifts.items() if any(x["t"] != "r" for x in v)), default=max(shifts))
    # The team see this month, and next month from the 15th. Later months stay in the sheets until their turn.
    end = min(end, month_end(today.replace(day=1) + dt.timedelta(days=32 if today.day >= 15 else 0)))
    classes = {d: v for d, v in parse_classes(class_tabs).items()
               if start - dt.timedelta(days=1) <= d <= end}

    def norm_shift(s):
        return {"t": s["t"], "a": s["a"], "b": s["b"], "id": s["id"]}

    out_shifts = {}
    for d in sorted(shifts):
        if not (start <= d <= end):
            continue
        seen, items = set(), []
        for s in sorted(shifts[d], key=lambda s: (s["a"], s["b"], s["id"], s["t"])):
            key = (s["t"], s["a"], s["b"], s["id"])
            if key not in seen:
                seen.add(key)
                items.append(norm_shift(s))
        if items:
            out_shifts[d.isoformat()] = items
    out_classes = {}
    for d in sorted(classes):
        seen, items = set(), []
        for c in sorted(classes[d], key=lambda c: (c["a"], c["d"], c["n"], c["by"])):
            key = (c["d"], c["a"], c["b"], c["n"], c["by"])
            if key not in seen:
                seen.add(key)
                items.append(c)
        out_classes[d.isoformat()] = items

    return {
        "people": [dict({"id": p["id"], "n": p["n"], "role": p["role"]}, **({"mgr": 1} if p.get("mgr") else {}), **({"view": p["view"]} if p.get("view") else {}), **({"at": p["at"]} if p.get("at") else {})) for p in cfg["people"]],
        "shifts": out_shifts,
        "classes": out_classes,
        "from": start.isoformat(),
        "to": end.isoformat(),
    }


# ---------------------------------------------------------------- Google

def month_end(d):
    return (d.replace(day=1) + dt.timedelta(days=32)).replace(day=1) - dt.timedelta(days=1)


def tab_month(title):
    """'December 26' / 'Dec Studio 26' -> (2026, 12); None if it is not a month tab."""
    m = re.match(r"^([A-Za-z]+)\b.*?(\d{2})$", title.strip())
    if not m:
        return None
    for i, name in enumerate(MONTHS, 1):
        if name.startswith(m.group(1).lower()[:3]):
            return 2000 + int(m.group(2)), i
    return None


def recent_enough(title, today):
    """True for this month's tab, last month's (needed for the first-day class lead-in) and later ones."""
    ym = tab_month(title)
    if ym is None:
        return False
    prev = (today.year, today.month - 1) if today.month > 1 else (today.year - 1, 12)
    return ym >= prev


def fetch(cfg, today):
    import google.auth.transport.requests as gtr
    from google.oauth2 import service_account
    raw = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
    if not raw:
        raise RotaError("GOOGLE_SERVICE_ACCOUNT_JSON is not set (see scripts/README.md).")
    creds = service_account.Credentials.from_service_account_info(
        json.loads(raw), scopes=["https://www.googleapis.com/auth/spreadsheets.readonly"])
    sess = gtr.AuthorizedSession(creds)
    base = "https://sheets.googleapis.com/v4/spreadsheets/"

    def get(url, params):
        r = sess.get(url, params=params, timeout=60)
        if r.status_code == 403 or r.status_code == 404:
            raise RotaError(f"Google refused access ({r.status_code}). Share both sheets with the service account "
                            f"email ({creds.service_account_email}) as Viewer.")
        r.raise_for_status()
        return r.json()

    def tabs_of(sheet_id, wanted):
        meta = get(base + sheet_id, {"fields": "sheets.properties.title"})
        chosen = [t for t in (s["properties"]["title"] for s in meta["sheets"]) if wanted(t)]
        if not chosen:
            return []
        # every wanted tab in ONE request
        params = [("ranges", f"'{t}'!A1:O400") for t in chosen] + [("valueRenderOption", "FORMATTED_VALUE")]
        got = get(base + sheet_id + "/values:batchGet", params)["valueRanges"]
        return [(t, v.get("values", [])) for t, v in zip(chosen, got)]

    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(2) as ex:
        f = ex.submit(tabs_of, cfg["foh_sheet_id"], lambda t: is_foh_tab(t) and tab_month(t) >= (today.year, today.month))
        c = ex.submit(tabs_of, cfg["classes_sheet_id"], lambda t: bool(CLASS_TAB.match(t)) and recent_enough(t, today))
        return f.result(), c.result()


FOH_TAB = re.compile(r"^([A-Za-z]+) (\d{2})$")
CLASS_TAB = re.compile(r"^([A-Za-z]+) (Studio|Pilates) (\d{2})$")


def is_foh_tab(t):
    m = FOH_TAB.match(t)
    return bool(m and m.group(1).lower() in MONTHS)


def short(name):
    """'Jo Bloggs' -> 'Jo B', so that full names never have to be written in this public project."""
    return re.sub(r"^(\S+ [A-Za-z])[A-Za-z'’-]{2,}$", r"\1", name)


def fingerprint(data, acc):
    """Shows whether anything changed without giving anything away: keyed with the Google key, which is secret."""
    key = os.environ.get("GOOGLE_SERVICE_ACCOUNT_JSON")
    if not key:
        return None
    text = json.dumps([seal.FORMAT, data, acc], sort_keys=True, ensure_ascii=False)
    return hmac.new(hashlib.sha256(key.encode()).digest(), text.encode(), "sha256").hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--force", action="store_true", help="publish even if nothing changed")
    ap.add_argument("--offline")
    ap.add_argument("--today")
    a = ap.parse_args()
    cfg = json.load(open(CONFIG, encoding="utf-8"))
    today = dt.date.fromisoformat(a.today) if a.today else dt.date.today()

    if a.offline:
        saved = json.load(open(a.offline, encoding="utf-8"))
        foh = [(t, r) for t, r in saved["foh"].items()]
        classes = [(t, r) for t, r in saved["classes"].items()]
    else:
        foh, classes = fetch(cfg, today)
    class_tabs = []
    for t, rows in classes:
        m = CLASS_TAB.match(t)
        class_tabs.append((t, "studio" if m.group(2) == "Studio" else "pilates", rows))

    html = read_index()
    new = build(foh, class_tabs, cfg, html, today)

    n_sh = sum(len(v) for v in new["shifts"].values())
    n_cl = sum(len(v) for v in new["classes"].values())
    print(f"Rota read: {n_sh} shifts and {n_cl} classes, {new['from']} to {new['to']}.")
    if a.check:
        return 0
    acc = seal.load_access()
    for p in new["people"]:
        if p["id"] not in acc["people"]:
            print("::warning::Someone in the app has no personal code, so cannot open it (scripts/staff_access.py list).")
    mark = fingerprint(new, acc)
    if mark and not a.force and os.path.exists(seal.ROTA) and json.load(open(seal.ROTA, encoding="utf-8")).get("mark") == mark:
        print("Nothing has changed since the last update.")
        return 0
    new["updated"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        locked = {**seal.seal(new, acc), **({"mark": mark} if mark else {})}
    except ValueError as e:
        raise RotaError(str(e))
    open(seal.ROTA, "w", encoding="utf-8").write(seal.dumps(locked) + "\n")
    print("rota.json updated.")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except RotaError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(2)
