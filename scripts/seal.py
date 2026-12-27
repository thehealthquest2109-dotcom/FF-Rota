"""
Locks the rota so only people with a personal code can read it.

How it works
- Every person has their own key pair. The public half is in staff_access.json. The private half is
  there too, but locked with their personal code (PBKDF2 + AES-GCM). The codes themselves are never stored.
- Each update encrypts the rota with a brand new key and hands that key to each person's public key.
  So the GitHub Action needs no codes, and removing someone from staff_access.json shuts them out
  from the next update onwards.
"""
import datetime as dt
import base64, hmac, json, os, re, secrets

from cryptography.hazmat.primitives import hashes, serialization as ser
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ROTA = os.path.join(ROOT, "rota.json")
FORMAT = 2      # the app reloads itself if this is newer than the copy on the phone
ACCESS = os.path.join(ROOT, "scripts", "staff_access.json")
ALPHABET = "ABCDEFGHJKMNPQRTUVWXYZ2346789"   # no 0/O, 1/I/L or 5/S mix-ups
CODE_LEN = 10
ITER = 600_000
OAEP = padding.OAEP(mgf=padding.MGF1(hashes.SHA256()), algorithm=hashes.SHA256(), label=None)

b64 = lambda b: base64.b64encode(b).decode()
unb64 = base64.b64decode
dumps = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))


def load_access():
    if os.path.exists(ACCESS):
        return json.load(open(ACCESS, encoding="utf-8"))
    return {"salt": b64(secrets.token_bytes(16)), "iter": ITER, "people": {}}


def save_access(acc):
    with open(ACCESS, "w", encoding="utf-8") as f:
        json.dump(acc, f, indent=1)
        f.write("\n")


def code_key(code, acc):
    clean = re.sub(r"[^A-Z0-9]", "", code.upper())
    return PBKDF2HMAC(hashes.SHA256(), 32, unb64(acc["salt"]), acc["iter"]).derive(clean.encode())


def issue(acc, pid):
    """Give pid a new code (replacing any old one) and return it. Only its lock is stored."""
    raw = "".join(secrets.choice(ALPHABET) for _ in range(CODE_LEN))
    code = raw[:5] + "-" + raw[5:]
    priv = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pkcs8 = priv.private_bytes(ser.Encoding.DER, ser.PrivateFormat.PKCS8, ser.NoEncryption())
    pub = priv.public_key().public_bytes(ser.Encoding.DER, ser.PublicFormat.SubjectPublicKeyInfo)
    iv = secrets.token_bytes(12)
    acc.get("tel", {}).get("keys", {}).pop(pid, None)   # a new lock cannot open the old phone list: run 'phones' again
    acc.get("checks", {}).pop(pid, None)                # nor the old checks link: run 'checks' again
    acc.get("stock", {}).pop(pid, None)                 # nor the stock one: run 'stock' again
    acc["people"][pid] = {"pub": b64(pub), "iv": b64(iv),
                          "priv": b64(AESGCM(code_key(code, acc)).encrypt(iv, pkcs8, None))}
    return code


def seal_phones(acc, phones, managers):
    """Lock staff phone numbers so only managers' codes open them. phones: {id: number}."""
    clean = {}
    for pid, num in phones.items():
        n = re.sub(r"[\s()+-]", "", str(num))
        n = "44" + n[1:] if n.startswith("0") and not n.startswith("00") else n.removeprefix("00")
        n = "44" + n[3:] if n.startswith("440") else n
        if not re.fullmatch(r"[1-9]\d{9,14}", n) or (n.startswith("44") and not re.fullmatch(r"447\d{9}", n)):
            raise ValueError(f"The number for {pid} does not look like a mobile number.")
        clean[pid] = n
    key, iv = AESGCM.generate_key(256), secrets.token_bytes(12)
    acc["tel"] = {"iv": b64(iv), "data": b64(AESGCM(key).encrypt(iv, dumps(clean).encode(), None)),
                  "keys": {m: b64(ser.load_der_public_key(unb64(acc["people"][m]["pub"])).encrypt(key, OAEP)) for m in managers}}


def pass_for(secret, pid, name, mode):
    """The pass the checks script (haccp.gs) asks for. It proves who is saving, and to which sheet."""
    return hmac.new(secret.encode(), f"{pid}|{name}|{mode}".encode(), "sha256").hexdigest()


def seal_checks(acc, link, names):
    """Turn on the HACCP checks for some people. link: {"url", "secret", "mode"}; no url means practice only.
    mode is "test" (the test copy) or "live". names: {id: name}. Everyone else loses them.
    link may also have "from": {id: "yyyy-mm-dd"}, the day someone's checks first show, and "view": [ids], who gets an overview only: nothing to fill in, no reminders."""
    if link.get("mode") not in ("test", "live"):
        raise ValueError('mode must be "test" or "live".')
    if link.get("url") and not re.fullmatch(r"https://script\.google\.com/macros/s/[\w-]+/exec", link["url"]):
        raise ValueError("The link should look like https://script.google.com/macros/s/.../exec")
    acc["checks"] = {}
    for pid, name in names.items():
        mine = {"mode": link["mode"]}
        if link.get("url"):
            mine.update(url=link["url"], pass_=pass_for(link["secret"], pid, name, link["mode"]))
            mine["pass"] = mine.pop("pass_")
        start = link.get("from", {}).get(pid)
        if start:
            mine["from"] = dt.date.fromisoformat(start).isoformat()
        if pid in link.get("view", []):
            mine["view"] = 1
        key, iv = AESGCM.generate_key(256), secrets.token_bytes(12)
        acc["checks"][pid] = {**({"from": start} if start else {}), "k": b64(ser.load_der_public_key(unb64(acc["people"][pid]["pub"])).encrypt(key, OAEP)),
                              "iv": b64(iv), "d": b64(AESGCM(key).encrypt(iv, dumps(mine).encode(), None))}


