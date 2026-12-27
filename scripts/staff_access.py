#!/usr/bin/env python3
"""
Personal codes for the staff app.

  python scripts/staff_access.py list
  python scripts/staff_access.py add <id>      # first code for someone in rota_config.json
  python scripts/staff_access.py reset <id>    # lost code: new one, the old one stops working
  python scripts/staff_access.py revoke <id>   # someone has left: their code stops working
  python scripts/staff_access.py phones <file> # WhatsApp numbers, {"id": "07..."}, readable by managers only
  python scripts/staff_access.py checks <file> # who has the HACCP checks: {"url", "secret", "mode", "ids": [...]}, and if wanted "from": {id: date}, "view": [ids]
  python scripts/staff_access.py stock <file>  # who has the stock page: the same file, with "stock": {"mode", "ids": [...]}

The code is printed once and never stored, so write it down. Then commit staff_access.json to main and
run the "Update rota" workflow: the change takes effect when that finishes.
"""
import json, os, sys
import seal

CONFIG = os.path.join(seal.ROOT, "scripts", "rota_config.json")


def main(argv):
    if not argv or argv[0] not in ("list", "add", "reset", "revoke", "phones", "checks", "stock") or (argv[0] != "list" and len(argv) != 2):
        print(__doc__)
        return 2
    acc = seal.load_access()
    people = json.load(open(CONFIG, encoding="utf-8"))["people"]
    ids = [p["id"] for p in people]
    if argv[0] == "list":
        for i in ids:
            print(f"{i:10} {'has a code' if i in acc['people'] else 'NO CODE'}")
        return 0
    cmd, pid = argv
    if cmd == "phones":      # pid is the file; keep that file out of this public repo
        nums = json.load(open(pid, encoding="utf-8"))
        unknown = [i for i in nums if i not in ids]
        if unknown:
            print("Not in rota_config.json:", ", ".join(unknown))
            return 1
        seal.seal_phones(acc, nums, [p["id"] for p in people if p.get("mgr") and p["id"] in acc["people"]])
        seal.save_access(acc)
        print(f"{len(nums)} numbers locked for managers.")
        return 0
    if cmd == "checks":      # pid is the file; it holds the secret, so keep it out of this public repo
        link = json.load(open(pid, encoding="utf-8"))
        names = {p["id"]: p["n"] for p in people if p["id"] in link["ids"] and p["id"] in acc["people"]}
        if set(names) != set(link["ids"]):
            print("No code yet, or not in rota_config.json:", ", ".join(sorted(set(link["ids"]) - set(names))))
            return 1
        seal.seal_checks(acc, link, names)
        seal.save_access(acc)
        print(f"Checks are on for {len(names)}, mode {link['mode']}{'' if link.get('url') else ', practice only (no link)'}.")
        return 0
    if cmd == "stock":
        link = json.load(open(pid, encoding="utf-8"))
        want = link["stock"]["ids"]
        names = {p["id"]: p["n"] for p in people if p["id"] in want and p["id"] in acc["people"]}
        if set(names) != set(want):
            print("No code yet, or not in rota_config.json:", ", ".join(sorted(set(want) - set(names))))
            return 1
        seal.seal_stock(acc, link, names)
        seal.save_access(acc)
        print(f"Stock is on for {len(names)}, mode {link['stock']['mode']}.")
        return 0
    has = pid in acc["people"]
    if cmd == "revoke":
        if not has:
            print(f"{pid} has no code.")
            return 1
        del acc["people"][pid]
        acc.get("checks", {}).pop(pid, None)
        acc.get("stock", {}).pop(pid, None)
        print(f"{pid}'s code is cancelled.")
    else:
        if pid not in ids:
            print(f"'{pid}' is not in rota_config.json. Ids: {', '.join(ids)}")
            return 1
        if (cmd == "add") == has:
            print(f"{pid} already has a code, use reset." if has else f"{pid} has no code yet, use add.")
            return 1
        print(f"{pid}: {seal.issue(acc, pid)}")
    seal.save_access(acc)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
