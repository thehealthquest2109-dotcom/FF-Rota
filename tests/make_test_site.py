"""Copies the app to a folder with made-up shifts and throwaway codes, for browser_suite.py.
Usage: python3 tests/make_test_site.py /tmp/ff-test"""
import base64, datetime as dt, json, os, shutil, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import seal

out = sys.argv[1]
shutil.copytree(ROOT, out, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".git", "__pycache__"))
cfg = json.load(open(os.path.join(ROOT, "scripts", "rota_config.json"), encoding="utf-8"))
people = [dict({"id": p["id"], "n": p["n"], "role": p["role"]}, **({"mgr": 1} if p.get("mgr") else {}), **({"view": p["view"]} if p.get("view") else {}), **({"at": p["at"]} if p.get("at") else {})) for p in cfg["people"]]
desk = [p["id"] for p in people if p["id"] not in ("jemima", "peter") and "view" not in p]
shifts, classes, d, n = {}, {}, dt.date(2026, 12, 1), 0
while d <= dt.date(2027, 1, 31):
    k, end = d.isoformat(), "22:00" if d.weekday() < 4 else "20:00"
    who = [desk[(n + i) % len(desk)] for i in range(4)]
    if k != "2026-12-25":
        shifts[k] = [{"t": "f", "a": a, "b": b, "id": w} for a, b, w in
                     (("07:15" if d.weekday() > 4 else "05:15", "09:00", who[0]), ("09:00", "14:30", who[1]), ("14:30", "19:00", who[2]), ("19:00", end, who[3]))]
        shifts[k].append({"t": "f", "a": "17:45", "b": "19:15", "id": "tom"})
        shifts[k].append({"t": "k", "a": end, "b": end, "id": "peter"})
        if d.weekday() == 5:
            shifts[k].append({"t": "r", "a": "08:30", "b": "09:30", "id": "jemima"})
    classes[k] = [] if k == "2026-12-25" else [{"d": "studio", "a": "07:00", "b": "07:45", "n": "PUMP", "by": "Peter"}, {"d": "studio", "a": "11:00", "b": "11:45", "n": "BUMS & TUMS", "by": "Caitlin" if d.weekday() % 2 else "Tommy"}, {"d": "pilates", "a": "09:00", "b": "09:45", "n": "REFORMER INT/ADV", "by": "Teacher"}]
    d += dt.timedelta(1); n += 1
rota = {"people": people, "shifts": shifts, "classes": classes, "from": "2026-12-01", "to": "2027-01-31", "updated": "2026-12-21T09:00:00Z"}
acc = {"salt": base64.b64encode(os.urandom(16)).decode(), "iter": seal.ITER, "people": {}}
codes = {p["id"]: seal.issue(acc, p["id"]) for p in people}
seal.seal_phones(acc, {p["id"]: f"07700 900{i:03}" for i, p in enumerate(people) if p["id"] != "lauren"}, ["peter", "aaron"])   # Ofcom's fictional numbers
seal.seal_checks(acc, {"mode": "test"}, {"peter": "Peter"})   # practice only, as at launch
write = lambda name, s: open(os.path.join(out, name), "w", encoding="utf-8").write(s)
sealed = seal.dumps(seal.seal(rota, acc))
assert all(seal.open_sealed(sealed, c) == (i, rota) for i, c in codes.items())
write("rota.json", sealed)
write("test_codes.json", json.dumps({"codes": codes, "keys": {i: seal.b64(seal.code_key(c, acc)) for i, c in codes.items()}, "rota": rota}))
assert json.loads(sealed)["v"] == seal.FORMAT and not any(f'"{p["n"]}"' in sealed for p in people)   # quoted: a short name can turn up by chance in locked text
names = {p["id"]: p["n"] for p in people if p["id"] in ("peter", "tom", "tommy")}
for mode in ("test", "live"):   # checks_suite.py sends these to haccp_server.js, never to Google
    seal.seal_checks(acc, {"mode": mode, "secret": "test-secret", "url": "https://script.google.com/macros/s/abc-123/exec"}, names)
    write(f"checks_{mode}.json", seal.dumps(seal.seal(rota, acc)))
seal.seal_checks(acc, {"mode": "test"}, {"peter": "Peter"})
seal.seal_checks(acc, {"mode": "live", "secret": "test-secret", "url": "https://script.google.com/macros/s/abc-123/exec", "from": {i: "2027-01-01" for i in ("aaron", "amber", "anya", "lauren", "dylan", "charlie")}, "view": ["aaron"]},
                 {i: next(p["n"] for p in people if p["id"] == i) for i in ("peter", "tom", "aaron", "amber", "anya", "lauren", "dylan", "charlie")})
write("checks_later.json", seal.dumps(seal.seal(rota, acc)))
seal.seal_checks(acc, {"mode": "test"}, {"peter": "Peter"})
write("pass.json", json.dumps({"good": seal.pass_for("test-secret", "tom", "Tom", "test")}))
for mode in ("test", "live"):   # stock_suite.py
    seal.seal_stock(acc, {"secret": "test-secret", "url": "https://script.google.com/macros/s/abc-123/exec", "stock": {"mode": mode}}, {"peter": "Peter", "tom": "Tom", "aaron": "Aaron"})
    write(f"stock_{mode}.json", seal.dumps(seal.seal(rota, acc)))
acc.pop("stock")
import copy
changed = copy.deepcopy(rota); own = next(s for k in sorted(changed["shifts"]) if "2026-12-22" <= k <= "2026-12-30" for s in changed["shifts"][k] if s["id"] == "dylan"); own["b"] = "23:00" if own["a"] >= "11:00" else own["b"]; own["a"] = "11:00"
write("changed.json", seal.dumps(seal.seal(changed, acc)))
del acc["people"]["dylan"]
write("revoked.json", seal.dumps(seal.seal(rota, acc)))
print("Test site ready in", out)