def seal_stock(acc, link, names):
    """Who has the stock page. link: {"url", "secret", "stock": {"mode": "test" or "live"}}. names: {id: name}. Everyone else loses it."""
    if link["stock"].get("mode") not in ("test", "live"):
        raise ValueError('The stock mode must be "test" or "live".')
    mode = "stock-" + link["stock"]["mode"]
    acc["stock"] = {}
    for pid, name in names.items():
        key, iv = AESGCM.generate_key(256), secrets.token_bytes(12)
        mine = {"mode": mode, "url": link["url"], "pass": pass_for(link["secret"], pid, name, mode)}
        acc["stock"][pid] = {"k": b64(ser.load_der_public_key(unb64(acc["people"][pid]["pub"])).encrypt(key, OAEP)),
                             "iv": b64(iv), "d": b64(AESGCM(key).encrypt(iv, dumps(mine).encode(), None))}


def pack(d):
    """Short strings instead of repeated field names: the locked file cannot be compressed later, so shrink it first."""
    ids = [p["id"] for p in d["people"]]
    names = sorted({x for v in d["classes"].values() for c in v for x in (c["n"], c["by"])})
    at = {n: i for i, n in enumerate(names)}
    t = lambda s: s["a"].replace(":", "") + s["b"].replace(":", "")
    return {**{k: v for k, v in d.items() if k not in ("shifts", "classes")}, "ids": ids, "names": names,
            "s": {k: [s["t"] + t(s) + str(ids.index(s["id"])) for s in v] for k, v in d["shifts"].items()},
            "c": {k: [c["d"][0] + t(c) + f"{at[c['n']]}.{at[c['by']]}" for c in v] for k, v in d["classes"].items()}}


def unpack(d):
    t = lambda x: x[:2] + ":" + x[2:]
    return {**{k: v for k, v in d.items() if k not in ("s", "c", "ids", "names")},
            "shifts": {k: [{"t": x[0], "a": t(x[1:5]), "b": t(x[5:9]), "id": d["ids"][int(x[9:])]} for x in v] for k, v in d["s"].items()},
            "classes": {k: [{"d": "studio" if x[0] == "s" else "pilates", "a": t(x[1:5]), "b": t(x[5:9]),
                             **dict(zip(("n", "by"), (d["names"][int(i)] for i in x[9:].split("."))))} for x in v] for k, v in d["c"].items()}}


def seal(data, acc):
    """Encrypt the rota for everyone who has a code and is still in the app's people list."""
    listed = {p["id"] for p in data["people"]}
    key, iv = AESGCM.generate_key(256), secrets.token_bytes(12)
    who = []      # h: checks link. g: one that starts later, under its own name so older copies of the app ignore it
    for pid, a in acc["people"].items():
        if pid not in listed:
            continue
        pub = ser.load_der_public_key(unb64(a["pub"]))
        ck = acc.get("tel", {}).get("keys", {}).get(pid)
        ch = acc.get("checks", {}).get(pid)
        st = acc.get("stock", {}).get(pid)       # s: the stock link
        who.append({**({"c": ck} if ck else {}), **({"s": st} if st else {}), **({"g" if ch.get("from") else "h": {k: ch[k] for k in ("k", "iv", "d")}} if ch else {}), "iv": a["iv"], "p": a["priv"], "k": b64(pub.encrypt(dumps({"id": pid, "k": b64(key)}).encode(), OAEP))})
    if not who:
        raise ValueError("Nobody has a code, so nobody could open the app. Run scripts/staff_access.py add <id>.")
    tel = acc.get("tel")
    secrets.SystemRandom().shuffle(who)      # the page does not say whose lock is whose
    return {"v": FORMAT, "salt": acc["salt"], "iter": acc["iter"], "who": who, "iv": b64(iv),
            **({"tel": {"iv": tel["iv"], "data": tel["data"]}} if tel else {}),
            "data": b64(AESGCM(key).encrypt(iv, dumps(pack(data)).encode(), None))}


def open_sealed(text, code):
    """The reverse, for tests: returns (person id, rota), or None if the code opens nothing."""
    s = json.loads(text)
    kek = AESGCM(code_key(code, s))
    for w in s["who"]:
        try:
            priv = ser.load_der_private_key(kek.decrypt(unb64(w["iv"]), unb64(w["p"]), None), None)
        except Exception:
            continue
        got = json.loads(priv.decrypt(unb64(w["k"]), OAEP))
        return got["id"], unpack(json.loads(AESGCM(unb64(got["k"])).decrypt(unb64(s["iv"]), unb64(s["data"]), None)))
    return None
