# Automatic rota updates

`build_rota.py` reads the **FOH Rota 2026** and **Classes Rota 2026** Google Sheets and rewrites the rota
into `rota.json` (locked). The GitHub Action `.github/workflows/update-rota.yml` runs it when the rota is changed (Claude triggers it) and as a weekly safety net on Mondays, and
publishes the app. The rota is encrypted with a new key each time it changes.

## One-off setup (about 10 minutes)

1. Go to https://console.cloud.google.com and create a project (e.g. "FF Rota").
2. Enable the **Google Sheets API** for it (APIs & Services > Library).
3. IAM & Admin > Service Accounts > Create service account (name it e.g. `ff-rota-reader`). No roles needed.
4. Open the service account > Keys > Add key > Create new key > **JSON**. A file downloads.
5. Open both Google Sheets (FOH Rota 2026, Classes Rota 2026) > Share > paste the service account's
   email (`...@....iam.gserviceaccount.com`) as **Viewer**.
6. In this GitHub repo: Settings > Secrets and variables > Actions > New repository secret.
   Name: `GOOGLE_SERVICE_ACCOUNT_JSON`. Value: the whole contents of the downloaded JSON file.
7. Actions tab > "Update rota" > Run workflow, to test it.

## How it behaves

- FOH tabs named like `December 26` / `January 27` and class tabs named like `Dec Studio 26` / `Dec Pilates 26`
  are picked up automatically, so a new month works as soon as its tab exists.
- The app shows this month, and next month from the 15th, however far ahead the sheets are filled in. A run early on the 15th opens it.
- A cell with only `Close` is a lock-up (not a worked shift); `Run Club` shows as Run Club. `8:30-9:30 Run Club 13:00-16:00` is run club, then a desk shift.
- Add or remove people, or change a role label, in `scripts/rota_config.json`.
- If someone not listed in the config has a shift, the run **fails with a clear message** (you get a GitHub
  email) rather than leaving them off. Same if the sheet layout changes (column headers not matching the dates).
- Holiday opening hours are still the `HOL=` line in `index.html`. Bank holidays (and Easter Sunday) are always 8am to 2pm; they also need a name in `BH=` on the next lines, which puts the bank holiday note in the app.

## Personal codes

The rota in `rota.json` is encrypted. Each person has their own code, typed once per phone. Codes are not stored
anywhere, only their locks (`staff_access.json`), so a lost code is replaced, not looked up. How it works: `seal.py`.

- New starter: add them to `rota_config.json`, then `python scripts/staff_access.py add <id>`.
- Lost code: `python scripts/staff_access.py reset <id>`.
- Leaver: `python scripts/staff_access.py revoke <id>`. Their shifts stay on the rota. Once they have no shifts left in
  the current month or later, take them out of `rota_config.json` (move the sheet name to `ignore`).

- WhatsApp numbers: put `{"id": "07..."}` in a file outside this repo and run `python scripts/staff_access.py phones <file>`.
  Only managers' codes can open them. Run it again after resetting a manager's code or when a number changes.

- HACCP checks: `haccp.gs` saves them to the FF HACCP sheets. On a 5-minute timer it also starts the next open day's tab once today has something in it. On the same timer it sends reminders (web push) to whoever the FOH rota has on the desk when a check is due and not done, with one follow-up after 20 minutes. Its rules (`tasks`, `whoFor`) must match `hcTasks` and `hcWho` in `index.html`; the tests compare them. It reads holiday hours and names from the live site. It is a web app in Peter's own Google account (runs as him, access: anyone);
  the pasted copy holds a secret and sheet ids, so keep that copy out of this repo. Put `{"url", "secret", "mode": "test" or "live", "ids": [...]}`
  in a file outside this repo and run `python scripts/staff_access.py checks <file>`. Leave out `url` for practice on the phone only.
  `"from": {"id": "2027-01-01"}` makes someone's checks first show on that day; `"view": ["id"]` gives an overview only, with nothing to fill in and no reminders.
  The file lists everyone who should have the checks: anyone not in it loses them. Run it again after resetting someone's code.
  A leaver's pass still works if they copied it out of the app, so change the secret in both places if that matters.

Then commit to main and run the "Update rota" workflow. The change takes effect when it finishes. A phone that is
offline keeps the last rota it saw until it is next online.

## Test locally

    pip install -r scripts/requirements.txt
    GOOGLE_SERVICE_ACCOUNT_JSON="$(cat key.json)" python scripts/build_rota.py --check


## Faster updates (optional)

`sheet_trigger.gs` is a small Google Apps Script. Paste it into both rota sheets and the app
updates within about a minute of any edit, without anyone asking. Setup steps are at the top of the file.

## How the script keeps fast

Each sheet is read with a single `values:batchGet` request (all wanted tabs at once), both sheets are read
in parallel, and the workflow caches its Python packages. A run takes a few seconds of real work.

## How the app stays fast and up to date
- `index.html` is only the app. The locked rota is in `rota.json`. The phone opens on its saved copy, then fetches the latest in the background, when the app is reopened and every few minutes while it is open.
- After changing `index.html`, raise the number in `CACHE` in `sw.js`. If the layout of `rota.json` changes, raise `FORMAT` in both `scripts/seal.py` and `index.html`: older phones then reload themselves.
- An update that finds nothing new publishes nothing. `python scripts/build_rota.py --force` publishes anyway.
- If an update fails, a GitHub issue opens and closes itself once an update works. Two updates at once are safe: the second starts again from the newest version.
- Run logs are public, so scripts must never print staff names or shifts.
- Coffee bar stock: `stock()` in `haccp.gs` reads and saves the stock sheet, for whoever has a stock pass. Add `"stock": {"mode": "test" or "live", "ids": [...]}` to the same private file and run `python scripts/staff_access.py stock <file>`. Moving from test to live needs only that, not a new script version.
