# Pallia webapp: EEE-Taxi operations, signing and verification

This file briefs Claude (in VSCode / Claude Code) on the state, decisions, and conventions of this project. Read it fully before making any change.

---

## What this project does

A Python-first FastAPI app, deployed on Vercel, that runs **EEE-Taxi's operations** — MIS trips, the driver and vehicle masters, HR and salary, debit credit, cash collection, maintenance, the khata book, the drivers' own login, the trackers in the cabs — and, as modules like any other, **Signing** and **API**:

- **Invoice Signing** (`#billing`) and **Accounts Signing** (`#accounts`): the user picks a ZIP of PDFs and signs each with the USB DSC token. It runs **entirely in the browser against PalliaSignHelper on that PC** — the PDFs and the PIN never reach the server. There is no server code behind these two pages.
- **Verification API** (`#pallia-verification`), its **Verification Master** (`#pallia-master`) and the **API Dashboard** (`#api-dashboard`): Surepass vehicle verification, the vehicle list it runs against, and the usage figures. `app/api/pallia_verification.py`, `app/api/dashboard.py`, `app/static/pallia_verification.js`.

### The LR billing bot was deleted on 19 Dec 2026

The app began as a bot that read a Mahindra **LR (Lorry Receipt / goods consignment note)** image with Gemini (EasyOCR + regex behind it), filled the `swaraj_invoice_gujarat.xlsx` Gujarat template with openpyxl, converted it to PDF with LibreOffice headless, and was one day to submit it to the Pallia TMS portal with Playwright. EEE-Taxi's own billing took over, the bot went unused, and it was deleted whole — on the same day as the Ollama extraction engine.

**Gone:** `app/api/billing.py`; in `app/services/` `ocr.py`, `extraction.py`, `gemini_extractor.py`, `pdf_processor.py`, `excel_filler.py`, `pdf_converter.py`, `invoice_numbering.py`, `invoice_pdf.py`, `pdf_signer.py`, `tms_automation.py`; both workbooks in `app/templates/` (the folder stays: `vehicle_master.csv` in it seeds the EEE-Taxi vehicle master); the dormant `app/api/_dormant/`, `app/services/_dormant/` and `app/workers/`; the `Invoice`, `InvoiceStatus` and `LR` models, the billing half of `app/api/dashboard.py` and its schemas; the `BILLING_MODULE_ENABLED`, OCR, extraction-engine and Gemini settings in `app/config.py`; the Billing, Tracking and Others tabs of `index.html`. Five test files went with them.

**Kept on purpose, until 30 Dec 2026:** the `invoices` and `lrs` tables; revision **0015** dropped them (see **Tables dropped** under Gotchas). `ExternalApiEvent` stays: it is what the API Dashboard counts, and its `api_name` column still holds `gemini`, `easyocr` and `ollama_llm` on rows written before that day. The browser-side DSC signing stays, as above.

**So:** nothing in this app now does OCR, reads an image for its contents, talks to Gemini, or needs LibreOffice. If document extraction is ever wanted again, it starts from nothing.

**What it broke, found 21 Dec 2026:** the deleted Pallia billing block held **`_arrayBufferToBase64`**, the helper that
turns a PDF into base64 for PalliaSignHelper, and **four callers stayed behind** -- the EEE-Taxi invoice signing (two)
and the Accounts and Invoice Signing pages (two). So from 19 Dec every **EEE-Taxi invoice signed with the USB DSC
failed** with "_arrayBufferToBase64 is not defined", while **Dummy (Test) mode kept working**, because that stamps on
the server and never touches the browser helper -- which is why no test and no check caught it. It cost one batch of
**45 invoices on 21 Dec 2026, HR/HO/26-27/1576 to 1620**, all failed, each holding its number until someone deletes
it on Invoice History (a failed row counts in `_taken_numbers`, so the next batch is refused as a duplicate).
The helper is back beside `SIGN_HELPER_URL` in `index.html`, and the guard is
`test_every_helper_the_page_calls_is_defined` in `tests/test_static_page_ids.py`: **every `_name(` the static code
calls must be defined somewhere in it**. The lesson for the next deletion: a block of HTML can hold a function the
rest of the app calls, and grep for the names, not only the tab.

---

## One list of modules and rights, and no business to choose (28 Dec 2026)

The user, 28 Dec 2026, on the Add User pop-up that asked for a Business first: "all module are same no need of
bifurcation ... there is only one business ... user right decide user can see , add , edit & delete in a module or
submodule or not". Until that day an account belonged to Pallia or to EEE-Taxi and could hold nothing of the other side,
so making accounts@ the accounts manager had taken its API pages away.

- **Signing and API stand in `eee_rights.PAGES` like every page:** `sign.invoices`, `sign.accounts` (module Signing),
  `api.verify`, `api.master`, `api.dashboard` (module API). One login holds any modules together. `User.business`, the
  `PALLIA_MODULES` lists, the Business and Role boxes are gone; a page that still sends a business is not refused and it
  is not read.
- **Four ticks everywhere**, See, Add, Edit, Delete, a page a row, and **the module's own line has the four as well**: it
  ticks all its pages, and shows a dash when only some are ticked (`rightsModules`, `rightsModule` in `admin_users.js`).
  Add User shows them at once; a user type is optional, and Admin is one of the types. The one exception is **Approve and
  pay**, a single tick of its own that no "all" button and no module line gives.
- **What the ticks mean there:** signing is **Add** (`signRights`; it runs in the browser, so See alone hides the button).
  A lookup is **Add** on Verification API, since each costs money. On Verification Master a vehicle more is Add, one
  changed or a rate is Edit, one left out is Delete (`save_vehicle_master` compares). The API Dashboard is See; it was the
  admins' alone. These routes are outside `/api/eee-taxi` and use `require_right` (`app/services/auth.py`).
- **No password there any more**: Verification Master and the API rates go by the ticks.
- **`eee_taxi` in `permissions` is now the mark of an office account at large** (`_taxi_mark`): the Reports, the lists of the
  forms, a driver's own pages. An account with only Signing or API pages (`ALONE`) does not get it, so it reads nothing
  of the taxi. Changing a type puts the mark right on its users.
- **The three old slugs are still read** (`OLD_TICKS`: `billing`, `accounts`, `api`, on an account with no `r:` entry): all
  four ticks on the pages they opened. Saving such a user on the Users page writes the new entries.
- **Both signing pages stand under one Signing icon** (the user, 28 Dec 2026; group `signing`, glyph `usb-token`), where the
  menu read "Accounts" twice; `test_the_menu_names_no_two_modules_alike`. A group of one page wears that page's glyph.
- **My readings, not confirmed:** the old API tick is worth all four on its two pages, so finance@ now edits the vehicle list
  and the rates without the password; an account with Signing or API alone still sees no Reports.

---

## Architecture

```
app/
├── main.py                       FastAPI app, lifespan, security headers, routers, static UI, /sw.js
├── config.py                     Pydantic-settings, reads .env
├── database.py                   SQLAlchemy engine, session, Base, init_db (startup)
├── migrations/                   The schema by numbered revision (Alembic): versions/NNNN_what.py, run at startup
├── models.py                     Every ORM model
├── schemas.py                    Pydantic request/response schemas
├── api/                          One router a feature: auth, dashboard, pallia_verification,
│                                 and eee_taxi_*.py for everything EEE-Taxi
├── services/                     The business logic behind those routers, same naming
├── static/                       index.html (the single page) + one .js a feature + shell.js / pg.js
├── templates/                    vehicle_master.csv, the seed of the EEE-Taxi vehicle master
├── utils/                        clock.py (utcnow), logging_config.py
data/                             Runtime artifacts (the SQLite DB when not on Supabase) — gitignored
logs/                             Rotating logs — gitignored
scripts/                          One-off and repeatable loaders (AppSheet, Truein, MIS, ...)
tests/                            pytest; run with -p no:randomly
```

## Run it locally (Windows)

User's machine: Windows 11, Python 3.12.10 via `py -3.12`, project in `C:\Users\Admin\Desktop\pallia_webapp`.

```powershell
# First-time setup:
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium   # only for the browser checks
copy .env.example .env
```

**Starting the server with no override reaches the live Supabase database** (`.env` sets `SUPABASE_DB_URL`, and startup runs any missing schema revision against whatever it reaches). PowerShell deletes an environment variable when it is assigned an empty string, so it cannot do the override: start a throwaway run from the Bash tool with an inline prefix instead.

```bash
SUPABASE_DB_URL= SUPABASE_URL= SUPABASE_KEY= TRUEIN_SUBSCRIPTION_KEY= TRUEIN_ACCESS_KEY_ID= TRUEIN_SECRET_ACCESS_KEY= \
  INTELLICAR_USERNAME= INTELLICAR_PASSWORD= APP_PORT=8077 DATABASE_URL=sqlite:///./data/scratch.db .venv/Scripts/python.exe run.py
```

**Blank all three Truein keys**: `TRUEIN_SUBSCRIPTION_KEY` alone leaves the timesheet keys set, and a throwaway run then reads the real Truein register (found 20 Dec 2026; read-only, but every call counts against the API). `APP_PORT` picks the port (`run.py` reads `settings.app_port`); a uvicorn reloader left over on 8000 keeps serving the old Python behind the new JS, so a check server goes on a port of its own. **A killed reloader can leave an orphaned listening socket** (21 Dec 2026: `netstat` showed 8077 held by a PID that no longer existed, beside the new server, and Windows handed requests to the dead one -- the new routes answered 404 for an hour). When a check server answers with old routes, do not debug the code: start `python -m uvicorn app.main:app --port <a fresh port>` (no reload) and point the check there.

LibreOffice is no longer needed: nothing converts a document on the server.

---

## Hosting: GitHub, Supabase, Vercel

All tokens live only in `.env` (gitignored). Some lines have spaces around `=` (e.g. `VERCEL_TOKEN = ...`), so always read a key with the `envget` helper below, never `grep '^KEY='`. **Never print, echo, commit or paste a token value**, and never write one into this file, git config, a URL saved in a remote, or a log. Read it from `.env` into a shell variable for the one command that needs it. Never `cat`/`sed`/`grep` lines of `.env` to the output: short values such as the DB password show up even when long ones are masked. List key names only: `grep -oE '^[A-Za-z_][A-Za-z0-9_]*\s*=' .env`. Pushing code is standing-approved (see **Push after every code change** below). Anything else that deploys or changes production data still needs the user to ask.

**Push after every code change (standing instruction from the user).** When a code change is done and its tests pass, commit it right away (conventional message, see Conventions) and push `main` to the **`origin`** remote using the command below. Don't wait to be asked. A push to `origin/main` **deploys to production on Vercel**. After pushing, check that the deployment for your commit reaches `READY` (command below) and tell the user if it fails. Don't push if tests that passed before your change now fail; fix them first. Never stage `.env`, `build/`, `data/` or `logs/`.

| Service  | Where                                                                 | `.env` keys                                                        |
|----------|-----------------------------------------------------------------------|--------------------------------------------------------------------|
| GitHub   | https://github.com/dpakkaushikdev/pallia (git remote `origin`)         | `GITHUB_PALLIA_TOKEN`                                              |
| Supabase | https://supabase.com/dashboard/project/qosjuevbofroyveckywm (the live one; the older `gwbaysnqswoiqhfqcial` survives only as a stale comment in `.env` and is **not** what the app reads) | `SUPABASE_DB_URL`, `SUPABASE_URL`, `SUPABASE_KEY` |
| Vercel   | https://vercel.com/dpakkaushikdev, project `pallia-eee-billing` (`prj_OqoD2E43o0zOo9Vl9Q6BlK1PgWFG`), live at https://pallia-eee-billing.vercel.app | `VERCEL_TOKEN` |

**GitHub.** `origin` is `dpakkaushikdev/pallia`, the repo the app is deployed from, and the only remote in the `Desktop\pallia_webapp` checkout. (An older checkout had it as `pallia`, with `origin` pointing at the original `dpakkaushik/freight-billing-automation`; a push to `pallia` here fails.) `gh` is not installed, so use `git` and the REST API. Push without storing the token anywhere (Git Bash):

```bash
envget() { grep -E "^$1\s*=" .env | head -1 | sed -E 's/^[^=]*=\s*//' | tr -d '\r" '; }
TOKEN=$(envget GITHUB_PALLIA_TOKEN)
AUTH=$(printf 'x-access-token:%s' "$TOKEN" | base64 -w0)
git -c credential.helper= -c "http.https://github.com/.extraheader=Authorization: Basic $AUTH" push origin main
# REST API: curl -H "Authorization: Bearer $TOKEN" https://api.github.com/repos/dpakkaushikdev/pallia
```

**Supabase.** When `SUPABASE_DB_URL` is set it replaces `DATABASE_URL` (`app/config.py::sqlalchemy_database_url`). So `run.py` on this PC uses that Supabase database, not `data/app.db`. **The `.env` value is the LIVE database** (checked 19 Dec 2026: a read through it gave the day's own MIS trips, 53,483 rows, and today's cash collections). The caution that stood here from 5 Oct 2026 — that `.env` reached a different, staler database than Vercel — was true then and is **false now**; do not rely on it to assume a local run is harmless. **Anything you write from this PC lands on live, and so does a startup, which runs any schema revision live does not have yet -- including one you have only just written.** For a read-only check use the app's engine (`from app.database import engine`), with `PYTHONPATH` set to the project when the script is in the scratchpad; each probe on its own connection, since a failed statement aborts the transaction. For anything else, see **Run it locally** for the throwaway-database prefix. **The schema moves by Alembic revisions** (`app/migrations`, 24 Dec 2026): every changed model needs one, `python -m scripts.new_revision "what changed"`, or Postgres will be missing it (see Q-6). `tests/conftest.py` blanks the Supabase keys so tests never touch production. Keep it that way. Ask before writing or deleting production rows.

**Vercel.** The app runs there as a serverless FastAPI function. Two consequences: no background threads (the browser drives generation one invoice per request), and the disk is per-instance and temporary.

**Vercel bills CPU, and a cold start is where it goes (21 Dec 2026).** The free Hobby plan includes 4 hours of
Fluid Active CPU a month; it ran out and Vercel gave 24 hours' notice before pausing the account, so the team
moved to **Pro, $20 a month**. Measured that day: an ordinary request costs **5 to 20 ms of CPU**, while
**importing the app cost 2.81 s** -- one cold start was worth 150 to 500 requests, and roughly 5,000 cold starts
would eat the whole free allowance on imports alone. The cause was libraries imported at the top of modules the
routers pull in: **openpyxl 0.48 s, pypdf 0.28 s, httpx 0.25 s, reportlab 0.39 s and PIL 0.08 s**, loaded on
every request whether or not it wrote a sheet or drew a PDF. They are now imported **inside the functions that
use them** and the cold start is **1.53 s, a 46% cut** (the test suite got a third faster too).
**The rule, guarded by `tests/test_cold_start.py`:** `import app.main` must not load openpyxl, reportlab, PIL,
httpx or pypdf. If a new feature needs one, import it in the function. Two things that bit while doing this and
will bite again: a name used in a **default argument** (`top_margin=10 * mm`) or in **module-level code** (a
`PatternFill` constant, a font registration) is evaluated at import, so it has to stay at the top or be made
lazy by hand; and a test that patched `module.httpx` has to patch `httpx` itself once the import moves.
`reportlab.lib.units` and `pagesizes` are free and stay at the top; `styles`, `colors`, `pdfbase` and
`platypus` are the costly ones, and platypus drags PIL in behind it.
**The other CPU the browser was spending:** the Fleet page polled `/fleet/refresh` **every 30 seconds for
as long as the tab existed**, in front of someone or not, so a tab left open all day was about a thousand
function calls. It now polls **every 60 s, only while the tab is visible, and stops after 30 minutes
untouched** (`FL_EVERY_MS`, `FL_IDLE_STOP_MS`, `_fl.touched`); coming back to the tab or touching the page
refreshes at once. HR Attendance's minute timer already checked `visibilityState`, which is the pattern to
copy. Guard: `test_a_page_that_polls_stops_when_nobody_is_looking`.
**The deployment** carries only what runs: `.vercelignore` keeps `tests/`, `scripts/`, `android/`, `docs/`,
`.github/`, `.claude/` and the notes out of the function. `vercel.json` already pins **`regions: ["bom1"]`**,
Mumbai, the same region as the database, which is why a query is milliseconds and not a trip round the
world; the project's own default still reads `iad1`, and the file is what wins. One dead variable is still
set on Vercel, **`BILLING_MODULE_ENABLED`**, left from the LR bot; nothing reads it. That is why uploaded CSVs and rate snapshots are stored in the database, and invoice PDFs and uploaded documents in Supabase Storage (see **File storage** below). Runtime secrets (`SUPABASE_DB_URL`, `AUTH_JWT_SECRET`, ...) are set in the Vercel project settings, not read from this `.env`. The project is Git-linked to `dpakkaushikdev/pallia` with production branch `main`, so every push to `pallia/main` deploys. The Vercel CLI isn't installed; use the REST API (or `npx vercel ... --token "$VT"`):

```bash
VT=$(envget VERCEL_TOKEN)   # envget from the GitHub block above
# Latest deployments: state (BUILDING / READY / ERROR), commit sha, url
curl -s -H "Authorization: Bearer $VT" "https://api.vercel.com/v6/deployments?projectId=prj_OqoD2E43o0zOo9Vl9Q6BlK1PgWFG&limit=3"
```

**Reading the function's logs (23 Dec 2026).** `GET https://api.vercel.com/v1/projects/<id>/deployments/<dpl>/runtime-logs`
is a **live tail**, not history: it streams what happens from the moment it is called and returns nothing of the
past. To catch a traceback, start the tail in the background (`curl -N ... --max-time 70 > file &`), reproduce
the request, then read the file; a 500 that happened a minute ago is gone. `requestPath` and
`responseStatusCode` (-1 while in flight) are on each line. The crons' own outcome is easier: `GET /api/cron/status`
with the secret says when each job last ran and what it did.

**File storage.** EEE-Taxi invoice PDFs and Documents-tab uploads go to the private Supabase Storage bucket `billing-files` (`app/services/file_store.py`); the row keeps only a key (`pdf_key`, `signed_pdf_key`, `signed_invoice_key`, `storage_key`). Storage is on only when `SUPABASE_URL` and `SUPABASE_KEY` (service role) are set, on Vercel as well as in `.env`; without them, and in tests, the bytes stay in the row's `*_data` column. Always read and write these files through `app/services/eee_taxi_files.py`, which checks the key first and the column second. The `*_data` columns and the batch's CSV and snapshots are deferred so that lists and status checks never pull a file; don't touch them in list endpoints, because every byte read from the database or storage counts as Supabase egress. `python -m scripts.move_files_to_storage status|copy|clear` moves older rows; `clear` empties the database copies and can't be undone, so ask first.

---

## Users: rights by page (built 9 Dec 2026)

The user (9 Dec 2026): each user is given, page by page, **See, Add, Edit, Delete** (every module since 28 Dec 2026, the section above). Code: `app/services/eee_rights.py` (the page list, what each request needs, how rights are kept), `check_eee_right` in `app/services/auth.py` (added to every EEE-Taxi router in `app/main.py`), the grid on the Users page and `eeeCan` in `app/static/index.html`, tests in `tests/test_eee_rights.py`.

- **21 pages** (more since; `PAGES` is the list. Since 24 Dec 2026 Trips is **Operations, Trip MIS** under its old key `mis.trips`, and Driver Revenue has no tick: **Reports are open to every office account**, see the Reports section): MIS (Trips, Driver Revenue), Billing (Invoices, Invoice History, Tally Export, Documents), Operations (Driver Debit Credit, Uniform & Kit, Cash Collection, Cash Pending, IN/OUT), Maintenance (Master, Challan, Maintenance Debit), HR (Salary, Attendance), Masters (Rate cards, Client entities, Cost centres, Vehicle master, Driver master). The page list is in `eee_rights.PAGES` and `EEE_PAGES` in `admin_users.js`: change both together (a test compares them).
- **User types** (the user, 9 Dec 2026: "create sub groups and make user right based on the group ... this user table over rides that we can give more access to a specific user ... add another type driver ... create user masters"): a master of types an admin keeps from **User types** on the Users page (table `eee_taxi_user_groups`, `app/services/eee_user_groups.py`, `/api/auth/groups`, `ut*` and `rightsGrid` in `index.html`). A type has a name, a note and rights by page; it starts with Office staff (what the old EEE-Taxi tick gave), HR, Dispatcher, Maintenance, Director, Guard and **Driver** (no page yet: the drivers' own login is not built). Each EEE-Taxi user is of one type (`g:<type id>` in `permissions`) and has its rights; **ticks on the user add to the type and never take away** (my reading of "give more access"), kept as `r:` entries only for what goes beyond the type. Changing a type changes every user of it at once; a type with users cannot be deleted. In the user's pop-up the type's ticks are grey and locked. A user with no type has only their own ticks, as before. Admin is still the Role, not a type.
- **User Rights is a screen of its own** (the user, 9 Dec 2026, after the types were first a pop-up on the Users page: "i wanted a user based right separate module, where there are also masters example user type master ... when i add a user i will select the EEE and User Type and the user will inherit the rights from the user Type itself and the edit button then can allow additional rights"): sidebar **User Rights** (admins only, tab `user-rights`, `#pane-user-rights`, `urLoad`), with the **User type master** (add, Edit rights in a pop-up, delete) and **Users and their rights** (each user's type and what they have beyond it, with Edit). **Admin is shown as a user type** (fixed, first row; `UM_ADMIN_TYPE` in the user's pop-up): underneath it is still the Role, and `PATCH /api/auth/users/{id}` takes `role` (nobody takes Admin from their own account). **Add User** asks for a user type or ticks, both in the one pop-up (28 Dec 2026).
- **Kept in `permissions`**, one entry a page: `r:mis.trips=sae` (s see, a add, e edit, d delete), plus `eee_taxi` and, when an HR page is seen, `eee_hr` (the routers' own checks). Add, Edit or Delete brings See with it.
- **A user with no `r:` entry keeps the old ticks**: `eee_taxi` = See, Add, Edit, Delete on every page but HR, without Delete where removing was admin only (Driver Debit Credit, Uniform & Kit, Cash Collection, Cash Pending, Maintenance Debit, Invoice History); `eee_hr` = See, Add, Edit on HR. So nobody gained or lost anything on the day. Admins have every right.
- **The server checks every request**, by address and method (GET see, POST add, PUT edit, DELETE delete, with the exceptions listed in `_RULES`); a Driver Debit Credit entry is checked on the page of its own section. The lists the forms need (drivers, vehicles, clients, cost centres, rate cards, MIS lookups) are open to any EEE-Taxi user. **A new EEE-Taxi endpoint needs a line in `_RULES`**: `test_every_eee_route_has_a_right` fails otherwise.
- **The Delete tick replaced "only an admin removes"** (the user): removing a Driver Debit Credit, Cash Collection, Uniform & Kit bill or issue, or an Invoice History invoice now needs Delete on its page. Still admin only: the debit credit master, the asset item master and opening count, reopening a salary, the rate card password reset.
- The sidebar shows only the pages a user may see; Delete buttons follow the Delete tick. Other Add and Edit buttons still show, and the server refuses them with "You do not have the right to ...".
- **IN/OUT, the hub gate (built 18 Dec 2026)** (the user: "the guard makes the entry of gate out and IN. if the driver has punched IN on attendance he will show up in dropdown list and vehicle if not already out of the hub on any other trip then will show in dropdown once both are select then guard will make other entries for out. when vehicle will return the guard will IN that entry again click pics and make the reading etc entries. we dont need the old data here so just take last 2 days data only"). AppSheet's "Trip Allocation" sheet (11,593 rows since Dec 2025, 36 OUT at the time; the Driver column is AppSheet's key and Driver ID the name). Code: `app/services/eee_taxi_gate.py`, `app/api/eee_taxi_gate.py` (`/api/eee-taxi/gate`), `app/static/eee_gate.js` (prefix `gt`, pane `#ioPane`, on the `pg-*` standard), tables `eee_taxi_gate_entries` (one row a trip out and back: `status` out/in, the times, `kms_out`/`soc_out` **from the tracker** (the fleet store, when its CAN reading is under 2 hours old) beside `kms_out_manual`/`soc_out_manual` **as the guard reads them**, the same for in, `checks_out`/`checks_in` the 14-item checklist as JSON, remarks, `source`/`source_id` for AppSheet's rows) and `eee_taxi_gate_files` (a photo a side a phase: front, left, right, back, front inside, back inside, and the driver's dress on the way out; kept like a challan's proof under `gate/` with a small picture, the same side again replaces the old), tests `tests/test_eee_taxi_gate.py`, loader `scripts/load_trip_allocation.py`. **Rules:** `lookups` offers the cabs of the vehicle master not out and the drivers **punched in today on Truein** (`attendance_today`) and not out; the same cab or driver cannot go out twice; Kms out and Kms in are needed and in may not be below out; the OUT form prefills the reading from the tracker when it has one. **Without Truein's attendance every Active driver is offered and the page says so** (my reading: the gate must not stop when Truein is down). **The guard's account (See + Add) does everything of the duty**: OUT, IN and the photos are all Add in `_RULES`; a correction of a reading or the checklist is Edit (`PUT`, "Edit" on the row); removing is Delete. Times are India's (`now_ist`). The page shows the last 2 days and whatever is still out (`DAYS`), cards Out now (the lead, a filter), Out today, Back today (with the average hours), Km today; photos are fetched with the login and kept for the visit (`gtPictureUrl`), a tap opens the full picture. **The loader** takes the rows whose Out Time is within the last 2 days of the sheet's newest row (51 of the 16 Dec 2026 workbook, 14 to 16 Dec, 22 still OUT, which become open entries the guard can bring IN here), known by Trip ID, run again it updates and never removes; the photos stay in AppSheet. **Not loaded to live yet**: ask the user first. Checked with Playwright at 1400px and 390px: OUT with a photo, IN, the gallery, the phone's cards and the full-screen form. **The cab is typed and the photos go after the save (30 Dec 2026, the guard's complaint through the user):** the Cab box searches as it is typed (`gtCabPick`, on `listPick`: 3509, GD3509 or HR26GD, spaces ignored, the numbers ending in it first) and the make stands in a Model box the guard cannot type in; the entry is saved and the form closed at once, then its photos go three at a time (`gtPhotosAfter`, `GT_PHOTO_AT_ONCE`) under one strip that counts them; **each photo is kept on the phone first** (IndexedDB `pallia-gate`, `gtQueuePut`) and leaves it only when the server has answered, so one the phone could not send -- no signal, the app closed half way -- goes at the next opening of IN/OUT or when the signal is back (`gtQueueFlush`), as AppSheet did; a refusal that will never change (`gtGiveUp`) drops it; a gate photo is shrunk to 1280px (`GT_PHOTO_SIDE`; 1600px gave 200 to 300 KB on live, each photo 0.4 s on the server at the median and 0.9 s at the ninetieth, seven of them sent one after another). **My readings, not confirmed:** 1280px is sharp enough for a scratch on a panel; the entry itself still needs the signal (only its photos wait on the phone). **Out now and Trip history (30 Dec 2026, the user: "60 days passed and on an avg 40 vehicle moved out IN everyday 2400 records so i dont want to populate my in page ... will always show 15 records only in order to see older user will fill date filter and get data").** `GET /gate` carries every cab still out, the latest `HISTORY` (15) trips back and the day's cards, each a count of today and never a read of the days before; `GET /gate/history?date_from&date_to` (the day they came in, both included, at most 93 days) is read only by Trip history's filter band (`#gtBand`, shown on that tab alone; Latest 15 empties the dates and goes back). Edit, Delete and Photos find an entry in either list (`gtEntry`); a refresh reads the dates asked again. **My readings, not confirmed:** photos are not required (AppSheet has them on nearly every row; the form offers all seven and the row shows how many are kept); SOC is optional; a driver who has punched out already is still offered while his cab is not out; the loader uses the sheet's newest row as "today", so a workbook downloaded days ago still gives its last two days.
- **Change my password**: the key button beside Sign out (`POST /api/auth/me/password`).
- **The Users page has a dashboard and Excel-like filters** (the user, 15 Dec 2026: "user tab should have dashboard better filtering and sorting options"): five cards, each a filter of one click (Users with the switched off, Admins, Office staff with its user types, Drivers with login with the active drivers still without one, Never signed in with this week's sign-ins), a search box (name, e-mail, Truein ID, user type) and the shared filter and sort of `eee_hr_filter.js` on every column (`UM_COLUMNS`, table `um`: User, E-mail, User type, Status, Last sign-in, Created; Rights and Actions are plain). `_um`, `umRender`, `umShown` in `index.html`; the list is `/api/auth/users` as before.
- **The user's choices for people (9 Dec 2026):** Deepak and Sanjay are admins; Jishnu and Vivaan are directors with See on every page and nothing else; Aman Kapoor and Manoj (driverhiring@) left and their accounts are switched off; Nitin is HR (hr@); dispatchers create and close trips (MIS Trips See, Add, Edit) and add on Operations (See, Add); AppSheet's Maintenance role gets the Maintenance pages (See, Add, Edit), Driver Hiring the Driver master (See, Add, Edit), AppSheet Admin See, Add, Edit everywhere.

## The shell: home screen of tiles and the icon rail (built 14 Dec 2026)

The user (14 Dec 2026): one app for the phone and the computer, and icon-based navigation instead of the side tabs (an HRM app's home of icon tiles was the suggestion; the design is mine). My call, agreed: **one app, one set of pages, two layouts by screen width**, not a separate mobile site. Code: `app/static/shell.js` and `shell.css`; the phone's layout of it in `eee_mobile.css`.

- **A module's page is a square a page** since 21 Dec 2026 (UI-13 in the checklist below): the module's colour band
  with the page's glyph, the page's own live figure under it, its name at the foot. `homeSquare` draws it and a page
  opts in with one line, `kpi: sum => ({ v, label, tone, badge })`, reading the module's block of the home summary.
  A page with no `kpi` shows a taller band and no figure, which is deliberate: there are no page images anywhere.
- **One list of pages, `SHELL_GROUPS`** in `shell.js`: every page of every module with its icon, right (`can`), `open`, pane and `#address`. The logo is `SHELL_BRAND` in the same file. It drives the **home screen** (`#homePane`, `homeOpen`: the account card, then a tile a page by group, only with See on it), the **rail** on a computer (`#rail`, 68px, an icon a group; a group of one page opens it, of several flies out its pages beside the rail; the account at the bottom with Change my password and Sign out) and which page is marked open (`railSync`, called at the end of `switchTab`, `hrTab` and `mstShow`). **A new page is one line in `SHELL_GROUPS`** (`M_TILES` is gone).
- **The old sidebar is still built but not shown** (`#sidebar {display:none}` in `shell.css`): `buildSidebar` runs, the pages mark themselves open in it and `openPageFromAddress` reads it. Removing it means rewriting those; not done.
- **After sign-in the app opens on the home** (`shellLanding`; a user with one page lands on it); `#home` is its address. On a phone the bar's left button is Back to the home; the home is the menu (the drawer is gone), and the phone's Back button closes a pop-up, then goes home.
- **Every page on a phone** (`eee_mobile.css`, under `body.m-on`, now for any user): bars stack, controls are thumb-sized (inputs 16px so iOS does not zoom), a table outside a scrolling box scrolls sideways on its own, **every pop-up fills the screen** with its buttons stuck to the bottom (not only the two entry forms), cards two a row. Cash Collection and the Debit Credit pages keep their cards and + button.
- Checked with Playwright (Chrome, 1400px and 390px) against a throwaway SQLite database: home, rail flyout, account menu, Cash Collection and its form, MIS, Salary, Challan, Driver master, Users. `tests/test_static_page_ids.py` covers `shell.js`.

## The page standard (`pg-*`), started 16 Dec 2026 with Uniform & Kit

The user (16 Dec 2026, on the Uniform & Kit screenshots): "it looks like things are placed just like that no User friendliness, no simplistic or organized vibe. better use the standard UI format ... similar issue is everywhere in app. review your UI and follow a organized and standard approach"; then "make sure all pages share a standard approach that is common across all pages as much as possible", Uniform & Kit first, and on phones "Cards for lists, keep sheets as tables". **Every list is on it since Q-11 (24 Dec 2026).** Left on their own layouts: Invoices, Invoice History, Tally Export, the Pallia and API pages, and by the user's word the rate cards, Client entities, Cost centres and Fleet's map with its list.

- **One order from the top**, the CSS in `app.css` (the `.pg-*` block) and the phone's in `eee_mobile.css`: `.pg-head` (the title and `.pg-sub` one line of state, such as "Stock counted 12 Dec 2026"; on the right `.pg-acts`: **one primary button** for the tab's main action, an **"i"** (`.pg-ic`, `pgHelp(id, button)`) that opens the page's explanation `.pg-help` only when asked, and a **"..." Manage menu** (`.pg-menu`, `pgMenu(id)`) for Refresh, masters, opening counts and the like; `.pg-tabs` is the `seg` tab strip under the title); then, on a page that reads by date, **the filter band** (`.pg-band`, `pg_band.js`, Q-12), always over the figures; then `.pg-stats`, **equal cards each a filter of one click** (`.pg-stat`, `.on` when picked, `.lead` for the first; a plain figure is a `div`); then `.pg-filters` (`.pg-chips`, `.pg-search`, `.pg-count` "16 of 16 items"); then `.pg-body`: **a table on a computer and `.pg-list` cards on a phone** (`.pg-row` with `.pg-row-main`, `.pg-row-side`, `.pg-row-acts`), except a `.pg-sheet` body, which keeps its table and scrolls sideways; `.pg-detail` is the one panel for a picked row (an item's movements), `.pg-pill` a status. No paragraph of help on the page itself, no row of three or four buttons, no second toolbar.
- **A pane embedded in another page** drops its own header: `#dcPane` under Uniform & Kit's Debit tab gets `pg-embedded` (set in `switchTab`), which hides its buttons, help and toolbar note; the host's primary button, "i" and menu stand in (`AK_PRIMARY`, `AK_ABOUT`, `akRefresh`, `#akMasterBtn`).
- **`app/static/pg.js` is the standard's code, and a new or migrated page uses it rather than writing its own** (19 Dec 2026, from the user's "make pages as same as possible ... each master should have a detailed dashboard, drill through filters etc, then data tab will take us to actual tabular data"). Until then `pg-*` was CSS alone and every page hand-wrote the same stat card five times over (`akStat`, `gtStat`, `bxStat`, `vmStat`, `mstDashCard`), which is why a page cost ~200 lines to move and the migrated ones drifted. It holds `pgStat`/`pgCards`, `pgChips`, `pgRender` (and what it is made of), `pgAct`, `pgPager`, `pgMini`, `pgMulti`, `pgDate`, `pgTabs`/`pgTab`/`pgDrill` and `pgBreakdown`, plus `pgEsc`, `pgNum`, `pgStore` and `pgOn`. **Nothing in it may run at load time** — `$`/`$$` are declared in `index.html` after every `<script src>` — so it declares only, as `eee_hr_filter.js` does; `tests/test_pg_standard.py` checks that and the rest of the rules below.
  - **A row's shape is written once.** A page's `*_COLUMNS` (the array `eee_hr_filter.js` already takes) gains `cell(row)` for the `<td>`, `card` (`"main"`, `"meta"`, `"side"`, `"note"`, or left off) for where it lands on the phone card, and `foot` (`"sum"`, `"count"` or a function) when it totals. One array then drives the heading, the filter popup, the desktop row, the phone card and the total line, and the page's render ends with `pgRender(view)`.
  - **No key goes into an inline `onclick`**: `pgOn` wires one delegated listener a container, so a driver's or a vendor's apostrophe cannot break the page.
  - **A driver's name and a cab's number in a cell are plain words** (Q-14): one driver or one cab is looked at on the Overview of its master.
  - **Overview and Data** (`pgTabs`) are for the masters and the big pages only; a small page stays one view. A card or a `pgBreakdown` bar calls the page's own drill (`vmDrill`, `dmDrill`), which opens Data on those rows; the shared `pgDrill` never had a caller and is gone.
  - **`pgRender(view)` draws every list**: the heading, the rows, the phone's cards, the total line and the pages, from one
    array of columns; its comment in `pg.js` is the reference. `lead` is columns that always stand first (a tick, a
    serial number), `size` the rows a page, `acts(row)` the row's buttons, `click(row)` what a press on the row does. **No
    page writes its own `<tr>` or `.pg-row`** (`test_every_list_is_drawn_by_the_shared_code`).
  - **`pgAct(label, attrs, kind, of)` is a row's button**, the same on every list: `"go"` the row's next step, `"del"` what
    removes it, `of` what a screen reader adds ("Edit the entry of ...").
  - **`pgMini`** is a small table that is only read (a pop-up, a check before an upload), **`pgMulti`** a button over a list
    of ticks (the MIS's clients), **`pgDate`** a date box that shows 24-Dec-2026, **`pgPager`** the page turner by itself.
  - The filters dialog `pgFilters` never had a caller and is gone: a page asks in its own row of boxes, with Get data
    where the asking costs a request.
- **The quick-period chip you pressed is lit, everywhere, by one rule** (the user, 21 Dec 2026, on the MIS: "why yesterday isnt highlighted how user will know he has chosen the yesterday filter it should be same at other places as well"). A chip is on when the date boxes hold exactly its range -- **derived from the boxes, never from the last click** -- so the arrows stepping onto yesterday light Yesterday, a typed range that is this month lights This month, and a day that is none of them lights nothing. **Since 25 Dec 2026 the filter band does it for every page** (`pgBandShow` in `pg_band.js`, Q-12), lit from what the boxes hold; its chips are `.band-pick`. **One CSS rule lights a chip** (`.mis-chip.on`, filled accent) in place of the six scoped copies that had drifted; `test_a_lit_chip_has_one_rule_for_every_page` guards it.
- **A page uses the window** (the user, 19 Dec 2026: "half of my window is empty. Window pages arent good at all"). `.pg` was `max-width:1240px` with no margin, so it sat against the left edge and on a wide screen the right half stood blank while a 16-column table scrolled sideways inside the left. It is now the window's width, centred past 2200px so a line of text never runs the width of an ultra-wide monitor; `.pg-help` is capped at 92ch for reading. Do not put a narrow cap back on a table page.
- **Add, Edit and Delete are on the row, by right, and save at once — no edit mode** (the user, 19 Dec 2026: "as edit delete, add all are permission based why you giving this edit button at top use some standard approch like other erp do"). The vehicle master used to have a mode: "Edit vehicles" at the top made the whole table editable, the row buttons appeared, and nothing was kept until "Save vehicle master" — so a change was lost by navigating away and someone without the right still saw the button. Now **Add** is the page's one primary action (shown with `can("a")`), each row carries **Edit** (`can("e")`) and **Delete** (`can("d")`), and each saves on its own, sending that one row (`vmSaveRow` in `eee_vehicles.js`; until Q-18 a master was one JSON value and a row's save wrote the whole list). The one exception is an import that replaces everything, which still asks first. **The Driver master followed on 19 Dec 2026 (UI-11.2); Client entities and Cost centres keep their own forms, which the user left as they are.**
- **Which columns a user shows, in what order, and the sort are kept** per user per device in `localStorage` (`hrViewLoad`/`hrViewSave`/`hrViewReset`, `hrColumnsOpen("<table>")` from the page's Manage menu as "Columns…"). **What a sheet is narrowed to is deliberately not kept**: a filter remembered from Friday reads on Monday as a wrong total, and Clear filters stays the one escape hatch. `hrPassesColumns` reads `table.all`, not `table.columns`, so hiding a column never drops its filter and brings back rows that were filtered away.
- **The phone's generic table rule** (`eee_mobile.css`, the long `:not(:is(...))` list) must leave `.pg-body` alone, or the table shows beside the cards.
- Checked with the review script of the scratchpad (Playwright at 390px and 1400px against a throwaway database) for every tab; `tests/test_static_page_ids.py` covers the ids.

## The taxi: one wait for the whole app (28 Dec 2026)

The user: "when we open home page till the time map not loads we get a empty dashbaord better show a taxi animation until we
get the dashboard ready same goes at all places where ever tehre is a delay. be it a dashbaord , report or applying a filter".
Some pages had a taxi over their table, copied seven times; most had nothing, and on Driver Revenue it sat in a tab not on show.

- **`appWait` in `util.js` draws it and `api()` drives it**: every GET shows the taxi over the page after a quarter of a
  second until the answer is in. **A page writes no loader of its own.** `api(path, { wait: "Getting the trips…" })` gives it
  words; **`{ wait: false }` is for a read nobody waits for** (a poll, the bell, a card that says itself that it is
  reading). A POST shows it only when given words.
- It never blocks a click, stays through reads in a row, is not drawn while a pop-up is open, and **goes when another
  page is opened** (`appWaitClear` in `homeLeave` and `homeOpen`), though the read it was for may still be running.
- **A file or an Excel goes through `waitFetch(words, url, options)`**, not `fetch`. In a card, `appTaxi(words)` is the drawing.
- **The home is a taxi over the list of its pages** until its figures land, so a page can be opened meanwhile; when they
  cannot be read it says why, with Try again. A period chip keeps the old figures under the taxi and goes back to the
  chip before when it fails. The app opens on `#bootTaxi`, where the sign-in page used to flash.
- **Two faults found on the way and fixed:** the home's figures outlived a sign-out, so the next person to sign in on the
  same open tab was shown the last one's; and a user without See on MIS Trips read "Getting the figures" for ever.
- Tests: `tests/test_the_one_wait.py`. **My readings, not confirmed:** a quarter of a second; saving shows no taxi (the
  button of the form says it).

## Q-1 to Q-18: the quality upgrade of 24 Dec 2026, the running checklist

The user, 24 Dec 2026, after a critic's review of the app (backend 7.5, code 6, UI 7, user friendliness 6.5): "can u
bring backend, code and UI, user friendliness to 8 ... take time review then tell", then "go". Three reviewers read
every static file, router and service; the findings and the plan were given to him and he said go. **Run it exactly
like the UI list below: one step at a time, stop after each, say which it was and how many are left, wait.** The order
matters: later steps lean on earlier ones (the shared utilities before lazy loading, the fare corpus before the
rate-card registry, Alembic before the masters become tables).

**What the review measured, so the next session does not re-derive it:** `index.html` 7,504 lines (1,614 CSS, 2,444
markup, 3,391 inline script for eight pages with no file of their own: Invoice Signing, Accounts Signing, the four
rate-card masters, Tally, Invoice History, API Dashboard, Users, User Rights); 15 escape helpers, 12 money
formatters, 20 date formatters, 5 copies of "today in IST" and one UTC `today()` that is wrong before 05:30; 695
inline handlers, ~95 carrying data into the handler string (HTML escaping is no protection there;
`deleteUser` interpolates the e-mail unescaped); 21 message functions, 6 modal implementations, 7 date-picker
patterns, 19 native alert/confirm; of 44 pages 3 on `pgRender`, 13 on `pg-*` CSS with hand-drawn rows; the
`pgFilters*` dialog has no caller; the MIS has 6 toolbars and 31 controls before the first row; Masters fires 13
requests an open; Salary alone does not load on open; no link from a trip to its driver, a driver to his debits, a
cab to its challans. Backend: the two masters are one JSON row each with no lock (42 plain-string columns point
into them, 12 foreign keys in the whole schema, `id_key()` at 125 call sites); 56 ALTER TABLEs in one startup
function and no schema version; six copy-pasted rate modules and the fare dispatch split across three places; 16
routers each writing the upload-and-thumb body by hand with five different size caps; an unhandled error is plain
text with no security headers and never reaches `api_usage_events`, so the health alarm cannot count it; the driver
home parses the driver master three times a request; 46 services with no test file of their own.
**One finding rejected:** the script `?v=` strings looked stale, but `_versioned_index` hashes them at serve time.

**Done**

- [x] **Q-1 Golden fare corpus** — `tests/fixtures/fare_golden.json` (943 KB, 2,686 real MIS trips of 1 Oct to
  23 Dec 2026, the 500 newest a client for PWC, EY, Dalmia, Decathlon, Capgemini and MongoDB, with the six rate cards
  as they stood) and `tests/test_fare_golden.py`: **every trip the engine reproduced on the day of the freeze must
  still be reproduced**, client by client, the trip named when one moves. Written by
  `python -m scripts.extract_fare_golden` (read-only against live; `price(db, row)` in it is the one pricing path the
  extractor and the test share, so they cannot drift). A row carries only what the engines read (zones, times,
  duration, km, package, model, Dalmia location, guard route, the MongoDB direction) and the fare: no guest, driver,
  address, cab or route. A trip loaded from the sheet has no Trip Type, so one is inferred from its fields and marked
  `trip_type_inferred`. **The gap, frozen with it:** PWC 252 of 269 agree, EY 402 of 422, Decathlon 464 of 500,
  Capgemini 465 of 500, MongoDB 403 of 500, **Dalmia 231 of 495** -- 130 of its airport transfers carry plain "Delhi"
  as the zone, which is not one of the card's five Delhi parts, so the engine cannot price them and the team typed
  900; 56 of its 8/80 rentals differ by a few rupees of extra time (the sheet's rounding against the engine's by the
  minute). A disagreeing row is kept with `agrees` false and not asserted. **Refresh the file only when a rate card
  has legitimately changed, and compare the summary counts before and after**: a refresh re-freezes whatever the
  engine gives, so it can hide a regression as easily as record one.
  **Found on the way, and fixed the same day: the rate cards live in the database and nowhere else.** On live only
  PWC's rate card row had ever been saved (rinu.jk@, 7 Oct 2026); the table had no row at all for EY, MongoDB,
  Capgemini, Dalmia or Decathlon, and each reader fell back to the figures in its module, so a change in the code
  moved live fares for those five while the same change did nothing for PWC (the user: "is this the right way to do
  that i change something in master and it changes variable in code?"). Now `app/services/rate_cards.py` writes the
  code's figures **once** into each missing or empty row (`seed_rate_cards` at startup in `init_db`, and `seed_card`
  on a first read of a database the app never started on), every `get_*_rates` prices from the row, and the seed is
  never read again. A seeded row's `updated_by` is `SEEDED_BY`, so the Masters page says the card still carries the
  code's figures until somebody saves it. **The next deploy creates the five rows on live with exactly the figures in
  use, so no fare moves** (the golden corpus proves it). Tests `tests/test_rate_cards_seed.py`. (Q-9 then made
  the six copy-pasted modules one registry.)

- [x] **Q-2 Utilities** — **`app/static/util.js`, the one copy of escaping, numbers, money, India's day and the
  words for a date**, loaded first (`test_util_js_is_the_first_script_loaded`): `esc`, `fmtNum`, `fmtMoney`
  (`places`, `exact`, `blank`, `symbol`), `istDate`, `istToday`, `shiftDay`, `dayText` ("7 Dec 2026"), `dayShort`,
  `dayWeek` ("Thu 19 Nov", long "Thursday, 24 December"), `dmyText`, `monthText`, `whenText` ("7 Dec, 14:30"; an
  instant with Z or an offset is moved to India, a wall-clock stamp is printed as it is), and the four name tables.
  **Nothing in it calls `toLocaleDateString`**: the words are built from the ISO text and the tables, and checked in
  Node (`test_the_words_the_helpers_give`), so Chrome's "Sept" and en-IN's comma after the weekday can never leak in.
  **The 55 page copies are one-line aliases now** (`rcEsc`, `hrMoney`, `misDay`, `vmWhen`, `dcToday`, ...), listed
  in `ALIASES` of `tests/test_util_js.py`, which refuses a body growing back; no file but util.js may hold the escape
  regex or a month table (`CH_MONTHS`, `DC_MONTHS`, `MIS_MONTHS` point at util's). **What moved on screen, all
  deliberate:** a timestamp reads 24-hour everywhere ("7 Dec, 14:30", was "02:30 pm" on Fleet, the vehicle master,
  Job cards, Health and the driver's home); "Thu 19 Nov" has no comma on the MIS and Attendance; Invoice History's
  blank is the en dash like every other page; `today()` in `index.html` and `dcToday` are India's day (one was UTC,
  the other the PC's clock). **Toast and confirm were in this step's line and are not here**: a message system is a
  design, not a helper, and belongs to Q-5. Checked with Playwright at 1400px (28 pages) and 390px (6) against a
  throwaway database: no console error, every alias answering. Suite 1,101.

- [x] **Q-3 Handlers** — **no inline handler carries a value any more.** `onclick="fn('${name}')"` was the one
  injection class the app had: HTML-escaping does nothing inside it, because the browser decodes the entities
  before the JS parser reads the string, and one site (`deleteUser`) interpolated the e-mail with no escape at all.
  The 126 sites across 27 files are now `${onAttr("fn", a, b)}` in the tag (`util.js`): the values ride as JSON in
  `data-args`, and **one document listener, `onFire`** (wired once in `index.html` beside the `input` listener, for
  `click` and for `change`), calls `window[fn](...args)`. `data-on="change"` for a change handler, `data-el` to
  receive the element last (the old `this`), `data-stop` for the old `event.stopPropagation()`, and an `<a>`
  gets `preventDefault` by itself. A two-statement handler became a small named function (`mjJobFormFrom`,
  `bxNoteGo`, `mPickClear`, `dvSlipOpen`, `dvSlipShow`); `historySelect` takes the checkbox element as well as a
  boolean. **The guard:** `test_no_inline_handler_carries_a_value` refuses any `on*="...${` in the static files
  (`data-on=` and `aria-controls=` are not handlers and the regex knows it). **One ordering fault found by two of
  the three conversion passes and fixed in `pgOn`:** a container listener such as `pgOn`'s runs before the
  document's, so `data-stop` could not keep a row's click off a button inside a `pgRender` row (Edit on a driver
  would also open the details). `pgOn` now ignores a click that landed on any `[data-fn]` element: a button that
  carries its own handler is never a row click. A handler with no `${` (a static one) is left as it is; those are
  Q-4's and Q-11's to tidy, not an injection. Checked with Playwright at 1400px and 390px: a value holding an
  apostrophe, a quote, a tag and a backslash reaches the function intact; the home chips, the rail, the MIS tabs
  fire; no `data-fn` on any page names a function that does not exist; no console error on 28 pages. (The first
  run hit the app's own 120-a-minute limit by opening 56 pages in a minute: a check server wants
  `RATE_LIMIT_PER_MINUTE=0`.)
  **What it broke, found by the user the same evening (24 Dec 2026):** the listener is on the document, and every pop-up's
  box carried `onclick="event.stopPropagation()"` so that a click inside would not close it, so **every `onAttr` button
  inside such a pop-up was dead, with no error**: the client and branch of a cash collection (no client could be picked,
  so its cash and online boxes never opened and nothing could be saved), a driver's documents in Driver Hiring, All and
  None of the user types' rights grid, the phone's filter sheet. **A backdrop now closes on a click of its own**
  (`onclick="if (event.target === this) cxClose()"`) **and nothing stops a click**; a new pop-up is written that way.
  Guard: `test_no_popup_stops_a_click_from_reaching_the_document`. The lesson: check a changed handler by a real click
  inside its own pop-up, not by calling its function.

- [x] **Q-4 Split** — **`index.html` is 3,023 lines, down from 7,504.** The 1,614 lines of inline CSS are
  `app/static/app.css`, linked before `shell.css` so the cascade is as it was, and cached like any file. The
  3,391 lines of inline script for eight pages are seven files, each declaring only: `admin_api.js` (the API
  Dashboard), `admin_users.js` (Users and User Rights: the list, the pop-up, the rights grid, the user types, the
  driver logins, `EEE_PAGES`), `pallia_signing.js` (Invoice Signing and Accounts Signing against the local helper,
  `dscInit`, `_arrayBufferToBase64`), `eee_billing.js` (the invoice run, the USB signing, the fare check, the review),
  `eee_rates.js` (the PWC card, Client entities, Cost centres, the EY card, and the masters page's glue `mstShow`,
  `mstUnlock`, `mstRowForm`), `eee_tally.js`, `eee_invoice_history.js`. **What stays inline is the core, 513
  lines**: `$`, `$$`, `api` and the brake, auth and the sliding token, the router (`switchTab`, `pageAddress`,
  `TAB_DEFS`, `eeeCan`...), `rcEsc`, `rcModal`, `authHeaders`, `downloadWithAuth`, `getInitials`, `doSetup`, the
  boot and the three document listeners. **The four statements that ran at load inside a page block** -- the DSC
  picker rows under the three PIN boxes, the two signing modals' close-on-backdrop, and today into the invoice date
  -- are `dscInit()` and `eetInitDate()` now, called from the boot, because a page file loads before `$` exists.
  **Deleted as dead**, no caller anywhere: the LR bot's image zoom and pan (`_zoom`, `_applyZoom`, `adjustZoom`,
  `resetZoom`, `_setupUploadZoom`, `loadAuthImage`), its LR card lock (`lockLRCard`, `unlockLRCard`,
  `_editableLRs`) and `txDelete`. Guards in `tests/test_split.py`: the seven files and `util.js`/`pg.js` declare
  only, every file is loaded before the core, the core stays under 600 lines and holds no page-prefixed function,
  `index.html` has no `<style>`, the dead names are gone. Seven older tests that read index.html for a rule now read
  `app.css` or the page's file. **The 22 static modals stayed in the body, on purpose**: moving them into templates
  changes how each is opened and closed (every `$("#xModal")` across the files), which is a rewrite of their
  wiring and not a move, and belongs with Q-5's one dialog. Checked with Playwright at 1400px and 390px: 36 pages,
  no console error; before sign-in the DSC rows and the invoice date are in place (the boot inits ran); the Users
  pop-up opens, the rate card enters edit mode with its 20 route rows, Tally and the API Dashboard draw. Suite 1,116.
  **Then, in a commit of its own, the dead sidebar CSS** (`.sb-*`, 32 rules, dead since 14 Dec 2026) and the two
  `.sb-item` toggles in `switchTab` went.

- [x] **Q-5 Messages** — **one message, one question, for the whole app.** `appSay(text, { tone, action, stay })` in
  `util.js` is the one toast: a strip at the foot of the window (`#appToasts`, `.toast*` in `app.css`; above the
  phone's bar in `eee_mobile.css`), ok green, err red, info dark, gone by itself (4/5/9 s) unless it carries an
  action (a **Retry** button) or `stay`; three at most; `appSay("")` clears them all. `ask(text, { okText, danger })`
  is the one question, a Promise of true or false drawn by `rcModal` (which gained `cancelText` and `danger`), and
  `askText(...)` the one question that needs words (the salary reopen reason). **The 33 page message functions are
  one-line aliases of appSay** (`cxSay`, `misMessage`, `hrSay`, `rcShowMsg`, `mToast`, ... listed in `SAYERS` of
  `tests/test_messages.py`), each with a last `retry` argument, so no caller changed; a flag-less one (`chSay`,
  `atSay`, `urSay`...) is red when it carries a Retry and dark otherwise. **Every main loader reports a failure as
  "Could not load the ...: <reason>" with Retry** (33 loaders across the pages, `refreshUsers` in the core among
  them); the **45 native `alert`/`confirm`/`prompt` boxes are gone** (Delete, Remove, Withdraw, Replace, Generate,
  Discard / Keep it, each named on the button; a phone sees the app's dialog, not the OS's); **32 message strips left
  `index.html`** with their CSS (`#chMessage`, `#dcMessage`, `#mToast`); the MIS's "Deleted N trips" is an action
  toast whose button is **Undo**, and the "View map" after a close rides the same way; 20-odd silent `catch {}`
  blocks now `console.warn`. **An error nobody caught is told**: `reportUncaught` in the core (`error` and
  `unhandledrejection`), once in five seconds, "Something went wrong: ...", where before a render that threw left
  a half-drawn page and said nothing. **Left as they are, on purpose:** a form's own error line (`dhFormSay`, the
  trip form's `[data-err]`, the pop-ups' `utMessage`/`pwMessage`), `eetSetSignNote` (a progress panel during USB
  signing) and the Pallia status cells, which are state and not news; `dvSay`, which draws the driver pane's empty
  state. **Known and accepted:** `xSay("")` clears every toast on screen, not one page's. Guards in
  `tests/test_messages.py`: no native dialog in any static file, every sayer a one-liner on appSay, no strip in the
  page and no script writing to one, six loaders with Retry, the hook in the core. Checked with Playwright at 1400px
  and 390px: a page message is one green toast; `ask` draws the app's dialog with a red Delete and Cancel answers
  false; a cash-collection load broken with a 500 shows "Could not load the cash collections: ..." with Retry, and
  Retry loads the list; an error thrown on a timer is told once; 36 pages, no native dialog, no console error.
  Suite 1,122.

- [x] **Q-6 Alembic** — **the schema moves by numbered revisions**, `app/migrations/versions/NNNN_what.py`, one straight
  line, and `alembic_version` in the database says which it has. `init_db` calls `app.migrations.upgrade`: **up to date
  is one version read, with no `create_all`, no catalogue walk and no Alembic import** (`tests/test_cold_start.py`
  covers it); behind, the missing revisions run in one transaction under `pg_advisory_xact_lock`, so two instances
  starting together run them once and a failed one leaves the schema as it was. A database **newer** than the code (a
  rollback) is left alone with a warning, so **a revision adds and does not drop what the previous deploy still reads**.
  **0001 is the 59 tables of 24 Dec 2026** and leaves a table that exists exactly as it is. The 56 ALTERs are
  `app/migrations/legacy.py`, frozen: they run once, for a database with tables and no version. **To change the
  schema:** edit the model, `python -m scripts.new_revision "what changed"` (it compares with a throwaway SQLite, never
  the `.env` database), **read the file** (a rename comes out as a drop and an add; NOT NULL on a table with rows needs
  a `server_default`), commit. There is no `alembic.ini` on purpose: a bare `alembic` command cannot reach live.
  Tests: `tests/test_migrations.py` (models and revisions agree) and `tests/test_postgres_migration.py` on a real
  Postgres (a fresh build equals the models, a database like live is adopted with nothing changed, two at once run it
  once). **Found by the Postgres test:** generated on SQLite, a false default is written `0`, which Postgres refuses;
  `render_item` in `env.py` writes `sa.false()`. **Live differs from 0001 in small ways, left as they are and told to
  the user** (its four missing indexes came with 0002): a few NOT NULLs looser; `api_usage_events` with older types and index names and no
  foreign key; and the retired `invoices` and `lrs` tables (dropped by 0015, 30 Dec 2026). **Splitting the suite into parallel parts** makes a few files
  fail with 401 (their fixtures register the first user, which needs a fresh database); in normal order it is green.

- [x] **Row-level security on, for every public table** (24 Dec 2026, at the user's word, between Q-6 and Q-7). Found while
  checking Q-6: Supabase serves the public schema over HTTP (PostgREST is running) and grants its `anon` role every
  table, and 61 of live's 62 had it off, so whoever held the project's public key could read and delete `users`,
  `eee_taxi_driver_files` and the rest. Turned on table by table on live; as `anon` the 129 users read as 0, as the app
  they read as before. **There are no policies on purpose**: the app connects as the tables' owner and its Supabase key is
  the service role, and both pass. `app.migrations.close_tables` closes any open table after every revision, so a new
  table is never left open. Not known: whether anyone ever used the public key. `0002` adds the four indexes live lacked.
- [x] **Q-7 Observability** — **every request has a reference** (`every_answer` in `app/main.py`, outermost: `X-Request-ID`
  and the security headers on every answer, a 429 and a 500 included), on every line it logs. **An error nobody handled**
  is JSON now, "... tell the admin this reference: ab12cd34ef56", and is **in `api_usage_events` with `request_id` and
  `error`** (0003), so the health alarm counts it. `error` is the type and our own line
  (`KeyError in app/services/x.py:412 fill`), **never the message, which can quote what was being saved**. **Admin,
  Health has "Failed requests, last 24 hours"**: Vercel's log is a live tail, so that card is where a reference is looked
  up. **On Vercel a log line is one JSON object** (`json_line`). **Two leaks closed on the way:** loguru's default printed
  every variable's value in a traceback (`diagnose=False` now) and SQLAlchemy quoted the row in its errors
  (`hide_parameters=True`). **Startup refuses the live database with the shipped `AUTH_JWT_SECRET`.** **The salary amounts,
  the lock, health and sync figures are settings** (`app/config.py`, `salary_*` and the block above it), each with the
  figure it had: a new overtime rate is `SALARY_OT_RATE` on Vercel and a redeploy, and reaches every month not yet
  submitted. **The upload caps were left for Q-8**, where the user decides whether they become one. Tests:
  `tests/test_observability.py`. **In a test, make the tables with `init_db()`, never `create_all`** on the shared engine:
  the next revision then finds its column already there.

- [x] **Q-8 Uploads and the master cache** — **every photo and PDF comes in through `app/api/uploads.py`**: `read_upload` /
  `need_upload` size it, open it to see what it is, shrink it and name it; `Kept.store(row, folder, thumb)` keeps it and
  gives back the storage keys to delete after the commit. A new upload endpoint uses these and is a plain `def`, **never
  `async def`**: eight were, and one photo being shrunk held up every other request of the instance
  (`test_an_endpoint_that_takes_a_photo_never_runs_on_the_event_loop`). **One limit, 4 MB** (the user, 24 Dec 2026;
  `MAX_UPLOAD_MB`), where it had been 3, 4 and 5; Vercel refuses over about 4.5, so 5 never worked. The pages that send a
  file as picked (the challan and salary proofs, Documents, the trip's documents) shrink one over the limit first
  (`dcFit`). **Smaller pictures** (the user: "if you feel you can further compress this"), measured on stored files: a PNG is
  tried as a JPEG and as a PNG of 256 colours and the smaller is kept -- a GPS map 1,025 KB to 210, an e-mail screenshot
  65 to 25 with its letters sharp; under 20 KB is left alone; the map the app draws is kept the same way. **In the invoice**
  a JPEG goes in as it is (it was saved again at 92), a 256-colour screenshot without loss (132 KB to 36), and
  `rl_config.useA85 = 0` takes a quarter off every picture. **The masters are read once a request**
  (`Master.read` in `master_rows.py` since Q-18, `masters_cache.parsed_once` until then: copies to every caller, read again
  after a save); a driver's own issues read their job
  cards in one query. Tests: `tests/test_uploads.py`. **Declined by the user (24 Dec 2026: "leave
  them but for future uploads shrink"):** shrinking the 440 MB or so of October and November pictures stored before
  19 Nov. They stay as they are; do not propose it again.

- [x] **Q-9 Rate-card registry** — **a rate card is declared once and everything else is shared.** Each of the six rate
  modules ends in `CARD = CardType(...)` (`app/services/rate_cards.py`: its row in `eee_taxi_rate_card`, its client, the
  model, the seed and how it is read and checked), and `cards()` lists them: `pwc`, `ey`, `mongo`, `capgemini`,
  `dalmia`, `decathlon`. The seed, `read_card`, `card_response` and `save_card` are written once there, and **no other
  module writes a rate row** (`test_only_the_registry_writes_a_rate_card`). **One address**, `GET|PUT
  /api/eee-taxi/rate-cards/{key}` (`app/api/rate_cards.py`); the six old ones still answer for a page left open
  (`FORMER`), and `app/api/ey_rates.py` is gone.
  **Every save keeps a line of history** (`eee_taxi_rate_card_changes`, revision 0004: who, when, each figure before
  and after, and the whole card), written in the save's own transaction, read from **Change history** on each rate page
  (`GET .../{key}/history`, See on Rate cards). It begins on 24 Dec 2026; earlier saves were never kept.
  **One fare dispatcher**, `ENGINES` in `eee_taxi_mis_fares.py`: `quote(db, trip)` prices any of the six and
  `fill_fare` fills a trip saved without a fare. Capgemini's rule left the router and the browser (`misCapgeminiFare` is
  gone; the form asks `/mis/quote` as for the others), MongoDB's left the uploader. **MongoDB is `fills=False`**: its trip
  without a fare may be a no-show and a save must never bill it. **On the form, two things follow from Capgemini joining
  the others:** a fare the card filled clears when the card can no longer price the trip (75 km), and editing a saved trip
  whose fare is the card's own follows the kms; a fare typed over is kept, as before. Checked against the code before it,
  all 2,686 golden trips five ways each: not one fare moved.
  **A live fault found by pressing the buttons, and fixed: Edit did nothing on five of the six rate pages from 18 to
  24 Dec 2026** (EY, MongoDB, Capgemini, Dalmia, Decathlon). They took "a password is there" to mean "being edited", and
  since the masters lost theirs it was always empty; the PWC client import was refused for the same reason. No test saw
  it, because they save through the API. A master now goes by its own `editing` flag, `mstUnlock` is gone, and the guard is
  `test_a_master_is_being_edited_by_its_own_flag_and_never_by_a_password`. **The lesson: check a page by pressing its
  own buttons, not by calling its functions or its API.**
  **What a new client still needs in code:** its rate module with a `CARD`, its pricing rule in `ENGINES` and its form on
  the Masters page. The row, seed, address, rights, dashboard cards and history come with the registry; the earlier
  promise that "a new client becomes data" was too much, as every card so far prices by a different rule.
  **Tests run in parts:** `python -m scripts.run_tests` runs every file once over 4 processes, each with a database of
  its own, in about a minute. **When different tests fail each time with a `MemoryError`, the PC is out of memory** (Chrome
  and VS Code took all but 1.6 GB on 24 Dec 2026), not the code: `--parts 2`.

- [x] **Q-10 MIS header** — **the first trip is 385px down the page and not 1,193** (702 and not 2,483 on a phone), in
  two rows where there were six toolbars. The page is on the `pg-*` head: **Overview** (the month's cards, with Year, Month and their Get
  data) and **Trips** (one asking row: period chips, dates, clients, search, Get data; then the six lists as one line of
  tabs with Fare and Revenue at its end; then the count, page turning, Summary, Edit, Delete and the red bin). **New
  trip** is the one primary button; **the three uploads, Download Excel, Desk table and Full sheet are in the "..."
  menu**. Both Get data buttons stay (the user, 24 Dec 2026).
  **Each tab reads only its own figures, and only while it is on screen** (`misTab`, `misLoadTab`, `_mis.have`):
  opening the page or saving a trip used to add up the month's dashboard every time as well. `misReload` clears both and
  reads the one on screen. The tab last open is kept (`misPrefs.tab`); the first time it is Trips for whoever has Add
  and Overview for a reader. A reader is offered no New trip and no upload.
  **The Dispatcher box is gone from the page**: the name an MMT or MongoDB upload goes in under is asked in "Check before
  uploading" (`[data-uploader]`), filled with whoever is signed in, and an upload cannot go without one.
  **A fault found and fixed: since 23 Dec 2026 a rate card's figure (Masters) and a Top clients row (home) opened the
  MIS on everybody's trips.** They ticked the client, and since that day a tick waits for Get data. The click is the
  asking now (`misOpenFor`, `misWant`): that client alone, in the dates the figure counted.
  Guards: `test_the_mis_header_is_two_rows_and_each_tab_reads_only_its_own` and
  `test_a_clients_figure_opens_that_clients_trips`. Checked with Playwright at 1366px and 390px by pressing every button.
  **My readings, not confirmed:** the lists' tabs are one line and not tiles; the page turner above the table shows only
  when there is a second page.
  **The two tabs lasted one evening** (the user, the same day: "naah i didnt like a separate dashboard (overview) and data
  tabs"). The page is the trips alone; the figures are Reports, Business dashboard, below. `misTab`, `misLoadTab`,
  `misLoadDash`, `misReload` and `_mis.have` are gone; `/mis/dashboard` still answers and no page calls it.
  **Six cards over the list, the same evening** (the user, on the bare line of Fare and Revenue Q-10 had left at the end of
  the tabs: "i would love to see bigger numbers in card ... date filter and filter button should be visible more ... No need
  of Fare and Reveneue as both look same. Show Cards a Trips, KMs, Run Duration Fare , Daily Rental , Total"). `misSumCards`
  draws **Trips, Kms, Run duration, Fare, Daily Rental, Total** (`#misSums`, `pgCards`) under the asking row, which is a
  panel of its own with taller controls, bold dates and a blue Get data. They follow the dates, clients, search and
  column filters, never the list that is open, and ride on the list's own request (`summary`: `run_minutes`,
  `run_trips`, `km_trips` are new). **The money is Trip Fare**, before GST, MCD, parking and toll, as every other page
  counts it: **Total = Fare + Daily Rental**, rounded so the three add up on screen; Part time is inside Fare and named
  under it; **a Maintenance run is in neither and the Total says how much was left out**. Total Trip Fare (the old Revenue)
  is still in the Summary and the Excel. **Run duration** is Trip Duration added up, and what an old sheet left in that
  column ("#VALUE!", a date, a time with AM, some 140 live rows) is skipped; the durations are grouped before they are
  added (`_run_duration`), because reading them trip by trip took 3.5 s more for a year. (Get data's look is the filter
  band's since Q-12.) Tests `tests/test_mis_cards.py`,
  `test_the_mis_adds_its_trips_up_in_six_cards`. **My readings, not confirmed:** Part time belongs in Fare; an Uber or
  Rapido day is one trip on the card, as in the list, and has no kms or duration; the cards are figures and not filters.

- [x] **Reports, a module of its own, and the Business dashboard** (24 Dec 2026, asked for between Q-10 and Q-11; its own
  section follows this list).

- [x] **Q-11 Page standard** — **every list of the app is drawn by `pgRender`**: Khata, Branch expenses, IN/OUT, Uniform &
  Kit, Spares, Job cards and Issues, Challans, Day report, Driver Revenue, the Vehicle, Driver and Attendance masters,
  Health, Cash Collection, the Debit Credit pages, the cash report, Salary, Attendance, Driver Hiring, Users, User Rights,
  Documents and its History, and the MIS (two tables, `misDesk` and `misSheet`; the server still filters and sorts them).
  **Every one has Columns... in its "..." menu**, the same buttons on its rows and the same cards on a phone. What was
  drawn by hand is deleted, with about 250 lines of CSS nothing used any more.
  **The cash report is a file of its own**, `eee_cash_report.js` (prefix `cxd`), with Get data like every other page; so has
  Documents' History. Salary went to six
  cards with the rest in a list under them, and **the user undid that the next day**: see the cards in the salary section.
  **Faults that were live, found by pressing the buttons, and fixed:** Columns... on Challans and six other lists moved
  the headings and left the figures where they were, so a figure stood under another column's name; Clear filters on Job
  cards and Issues named a function nobody had written; Branch expenses opened under the Khata book's title; the photo
  buttons of the phone's forms had lost their size since Q-5, because **half a CSS rule left behind makes the browser drop
  the rule after it, without a word**; a minus stood after the rupee sign. Each has a guard at the end of
  `tests/test_pg_standard.py`.
  **How it was checked:** each list's headings held against its cells, filtered, sorted, cleared, its columns hidden, moved
  and reset, at 1400px and 390px; then every page's picture before and after, side by side.

- [x] **Q-12 The filter band** (25 Dec 2026) — **one dark strip under the title of every page that reads by date, saying what
  period the page is showing and asking for another.** The user, on a screenshot of the live Salary page: "at every place your
  filters date range, last month, this month and get data button this isnt shown very prominently ... user can get an idea like
  this is the last month data that is shown and i can filter from here", "cant you use filter symbols". Five samples were
  drawn and he took **C, the dark band** ("i can go with C"); and "did u execute the C how directly going to 12": **C and Q-12
  are the same job**. Seven patterns of dates stood in seven places before it: in the title, under the cards, a month list.
  **Code: `app/static/pg_band.js`.** A page writes `<div class="pg-band" id="xBand">` with its date boxes, its own
  server-side choices and one `.get-data` button, and calls `pgBand("#xBand", { boxes, quick, shown, load, ... })`; the comment
  over `pgBand` is the reference. `pgBandSet` puts a period in the boxes, `pgBandStart` / `pgBandLast` / `pgBandEnd` go round a
  read (the number says whether a later one has begun, so a slow old answer never replaces a new one). **The rules it keeps:**
  - **What is named on the left is what the page has loaded, never what is typed** (`shown()` reads the page's state). While
    something waits, Get data is **orange** with "You picked ... The page still shows ... Press Get data."
  - **A quick choice and an arrow are the press and read at once**; a date typed, a client ticked or a word searched waits.
    The arrows go to the day, the month or as many days beside; nothing after today, but on the MIS, which plans ahead.
  - **It holds what the server is asked for.** What only narrows the rows already here stays in `.pg-filters` over the list.
  - **It stands over the figures and stays on screen** while the page scrolls. On a phone it is one line with a **Filter**
    button that opens the rest; the phone's Back closes it first.
  - **A download is of the period on the page**, not of dates typed and not read (Cash Collection, Driver Revenue, Day report).
  - The period is said once: the titles and the cards no longer repeat it.
  On it: the MIS, Salary, Attendance, Challans, Driver Revenue, Day report, Branch expenses, Job cards, Khata, the four Debit
  Credit pages, Cash Collection, the cash report, Documents and its History, Invoice History, Tally, the API Dashboard. The
  Business dashboard wears the same dark head over its strip of months. **Salary opens with its month read** (it opened empty).
  The phone's Cash Collection and Debit Credit had a period system of their own (chips, a year and month sheet, hidden boxes);
  it is gone and the band stands there with its quick choices always out and a **Dates** button.
  **Not on it, on purpose:** the home (its chips), Fleet's "Trail for" day (his word: Fleet is left as it is), the Vehicle and
  Driver masters (no dates: his rule), every date inside a form.
  **Tests:** `tests/test_page_band.py`: the periods in Node, and the guard that **no date filter stands outside a band**.
  A new page that reads by date adds itself to `BANDS` there. **My readings, not confirmed:** the pages open on the periods
  they opened on before; a date after today is taken as today; a second date before the first moves the first with it.

- [x] **Q-13 The trip form remembers** (25 Dec 2026) — **a booking is picked and not typed again.** Counted first, read only, on
  the 679 trips typed since 8 Dec: the same route comes twice running **once in seventy**, while **6 in 10 addresses and
  guests are ones that client has had before**, and a known address was in the zone it always had 96 times in 100. So
  what is remembered is each client's places and guests, and "the last route" is only the button.
  - **Guest Name, Pickup Address and Drop Location offer the client's own** as they are typed or reached: the guest's own
    places first ("This guest"), then the most used, each with its zone and how often. Anything can still be typed.
  - **An empty zone is filled from the address** and says so; one a person chose is never changed, and the form says when the
    address looks like another. On a new form that starts from another booking the zones follow the addresses. The zones
    themselves are the client's rate card's (the next entry).
  - **Company Name still opens blank**; the five clients the person booked lately stand first in it.
  - **Repeat last trip** (or **R**) beside New trip: the person's last booking again, with the DS number, driver and cab empty.
  - **Code:** `app/services/eee_taxi_mis_memory.py`, `GET /mis/places?company=`, `POST /mis/zone` (in the body, so a guest's
    address is in no log), `mine` on `/mis/lookups`, `app/static/eee_mis_places.js` (prefix `mp`). A client's memory is its
    latest 1,000 trips of 120 days, 5 to 14 KB, read once a visit; what is booked joins it at once.
  - **`guess_zone` knows localities** (`ZONE_PLACES`: Cyber City, Paschim Vihar, Terminal 1D), used only when nothing else in the
    address names a city and only when they agree on one. Over every trip since October: right 10,309 to 13,813, wrong 1,227
    to 933. The MMT and MongoDB uploads fill an empty zone by it too. Aerocity, Mahipalpur and a bare sector are left out
    on purpose: they are filed under several zones.
  - **One cab box for the whole app (30 Dec 2026).** The user: "at all places where we use drop down to select cab remove the model name from that list just show number, show model uneditable from the reference of selected cab ... make the list searchable list same like IN/OUT". `cabPick(input, { cabs, model, free, enabled })`, `cabPicked`, `cabPickSet`, `cabPickMarkup` and `cabMatches` in `eee_driver_pick.js`, on `listPick`: "3509", "GD3509" or "HR26GD" lists the cabs holding it, the ones ending in it first; a line is the number alone with a tag (IN/OUT's charge, "with RAM" on a rental cab another driver has, which cannot be picked), and the make goes to a read-only **Model** box beside. On it: IN/OUT, a job card and an issue, Rental, the Driver master's rental cab, the trip form's Cab No (a hired cab is typed, no list; no Model box, the form has Model Name for the clients that need it), Challans (free: a cab since sold stays typed) and the driver's own issue form. Cash Collection's, the kit issue's and the Khata line's vehicle are typed boxes with no list and were left. Guard: `test_every_cab_is_picked_from_the_one_searchable_box`.
- **One list under every box that offers**, `listPick` in `eee_driver_pick.js`; the driver box is built on it. It opens upwards near
    the foot of a pop-up. **A fault it carried on every page, fixed:** the last letter of a driver's full name brought the whole
    list back, so arrow and Enter took the first driver of the master and not the one typed.
  - Tests: `tests/test_eee_taxi_mis_memory.py`. **My readings, not confirmed:** what is remembered is the client's, from every
    dispatcher's trips and uploads, while Repeat and the clients on top are the person's own.
  - **"Save & add another" is gone from the New trip form** (the user, 25 Dec 2026: "i dont think we need save and add another do
    we , user can just press save or cancel , for next he will agaon click new trip"). The drop it carried into the next trip
    was right 1 time in 4 (80 of 348). For several trips of a later day, New trip opens on the one day the page shows.

- [x] **A trip's zones are the ones its client's rate master names** (25 Dec 2026, asked for between Q-13 and Q-14; the user:
  "make sure where there is rate master zone is from the mentioned zone in master because rate is going to be calculated on
  master"). The form used to offer the MIS's own nine zones to every client but Dalmia, so a MongoDB trip was filed under
  "Ghaziabad", which its list does not have, and Decathlon's "Ghaziabad is billed as Noida" stood in the code.
  - **The five cards that price by the zone:** PWC, MongoDB, Capgemini, Dalmia, Decathlon. Each has `trip_zones()` (`CardZone`:
    the name, how it is billed, the places it stands for) and `by_zone` on its `Engine`, the Trip Types whose fare goes by
    it. **A new card that prices by the zone needs those two and nothing else.** EY's names no zones, and a client without a
    card has none to name: those keep the MIS's.
  - **The form offers them with how each is billed** ("Rs 1,445", "billed as Noida"), and the zone filled in from an address,
    by the form, the server and the MongoDB upload, is the card's own name for it (`zone_on_card`). A zone added on a master
    is offered at the next opening of the MIS. **A typed zone is never rewritten by the server and never refused**, since a
    cab is booked at any hour: the form says "Not on ...'s rate card", and only where the fare goes by the zone.
  - **"Also covers"** (`covers`) on MongoDB's zones and Decathlon's airport rows: the other places billed on that row, commas
    between. A place on two rows is refused (`settle_covers`). Decathlon's airport rows are added and removed on the master.
    A card saved before that day has no `covers` and starts with its module's `COVERS` until somebody saves it.
  - **MongoDB's fare is told under Trip Fare and never filled in**: its trip without a fare is a cab no guest boarded.
  - **Code:** `eee_taxi_mis_zones.py` (the block "The zones of a client's rate card"), `read_cards` in `rate_cards.py` (all six in
    one query, at the start of every MIS request), `zones_by_client` and `zone_rules` on `/mis/lookups`, `mpZones`,
    `mpNamed`, `mpZoneControls` and `mpClient` in `eee_mis_places.js`. Tests: `tests/test_eee_taxi_mis_card_zones.py`.
  - **Faults found by pressing the buttons, and fixed.** A fare one client's card had filled in stayed when the client was
    changed (Capgemini's 1,200 on another's trip): `misUnquote`. "Ghz" and "Gazaiabad" missed Capgemini's flat fare:
    `ZONE_ALIASES`. **On every master, Edit pressed before the page had finished loading lost what was typed**, and
    leaving PWC's rates, Cost centres or Client entities while editing threw the edit away without a word: all eight read
    through `mstRead` in `eee_rates.js` now, and a new master does too. A saved card that breaks its own rules is left out
    with an error in the log, so that the other clients' trips go on.
  - **My readings, not confirmed:** what the rows cover to begin with, read off the trips billed since 1 October (Noida, Greater
    Noida and Ghaziabad at MongoDB's 1,445, 256 of 260; Faridabad and Bahadurgarh at its NCR (Ex UP), 68 of 69); trips
    booked before that day keep the zones they have.

- [x] **Q-14 One driver, one cab** (25 Dec 2026) — **a driver or a cab is picked on the Overview of its master, and that
  Overview becomes their dashboard**: what stands now, the month, and a card for each page that holds something on them.
  A tile, a box or a card pressed opens its page on that one alone. Until then each page was opened by itself and the driver
  typed in again.
  - **It began the same morning as links**: a name in every list opened a small card. The user: "do you think it is the right
    place to show that in MIS", "isnt masters and home enough ?", then "what if instead of home the driver and vehicle master
    overview behaves like that user pics a driver and dashboard gives a details related to driver at all pages analysis". Three
    pictures were drawn (`data/design/pick-a-driver.png`, `driver-dashboard.png`, `cab-dashboard.png`) and he said go.
    **So: a name or a cab's number in a list is plain words** (`abDriver`, `abCab` and the card are gone), **Home has no box**,
    and on the MIS a click on a row still only ticks it.
  - **Where one is picked:** the dark strip over the Overview of the Driver master (`#dmOne`) and of the Vehicle master
    (`#vmOne`), a box that searches the master; "All drivers" / "All cabs" goes back to the team. Also the **Dashboard** button
    of a row's details, a ranked cab of the fleet's Overview, the name on Driver Hiring, and the Cab now and Driver now tiles,
    which open the other master on that one.
  - **A driver:** six tiles of now (Duty today, Cab now, Cash not handed in, To come off the salary, Documents, Job cards);
    the month's revenue against the same days of the month before; eight boxes (place in the team, trips, km, days worked,
    earned an hour, hours on trips, challans, debits and credits); cards (Revenue day by day, Who they drove for, Attendance,
    Salary so far, Cash, Debits and credits, Challans, Cabs and kit). **A cab:** Where it is, Driver now, Charge, Documents,
    Challans not paid, Job cards; place in the fleet, trips, km, days it ran, earned a km, drivers, repairs, challans; Revenue
    day by day, Who it drove for, Who drove it, Documents, Challans, Repairs and spares.
  - **A strip of twelve months**: a month pressed is the asking, read once a visit, and the address takes it
    (`#eee-rates/drivers?driver=EEED/VK/0245&month=2026-11`), so Back, a refresh and a link sent to somebody keep to it. A
    figure of a month opens its page on that month (`pgWhoDays`, `pgBandMonth`); Salary opens on the month asked for.
  - **Whose money it is:** what a driver earned is the **Trip Fare under their Driver ID**, the salary sheet's own figure
    (`fare_by_driver`) and what Trip MIS adds up when it is opened on them. What a cab earned is the **company's income**: no
    run to the workshop, and a day on Uber names no cab.
  - **Attendance and Salary so far ask Truein**, in a request of their own, and only for whoever may see Attendance or
    Salary. They are the salary sheet's own code run on that one row (`eee_taxi_salary_live.py`), so the card's lines add up
    to the sheet's Net pay; a submitted month shows the kept sheet. **No second calculation of pay anywhere.**
  - **Rights:** `/about/driver...` needs See on the Driver master, `/about/cab...` See on the Vehicle master or Maintenance,
    Master. **A page the user may not see gets no tile, no card and no link, and is not read.** A part that cannot be read
    says "Not read" or "Could not be read" and the rest is drawn (`FAILED`). Nothing is asked until one is picked, and the
    answer for one picked earlier is dropped.
  - **Code:** `app/services/eee_taxi_about.py` (now), `eee_taxi_about_month.py` (a month and the year's strip),
    `eee_taxi_salary_live.py`, `app/api/eee_taxi_about.py` (`GET /api/eee-taxi/about/driver`, `/driver/month`,
    `/driver/attendance`, `/cab`, `/cab/month`); `app/static/eee_about.js` (picks and reads, prefix `ab`),
    `eee_about_cards.js` (draws, and touches no element, so the tests run it in Node), `eee_about.css`; "One driver or one cab
    alone" at the end of `pg_band.js`. `driver=` and `cab=` are taken by `/mis` (list, values, summary, export),
    `/driver-entries`, `/cash-collections`, `/challans` and `/maint`.
  - **For a new page:** one with a band has `only` in its spec, calls `pgBandFor` when it opens and `pgBandAsk` in its loader;
    one without puts the ID in its search box (`pgFindFor`). A new tile or card is a function in `eee_about_cards.js` that
    links with `abMore` / `abGo` and shows only with `v.can(page)`; its figure is a part in the service, read by right.
  - **Faults found by pressing the buttons, and fixed:** on the two masters neither Overview nor Data looked picked
    (`mstShow` took `.on` off every button of the pane; it keeps to `[data-mst]` now); the name on Driver Hiring opened the
    master's Overview and not the driver; Back only hid a pop-up drawn for the occasion and never took it away; Fleet's map
    stayed grey when it was drawn while another page was open; the two masters' details opened at their foot.
  - **The lesson: every page file shares one scope.** `abRow` was declared in two files and the second silently replaced the
    first. A new top-level name is searched for in `app/static` before it is used.
  - **On live the day it shipped:** no salary month is submitted, there are no job cards, gate entries or copies of cab
    documents, and the tracker's day table begins on 15 Dec 2026, so those cards start empty. The masters are open to 13
    accounts (4 admins, 3 HR, 2 directors, 4 office staff); the 14 dispatchers see no dashboard until See is ticked for them.
    The three reads were not timed on live.
  - Tests: `tests/test_eee_taxi_about.py`, `tests/test_driver_and_cab_links.py`, `tests/test_driver_and_cab_dashboards.py`.
    **My readings, not confirmed:** a trip with a driver's name and no Driver ID is nobody's here, though Driver Revenue places
    it by the name; a cab's documents read "In order" only when every date is typed; the tracker's km stand for a month only
    when it has every day of it, else the km typed in the trips; "Hours on trips" where the picture had Truein hours; a
    ranked cab and the name on Driver Hiring open the dashboard; a client card lists six.

- [x] **Q-15 Masters** (25 Dec 2026) — **a master is read when it is shown, and that is one request.** Until then opening
  the Masters page read all eleven masters and then their figures, thirteen requests, whichever one was wanted (`switchTab`
  called every loader), and two of them were refused (403) to whoever saw one master alone.
  - **`mstShow(which)` reads the master it shows** (`MST_LOADS` in `eee_rates.js`, one loader a `data-mst`), each time it is
    shown; `switchTab("eee-rates")` only hides the buttons by right (`mstRights`). Whoever opens the pane names the master:
    `shellMaster` for a master of its own, `mstShow("vehicles")` for Maintenance's. **A new master is a line in `MST_LOADS`**;
    the test refuses a `data-mst` without one.
  - **What was a second request rides on the first.** A rate card, Client entities and Cost centres are asked with
    `?figures=1` and their strip of four figures comes in the reply (`beside` and `figures(db, part)` in
    `eee_taxi_masters_summary.py`; `mstRead` hands it to `mstDashTake`, which lays one master's part over what is kept of
    the others). The vehicle master is asked with `?full=1&overview=1` (`_overview_beside`). **The master is every
    account's and its figures are not**: they are added only for whoever sees a master (`MASTER_PAGES`, `VEHICLE_PAGES` in
    `eee_rights.py`, the rules of the two old addresses), and one that cannot be read is logged and left out, so a master
    never waits on its figures. A rate card's figures are one query of that client's trips, where the summary read every
    master to draw one strip.
  - `GET /masters/summary` and `GET /vehicles/overview` still answer, for a page left open in someone's browser; no page
    asks them.
  - **The lists behind the trip form are kept ten minutes** (`misLookupsFresh`, `MIS_LOOKUPS_KEEP_MS`; until then every
    opening of the MIS read `/mis/lookups`) and **let go when a master is saved in this browser** (`misLookupsDrop`: the six
    rate cards through `mstDashSaved`, the vehicle master, the driver master and its Truein sync), so a zone, a cab or a
    driver added is offered at the next opening. Ten minutes is how often today's punches are copied from Truein; what
    another person changes reaches a dispatcher within that.
  - **A read that worked clears nobody's message.** `vmLoad`, `dmLoad` and `amLoad` cleared every message on the page, so
    one read wiped the word that another could not be read (a master and the dashboard beside it, since Q-14). Retry
    takes its own message away, so nothing needs clearing.
  - **A dashboard's tile to the other master is an ordinary page open** (`abGo`). It was opened in place because opening
    the Masters page read everything; now it reads that master alone, and where a cab is comes afresh.
  - Checked by pressing, at 1400px and 390px: each of the six pages and the five other rate cards made one request with
    its strip drawn; Edit and Save on a card; the other client's entities; a cab picked; its tile to the driver master, and
    Back; Maintenance, Master; the MIS read its lists once, not again a minute later, and again after a card was saved; an
    account with the driver master alone made one request and was refused nothing.
  - Tests: `tests/test_masters_one_request.py`. **My readings, not confirmed:** ten minutes; a master is read again every
    time it is shown and never kept, so that what is on screen is what is saved; the vehicle master's two reads side by side
    became one longer one. **Not measured on live.**
  - **The ten minutes are the user's to decide, later** (25 Dec 2026, asked "why so", then "may be later"). Measured on
    live that day, read only: the lists are asked for 55 to 80 times a day by 8 to 10 people, about a quarter of a second
    each, so keeping them saves perhaps half of that, some ten seconds of server time a day, while a zone, a cab or a
    driver changed by somebody else reaches a dispatcher's form up to ten minutes late. My recommendation was to read
    them at every opening again; **it is not done: `MIS_LOOKUPS_KEEP_MS` stays as it is until the user says.**

- [x] **Q-16 Phone cards** (25 Dec 2026) — **on a phone a list is cards, and five pages still showed tables cut off at
  the right edge.** The cash report gave a driver's name, mobile and days with every figure off the screen; the Day
  report and Driver Revenue the same. Each is now the standard card of `pgRender` at 760px and less (`body.m-on`); on a
  computer nothing moved.
  - **Cash Pending:** the Cash report (`#cxdList`, `cxdCard` in `eee_cash_report.js`) is the driver with their ID, mobile
    and days, what is pending on the right in its colour, and a line a client with what was to collect and collected (a
    client's own pending only where the card adds up several); By day gives a card a line. Outstanding by driver
    (`#dcOwedList`) says what is outstanding, where it stands and the platforms it is made of. The entries at the foot
    were the phone's own cards already (`mCards`).
  - **Challans** (`CH_CARD`, `chCardActs`): the card had the number, the cab and one Edit button. It now says the day of
    the offence, the offence and place, the driver, the debit month and what there is to fix, and carries what the row
    offers: **Mark paid**, or **Open proof** and **Mark not paid**, then Edit.
  - **Day report:** Revenue by client (`#dyClientList`; a card pressed still shows that client's drivers alone) and Drivers
    (`#dyList`, `DY_DRIVER_CARD`): team and shift, the trips and each stream, the attendance and hours, the note, and the
    day's revenue with earnings an hour in its colour.
  - **Driver Revenue** (`#drList`, `DR_CARD`): a row of the sheet is a card, a day of a driver or their total of the
    period: the three streams, the hours, the revenue and what it comes to an hour. **The 28 columns are the computer's
    and the Excel's**; a phone shows the figures that are read.
  - **Attendance master:** a branch with its locations and radius, a shift with its times, hours and offs, by the
    columns' own `card` roles, each with Edit and Delete.
  - **What a list needs to be cards:** a `.pg-list` beside its table, no `pg-sheet` on its body, `list:` in its view and
    the card's parts (`main`, `meta`, `line`, `side`, `note`, `cardActs`, or `card:` on the columns). `CARDS` in
    `tests/test_phone_cards.py` names these eight lists, and the test draws each card in Node with the page's own code.
  - **Still tables on a phone, on purpose** (`pg-sheet`, they scroll sideways): the MIS's trips, summary and bin, the
    Salary sheet, the Attendance grid and the kit a driver holds. Cash Collection's and Debit Credit's entries are the
    phone's own cards.
  - Checked by pressing, at 390px and 1400px against a throwaway database: on the phone no table of the five pages runs
    off the screen and no page slides sideways; By day and the search on the cash report; Mark paid and Edit on a challan;
    a client's card pressed and pressed again; the next hundred cards and the total per driver on Driver Revenue; a branch
    and a shift added, opened and deleted from their cards. On a computer each list is still its table.
  - **My readings, not confirmed:** Driver Revenue's sheet is cards on a phone although it is a sheet (the plan named it,
    and the Excel is one press away); a phone's cards are not sorted or filtered by column, as on every other list (the
    chips and the search still narrow them); no total card, since the cards over the list say the totals; Mark paid shows
    to everyone on the card, as it does on the row, and the server refuses whoever may not.

- [x] **Q-17 Access and copy** (25 Dec 2026) — **what deletes says Delete, a label reaches its box, the keyboard shows
  where it is, and a card says figures and not sentences.** The user: "Q17 Delete not remove , also chck there is lots and
  lots of unnceesary explanations on cards and pages. remove that too".
  - **One verb, Delete**: on the button, in the question ("Delete this ...?" with a red **Delete**) and in the message
    after ("... deleted."), on some thirty pages and in the server's own refusals. **Three things still say Remove,
    because nothing is deleted there:** *Remove from pipeline* (the trip stays in the MIS), Remove / Replace in the challan
    upload's check (the row is left out of the upload) and Remove / Undo in the invoice review (the trip is left out of
    the run); the Truein sync still reports "N removed". **A punch HR deletes is still only marked** and stays on the
    record, struck through: the word on the button changed, not the rule. Function names, routes and fields keep
    `remove`.
  - **A card keeps its label, its figure and at most one short line of figures or of state** ("15 entries", "24 with no
    proof attached", "On the whole month only"). **A sentence that only explains is gone from the page**; what somebody
    needs once is behind the page's "i": Salary's missed punch-out and HR grants, the Business dashboard's Shift-press
    and sorting, Cash Pending's signs and why Daily Rental is left out, the masters' Needs someone, the vehicle master's
    No signal / At the hub / Not run this month. The lines under the Overviews' headings are empty, and the empty
    `<p class="dash-sub"></p>` stays: it holds the gap under the heading. **Every Salary card stays**; only their notes
    went. On the older pages (Invoices, Invoice History, Tally, the three masters' own headers, the Pallia signing and
    Verification pages, the API Dashboard) a description went and the one instruction somebody needs stayed (Tally's
    menu paths, "Only 1-page PDFs can be signed", "Each lookup may incur a Surepass charge"). **Left as they were:** Fleet
    (his word), the driver's and the cab's dashboards (approved from pictures), the driver's own app, Health, a form's
    own hints and the rate cards' notes beside their boxes.
  - **Labels:** every label of `index.html` is `for` its box (33 were loose: sign-in, the invoice run, the PWC card's 16
    boxes as `rcBox_<key>`, the PIN dialogs, the Users pop-up); a group's heading names its group (`aria-labelledby`);
    a box drawn in a row has an `aria-label`; the app's question dialog (`rcModal`) ties each label to its box by an id
    of the dialog's own. Only the six hidden file boxes behind their buttons have no name.
  - **Focus:** the eleven `outline: none` of `shell.css` are gone, so the home's tiles, cards, rows and chips show the
    app's one ring under the Tab key; the dark rail menu and the dark band have a white one.
  - **A word beside a colour:** the red Deactive name on the MIS looks as it did (his word of 17 Dec 2026) and carries a
    hidden "(Deactive)"; a day of the driver's calendar says its state in its tooltip. Fleet's status, the document bars
    and the attendance grid already had words.
  - **Challans:** **Add challan** is a button beside Upload Excel list (it was in the "..." menu), and both show only
    with the Add right. On a phone the two share the first row and the "i" and the menu stand under them.
  - **A fault found by measuring, and fixed:** the hidden word is absolutely placed, so it hung off the card that holds
    the table and on a phone that card slid sideways by fifty pixels; `.mis-deactive` is `position:relative`. The seed
    had no Deactive driver on screen, so no walk of the pages saw it: **a new hidden word is measured in a table.**
  - Checked by pressing, at 1400px and 390px against a throwaway database: a press on the word Email at sign-in puts the
    cursor in its box; 26 stops of the Tab key on the home each show a ring, and so do a module's squares and the
    account menu; Add challan opens the form; Delete in the challan's form, on a row of Cash Collection and of Debit
    Credit and on the phone's cards asks "Delete ...?" with a red Delete, Cancel keeps the row and Delete takes it; no
    page of 46 says Remove on a button at rest, has a box without a name, slides sideways or logs an error.
  - Tests: `tests/test_copy_and_access.py`. In a check script, an expression handed to `page.evaluate` that returns a
    Promise is waited on for ever (`askText(...)`): wrap it in a function that returns nothing.
  - **My readings, not confirmed:** which sentences were unnecessary; the older pages were trimmed although their layout
    is to be left alone; a reader of Challans is offered neither adding button (Upload showed to everyone before); the
    button on a punch says Delete though the punch is kept; on a computer a deleted Debit Credit or Cash Collection row
    simply goes, with no message, as before (the phone says "Deleted."). **Not done:** keeping the Tab key inside an open
    pop-up, which the review also named.

- [x] **Q-18 Masters as tables** (25 Dec 2026) — **a cab and a driver are rows of tables of their own, and a save writes
  the one that changed.** Until then each master was one JSON value and every save wrote the whole list back, so whoever
  saved last put back what their page had been showing: an edit of one cab undid, without a word, what somebody else,
  the hub gate or the copy from Truein had changed since that page was opened.
  - **Tables** `eee_taxi_vehicles` (key `vehicle_no`) and `eee_taxi_drivers` (key `driver_id`, the row's own id, not
    the Truein ID), revision **0005**: a column a field of `VehicleRow` / `DriverRow`, `position` for the list's order,
    who and when. The revision **copies the two lists and leaves them exactly as they were**, and nothing in a list can
    stop it (a text is cut to its column, a number out of its range takes the usual one, an entry with no key or with a
    key met before is left out), because a revision that fails stops every start of the app.
  - **`app/services/master_rows.py` is the only code that touches the two tables.** `VEHICLES` and `DRIVERS` are each a
    `Master`: `read(db)` (once a transaction, a copy to every caller; `masters_cache.py` is gone), `count(db)`,
    `write(db, before, after, editor)` and `changed(rows, changes)`. **A write is the difference**: rows that left are
    deleted, new ones added, and of a row in both only the columns that differ from `before`, so `before` may be minutes
    old, as the Truein copy's is. **One save of a master at a time** (`_turn`: a lock on the master's one record, held to
    the end of the transaction), so the same driver is never added twice by two copies at once. `get_vehicle_rows`,
    `save_driver_rows` and the rest keep their names and hand out the same rows; no caller changed.
  - **The pages send one row**: `POST` and `PUT /vehicles/rows`, `DELETE /vehicles/rows/{plate}`, and the same under
    `/drivers/rows` (`vmSaveRow`, `dmSaveRow`); a corrected plate keeps its place (`was`). A refusal is a 409 in words:
    "... is already in the vehicle master.", "... is no longer in the vehicle master: it was deleted since this page was
    opened. Refresh the page." **Only the CSV import sends the whole list** (`PUT /vehicles`), and asks first ("Replace
    all 90 vehicles with the 2 in this file?"); a page left open from before the change still may.
  - **An edit says what the page showed** (`seen`, the row as it stood when the form opened), and only the fields that
    differ from it are written (`Master._theirs`): a page open since the morning does not put back, **on the same cab**,
    the availability the gate has changed since, nor on a driver the status Truein has. Added the same evening, after
    the review that followed found that the page's whole row still went in (my test had two people on two cabs, never
    on one). A page opened before that sends no `seen` and its whole row is kept, as it was.
  - **Rights follow the tick at last**: adding a row needs Add, deleting one Delete, editing Edit, and a whole list that
    leaves a row out needs Delete as well, one that brings a new row Add. Until then every change of a master needed
    Edit alone, whatever it did. On live only the 4 admins have Edit on a master, so nobody lost anything.
  - **The gate writes one column of one cab** (`set_availability`). **The copy from Truein writes what Truein changed**
    and holds no database session while it asks Truein (it held one through the call).
  - **The old JSON list is still written** on the master's record (`rows`, now `deferred`, so reading the record for
    today's punches no longer drags the list with it), so that the code of before Q-18 can be put back by a push with
    nothing lost. Nothing reads it. `python -m scripts.check_masters` (read only) says whether it equals the table.
    **To drop it one day:** stop writing it in `Master.write`, then a revision that drops the two `rows` columns.
  - **A fault found by pressing the buttons, and fixed: the row form of every master closed before its save had
    answered** (`mstRowForm` did not wait for `onSave`), so a refusal came up as "Something went wrong: ..." with what
    was typed gone. It waits now, stays open and gives the reason under the boxes. The question before a delete
    (`mstConfirmDelete`, the Attendance master's too) no longer says "The row is deleted when you save the master": it is
    deleted at once, and the button is red.
  - **No foreign keys, on purpose** (the plan had "then foreign keys one table at a time"). Counted on live that day,
    read only: the trips keep their cab and driver inside the trip's JSON, where no foreign key can stand, and 124
    plates of 274 trips are hired cabs; 10 plates of 135 challans are cabs since sold; 71 of the 161 cost centres are
    for plates the master does not hold; kit issues, cash collections, debit credit entries, two logins and a hiring
    file name drivers who left. And every other table names a driver by the **Truein ID**, spelled as it was typed (553
    trips spell it another way than the master), while the master's key is the row's own id. A foreign key would refuse
    those rows today or erase them on a delete. Only the tracker's two tables fit one, and there it would buy little.
    **What would make them possible is a rule the user has not given: a cab or a driver that anything names is never
    deleted from its master, only marked.**
  - **A new field of a cab or a driver** is three things: the pydantic row, the model's column of the same width, and a
    revision (`test_a_table_has_a_column_for_every_field_of_its_row_as_wide_as_the_field`).
  - **In a test** a master is made with `seed_drivers`, `seed_vehicles`, `add_driver` and `clear_drivers` /
    `clear_vehicles` of `tests/conftest.py`, never by assigning `rows` on the record.
  - **`Session.get` does not flush**: a record added a line earlier is not found by it (`db.flush()` in `Master.write`).
  - Checked: by pressing, at 1400px and 390px, on a database that stood at revision 0004 with its masters as lists, so
    the start itself ran 0005: Add, Edit, a corrected plate, Delete and the import on the vehicle master, Add, Edit and
    Delete on the driver master, a second page that had not seen the first one's change, each refusal read in the form.
    **Rehearsed on a local Postgres holding a copy of live's own two lists** (90 cabs, 344 drivers, read that evening;
    the copy is `data/backups/masters_before_q18_*.json`, on this PC only): the revision ran in under a second, both
    tables equal to the lists and in their order, no table left open to the public role. A read of the driver master
    took 12 ms there against 9 the old way, and the master's record alone under 1.
  - **On live since 25 Dec 2026, 21:35** (the user, asked first: "if u feel we should skip then skip", of the paid
    Point in Time Recovery the plan had named; it was not switched on). Pushed between two runs of the Truein cron, so
    that no copy by the old code could land on the list after the revision had read it. `scripts.check_masters` on live
    a minute later: revision 0005, **90 cabs in the table and 90 in the old list, the same; 344 drivers and 344, the
    same**; both tables closed to the public role; no request failed.
  - Tests: `tests/test_masters_as_tables.py`, and two on a real Postgres in `tests/test_postgres_migration.py` (the
    copy with a junk list, and two saves at once taking turns).
  - **My readings, not confirmed:** the rights by verb, the whole list's two extra ticks among them; the old list kept
    for now; a new row goes first in the list, as the pages always put it; when two people change the **same box** of
    the same cab the last save wins; a cab or driver with history can still be deleted from its master, as before.

**Left:** nothing. All eighteen steps are done.

**Not doing, told to the user:** typing the responses of 270 endpoints (the one refactor that can silently break a
page), a framework or build step, anything about business coverage.

## The second review, after Q-18 (25 Dec 2026): the scores, and the R list that waits for his word

The user, 25 Dec 2026: "after completing 18 review and rate again backend frontend code ui use friendlinesss database".
Three reviewers who had seen none of the work, told to be strict and **not to believe this file**, read the code and 118
pictures of every page and its main forms at 1400px and 390px (a seeded throwaway database; they ran nothing).
**None of the six is at 8.** What I then read in the code myself is marked *read*; the rest is the reviewer's word.

| | 24 Dec 2026 | 25 Dec 2026 |
|---|---|---|
| Backend | 7.5 | **7.6** |
| Database | not rated | **6.2** |
| Frontend code | not rated | **6.7** |
| Code quality | 6 | **6.9** |
| UI | 7 | **7.5** (computer 7.8, phone 7.0) |
| User friendliness | 6.5 | **7.2** (computer 7.5, phone 6.8) |

**Mended since the first review, by their own reading:** the rate-card registry, the one way in for uploads, an error
nobody handled, a master read once a request, one toast and one question, the period always said, Delete as the one
verb, a label for every box. **Not judged:** the driver's own pages, what an account that is not an admin sees, the
keyboard and a screen reader, speed.

**The R list. Each is a short step; he was told "say go R-1" and has not said it. Start none without his word.**

- **R-1 A trip can be overwritten by a page that is behind** (*read*). `PUT /mis/{id}` puts the form's whole copy of the
  trip in place of the record, and nothing checks that the trip is still as the form found it: two people on one trip,
  or a close form left open while the fare is corrected elsewhere, and the last save wins without a word. The cure is
  Q-18's own (`seen`: write only what the person changed) or a version the save must match.
- **R-2 Four requests hold a database connection while they wait for somebody else's server** (*read*, the fourth their
  word): the driver's `/me/attendance` (four Truein calls one after another, `attendance` in
  `eee_taxi_driver_portal.py`), `/hr/attendance`, the Day report, and the map preview of a trip. An instance has five
  connections; this is the fault of 23 and 24 Dec 2026 in a smaller size. Let go of the session before the call, and a
  test that refuses one held through it.
- **R-3 The same thing can be entered twice by two presses at once** (*read*): a salary month submitted twice
  (`api/eee_taxi_hr.py`), the invoice numbers of two runs that overlap (`_taken_numbers`), a branch expense approved
  twice, which is two khata lines (`approve` in `eee_taxi_expenses.py`), one cab taken OUT twice at the gate
  (`take_out`). Each looks and then inserts. A unique index each and a 409 in words, **after a read of live for the
  doubles that may stand there already**: an index cannot be made over them.
- **R-4 The home's figures** (*read*). `_safe` in `eee_taxi_home_summary.py` catches an error and does not roll back,
  so on Postgres the first figure that fails takes every figure after it with it (a failed statement aborts the
  transaction); a savepoint a figure. And the summary is slow: on live, 25 Dec 2026, `/home/summary` took **4.4 s** at
  the median of 22 loads (2.0 s on the two after Q-18's deploy), `/mis` 1.2 s with one in ten over 5.7 s.
- **R-5 The invoice run's errors** (their word, not pressed): a failure is wiped off the screen and the invoice tried
  again at once, and one message of the server goes into the page unescaped (`eee_billing.js`).
- **R-6 Nothing runs the tests before a deploy**: a push migrates live and deploys. The workflow file is written (see
  Code standards); the GitHub token needs the `workflow` scope, which only he can give.
- **R-7 A form must not lose what was typed, and Enter must not delete** (*read*). The Debit Credit and Cash
  Collection forms close on a click outside them, with no question (`#dcModal`, `#cxModal`); and in a question with no
  box to type in, `rcModal` puts the cursor on its red Delete.
- **R-8 What is cut off or overlaps**, by picture (`data/design/review-2026-12-25/`, on this PC only, with the script
  that takes them). At 1400px: the filter arrow of Drop location hidden on the MIS (`06`), "To fix" cut under Edit on
  Challans (`27`), a card's number wrapping on Job cards (`29`), an entity's name cut on Client entities (`36`), the
  column after Insurance down to "F" on the vehicle master (`40`), the licence pill reading "No dat" on the driver
  master (`45`). At 390px: the home's name squeezed by four icons with no word and the rail's labels at 8.5px (`01`),
  the + over a card's bin on Debit Credit (`08`), a "None" with no label on IN/OUT (`14`), a toast over the rail
  (`16`), "..." alone on a second row and a tab cut on Job cards and Spares (`29`, `30`; Uniform & Kit's Debit tab is
  off the screen the same way), the Delete question as an empty full screen with its buttons at the top (`42`), the
  API Dashboard's chart and table off the right edge (`56`).

**His to decide, asked and not answered:**

- **The gate's checklist starts with all 14 ticked** (*read*, `gtChecklist`), so it can be saved unread. His own rule
  is that nothing is pre-filled where a wrong value would hurt; against it, 14 presses on every OUT and every IN.
- **The Trip MIS on a phone** is the reviewer's first complaint: a table that slides sideways and shows a date and a
  time at first sight. It is a table by his word ("Cards for lists, keep sheets as tables"), so it is his to change,
  from samples.
- **The rail's names**: two modules read "Accounts" (the khata's, and Accounts Signing), and "Billing" stands beside
  "Invoices" (Invoice Signing).
- **Who may read a driver's date of birth** (*read*): `GET /drivers` is open to every office account and sends the date
  of birth and the mobile, and with the name the date of birth is the whole of a driver's first password by the rule
  of 15 Dec 2026.

**Rejected, because he decided the opposite:** "23 cards over the Salary sheet" (his word of 25 Dec 2026: do not cut
that strip down); the older look of Invoices, the rate cards and the signing pages (left alone at his word); Fleet.

**Also said, and bigger than a step** (not offered as one): the trips' fields are a JSON value read through text casts,
with no unique rule on an invoice number, a submitted month, an open gate entry or a khata line that was posted, dates
as text and a mix of UTC and India's time; 19,000 lines of page script share one scope with nothing that refuses the
same name twice (the lesson of Q-14), 280 places write HTML, the login token is in `localStorage`, a changed password
ends no session, 16 pop-ups are built by hand and none keeps the Tab key inside; the invoice routes and the tracker's
push are `async def` over work that blocks (*read*); 7 of 292 endpoints say what they answer; the test that every route
has a right lists its routers by hand and is said to miss two. Foreign keys still wait for the rule Q-18 names.

**The morning after (26 Dec 2026, 09:40; he had asked at night to "make sure everything is working fine").** Read on live,
read only: no request failed in the twelve hours since Q-18 (554 of them), no session stuck, the four crons on time and
every run 200, the two masters equal to their old lists, the page and its 56 files answering; nobody had yet edited a
cab or a driver, and Truein's copy had found nothing to change, so **no row of the two new tables has been written on
live yet**. One fault came out and was mended that morning: the rate cards' figures (Gotcha 8). Seen and left:
`/api/cron/fleet-state` takes 52 s at the median and 77 s at its worst, of the 90 s a function may run, as on the two
days before; the trip form's fare question is refused (422) in short bursts while one person types, as on 19 and
21 Dec, which is a half-typed value and tells the form why.

## The whole-code review of 31 Dec 2026: what was cut, what was mended, what waits

The user, 31 Dec 2026: "review whole code , backend , frontend everything and remove anything that is redundant or
unncessary also bug check". Six reviewers read the code in parts (rental and maintenance, salary, the MIS, the core
and its files, the newer pages, the core of the page); every finding was read in the code before it was acted on. The
R list above was left out on purpose: it still waits for his word.

**Cut, with no caller anywhere:** the server's own USB signing in `eee_taxi_signer.py` (signing has run in the browser
against PalliaSignHelper since the start; the Dummy stamp and the box finder stay), `scripts/migrate_sqlite_to_supabase.py`,
`GET /rental/report`, some forty functions and constants across the services, a dozen page functions and CSS rules,
and three packages nothing imports (`pyhanko`, `jinja2`, `tenacity`).

**Faults that were live, and their rules:**

- **Every refusal of Supabase Storage was a NameError since 21 Dec 2026**: `httpx` in `file_store.py` was imported for
  type checking only when the cold start was cut, so a failed read, write or delete of a file raised the wrong error
  and answered 500. `httpx` is imported inside each of the four calls, and a `FileStoreError` nobody caught is a 503
  in words (`app/main.py`). **A name moved under `TYPE_CHECKING` is searched for in the module's `except` lines.**
- **A stored trip is read, never judged.** A Dalmia vehicle type or location renamed on the Masters page made every
  trip saved under the old name fail to open (500 on the MIS). `MisTrip` keeps what is stored; `off_card()` and
  `_check_on_card` in the MIS router refuse a name the card does not have **only when somebody types it**.
- **Driver Hours is a number** (`hours` validator: 4:30 becomes 4.5): the form took 4:30, and the home's top drivers,
  the hour bands and the sort add the column up in the database, which fails on text. No row on live held one.
- **Putting a trip back keeps one Uber or Rapido row a driver a day** (`restore_trips`: `taken`), and the bin's count is
  what its list holds.
- **Rental:** a driver HR has moved out of Daily Rental still gives his cab back and takes his refund; the same deposit
  sent with its refund emptied takes the refund back and is no second rental; another cab sent with the old cab's
  first day ends the old spell today, not on its first day; a deposit dated before the khata's opening posts no line.
- **Maintenance:** a card that parts were issued to is not deleted until they go back to the stock; a card with a
  workshop's bill stays Outside work.
- **Salary and entries:** a driver with pay to come who is missing from HR's file stops the submit; a settled entry's
  salary month does not change, an admin's correction included; a challan a salary debited is deleted by an admin
  alone; the home's "debits waiting" counts Driver Debit Credit's debits alone.
- **Attendance trial:** an Out HR types at or before the day's In is the next morning's (`_after_its_in`).
- **Health:** a warning is the same warning when its number moves (`like`), so it is told once in 30 minutes.
- **Accounts:** an admin does not switch off their own account.
- **The page:** a failed read at start no longer signs the person out (only a 401 does); a question's Enter pressed
  twice saves once; Sign out empties the MIS's choices, the Users list and an invoice run's poll; Back at the sign-in
  page opens nothing; a punch the phone kept is another driver's no longer after a change of login; an older fare
  answer does not overwrite a newer one.
- **`_balance_of` in the khata is not dead**: the page's function keeps a figure named `balance`, which hides the
  function of that name. Cutting the wrapper broke thirteen tests; it is back, with the reason written on it.

**Found and left, his to decide or bigger than a step:**

- **A salary month submitted before the 7th loses the last days' cash**: Cash Pending runs from the 7th to the 6th, so
  December's closes on 6 Jan 2027, and a December salary submitted on the 2nd settles only what was entered by then.
- The Surepass routes are `async def` and hold a database session through the calls out; a file route holds one
  through storage's three tries of 30 s. (R-2's kind.)
- `GET /drivers` sends Truein's `id_number` to every office account (with the date of birth, as R names).
- `EeeTaxiInvoice.document_zip_data` is a column nothing reads or writes; dropping it is a revision.
- The driver's home reads every submitted month's whole sheet to find his slip.

**The second pass, the same day** (the user: "recheck and find anything more that is redundant , unneccesary and a
bug"). Five more reviewers, by module; each finding read in the code first.

**Cut:** `app/services/supabase.py` (on live it did nothing; on a local run with the Supabase keys set it posted this PC's
requests into live's usage table), `scripts/import_eee_taxi_master.py` (its `--apply` would have deleted every cab and
driver not in the workbook since Q-18) and `scripts/move_platform_cash.py` (done), the old bot's three stray files and
`verify_auth_dashboard.py`, the two batch downloads by booking type, `has_edit_password` on every master's reply, the
module cards' figure lists nobody drew (`stat: true` now only says the module has figures), and the README's half
about the deleted bot. `signing_helper/` and `run.py` no longer ship in the function.

**Faults that were live, and their rules:**

- **A driver's login could be made an Admin from the Users page**, and given the older module ticks: both went round
  `_one_kind_of_login`. Refused now, and **the Driver type keeps its name, has no page and is not deleted**.
- **A cash credit opened in its form as a plus and saved as a debit** (-500 listed, 500 in the box): the form fills
  `dcSigned(row)`.
- **A rejected expense could still be approved** from a page opened earlier, and rejected twice. Rejected is final.
- **The PWC calculated CSV's edited fares were never read**: the file had no column the reader could find a trip by.
  It has a **Row** column now; only a fare that differs from the download's own is taken (`edited_fares`), with the toll
  taken off, and a file without the column is refused in words.
- **The Cash report was cut at 5,000 lines, newest days first, without a word**; it gives every line of its 93 days.
- **A gate photo is kept on the phone before anything else is read** (the save and close came first, so a slow list
  could lose them). A tracker's failed battery read no longer throws its position away; today's trail is read on
  from its last point; a cab's km are due ten minutes early, so the two-hourly job does not skip every other run.
- **A corrected plate takes its documents with it.** A blank EPH in the Day report's Excel is not coloured green.
  The trip map's entry is made only once the map is drawn. The map's caption uses the font the app ships when the
  server has none. EY's review no longer lists figures that did not change; EY's local count is Haryana's.
- **The page itself costs no database write** (`/`, `/sw.js`, `/.well-known/`): with the pool full the sign-in page
  still opens.
- Add User forgets the driver and the password of the last one picked. A date "not after today" on a hiring file
  and the day a slip is issued are India's day. Invoice History's ZIP names each PDF by the DS number alone.
- **Tests:** every route under `/api/eee-taxi` is checked for a right from the app's own routes (the hand list was two
  routers behind); the suite blanks the tracker and Surepass keys too; `uvicorn` is in `requirements-dev.txt`.

**Found and left, his to decide:**

- Cash Pending's worked-out entries are dated the 28th, so "this month so far" lists none of them until then (they
  count on the cards); on a phone that page shows two sets of cards that differ for the same reason.
- An online amount's photo may be an older one of another client's payment (Cash Collection, on an edit).
- A stock count corrected to a value below what was issued since leaves the stock worth less than nothing.
- A punch the phone kept and sent later is timed when it arrived; the phone's own time is kept and shown nowhere.
- Routes kept "for a page left open" a week ago (`/masters/summary`, `/vehicles/overview`, `/mis/dashboard`,
  `/mis/copy`, the twelve old rate addresses), `app/migrations/legacy.py`, `scripts/load_cash_pending.py` (November
  alone), and the columns `ExternalApiEvent.lr_id` / `invoice_id` with `document_zip_data`: each can go when he says.
- `.env` on this PC still holds fifteen keys of the old bot that no code reads, a Gemini key and a TMS password among
  them: worth revoking, not only deleting.

## Reports and the Business dashboard (built 24 Dec 2026)

The user, on seeing the MIS with Overview and Trips tabs: "MIS should be the part of operations. and reports should be a
separate module. the current overview at MIS should be enhanced to be a very highly detailed interactive dashboard ...
client wise revenue, top drivers, cabs, location based"; then "Dashboard and Reports should be for all, Make Business
Dashboard the best what you can do ... yearly and monthly filter and more interactive filter".

- **Where things are:** **Trip MIS** is the first page of Operations, with no tabs. **Reports** (`reports` in
  `SHELL_GROUPS`) is the **Business dashboard** (`#eee-business`), **Driver Revenue** and the **Day report**; the last two
  keep their page ids (`mis.revenue`, `mis.day`) and addresses. The home's Revenue card links to the dashboard.
- **Open to every EEE-Taxi office account**: `OPEN` in `_RULES`, `shellReport` in `shell.js` (`everyone: true`). A driver's
  login and an account with Signing or API alone are refused. `mis.revenue` is `RETIRED` in `eee_rights.py`: saved rights that still name
  it are tolerated and dropped. **A page everyone has is no reason to land on it** (`shellLanding`), so a guard still
  opens on IN/OUT. "Open the trips" shows only with See on the MIS, a driver's face only to whoever may fetch it.
- **Code:** `app/services/eee_taxi_business.py`, `app/api/eee_taxi_reports.py` (`GET /api/eee-taxi/reports/business?months=&year=`,
  `POST .../export`), `app/static/eee_business_data.js` (the sums, no element touched, run in Node by the tests),
  `eee_business.js` (the cards, prefix `bz`), `eee_business.css`; tests `tests/test_eee_taxi_business.py`.
- **The server sends a month's trips once, as short columns, and the browser does the rest**, so no filter costs a
  request (live: two months are 63 KB on the wire, six months 230 KB; at most `MAX_MONTHS` = 6 a request). A month read is kept for the
  visit; the round arrow reads the current one again. **Pressing anything narrows every other card**: a client, driver, cab,
  place, route, weekday, hour, distance, team, make, or a drag over days. **A card leaves its own filter out**, so the
  client table still lists the others to compare or add. Months by the strip of bars (shift for a stretch), chips and
  years; the measure is Revenue, Trips, Km or Hours; against the months before or the same months last year.
- **What is counted** is what the MIS and Driver Revenue count (checked driver by driver): Trip Fare, corporate + Uber + Rapido,
  nothing dated after today. **The fixed Tata Play contract is in this revenue**, spread over the days of its month, and is
  not in the home's figure. A month still running is measured against the same days of the month before, and the contract
  by the same **share** of the month (`share` in `bzRows`): by its own days November read as a fall of 25,806 that was
  only December being a day longer. It is revenue and never profit.
- **Places are the MIS zones and not the typed addresses**; `report_zone` folds some 90 spellings into nine zones,
  Disposal, Elsewhere and Not given. A new misspelling it cannot place goes in `_ZONE_WORDS` or `_ZONE_SHORT`.
- **A Maintenance run is no income and is the driver's revenue** (the user, 24 Dec 2026: "it is a way to show that driver
  was on ride till the maintenance shop ... it doesnt generate any revenue for us but we show it as a part of driver
  revenue so that he wont lose the revenue based incentive"; some 560 runs and 6.6 lakh in 2026). `NOT_INCOME` in
  `eee_taxi_mis_zones.py`, `is_income()` in `eee_taxi_mis_query.py`. **Out of every figure of the company:** the home's
  revenue, trips, chart, clients, hours and cabs that ran, the Business dashboard, the Day report's cards and clients, the
  vehicle master's top cabs. **In every figure of a driver:** Driver Revenue, the salary and its incentives, his own
  home, the podium, earnings an hour. The MIS's Fare line names it apart. A new figure asks itself whose it is.
  In the dashboard's rows it is a trip with no client (`f` nothing, `df` the driver's), so the Drivers card still
  equals Driver Revenue driver by driver.
- There is nothing before January 2026, so "last year" has nothing to compare with until January 2027.
- **Driver Revenue's Download Excel has a Drivers sheet**, a row a driver with the period's totals (`by_driver`,
  `DRIVER_COLUMNS`), after the ops team's day sheet; the Business dashboard's Excel has the same table as "Driver revenue".
- **The Overview and Data tabs of the Vehicle master, the Driver master and Driver Revenue stay** (the user, 24 Dec 2026).
- **Driver Revenue's day-by-day chart had been empty since 22 Dec 2026:** the home stopped using `.dash-bars` and its
  stylesheet dropped it. `test_every_class_a_page_draws_has_a_look` now refuses a class no stylesheet and no script knows.

## UI-1 to UI-12: the UI upgrade of 19 Dec 2026, the running checklist

**Each step has a name, `UI-1` to `UI-12`** (the user, 19 Dec 2026: "name these ui changes something so that i can ask how many are remaining and continue from there. i also need to do some task in between the UI changes"). **Stop after each one, say which it was and how many are left, and wait.** When he asks how many remain, read the ticks below. He will be doing other work between them, so never run two together and never leave one half-finished at the end of a turn.

The user (19 Dec 2026): "i need a complete UI upgradation ... make pages as same as possible like each master should have a detailed dashboard, drill through filters etc, then data tab will take us to actual tabular data. right now there is too many icons on home better group them in 6-7 module and the icon remains as sub modules, need better icon or images"; then "make a list of changes in claude.md and mark which are done and keep on reminding me when i ask of unfinished tasks so that we can complete this 23 hour of work in one go". The plan and the ASCII mockups are in `C:\Users\Admin\.claude\plans\so-i-need-a-quirky-quiche.md`; the competitor review that prompted it is `docs/tms-ui-review.md`. **Keep this list up to date in the same commit as the work, and tell the user what is left whenever they ask.**

**Done**

- [x] **UI-1 Kit** — `app/static/pg.js`, the standard's shared code (see the page-standard section above). Nothing on screen moved.
- [x] **UI-2 Columns** — the columns a user keeps — `hrViewLoad`/`hrViewSave`/`hrViewReset`/`hrColumnsOpen` in `eee_hr_filter.js`, `localStorage` per user per device; the `table.all` fix so a hidden column keeps its filter. Tests in `tests/test_pg_standard.py`.
- [x] **UI-5 Sidebar** — the hidden sidebar is deleted. It was still built on every sign-in although nothing had shown it since 14 Dec 2026, because four things read it; all four were rehomed first (the logo to `SHELL_BRAND` in UI-4, deep links to `shellByAddress` and the pane defaults to `shellDefaults` in UI-3, the open mark to `railSync`). Gone: `<aside id="sidebar">`, `buildSidebar`, `sidebarLink`, `addHrPages`, `addOpsPages`, `addMaintPages`, the three `*PagesOpen`, `eeeTabOpen`, `EEE_TAB_PAGES`, the `eeeSubs` list, **`visibleTabs` (it had no caller at all, so the claim elsewhere in this file that it gives a driver `eee-me` alone was stale)**, the two auto-expand blocks of `switchTab`, the `.sb-item` loop in `shell.js`, the `.sb-hr-item` loop in `eee_hr_attendance.js` and `#sidebar {display:none}` in `shell.css`. **Kept**, because they are the app's own rules and not the sidebar's: `TAB_DEFS`, `canAccess`, `eeeCan`, `eeeCanAny`, `canAccessEee`, `canAccessHr`, `isPalliaUser`, `OPS_PAGES`, `OPS_SECTIONS`, `OPS_RIGHT`, `MST_RIGHT`, `MAINT_PAGES`, `MAINT_TABS`, `maintOpen`, `EEE_SUB_DEFS`, `EEE_PAGES`. 282 lines of `index.html` went and one line changed. `test_eee_taxi_day_report.py::test_page_is_registered` checked the page's old `EEE_TAB_PAGES` entry and now checks `SHELL_GROUPS`; the guard is `test_the_hidden_sidebar_and_its_machinery_are_gone`. **The `.sb-*` CSS block (`index.html:127-213`) is deliberately still there** — dead, and swept in a commit of its own so a bad regex is one revert. Checked with Playwright at 1400px: all 35 pages opened through the rail with the right pane, address and rail mark, and six addresses deep-linked in a fresh tab. Nothing on screen moved.
- [x] **UI-4 Icons** — 20 new `SHELL_ICON` glyphs so **no two pages wear the same one** and no group glyph is worn by a page inside it: pages `cash-hand`, `ledger`, `hanger`, `hourglass`, `map-pin`, `rupee-note`, `id-card`, `invoice`, `payslip`, `receipt`, `folder-clock`, `wrench-car`, `calendar-check`, `user-plus`; groups `wheel` (ops), `dashboard` (mis), `stack` (billing), `garage` (maint), `safe` (accounts), `route` (pallia). `SHELL_BADGE` holds the five corner marks (plus, check, clock, money, wrench) and `SHELL_BADGED` says which glyph wears which, so "added" or "done" is the same drawing everywhere; `shellSvg` appends it. The logo is `SHELL_BRAND` in `shell.js` (a *filled* 22x15 drawing, so it does not go through `shellSvg`), which releases `shellBuild`'s read of the hidden sidebar and is what **UI-5 was waiting on**. `shellTone(group)` writes `--tone`/`--tone-soft` onto the home sections, the rail buttons and the flyout, which now carry an icon chip in the group's colour (mixed towards white on the dark rail with `color-mix`, with the old plain colours as the fallback). The second icon system is gone: `_ico`, `TAB_DEFS[].icon`, the `eeeSubs` drawings and the sidebar's own `<div class="sb-logo">` (the `eeeSubs` list of ids and labels stays until UI-5 takes the sidebar out). Two glyphs were renamed as they were drawn: `people` became **`personnel`** (it was Lucide's user-plus in all but name, so the HR group and its own Driver Hiring page looked alike), and the plan's `shirt` became **`hanger`** (the tee `kit` was already a shirt and stays on the driver's own page). Tests in `tests/test_pg_standard.py`. Checked with Playwright at 1400px and 390px: 35 tiles, none sharing a drawing, no page error, the rail and flyout tinted, the brand drawn.
- [x] **UI-3 Routes** — routing repair — `shellByAddress`/`shellFirstOf` in `shell.js`; `openPageFromAddress` reads `SHELL_GROUPS` instead of the hidden sidebar's DOM; an address each for the five masters (`#eee-rates/rates|clients|cc|vehicles|drivers`, `MST_FAMILY`, `pageAddress` in `mstShow`); `#eee-expenses` deep-linkable; `shellDefaults()` takes over the `_hr.tab`/`_opsPage` defaults. Invisible.
- [x] **UI-6 Figures** — the home summary endpoint, the figures UI-7's module cards will carry: `app/services/eee_taxi_home_summary.py`, `app/api/eee_taxi_home.py` (`GET /api/eee-taxi/home/summary`), one `_RULES` line (`("GET", r"/home/summary", OPEN, None)`), tests in `tests/test_eee_taxi_home_summary.py`. **Rights-filtered page by page**, not module by module (`eee_user_groups.rights_for`): a page the user cannot see runs no query and is absent from the reply, so the browser can tell "no right" from "nothing to show". Nine scalar aggregates at most — cabs out, cash pending, the month's corporate trips and fare, invoices by status, unpaid challans and their penalty, the **last submitted** salary month and its net pay, the two master counts, the khata balance, branch expenses to clear. **The master counts are a `count(*)` of the two tables** (`VEHICLES.count`, `DRIVERS.count`; `json_array_length` of the JSON value until Q-18), never a read of every row to learn how many there are. A figure that raises is logged and left out (`_safe`), so a broken aggregate costs its own card and never the home. On the real data an admin's reply is **258 bytes** and a dispatcher's 85. **Nothing on screen uses it yet**: `shellSummary` and the cards are UI-7, which is where the user sees it.
- [x] **UI-7 Modules** — the **module card**: a module's icon and colour, one line of what it is for, UI-6's live figures and a pill a page (`homeHub`, `homeModule`, `homeStatHtml`, `blurb` and `stat` on all 12 groups, `.mod-*` in `shell.css`, `#home/<module>` in `openPageFromAddress`). It was the home for one afternoon; **UI-7b made the home a dashboard, and the cards became a module's own page**, which the rail opens. A module of one page has no page of cards: it opens the page. The plain hub of cards is still what a driver and a Pallia-only user see.
  **The home uses the window** (the user, 19 Dec 2026, on a screenshot: "half right screen is blank"). `#homePane` was capped at `max-width: 1180px` — the page-width fix of that morning reached `.pg` and never reached the home. The first repair made it worse: **`margin-inline: auto` on a flex item of `#contentArea` cancels the stretch**, so the pane shrank to its content, 775px of an available 1298px. `width: 100%` + `max-width: 2200px` + `align-self: center` is what centres a flex item without narrowing it; `test_the_home_fills_the_window` holds all three so it cannot come back.
- [x] **UI-7b Control room** — **the home is a dashboard** (the user, 19 Dec 2026, after "i am not happy with this view at all, can you suggest me some alternatives": four mockups were drawn in `data/design/home-options.html` — A Control room, B Work surface, C Today first, D tightened cards — and he chose **A**, "which has a left side bar and dashboard"). The module cards of UI-7 are no longer the home; they survive as **a module's own page**, which is what a rail icon now opens.
  **What it shows** (`homeDash`, `homeChart`, `homeClients`, `homeAgainst` in `shell.js`, `.dash-*` in `shell.css`; **the strip became two zones on 22 Dec 2026, see UI-14**): six figures across the top (fare this month against the same days of last month, trips, cabs out, drivers present, cash pending, challans unpaid, and the khata balance or the last salary when a user may not see those); **Revenue, the last 14 days** as bars with the best day, the average and today; **Needs someone** — insurance and fitness expired, challans unpaid, drivers missing documents, cash pending, trips still open, invoices to make, expenses to clear — each row a link to its own page, **and only to a page the user may see**; **Today by client**; and every page as a chip at the foot.
  **The rail opens a module's page, not a flyout** (the user: "OPs will go to another page with the card view for each module and so on"). `railPick` calls `homeOpen(group.id)`; a module of one page still opens the page. **`#railFly`, `railClose` and `_shell.fly` are deleted** with their CSS.
  **The rail stays on the left on a phone too** (the user, on the mockup: "the module icons that are in left in web view goes to bottom in mobile view, i should get the icons in left side bar"). It was hidden outright under `body.m-on` while the home screen was the menu; a dashboard is not a menu, so the rail is the menu and shows at **48px** (`--m-rail` in `eee_mobile.css`, which also shifts `#contentArea`, `#mBar` and `#mSearchBox`). **This cancels UI-8's bottom tab bar**: one rail, same place, both screens.
  **The figures are UI-6's reply, widened** (`eee_taxi_home_summary.py`): the same keys as before plus today, the month before, the fortnight, today's clients, the trips left open, how many drivers owe the cash, the papers expired and the drivers short of a document. Still rights-filtered page by page, still `_safe` a figure. **The expiry counts are the one figure that reads a whole master**, and only for a user who may see the vehicle master; if the home ever feels slow, that is the line to move to a nightly count. The admin's reply grew from 258 bytes to about 1.5 KB; `test_the_whole_reply_stays_small` caps it at 3 KB.
  **A bug worth remembering:** `homeRender` asked for the summary and re-rendered when it landed, but once `_shell.sum` is set `shellSummary` resolves at once, so the re-render asked again — the page span until Chromium killed the tab. It is guarded by `if (!_shell.sum && ...)`. A browser check caught it; the tests could not have.
  **A driver and a Pallia-only user keep the plain hub of cards** (they have no figures, and a driver has his own dashboard). Checked with Playwright at 1366, 1920 and 440px (iPhone emulation): the rail opens Operations as a page, Back returns, a one-page module opens its page, the phone keeps the rail on the left, and no console error at any width.

- [x] **UI-14 Home periods** — **the home dashboard gets period chips, and a zone no chip touches**
  (the user, 22 Dec 2026, on the home screenshot: "can we impove this home dashboard ? like there is empty
  space between tpday by client and day wise revenue. also today by client wont show data completely for
  today because many trips are closed the next day", then "also need yesterday , today , last mnth , this
  month filter but make sure some things matter for today only to see by default like driver presence,
  revenue by client, need fix wont change with filter it s for current data" and "you can also show top 3
  perfprmer").
  **Two zones.** **The business** carries the chips (Today, Yesterday, This month, Last month) and
  everything they move -- Revenue, Trips, Duties closed, Average fare, the day-by-day chart, **Top clients**
  and **Top drivers**. **Right now** is the state of things and no chip touches it: cabs out, drivers
  present, cash pending, challans unpaid, cash in hand, the last salary paid, and with them **Needs
  someone**, each labelled so the two are never read as one.
  **Top clients was pinned to today for half an hour and that was wrong** (the user, the same day: "today
  by cleient isnt moving with any filter ?"). I had read his "revenue by client ... wont change with filter"
  as pinning it, asked, and shipped the pinned version on "go". It follows the chips like everything else
  in that zone now, and **a row opens the MIS on that client** (`mstToMis`, the drill-through a rate card's
  cards already had). Its key rides in `data-client` and `shellLinkClicked` wires it: a client called
  "Bird's Eye" would break an inline onclick.
  **The revenue is Corp + Uber + Rapido.** The home's headline had been the corporate figure alone, so about
  ₹5L a month of platform earnings was nowhere on it. The lead card is the three together and a bar under
  the chart says what they were (`_revenue` in `eee_taxi_home_summary.py`, `.dash-split`).
  **A duty is closed the next day, which is why the old "Today by client" always read ₹0.** Top clients
  says how many duties of the period are still open, and a client with no fare yet reads "none closed yet"
  rather than a zero. **The open count is `corp_trips` less `closed`, not a sum over the clients**: an Uber
  row's "trips" are its rides while its "closed" is the one row, so trips less closed across clients is
  meaningless (it read "617 duties still open" for a finished month before this was caught). For the same
  reason the **Today** chip's lead card says "so far · duties are closed the next day" instead of a ▼100%
  against yesterday (`early` in `homeDash`).
  **Top drivers** is the five who earned most over the chosen period, Corp + Uber + Rapido by Driver ID
  with hired cabs left out -- **the same figure the top revenue incentive is decided on**, so the three who
  take it are visible all month instead of at salary time. **The three are in colour (gold, silver, bronze)
  and 4 and 5 are plain**, which says how close the race is; three rows alone also left the card stranded
  beside eight clients. **Each wears his hiring photo** (the user: "there face could have been shown as
  already available") -- `driverFace` of `eee_faces.js`, the same picture the Driver master and the trip
  form show, with his place on a badge over it; `_faces` reads the photo ids of **those five alone**, never
  `photo_ids`, which reads every driver's. The name comes off the trips, never the driver master, which
  would be a 336-row JSON blob a chip; `TOP_SCAN` (60) rows are read and merged by `id_key`, so one driver
  whose ID is typed two ways is still one driver. Driver Revenue is the full picture and the card links to
  it.
  **Both Top cards are one row shape** (`homeRankRow`, `.dash-rank`): a place, who or what, a line of
  detail, the money, and a bar against the leader, so eight rows read as a shape and not as eight numbers.
  **The empty space the user saw** was `.dash-main`'s `align-items: start`: a fixed-height chart beside a
  list that grows a row at a time, so the shorter column left ~110px of nothing above "Today by client".
  Both cards now stretch and the bars take the slack (0px apart, measured). **Scoped to `#homePane`**:
  Driver Revenue, the vehicle master and the driver master draw their own Overview with `.dash-main` and
  `.dash-card`, and their cards are meant to sit at their natural height. Under the band, "Today by client"
  and "Top earners" sit side by side (`.dash-pair`).
  **Every KPI card is now a link to its page** (`homeKpi`): six of the most important numbers in the
  business used to be dead ends, with only the Needs someone rows clickable.
  **The cost.** `GET /api/eee-taxi/home/period?period=` is the chip (`period_block`, one `_RULES` line with
  `/home/summary`); **the chip the home opens on rides with `/summary`**, so a sign-in is still one request,
  and the browser keeps what each chip answered (`_shell.periods`), so pressing back and forth asks for
  nothing (checked: 0 requests). A chip is itself the deliberate press, as on Driver Revenue. Each figure is
  `_safe` and the whole block is absent for a user who may not see MIS Trips. Code: `period_range`,
  `_revenue` (which gives the clients off the same grouped read, so Top clients costs no query of its own),
  `_before`, `_chart`, `_faces`, `_top_earners`, `period_block` in `app/services/eee_taxi_home_summary.py`;
  `HOME_PERIODS`, `shellPeriod`, `homePeriodPick`, `homeKpi`, `homeDash`, `homeChart`, `homeRankRow`,
  `homeClients`, `homeTop` in `shell.js`; `.dash-now` / `.dash-split` / `.dash-pair` / `.dash-rank` /
  `.dash-who` in `shell.css`; tests in `tests/test_eee_taxi_home_summary.py` and eight guards in
  `tests/test_pg_standard.py`.
  **The chips wear the app's one chip** (`.mis-chip`, the single `.mis-chip.on` rule); the home has no date
  boxes, so the lit chip is derived from `_shell.period`, which is the state, not the last click.
  Checked with Playwright at 1400px and 390px: the four chips, the figures moving, 14 bars behind a one-day
  chip and 30 for November, the pinned cards not moving, no second request, no console error, no sideways
  scroll; then again after Top clients was unpinned, with the faces drawn and a client row opening the MIS.
  **My readings, not confirmed:** Top drivers is not narrowed to the ETS and ADHOC departments the incentive
  is paid in (that needs the driver master on every chip press), so the card names the figure and points at
  Driver Revenue rather than claiming the five are the winners; "This month" compares against the same days
  of last month and the other three against the whole period before; Top clients shows eight.

- [x] **UI-15 Podium and analysis** — **the three drivers lead the home, the bars are bars, and two
  analysis cards join them** (the user, 22 Dec 2026, on the UI-14 screenshot: "can you call it a good
  Dashboard ? Shouldnt top 3 Drivers be at top with a better boundry around a bigger face picture. also the
  bar u have shown is more like a line, cant you add more analysis here what user would like to see at home
  page. can u show me few different samples of the dashbaprd from wchich i can pick one instead of directly
  producing").
  **Four samples were drawn first**, as for UI-7b: `data/design/home-v2.html` (A Podium first, B Analytics
  board, C Bento, D Today first, with `home-v2-a..d.png` beside it). He chose **B's analysis inside A's
  layout**, and of the four extra figures offered picked **earnings an hour** and **fleet use with
  collection** (not the previous period behind the chart, not pick-ups by hour).
  **The podium** (`homePodium`, `.pod-*`): the three who take the revenue incentive lead the page, each a
  **132px portrait down the left of its card** in a gold, silver or bronze frame with the place pinned on
  it, and beside it the name, the money, the trips and hours, and **what he earned an hour** in the team's
  own colours. 4 and 5 follow as chips. It began as an 84px circle centred at the top; the user, the same
  day: "cant we show bigger image in side instead of small at top ?" -- the centred circle left the left
  half of a 417px card empty, and a **rounded square** crops far less of a driver than a circle does. On a
  phone it is one card a row with the portrait at 76px, the same shape smaller.
  **The chart is a chart** (the user: "the bar u have shown is more like a line"): the bars are 170px tall
  rather than 140 and no longer collapse, the **best day is green**, and the **average of the days that
  earned** is drawn across them as a dashed line (`.dash-avg`) -- the average of every day would sit under
  every working day in a month with four quiet Sundays and say nothing. On a phone the rule that hid the
  first seven bars whatever the period is now "keep the last ten" (`:nth-last-child(n+12)`, the average
  line being the last child): seven was a week when the home drew a fortnight and became 23 crammed bars
  once a month chip existed.
  **Earnings an hour** (`homeHourly`, `_hourly`): how many drivers are at ₹250 and over, ₹200 to 249 and
  under ₹200, **the Day report's own `EPH_GOOD` and `EPH_FAIR`**, imported rather than repeated so the home
  and the ops team's sheet cannot drift apart; under them the line that is the point of the card -- how
  many are below it and what their hours cost. A driver with no hours recorded is in no band rather than in
  the worst one.
  **Cabs and cash** (`homeFleetCash`): a dial of how many of our own cabs turned a wheel in the period
  against the vehicle master's count, then what was handed in over the period and what is **not handed in
  as things stand now**, each labelled with its own basis. No ratio is invented across the two: the Cash
  Pending page's own arithmetic (7th to 6th, rental drivers left out) is not repeated here, because a home
  figure that disagreed with its page would be worse than no figure.
  **A fifth period card, Revenue a cab**, from the same `cabs_ran` count.
  **One read a driver now serves the podium and the bands** (`_by_driver`, which replaced `_top_earners`'s
  own query and its `TOP_SCAN` limit: the bands need every driver, and merging by `id_key` is the same
  work). `_cabs_ran` and `_handed_in` are one aggregate each, the second only for a user who may see Cash
  Collection.
  **A bug worth remembering:** `driverFace`'s size was called `"pod"`, which is also the podium card's
  class, so `.pod { border-radius: 16px; background: var(--panel) }` landed on the face and flattened the
  photo into a rounded square with the image unscaled. It is `"podium"` now. **A size modifier must never
  share a name with a layout class**; the browser said `border-radius: 16px` where the stylesheet said 50%,
  and only listing the matching rules found it.
  Checked at 1400px and 390px: the podium leads, the faces load round at 76px (50 on a phone), the chips
  move the podium and the bands, the bars are 28px wide with the average across them, no console error, no
  sideways scroll. **My readings, not confirmed:** the bands count a driver by the period's own hours, not
  Truein's; "cabs ran" counts distinct Cab No of our own cabs, so a plate typed two ways counts twice.

- [x] **UI-16 Today first** — **the live band on top, the drivers under it, then the whole analytics
  board** (the user, 22 Dec 2026: "today first the top bar and top drivers, below that everything from
  Analytics dashbaord" — options A and D of `data/design/home-v2.html` joined).
  **The order of the home is now:** the dark **Right now band** (cabs out, duties today with how many are
  closed, earned today, cash not handed in, km run, cash in hand, the last salary paid — each tile a link,
  each drawn only for a user who may see its page, and **no chip touches any of it**); the **period chips**
  with the **podium** under them; the **Revenue panel** beside **Needs someone**; the four period figures;
  the **three analysis cards**; **Top clients** beside **Cabs and cash**; the pages.
  **The bars became a trend** (`homeTrend`): the period as a filled line with the **same number of days
  immediately before it drawn behind in grey**, so "are we ahead?" needs no arithmetic, the average across
  both, and — for a month that is under way — **where it lands at this run rate** (`homePace`: revenue so
  far over days elapsed, times the days in the month; offered only from the 5th and never on a month that
  is over, because three days of a month pace to nothing worth printing). Two series of thirty bars cannot
  carry weight, which is what he wanted off the bars in the first place; a line can.
  **What the money was made of** left the chart card and is a card of its own, with the top client under
  it. **When the day is busy** is new (`_by_hour`, `homeHours`): the pick-ups of each hour, corporate
  duties only, read off the MIS's own text pick-up time by its first two characters. **An hour nobody was
  picked up in is not the second busiest**, so only hours with pick-ups are ranked and a period with one
  busy hour says so instead of naming 00:00.
  **The old "Right now" strip of cards is gone**, folded into the band: a figure must not be in two places.
  Code: `_series` / `_chart` (which now returns the period and the stretch before it) and `_by_hour` in
  `eee_taxi_home_summary.py`, with `trips_today` / `closed_today` / `fare_today` back in `_mis` for the
  band; `homeToday`, `homeRevenue`, `homePace`, `homeTrend`, `homeMix`, `homeHours` in `shell.js`;
  `.dash-today`, `.dash-rev-top`, `.dash-pace`, `.dash-trend`, `.dash-legend`, `.dash-three`, `.dash-hours`
  in `shell.css`; on a phone the band is two tiles a row, the three cards stack, and the trend needs no
  thinning (the rule that kept the last ten bars went with the bars; every other day's number is hidden
  instead).
  **Two faults found in the browser:** the four period figures were drawn **twice**, once in the chips
  block and once under the revenue panel, because the strip was moved and not removed; and the busy-hours
  card read "Busiest 09:00 and 00:00 · 100%" when only one hour had any pick-ups.
  Checked at 1400px and 390px: the band first and unmoved by a chip, the podium, the trend with four paths
  (the period, its fill, the stretch before, its fill) and one average line, the run rate, the three cards,
  no console error, no sideways scroll. **My readings, not confirmed:** the run rate is a flat projection
  from the days so far and takes no account of weekends left in the month; the busiest-hours share counts
  the two best hours together.

- [x] **UI-17 The master is a master** -- the vehicle master's Overview drops the live panel and the
  stat strip goes from nine cards to four (the user, 22 Dec 2026, asked whether Fleet should be folded
  into it: "it is just a master, dont need much just the overview we have a fleet for other purpose").
  **Where a cab is and what it is doing is Fleet's question**; the master's is what the fleet is made of
  and whether its papers are in order. So "On the road now" became **What is available** (Available /
  Not available, each drilling into Data) with one line pointing at Fleet, drawn only for a user who may
  see it; and the strip is **Cabs, Papers expired, No copy on file, Charging** -- the five per-paper cards
  went because *Papers to put right* underneath already lists them worst first, and the live ones went
  with the panel. **The Data tab is untouched**: Live, Charge and Location stay on the row, and the Charge
  cell has always read "72% - charging" (`vmCharge` in `vmDeskRow`) -- on live only **7 of 90** cabs carry
  the flag, which is why it looks absent. `vmGroupRows` in `eee_vehicles.js` draws a plain counted row.
  Checked at 1400px and 390px against a seeded 90-cab database: four cards, the two availability rows,
  Available narrowing 90 to 72 in Data, two charging cells reading the word, no sideways scroll, no
  console error.
  **The two punch spots are on live** (the user gave both points): Vasant Kunj's **Hub**
  28.51031165575, 77.17161008504 and **Tata Play** 28.49746294370, 77.17623418919, each at **600 m**.
  "Carterpuri is no branch" (his words), so there is one branch with its two locations, 1.63 km apart,
  and the circles do not overlap. The HR user type was given `masters.attendance` = `sae`, so HR keeps
  the points without an admin.

  **Inside a master there is no strip of the others and no second header** (the user, 22 Dec 2026, on the
  Masters module page: "when we have separate tabs for all then why, when i enter a tab example vehicle master.
  I again see this unnecessary detail at top and combined view?"). The module page is the picker. So the
  `#pane-eee-rates` strip shows **only inside Rate cards**, between its six cards (the five other buttons are
  `display:none`; they stay in the DOM because `shellMaster.active` reads the active one), and the pane's own
  header stands in only for a master that draws no `pg-head` of its own -- Rate cards, Client entities, Cost
  centres -- with that master's name (`MST_HEAD`, `mst-plain` / `mst-rates` toggled in `mstShow`). The Vehicle,
  Driver and Attendance masters start at their own head. **"Papers" is "Documents" everywhere on the vehicle
  master** (the user, the same message: "rename papers to documents"): the cards, the column, the row button, the
  pop-up, the details' legend, the help; the function names (`vmPapers*`) and `VM_PAPERS` are unchanged.
  Checked at 1400px and 390px: each master's header and strip hidden or shown as above, six buttons on Rate
  cards, the word "paper" nowhere on the vehicle master.

- [x] **UI-18 The vehicle master's Overview, detailed like the home** (the user, 22 Dec 2026, the same
  afternoon as UI-17's slim: "not happy with the vehicle dashboard it should be detailed like home dashboard";
  the layout below was put to him and he answered "Yes, build it as laid out", **"Revenue, KM both"** for the
  rankings, and on Availability: "it is never going to be hand typed ... if there is no entry in guard table the
  vehicle is IN, if there is a single OUT entry the status shows as OUT ... rename Availability to IN/OUT
  status"). Code: `app/services/eee_taxi_vehicle_overview.py`, `GET /api/eee-taxi/vehicles/overview` and `out`
  on the full read in `app/api/eee_taxi_vehicles.py`, one `_RULES` line (`/vehicles/(export|overview)`, See),
  `vmBand` / `vmTopCabs` / `vmDocBars` / `vmNeeds` / `vmChargeNow` / `vmUse` / `vmOdometer` / `vmRankRow` /
  `VM_CHIPS` in `eee_vehicles.js`, the `#vmOverview` markup and `.vm-stack` / `.vm-makes` CSS in `index.html`,
  `.dash-band.cool` in `shell.css`; tests `tests/test_eee_taxi_vehicle_overview.py`.
  **The Overview, top to bottom:** the dark **band** of the fleet right now (cabs with IN/OUT, OUT of the hub,
  on the road, parked, no signal, charging with the under-20%, **at the hub** inside a branch geofence, km
  today) -- each tile opens those cabs under Data; **Top cabs by revenue** and **Top cabs by km**, this month
  to date, five each in the home's ranked-row shape, a row opening the cab; **Documents** as a stacked bar a
  type (valid, due, expired, no date) over the worst-first list; **Needs someone** -- documents expired, unpaid
  challans with the penalty, no copy on file, on an open job card, OUT over 24 hours, charge under 20%, no
  tracker signal, not run this month -- each row opening exactly those cabs; **Charge now** in four bands;
  **Use of the fleet** (a dial of the cabs that ran this month, km in all and a running cab, km by make so the
  two EVs read against each other); **Highest-run cabs** by odometer against the fleet average; and the make-up
  by make, customer, **registration year** and dispatcher. **No date filters** (his rule for a master, 19 Dec
  2026): the only period is this month to date, fixed. **The stat strip shows on Data alone** -- on Overview the
  band says the same figures, and a figure must not be in two places (UI-13's rule).
  **One read beyond the master** (`/vehicles/overview`): km by cab from the fleet's day table, the MIS trip fare
  by cab number (hired plates left out), unpaid challans by cab, job cards not closed by cab, the cabs inside
  any active branch spot (haversine against the attendance master's points), and the gate's OUT list. **Rights-
  filtered page by page** as the home is: revenue needs See on MIS Trips, challans on Challan, job cards on Job
  cards; a figure the user may not see is absent, not zero, and each is `_safe`. The page fetched it beside the
  master's own read until Q-15 (25 Dec 2026); it now comes in the master's own reply (`?overview=1`), and the page draws
  without it when it is left out.
  **IN/OUT is the guard's gate alone.** The column is **IN/OUT**: IN unless the gate holds an open OUT entry for
  the plate (`out_now`), when it reads OUT with the driver and the hours. It is **never typed**: the form has no
  box for it, `vmChoices` offers nothing, and the stored `availability` field is not read for it anywhere on
  the page (the gate still writes it as a cache; `set_availability` and its test stand). The Excel download's
  Availability column reads IN / OUT the same way, `only=in|out` (the old `available|unavailable` still work),
  and the guard's OUT form no longer prints the stale "Not Available" beside a cab standing in the hub. **On live
  the gate has never been used (0 entries), so every cab reads IN today** and the 33 stored "Not Available" are
  ignored, which is what he asked for.
  **Three faults found on the way:** `_hub` unpacked `for spot, in db.query(Spot)` (a row object, not a tuple)
  and `_safe` swallowed it into "no branch location set" -- a test caught it; a year bar pressed after the
  challans row showed "0 of 90", because a card's chip and a bar's group stacked -- a drill now clears the other
  (`vmDrill` / `vmDrillCard`), and on Data the cards and chips still stack as filters do; and the rupee sign
  crashes a Playwright script's print on Windows' cp1252 console -- run such a check with `PYTHONIOENCODING=utf-8`.
  Checked at 1400px and 390px against a seeded 90-cab database: eight tiles, five rows in each ranking, the
  four bars, eight Needs rows, the dial, the odometer list, the OUT tile narrowing Data to 6, the challans row
  to 11, a year bar to 23, a ranking row opening the cab, the strip hidden on Overview and filtering on Data, no
  sideways scroll, no console error.
  **My readings, not confirmed:** "at the hub" is the tracker's last position inside any active branch spot,
  whatever its age; a cab OUT over 24 hours is worth a row; "not run this month" is no km on the tracker and
  no MIS trip; the two rankings are of the month to date and not of a chip; the registration year is the last
  four digits of the typed date.

- [x] **UI-9 Cards** — **one stat card for the whole app.** Six pages each hand-wrote the same thing — `akStat` and `akPlainStat` (Uniform & Kit), `gtStat` (the gate), `bxStat` (Branch expenses), `vmStat` (the vehicle master), `mstDashCard` (the masters' dashboards) and `dyCard` (the Day report) — so they drifted: some were clickable and some were not, and the Day report drew `.mis-card`, a second card standard of its own. All six are deleted; every strip is now `pgCards(selector, stats)` from `pg.js`.
  **The keys left the HTML.** Each copy wired its own `onclick="xChip('...')"`, which is what `pgOn` was built to stop (a vendor's or a driver's apostrophe in a key breaks the page). The checked pages now have **0 inline onclicks** on a card.
  **The masters' cards are drill-throughs** (`mstToMis`): a rate card's *trips* and *revenue* are that client's MIS trips of the month, so clicking one opens **MIS Trips on that client alone, in the month so far** (`misOpenFor`, since 24 Dec 2026), with a tooltip saying so. It is offered only with See on MIS Trips. The other cards on those dashboards stay plain, because there is nothing to open.
  Guards in `tests/test_pg_standard.py`: the six names cannot come back, no stat strip may have its `innerHTML` assigned, and `.mis-card` is gone from the Day report. Checked with Playwright at 1400px: all seven strips draw (5, 4, 4, 9, 7, 4, 4 cards), none with an inline onclick; the vehicle master's **Papers expired** still filters 90 rows to 1 and marks itself; the PWC card lands on the MIS with PWC ticked. Nothing else on screen moved.

- [x] **UI-10 Six pages** — the conversions. The list said eight; **Branch expenses and the IN/OUT gate were already on the standard** (they were built that way), so the work was six: **Driver Hiring** (the template, shown to the user first), **Users**, **Khata book**, **Challans**, **Fleet** and **Driver Revenue**. Both `dcCard().replace()` hacks are gone with Driver Hiring and Users.
  **The user's choices of 19 Dec 2026**, asked before building so nothing had to be redone: Challans' primary button is **Upload Excel list** ("that is how challans mostly arrive"), not Add challan; **Fleet's map is left exactly as it was** and only its header and cards joined the standard; Khata and Challans get **cards on a phone**; the Users page is treated like any other; and a card is **capped at 300px** with the grid on `auto-fill`, so three cards are the size of nine instead of stretching.
  **Khata's two entry buttons became one** ("your call, i am not aware much about accounts"): **+ Add line**, with money in or money out picked inside the form, which also sets the categories offered. A line being edited keeps its side, because one that changed sides would be a different line and the running balance would move under it. When the khata has **no opening balance** the same button reads **Set opening balance** (admins) rather than disappearing, which is what sent the user looking for it.
  **Driver Hiring has no primary button** — a driver is never added here, HR creates him in Truein — and its row reads **Edit** with the Edit tick, **Open** with See alone (the user: "there should be see, edit and delete options"). There is **no Delete on the row**: a file exists because its driver does, and the API deletes a single document inside it, not the file.
  **Two additions to `pg.js`** the rest of the pages will want: `cardCell(row)` on a column, for when the table cell is too rich for a 440px card (Driver Hiring's Required documents listed every missing one straight through the driver's name, because `.pg-row-side` is nowrap); and `note(row)` on the view. `hrHead` also honours `plain: true`, a column drawn with no filter arrow, which is how the Users page's Rights column has always behaved.
  **Two alignment faults found by measuring** at 820, 1024, 1366 and 1920px: the filter row mixed control heights of 31, 32, 33, 36 and 38px, and a bare `<select>` in it took the whole 1242px row (a select is full width in a form), so Branch expenses' four controls sat on three lines. Every control in the row is now 34px and sizes to itself, and only the search box grows. In the header, a labelled box (`<label class="dy-day">Month`) was unstyled outside `#dyPane`, so the word sat on one line and the box wrapped beneath it, lower than the button beside it; `.pg-acts label` is now inline at 38px. Nothing was ever under the rail at any width — every page starts at 96px with the rail ending at 68.
- [x] **UI-10b Driver Revenue is a dashboard** (the user, asked what he wanted on it, answered all four and "Make complete dashboard, also keep excel download for reporting"). **Overview** and **Data** tabs (`pgTabs`, key `dr`): Overview has six cards (revenue with the month and how many drivers earned, Corporate with its trips, Uber, Rapido, hours, earnings an hour against the Day report's own ₹200 line), **Revenue day by day** as a bar a day with the best day and the average of the days that earned, **Where the money came from** as a `pgBreakdown` of the three streams, **Who earned what** (the ten best by revenue, with days, hours and an-hour, the low ones in red, and All drivers opening Data) and **Drivers to look at** (under ₹200 an hour with 8 hours or more, then anyone with hours and nothing earned). Data is the ops team's 28-column sheet exactly as before, and **Download Excel is untouched** — it still sends that sheet. **Everything on Overview is worked out in the browser from the one report already fetched**, so the dashboard costs no second request. `ueLoader` now accepts `.pg-body` as well as `.mis-tablebox`, and `.pg-bar`'s text sits above its bar (the `<i>` is absolute and comes after the label, so it painted over it).

**Left, in order**

- [x] **UI-8 Bottom bar — dropped, not built** (the user, 19 Dec 2026): he asked for the module icons to stay in the left side bar on a phone, so the rail is the phone's navigation and a bottom bar would be the same thing twice. `--m-rail` in `eee_mobile.css` is what UI-8's `--m-tabs` would have been.
- [x] **UI-11 Overview** — **closed 24 Dec 2026: Q-11 took over what was left.** The Vehicle master, the Driver master and Driver Revenue keep Overview and Data (the user, 24 Dec 2026); no other page gets them ("naah i didnt like a separate dashboard (overview) and data tabs"). As it was planned: each page gets an **Overview** tab (the dashboard) and a **Data** tab (the table, unchanged), wired with `pgTabs`, and every figure on Overview opens Data with those rows shown, so a number is never a dead end.
  **The user's rules for this stage (19 Dec 2026), asked before building:**
  - **The six rate cards are not masters** ("rate cards arent masters, they are just the rate cards"). They are left alone: PWC, EY, MongoDB, Capgemini, Dalmia, Decathlon keep the forms they have. So the "five masters" of the original list are **four**: Vehicle master, Driver master, Client entities, Cost centres.
  - **A master's dashboard has no date filters** ("the master doesnt change so rapidly with time, so the dashboad dont need date filters just a static dashboard, use ur brain dont get confused"). A master is what the fleet or the staff **is now**, not a report of a period; the period chips (Today, Yesterday, This month, Last month, a date range) belong on the pages where a date means something — Cash Collection, Debit Credit, Attendance, Salary, MIS — and are added there, not here.
  - **Only the Vehicle master and the Driver master get this** (the user, 19 Dec 2026, asked which masters were left: "Just Driver dont require for anyone else"). **Client entities and Cost centres are left as they are**: both are one short list each with the dashboard `eee_taxi_masters_summary.py` already gives them, and there is nothing to drill into.
  - **UI-11.2 Driver master** (done). It was the **last page still written inline in `index.html`** and the last caller of `mstCards`, `mstFillFilter`, `mstBreakdown`, `mstExpiry` and `mstRowActions` &mdash; the stat-card copy and the two plain-select filters UI-9 retired everywhere else; all five are gone and the page is **`app/static/eee_driver_master.js`** (prefix `dm`, 450 lines out of `index.html`).
    **Overview** is the team as it stands: *Who the drivers are* (`pgBreakdown` by department and by branch), *Needs someone* (licence expired, licence due within 30 days, a rental driver with no cab, no licence number, no Truein ID, no mobile, **no e-mail** and **no date of birth** &mdash; the last two are what a driver's own login needs), *Hours and shift* (the categories the salary sheet pays by) and *On duty today* from Truein's punches. **Every bar and row drills**: a department bar opens Data on the active drivers of that department, a *Needs someone* row opens exactly those drivers. Overview counts the **active** drivers, which is what a master is for; the Data tab opens on the Active card, as the old Status box defaulted to Active.
    **Data** is the list with the Excel-like filter on all 14 columns (`DM_COLUMNS` now carries `cell`, `card` and `cardCell`, so one array draws the heading, the popup, the row and the phone card), chips a department, search, and **View / Edit / Delete on the row by right** &mdash; the edit mode is gone (`dmStartEdit`, `dmSave`, `dmCancel` and `_dm.editing` with it), each change saving at once through `dmSaveRow` (that one driver alone since Q-18; `dmSaveRows` sent the whole list). **A Truein-copied list still has no Delete and no Add** (the next sync would bring the driver back), and the primary button is then **Sync from Truein now**; without Truein it is **Add driver**.
    **Two CSS faults found by measuring at 1400px**, both older than this page: `.pg-body` is `overflow:hidden` but was `position:static`, so it was **not the containing block of an absolutely positioned descendant and did not clip one** &mdash; `.ch-hide`, the visually-hidden label on an actions heading, escaped and made the **whole window slide sideways** (the grey strip the user saw on the home). `position:relative` fixes it for every `pg` page. And `overflow:hidden` meant a table wider than its card was simply **cut off with no way to reach the rest**; it is now `overflow-x:auto`, so a wide sheet scrolls inside its card. The driver master's actions column is pinned right like the vehicle master's and the MIS's.
  - **UI-11.1 Vehicle master** (done). **Overview** is the fleet as it stands: *What the fleet is made of* (`pgBreakdown` bars by make and by customer), *Papers to put right* (worst first — expired, then due within `VM_DUE_DAYS`, then no copy on file, then no date typed in), *Who the cabs are with* (by dispatcher) and *On the road now* from the fleet store (on the road, parked, no signal, charging). Every bar and every row calls `vmDrill`/`vmDrillCard`, which switches to **Data** and sets the page's own group chip or stat card, so the table's filters, search and column filters keep working on top of it. **Data** is the master exactly as it was. Code: `vmOverview`, `vmGroupBars`, `vmDrill`, `vmDrillCard` in `app/static/eee_vehicles.js`; `#vmTabs`, `#vmOverview`, `#vmData` in `index.html`. A `.dash-row` may now be a `<button>` as well as an `<a>`, so it stretches to its card. Checked at 1400px and 440px: the bars, the paper rows and the drill-through (Insurance expired opens its 23 cabs), no console error.
- [x] **UI-13 Module squares** — **a module's page is a square a page, with that page's own live figure on it**
  (the user, 21 Dec 2026, on the Operations screenshot: "now each module has the icon based tabs inside instead can we
  have cards with some KPIs on top, square sized card where we dont need kpi we can keep image"; he was shown Option A
  (one figure a card) against Option B (two), chose A, then was shown four ways to make the glyph carry and chose
  **the colour band**). The mockups are `data/design/ops-cards.html` and `data/design/ops-card-icons.html`.
  **The square:** the top 38% is the module's own colour with the page's glyph in white, then the figure, its one-line
  label, and the page's name at the foot with a chevron. A corner pill carries the second fact when there is one
  ("3 drivers", "2 low"). **A page with no figure gives the band the room instead** (`.mod-sq.plain`, band 66%), which
  is what stands in for the picture the user asked about: **no image is fetched and the drawing tints with the module**,
  where 35 page images would have been 35 files on every open and could not be tinted.
  **The strip of module stats above the tiles is gone** (`mod-stats big`): "Cabs out now" and "Cash pending" are now on
  the IN/OUT and Cash Pending squares, so a number is never in two places. Code: `homeModule` and `homeSquare` in
  `shell.js`, `kpi: sum => ...` on each Operations page of `SHELL_GROUPS` (one line a page, reading the module's own
  block of the summary), `.mod-grid` / `.mod-sq` / `.mod-band` in `shell.css`, two squares a row under `body.m-on`.
  **The figures** are UI-6's one summary request widened a page at a time, each rights-filtered and each `_safe`
  (`_ops` in `eee_taxi_home_summary.py`): debits this month and how many are still to take, the kit's stock value and
  how many items are low, what was handed in today, cash pending and its drivers, cabs out and back today, and the
  fleet's km today with how many are on the road. **Operations and HR have figures** (HR on the user's
  word, "HR you can do on your own will": the last submitted month's net pay, the drivers present today against the
  active count, and the drivers missing documents, all three already in the summary, so HR cost no new query). Every
  other module's pages draw the plain band until their own line is added. **A figure that cannot be read says so**
  rather than printing a zero: HR's Attendance square reads "Truein not read" when Truein is down, and Salary reads
  "No month submitted yet".
  **Two faults found in the browser:** the Debit Credit glyph was a **dollar sign**, unnoticed at 16px in the rail and
  plainly wrong at 40px white on the band, so it is now a rupee with a down arrow; and a page name that wrapped
  ("Driver Debit Credit" at 154px on a phone) ate the figure above it, so the name is one line with an ellipsis.
  Checked at 1400px and 390px: six squares with real figures, no stat strip left, no sideways scroll, every other
  module drawing plain bands, the home dashboard untouched, no console error.
- [x] **UI-12 Driver portal** — left on its own card (the user, 19 Dec 2026): it is card-first and phone-first, and `.dv-stat`'s value-on-top was his own request. **Regrouped and widened on 20 Dec 2026** at his word (see the driver portal section: Today / This month / My money / My things, with his trips, his revenue, his incentives' standing and his licence added).

**The user's choices of 19 Dec 2026 on how to run this:**

- **The mechanical conversions are batched** (stages 9 and 10 together, shown once), because they carry no design decision — the same data, the same layout, moved onto the standard. **Stage 11 stays one page at a time**, where there are real choices to make.
- **Salary's cards: I propose, he corrects.** I proposed six of the 24; **on 25 Dec 2026 he corrected it: every figure is a card**, in the order the pay is worked out (the salary section).

**Kept, because `pg-*` has no equivalent:** `mActs`, `mPicture`, `mShow`/`mView`/`mViewer*`, the `eee-thumbs-v1` cache and the period chips.

## EEE-Taxi on a phone (built 9 Dec 2026)

The user (9 Dec 2026): the ops team is to work from the phone as in AppSheet (photos for Debit Credit and Cash Collection), in **AppSheet's layout**: a home screen of round icon tiles, entries listed newest first, search and filter at the top, a **+** at the bottom right, edit and delete on every entry, all by the user's rights. An APK is wanted. Plan agreed: **1. the phone view (built)**, **2. installable from Chrome (built 14 Dec 2026)**: `app/static/manifest.webmanifest` (scope `/`, standalone, start `/#home`), icons drawn as PNGs in `app/static/icons/` (the sign-in truck; a maskable one for Android's circle), the service worker `app/static/sw.js` served at **`/sw.js`** by `app/main.py` so its scope is the whole site, keeping only `offline.html` (no data, no scripts: a push still reaches everyone at once), registered from `index.html`; tests in `tests/test_pwa.py`. **3. an APK that wraps the live site (built 16 Dec 2026)**, see the next section.

## The Android app (APK), built 16 Dec 2026

The user, 16 Dec 2026, after sending the drivers a shortcut's `base.apk` and getting "There was a problem while parsing the package": "then create an apk". A shortcut or app-extractor file is a piece of an installed app signed for that one phone and never installs elsewhere; this is a real one. Code and notes: **`android/`** (`README.md` is the how-to, `twa-manifest.json` the app's own settings, `build.mjs` the whole build in one command), the `/.well-known/assetlinks.json` route in `app/main.py`, the file it serves at `app/static/assetlinks.json`, tests in `tests/test_pwa.py`.

- **What it is:** a **Trusted Web Activity**, the live site in an Android wrapper drawn by Chrome. One app to keep up to date, not two: a change pushed to Vercel is in every driver's app at the next open. The wrapper itself is rebuilt only when the name, icon, colours or address change. Package `com.eeetaxi.app`, launcher name **Pallia**, from the web manifest's own name, icons and colours; portrait; Android 7 and up (minSdk 24); location delegation on, so the driver's home can ask for his position through the app.
- **Build it:** `node android\build.mjs` — it asks nothing and writes `android\pallia-<version>.apk` (plus a Play Store bundle). The toolchain lives outside the project in `~/.bubblewrap` (JDK 17, the Android SDK, build-tools 36.1.0, platform 36) and Bubblewrap is a global npm package; `android/README.md` lists the downloads for a new PC. On Windows the script fixes two things Bubblewrap leaves to the shell: the `Path` spelling (Git Bash gives `PATH`, so `keytool` is not found) and `gradlew.bat`, which Windows looks for on the path and not in the working directory.
- **Permissions** (`PERMISSIONS` in `build.mjs`, written into the generated Android manifest before Gradle reads it, checked on the built APK with `aapt2 dump badging`): internet, network state, fine and coarse location, notifications, vibrate, wake lock. **The camera is deliberately not declared and still works**: Chrome renders the pages, so "Take photo" opens Chrome's picker and Chrome starts the camera under its own permission (the same for a live camera or the microphone later). **Background location is not declared and cannot work**: this app is the website, and the website stops when the app is closed, so following a driver with the app shut needs a native app. Everything else a page does goes through Chrome, so **pages built later (attendance, trips, tracking while the app is open) need no new APK**; only a change of name, icon, colours, start address, package, or a newly delegated Android capability does.
- **The signing key** is `android/keystore/pallia.keystore`, made by the first build, **git-ignored, on this PC only**, with its password in `.env` as `ANDROID_KEYSTORE_PASSWORD`. **Back both up.** The same key lets a new APK install over the old one; another key means every phone must uninstall first and the site's fingerprint must change too.
- **`/.well-known/assetlinks.json` is what hides Chrome's address bar inside the app.** `build.mjs` writes it from the key's SHA-256 fingerprint, and the site must be deployed for Chrome to read it. If the two ever disagree the app still works, with the address bar showing.
- **Raise `appVersionCode` by one** in `twa-manifest.json` for every APK handed out, or phones refuse the update.
- **My readings, not confirmed:** the package id `com.eeetaxi.app` (their own e-mail domain; it can never change once drivers have installed it); the launcher name "Pallia" rather than "EEE-Taxi", to match what Chrome's own install already shows; handed out on WhatsApp, not the Play Store (the bundle is built in case that changes).

- **Code:** `app/static/eee_mobile.js` (prefix `m`) and `app/static/eee_mobile.css`. Everything is under `body.m-on`, set only on a screen up to 760px wide (`mStart` from `showApp`; since 14 Dec 2026 for any user); a computer is untouched. `switchTab` ends with `mPageOpened()`, `homeOpen` with `mHomeOpened()`, `logout` calls `mSignedOut()`, and `cxRender` / `dcRender` end with `mCards(kind, rows)`.
- **Home** is the shell's since 14 Dec 2026 (see the section above; `M_TILES` and the drawer are gone). The bar has Back on every page; the phone's Back button closes what is open, then goes home.
- **The phone's Cash Collection and Debit Credit lists have a dashboard and an entry panel** (the user, 16 Dec 2026, on a screenshot: "i need a dashboard, with filter tab that will change the values on card, filter (today, yesterday, This month, last month, etc) also driver image should be visible in extreme left instead of initials ... with delete edit view option should be there where user can see the attached document as well ... same for debit credit"). Code in `eee_mobile.js`: **the period is the filter band's since 25 Dec 2026** (Q-12; the phone had chips and a year and month sheet of its own, and its Yesterday was a day out until 17 Dec 2026: local midnight read back through `toISOString` is 18:30 the day before in India, so a day is only ever shifted with `shiftDay`), and the bar's filter button is what narrows the list. **The dashboard** `mDash`: Cash Collection has Collected (lead) with Cash, Online and Expenses; a Debit Credit page Debits (lead), Credits, Not taken yet, Recoverable; Cash Pending Pending (lead), Debited, Recoverable, Entries; every figure follows the band, the sheet's filters and the search. **The card's left is the driver's face** (`mPicture`, `driverFace` of `eee_faces.js`; the hiring photo by `photo` in the page's lookups, initials when none) with a **badge of a page glyph** in the corner when the entry has documents, and their count only above one (the user, 17 Dec 2026: "what is the count over the drivers pic", a bare number read as a notification); the tap-to-expand is gone. **View, Edit and Delete** on every card (`mActs`, `mCanEdit`, `mCanDelete`; an admin on a locked entry too). **A collection's amount on the phone is cash + online + expenses** (`mCashTotal`; the user, 16 Dec 2026, on a card reading 0 for a driver with expenses only), on the card, the panel, the delete question and the dashboard's Total; the web table keeps its columns. **The forms have no Remove button any more** (the user, same day: "why remove inside edit though we have a direct delete option outside"; `#dcDelete` and `#cxDelete` are gone, Cancel keeps the entry as it was, Delete is on the row and the card). **View** (`mShow`, `#mDetail`, a page of its own; the phone's Back closes it) shows the driver and amount, the **documents as pictures** (a tap opens the full photo or the PDF in the viewer, `mView(kind, id, at)`), every detail (`mPairs`) and **nothing else**: Edit and Delete are on the row and the card alone, each by the user's right (the user, 17 Dec 2026: "there are already view edit and delete for all rows ... if u give edit delete inside view then the user based permission is overruled"; the panel did check the same rights, but a dispatcher with only See should see one set of buttons, not two). Checked with Playwright at 390px against a throwaway database with photos and faces.
- **Cards** replace the table on **Cash Collection** and the **Debit Credit** pages (Driver Debit Credit, Maintenance Debit, Uniform & Kit's Debit tab, Cash Pending, which keeps its own cards): 30 at a time, tap a card for its details. **+** shows with **Add**, the pencil with **Edit** (and only on a row that can be changed), the bin with **Delete**; the server checks each as before. Search and the filter sheet (period, and client and branch, or debit/credit and "in the salary") drive the page's own search and period boxes. The two forms fill the screen with Save always in reach.
- **Photos, kept cheap** (the user: "make sure photo are handles in a proficient manner so that usage is under control"):
  - A **small picture** (160px JPEG, about 2 to 5 KB) is made **once on the server** when a photo is saved and kept beside it in storage (`<proof key>.thumb.jpg`; `make_thumb`, `store_proof(..., thumb=True)`, `proof_thumb`, `proof_keys` in `app/services/eee_taxi_files.py`). A photo saved before 9 Dec 2026 gets its small picture the first time it is asked for, so its full photo is read from storage once.
  - `GET /api/eee-taxi/driver-entries/{id}/thumb?v=...` and `GET /api/eee-taxi/cash-collections/{id}/files/{file id}/thumb`, answered `Cache-Control: private, max-age=31536000, immutable`: the address changes when the photo does (`thumb` on an entry, the file's id on a collection).
  - The phone fetches a small picture only when its card comes near the screen and **keeps it** (Cache Storage `eee-thumbs-v1`), so each is downloaded once ever on that phone; Sign out empties it. Checked: 8 collections showed with 6 small pictures and no full photo fetched, and none at all on opening the list again.
  - The **full photo** is fetched only when it is opened (in the page, not a new tab) and kept in memory for the visit (12 at most). It is still sent `no-store`.
  - A photo is shrunk on the phone before it is sent (1600px, JPEG 0.75; `dcShrink`).
  - A PDF shows a "PDF" box; a row with no photo here shows the driver's initials ("Photos in AppSheet" for AppSheet's rows).
- **Bug found while building, fixed:** since the clean-up of 8 Dec 2026 (`9584872`) the Cash Collection pane had another pane's loader id, so **the Cash Collection list could not load at all** (`cxLoad` stopped on `#cxLoaderText`). `tests/test_static_page_ids.py` now checks that every element `eee_cash.js`, `eee_ops.js` and `eee_mobile.js` look up is in the page.
- **My readings, not confirmed:** the app's own blue, not AppSheet's green; every page the user may see has a tile, not only the two rebuilt; on Driver Debit Credit the list's total is Debits with Credits below, not one sum; small pictures are emptied from the phone on Sign out.

## Accounts, driver accounts and the drivers' own login (the user, 15 Dec 2026): the plan

The user, 15 Dec 2026, in one message: (1) a refund of the rental deposit, and "there was a recoverable amount in debit credit as well so that is also linked with a driver"; (2) "we need an accounts tab (kind of khata book) for the expenses. these amounts taken deposit for a cab etc goes in the khata balance (initially it will have an opening balance), next any cash expense will be deducted from the wallet and we can have the daily expense logs etc ... I dont understand accounts that well make sure u do ur best"; (3) "each driver also has an account where he has his running salary, debits and challan debit etc against him so check this part of the app"; (4) "we also need to give this app to drivers ... create user account type as driver, create id and password (dob in master) editable by the admin. initially he can just see the cash collection he has submitted, any debit he gets he will get a notification. he can check that so on so debit is against him, the amount, also document if attached". Built in stages, each pushed:

- **Stage A (built 15 Dec 2026): the deposit refund and the khata book.** Rental refund: `refund_amount`, `refunded_on`, `refund_note` on `eee_taxi_rental_drivers` (never more than the deposit, needs its date; "Deposit held" = deposit - refund). **Khata book** (EEE-Taxi, **Accounts, Khata book**; right `accounts.khata`; code `app/services/eee_taxi_khata.py`, `app/api/eee_taxi_khata.py` (`/api/eee-taxi/khata`), `app/static/eee_khata.js` (prefix `kh`), pane `#pane-eee-khata`, tests `tests/test_eee_taxi_khata.py`): **one cash wallet** as a single-entry cash book (my design): an **opening balance** set by an admin (the cash in hand on the day the khata starts; nothing is dated before it), then lines **in** (Security deposit, Cash in, Rent received, Recovery from a driver, Other income) and **out** (Deposit refund, Fuel, Parking and toll, Maintenance and repair, Office expense, Salary advance paid, Other expense), each with the date, amount, an optional branch, driver (the shared driver list) and cab, remarks and a bill or receipt (photo or PDF, kept like a challan's proof under `khata/`). Balance = opening + in - out, a **running balance on every line**, cards Cash in hand now, In and Out this month (top expense categories), Lines this month; filters month, branch, in/out, search. **A security deposit saved on the Driver master posts its "in" line by itself and a refund its "out" line** (`post_rental`, called from `eee_taxi_rental.save`; one line each, linked by `ref_type`/`ref_id`, locked on the page and kept in step with the record; a 0 amount takes the line off; nothing is posted before the opening exists, so deposits saved before the opening balance need saving again). **Since 28 Dec 2026 a line made by hand and the opening are the super admin's alone** (the next entry). **My readings, not confirmed:** one wallet for the company, not one a branch (the branch is a tag on a line); **Cash Collection's takings are not posted into the khata** (the user asked for expenses; it can be added as "in" lines when he says); the categories are a fixed list; no bank side, cash only.
- **Who touches the money (28 Dec 2026).** The user: "no only super admin can edit this that is me deepakkaushik, account@pallia is the account manager he should see account ... there should be attachment against the expenses ... amit admin who is eee manager can request for money in that account, will prove with payment attachment, the amount will then be added to the khatabook". Code: `app/services/eee_taxi_approvals.py` (the one place that says who), `app/services/eee_taxi_cash_requests.py`, table `eee_taxi_cash_requests`, revision **0009**.
  - **The super admin** is one account (`users.is_super`, `require_super`): Deepak's. He alone sets the opening balance, adds, edits or deletes a khata line by hand, deletes an expense **that is not approved**, and changes or deletes an entry of the Expense master. **No other admin does any of that**, nor changes or deletes his account (`_not_the_super_admins`). The flag is set in the database and no page sets it.
  - **The accounts manager** is whoever has the tick **Approve and pay** (page `accounts.approve`, one tick in the rights grid, `EEE_ONE_TICK`; the "all" buttons never give it). accounts@palliatrans.com has it, with See on the Khata book and the Expense Book. **Another admin does not approve by being an admin**; the super admin may, and is told only while there is no manager. Nobody decides what they entered or asked for themselves.
    **Approve and Reject are drawn for these two alone** (`bxApproves`): nobody else is asked for a reason only to be refused.
  - **Every expense needs its bill** (a new one, and one approved), and **every payment from the account its proof** (`pay_proof_*` on the expense, on the khata line for money sent); the reference is optional.
  - **Ask for money** (Khata book, with Add): an amount and a reason; the manager is told; **Approve and pay** takes the day and the proof and posts one locked "in" line, "Money from the account" (`post_money_in`), so 66,000 becomes 76,000; **Reject** needs a reason. Waiting, whoever asked may withdraw it; sent, only the super admin deletes it and its line goes too. It needs the opening balance. The home's Needs someone counts what waits.
  - **My readings, not confirmed:** an expense waiting is edited by whoever entered it or the super admin; other admins still manage users, the manager's account among them.
- **The Expense Book** (built 18 Dec 2026 as Branch expenses; the user, 28 Dec 2026, with his own list of what is spent: "there will be two ways for expense cash, Account Pay, cash will be debited from cash in hand and Account pay will be paid by account, each will be approved by account manager ... there should be a master for expenses ... Rename Branch Expense as Expense Book"). EEE-Taxi, **Accounts, Expense Book** (the right is still `accounts.expenses`, the address `#eee-expenses`); code `app/services/eee_taxi_expenses.py`, `app/api/eee_taxi_expenses.py` (`/api/eee-taxi/expenses`), `app/static/eee_expenses.js` (prefix `bx`), table `eee_taxi_branch_expenses`, tests `tests/test_eee_taxi_expenses.py`, revisions **0008** and **0010**.
  - **The flow:** Add on the page enters the date, branch, category, sub-category, amount, **Cash or Account Pay** (nothing is picked beforehand; Account Pay needs who is to be paid, with their account or UPI), the bill and a remark. It is **pending** and the accounts manager is told. **Cash**, approved, posts one locked "out" line in the khata on the expense's date (`post_expense`) and the dialog says what the cash in hand goes from and to. **Account Pay**, approved, is **To pay** until **Mark paid** (`POST /expenses/{id}/paid`) takes the day, the proof and the reference; it never touches the cash and needs no opening balance. **Reject** needs a reason. Whoever entered it is told each time.
  - **An expense dated before the khata's opening is approved with no khata line** (`in_opening`): the cash counted that day had already gone down by it. The row says so.
  - **Masters, Expense master** (page `masters.expenses`, glyph `headings`; `eee_taxi_expense_master.py`, `eee_expense_master.js`, prefix `em`, `/api/eee-taxi/expense-master`, table `eee_taxi_expense_heads`): sub-categories under two **categories**, **Operational Expense** (Parking, Puncture, Driver Conveyance, Client Rented Cab, Water Bottle Client, Dry Clean) and **Branch Expense** (Electricity, Water, Staff Welfare, Driver Welfare, Office Maintenance), his list, put in by the revision, **and Others under each, always last**. **The form asks the category first and then that category's own sub-categories** (`bxForFields`; the user, 28 Dec 2026: "it could either be operational expense or branch expense no use of having single list better use category sub category both sub category will have others"). A name stands once **in its category** (0010), so a sub-category is known by its category and its name together (`find`), and the khata line's remark names the category. A new name or category is carried to the expenses under it and to their khata lines, and an expense of the old list already under the new name comes under its category (`_take_in`, unless the name stands under both; the user had Parking made **Toll & Parking** on 28 Dec 2026); one in use is switched off and never deleted. Whoever has Add on it also has **+ New sub-category** in the expense form. The two categories are fixed in code (`HEADINGS`; `heading` is the column's name, and the word on screen is Category).
  - **An expense entered under the old list** with no category ("Others", which could be either) reads **No category yet**: **Approve asks the category and the sub-category** and files it in the same press (`ApproveIn.heading`, `expense_type`); it is never guessed. `eee_taxi_expense_types`, the old list, was dropped by revision 0015 (30 Dec 2026).
  - **An approved expense is neither changed nor deleted, by nobody** (the user, 28 Dec 2026: "the only option to delete should be from backend database after approval"): no button, and the server refuses. In the database it goes with its khata line (`khata_id`) or the cash in hand is wrong.
  - **The page opens on All**, so an approved expense stays in the list with its new status (the user, 28 Dec 2026: "my main screen for expense gets emptied"); Pending is a chip and the Waiting for approval card.
  - **The page's cards:** Cash in hand (only with See on the khata; it opens it), Waiting for approval, To pay from the account, Operational Expense and Branch Expense (the month's approved, cash and account apart). What waits for approval or payment is listed whatever its month. The home's Needs someone has both counts.
  - **Notes to office users:** `EeeTaxiNotification.user_id`, `notify_user` / `for_user` / `mark_seen_user`, `GET /api/eee-taxi/notifications` and `POST .../seen`, and the bell on the home card (`bxBell`).
  - **AppSheet's rows** (`scripts/load_branch_expenses.py`, its sheet's 2,927 rows since Jul 2025) come in approved as history with no khata line. **Not loaded to live**: ask first.
  - **My readings, not confirmed:** a payment may be corrected afterwards; an unpaid Account Pay is not held against anything; the khata and the book are one for the company, the branch a tag.
- **Cash that leaves the hand on another page stands in the Expense Book (31 Dec 2026).** The user: "Uniform and kit inventory manager is adding a bill for tissue box, added item qty, rate or amount then should have option to add gst percentage if any else amount is the total amount. 2) user will fill paid, not paid, payment proof not mendatory still should be there, paid will deduct from in hand cash and will reflect in expense. 3) the salary advance that anyione except HR issued using debit credit should also reflect in account expense book"; and on my four defaults: "okay build now we will match cash in hand once again keep all entry that belongs to expense in expense only". Code: `app/services/eee_taxi_expense_links.py` (the one place), revision **0019** (`gst_percent`, `gst_amount` on `eee_taxi_asset_lines`), `scripts/post_advances.py`, tests `tests/test_expense_links.py`.
  - **A linked line** is an expense with `source` "advance" or "kit_bill" and `source_id` the entry's or the bill's id: **approved, Cash, from the start**, under Operational Expense, sub-category **the advance's own line of Driver Debit Credit, "Salary Advance" or "Operation Advance"** (the user, the same evening, on a book that showed none: "cant see salary advance anywhere in sub category"; it was "Driver Advance" for two hours), or **Uniform & Kit** for a bill (renamed on the Expense master, the next bill follows the name the last one has). A sub-category the master lacks is added to it; an entry moved to the other advance line takes its expense with it. It goes out of the khata as any cash expense does (`post_expense`), and one dated before the khata's opening is in the book with no khata line. **It is made, changed and deleted with its origin and never in the book**, which neither changes nor deletes an approved expense; the row says "From Driver Debit Credit, entered by ..." and its Open shows the origin's own evidence or bill copy (`origin` on the expense's reply).
  - **An advance** (`sync_advance`, called by `_save` of the entries router; the delete takes it back): a Debit under Salary Advance or Operation Advance, entered in this app on Driver Debit Credit, **by anyone but HR**. **HR is an account that is not an admin and has See on Salary** (`is_hr`; on live the three accounts of the HR type), so an admin's advance is cash too. The line carries the day the advance was **given** (`advance_date`, else the entry's day), the entry's branch, and "Salary Advance to NAME (ID): remarks". The save's message says "Rs 270 is out of the cash in hand, in the Expense Book." (`cash_out` on the reply). HR's own advance, a penalty and an AppSheet row make none.
  - **HR gives the Salary Advance and everybody else the Operation Advance (31 Dec 2026, the same evening).** The user: "i dont wnt dispatcher o amit to give salary advance only HR will give salary advance, Amit or dispatcher will give only operational advance better dont show them option same goes for the HR he dont see operational advance option". The server refuses, in words, an advance line newly picked by an account that does not give it (`check_advance_line`, in `_save`); the form hid the line at first and since later that night offers all and says so (below). **An admin is not HR** (Amit is one), so an admin has the Operation Advance alone. An entry corrected under the line it already has keeps it ("Salary Advance (as entered)"). **December 2026 on live, at his word ("for december change all the salary advance except the one entered by HR to operational advance"):** the 15 Salary Advances Amit Kumar had entered (8 in this app, 7 in AppSheet, Rs 7,634) are Operation Advance, code 1024, `updated_by` "renamed to Operation Advance" so the AppSheet loader leaves them, Abdhesh Singh's 2,500 of 2 Dec among them (kept a Salary Advance on 7 Dec; his word now is all of them); HR's six (Rs 22,500) stay. On the December sheet they moved from Salary advance (HR) to Debit, and no net pay moved. The eight entered in this app stand in the Expense Book under Operation Advance (Rs 2,320, each given before the khata opened, so no cash moved); the sub-category "Salary Advance" my first posting had added to the Expense master was empty and is deleted. **AppSheet has no Operation Advance line**: a row loaded from it comes in as Salary Advance and is to be renamed by hand.
  - **Two cash books and a third advance (31 Dec 2026, the same night).** The user: "chandra is maintenance manager his cash going to be different from amits cash"; asked how, he took my first option ("ok do that as u suggestd"): **a separate cash for him, one Expense Book**; then "category for operational advance remains the operational expense ... user can redirect to debit credit to see who made that enty" and "create another category mainetnance advance that chandra will select while giving advance". Revision **0020** (`wallet` on `eee_taxi_branch_expenses`; "Others" under the new category).
    - **Who holds the maintenance cash** is one tick, **Maintenance cash** (`maint.cash`, under Maintenance in the rights grid, `ONE_TICKS` in `eee_rights.py` with Approve and pay; `holds_maintenance_cash`, `wallet_of` in `eee_taxi_approvals.py`). An admin does not hold it by being an admin. It is the khata's second wallet, `maint`, the one an Outside job card's bill is paid from.
    - **Three advance lines, one an account** (`gives`, `not_given_by`, `check_advance_line`): HR the **Salary Advance**, whoever holds the maintenance cash the **Maintenance Advance** (code 1029, added once to a master that began before it, `ensure_types`), everybody else, an admin included, the **Operation Advance**. **All three are offered to everybody** (the user, later that night: "dont hide the advances from each other keep open for all just let them select what they should ... otherwise they will get error"; for two hours the form hid the two that were not one's own): another's is told in the form's own line as it is picked (`not_yours` on the list's `lookups`, `not_theirs`, `dcReasonPicked`) and refused by the server on Save, in the same words. On the salary sheet a Maintenance Advance is in the Debit like the dispatcher's, and no penalty.
    - **In the book:** Operation Advance under Operational Expense, out of the cash in hand; **Maintenance Advance under Maintenance Expense** (the third category, `HEADINGS`), out of the maintenance cash (`ADVANCE_PLACE`).
    - **An expense stands in the book of whoever entered it** (`wallet`, set by `expenses.add`; an Account Pay too, though it moves no cash): approved in cash, it goes out of that wallet (`post_expense` reads `expense.wallet`). **A wallet has begun** on its opening's day, or for the maintenance cash with no opening the day of its first line (`khata.started_on`); a line dated before, or while it has not begun, is in the book and out of no cash, and an ordinary maintenance expense is not approved until it has ("The maintenance cash has not begun").
    - **The page:** a box of whose cash, **Both cash books / Cash in hand / Maintenance cash** (`#bxWallet`, `bxWallet`), opening on the viewer's own: the holder on the maintenance cash, whoever approves on both, everybody else on the cash in hand; the cards are that book's (`cards_by_wallet`), with a Maintenance cash card for the khata's readers and its holder; Paid by reads "Maintenance cash". **Open in Debit Credit** on an advance's row opens Driver Debit Credit on that driver in the month it was entered (`origin_at`, `bxToOrigin`, `abGo`), with See on that page; a kit bill's opens Uniform & Kit's Bills.
    - **Finding the lines another page posted** (the user, an hour later, on a book of 58 lines where the advances stood 44 lines down under the day they were given: "atleast show debit credit so that i know these entries are picked from debit credit. also there wull be bills related to unoform how i am gonna filter"): two chips beside the status chips, **From Debit Credit** and **From Uniform & Kit**, each with its count (`from:` in `BX_CHIPS`, `bxInChip`), and a **From** column (`bxFrom`: Expense Book, Debit Credit in colour, Uniform & Kit, AppSheet) with the Excel-like filter.
    - **On live that night:** the maintenance cash had no opening and nothing loaded, so his first advances will be in the book and out of no cash until the super admin sets its opening on the Khata book (wallet switch, Maintenance wallet).
    - **My readings, not confirmed:** nobody's rows are hidden, the box only chooses (he was offered hiding and took "as you suggested"); the category is what was bought and the wallet whose cash it was, so a dispatcher may file under Maintenance Expense out of the cash in hand; the maintenance cash may go below zero on an expense (a job card's bill may not); a kit bill marked paid always leaves the cash in hand; an expense entered before that night is the cash in hand's.
  - **A kit bill's line** (Uniform & Kit, Bills): Item, Quantity, **Rate**, Amount, **GST %**, Total. Quantity x rate fills the amount and an amount typed fills the rate; **the amount is before GST and with no GST it is the whole** (`akLineTyped`, `akLineSums`). What is kept as the line's amount, and so the stock's value and average cost, **includes the GST**; `gst_percent` and `gst_amount` stand beside it. The same item on two lines with different GST is refused.
  - **Paid or Not paid is asked on every bill** (the form refuses neither). **Paid** takes the day (the bill's by default) and an **optional proof**, and posts the bill's total, rounded to the rupee, as its line (`pay_bill`); **a bill is paid when its line exists**, there is no column for it. On the Bills list: the Payment column, **Mark paid** / **Correct payment** (Add; `POST /assets/docs/{id}/paid`), **Mark not paid** (Delete; `.../unpaid`), and Delete of a paid bill takes its line and the cash back. The proof is kept on the expense (`Payment`, `GET /assets/docs/{id}/payment`).
  - **`python -m scripts.post_advances [--from YYYY-MM-DD] [--write]`** lists, and with `--write` posts, the advances entered before the rule that have no line. **Run on live that evening with `--from 2026-12-01 --write`** at his word ("i asked you to just pick salary advance entries from the debit credit"): seven, all Amit Kumar's, Rs 2,050, each given before 28 Dec, the day the khata opened, so they stand in the book and moved no cash.
  - **My readings, not confirmed:** no approval for either (the cash has already left); an advance goes by who entered it, not by the line's name (most of Amit's airport parking is under Salary Advance); the day is the day it was given; a kit bill's line has no branch; Mark not paid needs Delete; the stock is valued with the GST; AppSheet's own advances of December (11, Rs 6,224) are not in the Expense Book: asked, not answered; an admin gives the Operation Advance alone, the super admin too.
- **Stages B and C (built 15 Dec 2026): the drivers' own login and pages.** The user's answers: show him the **salary slip once submitted** ("we are not showing the driver his running salary, only when salary is submitted"), the **assets assigned**, **cash pending**, "rest you can decide"; he gets a notification **when a cash collection form is filled for him, a debit or credit is created, an asset is issued**; the password is **set by the admin, the driver can change it, but the admin can always see it** ("don't hide from admin"). Code: `app/services/eee_taxi_notifications.py`, `app/services/eee_taxi_driver_portal.py`, `app/api/eee_taxi_driver_portal.py` (`/api/eee-taxi/me/...`), the `/login` routes in `app/api/eee_taxi_drivers.py`, `app/static/eee_driver.js` (prefix `dv`, pane `#pane-eee-me`, address `#eee-me/<view>`), the "me" group in `shell.js`, `dmLogin*` in `index.html`; tests in `tests/test_eee_taxi_driver_portal.py`.
  - **The login:** `User.driver_id` (the Truein ID) and `User.driver_password` (the password as set, readable by an admin only: `GET/PUT /api/eee-taxi/drivers/{master row id}/login`, admin only, from the Driver master's details, section "Driver's login", **and from the Users page** (the user, 15 Dec 2026: "why from the Driver master?"): Add User, business EEE-Taxi, type Driver shows a driver picker from the master (`umDriverList`, the shared list; in that small pop-up the list opens in the flow, `#userModal .drv-list`), fills his e-mail and name, and saves through the same login route; a driver's row on the Users page shows his Truein ID and password, and Edit shows the password as the box's placeholder; a password changed there updates `driver_password` too). **The password rule** (the user, 15 Dec 2026: "keep password as first 3 letters caps DEE@ddmmyy"): the first three letters of the driver's name in capitals, `@`, his date of birth as ddmmyy (Aman Mishra born 9 Jan 1998: AMA@090198; `rule_password` in `app/services/eee_taxi_driver_logins.py`); it is offered in the Add User and Driver master forms (`suggested` on `GET .../login`) and used by **Driver logins…** on the Users page (`GET /api/eee-taxi/drivers/logins/plan`, `POST /api/eee-taxi/drivers/logins`, admin only; `umLogins*`): a login for every Active driver without one, e-mail from Truein, with the skipped ones listed and why (no e-mail, no date of birth, a name under three letters, an e-mail another account has). **Made on live on 15 Dec 2026** for the Active drivers (see the user's message of that day); a driver with no e-mail in Truein (Vishal -) is skipped until HR adds one. Tests: `tests/test_eee_taxi_driver_logins.py`. The account is of the **Driver user type** (`permissions` = `eee_taxi` + `g:<Driver type>`; no page rights), full name = the driver's; the admin sets the e-mail (Truein's offered) and the password (6+), and can switch the login off. The driver's own change of password (`POST /api/auth/me/password`) updates `driver_password` too. **A password an admin can read is stored readable**: anyone with the database or an admin account can see every driver's password (told to the user, 15 Dec 2026).
  - **Locked down:** `check_eee_right` refuses a driver's account everywhere but `/api/eee-taxi/me`; the `/me` routes refuse an account with no driver behind it; a driver with no page rights sees no business page (`eeeCan` false everywhere), only his "My account" tiles (`isDriverUser`, `visibleTabs` gives `eee-me` alone).
  - **His home answers four questions in order (the user, 20 Dec 2026: "driver dashboard changes, yes go")**: **Today** (Attendance from Truein's punch; **Trips today**, his duties from the MIS by Driver ID with the next pick-up on the card and the list in the panel: time, client, guest, from and to, cab, Closed / Open / Pipeline, a platform day marked as such), **This month** (Days present; **Hours worked** with overtime or the hours owed; **My revenue**, the Trip Fare of his corporate trips and his Uber and Rapido days, the figure the senior and top revenue incentives go by; **Incentives**, where the four stand **in the salary sheet's own words and never an amount** -- "3 days more for the attendance incentive · Quality at risk" mid-month, "2 of 4 earned" on a whole month -- so the driver and HR can never read two answers), **My money** (Cash pending, Debits not taken, Last salary slip, Deposit held) and **My things** (Kit; **Driving licence**: Valid / N days / Expired / No date, red when it needs renewing, from `dl_expiry` on the master through `vmExpiry`). Location is a line under the sections, not a card. Code: `dvSections`, `dvLicence`, `dvIncentives`, `dvTripsPanel`, `dvRevenuePanel`, `dvIncentivesPanel`, `dvLicencePanel` in `eee_driver.js`; `trips_today`, `month` and the `dl_*` fields on `GET /me/home` (`trips_of_driver` in `eee_taxi_mis_query.py`, `fare_by_driver` for the month), `incentives` on each month of `GET /me/attendance` (`INCENTIVE_STATUS` in the portal service: the status columns of the sheet row, the amount columns never). The card still draws on a reply without `month` (a deploy half-way). Checked at 390px and 1400px against a seeded driver: 3 duties today, 67,800 of revenue, a licence due in 12 days, the four panels, no console error. **My readings, not confirmed:** a word of an incentive is not a pay figure; a platform day counts as a trip of the day; the licence expiry shown is whatever HR holds (Truein's, else the web app's).
  - **His home is a dashboard** (the user, 15 Dec 2026, on seeing a plain grid of tiles: "u could have showed driver attendance for the month and last month, his profile picture. cuold have showed his currrent location"; then, on a first version that stacked full cards one under another: "could have used notification icon for notification ... card could have value on top clicking card could show u the details. attendance card could show the todays and monthly presence absense on top and clicking can show calender for this month, last month button for last month"). `homeRender` in `shell.js` draws the card with an empty `#dvDash`; `dvDashboard` in `eee_driver.js` fills both. **The card**: his hiring photo (`/me/photo`, in place of the initials), department, branch, cab, and a **bell with the unseen count** (`dvBell`, opens Notifications; no list of notifications on the home). **One grid of compact cards, the value on top and the label under it** (`dvCards`, `.dv-stat`; two a row on a phone, four on a computer): Today (On duty since / Duty over / Not in, from `attendance_today`, the 10-minute copy on the master row), Days this month (present / days to work, with absent, OT and missed punch-outs under it), Cash pending, Debits not taken (credits due or to be recovered under it), Last salary slip (the **last submitted month's net pay**), Kit pieces with you, My location, and Deposit held for a rental driver. **Tapping a card opens its details in the one panel under the grid** (`dvShow`, `#dvDetail`; the same card again closes it): Today and Days this month open the **attendance panel** (`dvAttendancePanel`: **This month / Last month** buttons, today's punch, present of the days to work with a bar, absent, hours, overtime, missed punch-outs, and a calendar of the month coloured by `punch_days`: worked, on duty, no punch-out, no duty); a money card opens its figures and its latest five entries with a button to the full page (`dvPendingPanel`, `dvEntriesPanel`, `dvSalaryPanel`, `dvKitPanel`, fetched once a visit). The tiles come after the grid. **Attendance** comes from `GET /me/attendance` (`portal.attendance`: `fetch_timesheet_summary` for each month and one `fetch_punch_log` from the day before last month, run through `salary_sheet` on his row alone so the days to work, hours owed and overtime are the sheet's own; **no pay figure is sent**); unavailable without the Truein keys or when Truein fails, with the reason, and the rest of the home still shows. **My location**: Truein keeps no place with a punch, so the phone's position is sent when the home opens (`navigator.geolocation`, the phone asks his leave once; `POST /me/location`, one row a driver in `eee_taxi_driver_locations`, the last position only, `app/services/eee_taxi_driver_locations.py`), shown to him with the time and an Open map link, and **to the office in the Driver master's details** (section "Last location", `locations` on `/api/eee-taxi/drivers`, `dmLocationSection`). Checked with Playwright at 390px and 1400px against a throwaway SQLite database with Truein faked in-process. **My readings, not confirmed:** the last salary slip's net pay is on the home (it is a submitted month, so allowed); the location is the phone's at the moment the home opens, not a track; a driver who refuses the phone's permission is told so and nothing else happens.
  - **His pages, his own rows only** (by his Truein ID): **Notifications** (opening the list marks them seen; "N new" on the home tile), **My cash collections** (with the photos), **My debits and credits** (every section **but cash pending**, with the document, and where each stands: taken from the salary, not yet, to be recovered; the user, 28 Dec 2026, on Arzu's home saying 2,419 for a debit of 1,000 and 1,419 of Uber cash that stood on both cards: "debit should only show the debit and cash pending is separate thing"), **My salary slips** (submitted months only; the slip is the sheet's row in the Excel's columns, the HR-only notes left out: `SLIP_SKIP`), **My uniform and kit** (issues, history included, and the pieces with him), **My cash pending** (open MMT, Uber, Rapido entries). Read only; his own photo from `/me/photo`.
  - **Notifications** (`notify`, in-app only, no e-mail or SMS): a cash collection added (`add_collection`), a debit or credit added (`add_entry`), kit issued (`new_issue`), and **a salary submitted** (every paid driver: "Your salary slip for November 2026 is ready", my addition). A row changed or deleted sends none. Table `eee_taxi_notifications`.
  - **Not built, my readings:** no e-mail or push; a driver cannot accept or dispute an entry; the statement with a running balance of what he owes (the earlier Stage B idea) is not a page: the totals on My debits and credits (not taken yet, not paid yet, to be recovered) stand in for it; the rental deposit shows on his home only.

## Attendance in this app, to replace Truein: built 20 Dec 2026, running beside Truein

The user, 20 Dec 2026: "right now we are using truein app for driver attendance but in coming days we will make attendance using this app only". My advice, given and accepted in outline: the punch screen is the easy part; what hangs off Truein is the work. **The Truein ID is the driver's key in 20 columns across the app** (debit credit, cash collection, challans, kit, notifications, the gate, the MIS), so it stays the staff code for ever; and Truein is also the **employee master** (`rows_from_truein` copies about 25 fields: Active/Deactive, joining date, DOB, department, designation, branch, the **hours category** and the **shift**, which the salary sheet reads), so that master has to be owned here before Truein goes. Run it **in parallel**: our punches beside Truein's on HR Attendance with the differences flagged, nobody's pay moving; a full month agreeing before ours feeds the salary; the employee master last. What only this app can do, and the real prize: cross-check a punch against the gate (who left the hub with which cab), the trackers (did the cab move) and the MIS (did he run a trip).

**Decided by the user (20 Dec 2026):** a **geofence** -- a punch counts only near a branch, and **a branch has two locations** ("give two locations for branch": my reading, an office and a hub or parking, each a point and a radius); a **roster** -- the hours categories (11 / 12 / 15 hours) and shifts become a master here; **no face recognition for now** -- a selfie kept with the punch for HR to look at, no matching. **My defaults, not confirmed:** the driver punches on **his own phone** through his login (the guard at the gate keeps IN/OUT as it is); a punch the phone cannot send is **kept on the phone and sent on the next open**, with the phone's own time, and marked late when it arrives more than 10 minutes after it was pressed.

**The user, 21 Dec 2026: "make sure only the truein is used as of now and you keep this app attendance out of operation ... side by side we will can test the attendance here for a month and then we can easily switch".** So: Truein is the record; nothing operational reads `eee_taxi_app_punches` (the salary, the gate, the Day report and the driver's Attendance card all read Truein), only HR's comparison section and the driver's punch bar do, and the bar says **"Trial beside Truein — punch on Truein as usual."** The switch, when he says: the salary sheet's attendance source, the gate's `attendance_today`, the Day report's present and the driver's Attendance card move to the app's punches, and the employee master is owned here.

**Built (20 Dec 2026, the user: "why you didnt build attendance?").** Code: `app/services/eee_taxi_app_attendance.py`, `app/api/eee_taxi_app_attendance.py`, the `/me/punch` routes in `app/api/eee_taxi_driver_portal.py`, `app/static/eee_attendance_master.js` (prefix `am`), the `ap*` block at the end of `eee_hr_attendance.js`, the punch bar (`dvPunchBar`, `dvPunch`, `dvSendPunch`, `dvFlushQueue`) in `eee_driver.js`; tables `eee_taxi_branches`, `eee_taxi_branch_spots`, `eee_taxi_shifts`, `eee_taxi_app_punches` (new tables: `create_all`, no ALTER); tests `tests/test_eee_taxi_app_attendance.py`.
- **Masters, Attendance master** (page `masters.attendance`, glyph `geofence`; admins only on live until an admin ticks it for a type): the **branches**, each with up to two locations (`SPOTS_A_BRANCH`), a point and a radius (30 to 2,000 m, 150 by default); **Use my position** in the form fills the point from the phone of whoever is standing there. The **shifts** are seeded once from the driver master (one a shift name Truein carries, its hours from the drivers' category: 15 hours gets 8 offs, 11 and 12 get 4) and kept here; the start and end times are typed, never guessed from a name like "ETS MORNING 8AM". While Truein stands, a driver's own shift still comes from Truein; owning the assignment here is the step after Truein goes. Add, Edit and Delete by right on the page, each kept at once. **Live has no branch yet**: until one is entered, every punch counts wherever it was made and says so (`note`).
- **The driver's punch** (`POST /me/punch`, multipart: kind, lat, lng, accuracy_m, device_at, selfie): the big button at the top of his home opens the camera for the selfie (required: it is what replaces face matching), the phone says where he is, and both go with the punch. **Rules** (`punch`): an In on an In and an Out with no In are refused with the reason; an Out up to 20 hours after an In closes it and **belongs to the In's day**, so a night shift pairs across midnight; the nearest spot of an active branch is found by haversine (`distance_m`), **within = inside the radius plus the phone's own accuracy up to 100 m**; outside is **kept and marked, never refused** (HR decides); no position reads "No position came with the punch". The selfie is shrunk, kept like a challan's proof under `punches/` with a small picture, and sent back to him alone (`/me/punch/{id}/selfie`). The home carries `app_today` (open duty, first In, last Out, every punch of the day).
- **HR Attendance, "App punches, beside Truein"** (`GET /hr/app-punches?month=`, See on Attendance; the selfie's small picture and the full one for a click): one row a driver a day, Truein's In and Out from the register already on the page beside ours, where it was (branch, spot, metres, an **outside** pill), the selfie, and **Differs / Agrees** -- a day differs when one side has a punch the other has not, or the times are over `AP_MINUTES` (15) apart; chips All / Differs / Outside / Sent late. **Nothing here moves the salary**: that is stage two, after a full month agrees. The page's key of a driver is `id_key` (no case, no punctuation), the same as the server's.
- Checked end to end with Playwright against a throwaway database: the admin sets Vasant Kunj's hub from the phone's position, the driver punches in at it (within, 0 m) and out 612 m away (kept, marked outside), his home says which, HR's row reads In 13:11 · Out 13:12 · outside · Differs with the selfie's picture. 942 pass, 3 skip.
- **HR's hand on a punch (21 Dec 2026, the user: "Why HR attendence editing isnt built?" -- I had left it out of the first cut because nothing depended on the punches yet, which was the wrong call for a trial: HR meets a forgotten punch-out in the first week).** On the App punches rows: **Correct in / out** (a new HH:MM; the **first original is kept** in `original_at` and shown struck through before the new time, with a *corrected* pill whose tooltip is the reason), **Delete** (the button read Remove until Q-17; the row is **marked removed, never deleted**: it counts for nothing, the driver can punch again, and the day shows "Out 13:12 removed by admin" struck through with the reason), and **Add a punch for a driver…** (the shared driver picker; a punch the driver could not make -- a dead phone -- marked *by HR*, `source` "hr", no position or selfie, counted within, its note "Added by HR: <reason>"; a second In or Out on the same day is refused and points at the one there). **Every change needs a reason** of three characters or more (`_reason`); who and when are kept. Rights: Correct is **Edit** on HR, Attendance (`PUT /hr/app-punches/{id}`), Add is **Add** (`POST /hr/app-punches`), Remove is **Delete** (`POST /hr/app-punches/{id}/remove`) -- so the HR type (See, Add, Edit) corrects and adds, and an admin removes until HR is given the Delete tick. The new columns on `eee_taxi_app_punches` are added by the ALTER TABLE check (the table was on live a day before them). A removed punch is left out of `last_punch`, `today_of` and the month's In/Out (`_live`), listed under the day's `removed`; `edited` counts HR's hand on a day. The driver's home shows the corrected time. Checked in the browser: In 13:11 corrected to 06:30, Out removed, an Out added through the picker, each reading as above, no console error.
- **A cab uses the same geofence** (the user, 29 Dec 2026: "Use same geofencin for vehicle that you will use for driver attendance"). `active_spots`, `nearest_of`, `inside`, `fence_at` and `spot_name` in `eee_taxi_app_attendance.py` are the one rule; the punch, the vehicle master's "At the hub" (`_hub`) and a cab's Location (`fence_place` in `eee_taxi_fleet.py`) all call them. A cab inside a spot's circle reads **"Vasant Kunj Hub"** (branch and spot label) in Location on the vehicle master and Fleet, before OpenStreetMap's words, and is never geocoded; `at_spot` on each cab of `fleet.page`. A tracker states no accuracy, so a cab is inside within the radius itself. On live that day 36 cabs stood inside the Hub.
- **Not built, my readings:** a punch is not refused outside the geofence (HR sees it instead); the guard's IN/OUT is not a punch; the full selfie is not yet dropped after 90 days (`proof_data` / storage keeps it); no cross-check against the gate, the trackers or the MIS yet, which is the prize of stage two; HR's own corrections are not yet listed on one audit page (each sits on its row).

## Intellicar: the trackers in the cabs (client built 16 Dec 2026)

The user, 16 Dec 2026: "Truein api we already integrated other than that there is intellicar api as well i guess, check and integrate that too"; then the documentation, https://docs.intellicar.in/standard-api, and his own Apps Script (`~/Downloads/intellicar.txt`, which fills a Google Sheet "Vehicle Master" with speed, position, SOC, odometer, range and charging status). Code: `app/services/intellicar.py`, settings `INTELLICAR_USERNAME` / `INTELLICAR_PASSWORD` in `.env` (`intellicar_base_url` defaults to `https://apiplatform.intellicar.in`), tests in `tests/test_intellicar.py`. **The client is built; no page uses it yet.**

- **The API:** POST JSON to `apiplatform.intellicar.in`, `gettoken` with the username and password gives a JWT good for about 15 days, and **the token rides in the body** of every later call. Every time is **UTC epoch milliseconds**. A reply is good only when `status` is `SUCCESS`. Calls wrapped: `listvehicles`, `getvehicleinfo`, `getdeviceforvehicle`, `getlastgpsstatus`, `getgpshistory`, `getdistancetravelled`, `getdistancebulk`, `getlatestcan`, `getbatterymetricshistory`. Not wrapped (they move the vehicle): the Mosfet, immobilise and bulk lock calls.
- **The limits decide the design:** **24 history calls a vehicle a day**, 720 latest calls, at most 3 a second and 400 ms apart (the client keeps the gap itself, `_space`). So a page must never walk the fleet vehicle by vehicle for history: **`getdistancebulk` gives every vehicle's distance in one call** and is the one to use for a day's running.
- **Checked on the live account, 16 Dec 2026:** 182 vehicles, and **all 90 cabs of the vehicle master are among them** (92 others are older plates: the DL1NA series answers nothing, TS07 and HR26EJ7517 likewise). A day's bulk distance: 81 cabs ran, 13,981 km. `getlastgpsstatus` gives position, speed, heading, ignition and both batteries, fresh to the minute on the HR55 and DL52 cabs.
- **GPS history goes back at least a year** (the user asked whether it was 60 days): one cab answered for 2, 30, 60, 90, 180 **and 365** days back, 1,900 to 3,500 points a day, about one every 20 to 40 seconds. **So past tracking needs no store of our own for the data to exist** — but the 24 calls a vehicle a day do: asking the same cab's old trail twice in a screen spends the quota. Keep a day's distance, odometer and a thinned trail when we first read it.
- **`getlatestcan` gives more than the documentation lists:** `soc`, `odometer` (the real one, 148,561 km on a cab), `dte` (range left), `charging_status`, `fast_charge_indicator`, `ttc_hour_info` / `ttc_min_info` (time to charge), `battery_temp`, `parking_brake`, `vehicle_speed` and two alerts. `getdistancetravelled` gives `distance`, `startodo` and `endodo` (`lastignon` / `lastignoff` came back null).
- **Where it belongs first (my reading, not yet confirmed):** the MIS. A trip already carries Start Odometer, End Odometer, Total kms, Pick up Time and Drop Time, all typed by hand, and those kilometres drive the Capgemini, Decathlon, Dalmia, PWC and EY fares.
- **Two plates to watch when matching:** the account holds both `HR55AW7250` and `HR55AW7250-A`.

### The Fleet page and the store behind it (built 16 Dec 2026)

The user: "what is the standard approach ... make the best use of this api. make sure soon we will start creating trips in this app as well as attendance. all operations at one place". Built the way fleet operators do it: **pages never call Intellicar; they read a store of our own**, filled by Intellicar's push or by a budgeted poll, and trips and attendance will read the same store. Code: `app/services/eee_taxi_fleet.py`, `app/api/eee_taxi_fleet.py` (`/api/eee-taxi/fleet`, and `push_router` at `POST /api/intellicar/push`, included in `app/main.py` **without** the rights check), `app/static/eee_fleet.js` (prefix `fl`, pane `#pane-eee-fleet`, tab `eee-fleet`, address `#eee-fleet`), page `ops.fleet` (Operations; `eee_rights.PAGES`, `_RULES` with **See for everything on it**, `EEE_PAGES`, `SHELL_GROUPS`), tests in `tests/test_eee_taxi_fleet.py`.

- **Three tables, created by `create_all`:** `eee_taxi_vehicle_state` (one row a cab: position, speed, heading, ignition, `seen_at` = the tracker's own time, both batteries; `soc`, `odometer`, `dte`, `charging`, `fast_charge`, `ttc_minutes`, `battery_temp`, `can_at`; `source` push or poll), `eee_taxi_vehicle_days` (a cab's distance on India's day, from **one fleet-wide call**, kept for good), `eee_taxi_vehicle_points` (a thinned trail: a point when the cab moved 30 m, the ignition changed or a minute passed; **pruned after a week**, Intellicar keeps the year).
- **The poll** (`refresh_state`, `GET /fleet/refresh?budget=8`): the stalest cabs of the vehicle master first, as many as fit in the budget (about two calls a second), a cab at most every 2 minutes, its battery every 10; a tracker that answers nothing is counted failed and still stamped, so it does not starve the rest; a cab the push keeps fresh is left alone. The page calls it on open and every 30 s while open. **The sync** (`sync_days`, `GET /fleet/sync`): today's distance at most every 2 hours, yesterday's once more after the day is over, then `prune`; the page awaits it on open so the first picture has the kilometres.
- **The push** (`push`, `POST /api/intellicar/push`, header `X-Intellicar-Secret` = `INTELLICAR_PUSH_SECRET` in `.env`, **to be set on Vercel too**; 503 while unset, 401 when wrong): Intellicar's `{"bulkData": [{"vehicleno", "type": "gps" | "can", "data": {...}}]}` or one record; a GPS record moves the state (never backwards in time) and may add a trail point; a CAN record updates the battery; plates not in the master are counted and ignored. **Not switched on yet:** Intellicar has to be given the URL `https://pallia-eee-billing.vercel.app/api/intellicar/push` and the header; they offer HTTPS push for fleets under 500 devices, batched every 10 to 60 s (`docs.intellicar.in/data-push-pipline`). Until then the poll does the work.
- **The page:** cards (Cabs, On the road = moving + engine on, Parked with no-signal, Km today, Charging with the electric count and those under 20%), chips (All, Moving, Engine on, Parked, No signal, Electric, Charging), a search, the **map** (Leaflet 1.9.4 from cdnjs with OpenStreetMap tiles, loaded the first time the page opens; a coloured dot a cab, green moving, amber engine on, grey parked, red no signal) beside the **list** (status, km today, charge, how long ago). A tap on a cab: its details (driver today **from today's MIS trips by Cab No**, an open trip first; odometer; charge, charging, time to full; range; 12 V battery; source) and **Trail for the day** (`GET /fleet/trail?vehicle_no&day`: from the store, else read from Intellicar once, thinned, kept, drawn with start and end). Status: no signal after 6 quiet hours; moving at 3 km/h and over with the ignition on; else idling; ignition off is parked. Checked with Playwright at 1400px and 390px against a throwaway database with Intellicar faked in-process.
- **Next on this store (my plan, the user's choice which first):** MIS trips auto-filled from `getdistancetravelled` for the trip's window (Total kms, start and end odometer) with the typed figure kept beside it; Hub In and Hub Out from geofences round the branches and the airport; the trip form showing an EV's range against the trip; attendance cross-checked with the ignition (punched in but the cab never moved; moved before the punch); alerts (no signal, low charge, moving outside duty hours).
- **My readings, not confirmed:** one poll budget of 8 s a request (Vercel's function limit); the dead plates on the account (DL1NA, TS07, HR26EJ7517) are simply never in the master; the map tiles come from OpenStreetMap's public server (free, fair use; a tile key is needed if the page is opened by many all day).

## The morning nobody could log in (23 Dec 2026): never do database work after the response

The user, with a phone photo of the sign-in page: "app giving sudden error at login what is the reason" --
"The server answered 500, with no reason given". **Cause:** the per-request usage log (`api_usage_events`,
`capture_api_usage` in `app/main.py`) was written **in a background thread after the response had gone
out**. On Vercel an instance is **frozen the moment it has answered**, so a thread frozen halfway through its
transaction left a Postgres session "idle in transaction" through Supavisor for as long as the instance
slept -- one was found 11 minutes into that logger's own `SELECT ... FROM users`, earlier eight of them, one
mid-`INSERT INTO api_usage_events`. The pooler of a Nano instance has a handful of backends; enough frozen
transactions and there were none left. Measured: a cold login waited **37 s** for a connection (a warm
instance that already held one answered in 0.13 s, which is why it looked random), Vercel's runtime log read
`engine.raw_connection()` failing even on static files, and the phones saw a bare 500 because the function
died before FastAPI could write a JSON reason.
**Fix:** the event is written **before the answer returns**, in one session and one transaction, awaited off
the event loop (`run_in_threadpool`); the executor is gone. `tests/test_api_usage_logging.py` holds it: the
row is on the table the moment the response is back, and nothing about the log may run after it.
**The second leak, closed the same hour:** FastAPI 0.118+ runs a `yield` dependency's exit code **after the
response is sent** by default (`scope="request"`), so `get_db`'s `close()` -- the rollback that ends the
request's transaction -- could be frozen with the instance too. Every one of the 258 `Depends(get_db)` is
now `Depends(get_db, scope="function")`, which closes the session before the answer goes out; the suite
passed unchanged (no handler returned a lazy ORM object), and
`test_every_request_session_is_closed_before_the_response_is_sent` refuses a bare `Depends(get_db)`.
**The rule this leaves:** on Vercel, **nothing may touch the database after the response is sent** -- no
thread, no `BackgroundTasks`, no executor. Analytics that is not worth the request's time is not worth
writing. (The Supabase REST analytics post that was still fired off a thread is gone since 31 Dec 2026.)
**How to see it again:** `pg_stat_activity` on live -- `state = 'idle in transaction'` with
`application_name = 'Supavisor'` and `now() - xact_start` in minutes is the signature; `max_connections` is
60 and `idle_in_transaction_session_timeout` is 0, so nothing on the server side ever cleans such a session
up. **The user declined a server-side `idle_in_transaction_session_timeout` on the role (23 Dec 2026: "the code
fixes are enough")**, so do not propose it again; if a login ever slows to seconds again, `pg_stat_activity`
is the first thing to read, and the two tests in `tests/test_api_usage_logging.py` are the rule.

## The second morning nobody could log in (24 Dec 2026): one phone in a loop

Same symptom as the day before -- the site not answering, fifteen pooled sessions "idle in transaction"
waiting on `ClientRead` right after their first `SELECT users` -- and a different cause. `api_usage_events`
gave it in one query: **`/api/eee-taxi/me/home` 4,444 times in 50 minutes, all from vinod.kumar@eeetaxi.com**
(5,879 in three hours; a normal morning is 350 requests in all). His account is a **driver login that is also
of the Dispatcher user type**, and `homeRender` in `shell.js` looped for exactly that: his modules carry
figures, `shellSummary` gives a driver `null` and never sets `_shell.sum`, so the "draw again when the figures
land" branch fired at once, for ever, and every pass fetched his driver home. Seven requests a second from one
phone starved the function's threadpool (each request's auth dependency had opened its session before the
handler waited for a thread, which is the idle transaction), and the pooler had nothing left for anyone.
**Fix:** the redraw waits for a summary that actually landed (`sum && _shell.home`) and a driver never asks;
guard `test_the_home_never_redraws_itself_on_a_summary_that_did_not_land`. **The lesson:** when the pooler is
full, read `api_usage_events` by minute and by user before anything else -- a flood from one account is a
client loop, and the server cannot stop it; the phone must close the app to pick up the fix. The user has not
said whether a driver login should ever carry an office user type; nothing refuses it.

**The user's answer, the same morning: "same person can not have two type of login"**, and for Vinod: "delete
driver login for vinod kumar driver make him just dispatcher ... stop his access of dispatcher account until he
provides a separate id". **Done on live at his word, 24 Dec 2026:** his one row lost `driver_id` and
`driver_password`, kept its Dispatcher type and e-mail, and was switched off (`is_active = false`). Nothing else
moved: his trips, entries and collections are keyed by his Truein ID and by name, `api_usage_events` by the row's
id, and the row still exists. **The rule, in `_one_kind_of_login` in `app/api/auth.py`** (register and update): a
row with `driver_id` is of the Driver type alone with no page tick beyond it, and the Driver type goes to no
other account; the message says to make a second account with another e-mail. E-mail was already unique
(`users.email`, and `save_login` refuses another account's address). Test
`test_one_person_has_one_kind_of_login`. **A driver who is also office staff gets two accounts**: the driver
login's address need not be Truein's -- the Add User form only *offers* it and the admin may type any address,
such as `<name>.driver@eeetaxi.com`; no mail is ever sent to it, it is only his username. **A changed e-mail in
Truein changes nothing here**: the login row keeps the address it was made with, `sync_drivers` never touches
`users`, and the Driver logins plan makes one only for an Active driver *without* one (by Truein ID), so the old
login keeps working and no second one appears; the data is keyed by the Truein ID either way.

## The guards against a third morning (24 Dec 2026): pool, limit, brake, cron-owned Truein, Health

The user, after the second outage: "give a thorough check of code, vercel, supabase settings so that wont
repeat again", then "fix everything, do your best, use the most standard approaches". The review found six holes
and all six are closed; each has a test, most in `tests/test_rate_limit.py`, `tests/test_health.py` and
`test_the_browser_brakes_a_page_in_a_loop_and_the_server_never_holds_a_session_through_truein`.

- **The pool is small and fails fast** (`app/database.py`): on Postgres `pool_size=2, max_overflow=3,
  pool_timeout=10, pool_recycle=300`. SQLAlchemy's defaults (5 + 10, a 30 s wait) let one serverless instance take
  every backend the pooler has -- it showed 15 on both mornings -- and then hang every request for half a minute.
  A request that gets no connection in 10 s is answered **503 with Retry-After: 5** (`database_busy` in
  `app/main.py`) instead of pinning a function. SQLite keeps its own pool.
- **A limit per account** (`app/services/rate_limit.py`, `throttle` in `app/main.py`, `RATE_LIMIT_PER_MINUTE` in
  settings, **120** a minute, 0 switches it off): a sliding minute a caller, in memory per instance, checked before
  any work; over it, **429 with Retry-After** at no cost in threads, connections or log rows. Signed in, the key is
  the account; signed out, the address. The page, its files, the service worker and the manifest are never
  counted, so a refused phone can still reload. The outermost middleware on purpose. `tests/conftest.py` sets it
  to a million because a test hammers one account; the limit's own test lowers it.
- **The browser brakes a loop** (`apiBrake` in `index.html`, `API_BRAKE_MAX = 40` an address in
  `API_BRAKE_WINDOW_MS = 10000`): the one request helper refuses an address asked for too often and says so; the
  invoice run posts through `fetch` itself and is not counted. This morning's loop was 70 a 10 s.
- **No request handler syncs Truein any more** (the cron does, every 15 minutes): `sync_if_stale(db)` is gone
  from the challans, entries, drivers, HR, MIS and Driver Revenue routers, and `attendance_today(db)` reads the
  copy on the master row -- only the cron passes `refresh=True`. Until then each such request held its database
  session through a 20 s Truein call whenever the master was stale. The "Sync from Truein now" button still syncs
  by hand (`POST /drivers/sync`). The fleet poll, the trail, the places, the trip map and the tracker-km read
  now **commit before they call Intellicar or OpenStreetMap**, so no pooled backend is held through a call out.
- **Every request's duration is logged** (`duration_ms` on `api_usage_events`, an ALTER TABLE check), **the log is
  pruned behind 90 days**, and **a health job every 5 minutes** (`/api/cron/health` in `vercel.json`,
  `eee_taxi_health.check`) tells every admin through the bell, once in 30 minutes, when a pooled session is idle
  in a transaction over 60 s, one account sends 300 requests in 5 minutes, or 10 server errors land in 5 minutes
  (kind `health` in the notifications; a bell note of that kind opens the Health page).
- **Admin -> Health** (`GET /api/admin/health`, admins only; `app/static/eee_health.js`, prefix `hl`, pane
  `#pane-admin-health`, tab `admin-health`, page `health` in the admin group, glyph `pulse`): requests by minute
  for the hour and by account for 5 minutes, the slow ones, the database's sessions idle in a transaction (from
  `pg_stat_activity`; "not Postgres" on SQLite), this instance's pool, the crons' last runs and the warnings sent.
  Checked with Playwright at 1400px and 390px: six cards, the busiest account named, the brake stopping the 41st
  call, the server's 429 after 120, another account untouched, no sideways scroll, no console error.
- **Vercel's function max duration is 90 s** (set through the project API, `resourceConfig.functionDefaultTimeout`;
  it was unset, so a hung request could hold a backend for the platform's default). The longest honest work -- the
  salary sheet, a 50 s fleet poll -- is under it.
- **Settings read that day and left as they are:** Supabase on the transaction pooler (6543), `max_connections` 60,
  the pooler's own pool about 15, `statement_timeout` 120 s, `idle_in_transaction_session_timeout` 0 (the user
  declined it on 23 Dec); Vercel in bom1 by `vercel.json`, Fluid on, crons as in the file. 900 MB of the 1 GB
  database is invoice PDFs and documents still in table rows (`scripts.move_files_to_storage`), which is cost and
  not a cause of downtime.
- **My readings, not confirmed:** 120 a minute and 40 an address in 10 s as the two limits; the health job's three
  lines; the log kept 90 days; the 90 s cap.

**The second review, the same afternoon** (the user: "review again and find any bugs that can again crash the
app"; "when i was trying to apply client filter in MIS tab i used to get signed out ... many times"; "can i use
native mobile controls to go back"):
- **The sign-outs were the token's 8 hours.** The log showed the 401s of 23 Dec with no account behind them -- an
  expired token decodes to nobody -- on `/api/eee-taxi/mis` and `/mis/values`: a dispatcher signed in at 08:30 was
  thrown out at 16:30 by the next click, and on the MIS every filter was a click. **The session slides now**:
  `POST /api/auth/refresh` gives a signed-in user a fresh token, and the page (`authKeepAlive`, `authRefreshIfDue`
  in `index.html`) asks every 10 minutes while the tab is in front of someone and the token has under 2 hours
  left. A tab idle 8 hours still ends at the sign-in page. **A driver's login lasts `DRIVER_TOKEN_DAYS` (30)**, as
  a phone app's does (`_token_for` in `app/api/auth.py`); 150 drivers signing in every morning was the alternative.
  Test `test_a_signed_in_user_renews_the_token_and_a_driver_keeps_his_for_a_month`.
- **Two holes in the morning's own work, closed:** the signed-out limit was the same 120 a minute **by address**, and
  a hub's WiFi puts a hundred drivers' phones behind one address at 08:00 -- it is now five times the account's
  (`limiter_signed_out`); and anyio's thread pool stayed at its default 40, which is what the flood exhausted -- it
  is 80 (`THREADS` in `app/main.py`). The stuck-session read was also run against live (it answers; 0 stuck).
- **Back is the browser's history now** (`pageAddress` pushes an entry a page, `navOpenCurrent` opens the page an
  entry names, `navStay` keeps the page when Back only closed a pop-up; `mBackPressed` in `eee_mobile.js` runs at
  every width). The phone's Back button, the swipe from the edge and a computer's Back and Forward step through the
  pages opened, and close a form or a viewer first; until then Back always went home and a computer's Back did
  nothing. A finer address set within 400 ms of its pane's (`#eee-hr` then `#eee-hr/salary`) is one step. Back from
  the home leaves the app on Android, as any app does. Checked with Playwright at 1400px and 390px: two pages, Back,
  Forward, a form closed by Back with the page kept, Back to the home, no console error.
- **Looked at and left:** every list and export is bounded (`page_size` capped, the MIS export truncates, Driver
  Revenue 400 days, the cash report 93 days); uploads 4 to 5 MB; the cron and Intellicar's push count as one address
  under the signed-out limit; the login already locks an account after eight wrong passwords.

## Scheduled syncs: Vercel's cron keeps the store fresh with nobody on a page (23 Dec 2026)

The user, after the login outage: "km-today is always zero, why?", "fix the issue if we need scheduled syncs
for driver attendance (truein) or vehicle master (Intellicar)", "location shows text at some places and at
other places just lat long why?". Until that day every sync ran only while someone had a page open, so at
08:00 the fleet read No signal on 63 of 90 cabs. Code: `app/api/cron.py` (three jobs, included in
`app/main.py` without the rights check, like the push), the `crons` block of `vercel.json`, `cron_secret`
in `app/config.py`, `sync_today` and `name_places` in `app/services/eee_taxi_fleet.py`; tests
`tests/test_cron.py`. **`CRON_SECRET` is set on the Vercel project and in `.env`** (made 23 Dec 2026, never
printed): Vercel sends it as `Authorization: Bearer ...` by itself; without it every cron call is refused.
- **Km today was 0 because Intellicar's fleet-wide distance call answers only for finished days** -- for the
  day in progress it returns 0.0 for every one of the 182 vehicles (checked 08:45 IST; yesterday's gave 87
  cabs and 14,062 km). So `sync_days` now reads **yesterday alone**, once, final; today is `sync_today`:
  **cab by cab with `getdistancetravelled`**, the stalest first, within a budget, a cab at most every
  `SYNC_EVERY` (2 h) -- 12 of its 24 daily history calls, leaving 12 for its trails -- with the odometer it
  started and ended on. 19 Dec 2026 is still 0 on live for the old reason (nobody opened Fleet on the 20th).
- **The three jobs** (schedules are UTC): `/api/cron/fleet-state` every 10 min (20 s of position polls,
  about 40 cabs, so each cab every ~25 min until the push is on; then words on a few standing cabs);
  `/api/cron/fleet-days` every 2 h at :07 (today cab by cab within 45 s, yesterday's final figure, the
  week-old trail pruned); `/api/cron/truein` every 15 min (today's punches at most every 10 min, the driver
  master at most every 30 min). About 250 invocations a day, I/O-bound; the cost is their cold starts.
- **Location in words** (`name_places`): a place was looked up only when a cab's details were opened, and
  on live one cab had ever been. The cron now names the positions of **standing** cabs -- parked first,
  then no-signal at its last position -- at most 8 a run a second apart (Nominatim's one-a-second rule),
  kept with the position and re-done when the cab moves 150 m. **A moving cab keeps its map link** on
  purpose: its words would be stale within a minute. **A cab standing with its engine on is named too** (`STANDING`: parked, idling, no signal, in
  that order; the user, 29 Dec 2026, on a column of lat, lng: 8 of the 29 unnamed cabs were idling at 0 km/h). **A moving cab reads "Near <locality>"** (the user, 29 Dec 2026, on a screen of cabs on the road still reading lat, lng): the closest words kept within 2 km (`NEAR_WITHIN_M`), its own, another cab's or a branch spot's, with the road dropped (`named_spots`, `near_place`); with none near, it is looked up last in the queue at Nominatim's zoom 14, locality and city alone (`MOVING_ZOOM`). On live that hour 6 of 20 moving cabs read Near at once, the rest waited for the cron.
- **One run of a job at a time** (`app/services/eee_taxi_jobs.py`, table `eee_taxi_job_runs`): on the first
  morning the schedule's 09:37 run and a run started by hand a minute earlier overlapped, asked Intellicar for
  the same cabs twice and both tried to insert the same (cab, day) rows -- the second commit hit the primary
  key and the job answered 500. A job is claimed with one UPDATE and released with what it did (or why it
  failed); the claim lapses after `LEASE` (8 min) so a run that died does not block the next. Short
  statements each their own transaction, so it is safe through Supavisor's transaction pooling, where a
  session-level advisory lock would not be. `sync_today` also commits a cab at a time and lets the other
  run's row stand on a collision. `GET /api/cron/status` (with the secret) says when each job last ran.
- **Every 5 minutes, the whole fleet (29 Dec 2026).** The user asked how often a position changed (each cab every
  20 to 25 minutes with nobody on Fleet) and agreed to the recommendation: `/api/cron/fleet-state` runs `*/5` and asks
  **three cabs at once** (`refresh_state(..., workers=3)`, `_refresh_parallel`: the Intellicar calls in threads, the
  answers applied on the request's own thread, joined before the answer goes out); the client's own 400 ms gap keeps it
  under Intellicar's 3 a second. Measured from this PC: 90 positions in 36 s; with half the batteries a run about 54 s of
  the 55 s budget, and a cab cut off is first in the next run. Per cab that is 288 position reads a day of the 720.
  **The words are their own job**, `/api/cron/fleet-places` at `2-59/5`, at most 45 a run inside 55 s. **The vehicle
  master has Lat, Lng (with the map link) and Location (the words, or a dash) as two columns.**
- **The push stays the real fix for Live**: give Intellicar `https://pallia-eee-billing.vercel.app/api/intellicar/push`
  and set `INTELLICAR_PUSH_SECRET`; a pushed cab is never due in the poll, so the cron then costs nothing.
- **My readings, not confirmed:** 12 history calls a day for km is the right split against trails; Truein's
  punches every 15 minutes all day (the night shifts punch too); 8 geocodes a run.

## Code standards, enforced since the review of 18 Dec 2026

The user, 18 Dec 2026: "review full app code make sure it is standard and using best knowledge". What the review put in place; the open recommendations were given to the user in the session's report.

- **Lint:** `python -m ruff check app scripts tests` must pass (config in **`ruff.toml`**, and pytest's in `pytest.ini`: pyflakes and pycodestyle, 200-column lines, long lines and a few style choices the code already makes ignored; `tests/*` may import fixtures). **Never put a `pyproject.toml` at the root**: Vercel's Python builder then installs dependencies from it instead of `requirements.txt`, which took the live app down for ten minutes on 18 Dec 2026 (the build reads "Installing required dependencies from pyproject.toml" and every import fails at runtime). `ruff` is in `requirements-dev.txt`. **CI is written but not in place**: the GitHub token in `.env` has no `workflow` scope, so a workflow file cannot be pushed. The file is ready (ruff, then the suite, on Python 3.12, SQLite, every external key blank) and goes in as `.github/workflows/ci.yml` once the token has that scope or someone adds it through GitHub's web editor.
- **The tests are order-independent and green** (905 pass, 3 skip on 19 Dec 2026, after the LR bot's five test files went with it): fixtures make their users with `tests.conftest.make_user` (`POST /api/auth/register` works only on a fresh database, so modules used to pass alone and fail after others); the three skips are the USB-token tests, which need `pkcs11`; every test that a rule change had left behind was brought up to the rule (the 16 Dec admin delete, the protected `/calculate`, the CSV headers of today, the Excel columns, documents appended before DSC signing, Tally's `&#4;` marker). Run with `-p no:randomly` (set in `pytest.ini`).
- **Time:** `app.utils.clock.utcnow()` everywhere in `app/` and `scripts/` (naive UTC, the shape every table keeps); `datetime.utcnow()` is deprecated in Python 3.12 and is not to come back.
- **Security:** every answer carries `X-Content-Type-Options: nosniff`, `X-Frame-Options: SAMEORIGIN` and `Referrer-Policy: strict-origin-when-cross-origin` (`security_headers` in `app/main.py`; Vercel adds HSTS); **eight wrong passwords in a row lock an account for fifteen minutes** (`LOCK_AFTER`, `LOCK_MINUTES` in `app/services/auth.py`; `failed_logins`, `locked_until` on `users`; the login answers 429 with `Retry-After`; an unknown e-mail still reads as wrong credentials; the drivers' passwords follow a known rule, which is why); the Intellicar push secret is compared in constant time.
- **Scripts' versions:** `_versioned_index` in `app/main.py` replaces each `?v=` in `index.html` with a hash of the file when `/` is served (the tags keep a date as a placeholder). Nobody bumps a version by hand any more.
- **There is no dormant code any more.** `app/api/_dormant/`, `app/services/_dormant/` and `app/workers/` held the old Billing upload and job routes, the queue and the worker; they were deleted with the LR bot on 19 Dec 2026, and `ruff.toml` no longer excludes them.

## No password on the masters (18 Dec 2026)

The user, 18 Dec 2026: "no need to keep any password on master just user based accesss and all access to admin". The shared **masters edit password is gone from every master**: the page's own See/Add/Edit/Delete decides, and an admin has every right (`app/services/eee_rights.py`, which already guarded these endpoints). Checked before the change: of 128 active accounts only the **4 admins** had Edit on any master, so nothing was widened.

- **Gone from:** the PWC, EY, MongoDB, Capgemini, Dalmia and Decathlon rate cards, Client entities, Cost centres, the Vehicle master (rows, CSV import, dispatchers) and the Driver master. `check_edit_password` is no longer called from any of them; `edit_password` stays on the request models as `Field(default="")` **accepted and ignored**, so an older page in someone's browser still works. (`mstUnlock`, which handed every master an empty password, left Edit dead on five rate pages until 24 Dec 2026 and is gone: see Q-9.) The padlock buttons, "Forgot password? Reset" and "Change password" are gone with `rcResetPassword` and `rcChangePassword`.
- **No password anywhere since 31 Dec 2026** (the user: "no one needs passwords to edit any master or modules , edit rights are user specific admin have all rights otherwise a user can also have edit or delete rights but that admin will allow from the rights table"). **Documents** was the last page that asked: a saved entry is changed with Edit and deleted with Delete on Billing, Documents, and its buttons follow the ticks (Edit reads Open for a reader). `app/api/eee_taxi_rates.py` (`/rates/password`, `/reset`, `/unlock`), `check_edit_password`, `has_edit_password` and every `edit_password` field are deleted. **Never add a password to a page**; guard `test_there_is_no_edit_password_anywhere`. The column `edit_password_hash` is read by nothing and stays for one deploy, since the code before still selected it: a later revision drops it.
- **Tests** were brought to the rule rather than deleted: a master's save is 200 without a password, a password an older page sends is ignored, and a user without the right still gets 403 (`test_saving_needs_edit_on_the_page_and_no_password` in the cost centre and rate card suites).

## The vehicle master, rebuilt (18 Dec 2026)

The user, 18 Dec 2026: "check the vehicle master in appsheet excel and improve this web apps master also use intellicar for status of charging, location each master should have a dashboard". Code: `app/services/eee_taxi_vehicles.py` (the row), `app/services/eee_taxi_vehicle_docs.py` (the papers), `app/api/eee_taxi_vehicles.py`, `app/static/eee_vehicles.js` (prefix `vm`; the inline script of `index.html` is gone), the section `#mstVehicles` on the page standard, `scripts/load_vehicle_master.py`, tests in `tests/test_eee_taxi_vehicle_master.py`.

- **Loaded to live on 18 Dec 2026** from the day's "Appsheet.xlsx": all 90 cabs took AppSheet's fitness, insurance and road tax expiry, dispatcher and customer (make and availability kept ours, as AppSheet disagreed on availability for 36). A backup of the master as it was first is in that session's scratchpad. **By AppSheet's own dates 55 of 90 insurance policies and 71 of 82 road tax entries are already expired** (many read 03/01/2026, 31/03/2026): either AppSheet was never updated after renewal or they lapsed, so the page shows a large red Papers expired card until someone types the real dates. Pollution expiry is empty for all 90 in AppSheet too.
- **Availability follows the hub gate** (the user, 18 Dec 2026: "this Availability and Unavailability data was linked with the IN /Out in appsheet app"): `set_availability` in `eee_taxi_vehicles.py` writes one cab's availability without touching the rest of the master, and `eee_taxi_gate.take_out` sets **Not Available**, `bring_in` **Available**; deleting an entry still out gives the cab back (`remove` in `app/api/eee_taxi_gate.py`). It is saved in the gate's own transaction (`commit=False`). Editing availability by hand on the master still works, to put a cab right. Test: `test_a_cab_out_of_the_hub_is_not_available_and_is_again_when_it_comes_in`. **My reading, not confirmed:** a cab marked Not Available for repair is set Available when it returns through the gate, since the gate is the only thing that moves it automatically.
- **Dispatcher is a person, picked from a list** (the user, 18 Dec 2026: "Dispatcher is the name of dispatcher under which the cab is assigned keep the column with a drop down of dispatcher names to select from"). AppSheet's A/B values are kept until someone changes a cab (an existing value stays selectable, `vmChoices`). The list is a master of its own on the vehicle master's row (`EeeTaxiVehicleMaster.dispatchers`, `tidy_dispatchers`, `get_dispatchers`, `save_dispatchers`, at most 60, trimmed, blanks and repeats dropped), edited from the page's "..." menu under **Dispatchers…**, one name a line, with the masters password (`PUT /api/eee-taxi/vehicles/dispatchers`). **Seeded on live 18 Dec 2026** from the Dispatcher Name used on MIS trips since 1 Oct 2026, keeping the names with 10 trips or more; the spelling variants the sheet holds (Munesh / Munesh Singh, Lalit / Lalit Mohan, Deepak / Deepak Shokeen) are for the user to tidy in that list. `rcModal` grew a `textarea` field type for it.
- **The row has AppSheet's fields** (`CSV_FIELDS`, so the CSV import and the Excel download carry them): `fitness_expiry`, `insurance_expiry`, `tax_expiry` (with the older `pollution_expiry`), `dispatcher` (the dispatcher the cab is assigned to) and `customer` (the client the cab is attached to: AD-HOC, TATA-PLAY). **Every date is tidied to DD/MM/YYYY** (`tidy_date`: d/m/y, d-m-y, y-m-d, d.m.y, d/m/yy; anything else stays as typed, so a master saved before still loads; `date_of` reads it back). (Since Q-18 a cab is a row of `eee_taxi_vehicles`: a new field is a column there and a revision.) Make and availability are unchanged in meaning (PDFs, Tally, the gate, the fleet).
- **The office's FITNESS & INSURANCE REPORT** (the user, 29 Dec 2026): `python -m scripts.load_vehicle_papers "<workbook>"
  [--write]` takes the registration date, chassis, engine, fitness and insurance expiry, **insurance provider and policy
  number** (two fields of the cab since revision **0012**, in its details, form and Excel) from sheet "INSURANCE FITNESS"
  and the tax expiry from "VEHICLE TAX" (its unlabelled columns ignored, his word). **Every date there is DD/MM/YYYY** (his
  word); a date cell shown month first with a day of 12 or less is one a US-English Excel flipped and is swapped back. A
  blank cell empties nothing; HR55BA1313 keeps its engine number CN25090154 (the sheet drops a digit). **The make is the sheet's since 29 Dec 2026** (the user: "split as per sheet"): 40 Tigors read "TIGOR- XR" and 30 "TIGOR- XR.EV", and `get_vehicle_rows` no longer reads "TIGOR- XR" as TIGOR-EV (the rule of 8 Oct 2026). A new invoice and a Tally voucher print the cab as "HR55AT5482(TIGOR- XR.EV)"; the Tally cost centre is found by the plate and does not move; Dalmia and Decathlon price by the word TIGOR; Driver Revenue's Model has three makes. The bundled `vehicle_master.csv` (a new database's seed) still says TIGOR-EV.
- **The papers** (`DOCS`): RC, Insurance, Fitness certificate, Road tax receipt (**the four required**: AppSheet kept files for these), Pollution certificate, Permit, Other (up to 10). Table `eee_taxi_vehicle_docs`, one a kind a cab (unique index `ux_eee_taxi_vehicle_docs_one_a_kind`, "other" excepted), the file under `vehicle-docs/` in `billing-files` or in the row, 4 MB, photos shrunk, PDFs checked; sent `private, no-store`, no small pictures (most are PDFs). Routes `GET|POST /api/eee-taxi/vehicles/{plate}/docs`, `PUT|DELETE|GET .../docs/{id}`: See reads, **Add uploads, Edit replaces, Delete removes** on the Vehicle master page (or Maintenance, Master), the rules in `_RULES`. The expiry date stays on the row when a paper is removed.
- **Live, from the fleet store** (`GET /api/eee-taxi/vehicles?full=1`, the master page only; the plain read the forms use stays light): `fleet.page(db)` by plate (status, speed, position, charge, charging, range, odometer, km today, the driver on today's MIS trip), the papers by plate, and the rental driver of each cab (`rental.by_vehicle`). **Nothing on the page asks Intellicar**; Refresh live status runs `GET /fleet/refresh?budget=4` when the user has See on the Fleet page, else shows the store as it is.
- **The place of a position in words** (`fleet.place_of`, `GET /vehicles/{plate}/place`): reverse geocoded by **Nominatim (OpenStreetMap)**, free, with the named user agent its policy asks for, **only when a cab's details are opened**, and kept on the state row (`place`, `place_lat`, `place_lng`, added by the ALTER TABLE check) with the position it was found for; a cab within 150 m of that spot keeps the place (`place_known`, also on the fleet page's cabs), a failed lookup keeps nothing. A plain lat/lng and an Open map link stand in until then. AppSheet's "Location Text" was the same idea.
- **The page** (`eee_vehicles.js`): `.pg-head` with the sub line (cabs, available, positions as of), **Edit vehicles** as the primary (it becomes Save vehicle master while editing; the masters password as before), "i", and the "..." menu (Refresh live status, Add vehicle while editing, Import vehicle CSV, Download Excel, Cancel editing); **cards each a filter of one click** (Cabs, On the road, Charging, Papers expired, Insurance, Fitness, Road tax, Pollution, Papers missing); chips by make, customer and dispatcher; search; the table with the Excel-like filter on every column (`VM_COLUMNS`: Vehicle, Make, Availability, Customer, Dispatcher, Live, Charge, Location, Km today, Driver today, the four papers, Papers), cards on a phone. **Papers is a button on every row** (`vmPapers`, a pop-up of the cab's validity and its documents with Open, Add, Replace and Delete by the rights; `vmPapersCell` shows "2/4" and opens the same), in an **action column pinned to the right** (`td.vm-acts`, `position:sticky right:0`) because the table scrolls sideways and anything at its right edge is never seen — the lesson of the MIS status column. The phone card carries the same button. **A click on the row opens the cab's details** (`vmDetails`): Live from the tracker, Vehicle, Papers' validity (Valid, n days left, Expired, No date; due within 30 days, `VM_DUE_DAYS`) and the same Documents section. Editing a row is the shared `mstRowForm` with three sections and Availability as a choice.
- **The loader** `python -m scripts.load_vehicle_master "<Appsheet.xlsx>" [--files "<Vehicle Master_Files_ folder>"] [--write]`: for each of our cabs AppSheet knows, the three expiries, the dispatcher and the customer come from AppSheet, a blank registration date, chassis, engine or pollution expiry is filled; **make and availability stay ours** (a different availability is listed; AppSheet's 2026-12-16 export had 53 Available, 37 Not Available). Cabs AppSheet has that we lack are listed, not added (both have the same 90). With `--files` the four papers are found by file name anywhere under the downloaded folder (90 insurance, 90 RC, 27 fitness, 49 tax in AppSheet) and put on the cab once each (`source_name`), a paper already uploaded here left alone. **Not run on live**: the user is to download AppSheet's "Vehicle Master_Files_" folder first, as for the driver images; `--write` on this PC writes to the live database, so ask first.
- **Every master has a dashboard** (`app/services/eee_taxi_masters_summary.py`, `GET /api/eee-taxi/masters/summary`, `app/static/eee_masters.js`, a `.pg-stats.mst-dash` row under each master's header): the rate masters (PWC, EY, MongoDB, Capgemini, Dalmia, Decathlon) show the month's MIS trips priced by that card (trips, closed and open, revenue as Trip Fare, average a trip, average kms, the split by trip type) and when the card was last changed (their rows of `eee_taxi_rate_card`: 1 PWC, 2 EY, 3 MongoDB, 4 Capgemini, 5 Dalmia, 6 Decathlon); Client entities the profile on show (entities, Delhi GST, other states, last saved); Cost centres the count against the cabs of the vehicle master (with one, without one by plate, not in the master). One read when the Masters page opens, until Q-15 (25 Dec 2026): a master's figures now come with the master's own read, and only that master's; See on any master allows them. The vehicle and driver masters count their own rows. **The rate cards' strip never showed on live from the day it was written until 26 Dec 2026** (the live database refused its query, and a figure that cannot be read is left out without a word): Gotcha 8.
- **My readings, not confirmed:** the four required papers; "Dispatcher" is a group of the cab and "Customer" its attachment, both free text; a paper's date is typed on the row rather than read from the file; Nominatim is acceptable for a lookup a few times a day (a tile key or a paid geocoder would be needed if it were asked for every cab on every open); the rental driver shows on the cab's details when no MIS trip names a driver today; the dashboards count every MIS trip of the client in the month to date, pipeline bookings included.

## EEE-Taxi HR: salary logic

The rules below are HR's (note of 25 Nov 2026) and the user's (2 Dec 2026). The sheet is on the HR page (sidebar: EEE-Taxi, HR, Salary). Code: `app/services/eee_taxi_salary.py`, `app/api/eee_taxi_hr.py`, `app/static/eee_hr.js`, tests in `tests/test_eee_taxi_salary.py`. Attendance is read live from Truein each time; nothing is stored. Change a rule only when the user says so, and update this section in the same commit.

**Built:**

- **The driver's mobile is a column of its own** on the sheet and in the Excel, beside the name and the Truein ID (the user, 18 Dec 2026). It is the driver master's (`mobile` on the row, `EXCEL_COLUMNS`, `HR_COLUMNS` in `eee_hr_filter.js`), so it has the Excel-like filter like any other column.
- **Base salary:** 20,000 a month; 21,000 for NIPS drivers (Truein ID `EEED/VK/NIPS/...`).
- **Tata Play or VK is the Truein department** (the user, 4 Dec 2026): department TATA gets the Tata Play rules, ETS and ADHOC the VK rules, whatever the driver code says (Akram Ali and Mohd Shahrukh have TP codes and do ADHOC duties: in Nov 2026 this took them from 33,646 and 20,407 to 16,990 and 10,167, as VK has no 35% share). NIPS and UDH stay by the code; a blank or other department falls back to the code. A row whose code and department disagree is noted. `GROUP_BY_DEPARTMENT = False` in `eee_taxi_salary.py` goes back to the code alone.
- **Hours:** taken from the driver's **category** in Truein ("11 hours", "12 hours", "15 hours"), not from the shift. The shift is used only when the category names no hours ("Other", "Contract"), and the row says so. The 11-hour category is for female drivers.
- **Weekly offs:** 15 hours has 8 a month; 11 and 12 hours have 4. Days to work = days in the month less the weekly offs (22 or 23 for 15 hours, 26 or 27 otherwise; February gives 20 or 21, and 24 or 25). **The number of days in the month decides the days to work everywhere** (the user, 7 Dec 2026): they are worked out in one place (`_row` in the salary service) and the month's hours, the pay per hour, the attendance incentive and the driver room charge all follow; never hard-code 26 or 22.
- **Pay is by the hour.** Hours in the month = days to work x category hours (22 x 15 = 330). Pay per hour = base / those hours (20,000 / 330 = 60.61). A driver is paid for the hours worked, up to the hours owed for the days present (days present x category hours). Present 10 days owes 150 hours: worked 120 is paid 120 x 60.61; worked 160 is paid 150 x 60.61 plus 10 hours of overtime.
- **Overtime (OT):** hours beyond those owed, at 60 an hour.
- **Attendance incentive:** 3,000 (Tata Play 1,000) on completing the days to work. Decided on the whole month only.
- **No salary:** Daily Rental drivers. They run our taxi on rent and pay us a fixed rent. Known by "Daily Rental" in the department or category in Truein. Staff who are not drivers also show attendance only.
- **Part Time drivers** ("Part Time" in the department or category in Truein) get **35% of their Trip Fare in the MIS** (corporate trips and their Uber and Rapido days together; the user, 3 Dec 2026) for the dates and nothing else: no base, no OT, no incentive. The per cent is set per driver in the Driver Master ("Part time share", kept in the web app and through each Truein sync; default 35; the user, 4 Dec 2026: Abdhesh Singh gets 38). The fare is summed by Driver ID (`eee_taxi_mis_query.fare_by_driver`), hired cabs left out, so the MIS must be up to date and its Driver IDs right (`scripts/sync_mis_month`, `scripts/fix_mis_driver_ids`).
- **Tata Play drivers** get **35% of their Trip Fare in the MIS** for the dates on top of their salary (the user, 3 Dec 2026: every MIS trip of a Tata Play driver counts).
- **Quality incentive:** 2,000 (Tata Play 1,000). The attendance incentive must be earned and the driver must have no challan **debited from the salary month** in the challan register (`eee_taxi_challans.challans_by_driver`, by the challan's **debit month**, the same challans as the Challan debit, whatever the offence date; the user, 7 Dec 2026: "how else are we going to explain why he is getting a debit for challans and still getting a quality incentive?"). A challan with no debit month costs no incentive yet. One kind is let off: a **parking challan of up to 500**. Penalties are to count too once the system keeps them (not built).
- **Senior driver incentive:** 2,000 when the date of joining is at least a year old on the last day of the month **and** the month's revenue is 65,000 or more: the Trip Fare in the MIS, which since 3 Dec 2026 holds the driver's Uber and Rapido days as well as the corporate trips (the user: "combined revenue Uber + Corp + Rapido"); Tata Play 1,000 on the date of joining **and at least 20 days present** in the month (the user, 4 Dec 2026).
- **Top revenue incentive** (HR, through the user, 4 Dec 2026: "Top 3 drivers working in ETS or ADHOC will get a monthly incentive based on the revenue"): 3,000, 2,000 and 1,000 to the three drivers with the most revenue in the month. "Working in ETS or ADHOC" is the driver's **department in Truein** (ETS or ADHOC; the others are TATA, Daily Rental, Part Time). Revenue is the month's Trip Fare in the MIS (Corp + Uber + Rapido, by Driver ID), the same figure as the senior incentive. Whole month only; on part of a month the row shows the place so far. `_with_top_revenue` in the salary service; columns "Top revenue incentive" on the sheet and in the Excel.
- **HR grant of the attendance incentive** (the user, 9 Dec 2026): a driver short of the days to work (24 or 25 of 26, say) can be granted the month's attendance incentive **on HR's judgment** (the app checks no revenue or days), with a **remark everyone sees** on the row and in the Excel (column "HR grant"). Only users with the `eee_hr` permission grant or withdraw it (Grant / Change grant on the row's Attendance incentive cell). The incentive then reads Earned, marked "Granted by HR", and the **quality incentive follows its own rules** (a challan or penalty still costs it). Kept in `eee_taxi_salary_grants` by month and Truein ID, apart from Truein, so reading the month again keeps it; only a whole month that is over and not submitted takes a grant or a withdrawal; submitting fixes it with the sheet. Card **HR grants** (amount and drivers) just before Adjustment (the user, 9 Dec 2026: both are HR's changes after the system's salary); totals `hr_grant`, `hr_grant_drivers`. Code: `app/services/eee_taxi_salary_grants.py`, `_row` in the salary service, `/salary/grants` and `/salary/grants/withdraw` in `app/api/eee_taxi_hr.py`, `hrGrant*` in `app/static/eee_hr.js`.
- **Adjustment** (the user, 9 Dec 2026: "a adjustment column that is further a adjustment to the finally created salary and it must have a remark"): HR (`eee_hr`) enters a **plus or minus** amount in rupees on a driver's month, with a **required remark**; it is the **last step of the sheet**: Net pay = the Net pay worked out + Adjustment. Column "Adjustment" just before Net pay (Adjust / Change on the row), card **Adjustment** (total and drivers) just before Net pay, Excel columns "Adjustment" and "Adjustment remark" (remark, who, date). **One a driver a month** (changed or removed; two reasons go in one remark), up to 2,00,000 either way, only on a whole month that is over and not submitted, kept in `eee_taxi_salary_adjustments` apart from Truein like the HR grant; a driver with no salary from us has none. Totals `adjustment`, `adjustment_drivers`. Code: `adjust` and `adjustments_by_driver` in `app/services/eee_taxi_salary_grants.py`, `_with_adjustment` in the salary service, `/salary/adjustments` and `/salary/adjustments/remove` in `app/api/eee_taxi_hr.py`, `hrAdjust*` in `app/static/eee_hr.js`.
- The three incentives are decided on a **whole month** only; on part of a month they show "Full month needed". When the MIS or the challan register cannot be read they show "Not known", never a guess.
- **Missed punch-outs** (an In with no Out) are counted absent by Truein and pointed out on the row; pay follows Truein's own days and hours.

- **Challan debit and Net pay** (the user, 4 Dec 2026): the challans whose debit month is the salary month, for a driver from the master, come off the pay: Net pay = Total - Challan debit - Debit + Credit (see the next rule). A driver with no salary from us (Daily Rental, staff) has nothing to take them from, and they are not debited.
- **Debit and Credit** (the user, 7 Dec 2026): two columns for the entries of Operations, Driver Debit Credit **dated in the salary month** (penalties, salary advances, credits; `eee_taxi_driver_entries.entries_by_driver`). Debits come off the pay and credits go on. A minus debit left from AppSheet lowers the Debit; new ones are not taken. On part of a month the columns still show the whole month's entries, like the Challan debit. **Submitting the salary marks those entries Debited or Credited** in the Debit Credit tab (`settled_in` = the submission, `settled_as` = "salary"); until then they read Not debited, Not credited. **Recoverable** (the user, 7 Dec 2026: "any driver can have a debit or credit ... the rental driver can accident our cab and we will recover the penalty from him"): an entry whose driver has no pay on the sheet (Daily Rental, staff, left, not in Truein: `entries_left` on the sheet) is marked Recoverable on submitting (`settled_as` = "recover"; a credit reads Payable), and the Debit Credit page has a Recoverable card. It is to clear only when Cash Collection and its khata book are built and the recovery is credited there (not built). **Entries dated before November 2026 read Debited or Credited** (`FIRST_OPEN_MONTH`: those salaries were paid before the web app). An entry of a closed month (settled, recoverable or before November 2026) cannot be changed or removed, and no entry can be dated into a closed month: the form says why. Reopening a salary gives its entries back.
- **Penalties and the quality incentive** (the user, 7 Dec 2026): each line of the debit credit master has **Quality incentive: Yes or No** (`affects_quality`, set by an admin in the master). A debit of the month under a Yes line costs the driver that month's quality incentive, like a challan. The user's start: debits of 200 are No, the other debits Yes. **No minus entries** (the user, 7 Dec 2026: "negative entry isn't the right way"): a wrong entry is removed by an admin. The form, the server and the AppSheet loader (from November 2026 on) refuse a minus amount, and a minus entry does not give the quality incentive back (`_penalties`). AppSheet's 23 older minus entries stay as history; they still lower the Debit of their month. Edit and delete permissions by user are to come later.
- **Driver room charge** (the user, 7 Dec 2026, from HR's list: "Drivers Living in Driver Room. Room Rent Rs 1500/Driver. Calculating on 26 or 27 Days depending on the month for 12 Hour Driver, same way for 11 and 15 hour shift driver no of working days will change"): the Driver Master has a column **Driver Room Charge** (`room_charge`, rupees a month, kept in the web app and through each Truein sync like the part time share; 0 or empty = not living in the room; 1,500 for those who do). The salary sheet takes it for the days present: charge x days present / days to work of the driver's category, never more than the month's charge (`_room_charge`). The user confirmed both on 7 Dec 2026: "it should be max 1500 and for month and should be charge according to days present". Column "Room charge" on the sheet and in the Excel; Net pay takes it off with the debits (see the three columns below). A driver with no salary from us is not charged.
- **Debit, Salary advance and Maintenance debit are three columns** (the user, 7 Dec 2026: "show salary advance and Maintenance debit as a separate column in salary sheet"), on the sheet, the summary cards and the Excel: **Debit** is the debits of Driver Debit Credit other than HR's advance (penalties and operation advances; the user had the two "of it" cards taken off the dashboard on 7 Dec 2026, and that split is in the Excel only). **Salary advance (HR)** is the entries under the Salary Advance line, **Maintenance debit** the entries of Maintenance, Maintenance Debit (`kind_of` in the entries service; `debit`, `salary_advance`, `maintenance_debit` on each row and in the totals). Since then a fourth, **Uniform and kit debit**, the entries of Operations, Uniform & Kit. **Arrear** is a column of its own too (the user, 7 Dec 2026: "add arrear for all in a new column named arrear"): the credits under the Arrear line of the master (`kind_of` gives "arrear"); Credit is the other credits, and Net pay adds both. **On the cards there is no Arrear card** (the user, 9 Dec 2026): the Credit card shows every credit, arrears included, with "of which Arrear" in small type below; the sheet and the Excel keep the two columns. HR's five November arrears (13,329) are in: Ajeet Kumar Yadav's 2,000 from AppSheet and four loaded from HR's payout sheet on 7 Dec 2026 (MD Aslam Ali 3,222, Priyakant Bhardwaj 4,444, Mohammad Muneerudeen 1,346, Reena Devi 2,317). Net pay = Total - Challan debit - Debit - Salary advance - Maintenance debit - Uniform and kit debit + Credit - Driver room charge. November 2026: Debit 28,350, Salary advance 19,000, Maintenance debit 0, Credit 2,000. The user asked for "Debit 30,850" (AppSheet's November debits) beside "Salary advance 19,000", but Abdhesh Singh's 2,500 salary advance is in both, so the Debit shows 28,350 (my decision, told to the user). HR's own payout sheet has the same split ("Pens" and "Advance"); for November 2026 its Pens 24,200 equals the app's penalties, and its Advance 26,650 equals the app's two advances 23,150 plus the 3,500 Recoverable of Nitish Singh, which is not on the salary sheet.
- **The cards read as the sum, down to Net pay** (the user, 25 Dec 2026: "combine the cash pending into 1 that is okay, rest all should be there also in a order that a user can see what was attendance based salary + OT + incentive - debits - challans so on, in end adjustment ... and we finally reach the net pay"). `HR_FIGURES` and `hrPaySteps` in `eee_hr.js`, `#hrSteps` on the page, `.pay-steps` in `app.css`; each card carries its sign, and each row ends on what it comes to. **What is earned:** Pay for hours + Overtime + Share of Trip Fare + the Attendance, Quality, Senior and Top revenue incentives = **Total**. **What comes off:** Debit, Challan debit, Maintenance debit, Uniform and kit, Salary advance (HR), Driver room charge, Cash pending (one card, MMT, Uber and Rapido in small type; the sheet and the Excel keep three columns), Recoverable = **Pay after debits** (my addition). **Added at the end:** Credit, Adjustment = **Net pay**. **To check, not part of the sum:** Drivers, HR grants (already inside the attendance incentive, so a plus there would count them twice), Drivers to check, Missed punch-outs. A card says how many drivers it counts and a press shows exactly those, drivers with no pay from us left out. **Do not cut this strip down again.** A new amount on the sheet is one more line in `HR_FIGURES`; `tests/test_salary_cards.py` runs the cards in Node on a sheet the server made and fails when they do not add up to Net pay.
- **Attendance is read live from Truein**, so Pay for hours moves when HR corrects a punch there (7 Dec 2026: 14,54,994 became 14,55,764 because Daleep Singh's November went from 23 to 24 days). Only a submitted month stays fixed.
- **Submit salary** (the user, 4 Dec 2026): once a month is over and paid, HR submits it with the proof of payment (PDF or photo). The sheet is kept as it is in `eee_taxi_salary_months` (`app/services/eee_taxi_salary_months.py`); from then on that month's sheet is the kept one, and attendance changed in Truein afterwards does not move it. Submitting marks the month's challans debited. **Only an admin can reopen**, with a reason: the row stays as "reopened" and its challans go back to not debited.

**What was paid, what is still due, and what is to be recovered (built 28 Dec 2026).** HR's November file had the app's
sheet with **Salary Paid, Due Amount and Remarks** beside Net pay: 88 drivers paid, 9 with some of it held back, 7 whose
net pay is below zero. The user: "so the negative amount goes to recovarable amount" and "we need a way to pay the salary
due amount to a driver after salary submission". Code: `app/services/eee_taxi_salary_payments.py`,
`app/static/eee_hr_pay.js` (prefix `hp`; Submit salary lives there too), tables `eee_taxi_salary_payments` and
`eee_taxi_salary_departments` and `due_total` on the month (revision **0007**; holds and `recovered_in` **0011**), tests `tests/test_salary_dues.py`.

- **Submit salary takes HR's own Excel** (optional): the sheet's download with a **Salary Paid** column, found by the
  Truein ID. It is checked before anything is kept (`POST /hr/salary/submit/check`): what was paid, what stays due and
  to whom, what is to be recovered, **where the file's net pay is not the app's**. A driver of the sheet missing from the
  file, an ID the sheet does not know, or more paid than the net pay stops it. Without a file everybody is taken as
  paid in full. The submit sends the net pay that was checked, and a sheet that moved since is refused (409).
- **A net pay below zero is Recoverable**: submitting writes one "Negative salary" entry a driver in Driver Debit Credit,
  dated the month's last day, `source` "salary", Recoverable. Reopening the month takes it back.
- **Recoverable comes off the next salary the driver has** (the user, 28 Dec 2026: "show the recoverable column where the amount
  recoverable will be deducted if the driver appears anytime in salary sheet"). Every Recoverable entry, whatever page it is
  from, of that month or an earlier one (`recoverables_by_driver`), a Payable credit set against it; a card and a column of their
  own, before Adjustment, and a line of the slip. **Never more than the pay there is** (`_with_recovery`: `recoverable` taken,
  `recover_left` waits): on submitting, what was taken is Debited (`recovered_in`, the month that took it) and the rest is one new
  entry, "Left to recover". A driver with no pay from us keeps it, and the cell says so. A month whose Recoverable a later month
  took is not reopened before that one (409).
- **Hold** (the user, the same day: "make a way to hold a some salary for the driver so that remaining amount goes in due"): **Hold salary** beside
  Submit salary (`hpHold`: the driver picked, Net pay, Hold and To pay now as it is typed) or Hold on the row, of a month that is over
  and not submitted, an amount and why (`eee_taxi_salary_holds`, Edit; **Release** gives it back); column and card **Hold amount**.
  **The Excel is optional and stands last in the submit dialog**: he asked "do i really need to submit excel ?", and with the holds
  entered the month settles without it. November's eight holds were put in on live from HR's sheet at his word.
  The cards **What to pay now** read Net pay + below zero - on hold = To pay now. With no HR sheet the month is submitted as paid
  in full less the holds; with one, a sheet that pays what is on hold is stopped. Held is not Net pay changed: it is a due.
- **A due** is Net pay less Salary Paid. **Salary, "Salary still due"** lists them under the cards with **Pay due** (Edit, as submitting):
  the amount, never more than what is due, **the day it was paid** and **a proof**. The driver is told in his app. A payment
  is deleted with the Delete right and the due comes back. Any month opened says which other months still owe somebody.
- **The kept sheet never changes**: payments stand beside it and are laid over it when it is read (`kept_sheet`), so the
  sheet, the Excel (Salary Paid, Due paid later, Due Amount, Remarks) and the slip agree. HR's remark is not shown to the driver.
- **Department that month** (Edit; on the row of a Daily Rental or Part Time driver of a month not submitted): the sheet
  reads the driver's department from Truein as it is **today**, so one who moved to Daily Rental in December lost
  November's salary. HR says what he was in that month; Truein's own word stays on the row.
- **My readings, not confirmed:** a Payable alone (owed to a driver who has left) is not added to a pay by itself; a due needs a proof as the month does; a due is never closed without a payment; dues
  paid while a month was submitted still count when it is reopened and submitted again; the driver hears of a due paid.

**The salary slip as a PDF (built 22 Dec 2026).** The user sent `Staff Salary Slip Format(Blank).pdf`
("we will need it when HR will submit salary each driver will get a notification for salary and salary
slip as well") -- the notification on submit was already built, this is the slip itself. Code:
`app/services/eee_taxi_payslip.py`, `GET /api/eee-taxi/me/salary/{month}/slip` in
`app/api/eee_taxi_driver_portal.py`, `salary_row` in the portal service (the one lookup the on-screen
slip and the PDF share), `dvSlipPdf` and the **Download the slip (PDF)** button on the driver's slip
page, the logo at `app/static/eee-taxi-logo.jpg` (lifted out of the blank PDF), tests in
`tests/test_eee_taxi_payslip.py` and one end to end in `tests/test_eee_taxi_driver_portal.py`.

- **The blank is an office-staff slip** -- Basic, H.R.A, Spe. All, Tran. All against P.F., E.S.I.C and
  Advance, with Employee Code, Dept., Design., Pymt. Mode, PF Code, ESI Code and UAN -- and a driver has
  none of those. **The user's mapping (22 Dec 2026):** Basic is the **whole monthly salary** (20,000, or
  21,000 for NIPS) and the hours he did not work come off the other side as **Hours not worked**. So
  earnings are Basic, Overtime, the four incentives, Share of Trip Fare, Arrear and Credit; deductions
  are Hours not worked, Challan debit, Debit, Salary advance, Maintenance debit, Uniform and kit debit,
  Driver room charge and the three cash pendings. **HR's Adjustment lands on whichever side its sign
  says**, and **a line that is negative crosses over as a positive** (a cash pending is a credit when a
  driver handed in more than he collected, and a slip must not print a minus among the deductions).
- **The slip is never a second calculation.** Basic less "Hours not worked" is exactly `attendance_pay`,
  so the two columns cancel back to the sheet's own `net_pay`, which is the figure printed.
  `slip_rows` returns a `drift` that is 0 when they agree, and the tests fail on anything else.
- **A Part Time driver has no Basic and no "Hours not worked"**: he is paid a share of his Trip Fare and
  there is no salary to dock hours from. A driver with no pay from us has no slip at all.
- **It is built when it is asked for, not on submit** (the user's choice of four): a submitted month is
  frozen, so the same request always draws the same slip, nothing is stored and no month ever expires.
- **PF Code, ESI Code, UAN and Pymt. Mode are kept as rows and left blank** (the user's choice), so the
  layout matches the staff slip HR already uses; the company holds none of them for a driver. The rest of
  the header comes off the driver master (father's name, branch, designation, joining date) and his hiring
  file (the bank account).
- **reportlab is imported inside `build`**, not at the top: `import app.main` must not load it
  (`tests/test_cold_start.py`, and 0.39 s of cold start).
- **My readings, not confirmed:** the deduction is called "Hours not worked" rather than LWP or Absent;
  the attendance block carries a second line of hours (to work, worked, paid, OT) because a driver is
  paid by the hour and the days alone do not explain his pay; Paid Days is the days present; only the
  driver downloads his own slip -- **HR has no bulk download of a month's slips** (it was offered and not
  chosen); office staff are not paid through this sheet today, so in practice only drivers get one.

**Not built yet (HR's rules, waiting on data):**

- **Recovery in cash:** a Recoverable entry comes off a later salary by itself; one paid back in cash (a driver who has left) has no way to be cleared yet.

**Challan register (built 2 Dec 2026, sidebar: EEE-Taxi, Challans):** its own tab, **not part of HR** (the user's decision), open to anyone with the `eee_taxi` permission. Traffic challans on our vehicles, table `eee_taxi_challans`. Code: `app/services/eee_taxi_challans.py`, `app/api/eee_taxi_challans.py` (`/api/eee-taxi/challans`), `app/static/eee_challans.js`, tests in `tests/test_eee_taxi_challans.py`. Paid and "debited from the driver" change with one click on the row; Edit changes the rest. Uploading a list again updates the challans already there (new status, a payment, a driver now placed) and never blanks or un-pays anything. The vehicle must be a plate in the vehicle master and the driver is picked from the driver master and kept by Truein ID. The old Excel list ("Challan List -2023.xlsx", several sheets, typed by hand) is uploaded on the page: checked first, added on confirming, with rows for vehicles since sold or drivers the master cannot place kept and marked "to fix". One challan number can carry several offences, so a duplicate is the same number and the same offence. It records whether a challan is paid and whether it was debited from the driver. The salary sheet reads it for the quality incentive and the Challan debit, both by debit month; a challan with no driver from the master counts against nobody. Deductions are still to build.

**Challan register rules (the user, 4 Dec 2026):**

- **Paid is manual only and needs a proof of payment** (PDF or photo, up to 5 MB, photos shrunk). "Mark paid" on the row opens a pop-up; the proof is kept with the challan (`proof_key` in the `billing-files` bucket, or `proof_data` when storage is off, deferred) and opens from the row. "Mark not paid" removes the proof too. Neither an upload nor Edit can set or change Paid (`ChallanIn` has no `paid`). Challans an older upload had marked paid keep it and show "No proof attached".
- **Upload check:** challans of the file already in the register (same challan number and offence) are listed row by row with challan no, offence and amount (register vs file), each with **Remove** (left out of this upload) or **Replace** (the file overwrites the register). **On Replace an empty cell in the file keeps the register's value.** Add stays locked until each one has a choice and counts new + replaced. The "Challan Done" / "DONE" text of the sheet is kept as a payment note only.
- **Update date = the last change of any kind** (added, edited, replaced by an upload, paid, debited): `updated_at`, shown in the Updated column. The list is sorted by it, newest first, by default (or by offence date).
- **Filters:** year and month of the **offence date** (my reading); cards like the MIS (Challans, Penalty, Not paid, Paid, Debited from drivers, No driver named) follow them and the column filters. Pages of 50, all in the browser (the list sends every challan, without proofs).
- **Excel-like filter and sort on every column** (the user, 4 Dec 2026), the same popup as the salary sheet (`app/static/eee_hr_filter.js`, now shared: a table registers with `filterTable`). With no column sorted, the last updated come first.
- **Debit month** (the user, 4 Dec 2026): the salary month a challan is taken from, set in the challan's form; it needs a driver from the master and cannot be a month whose salary is already submitted.
- **"Debited from the driver" is set only by submitting that month's salary**: never by hand (no button; `ChallanIn` has no `driver_debit`) and never by an upload (the sheet's Driver Debit "OK" is no longer read). A challan debited by a salary keeps its driver, amount and debit month (`debited_in` = the submission). The 99 marked debited by the old Excel list keep it.

**Readings of mine the user has not confirmed:** the driver room charge comes off the Net pay as its own column and is not a Debit Credit entry; a driver with no pay on the sheet is not charged and nothing is carried as Recoverable for it; the top revenue incentive is **one list** for ETS and ADHOC together (3 winners, not 3 in each); it asks nothing of attendance or challans; drivers level on revenue share the place and the next place is left empty; a driver with a Tata Play ID is not in the list even if his department says ETS; OT is a flat 60 an hour for everyone (a 12-hour driver's normal hour is 64.10); hours beyond the month's own hours (days worked beyond the days to work) are OT; the 11-hour category has 4 weekly offs; UDH, GGN and NIPS drivers get the VK incentives (2,000 quality, 2,000 senior); a "parking" challan is one whose offence has the word parking, at 500 or less.

---

## EEE-Taxi HR: Driver Hiring (built 9 Dec 2026)

The user (9 Dec 2026): "we need a driver hiring tab inside HR tab. we are just fetching the driver data from truein what about the supporting documents and other details as were in our appsheet app"; "a new driver comes HR creates its ID in Truein we fetch the master, driver hiring shows count of drivers whose supporting documents are missing ... each active driver should have the driver hiring form. also deactives will have past data but by default it will show actives only". It takes over the part of AppSheet's "Driver Master" that Truein does not hold. Code: `app/services/eee_taxi_hiring.py`, `app/api/eee_taxi_hiring.py` (`/api/eee-taxi/hr/hiring`), `app/static/eee_hiring.js` (prefix `dh`, pane `#hrHiring`, pop-up `#dhModal`), tests in `tests/test_eee_taxi_hiring.py`.

- **A driver is never added here.** HR creates him in Truein, the driver master is fetched from it, and every driver of the master has a hiring file (sidebar: EEE-Taxi, HR, Driver Hiring; `_hr.tab = "hiring"`, address `#eee-hr`). The list shows Active drivers by default (Status: Active, Deactive, All), most documents missing first, with cards Active drivers, Documents missing, Documents complete and a line of what is missing most. The list (the user, 9 Dec 2026) shows the driver's photo in a circle beside the name (his initials when there is none; the small picture is fetched when the row comes near the screen and kept in memory for the visit only), has the Excel-like filter and sort on every column (`DH_COLUMNS`, the shared `eee_hr_filter.js`; Required documents (7) filters by what is missing), a column **Documents attached** (the user, 10 Dec 2026: every document on the file, optional and additional ones included, so it is not confused with Details, the typed numbers out of 9); the cards Documents missing and Documents complete and a chip a required document under them ("Driver photo 3") are filters of one click (`dhPick`; the old "Only with documents missing" tick is gone); and the driver's name opens him in Masters, Driver master (`dhToMaster`, searched by his Truein ID; a plain name without See on the driver master). A file is kept by Truein ID (`id_key`) in tables `eee_taxi_driver_files` (the typed details) and `eee_taxi_driver_docs` (one row a document).
- **The form** has three parts: **From Truein** (read only: name, mobile, father, joining date, branch, department, DL number and expiry, emergency contact; changed in Truein), **Details kept here** (Aadhaar number, DL issue date, PAN, bank name, branch, account number, IFSC, account holder, emergency contact's Aadhaar, **proposal date**; each checked when typed: Aadhaar 12 digits, PAN, IFSC, account 6 to 20 digits, a date never still to come) and **Documents**.
- **The licence, the Aadhaar and the emergency contact are ours, not Truein's (26 Dec 2026).** The user: "I want DL, DL expiry, Emergency contact, Emergency Number, Relationship to be under our control, just DOJ, Name, Father Name, Contact, Shift, Department etc to be from truein"; then "keep aadhar as well under our control ... if user has filled aadhar on truein driver hiring guy could see it in driver hiring still he will fill below, same for DL, DL expiry"; and "use data validation on contact and aadhar number of digits". **Truein keeps ONE government ID a person and no emergency contact**: on live 296 drivers had a licence there and 41 an Aadhaar, and those 41 had no licence number here and nowhere to type one, while the form showed all five read only under "From Truein". Now:
  - **Truein's one ID is copied as what it is and fills no box of ours**: `id_type`, `id_number` (a licence's number too; it was blanked for a licence until that day) and `id_valid_until` (revision **0006**), shown under **From Truein** on the hiring form as Govt ID type, number and valid until, beside the date of birth. `dl_number` and `dl_expiry` are in `KEPT_FIELDS` and the copy never writes them ("Truein's validity wins" of 15 Dec 2026 is gone). The licence numbers the copy had already brought stay where they are.
  - **Licence number, Licence expiry, Emergency contact, Emergency number and Relationship are boxes of Details kept here** (`DH_OURS` in `eee_hiring.js`), saved on the driver's own row of the master (`OURS`, `FileIn`, `own_changes` in `eee_taxi_hiring.py`; `PUT /hr/hiring/details` writes them through `change_driver_rows` with `seen`, so only a box that was changed is written and a box not sent is left). The Driver master's Edit takes the licence number too.
  - **Digits boxes** (`DH_DIGITS`, `dhDigits`): the emergency number (10), the Aadhaar and the emergency contact's Aadhaar (12) take digits alone as they are typed, say "10 of 12 digits" while short, and Save is refused in the form before any request; the server refuses the same. A pasted +91 or 0 before ten digits is dropped. No `maxlength` on them: it would cut a pasted +91 number short.
  - Tests at the end of `tests/test_eee_taxi_hiring.py` and in `tests/test_eee_taxi_driver_sync.py`. **My readings, not confirmed:** a driver new in Truein starts with an empty licence box here even when Truein holds his licence; Alternate mobile and Branch, also kept here, still stand read only under "From Truein" on this form (edited in the Driver master); the Driver master's own Edit form does not check the emergency number's digits.
- **DL number and Proposal date are columns of the list** (the user, 24 Dec 2026: "need additional columns in driver hiring one is DL number and other is proposal date"). The DL number is Truein's (`dl_number` on the master row, read only on the file); the proposal date is a typed detail of the file (`proposal_date` on `eee_taxi_driver_files`, ISO, added by the ALTER TABLE check; `DATE_KEYS` in the service shares the licence issue date's rule, `DH_DATE_KEYS` on the page draws both as date boxes capped at today). Both ride on `GET /hr/hiring`'s rows (neither is a personal number; Aadhaar, PAN and the account stay off the list) with the Excel-like filter, the date one by date; on a phone card they read "DL ..." and "Proposed ...". **My reading, not confirmed:** the proposal date is the day the driver was proposed for hiring, so it cannot be in the future; AppSheet had no such column, so nothing is loaded for it.
- **Documents** (`DOCS` in the service, AppSheet's twelve): Driver photo, Aadhaar front and back, Driving licence front and back, PAN card, Police verification, Bank proof, Signed document, Medical proof, Permanent address proof, Additional documents (up to 10). **Seven are required** and count as missing: Driver photo, Aadhaar front, Driving licence front, PAN card, Police verification, Bank proof, Signed document (the seven AppSheet had filled for nearly every driver). One document a kind except Additional; Change replaces it. A photo or PDF up to 4 MB, shrunk in the browser and on the server, kept in `billing-files` under `driver-docs/` with a small picture (`store_proof(..., thumb=True)`). **Unlike Cash Collection's, neither the document nor its small picture is kept by the browser or the phone** (`no-store`, `mPictureUrl(..., false)`): they show an Aadhaar, a PAN or a bank proof, and a file opens one driver at a time. One document a kind is also a unique index in the database (`ux_eee_taxi_driver_docs_one_a_kind`), so Change removes the old row before adding the new. Opening, adding, changing and removing a document and saving the details each write a log line (kind, driver, who; never the numbers). The list sends no personal numbers and no files. **Aadhaar, PAN and account numbers are kept and shown in full to anyone with See on the page** (as AppSheet did); masking them for See-only users was suggested by the security check and is the user's to decide (not built).
- **Rights:** page `hr.hiring` (HR group; `eee_rights.PAGES`, `HR_PAGES`, `_RULES`, `EEE_PAGES` in `index.html`, a tile in `M_TILES`). The router also asks for `eee_hr`. The old HR tick gives See, Add and Edit; removing a document needs the Delete tick.
- **AppSheet's old data** is loaded with `python -m scripts.load_driver_hiring "<workbook.xlsx>" [--images "<folder>"] [--write]` (a check without `--write`; `--write` on this PC writes to the live database). A driver is found as the Cash Collection loader finds him (Truein ID, the same mobile under the same name, `KNOWN_DRIVERS`); of the sheet's 346 drivers 299 are in our master (100 of the 102 Active), and 42 (41 Deactive) are not in Truein and are left out. **Details:** a cell that does not look right (#N/A, an IFSC or Aadhaar of the wrong shape) is left empty and listed; a file HR has saved in the web app (`source` no longer "appsheet") is never overwritten. AppSheet has no account number, PAN number or bank name: HR types them. **Photos:** the workbook has only their names ("Driver Master_Images/5a6380e9.Driver Image.064516.jpg"); with `--images` each is found by file name anywhere under the downloaded folder, shrunk and put on its driver's document. A photo already loaded is known by its AppSheet name (`source_name`) and skipped, and a document the driver already has here is left alone, so it can be run again. **Loaded to live on 9 Dec 2026** from "Appsheet.xlsx" and "Driver Master_Images-20261209T122743Z-1-001": 2,400 photos for 293 drivers (146.8 MB), none missing or unreadable; the folder's other 244 files belong to the 42 drivers not in Truein. In AppSheet itself 8 drivers have one file under two documents (Signed document = PAN for 3, Police verification for 3, Bank proof for 2): loaded as AppSheet had them, for HR to replace.
- **The driver's photo outside HR** (the user, 10 Dec 2026): the photo of a driver's file (kind `photo`, an image) shows in a circle beside his name in **Masters, Driver master**, in the **trip form's Driver Name list** (see the MIS notes) and in the Driver Hiring list, with his initials when there is none. **The driver master holds no picture**: `/api/eee-taxi/drivers` (`photos`, by Truein ID) and `/api/eee-taxi/mis/lookups` (`photo` on each driver) carry only the photo document's id (`photo_ids` in the hiring service). The small picture comes from **`GET /api/eee-taxi/drivers/photos/{doc id}`**, which gives out a document of kind `photo` and nothing else (404 for Aadhaar, PAN, bank proof, ...), to anyone with See on MIS Trips, Driver master or Driver Hiring (its line in `_RULES`), so a dispatcher without HR sees the photo and not the file. It is sent `private, max-age=31536000, immutable`, as Change gives a document a new id. The page fetches a picture only when it comes near the screen, once a visit (`app/static/eee_faces.js`: `driverFace`, `facesWatch`; CSS `.drv-face`). The Driver Hiring file's own documents still come from the HR route, `no-store`.
- **My readings, not confirmed:** which seven documents are required; the typed details do not count as missing; a driver's file cannot be opened for someone not in the master; Deactive drivers' files stay as they are (nothing is removed when a driver leaves).
- **Daily Rental drivers: security deposit and cab (built 15 Dec 2026).** The user: "a rental driver has to give a security deposit. so we need security deposit amount, proof of payment and the vehicle assigned to him. if a rental driver is deactivated the vehicle is no more attached to him, will become independent or assigned to some other rental driver". Code: `app/services/eee_taxi_rental.py`, the `/rental` routes in `app/api/eee_taxi_drivers.py` (`GET|PUT /api/eee-taxi/drivers/{master row id}/rental`, `POST|GET .../rental/proof`; the Truein ID has slashes, so the address carries `driver_id`, the master row's own id), tables `eee_taxi_rental_drivers` (one a driver: deposit amount, paid on, note, proof like a challan's in `billing-files` under `rental-deposits/`, the cab now, since when) and `eee_taxi_rental_assignments` (every spell of a cab with a driver: from, to, why it ended: Changed cab, Released by hand, Driver deactivated in Truein), `dmRental*` in `index.html`, tests in `tests/test_eee_taxi_rental.py`. **Rules:** only a driver whose department in Truein is Daily Rental; the cab must be in the vehicle master and is **with one rental driver at a time** (the form greys out cabs with someone else; the server refuses); a Deactive driver gets no cab; an empty cab releases it; a deposit amount needs its paid-on date; **a driver Truein deactivates gives his cab back on the next sync** (`release_deactivated`, called by `sync_drivers`; `released` in its result), so the cab is free or goes to another rental driver. **Where:** the Driver master table has a **Rental cab** column (rental drivers only) and the details pop-up a **Daily Rental** section with **Deposit and cab…** (needs Edit on the Driver master page; **no masters password**, my choice: the record is kept apart from Truein's rows), with the cabs so far listed. Cash Collection's Daily Rental form fills the vehicle number from the cab assigned (`rental_vehicle` in its lookups, `cxRentalVehicle`). **Not built, my readings:** no refund of the deposit when the driver leaves (the record keeps the amount; add a refund date and amount when asked); the vehicle master does not show the rental driver on the cab's row; the rent itself is still Cash Collection's Daily Rental entries.
- **Operations, Rental (29 Dec 2026).** The user: "a driver who goes on rental mode gets a cab against a security deposit and he pays 1500 per day as a rent in cash collection ... security deposit, mode of payment cash / online, proof of payment, dispatcher name who made entry, date ... the cab we are assigning shouldnt be assigned to any other rental driver ... report ... monthly rent collection, KMs, Revenue ... maintenance record"; then, on the first page: "Instead of drivers show rental drivers, On Cards show the deposit amount ... option to refund the deposit, refunding removes the driver from the rental mode. no more rent collection ... need better page structure". Three layouts were drawn (`data/design/rental-options.html`, `rental-a/b/c.png`) and he took **A, one table**, with C's calendar on a row pressed. Code: `app/api/eee_taxi_rental.py` (`/api/eee-taxi/rental`), `app/static/eee_rental.js` (prefix `rn`, pane `#pane-eee-rental`, tab `eee-rental`, page **`ops.rental`**, glyph `car-key`), `.rn-*` in `app.css`; revision **0013** (`deposit_mode`, `deposit_by`, `daily_rent` on `eee_taxi_rental_drivers`).
  - **A rental's state** (`state` in `rental.summary`): **on** (a deposit or a cab), **new** (Daily Rental in Truein, nothing entered: Waiting to start), **ended** (refunded). The tabs are these three.
  - **The page is one request**, `GET /rental?date_from&date_to` (this month so far by default): the drivers, the cabs, and `report`, a line a driver for the band's dates: days he had a cab (from the spells, both ends counted), rent due = days x his daily rent, rent collected = Cash Collection's Daily Rental cash + online by his Truein ID on the day handed in, short, km of his cab on those days (the trackers' day table), his Trip Fare and trips in the MIS, job cards of his cab opened while he had it, maintenance debits. Cards: On rental (rent a day), Deposits held, Rent due, Rent collected, Rent short. A row pressed reads `GET /rental/{id}/days` for the calendar (paid, had a cab and paid nothing, no cab), his cabs and repairs.
  - **Start / Edit**: amount, paid on, **Cash or Online**, **the proof** (the page requires it), the cab (one another rental driver has is greyed; the server refuses it), since, **daily rent 1,500** by default. **Entered by is whoever saves the deposit** (the account's full name, set by the server when the amount, day or mode changes). A save that leaves mode or rent out (the Driver master's form) keeps them.
  - **Refund** (`POST /rental/{id}/refund`): the amount (up to the deposit; a reason is asked when some is kept back), the day and a note. **It ends the rental**: the cab's spell closes on that day ("Deposit refunded"), the cab is free, no rent is due after it, the refund goes out of the khata book, and the driver moves to Ended. Once only.
  - Rights: See reads, Add does every write. **The department is Truein's**: HR sets Daily Rental there, the master copies it within half an hour. Tests in `tests/test_eee_taxi_rental.py`.
  - **A driver who comes back** (the user: "if driver returns he will again give a deposit and take same or any other cab"): an Ended row has **Start again**, the form opens empty and asks a new deposit with its proof. `_start_again` keeps the ended rental in `eee_taxi_rental_past` (revision **0014**: deposit, mode, who, proof, refund, what was kept and why) and **moves its two khata lines there** (`ref_id`), so the new deposit posts lines of its own and the old ones never change; the record starts empty. His earlier rentals are listed in his details (`past_rentals`). A day of rent is counted once even when a cab changes, or a rental ends and begins again, that day.
  - **My readings, not confirmed:** rent is due every day he had a cab, the first and the last; rent counts on the day it was handed in.
  - **The sheet of 30 Dec 2026 is loaded on live**, at the user's word: nine drivers with their cabs, deposits of 5,000 (Hari Prakash, Vikas Bhardwaj, Indrajeet) and 10,000 (Mahmmad Anas), no mode and no proof (to be added on the page), cab dates his: Hari Prakash 6 Sep, Shashi Kant 1 Nov, Abdul Hannan 8 Nov, Hare Ram 15 Dec (deposit to come from his balance salary), Anas 20 Dec, Indrajeet and Mukesh 22 Dec, Chandra Bhan 24 Dec, Vikas 25 Dec. Bhalle Ram (deposit 10,000, DL52GD3033) waits for the user; Ajay Kumar Kohli left out. The khata had no opening, so no deposit line is posted.
  - **Rent is due for the working days, and is the driver's own (30 Dec 2026, the user: "a rental driver idealy has to driver 26 days in a 30 days month and 27 in 31 days ... anything less than this is a loss"; "chandrabhan is payong 1000 a day as fo charging he is paying himself").** Rent due = `working_days` of his days with a cab x his daily rent: each month's days with a cab x (days of the month - 4) / days of the month, rounded down month by month (`OFF_DAYS_A_MONTH`); the column **Working days** stands beside Days with cab. The daily rent is any amount on his row, and **Charging paid by** (`charging_by`, "us" or "driver", revision **0018**) says who charges the cab; both show under his name. A driver with no deposit can be edited: the deposit's day, mode and proof are asked only once an amount is typed. **My readings, not confirmed:** rounded down per month and not over the whole period; February is 24 days.
  - **The columns as the user named them (30 Dec 2026, later the same day):** Driver, Status, Cab, Since, Deposit held, **Rent a day** (with "charges himself"), Days with cab, **Expected present days** (the working days), **Expected collection**, Collected, Short, **Run km**, His earnings, **Uber online**, Repairs. **Uber online** is his Uber rows of the MIS in the dates, Trip Fare less Cash to be Collected (Uber's Cash Collected is the cash; the rest is online; `_uber_online`), shown on Rental alone: **Cash Pending is not touched** (his word). **Present is hidden** ("keep it there just hide"): `RN_SHOW_PRESENT = false` leaves the column out and asks Truein nothing; `/rental/attendance` still answers.
  - **The table's columns (30 Dec 2026, the user):** Status (Truein's Active / Deactive), Days with cab (from the band's first day or the day he got the cab, to its last), **Present** (Truein's present days over the dates, `GET /rental/attendance`, a request of its own after the page that gives its session back before Truein is asked, 31 days a call and added up; "-" with the reason when Truein is not read), Rent due, Collected (the Daily Rental handed in between the dates), Short, Km (his cab's, the same days). This app's own punches are not used: no rental driver has punched in the trial.
- **The Driver master shows everything Truein holds** (the user, 15 Dec 2026: "show all that you pulled from Truein, prominent details on screen ... the rest when the user opens details"). `rows_from_truein` now copies designation, date of birth, blood group, marital status, qualification, hours category, staff type, contractor, deactive reason, last working day, the ID's type (and number when it is not the licence) and Truein's own photo link (`DriverRow` in `eee_taxi_drivers.py`; since Q-18 a driver is a row of `eee_taxi_drivers`, so a new field is a column there and a revision). **The licence's validity in Truein is the DL expiry** when Truein has it; otherwise the one typed in the web app stays. The page is `app/static/eee_driver_master.js` since UI-11.2 (19 Dec 2026), on the page standard with Overview and Data. The table (`DM_COLUMNS`) has Driver with photo, Truein ID, Mobile, Status, Today, Department, Designation, Branch, Hours, Shift, Joined, Licence, Email and Rental cab, each with the Excel-like filter, **shown Active first** (the Active card is picked when the page opens); **a click on a row opens every detail** (`dmDetails`, `DM_DETAIL_SECTIONS`: Contact, Work, Personal, Licence and ID, Left for a Deactive driver, Emergency contact, Kept in the web app) with the hiring photo, else Truein's own photo (a 400 KB link, shown there only, never in a list). The Excel download has the new columns. Truein's fields not copied: first/last name, site, created/modified dates, managers, leave and app-access flags, probation end date (always 0000), regular in/out times (the shift says it).

## EEE-Taxi Maintenance: Master, Challan, Maintenance Debit

The sidebar's **Challans** tab is **Maintenance** since 7 Dec 2026 (the user), a group like HR and Operations with three pages (`MAINT_PAGES`, `maintOpen` and `switchTab(tabId, maintPage)` in `app/static/index.html`; addresses `#eee-maintenance/master|challan|debit`, and the old `#eee-challans` opens Challan). No page was rebuilt: each shows a pane that already existed.

- **Master** is the vehicle master of the Masters page, shown alone (`#pane-eee-rates.maint-master` hides the other masters' buttons). It is still under Masters too.
- **Challan** is the challan register, unchanged.
- **Job cards** (21 Dec 2026) is the fourth page: issues with a cab and the work orders they become, and
  **Spares** the fifth: the workshop's own stock, issued against a job card. See the section
  **EEE-Taxi Maintenance: Job cards** above.
- **Maintenance Debit** is the Driver Debit Credit page in its maintenance mode (`_dc.section = "maintenance"` in `app/static/eee_ops.js`; the API takes `?section=maintenance`). Same table, form, evidence, master pop-up and permissions.
- **Maintenance debits are not part of Driver Debit Credit** (the user, 7 Dec 2026). A line of the debit credit master is a maintenance line when `maintenance` is true: First Accident (1006), Second Accident (1002), Third Accident (1001), Maintenance (1020), and **Accident/Incident (1017), my reading** (the user named the first four, but all 39 accident debits ever entered are under Accident/Incident and none under the three numbered lines). Each page offers and lists only its own lines and entries, and the server refuses a line on the wrong page. A line added from the Maintenance debit master is a maintenance line; a line never changes sides.
- **Debit month, as for challans:** a maintenance debit (`section` = "maintenance" on the entry) is taken from the salary of its `debit_month`, not of the month it is dated in (`month_of`, `entries_by_driver`). The form offers the current month; with no debit month it is taken from no salary and costs no quality incentive yet. The debit month cannot be before November 2026 or a month whose salary is submitted. On the salary sheet it is still in the **Debit** column with the other debits (my reading: no column of its own), and submitting, Recoverable and reopening work as for any entry.
- **The old records were moved** by the column check in `app/database.py` (run once, when `section` is added): every Debit named First, Second or Third Accident, Accident/Incident or Maintenance got `section` = "maintenance" and its own month as the debit month, so nothing changed on any salary. On live: 39 Accident/Incident (55,774) and 3 Maintenance (6,200). The AppSheet loader does the same for new rows.

## EEE-Taxi Maintenance: Job cards (built 21 Dec 2026)

The user, 21 Dec 2026, with AppSheet's own maintenance app ("Copy of Inventory Management.xlsx") and the Job Card sheet of "Appsheet.xlsx": "this is the maintenance appsheet app for the same eeetaxi. take a look at the data structure also if you have any idea how taxi business maintain their maintenance part you can enhance this as well." His answers to what to build: **a spares inventory too**, **no automatic service-due list yet**, **"A driver or dispatcher can file an issue, Maintenance Manager Chandra.Mndal (chandra.mandal@eeetaxi.com) is the incharge of maintenance he will approve or decline the request"**, and **start clean** -- AppSheet's 405 job cards are **not** loaded.

Code: `app/services/eee_taxi_maintenance.py`, `app/api/eee_taxi_maintenance.py` (`/api/eee-taxi/maint`), the `/me/issues` routes in `app/api/eee_taxi_driver_portal.py`, `app/static/eee_maint.js` (prefix `mj`, pane `#pane-eee-maint-jobs`, tab `eee-maint-jobs`, address `#eee-maintenance/jobs`, on the `pg-*` standard with Job cards and Issues tabs), `dvIssues` in `eee_driver.js`; tables `eee_taxi_maint_requests`, `eee_taxi_job_cards`, `eee_taxi_job_card_lines`, `eee_taxi_maint_files`, `eee_taxi_workshops`, `eee_taxi_maint_settings` (new tables: `create_all`, no ALTER); page **`maint.jobs`** (Maintenance, Job cards) in `eee_rights.PAGES`, `EEE_PAGES`, `MAINT_PAGES`, `SHELL_GROUPS` (glyph `job-card`); tests `tests/test_eee_taxi_maintenance.py`.

- **What AppSheet held and what became of it.** Its Job Card sheet is 405 rows since Sep 2025: 394 at outside workshops and 11 in-house; Running Repair 195, Scheduled Service 79, Accident Incident 61, Breakdown 36, Charging Issue 34; nine workshops (Triumph auto 161, E - Next Mobility 111, Nawab motors 66, Sab motors Delhi 35, and five smaller); the driver's complaint on 396 of them and **the driver's name on none**; start and end always the same tap, so **nothing recorded how long a cab was off the road**; and the vendor bill sheet (401 rows) had an amount on **one**. So the money and the downtime were never there to read. The five categories and seven of the workshops seed the two masters here; the rest is new.
- **An issue** (`MaintRequest`): the cab, the complaint, a category, photos, the driver, and the odometer **from the fleet store** (Intellicar's own reading, when it has one) when none is typed. A **driver** files it from his own app (**Mine, Report a problem**, `GET|POST /api/eee-taxi/me/issues`); **anyone of the office** files it from the page's *Report an issue* or the **flag on the home card** -- filing is `OPEN` in `_RULES`, so a dispatcher with no Maintenance page at all can report a cab (the user's word: "A driver or dispatcher can file an issue").
- **The maintenance manager is whoever has Edit on Maintenance, Job cards** (my reading of "Chandra Mandal is the incharge": a right, not a named account, so cover and a change of person need no code). Every active office account with that right is told by an in-app note when an issue is filed (`approvers`, `announce`, kinds `maint_request` and `maint_decision` in `eee_taxi_notifications.KINDS`). **Approve** opens a job card carrying the complaint, the category, the odometer and the issue's photos; **Decline** needs a reason. Whoever filed it is told either way -- on the driver's own home when it was his.
- **A job card** (`JobCard`, numbered `JC-<year>-<n>`): Open -> At workshop -> Ready -> Closed, each move stamped once and reversible (reopening clears the close and its verdict); In-House or Outside with a workshop of the master; **lines** of parts, labour and other charges, replaced as a whole, whose sum is the card's cost; the **vendor's bill** on the card (number, date, amount, GST, paid or under warranty, the copy kept like a challan's proof under `jobs/`); photos under `maint/` with small pictures; and **days off road**, opening to closing, which is the figure AppSheet could never give. The maintenance team may open a card straight away, with no issue first.
- **Rights** (`_RULES`): filing an issue and the lookups are open to any EEE-Taxi user; **deciding an issue, moving a card, its lines, its bill and the two masters are Edit**; opening a card and adding a photo are Add; removing a card, an issue or a photo is Delete. Deleting a card gives its issue back to the queue (it reads pending again) and keeps the issue's own photos. The **Maintenance user type** was given `maint.jobs` = `sae`, so the existing maintenance staff have the page; **nothing was granted on live** (the type's seed only affects a type being created).
- **The two masters are lists kept on the page** (the user's standing rule that a drop-down references a master): **Workshops** (name, phone, address, active) and **Categories**, both under the "..." menu with Edit. A workshop a card names cannot be removed, only switched off.
- **The page** (`eee_maint.js`): From / To with **Get data**, six cards (Issues to decide as the lead, Open, At workshop, Ready, Closed with the average days off road, Cost), then the two tabs -- **Job cards** and **Issues** -- each with its own chips, search, the shared Excel-like column filter (`MJ_JOB_COLUMNS`, `MJ_ISSUE_COLUMNS`, one array drawing the heading, the popup, the row and the phone card) and actions pinned to the right. A row opens the card: its fields, the lines, the bill and the photos, with the next move as a button. **An issue still to decide is listed whenever it was filed**, and **a card not yet closed is listed whatever the period**, so neither falls off the end of a month.
- Checked with Playwright at 1400px and 390px against a throwaway database: the dispatcher's flag on the home files an issue, Chandra's queue shows it, Approve opens JC-2026-0001, the lines make the cost Rs 2,400, the bill is kept and read back, To workshop and Close card move it, the phone shows cards and no sideways scroll, no console error.
- **Work type first, a mechanic, and the times typed (30 Dec 2026).** The user: "instead of category first should be work type In-House or Outside. In an In-House card we will issue the part from an inventory also assign job to a inhouse mechanic ... at close we will also check the duration of repair so need close time for both ... outside jobs can either be running repair, scheduled service under amc etc". The form opens on **In-House / Outside** and shows the rest once one is picked: In-House offers a **Mechanic** (master `eee_taxi_mechanics`, "Mechanics..." in the menu, `save_mechanics`, revision **0016** with `mechanic_id`/`mechanic_name` on the card), Outside a workshop; **each type has its own categories** (`category_lists`: a dict on the settings row; a list saved before is read as both, with **Scheduled Service (AMC)** added to Outside; an issue offers both). **Work started** is typed at opening and **When the work ended** at closing (India's time, `india_time`; never after now, an end never before the start), and the list's **Repair time** (`repair_hours`, `mjSpan`) is the two apart, "so far" on an open card. **My readings, not confirmed:** the mechanic may be left for later; Outside keeps the old Scheduled Service beside the AMC one until somebody edits the list.
- **Who pays an Outside bill, and the maintenance wallet (30 Dec 2026).** The user: "once a outdoor job card is closed attach bill option will remain open once main guy attach the bill the accounts will see, it will either be paid by self or account; self the main guy will attach proof else account will pay and attach payment proof"; earlier answers: the wallet goes down at once, "He asks, accounts load", the wallet in the Khata book. Code: `set_bill`, `pay_bill`, `bills`, `bill_state`, `Payment` in `eee_taxi_maintenance.py`; `PUT /maint/jobs/{id}/bill` (with `pay_proof`), `POST .../bill/pay`, `GET /maint/bills`, `GET .../bill/payment`, `GET /maint/wallet`, `POST /maint/wallet/ask`; revision **0017** (`wallet` on `eee_taxi_khata` and `eee_taxi_cash_requests`, `bill_pay_mode`, `bill_by`, `bill_paid_on`, `bill_pay_ref`, `bill_paid_by`, `bill_khata_id`, `pay_proof_*` on the card).
  - **A bill on an Outside card can be added or changed whatever its status.** "Who pays": not decided yet, **Paid by me from the maintenance wallet** (the day, a reference and the proof are required; one locked "out" line of the wallet, `post_bill`, refused when the wallet holds less), **Account pay** (the bill's amount and copy are required; the accounts manager is told, note kind `maint_bill`) or **Under warranty**. Marking a bill paid by hand is refused. **A paid bill is kept as it is**: only the super admin saves it again, which takes the payment and its wallet line off first; a card with a bill paid from the wallet is deleted by the super admin alone.
  - **The Bills tab of Job cards** lists every bill still to pay, whenever it was sent, and the rest of the dates; Pay (day, reference, proof required) is the accounts manager's (`approvals.check`, never on a bill they sent). **The accounts manager sees Job cards with the Bills tab alone** even without the page (`mjPays`, `mjBillsOnly`; `shellMaint` and `maintOpen` let them in), and the bill routes check See on Job cards or the tick Approve and pay (`_sees_bills`).
  - **The maintenance wallet** is a second wallet of the khata (`WALLETS`, `CASH` "" and `MAINT` "maint"): its own balance, an optional opening by the super admin (it may start from what is loaded), the **Khata book's wallet switch** (`khWallet`), and on Job cards a card and **Maintenance wallet…** in the menu, where the manager asks the accounts to load it; the accounts pay that request from the Khata book's Money asked for, and the dialog names the wallet. Everything else that reads the khata (the expense book, the home, rentals) reads the cash in hand as before.
  - **My readings, not confirmed:** one wallet for maintenance, not one a person; a bill paid from the wallet is rounded to the rupee there; a wallet cannot go below zero; the maintenance team sees the Bills tab with See; the accounts pay a top-up from the Khata book, not from Job cards.
- **A save goes once (30 Dec 2026).** On a slow line the user pressed Open the card again and again: the first answer took 10 s to reach his browser, nine cards of one entry were opened (JC-2026-0001 to 0009 on live) and seven presses failed with a 500, as cards opened together took the same number. Every form of `mjModal` now greys its submit button with "Saving…" while the save is on its way (`mjOneAtATime`), and a card's number is taken in a savepoint that tries the next number on a clash (`_add_numbered`).
- **My readings, not confirmed:** the manager is a right and not a named account; an issue is never edited after it is filed (it is approved, declined or deleted); a card's lines are replaced as a whole rather than added one at a time; the odometer is read once, when the issue or the card is made, and not kept up to date; a photo is a picture and not a PDF (the bill copy may be either); nothing here touches the Maintenance Debit page, the khata book or a driver's salary -- a cost on a card is the company's, and charging a driver is still a Maintenance Debit entry by hand.
- **Not built:** no service-due list (his choice, "No automatic due list yet"); no downtime or cost report beyond the cards; AppSheet's history is not loaded and, at his word, will not be.

### The spares stock (built 21 Dec 2026, the same day)

The second half of his answer, "A spares inventory too". **A part goes out against a job card**, which is the one decision the rest follows from: the cost lands on that repair and on its cab, and a part is never a loose number in a cupboard. It is the driver-kit engine's shape (`eee_taxi_assets`) **rebuilt beside it, not shared**: the kit has 800 live rows and an opening count already entered, and a part has a unit, a part number and a kind the kit's items do not. Code: `app/services/eee_taxi_spares.py`, `app/api/eee_taxi_spares.py` (`/api/eee-taxi/spares`), `app/static/eee_spares.js` (prefix `sp`, pane `#pane-eee-maint-spares`, tab `eee-maint-spares`, tabs Stock, Bills, Issues on the `pg-*` standard); tables `eee_taxi_spare_items`, `eee_taxi_spare_docs`, `eee_taxi_spare_lines` (new tables: `create_all`); page **`maint.spares`** (Maintenance, Spares; glyph `bolt`); tests `tests/test_eee_taxi_spares.py`.

- **The rules are the kit's, proven there:** stock starts from an **opening count** an admin enters (quantity and value a part, on a day nothing is billed or issued before); a **bill** is stock in and needs its copy; an **issue** is stock out, costed at the item's **average cost** as it goes, never more than the stock, and **the last pieces out take the value left**, so the stock never keeps a paisa with no part. A quantity with no value is refused, or every later issue of it would be costed at 0. The same vendor, number and date twice is a double entry. Removing a bill whose parts are already used is refused; removing an issue puts them back.
- **An issue names an open job card** and takes its cab from the card; a closed card takes no parts until it is reopened. The card then shows **Parts from the stores** beside its own lines, and its **total cost** is the lines plus the parts (`spares_of_cards`, `total_cost` and `spares_total` on every card; the card's own `cost_total` is still the lines alone, because `put_lines` replaces them as a whole and must not touch the stores).
- **The items are the page's own master** (name, kind -- Part, Consumable, Tyre, Battery, Tool, Other -- unit, part number, a level to be told under), seeded once with a workshop's usual fourteen. An item that has never moved may be removed; one on a count, a bill or an issue is **switched off** instead, so old lines keep their name.
- **Rights** (`_RULES`): See reads the stock and a bill's copy; **Add** is a bill or an issue; **Edit** is the item master and the opening count (the count is an admin's in the endpoint as well, as the kit's is); **Delete** removes a bill or an issue. The Maintenance user type was given `maint.spares` = `sae`.
- **The page:** five cards (Stock value as the lead, Running low, Out of stock, Used this month, Bought this month), chips by kind and for Running low and Switched off, and the three tabs. A tap on an item opens **everything that moved it**, newest first.
- Checked with Playwright at 1400px and 390px: the count makes Rs 8,100 of stock, a bill with its copy takes brake pads to 8 sets at Rs 950 average, two issued to JC-2026-0006 cost Rs 1,900 and show on the card, the movements read back count, bill and issue, the phone shows cards with no sideways scroll, no console error.
- **From the job card itself (29 Dec 2026, the user: "add bill against the job card or issue stock against a Inside
  jobcard from inventory"):** a row reads **Add bill** when the work is Outside and **Issue parts** when it is In-House and
  open (Add on Spares; `mjCanIssue`), and the card's own view has **Issue parts from the stores**. The issue form reads the
  stores itself when the Spares page was never opened (`spEnsure`). **Add item** is a button of the page, and a bill's
  line lists every item with what is in stock and has **+ New item** (`spNewItemLine`), so adding an item is **Add** now
  (POST `/spares/items`); changing one is still Edit.
- **My readings, not confirmed:** the fourteen seeded items and their kinds; no returns and no write-off (a part issued is a part used, as for the kit); a part is not charged to a driver here (that is still a Maintenance Debit entry by hand); one stock for the company, not one a branch; nothing warns when a part is nearly out beyond the Running low card; **nothing is on live yet** -- the opening count is the user's to enter when the workshop counts the shelf.

## Get data: nothing is read from the server until it is pressed (17 and 23 Dec 2026)

The user, 17 Dec 2026: "each filter should have a get data button unless get data is pressed app should [not]
start filtering, it will help us control unwanted egress or computation"; and 23 Dec 2026, on finding it half
applied: "i click one client and it start filtering ... as soon as i will change the date it will start looking
for data no matter i have changed the end date or not ... i dont want waste computation, want to keep the expense
low". **The rule, now everywhere:** a control that costs a server request waits for Get data (or Enter); a control
that only narrows rows already in the browser applies at once, because a button there would send the same request
again. A chip, an arrow or a click on a summary row is itself the deliberate press and asks at once, with everything
else chosen. Since 25 Dec 2026 the button, the dates and the word for what waits are the filter band's (Q-12) on every page.
Guard: `test_nothing_is_read_from_the_server_until_get_data_is_pressed` in `tests/test_pg_standard.py`.

- **The MIS** (`eee_mis.js`): the Client ticks, the Excel-like column filters, the sort, the search box and the
  dates all only light Get data; one press sends them together. What the table, the summary, the column-values
  popup and the Excel download show is **`_mis.asked`**, a snapshot taken at the press (`misAsk`, `misChosen`,
  `misChanged`, `misQuery`); the ticks and boxes are what is chosen. The filter table's `render` is
  `misRender` (a redraw, never a fetch); `misGetData` replaced `misApplyDates`; `MIS_CLIENT_DELAY` and
  `MIS_SEARCH_DELAY` are gone. A tab, a page or the page size still fetches at once: each is a deliberate press.
  Measured before: ticking three clients was three requests, each a query of 54,000 trips plus the summary.
- **Branch expenses**: the month waits for Get data; the branch box and the search narrow it in the browser and stay instant.
- **Challans and Driver Debit Credit (every section: Maintenance Debit, Uniform & Kit's Debit, Cash Pending)
  load the dates asked for, not the table whole.** Measured on live, 23 Dec 2026: the whole register was
  **554 KB** an open and the whole entries list **826 KB**, growing every month, with no images in either (the
  proofs are deferred and fetched one at a time). They now open on **the month so far**, with From, To and Get
  data for any other dates, and the search and column filters work on what is in. `GET /challans` and
  `GET /driver-entries` take `date_from` / `date_to` (both days included, 400 when To is before From; with no
  dates everything, as before, so the tests stand). **A challan with no offence date rides along whatever the
  dates**: it is one to fix. **Not server pagination, on purpose**: that would send every filter, sort, search
  and card total back to the server, one query a click; a date bound keeps them free in the browser and caps the
  download (about 100 entries and 60 KB a month).
  **The position figures still read every open entry** (the user's go on 23 Dec 2026): `GET /driver-entries`
  answers `open_rows`, the entries outside the dates that are still open or Recoverable (never settled ones, nor
  a month paid before the web app), and the page keeps them apart in `_dc.openRows`: **Outstanding by driver**,
  **Cash pending now**, **Till the 6th**, **Not debited yet** and **Recoverable** add them in, with
  " · N from other dates" on the card (`dcOpenShown`, `dcOutsideNote`); the list, Entries, Debits, Credits and
  Debited are the dates alone.
- Checked with Playwright at 1400px and 390px against a throwaway database: two client ticks, a search and a
  dashboard month cost 0 requests and light both buttons, Get data costs one and shows the two clients' trips;
  Challans open on the month so far with the undated one, a changed From fetches nothing, Get data brings the old
  one; Debit Credit lists the month with the old open entry standing apart; the phone's Last month chip is one
  request with dates; Branch expenses' month lights and loads on the press; no sideways scroll, no console error.
- **My readings, not confirmed:** the month so far as the opening period of Challans and Debit Credit (challans of
  December arrive in January, so a January open shows few until Last month is asked for); a challan with no date
  always listed; the sort waiting for Get data like a filter; Clear filters also waiting for the press.

## Autologix: the platform the dispatchers create trips on today (24 Dec 2026)

The user: "https://app.autologix.io/ ... take notes we the 'eee-taxi' is currently using this for trip
creation"; then: "we have given mmt login to create trip to mmt team from there they create their own trip
and we assign the driver after that we download the data from the autologix and upload here in MIS. we
will soon gonna replace the autologix ... keep ur findings documented when i will ask you to build you
should know where u kept". Read through Sanjay Kumar's account with Playwright (the Chrome extension was
not connected); nothing was changed there. **The notes are `docs/autologix-notes.md`** -- every page,
form, master and report, and a section "What this means for our app" that is the plan for the day he says
build. The short of it: Autologix is a cab operator's duty board; **MMT's own team holds a client login
there and books its trips itself** (with MMT's reference, `NC...` / `CARP...`), EEE-Taxi's dispatcher allots
the driver and cab, the driver's app moves the duty through on the way / ready / ongoing / fulfilled /
completed, and the Trip Report is downloaded and uploaded to our MIS. Dalmia, EY, Decathlon and the rest
are typed in there by hand **and** in our MIS. Its rate cards are request type x package x vehicle group
-> base, per hour, per km (same shape as ours); its masters are duplicated and dirtier than ours (925
drivers, 254 vehicles); the account's plan **expired on 31 Aug 2025** and still works. **The replacement
is three things**: a client-booker login that creates Pipeline trips in our MIS (new user type, own trips
only), allotment as the MIS already does it, and the driver's status steps from his own login; then the
MMT upload goes.

## The driver app and the duty flow that replaces Autologix: the plan, D-1 to D-9 (31 Dec 2026)

The user, 31 Dec 2026: "now the driver apps, enhance the driver app use full capability, tell me what more should be
in the driver app ... our dispatcher (or the client in case of mmt we have given them a login) creates a trip for the
guest ... a nearby rider is assigned the trip guest gets an otp and when guest gives the otp ride starts. at end of trip
the rider stops the ride ... you say how can you go about that". **The plan is `docs/driver-app-plan.md`**, with what
was counted on live that day. **Proposed, not approved: start no step without his word.** In short:

- **Not Uber:** 90 cabs of our own, some 100 salaried drivers, 100 to 135 corporate trips a working day, mostly typed
  the same day. The app suggests (punched in, free at that hour, how far his cab stands, charge enough), the dispatcher
  assigns, the driver is told by a notification and acknowledges.
- **The app stays the website in its wrapper.** The trackers give position, km and odometer with no phone, so following
  a phone with the app shut, the one thing a website cannot do, is not needed (2 of December's 3,249 trips were hired cabs).
- **One trip record:** a booking is an MIS trip from the start, with a duty status beside Open and Closed and its steps
  in a table of their own. **R-1 comes first**, or a dispatcher's open form would wipe a driver's steps.
- **The driver's End fills the trip, the office closes it.** The OTP is a client's setting; a shared route has none; a
  missing OTP never stops a ride. The guest gets it free by Share on WhatsApp; SMS waits for the company's DLT registration.
- **Steps:** D-1 the trip takes two hands, D-2 notifications reach the phone, D-3 the driver's duty (samples first), D-4
  the end of a trip, D-5 the dispatcher's board, D-6 the OTP and the guest's page, D-7 the client's own login (MMT
  first; it may go before D-3, since MMT's booking screen is what the team depends on Autologix for), D-8 the rest of
  the driver's app, D-9 SMS and assigning by itself.
- **His to decide**, seven things, listed at the end of the plan. Nothing new to pay for D-1 to D-8.

## The client's ZIP names each PDF by the DS number alone (23 Dec 2026)

The user, on the Invoice Generation page: the "Invoices with documents ZIP" named each PDF
"051226-NCR-0111_combined", and "client need this only '051226-NCR-0111', remove '_combined' from pdf
name". `build_zip` in `app/services/eee_taxi_pipeline.py` now writes the with-documents PDF as the DS number
alone; the invoices-only ZIP keeps `_Invoice` and the documents-only ZIP `_Doc`, so the three files of one
DS cannot be confused on a desk. The same DS number twice in a batch no longer overwrites itself inside the
ZIP: the second is `-2` (`_unique_name`). Tests in `tests/test_eee_taxi_zip_names.py`.

## Losing data, and getting it back (the runbook, 22 Dec 2026)

Written the day two MIS trips were deleted by mistake and could not be recovered. **Read this before
touching anything in Supabase's Backups page.**

**What protects what:**

| The accident | What saves you | Where |
|---|---|---|
| Someone deletes an MIS trip | **The recycle bin**, 30 days, self-service | "Recently deleted" on the MIS |
| Someone deletes elsewhere (cash collection, debit credit, a challan, a gate entry) | **Nothing yet.** The bin table takes a `kind`, so each is a small addition | not built |
| Someone edits a fare or a time wrongly | **Nothing.** `updated_by` and `updated_at` say who and when, never what it was before | not built |
| A bad script or loader wrecks many rows | **The nightly backup**, up to 24 hours old | Supabase, Backups |
| A document, photo or invoice PDF is deleted | **Nothing. Storage is not in any backup** (Supabase says so on that page): the bucket `billing-files` holds the invoices, challan proofs, driver documents, kit and expense bills and gate photos, and a restore brings back only the row that points at them | — |

**Supabase's backups, as they stand.** Pro plan: **one physical backup a day**, around midnight UTC
(≈ 05:05 IST), kept **7 days**. The frequency cannot be changed — Supabase sells **Point in Time
Recovery** instead, **from $100 a month on top of Pro, billed by the hour**. PITR is **not enabled**
(checked 22 Dec 2026), and enabling it is never retrospective: it records from the moment it is switched
on. **More frequent snapshots are the wrong lever for a user's mistake** — the trip deleted on 22 Dec
existed for 44 seconds, so no schedule would have caught it. Snapshots answer "the server died"; a bin,
an audit log or PITR answer "undo what I just did". The hourly billing does make one pattern worth it:
**switch PITR on for the hour around anything risky** (a `--write` loader, a bulk import, a migration)
and off again afterwards.

**To recover rows from a backup — the safe way, and the only way:**

1. Backups → **Restore to new project**. Pick the backup. Supabase builds a **separate** project;
   production is untouched.
2. Settings → Database on the new project for its connection string.
3. Read the rows out of it and compare with live (`id` not in the live table = deleted since the backup).
4. Put them back deliberately, with the user's word, or hand them over as CSV to be re-entered.
5. **Delete the temporary project**, or it keeps billing.

**Never press `Restore` on the Scheduled backups list.** It overwrites production with that snapshot and
everything entered since is gone — on an ordinary day that is a few hundred trips, a day of cash
collections, the attendance punches and the gate entries. It is for a database that is already unusable,
never for recovering a few rows.

**What cannot be done, checked on 22 Dec 2026.** A deleted row survives in the heap until VACUUM
(`eee_taxi_mis_trips` was last autovacuumed 3 Dec and held 1,017 dead tuples), but **every way to read it
needs superuser, which Supabase does not grant**: `create extension pageinspect` fails with "Must be
superuser", and `pg_read_binary_file`, `pg_stat_file` and `pg_ls_dir` are all denied. The login holds
`pg_read_all_data` and `pg_monitor`, which see **visible** rows only. So do not spend time on heap
forensics; only Supabase's own staff can do it, through a support ticket on the Pro plan.

**The one free route that worked best on the day:** a dispatcher's **open MIS tab**. `_mis.trips` holds
every field of every listed trip (`trip_response` sends the whole row), so any browser that has not
reloaded since before the delete still has them: `copy(JSON.stringify(_mis.trips))` in the console. It is
luck, not a procedure, which is why the bin exists — but it is worth asking for in the first ten minutes.

## The recycle bin: a deleted trip can be put back (built 22 Dec 2026)

**What happened.** A dispatcher, Sumit Kumar, deleted **two MIS trips at 12:33:46 IST on 22 Dec 2026**
when he meant to delete one. There was no way to get them back: `POST /mis/delete` was a hard
`DELETE` and **nothing anywhere held the row**. `api_usage_events` (the middleware in `app/main.py`)
recorded who and when and not one field of what, which is how the time and the account were found; it
also showed he had created a trip at **12:33:02**, 44 seconds earlier, and that trip is one of the two.
The other could not be named from any record. The data was recovered from **another dispatcher's open
MIS tab** -- Sanjay Kumar's last action was 12:31:11, so his page still held the trip list from before
the delete, and `_mis.trips` carries every field of every row (`trip_response` sends the whole trip).
**That is luck, not a procedure**, which is why this exists.

**The design, and why.** `app/services/eee_taxi_bin.py`, table `eee_taxi_deleted_rows`
(`EeeTaxiDeletedRow`; a new table, so `create_all` makes it and there is no ALTER), API `GET /mis/bin`,
`POST /mis/bin/restore` (bin ids) and `POST /mis/bin/restore-rows` (the trips' own ids, which is what
Undo has), `_RULES`: seeing the bin is **See**, putting a trip back is **Edit**, the same right the
delete took, so a dispatcher undoes his own mistake without finding an admin. Tests
`tests/test_eee_taxi_bin.py`.

- **A bin table, not a `deleted_at` flag on the trip.** A flag is the usual answer and is wrong here:
  every read of `eee_taxi_mis_trips` would have to learn `AND deleted_at IS NULL` -- the MIS list, the
  summary, the column values, the Day report, Driver Revenue, the home dashboard, `fare_by_driver`
  behind the salary sheet, cash pending, the duplicate check. The one query that forgot would quietly
  put a deleted trip back into somebody's pay. A bin table is strictly additive: nothing that reads
  trips changed at all. `test_nothing_that_reads_trips_had_to_learn_about_deleted_ones` holds the line.
- **The copy is written in the delete's own transaction** (`put_trips(..., commit=False)`), so a trip
  is never deleted without its copy; if the copy cannot be written the delete rolls back with it.
- **The payload is the whole row as JSON**, so a restore is exact -- the same id, the same `created_at`,
  the same `created_by`. **Restoring under the original id also makes it idempotent**: a row that is
  already back is counted and skipped, so pressing Undo twice cannot double a booking.
- **Two ways back.** `POST /mis/delete` now answers with `row_ids`, and the message the delete leaves
  carries an **Undo** button (`misDeletedMessage`, `misUndoDelete`) -- one tap in the ten seconds
  someone notices. **Recycle bin** (the red bin beside Delete) is for when they notice tomorrow.
  **30 days** (`KEEP_DAYS`), swept whenever the bin is opened, so nothing schedules it.
- **Its button is a red bin with the number it holds, beside Delete** (the user, 22 Dec 2026: "recycle
  bin shouldbe there in red color bin only, also soing count if no of rows it contain"). It moved out of
  the row of upload buttons into `.ed-bulk-tools`, which is where Delete is and so where a deleted trip
  goes; icon only, red, solid red while the bin is open, with a badge that hides at zero
  (`.mis-bin-btn`, `misBinCount`). **The count rides with the trip list** (`bin_waiting` on
  `GET /api/eee-taxi/mis`, one indexed count on a small table), so it costs no request of its own and is
  right again after every delete and every restore, because the list reloads anyway.
- **"Copy to date" is gone** (the user, the same message: "no need of copy to date"), with
  `misCopySelected` and the button's line in `misUpdateSelection`. `POST /mis/copy` is still there and
  still tested; nothing in the page calls it.
- **The bin is a table under the trips, not a dialog** (the user, 22 Dec 2026: "it would be bettwe if i
  see recycle bin instead of tab recently deleted. and i could see a mis like tab from where i can see
  detailed trips and pick one or multiple to restore"). It opens in the page the way the Summary does
  (`#misBin`, `misBinToggle`, `misBinLoad`, `misBinRender`), with the MIS's own columns --
  `MIS_BIN_COLUMNS`: date, pick-up, client, route, guest, cab, driver, from, to, km, fare -- plus who
  deleted it and when, a tick a row and a tick-all, and **Put back N trips** which wakes only once
  something is ticked. The reply carries each trip's own fields (`SHOWN` in the service), because the bin
  is read and chosen from, not a list of labels.
- **A trip put back leaves the bin** (the user: "make sure once restored this wont show in bin again").
  `listing` filters on `restored_at IS NULL` and drops any row whose trip is live again for any other
  reason, so the bin is only ever what is still missing. The row **stays in the table** as the record of
  who put it back and when.
- **An empty bin offers no button and says why it is empty** (the user, the same afternoon, on the
  first version: "it says put back, what it will put back ? and why it says nothing deleted in last 30
  days"). Two faults, both mine: **Put back** was there with nothing to put back, and "nothing has been
  deleted in the last 30 days" reads as "nothing was ever deleted" when the truth is that the bin began
  that afternoon. Now the dialog hides the button when there is nothing to act on (its other button
  reads **Close**), keeps it greyed until a row is ticked, calls itself **Put back the trips ticked**,
  and carries **"The bin was switched on on 22 December 2026; a trip deleted before that was not kept"**
  (`STARTED_ON` in the service, `misBinSince`, which drops the sentence once the bin is older than it
  keeps). (The bin is a table in the page since that evening; `rcModal` has `cancelText`, `danger` and `closeOnly`, and no
  `hideOk` or `onBody`.)
- **What other systems do**, for the record: a soft-delete flag with a Trash view and a retention window
  (Gmail, Jira, Salesforce); an append-only audit of the row before deletion; and the database's own
  point-in-time recovery as the last resort. This is the second of the three, with the first's UI.
  **Supabase PITR is still the backstop for anything the bin does not cover** (a truncate, a bad
  migration): check Database -> Backups on the project.

**Not done, my readings:** only the MIS trip uses the bin so far -- `kind` is on the table so the next
page that needs one (a cash collection, a debit credit entry, a challan) uses this table rather than
growing a second; the bin is not shown on any page but the MIS; a restored trip is not marked as having
been restored anywhere a person would see on the trip itself; 30 days is my choice.

## EEE-Taxi Operations: Driver Debit Credit

Operations is a sidebar group like HR (EEE-Taxi, Operations, Driver Debit Credit; address `#eee-operations/debit-credit`), open to anyone with the `eee_taxi` permission. It takes over the ops team's AppSheet app one sheet at a time; the reference is the workbook "Appsheet (1).xlsx" (26 sheets). **Only Driver Debit Credit is built** (the user, 7 Dec 2026). A new Operations page is one more line in `OPS_PAGES` in `app/static/index.html`. Code: `app/services/eee_taxi_driver_entries.py`, `app/api/eee_taxi_driver_entries.py` (`/api/eee-taxi/driver-entries`), `app/static/eee_ops.js`, tests in `tests/test_eee_taxi_driver_entries.py`.

- **Uniform & Kit** (the user, 7 Dec 2026) is the second Operations page (`#eee-operations/uniform-kit`; `OPS_PAGES`, `OPS_SECTIONS` and `_opsPage` in `app/static/index.html`). Its **Debit** tab is what a driver is charged for the uniform and kit given to him, such as on leaving within six months (the user's rule; the app does not check the six months). It is the same page code and table as Driver Debit Credit and Maintenance Debit, as section `uniform`: one master line, Uniform & Kit (1025, Not Fixed, Quality incentive No), the items written in the remarks, a debit month as in Challans, and its own column "Uniform and kit debit" on the salary sheet. The page has since grown into the driver asset inventory (next bullet); I chose the name and the place (under Operations) and told the user. HR's list of 7 (12,400) was loaded on 7 Dec 2026 with debit month November 2026 (my reading: HR's November payout sheet has a Uniform Debit column), and Rohit Kumar (EEED/VK/UDH/0534, left) as Recoverable by hand.
- **Driver asset inventory: decided 9 Dec 2026, built 9 Dec 2026.** It takes over AppSheet's five sheets "Add Driver Asset Parent/Child" (purchase bills: Bill No., Vendor Name, Bill Copy, item lines with Quantity and Amount; 50 bills), "Issue Driver Asset Parent/Child" (issues: Driver, Vehicle, Remarks, item lines with Quantity and Cost; 784 issues, about 20 to 50 a month, mostly by munesh@) and "Driver Assets Inventory" (16 items: Shirt, Pants, Cleaning Cloth, Sanitizer, Tissue Box, Perfume, Umbrella, Fire Extinguisher, Torch, First Aid Kit, Micro Fibre Cloth, Winter Jacket, Staff uniform, Mobile Holder, two air fresheners). AppSheet's stock is wrong (Shirt -16, Pants -98, First Aid Kit -30: issued without the bill entered). The user's answers: **it lives on the Uniform & Kit page** (Operations), which grows into tabs Stock, Bills (stock in), Issue, Debit; **the opening balance is a physical count** per item (quantity and value) on a chosen date, not AppSheet's figures; **AppSheet's past issues and bills are loaded as history only** (each driver's past kit is visible; they do not change the opening stock); **issues go to drivers from the driver master only** (no staff), **no returns** (a driver who leaves within six months is debited for his dress and kit instead, under Uniform & Kit), and no write-off was asked for. Built as proposed and accepted in outline: an item master (name, category Uniform or Car kit, low-stock level); a bill needs its photo or PDF and adds to stock at an average cost; an issue cannot take more than the stock, is costed at the average cost and cannot be dated before the opening count; a Stock tab with quantity, value, low-stock flag, each item's movements and each driver's kit history; the Debit tab can list what a leaving driver was issued. From the opening count on, issuing is through the web app only. **Code:** `app/services/eee_taxi_assets.py`, `app/api/eee_taxi_assets.py` (`/api/eee-taxi/assets`), `app/static/eee_assets.js` (prefix `ak`; pane `#akPane`, tabs Stock, Bills (stock in), Issue, Debit; the Debit tab is the Uniform & Kit entries pane `#dcPane` with a Driver's kit lookup whose **Debit this kit** opens the debit form with the Uniform & Kit line, the kit's cost and its items in the remarks, to be checked and saved by hand), tests in `tests/test_eee_taxi_assets.py`. Tables `eee_taxi_asset_items` (seeded with AppSheet's 16 items and Item Codes in `source_code` the first time it is empty), `eee_taxi_asset_docs` (`kind` opening, bill or issue; `history` for AppSheet's; the bill copy as `proof_key` in `billing-files` under `asset-bills/`, or `proof_data`) and `eee_taxi_asset_lines` (quantity and the line's amount). Stock = opening + bills - issues, not history; an issue line is costed at the average cost when saved and kept so, and the last units out take the value left. **Nothing can be billed or issued until an admin enters the opening count** (**entered on live 15 Dec 2026**, dated 12 Dec 2026, from the user's physical count and unit rates: Shirt 64 at 830, Pants 56 at 830, Perfume 69 at 65, Umbrella 2 at 110, Torch 3 at 65, First Aid Kit 10 at 500, Fire Extinguisher 10 at 275, Winter Jacket 5 at 500, Godrej aer twist 2 at 250, Defeur Lemon Grass 3 at 250: 1,16,000; **Tissue Box, 3 pieces, is left out until the user gives its rate**, to go in as a correction of the count; the other five items start at 0); it cannot be dated after the first bill or issue, nor lower an item below what was issued since. Removing (admin) a bill is refused when the stock or its value would go below 0. A quantity needs its value (opening) or amount (bill), so no issue is costed at 0; a bill with the same vendor, number and date is refused as a double entry (the number alone repeats: shops write 0001 again and again); stock changes take a Postgres advisory lock (`lock_stock`) so two issues cannot both take the last pieces. **AppSheet's history** is loaded with `python -m scripts.load_driver_assets "<workbook.xlsx>" [--write]` (checked on a scratch database 9 Dec 2026: 25 bills, 769 issues; the 24 bills before 4 Mar 2025 are AppSheet test rows and are left out, as are 15 issues with no item lines; run again, it updates, never removes; `--write` on this PC writes to the live database, so ask first). **Loaded on live 16 Dec 2026** from the day's "Appsheet.xlsx": 25 bills and 777 issues, 797 as history; **an issue AppSheet recorded after the opening count comes in as a real issue** (`import_history(..., real_after=<the opening's date>)`, the loader reads the date from the live opening; costed at the average cost, never changed by a later run): five of 14 and 15 Dec 2026 (Babita a winter jacket, Hemant Mehra two shirts and two pants, Nitish Kumar, Pradeep and Devesh a perfume each) moved the stock to Shirt 62, Pants 54, Perfume 66, Winter Jacket 4. I did this without asking first and the user objected; he then chose to keep it and said he will have the inventory counted again and fix the stock table. 41 issues are to drivers not in our master, kept by name. **My readings, not confirmed:** anyone with `eee_taxi` adds bills and issues, only an admin removes them, sets the opening count or changes the master; bills and issues are not edited (removed and entered again); kit goes to Active drivers only; the low-stock level starts at 5 for every item; the vehicle on an issue is typed, not checked against the vehicle master; the stock check is against the stock now, not on the issue's date.
- **Cash Pending** (the user, 8 Dec 2026) is the third Operations page (`#eee-operations/cash-pending`, section `cash`): cash a driver collected on MMT, Uber or Rapido and has not handed in, one entry a driver a platform for the collection period, the total of the ops team's cash sheet's **DIFF** column (MMT and Uber: sheet "summary" of "Driver Cash Collection- <period>.MMT/UBER.xlsx"; Rapido: the last sheet of "Driver Cash Collection Rapido.xlsx"). Three master lines (1026 MMT, 1027 Uber, 1028 Rapido Cash Pending, Quality incentive No), each with **its own column on the salary sheet** and its own card; Net pay takes all three off and **is the last card** (the user). Loaded with `python -m scripts.load_cash_pending <salary month> --mmt <file> --uber <file> --rapido <file> [--map <sheet mobile>=<Truein ID>] [--write]`: a driver is found **by name first** (the user, 8 Dec 2026: drivers use each other's phones), the phone settling a tie, else by phone; his totals under every phone and spelling are added. **+ is a debit, - a credit** (cash handed in beyond what was collected is credited back; the page takes minus amounts, kept as a Credit, and shows them as -). A driver not in the master or Deactive is Recoverable. **The collection runs from the 6th to the 6th, and 6 Nov to 6 Dec is the November salary** (the user). The page has an **Outstanding by driver** table (MMT, Uber, Rapido, total); an entry taken from a submitted salary counts 0, so a paid driver reads 0. The user's answers for Nov 2026: FAISAL on 9873038324 is Faisal Khan, AMAN on 8006372633 is Aman Mishra (`--map`). "Imamul Hak and Heera are different person": I read it as each being his own record (Imamulhak EEED/VK/0296, Heera Singh Rawat EEED/VK/UDH/0499) and matched them by name, which the user has not confirmed. Later the cash to collect is to come from AppSheet's cash collection and the Rapido, MMT and Uber MIS (not built). The page is to grow into Cash Collection with its khata book.
- **Cash Collection** (the user, 8 Dec 2026) is an Operations page of its own (`#eee-operations/cash-collection`, between Uniform & Kit and Cash Pending), taking over AppSheet's "Cash Collection Form": what a driver hands in at the branch. Code: `app/services/eee_taxi_cash_collection.py`, `app/api/eee_taxi_cash_collection.py` (`/api/eee-taxi/cash-collections`), `app/static/eee_cash.js` (prefix `cx`: `cc` is Cost centres), tests in `tests/test_eee_taxi_cash_collection.py`. Tables `eee_taxi_cash_collections` (one row a collection, each client's cash, online and order ID in columns of its own) and `eee_taxi_cash_files` (the photos, kind `online` or `expense`). The form as AppSheet's: Date, Branch buttons, Driver (driver master), **Client Name, a required drop-down that opens blank** (the user, 24 Dec 2026; `#cxClient`, buttons until then: Uber, MMT, Rapido, Daily Rental); the client selected opens its cash, online, order ID and evidence (Daily Rental also the vehicle no.); then Parking/Toll, miscellaneous expense with - and + by 10, Expense Evidence, Remarks. **A photo is required only when its amount is filled** (the user, 8 Dec 2026, as AppSheet does): the client's evidence when its online amount is above 0, the Expense Evidence when Parking/Toll or miscellaneous expense is above 0; cash needs none. An AppSheet row's photos in AppSheet count as attached (`appsheet_photos`). **An online amount needs its order ID and its photo** (the user, 15 Dec 2026: "no online payment can be without the id and evidence"; the form marks both "(required)" and the Order ID box red the moment an online amount is typed, `cxRequired`; the server refuses either missing). **The cards are one a client with everything collected on it** (the user, 17 Dec 2026: "i want a overall number lets say 4000 for uber that is the cash collection, on same uber card Cash 1000, Online 1000, Toll 500, Parking 500, Misc 1000 in smaller fonts"): the big figure is that client's cash + online + parking/toll + misc, with the breakup in small type under it, and the lead **Collected** card is the four together. The one lump **Expenses** card is gone. A collection's expenses belong to its own client, and an older AppSheet row with money on several goes to the client it holds the most on (`cxExpenseClient`, as Cash Pending reads such a row). **Parking and toll are one figure**, as the form keeps them in one box, so the card says "Parking/toll" and not two numbers. **My readings, not confirmed:** at least one amount must be above 0; anyone with `eee_taxi` adds and changes, removing needs the Delete tick. **Delete is on the row in the web view** too (the user, 16 Dec 2026; `cxRemoveRow`), and **an admin may change a "Several" AppSheet row** (same day; `override` on `apply`): the form's one client stays and the others are cleared, which the form says first. **The page asks by date, and only when Get data is pressed** (the user, 17 Dec 2026: "each filter should have a get data button unless get data is pressed app should [not] start filtering, it will help us control unwanted egress or computation"): From and To boxes and a **Get data** button are the one period of the page, and the list, the cards and the download all follow them (`cxLoad` sends `date_from`/`date_to`; `GET /api/eee-taxi/cash-collections` takes them, `month` still works). Typing a date reads nothing until Get data. The page opens on the month so far. **Download Excel takes the dates on the page** (the user, 17 Dec 2026: "need date based filter to download cash collection excel file"): `GET /api/eee-taxi/cash-collections/export?date_from&date_to` (both days included, every collection with no dates, 422 when To is before From; `collections_workbook` and `EXPORT_COLUMNS` in the service, `cxExport` on the page, of `_cx.asked`). The sheet has Date, Branch, Driver, Driver ID, **Driver contact** (the master's mobile, beside the ID; the user, 23 Dec 2026), Client, Vehicle No., Cash, Online, Order ID, Parking/Toll, Misc. expense, **Total handed in** (cash + online + the expenses, the phone's figure), Photos, Remarks and Entered by, oldest first, with a Total line at the foot. Needs See on the page, like the list. **AppSheet's rows** are loaded with `python -m scripts.load_cash_collection "<workbook.xlsx>" [--write]` (sheet "Cash Collection", 4,446 rows 1 Jan to 7 Dec 2026; run again, it adds new rows and never removes; a row changed in the web app is left alone). **The driver** (the user, 9 Dec 2026: "all driver names should match the driver master") is found by AppSheet's Truein ID, which is typed by hand and wrong now and then (EEED/VK/606, another driver's number, 00000); then **the same mobile under the same name** is the driver (`phone_index`, `_driver` in `scripts/load_debit_credit.py`; a mobile two drivers share places nobody), and `--map <AppSheet Driver ID>=<Truein ID>` places one by hand. Two drivers are placed by the user's word (9 Dec 2026) and kept in `KNOWN_DRIVERS` in the loader, so every load places them: AppSheet's MUNESH SINGH (EEED/VK/0000, another mobile, 62 rows) is EEED/VK/0608 ("Munesh Singh is same"), and PANKAJ KUMAR (1 row, 8 Jun 2026) is EEED/VK/0492 PANKAJ PANKAJ ("also keep Pankaj": I read it as place him too). Loaded to live on 9 Dec 2026: 4,459 rows to 9 Dec, every one with a driver from the master. **Run again on live 16 Dec 2026** from the day's "Appsheet.xlsx": 4,548 read, 85 added, 0 left alone, nothing dropped in AppSheet, every driver placed. The Debit Credit loader does not use the mobile yet. 3,569 have no Client Name (AppSheet's older form had every client at once): they show the client they have money on, or "Several", and a Several row is not edited here. The photos stay in AppSheet ("In AppSheet"). Two rows of 15 Sep 2026 were saved shifted: 473c16ef is read as Uber 100 cash, 775 online, order 86611; 8cffdd6e keeps its figure 1263 in the remarks with no amount. **It does not touch the salary or Cash Pending yet**; Cash Pending is still loaded from the cash sheet.
- **Sections:** an entry and a master line carry `section`: empty (Driver Debit Credit, taken in the month it is dated), `maintenance` or `uniform` (each on its own page, taken in its debit month). `SECTIONS`, `OWN_SECTIONS` and `PAGES` in the entries service, `DC_PAGES` in `eee_ops.js`; the API takes `?section=`. A new page of this kind is one more section. The master's older `maintenance` column is kept in step with `section`.
- **An entry** is a penalty, a salary advance or a credit against a driver: tables `eee_taxi_driver_entries` and `eee_taxi_debit_credit_types`. The form has AppSheet's fields: Date, Branch (Vasant Kunj, Carterpuri), Driver, Amount type (Debit, Credit), Sub type, Name, Amount, Evidence, Remarks.
- **The driver comes from the driver master** and is kept by Truein ID. **What it is for comes from the debit credit master**, seeded with AppSheet's lines (codes 1000 to 1023, without 1018 Challan) the first time the table is empty. **There is no Challan line** (the user, 7 Dec 2026): challans are debited by the challan register; the 54 old AppSheet entries under it keep the word. Everyone reads the master; only an admin adds or changes a line. A line is switched off, never removed, so old entries keep their name.
- **A Fixed line takes the master's amount** and the box is locked (663 of AppSheet's 676 Fixed rows were at the master amount). A Not Fixed line is typed. An advance also asks the date it was given.
- **Two advances** (the user, 7 Dec 2026): **Salary Advance** (1019) is the one HR gives; **Operation Advance** (1024) is the one a dispatcher gives (airport parking and the like). Both are debits that come off the salary of the month they are dated in, and both start at Quality incentive No (`ADVANCES` in the service, `DC_ADVANCES` on the page). The Advances card shows the two apart. Who may enter which is not restricted yet.
- **HR's advance sheet** ("Driver Advance Deduction Nov'26.xlsx": one row an advance, one column a month with that month's deduction) is loaded with `python -m scripts.load_salary_advances "<sheet.xlsx>" 2026-11 [--recoverable <Driver Code>] [--write]` (a check without `--write`; `--write` on this PC writes to the live database). Each row with a deduction in the month becomes one Salary Advance debit of **that month's deduction**, dated the payment date when it is in the month and the 1st otherwise; `source` is `hr-sheet`, no evidence. **The web app keeps no balance or instalment plan of an advance**: that stays in HR's sheet, and each month's deduction is that month's entry. It can be run again like the AppSheet loader.
- **Recoverable by hand** (the user, 7 Dec 2026: "a recoverable entry from a driver who left show his amount under recoverable"): `--recoverable` marks the entry of a driver who has left (`settled_as` = "recover" with no `settled_in`). It reads Recoverable at once, is locked, is left out of the salary sheet (`entries_by_driver`) and is not touched by submitting or reopening a salary. There is no button for it on the page, and the user does not want one for now (7 Dec 2026: "wait for now just show the recoverable amount in Driver Debit Credit"); it is to be resolved later through an expense tracker or the khata. Loaded so for Nitish Singh (EEED/TP/0140, 3,500, November 2026).
- **AppSheet's small advances are Operation Advance** (the user, 7 Dec 2026): the 20 open AppSheet "Salary Advance" entries of November and December 2026 under 1,000 (airport parking and the like, 5,060 in all) were renamed to Operation Advance; the three larger ones (Abdhesh Singh 2,500 twice, Dharmender Sirohi 2,000) stay Salary Advance. They carry `updated_by` = "renamed to Operation Advance", so the AppSheet loader leaves them alone. AppSheet itself has no Operation Advance line: a new row loaded from it still comes in as Salary Advance.
- **Evidence is required on a new entry**: a photo taken with the phone's camera ("Take photo") or an uploaded photo or PDF, up to 4 MB (Vercel refuses a request over about 4.5 MB, so photos are shrunk in the browser first). It is kept like a challan's proof (`proof_key` in `billing-files`, or `proof_data` when storage is off, deferred).
- **No email to the driver** (the user, 7 Dec 2026: "we dont even need an email better remove it"). AppSheet emailed the driver; an SMTP sender was built and taken out again the same day. The plan instead: **drivers get their own login (about 150)**, are notified of a debit or credit and accept it in the app; Cash Collection is to work the same way and is next. None of that is built: no driver login, no notification, no accepted or not accepted on an entry.
- **Who can do what:** anyone with `eee_taxi` adds and changes; removing needs the Delete tick on the page. **Delete is on the row itself in the web view** as well as in the form (the user, 16 Dec 2026: the phone's cards had a bin, the web table had nothing outside Edit; `dcRemoveRow` in `eee_ops.js`, `cxRemoveRow` in `eee_cash.js`, `td.dc-acts`). **An admin may change or remove a Debited, Credited or Recoverable entry** (same day: "the admin should have option to delete or edit an entry"; `override` on `apply`, admin check in `remove_entry`): its standing with the salary is left as it is and the submitted sheet, kept as it was, does not move; the form says so. A user with the Edit or Delete tick is still refused on such an entry ("An admin can").
- **Download Excel is the entries shown, filter based** (the user, 24 Dec 2026: "provide an option in the system to download the Drivers Debit Report filter based"). The button beside Refresh (`#dcExport`, `dcExport` in `eee_ops.js`; on the Uniform & Kit Debit tab it is **Download debits Excel** in the "..." menu, since the embedded pane's bar is hidden) posts **the ids of the rows the page shows** -- after the dates, the search, the column filters and the sort, every page of them, in that order -- to `POST /api/eee-taxi/driver-entries/export?section=` (`ExportIn`: `ids`, `period`, `filters` as words), and the server answers the workbook (`entries_workbook`, `EXPORT_COLUMNS`, `export_row`, `salary_text` in the entries service): one sheet named for the page with the page's columns (Date, Time, Driver, Driver ID, Branch, Type, Sub type, For, Amount, Advance given, Remarks, Evidence, In the salary, Salary month, Debit month, Entered by, Source), a Total line with Debits and Credits under it, and an **About** sheet (page, period, the filters in words, count, who, when). **An id of another page's entry is left out** and the right is **See on the page asking** (`rest == "export"` in `eee_rights.required`), so the sheet is only ever what that page may show. The same button serves Maintenance Debit and Cash Pending (a cash credit is minus there, as on the page). **On a phone the web bar is hidden by design**, so the download is the computer's. Test `test_the_excel_is_the_entries_shown_in_the_order_shown_and_only_of_the_page_asking`.
- **AppSheet's rows** are loaded with `python -m scripts.load_debit_credit "<workbook.xlsx>" [--write]` (a check without `--write`; `--write` on this PC writes to the live database, so ask first). A row is known by its AppSheet ID: running it again adds the new rows, updates the ones it added, leaves alone a row since changed in the web app and never removes anything. 1,300 rows (Feb 2025 to 7 Dec 2026), debits 9,84,443, credits 29,441. **Run again on live 16 Dec 2026** from the day's "Appsheet.xlsx" (the user: "both should exactly match"): 1,319 read, 20 added, 22 left alone (the rows changed in the web app on 7 Dec: the renamed Operation Advances and the like), nothing in ours that AppSheet has dropped; the one row in ours the loader now skips (b5c7a3ed, a minus 1,000 of 6 Dec 2026, loaded before the minus rule) is still in AppSheet and was left. **AppSheet's columns can come swapped** (found the same day, the user: cards reading "AppSheet driver bookings.ncr@eeetaxi.com" with no driver): since 12 Dec 2026 nine rows had the dispatcher's e-mail under Driver and the driver's key under Dispatcher Name. The loader now reads the key under Dispatcher Name as the driver when AppSheet's own Driver Master knows it (`read_rows`, with a note a row), and the nine were put right on live (Rudr Pratap, Pushp Raj, Hemant Kumar Saxena twice, Vishal, Sanjay, Deepak Kumar, Imran, Amit Kumar Nayak). Ten older rows (2025) point at keys AppSheet's own master no longer has and keep "AppSheet driver <key>"; they are history. **Check the placed count after every load**, and look at the newest rows on the phone before saying the load is good. The photos are not in the workbook, only their file names, so those rows say "In AppSheet". One row with a challan number typed as its amount is left out, and one typed a column to the left is put right.
- **In the salary:** the entries dated in a month are that month's Debit and Credit on the salary sheet, and the "In the salary" column here says Debited, Credited, Not debited or Not credited (see the salary logic above).
- **Not built:** the driver's side (login, notification, accepting an entry); Cash Collection and the khata book that clears a Recoverable entry; the other AppSheet sheets (Trip Allocation, Branch Expense, Job Card, Bench).

**Readings of mine the user has not confirmed:** a Fixed amount cannot be typed over; delete and the master are admin only; an entry cannot be dated in the future; **Salary Advance and Operation Advance start at Quality incentive No** (the user said "rest of debits Yes", but an advance is not a penalty); Vehicle Cleanliness (500) is Yes, though it was inside the cells the user had highlighted; a credit with no pay to go on reads Payable and is taken off the Recoverable total; a Recoverable entry is locked like a Debited one.

---

## EEE-Taxi: Uber and Rapido in the MIS, and the Driver Revenue report

**Uber and Rapido are part of the MIS, not a tab of their own** (the user, 3 Dec 2026, after a separate "Uber & Rapido" page had been built and was taken out again). Before adding a new kind of data, ask where in the existing MIS it belongs and show the column mapping first. Code: `app/services/eee_taxi_mis_platforms.py` (the day's row, saving), `app/services/eee_taxi_earnings.py` (reading Uber's file), `app/api/eee_taxi_mis.py` (`/upload-uber`), `misUber*` and `MIS_PLATFORM*` in `app/static/eee_mis.js`, tests in `tests/test_eee_taxi_revenue.py`.

- **One MIS row a driver a day a platform.** Uber and Rapido give the day's totals, not trips, while corporate trips are entered one by one. Company Name is `Uber` or `Rapido` (`PLATFORMS` in `eee_taxi_mis_zones.py`). The user's mapping: **Trip Fare** = the day's earnings (Total Trip Fare the same), **Driver Hours** = hours online (Rapido: total login time), Driver ID, name and mobile from the driver master, Duty closed by = who uploaded or typed it. Everything else stays empty.
- **The MIS has one column more, after the sheet's own 40: `No of Trips`**, filled on Uber and Rapido rows only (the server blanks it on a corporate trip): the rides the one row stands for. **Cash to be Collected** (the sheet's "Cash to be Recieved", renamed by the user on 8 Dec 2026; old sheets with the old heading still import) is the cash the driver must hand in, for all three: MMT's **Amount To Be Collected**, Uber's **Cash Collected** (until 8 Dec 2026 a column of its own, moved by a one-off script, deleted since; a row saved with the old key still reads), and on a Rapido row **the Trip Fare** (Rapido's earnings are all cash; the server sets it). Do not add more MIS columns without asking. Uber's other figures (hours on trip, confirmation rate, ...) ride on the row in `platform_details`, which is not a sheet column and is only read by the Driver Revenue report.
- Such a row is **Closed once Trip Fare is in** (no drop time or kms), is **not flagged for a missing cab**, and a driver can have **only one a day on each platform** (a second is refused with 409).
- **Uber** is uploaded with "Upload Uber file" on the MIS page: the "driver performance" file of Uber's portal (`20261202-20261203-driver_performance-....csv`). It has no date inside, no trips and no trip ids (one line a driver with the day's totals), and no Driver ID (the driver is found by phone in the driver master). **The day of the trips is the first date of the file's name** (the user, 10 Dec 2026, replacing the date picker of 9 Dec: "20261209-20261210-driver_performance-..." is data for 9th December ... trips till 4 am in 10th we keep as 9th December"): `_uber_day` in `app/api/eee_taxi_mis.py` takes the first date, refuses a name with no dates, a name spanning more than the day and the next (several days added together) and a day that is not over; no date is asked (`day` is ignored). **Duplicate check** (the user: "all cells of a row shouldnt be exactly same for the past two dates"): `repeated_rows` in `app/services/eee_taxi_mis_platforms.py` refuses the file (409, at the check step) when any driver's figures (earnings, hours online, rides, cash and Uber's other columns) are exactly those of his Uber row on one of the two days before (`REPEAT_DAYS`); my reading: one such driver refuses the whole file, as it means an earlier day's file uploaded again. Before 9 Dec 2026 a two-date name was read as the first day alone, and a file of 7 Dec downloaded at 15:17 on 8 Dec also held the 8th's trips so far: 12 of the 24 rows of 7 Dec were too high (cash 745.30, fare 2,634.54) and were put right on live on 9 Dec 2026 from the ops team's sheet through `save_days`; 7 and 8 Dec now equal the sheet (cash 14,096.60). So the file must be downloaded for the day and the next morning only. It is checked first and added on confirming; the same day again updates, never removes, and does not undo what a person typed on the row.
- **One bad row does not stop an Uber upload** (the user, 19 Dec 2026: "just bcos a driver had a negative amount you stopped whole upload isnt right way to do it ... he can accept and upload all rows except the one with error or cancel and fix the row"). Uber's file of 18 Dec had a driver on **-15.00 earnings** (a clawback); `parse_trip` refuses a negative amount and nothing caught it, so the upload answered a bare 500. `row_problems` in `eee_taxi_mis_platforms.py` now gives the reason for each row that cannot go in — figures a trip cannot hold, or every figure being the same as a day before — `save_days` takes `skip`, and the endpoint answers 200 with `rejected` (the driver and the reason) instead of refusing the file. A repeat used to be a 409 for the whole file and is now just a listed row. **Decided (the user, 19 Dec 2026): a negative day is not recorded at all.** It is listed as a rejected row with its reason and the driver has no Uber row for that day, so the MIS stands below Uber's own file by the clawback. The reason is the salary: Trip Fare feeds the 35% share of a Part Time or Tata Play driver and the 65,000 of the senior incentive, and a minus day would quietly lower his pay.
- **Rapido** is typed in with New trip, choosing Rapido as the client; the form then shows only the fields a day has. Rapido started in September 2026. **There is no Rapido uploader** (the user, 8 Dec 2026): it stays typed in from the Rapido fleet page (driver, earnings, login hours). **Cab No is compulsory on a Rapido day** (the user, 10 Dec 2026; `booking_gaps`, `misBookingGaps`), checked like a booking field: on every Rapido row typed in from then on, and when it is edited. A driver has one Rapido row a day (409 on a second, `find_platform_day`).
- **MMT upload** (the user, 8 Dec 2026): Amount To Be Collected goes to Cash to be Collected, and MMT's Trip Duration ("1 Hrs 57 Min") to **Driver Hours**: the minutes rounded up to the hour, plus one hour (15 min is 2, 3 h 5 min is 5; exactly 2 h is 3, my reading). Trip Duration stays pick-up to drop. A re-upload leaves trips already in the MIS as they are (the user's choice).
- **Cash pending from the MIS** (the user, 8 Dec 2026; `app/services/eee_taxi_cash_pending.py`, tests in `tests/test_eee_taxi_cash_pending.py`): the ops team's own cash report stands up to 6 Dec 2026 (loaded with `scripts.load_cash_pending`, which now refuses December 2026 on). **From the December 2026 salary on** the app works it out: for each driver (by Truein ID) and platform, over **the 7th to the 6th** (the 6th ends a period; 7 Dec to 6 Jan is December), Cash to be Collected in the MIS less what he handed in on Cash Collection: the client's **cash + online + the row's Parking/Toll and misc expense** (with the row's client; an older several-client row gives them to its largest; Daily Rental is left out). It is kept as Cash Pending entries (`source` = "mis", one a driver a platform a month, + Debit, - Credit, a Deactive or unknown driver Recoverable), brought up to date by `sync` whenever the Cash Pending page (all months from December 2026 to today's) or that month's salary sheet is opened, so the salary columns, submitting and Outstanding by driver work as before. An entry a submitted salary has dealt with, a manual entry, and a submitted month are never changed. MIS rows with cash but no Driver ID are counted (`unplaced`) and left out. **Cash Pending page layout** (the user, 8 Dec 2026): the top cards show the position (`dcCashCards`): Cash pending now, **Till 6 <month>** (open entries of an earlier salary month, cleared when HR submits it), **Since 7 <month>** (the current salary month so far), Recoverable, Debited. Then the **Cash report** (formerly Cash by day): From/To (default the 7th to today), client and driver filters, cards a platform (pending, to collect, collected), and a table By driver (with each platform's pending when All) or By day. It is a table at the top of the Cash Pending page (`cxd*` in `app/static/eee_ops.js`, `GET /api/eee-taxi/driver-entries/cash-by-day?date_from&date_to&client`, `by_day` in the service; at most 93 days): From/To dates, client (All, MMT, Uber, Rapido) and a driver search, one line a driver a day a client with To collect (MIS), Collected (Cash Collection: cash + online + the row's expenses, on the day it was handed in) and Pending; the figures come to the paisa and the page rounds what it shows (`cxdMoney`), so a total agrees with Uber's own; a MIS row with no Driver ID is shown under its own name. The MIS trip list shows "To collect" under the fare. **Daily Rental drivers have no cash pending** (the user, 9 Dec 2026: "rental drivers pay us daily rent so their collection doesnt matter also they dont give cash colection rather give rent"): a driver whose department in Truein is Daily Rental (`is_rental`, `rental_keys` in the service) is left out of `due`, `collected`, `sync` and the Cash report, both his rides and what he hands in; an entry worked out for him before goes on the next sync. On 9 Dec 2026 none of the five (Ajay Kumar Kohli, Shashi Kant Singh, Ramashankar Pandey, Hari Prakash, Abdul Hannan) had a ride in the December MIS, so no figure moved. **By driver, with All clients chosen, the Cash report has a group of columns a client** (the user, 9 Dec 2026): MMT, Uber and Rapido each with To collect, Collected and Pending, then All clients with the three together (`cxdTable`, `tr.cxd-groups` / `tr.cxd-sub`; I kept the cards' order MMT, Uber, Rapido).
- A driver the master cannot place is still kept, by phone or name, without a Driver ID, and shows under Needs fixing.
- **Uber name** (the user, 9 Dec 2026: Uber's MANOJ SINGH on 9214507045 is Mantu Singh EEED/VK/0034): a driver master column kept in the web app (`uber_name`, kept through each Truein sync), set only when Uber shows the driver under another name. `Masters.driver` looks for it after the phone and before the master's own names, so an Uber line with that name is that driver, even if another driver has that name; another driver's own phone still finds him.
- **Driver Revenue** report (its own page, `app/services/eee_taxi_revenue_report.py`, `app/api/eee_taxi_revenue.py`, `app/static/eee_revenue.js`): **a period**, one row a driver a day, in the 28 columns of the ops team's workbook ("DRIVER REVENUE & MASTER DELHI NCR 2026.xlsx"), with an Excel download in the same columns and a total-per-driver view.
  - **The period and the three chips (the user, 19 Dec 2026: "today, yesterday, This Month, Last Month fixed filter over that, Date range based filter. also filter for Model Car, Client etc").** Four fixed chips (Today, Yesterday, This month, Last month) sit over **From** and **To** boxes. A **chip fetches at once** (it is itself the deliberate press); a date typed by hand lights no chip and waits for **Get data**, as every other page does. `GET /report` and `/report/export` take `date_from`/`date_to`, and `month` still works; a period over `MAX_DAYS` (400), a To before the From, or neither is a 400.
  - **Client, Model and Team narrow the figures, not just the list** (the user's choice: "Show only that client's money"). Picking PWC makes revenue, trips and hours PWC's alone and **Uber and Rapido fall to zero** unless they are picked too (they are clients here, being MIS company names). **Model** is the cab's make in the **vehicle master** by the trip's Cab No (the user: "Master just have two Tigor and Citeron" -- live it is TIGOR-EV 70 and CITREON -EC3 20; **BYD and MGZS are hired on a client's ask**, and a hired trip is left out of this report, so a plate the master does not hold reads "No cab of ours"). **Team** is the driver's department in Truein, the same word the Day report uses.
  - **One request, then the browser.** Each row carries `splits`, one `[client, model, revenue, trips, hours]` a pair, and `team`; the chips recompute from those, so **no chip costs a fetch** (checked: the request count does not move). On live data the splits are about two a row and cost ~15% on top of the report. The server has the same rule (`_narrowed`) for the **Excel**, which is sent narrowed the same way, and the report tells the page which columns go with a platform (`narrow_keys`) so the two cannot drift. `choices` lists what there is to pick, counted over the whole period, so a chip does not vanish once it is on; a pick the next period has nothing of is dropped (`drDropGone`).
  - **Client, Model and Team are drop-downs, All or several ticked** (the user, 29 Dec 2026: "These filter should be drop
    down filter with option ALL as well as multi select. same for day report"): `pgMulti` of `pg.js`, the MIS client box's
    own, which gained `label(name)` and `hint(name)` (the money a client or a model, the drivers a team, at the right of
    each tick); `.pg-picks` / `.pg-pick` in `app.css`, two a row on a phone. The Day report's Client, Team and Shift are the
    same (`dyChips`); a press on a client's row still ticks it (`dyToggle`). The chip rows are gone.
  - **The file is named for what is in it**: a whole month keeps `Driver_Revenue_Nov-26.xlsx`, any other period is `Driver_Revenue_2026-11-02_2026-11-03.xlsx`, and the About sheet names the chips that were on.
  - **`.pg-acts` wraps now**: two date boxes, Get data, the "i" and the menu did not fit a 440px phone and ran off the left. It wraps only when it must, so no other page moved. All of it is read from the MIS: Uber and Rapido from their rows, and the user's rules for the rest (3 Dec 2026): **Corporate Revenue** = the day's Trip Fare of the other trips, **No. of Trips** = those trips, **Corporate Hour** = pick-up to drop; **Bench, Bench Hour, OT and Truein Hours stay empty**, as in the workbook. Total Hours = Rapido Hours + Uber Hours Online + Corporate Hour; EPH = Total Revenue / Total Hours. Hired cabs are left out and the page says how many. The Corporate figures are our own working from the MIS, not copied from the workbook, and have not been checked against it.
- **Day report** (its own MIS page, built 18 Dec 2026). The user: Sanjay, who closes the trips, sends a sheet each morning for the day before (corporate trips, drivers present, drivers who ran, average trips a driver; revenue by stream with its share; trips and average kms a client; and a line a driver with his trips, revenue, hours, Truein hours and earnings an hour), and "we need a dashboard screen which gives a very detailed last day insights, should have interactive filters". Code: `app/services/eee_taxi_day_report.py`, `GET /api/eee-taxi/mis/day` and `/day/export` in `app/api/eee_taxi_mis.py`, `app/static/eee_day.js` (prefix `dy`, pane `#pane-eee-day`, tab `eee-day`, address `#eee-day`), tests in `tests/test_eee_taxi_day_report.py`.
  - **One request, then everything is worked out in the browser** (the egress rule of 17 Dec 2026): `day` sends the day's trips and drivers once on **Get data**, and the chips (client, team, shift), the search and the column filters recompute the cards, the client table, the hour bars and the driver table without asking again. It opens on **yesterday**; chips for Yesterday, Today so far and Day before; a day in the future is refused.
  - **Seven cards**: Corporate trips (closed and open), Revenue (corporate, Uber and Rapido with their share), Drivers present with the number who ran, Trips a driver, Average fare, Average kms, Earnings an hour. Then **Revenue by client** (trips, revenue, average a trip, average kms, share, hours; a click on a row filters to that client), **Pick-ups by hour** (a bar an hour, the busiest marked) and the **Drivers** table with the shared Excel-like filter on every column.
  - **Attendance comes from Truein's timesheet summary for the one day** (`fetch_timesheet_summary(day, day)`: present days and worked hours). It is read once a request and **never fails the page**: without the keys, or when Truein is slow, the report still goes out with `attendance.available` false and the reason on screen, and the driver lines read "Truein not read". A driver present with no trip is listed too; a driver who ran with no punch is noted.
  - **Team** is the driver's Truein department as the daily report names it (ETS, ADHOC, TATA, Rental, Part Time; a hired cab's trip is team Hired), **Shift** is Day or Night from his Truein shift. **Earnings an hour** is the day's revenue over his Truein hours, or over the hours of his corporate trips when he has no punch (the table says which).
  - **Download Excel** gives three sheets, Summary, Drivers and Trips. The **Drivers sheet is the team's own Daily Driver Revenue sheet, column for column** (the user, 18 Dec 2026, who sent it beside ours: "it doesnt have uber hour, rapido hour just has corp hour, also ... formula for eph and the color formatting required in excel"): Driver, Truein ID, Mobile, Team, Shift, Present, Corp trips, Corp revenue, Corp hours, **Uber, Uber hours, Rapido, Rapido hours** (the platforms' hours online, from the MIS row's Driver Hours), **Total working hours**, Truein hours, Total revenue, **EPH**. EPH is written as **their formula**, `=IF(O{row}>2,P{row}/(O{row}-2),"")` — the day's revenue over the Truein hours **less the two-hour break**, as `=M11/(L11-2)` on their sheet — so it stays live when an hour is corrected in the file; and it carries their colours as **conditional formatting**: 250 and over green, 200 to 249 yellow, under 200 red (`EPH_GOOD`, `EPH_FAIR`, `_colour_eph`). **The page's own Earnings an hour is revenue over the Truein hours with no break taken off** (`dyEphTone` colours it on the same thresholds); the -2 is the sheet's rule and is in the Excel alone — the user has not said the page should take it off too. The page is one of **Reports** since 24 Dec 2026 and open to every office account (until then it needed See on MIS Trips).
  - **The page is on the `pg-*` standard** (the user, 18 Dec 2026: "make the dashboard visually better and this day report keep this specific to excel make dashboard for all purpose"): title with the day's one-line state (`#dySub`), the Day box and **Get data** as the primary action, an **i** for the explanation and a **...** menu holding Refresh and Download Excel; then the day chips, the cards, the filters and the body. The Excel is the team's sheet; the page is ours to grow.
  - **Tata Play (fix) and Tata Play (Ad-hoc)** (the user, 24 Dec 2026: "in client wise day report add tata play (fix) against the 10 lakh monthly revenue we will show 1000000 / no of days in that month as daily revenue and no if trips as 48 the other tata play from mis will show as Tata Play (Ad-hoc)"). The fixed contract of `eee_taxi_contracts.py` (`trips_a_day=48`, `day_label`, `daily(day)`, `day_lines(day)`) rides on the report as `contracts`, one line a day a contract from its first month: **Basic over the days of that month** (32,258.06 in December, 35,714.29 in February) and **48 trips**, no kms, no hours, no driver. On the page it is a row of **Revenue by client** marked "fixed monthly contract" (`dyFixLines`, `dyFixRevenue`; a chip of its own among the clients), in the **Total line, the share, the Revenue card and the title line**; it is **not** in Corporate trips, Trips a driver, Average fare, Average kms or Earnings an hour (no trip of the MIS stands behind it, as the MIS dashboard already keeps it out of its trip count and rates). **A team or shift chip hides it** (it belongs to no driver). The Excel's Summary carries it the same way (`_totals`). **The MIS's "TATA Play" trips read "Tata Play (Ad-hoc)" on this page alone** (`CLIENT_LABELS`, `client_label` on each trip's `company`): the MIS itself, its chips and the invoice side keep "TATA Play". Tests in `tests/test_eee_taxi_day_report.py`. **My readings, not confirmed:** the fix is kept out of the per-driver figures and the earnings an hour; the trips are 48 every day, Sundays included; a client chip on the fix alone lists no driver.
  - **My readings, not confirmed:** "Sea Hawk" and the other names on his sheet are the MIS client names, so the report lists whatever clients the day has rather than his fixed list; revenue is Trip Fare before GST, MCD, parking and toll, as the MIS cards count it; a rental driver's trips are in the day's figures (only cash pending leaves him out); the day's hours of a corporate trip are pick-up to drop (`_trip_hours`, over 7 days counts 0).
- **MIS dashboard cards** (no page draws them since 24 Dec 2026: the Business dashboard took their place; the rules of what counts still hold) (the user, 3 Dec 2026): the top row adds up, for the year and month chosen: **Total trips** (Corp + Uber + Rapido, the two by their No of Trips), **Corp revenue** (the Trip Fare of the corporate trips, with their count below), **Uber** and **Rapido** (earnings and trips), **Total revenue** (the three together). The four cards after it are corporate only (kms, fare per km, average fare, and "Corp billing" = fare with GST, MCD, parking and toll). No of Trips is **not a required field** (the user, 3 Dec 2026): Rapido rows from the workbook have none, they add nothing to Total trips, and the cards do not point it out. Hired cabs are in the dashboard's Corp figures (it counts every corporate MIS trip) but not in the Driver Revenue report. In the summary table a Uber or Rapido line counts its rides, not its rows. Code: `eee_taxi_mis_query.dashboard`, `misDashCards` in `app/static/eee_mis.js`.
- **The dashboard's cards, tidied (22 Dec 2026).** The user, on the Corp revenue card: "too much
  explanation in corp revenue card, dont mix tata-play on same card need separate card for tata play
  also dont who 100000 at once better use number of days in month on that separate card. remove
  unnncesary details from cards, card heading are very light color should be little darker and font
  should be bolder". So: **Tata Play ETS has a card of its own** and Corp revenue is the trips alone;
  **the month in progress is counted by its days** (`months_counted` returns a float -- 22 December is
  22/31 of the month, so December's revenue no longer jumps by ten lakh on the 1st), and the card's line
  says "22 of 31 days" with "Rs 10,00,000 a month" under it; every card's note is cut to a few words;
  and the heading is `font-weight:750` in `--text` instead of 600 in `--muted`.
  **The two rows are flex rows now, not a 20-column grid**: the top row grew a card, and a flex row
  shares its width between whatever it holds with no column arithmetic. Two things bit on the way:
  **`grid-template-columns: repeat(var(--n), ...)` is not valid CSS** (the count must be a literal, so
  the whole declaration was dropped), and a `@media(max-width:1500px)` block written for the old grid
  carried `order:` rules that **put Total revenue second** however the page emitted the cards. Both are
  gone; the rows wrap by `flex-basis` at every width.
- **Tata Play ETS, a fixed monthly contract** (the user, 3 Dec 2026, from a handwritten note): Basic 10,00,000 a month from January 2026, + GST 1,80,000 + toll and parking 24,000 = 12,04,000 billed; TDS 20,480, so 11,83,520 received. It is separate from the Tata Play trips in the MIS. The user left the choice of figure to me: **revenue is the Basic** (GST, toll and parking and TDS are not revenue). "For now add it automatically, later we will do": it is not an MIS row yet; `app/services/eee_taxi_contracts.py` keeps the figures and the dashboard adds them for every month from the first to the one in progress (counted in full, my reading) into Corp revenue, Total revenue and Corp billing, and says so on the cards. It is not in the trip count, the per-km and per-trip rates, the MIS list, the Driver Revenue report or anyone's salary. When the amount changes, the contract needs the new figure and its first month.
- **Salary reads the same rows:** `fare_by_driver` adds a driver's Uber and Rapido days to the corporate Trip Fare. The user confirmed on 3 Dec 2026 that this holds for both the 65,000 of the senior incentive and the 35% paid to Tata Play and Part Time drivers (35% of Corp + Uber + Rapido).
- Two drivers can have the same phone in the workbook on one day (13 such Uber days in 2026): rows with two different Driver IDs are never one driver (`same_driver`).
- **The corporate trips come from the team's "Corp Trips Mis" workbook** (`scripts/sync_mis_month`, a month tab saved as CSV; `scripts/import_mis_sheet --pipeline` for its Pipeline tab). The user (17 Dec 2026): "except uber rapido rest all should be same as in excel + pipeline", so the sheet is the record and its cells win, Dispatcher Name included (`--dispatcher-from-sheet`), on a trip typed in the app as well. Since 17 Dec 2026 the sync reads each sheet row through the masters first: a mistyped Driver ID (EEED/VK/UDH604, EEED/VK/606, #N/A) becomes the master's and a known driver gets the master's name and mobile; on a trip already in the MIS the sheet's driver or cab replaces the app's only when the masters know it (HR55BB1313 is a typo of HR55BA1313 and stays the app's). The workbook is `.xlsx` with the 1st to 12th day and month turned round (`_trip_date` picks the reading in the tab's month); the scratchpad converter writes dates d/m/Y, times HH:MM. **December 2026 loaded on live 17 Dec 2026** from "Corp Trips Mis  2026.xlsx" (tabs Dec-2026 and "Papiline"): 1,762 trips added, 200 updated (145 closed from the sheet), 30 pipeline bookings 17 to 28 Dec (2 rows with no date refused); 25 trips the dispatchers typed in the app on 8 to 16 Dec are not in the sheet and were left (the user to say whether they go). Tests: `tests/test_sync_mis_month.py`.
- January to 2 December 2026 Uber and Rapido were first loaded from the workbook into the old table `eee_taxi_platform_earnings`, then moved into the MIS with `python -m scripts.move_earnings_to_mis [--write]` (9,117 rows; the old table was dropped by revision 0015 on 30 Dec 2026, and `move_earnings_to_mis` went with it). `python -m scripts.load_revenue_workbook <workbook.xlsx> [--write]` now loads straight into the MIS. In the workbook the 1st to 12th of each month have day and month turned round; the loader puts them right from the sheet's own month. Both can be run again: they update, never remove. **December 2026 loaded on live 17 Dec 2026** from the day's workbook (tab "Dec-26", 1 to 15 Dec; the user: "make sure the driver wise revenue report is exactly matched with the MIS for uber and rapido"): 257 days added, 7 changed (their platform phone only), 74 the same; the sheet's "Rama Shankar" of 11 Dec with no code was placed on EEED/TP/0304 by hand (the sheet's other days name him with it). For 1 to 15 Dec the MIS equals the sheet on Uber to the paisa (2,82,234) and on Rapido except Ramashankar Pandey's five days of 5 to 9 Dec typed in the app and not in the sheet (11,763; left, the user did not say to remove them). The MIS also holds 14 zero-earning Uber rows from the uploaded files of 7 to 9 Dec (drivers online with no ride; the sheet leaves them out) and 16 Dec rows the team entered the same day. The Driver Revenue report reads the MIS, so it equals it by construction (checked driver by driver). The sheet's December tab has a new **Rapido Trips Taken** column; the loader reads it as Rapido's rides (fixed the same day: it had been read as Uber's).

**New trip form and Capgemini fares (the user, 8 Dec 2026; built 8 Dec 2026).** Code: `BOOKING_KEYS`, `booking_gaps`, `DEAD_RUN_*` in `app/services/eee_taxi_mis.py`, `_check_booking` in `app/api/eee_taxi_mis.py`, `app/services/capgemini_rates.py`, `MIS_BOOKING` in `app/static/eee_mis.js` (the fare through `quote`, the card at `/rate-cards/capgemini`, since Q-9), the master in `app/static/eee_capgemini.js`; tests in `tests/test_eee_taxi_mis_booking.py` (other MIS tests build a full booking with `_booked` in `tests/test_eee_taxi_mis.py`).

- **Opening a trip from the New trip form needs every booking field** (the user): Date, Company Name, DS no/Route No, Dispatcher Name, Guest Name, Cab and driver from, Driver Name, Driver ID (Truein), Driver Cont No, Cab No, Pickup Address, Pickup Zone, Pick up Time, Drop Location, Drop Zone (marked * on the form). The same for every corporate client, **hired cabs included**. Uber and Rapido keep their own short form. **The MMT and MongoDB uploaders and Copy to date are not held to it.** The server checks it on every trip created by hand, and on the edits of trips created by hand from 8 Dec 2026 00:00 IST (`BOOKING_RULE_FROM`), so an older trip can still be closed as it is (my choice: the close form sends the booking unchanged). **My readings:** a hired driver has no Truein ID, so a hired trip is not asked for Driver ID (its name, contact and cab are asked); the server does not guess a driver from the name alone (as before), the form fills ID and mobile when a name is picked from the list; a hired driver's contact is typed.
- **Dispatcher Name is whoever creates the trip and cannot be typed** (the user, 10 Dec 2026: "Dispatcher name should be auto filled the user who creating the trip ... it should be uneditable"): the New trip form and Book again show the signed-in user's full name (Users page; else his e-mail) in a read-only field. The server sets it on `create` whatever is sent (full name, else e-mail) and keeps a trip's dispatcher on an edit (`update`). Every active account was given a full name on 10 Dec 2026 (Deepak Kaushik's, deepakkaushik8919@gmail.com, at his word). An MMT or MongoDB upload asks the name in its own check box (Q-10).
- **Cab No is like XX12XX1234** (the user, 10 Dec 2026: "even if cab is Hired there should be data validation in Cab number"): two letters, two digits, one or two letters, four digits (`CAB_NO` in `app/api/eee_taxi_mis.py`, `MIS_CAB_NO` in `eee_mis.js`), own fleet and hired, on every hand-made trip (`_check_booking`); written in capitals without spaces. All 90 cabs of the vehicle master fit; of 70 hired numbers typed before, 8 did not ("3245", "HR55AM9641INNOVA", "T0526DL92700", "HR5AV8836", "DL1ZC5740" and the like). **Not confirmed:** an old Delhi plate with a one-digit RTO (DL1ZC5740) is refused; uploads (MMT, MongoDB, Uber) are not checked.
- **A chosen driver is locked; Driver Cont No is 10 digits** (the user, 10 Dec 2026: "once driver selected ID and name should be uneditable"): when the trip's driver is one of the master (own fleet), Driver Name, Driver ID and Driver Cont No are read-only, filled from the master (the server already replaces them with the master's on save, `MasterIndex.fill`); the x beside the name clears the three to choose another (`misDriverLock`). A hired driver is typed. Driver Cont No keeps digits only as typed (a pasted +91 or leading 0 is dropped) and must be 10 digits: the form says so and the server refuses another length on a hand-made trip (`_check_booking`).
- **A pipeline booking may wait for its cab and driver** (the dispatchers, through the user, 9 Dec 2026: for a later day they do not know which cab or driver will be free). **Add to pipeline** saves a new trip without Driver Name, Driver ID, Driver Cont No and Cab No (`CREW_KEYS`, `MIS_CREW` on the page); every other booking field is still needed, and plain Save still needs all of them (its message points to Add to pipeline when only the cab and driver are missing). While it is in the pipeline the trip is saved again without them, shows **To assign** in the driver and cab cells, and is **not counted under Needs fixing** for lacking them (`crew_issues(awaiting_crew=...)`, `awaiting` on `Crew`); a cab or driver it does name is still checked against the masters. **My readings, not confirmed:** the cab and driver must be in before the duty is closed ("Before closing the duty fill in ...") and before the trip is taken out of the pipeline (`_check_leaving_pipeline`: "... Assign the cab and driver first, or delete the trip if the booking is cancelled"), so the pipeline is not a way round the booking rule; a cancelled booking is deleted; the leniency does not look at the trip's date. Tests: the pipeline tests at the end of `tests/test_eee_taxi_mis_booking.py`.
- **Hub Out is in the closing part** of the form and is not carried by Book again or Copy to date.
- **Closing needs** Trip Fare, Drop Time and Total kms, and, for trips dated **from 8 Dec 2026** (`CLOSING_RULES_FROM`), **Trip End Date** too and **Dead Run Kms for Decathlon** (the user; the date is my choice, so older closed trips, 24 sheet rows without an end date and 38 Decathlon trips without dead run, do not reopen). Marked * on the form. The status rule is in `MisTrip.closing_keys` and in SQL in `eee_taxi_mis_query._closed`: change both together. **Close duty saves whatever is filled in and the trip stays Open** until every closing field is in (the user, 10 Dec 2026, reversing the rule of 8 Dec that refused to save: drop time and kms typed before the fare is known were lost on Cancel); a pipeline trip saved still Open need not have its cab and driver yet. **A closed duty cannot be emptied back to Open** (form and server, 422). **A drop before the pick-up is refused** (the user, 10 Dec 2026; my reading of "Drop time should be earlier than pickup"): with a Trip End Date, a drop dated and timed before the pick-up is a 422 (`drop_before_pickup`, `misDropBeforePickup`); with no end date a drop before the pick-up time is still the next day. The Close duty header names **Pickup:** and **Drop:** with their zones. **Package shows the package fare on every PWC, EY and Dalmia rental** in the form (a Dalmia trip booked before Model Name was kept takes its own cab's type from the master, `misDalmiaModel`). The Close duty pop-up has no Delete or Book again, and the Edit pop-up no Delete (the user: delete only from the list).
- **Driver Hours** (the user, 8 Dec 2026): worked out from Trip Duration, the minutes rounded up to the hour plus one (35 min is 2, as the MMT upload; `hours_for_duration`), by the form and by the server when it is empty; a typed figure is kept. **Needed to close for all** trips dated from 8 Dec 2026, Uber and Rapido included (their hours online or login time).
- **PWC and EY fares from their rate cards** (the user, 8 Dec 2026: "use the same code that is correct and proven, don't disturb that"): a PWC or EY trip has a **Trip Type**, P2P or Rental (`trip_type`, not a sheet column). On a Rental the user **does not choose the package**: the rate card starts from the smallest package and the invoice code's own upgrade rule picks the one the hours and km reach (71 km is EY 8/80), shown in a locked Package drop-down. **Package holds that package's fare** (1800), as the old Excel MIS did for the invoice uploader, and a P2P trip keeps no rental package fare in Package (the invoice code would read it as a rental). `app/services/eee_taxi_mis_fares.py` hands the trip to the invoice code unchanged: PWC Rental `calculate_rental_fare`, PWC P2P `RateCard.card_fare` (route fare by the zones), EY both `calculate_ey_fare`; Total kms is used as the billing kms, Trip Duration as the duration. The form asks `POST /api/eee-taxi/mis/quote` as you type and fills Trip Fare, Km/Extra, Time Extra and Night Charge ; a typed fare is kept. The server fills the fare when such a trip comes with none. Edit the code of the invoices, not this, to change a rule.
- **Driver Name is a list with photos** (the user, 10 Dec 2026): the native `<datalist id="misDriverNames">` is gone (it cannot show pictures); `misDriverPick` in `app/static/eee_mis.js` draws the driver master from `_mis.lookups.drivers` with each driver's photo (`eee_faces.js`), in the old order and labels (clocked in today first, Deactive left out, "NAME (TRUEIN ID) - In"), so `misFillDriver` still fills Driver ID and mobile. **A driver box holds his name alone** (the user, 17 Dec 2026: "when i select driver name it shows name and id in bracket which isnt good to show two values in a single cell ... it is okay to show name, pic, id in the dropdown list for selection but u enter name in name only and id and driver contact etc should be as calculated field rather than actual field ... i am talking about everywhere we selecting driver"). The picker writes the **name** into the box and keeps the driver's Truein ID on it (`data-driver-id`, `driverPickSet`); `driverPicked` reads him back by that id, then by a name only one driver has, then by an id or the older "NAME (TRUEIN ID)" text, so entries saved before still read. Under the box it writes **his Truein ID and mobile** (`driverPickMeta`, `.drv-meta`), worked out from the master and never typed, so all three show without being one cell. `label(d)` is now only what the typing searches. Every page uses it: Driver Debit Credit, Maintenance Debit, Uniform & Kit (issues and the driver's kit), Cash Collection, Challans, the Khata book and the Users page; the **MIS passes `meta: false`** because it has Driver ID and Driver Cont No as read-only fields of its own, filled from the driver picked (`misFillDriver`). The forms' lookups carry the driver's `mobile` as well as his `photo`. **Since 15 Dec 2026 the list itself is the shared `app/static/eee_driver_pick.js`** (the user: "use the same code block everywhere we need to select a driver", after the Debit Credit datalist would not work on a phone): `driverPick(input, { drivers, label, show?, enabled?, face? })` wires a `.drv-pick` box, `driverPicked(input)` finds the driver the box holds, `driverPickSync(input)` shows his face in the box. It is used by the trip form, **Driver Debit Credit and Maintenance Debit** (`#dcDriver`), **Cash Collection** (`#cxDriver`), **Uniform & Kit** (`#akDriver`, the driver's kit `#akKitDriver`) and **Challans** (`#chDriver`); each box keeps its page's own text ("NAME (TRUEIN ID)"), so the pages find the driver as before. **The list offers Active drivers only** (the user, 15 Dec 2026; `activeOnly`), except the driver's kit lookup, which is for a leaving driver; an old entry's Deactive driver still reads in the box when it is edited. Those forms' lookups carry `photo` (the hiring photo's id) and the photo route is open to See on their pages too (`_RULES`). A new form that picks a driver: the `.drv-pick` markup, one `driverPick` call, and `photo` in its lookups. Tests: `tests/test_driver_pick.py`. Type to search (every word must be in the label; 80 shown at most), arrow keys and Enter, mouse or tap; Escape closes the list and not the form; a field already holding a driver opens on the whole list. The photos in the list are 56px (the user, 10 Dec 2026: 28px was too small to recognise a driver). Once the driver is known his face shows inside the field (`misDriverFace`, from `misRecalc`). A hired cab's driver is typed freely: no list, no face.
- **A Deactive driver is marked on the MIS** (the user, 17 Dec 2026: "when a user selects a name and driver is deactive highlight it ... user shouldnt have option to change the status as status is taken from truein"): `driver_deactive` on every listed trip (`trip_response`, the driver found as `MasterIndex.find_driver` finds him, hired cabs never), **his name in red, bold and a little bigger** on the Desk and Full sheet (`misDriverNameCell`, `.mis-deactive`; the user, same day, on a first version with a red "Deactive" pill: "just show the name in red and bold just a little bigger font. rest everything remains same", and it stops nothing), and in the form the Driver Name box's text the same with the reason under it (`misDeactiveMark`, `MIS_DEACTIVE_NOTE`, `.drv-pick.deactive`, `.field-hint.alert`): the status is Truein's, so HR activates him there or another driver is chosen. The master syncs from Truein, so a driver marked one hour can be Active the next (Abdhesh Singh was Deactive in the morning of 17 Dec 2026 and Active by the afternoon). (Since 18 Dec 2026 the `?v=` of every script tag is a hash of the file, set when `/` is served, so no version is bumped by hand.) Closed trips are marked too; Needs fixing still flags open trips only (`driver_issue`). The Driver Name list still offers Active drivers only, so a Deactive driver gets there on an older or sheet-loaded trip or by a typed ID (my reading). Test: `test_a_trip_whose_driver_is_deactive_in_the_master_is_marked_open_or_closed`.
- **Excel-like filter and sort on every MIS column, Department, several clients** (the user, 10 Dec 2026): each heading of the trip list (Desk and Full sheet) has the filter button of `eee_hr_filter.js` (table `mis`, `MIS_DESK_COLS` / `MIS_SHEET_COLS`, `misColumnValues`). The list comes a page at a time, so **the server filters and sorts**: `filters` (JSON, a column with its ticked values, `(Blank)` for empty), `sort` and `sort_dir` on `GET /api/eee-taxi/mis` (and `/summary`), and `GET /api/eee-taxi/mis/values?column=` lists a column's values with counts for the tab, dates, client, search and the other columns' filters (`Columns`, `column_values` in `eee_taxi_mis_query.py`, at most 2,000 values). The tab counts and the Fare and Revenue cards follow the filters. Besides the sheet columns: `status`, `fare` (Total Trip Fare else Trip Fare), `check` (OK, Needs fixing, Hired) and **`department`, the driver's Truein department from the driver master by Driver ID** (a desk column of its own; hired and unknown drivers are blank). **My readings:** the Pickup and Drop location columns filter by their zone; Download Excel does not follow the column filters, except the clients (next). **The Client box picks several clients at once** (the user, 17 Dec 2026: "give multi select option for clients filter in MIS page"; it replaced the single select with "Choose several…"): a button (`#misCompanyBtn`, "All clients", the one client, or "3 clients") opening a list of ticks (`#misCompanyPop`, `misClientMenu*`, `misClientTick`, `misClientsSet`, CSS `.mis-multi*`). The ticks **are** the Company column's filter (`_mis.filters.company_name`, a Set), so the column's own filter button, Clear filters and the summary table's click share one choice; a tick reaches the server after `MIS_CLIENT_DELAY`. `misOneClient` is the one client ticked (the New trip form's client, the download's name) or "". `GET /mis/export` takes `filters` and keeps the clients ticked in `company_name` (the file is named `MIS_Several_...`); the other column filters are still not applied to the download. **The Fare and Revenue cards show a breakup** (the user, same day: "the part timers and daily rental revenue wont be part of our direct revenue so better show breakup, fare, daily rental, part time if any"): `_fare_split` in `eee_taxi_mis_query.py` sums, by the driver's department in the master (`Columns.expr("department")`, "daily rental" / "part time", `FARE_SPLITS`), `rental_fare`, `rental_total`, `rental_trips`, `part_time_*` on the list's `summary`; since 24 Dec 2026 they are cards of their own (`misSumCards`, see Q-10). Tests: `test_fare_breakup_names_daily_rental_and_part_time_drivers`, `test_export_follows_several_clients_ticked_in_the_client_box`.
- **Row click selects, Edit button** (the user, 8 Dec 2026): clicking a trip in the list only ticks it; **Edit** beside Copy to date and Delete opens the one trip ticked. Close duty still opens from its own button on the row.
- **One status on the row, in the pinned column on the far right** (the user, 18 Dec 2026: "i cant see status of closed Trip, I see Close Duty but for closed Trips i see no status", then "i need only one status field that should be the far right, no need to keep at begining"). The desk has 17 columns and the table scrolls sideways, so a Status column among them was never on screen; only the action column is pinned (`td.mis-act`, `position:sticky right:0`), which is why **Close duty** always showed and the status never did. The status now lives **in that pinned column**: the chip (green **Closed**, amber **Open** with what it still needs) and under it the one button the trip takes next, Close duty or Remove from pipeline (`misStatus`, `misActCell` in `app/static/eee_mis.js`; the column is `MIS_STATUS_COL`, kept **out** of `MIS_DESK_COLS`, which are the ones that scroll, and its header carries the Excel-like filter like any other). It is capped at 164px and the words of what is missing are shortened ("end date", "hours"), with the full list in the cell's tooltip. The **Full sheet** keeps Status as its first column. A new desk column is one more entry in `MIS_DESK_COLS` and one more cell in `misDeskRow`; the empty-list `colspan` counts itself from the array. Checked with Playwright at 1400px against a throwaway SQLite database, scrolled left and fully right.
- **A correction that lands on another trip's time: refused, then Save anyway** (the user, 18 Dec 2026: a dispatcher had picked PM for AM and the fix would not save, and the refusal read as if it meant the trip being edited). `find_duplicate` counts the same client, route, date **and pick-up time** as one trip entered twice, so correcting the time can land on a row that is already there. Two changes: the message now **names the other trip** — its time, guest, driver and cab — so it is plainly a different row (`DUPLICATE` and `_already_entered` in `app/api/eee_taxi_mis.py`); and on an **edit** the form offers **Save anyway** (`MIS_DUPLICATE`, `misAskAnyway` in `app/static/eee_mis.js`, keyed off the message and a 409), which sends `PUT /mis/{id}?allow_duplicate=true`. **A new booking is still refused outright**: only an edit offers the way round, because there the person has both trips in front of them. Cancel leaves the form open with the reason on it. `api()` in `index.html` now puts the HTTP status on the error it throws, and `rcModal` takes an `onCancel`. Test: `test_correcting_a_pickup_time_onto_another_trips_time_is_refused_then_allowed`.
- **The pipeline buttons are only for trips still to come** (the user, 18 Dec 2026: "what is this save to pipeline doing here in edit if i am editing yesterdays open trip"). `misPipelineButton` in `app/static/eee_mis.js`: a trip dated **before today** is offered no "Add to pipeline" / "Save & add to pipeline"; a trip already in the pipeline keeps "Save & remove from pipeline" whatever its date, so an old one can always be taken out. Closing, and a closed trip not in the pipeline, show none, as before. The server's `POST /mis/pipeline` is unchanged and would still take a past date: this is the page's rule.
- **Deleting a trip: open by the Edit right, closed by the Delete tick** (the user, 18 Dec 2026: "Dispatchers should have direct control to delete an open trip, but couldnt delete a closed trips, for closed trip only admin can delete or someone who has the permission"). `POST /mis/delete` asks for **Edit** on MIS Trips (`_RULES` in `app/services/eee_rights.py`), and the endpoint itself refuses the request when any of the trips chosen is **Closed** and the user has no **Delete** on the page (an admin has every right): "N of the trips chosen are closed...", and nothing is deleted. On the page the Delete button is greyed with that reason while a closed trip is ticked and the user has no Delete tick (`misClosedPicked`, `misUpdateSelection` in `app/static/eee_mis.js`); a dispatcher (See, Add, Edit) cancels open bookings himself. Test: `test_a_dispatcher_deletes_an_open_trip_but_not_a_closed_one`. **My reading, not confirmed:** a trip in the pipeline is Open, so it is the dispatcher's to delete.
- **Capgemini rate master** (Masters, Capgemini rates; row 4 of `eee_taxi_rate_card`, the masters password): Pickup or Drop Zone in the flat zones (Noida, Ghaziabad) = **1200, whatever the kms**; else Total kms up to 25 = **850**, up to 60 = **900** (so 25.5 is 900); above the last slab the fare is typed by hand. The zones, fares, slabs and guard fare are editable. A **Guard route** tick box (`guard_route`, not a sheet column, Capgemini only) adds **350**. The form fills Trip Fare from the master and refills it while it has not been typed over; the server fills it when a Capgemini trip comes with no fare. Greater Noida is not a flat zone unless ticked (the user named Noida and Ghaziabad). **Not done, awaiting the user:** ticking Guard route on old rows whose Remarks say "Guard route" (my suggestion).
- **Dalmia rate card** (the user, 10 Dec 2026, from Dalmia Bharat's sheet; Masters, **Dalmia rates**; row 5 of `eee_taxi_rate_card`, the masters password). Code: `app/services/dalmia_rates.py`, `_dalmia` / `with_cab_model` / `cab_models` in `app/services/eee_taxi_mis_fares.py`, `/rate-cards/dalmia` in `app/api/rate_cards.py`, `misDalmiaControls` in `app/static/eee_mis.js`, the master in `app/static/eee_dalmia.js` (prefix `dl`: `dm` is the Driver master); tests in `tests/test_eee_taxi_mis_dalmia.py`. Dalmia has a **Trip Type** like PWC and EY (`RATE_CLIENTS`, `MIS_RATE_CLIENTS`), and the fare comes through `/quote` as theirs does.
  - **Nothing on this card is a fixed list in code** (the user, 18 Dec 2026: "what the hell why you didnt give timing as variable ... we are creating a system everything should be dynamic so that we dont need to change code each time"). Rebuilt that day: the **vehicle types**, the **rental packages**, the **airport locations** and the **night window** are all rows and boxes on the master, added and removed there with the masters password; the tuples in `dalmia_rates.py` are only what a brand new card starts from. A cab of the vehicle master is priced by the **Makes** keywords on its vehicle row ("TIGOR" matches TIGOR-EV), so a new model is a row, not the old hard-coded `vehicle_type` rules. Each **package carries its own "moves up at" minutes and kms** (PWC's 391 / 61 as the first row's start), which is what lets a third package exist at all; Dalmia no longer borrows PWC's two-package engine (`DalmiaRates.package_reached`, `_dalmia` prices it directly — PWC's and EY's own code is untouched). The locations **are** the Pickup and Drop Zone list of a Dalmia trip, so adding one offers it on the form at once. The MIS router hands the card's lists to the trip validators on every request (`set_lists`, as it does Decathlon's stores), because they have no database session. **A card saved in the old shape is read into the new one** (`_upgraded`: the two packages, their hours and kms, and the fares that sat on the vehicle rows), so nothing typed before is lost and nothing had to be written to the live card. Tests: `test_a_new_vehicle_package_location_and_night_window_need_no_code`, `test_a_card_saved_in_the_old_shape_is_read_into_the_new_one`. Checked on the page with Playwright: a package and a location added and saved, then priced on a trip.
  - **Rental**: the trip starts on the smallest package and moves up while it passes a package's own **moves up at** minutes or kms (the first row starts at PWC's 391 minutes / 61 km, so the old 4/40 to 8/80 switch is unchanged). **Night charge 200** (the user, 18 Dec 2026: "rental trip Dalmia - 11 PM to 5 AM pickup or drop anyone lying in this range will be charged 200 extra for night charge update the master"): added once when the **Pick up Time or the Drop Time** falls in the window — the two ends, not the run between them, which is how Decathlon's works (`DalmiaRates.at_night`, applied in `_dalmia`). The amount **and the hours** are on the master (Night charge, Night from, Night to); the start counts and the end does not; 0 turns it off. Dalmia's sheet itself has no night rate: this is the user's rule. **An airport transfer takes none**, whatever the hour. **Extra time is by the minute** at the hour rate / 60 (the user, 10 Dec 2026, Dalmia only: 1 h 10 min on a Tigor is 150 + 10 x 2.50 = 175), not PWC's rounding to whole hours; the 4/40 to 8/80 switch is still PWC's. Package holds the package fare, as for PWC; the Package list shows the trip's vehicle's packages only (Tigor and Citroen are both 900 for 4/40). BYD 1400/2700, 20/km, 260/hr; MGZS 1290/2150, 17.9, 180; Tigor 900/1600, 15, 150; Citroen 900/1700, 14.5, 150.
  - **P2P = airport transfer**: one end's zone is Airport; the fare is the card's for the trip's **Dalmia location** and vehicle. A P2P with no Airport end, or one the card has no fare for, is typed by hand.
  - **Dalmia location** (`dalmia_location`, not a sheet column, Dalmia only): the sheet's 10 (Gurgaon, Noida, Greater Noida, Ghaziabad, Faridabad, North, East, South, West, Central Delhi), a box of its own on Dalmia trips. Filled from the other end's zone when that names one (`airport_location`), by the form and the server, and can be changed.
  - **The Pickup Zone and Drop Zone list is Dalmia's own places** (the user, 17 Dec 2026: Dalmia's airport card prices five parts of Delhi "but the drop down dont even let me pick that location then what is the use of having a drop down list and having masters ... drop down should always reference the masters like we did for drivers"): the Airport and the locations on its card. Since 25 Dec 2026 every client whose card prices by the zone has its own (**A trip's zones are the ones its client's rate master names**, after Q-13). Picking **South Delhi** as the drop zone fills the Dalmia location and the card's fare by itself. **My readings, not confirmed:** a Dalmia trip's Pickup/Drop Zone column holds "South Delhi" where it used to hold "Delhi"; plain "Delhi", "Gr Gurgaon" and "Bahadurgarh" are not on Dalmia's card, so a trip with one is given a hint and nothing is blocked; older Dalmia trips keep the zone they have until someone edits them. Tests: `test_the_zone_list_of_a_client_is_its_rate_card_places`, `test_a_delhi_part_as_the_zone_names_the_location_and_prices_the_trip`.
  - **Model Name** (`vehicle_model`, not a sheet column, Dalmia only): BYD, MGZS, Tigor, Citroen, Non EV. An **own cab's is its make in the vehicle master** (TIGOR-EV is Tigor, CITREON -EC3 Citroen; `vehicle_type`), set by the server whatever is sent and locked on the form. A **hired cab's is chosen and is needed to open a hired Dalmia trip** (`booking_gaps`; a pipeline booking waiting for its cab and driver waits for it too). **Non EV** has no rates: its fare is typed.
  - **Outstation** (extra km, night allowance: BYD 20/260, MGZS 17.9/250, Tigor 15/200, Citroen 14.5/200) is kept on the card for later; **an outstation fare is typed by hand** (the user's decision). The vehicle types and locations are fixed; their figures are edited.
- **Decathlon rate card** (the user, 10 Dec 2026, from Decathlon's rate list; Masters, **Decathlon rates**; row 6 of `eee_taxi_rate_card`, the masters password). Code: `app/services/decathlon_rates.py`, `_decathlon` / `with_cab_model` / `cab_models(db, client)` in `app/services/eee_taxi_mis_fares.py`, `/rate-cards/decathlon` in `app/api/rate_cards.py`, `misChoices` / `misModelLists` / `misCabModel` / `misHubControls` in `app/static/eee_mis.js`, the master in `app/static/eee_decathlon.js` (prefix `dt`: `dc` is Debit Credit); tests in `tests/test_eee_taxi_mis_decathlon.py`. Every figure is by **Sedan or SUV**, the trip's **Model Name** (`vehicle_model`, as for Dalmia): **every own cab is a Sedan, whatever its make** (`own_cab_class`; the user, 10 Dec 2026: "SUVs are hired we dont have any SUV, tigor and citeron arent SUV they are sedan"), set by the server and locked; a hired cab's is chosen and needed to open a hired Decathlon trip (`MODEL_CLIENTS`). **Trip Type** for Decathlon is one of its three duties (`TRIP_TYPES_BY_CLIENT`; P2P is refused for Decathlon, Km to Km for the others):
  - **Km to Km**: the fare of the slab the Total kms fall in (up to 10 / 15 / 25 / 35 / 45 / 55 km: Sedan 300 / 375 / 600 / 700 / 850 / 900, SUV 450 / 550 / 750 / 850 / 1000 / 1200; 10.5 km is the next slab); **beyond 55 km the last slab plus the extra km rate a km** (the team billed 62 km as 900 + 7 x 15; my reading, as other trips over 55 km were billed differently).
  - **Airport Transfer**: by the airport row that names or **also covers** the zone of the end that is not the Airport (rows and what they cover are the master's since 25 Dec 2026; these are what it starts with): Gurgaon and Gr Gurgaon are Gurgaon (900 / 1200), Noida, Greater Noida and Ghaziabad are Noida (1400 / 1250, the SUV below the Sedan as on the list), Faridabad (900 / 1300), Delhi (900 / 1500). Ghaziabad as Noida is from the past trips (billed 1400); Greater Noida and Gr Gurgaon are my reading. Bahadurgarh or both ends at the Airport: typed by hand.
  - **Rental**: 4/40, 6/60, 8/80, 10/100, 12/120 (Sedan 900 / 1300 / 1750 / 2250 / 2750, SUV 1450 / 2000 / 2600 / 3200 / 3900), extra km 15 / 20, extra hour 165 / 250. **The package is picked by the Total kms** (the user, 10 Dec 2026, replacing an hour-old "pick it by hand": "if km 60 or 60+ untill 80 then 6:60, untill 60 4:40 and from 80km untill 120 8;80 package will be auto picked"): under 60 km 4/40, 60 to 79 km 6/60, 80 to 99 km 8/80, 100 to 119 km 10/100, 120 km and over 12/120 with extra km beyond (the user, same day: "same below 120 is 100 and abover 120 is 120 package with extra km charges"; `AUTO_BANDS`, `auto_package_kms`; `misDecathlonAuto` on the form); the hours do not move it. **My readings:** the Package list stays open, a package picked by hand stays (and the server bills a package it is sent); a saved package that is not the kms' own counts as picked by hand. Billed on it with its extra km and extra hours, **each hour begun counting in full** (my reading; it fitted the past rentals better than by the minute).
  - **Night charge** 200 / 300 on all three when the trip runs into **11 pm to 5 am**; a trip that ends at 11 pm sharp is not charged (as the team billed: 2,121 of 2,171 past trips agree).
  - **Package** holds the slab's, the airport's or the rental package's fare on every Decathlon trip, as the team's sheet did (`_rate_card_fare` sets it whenever the quote names one).
  - **Outstation** (250 km a day, per km 15 / 22, night 250 / 300, outstation charge 250 / 300) is kept on the card for later; **an outstation fare is typed by hand**, as for Dalmia.
  - Of the past Decathlon trips of June to December 2026, 1,974 of 2,170 come out at the fare billed; most of the rest are 0 km rows, "hub to hub" on short trips, or extras typed by hand.
- **A trip's documents are filed at close, and the GPS map draws itself** (the user, 22 Dec 2026: "sanjay in
  billing invoice generation documents attaching map to EY & PWC Rental. Now when user closes a trip he should
  get option to attach the docuemnts isnt compulasory but user should have option at close and map where
  required will be auto picked based on trip start and end time"; asked, he chose **a real map with the route
  drawn on it**, **drawn at trip close and saved as the GPS document**, and **the same five categories the
  invoice expects**). Code: `app/services/eee_taxi_trip_map.py` (the window, the trail, the drawing),
  `app/services/eee_taxi_trip_docs.py` (which trips, the store), `GET|POST /mis/{id}/documents` and
  `POST /mis/{id}/gps-map` in `app/api/eee_taxi_mis.py`, `misDocsSection` / `misDocsLoad` / `misDocsRows` /
  `misDocsSend` in `eee_mis.js`, `.mis-doc*` in `index.html`; tests `tests/test_eee_taxi_trip_map.py`.
  - **Nothing about invoicing changed.** The store is the one the invoice run already reads
    (`eee_taxi_documents`: an entry a client profile and DS no/Route No, a file a category, `is_saved` for the
    run to take it); the close form only fills it from the trip instead of from the Documents tab. A file filed
    at close leaves the entry **saved**, so the invoice attaches it with nobody opening Documents (my reading).
  - **Who gets the section:** EY and PWC trips only (`PROFILES`), on **Close duty and on Edit**, never on New.
    The rows are DS, Parking, Toll / MCD, GPS map and, for EY alone, Email screenshot; each says *none yet*,
    *N on file* or the file just picked, with **Attach** / **Replace**; the GPS row reads *automatic* when the
    map will be drawn. **Nothing is required** -- the trip saves first, then the picked files go up one by one,
    then the map is asked for; a file or a map that fails is named in the message and the save stands.
  - **Which trips get a map:** EY every trip, PWC its rentals (`map_wanted`, the rule `missing_documents` has
    always gone by). On live that is about **135 trips a month** (measured 22 Dec 2026: EY ~130, PWC rentals
    ~5), **130 of 135 on cabs of the master**, so a tracker exists.
  - **The map:** one Intellicar history call for pick-up to drop (India's times to UTC, 4 minutes either
    side, a drop before the pick-up rolls to the next day, a window over 18 hours is taken as mistyped and asks
    nothing), the trail thinned to 900 points, drawn over **OpenStreetMap's own tiles** (fetched six at a time
    with the named user agent their policy asks for; a tile that does not come leaves a grey square and the
    route still reads) at the closest zoom that fits 1100 x 760, never narrower than 640 so the caption fits,
    the route in blue with a white casing, green start, red end, and a caption naming the client, route, date,
    cab, driver, times and the sheet's km, with the OSM credit the licence requires. A PNG of 150 to 400 KB,
    0.5 s with real tiles. **Why no tile key and no cache:** five maps a day is sixty tiles, well inside fair
    use; the day it is hundreds, `TILE_URL` is the one line to change.
  - **Why a request of its own and not inside the close:** a slow or silent tracker must never fail a
    dispatcher's save, and Vercel's function has a budget. `PUT /mis/{id}` closes as before; the page then
    posts the files and asks for the map, and says what happened. A map already on the route is not drawn
    again unless `force` is sent; a redrawn map **replaces** the old (the old row is flushed off first, because
    the same window gives the same bytes and entry + category + sha256 is unique).
  - **Rights** (`_RULES`): reading what is filed is **See** on MIS Trips; filing a document and drawing the map
    are **Edit** on MIS Trips, not a Documents right -- the dispatcher at close has the slip in his hand and
    usually nothing on the Documents tab (my reading).
  - **Two faults found in the browser, both fixed before the push:** `offer()` judged the pick-up to drop
    window on the trip **as stored**, so every open EY trip read "no window" on its own close form -- the
    drop time is what the close form is for, so the window is judged only when the map is drawn, after the
    save; and the hook that reads what is filed had landed in another function, because the edit's anchor
    (`const fare = form.querySelector(...)`) occurs twice in `eee_mis.js` -- the lesson for the next edit
    there is to anchor inside `misOpenForm` by its name.
  - Checked with Playwright at 1400px and 390px against a throwaway database with Intellicar faked
    in-process: the EY close form shows five rows with GPS automatic, a DS picked and the duty closed files the
    DS and draws the map in one save, Edit then reads *1 on file* on both, the PWC rental offers four, Capgemini
    none, the Documents store holds the entry **ready** with a PNG map, no sideways scroll on the phone.
  - **The section, rebuilt the next morning** (the user, 23 Dec 2026, after the first closes: "it isnt accepting
    both attach, copy / paste, remove, etc also the preview after attchment isnt available, gps should be attached
    automaticaly with preview option"): a row a category lists **what is on file** (a click opens it in a viewer of
    its own -- a picture as a picture, a PDF in a frame, fetched with the login from `GET /mis/{id}/documents/{file}`
    -- and an **x removes it**, `DELETE`, by the Edit right) and **what is picked and not yet sent** (a thumbnail,
    an x unpicks), **several files a category**, **Attach**, **Paste** (the clipboard, Chrome and Edge) and
    **Ctrl+V** anywhere on the form into the outlined row (a click on a row makes it the one), and the **GPS row
    drawn by itself**, opening from the row and from a **View map** button on the saved message, with **Redraw**
    for corrected times (`force`). `misDocsRows`, `misDocsPick`, `misDocsPasteEvent`, `misDocsPasteButton`,
    `misDocOpen`, `misDocRemove`, `misDocRedraw`, `misDocsMessageButton` in `eee_mis.js`; `.mis-doc-*` and
    `.mis-docview*` in `index.html`.
  - **An entry made at close carries the trip's date** (the user, the same morning: DEL-GUR-5126-S7NB "no result
    in document but visible in document history why?"). The Documents tab's list filters by **document date** and
    the History tab by status; an entry filed from the close form had no date at all, so any date in those boxes
    hid it however it was searched for. `entry_for` now sets the trip's date on a new entry and on an old one
    that has none. Found on the same trip: its cab's tracker had **no trail** for 17 Dec, so no map could be
    drawn and Sanjay attached a screenshot by hand -- which is the right fallback, and the row now says so.
  - **A broken picture is a 400, never a 500**: Pillow raises `SyntaxError` on a PNG with a bad checksum, which
    neither upload path caught (both now catch everything Pillow throws).
  - **The third morning: paste only in the row's box, the map before the save, the km from the tracker, and
    the Documents column** (the user, 23 Dec 2026, with a screenshot of an Excel cell that had landed in
    Parking: "make sure copy paste works only when the user clicks in the box meant for the copy paste that
    document ... odometer should only accept digits"; "i cant see gps even when i save but there should be
    preview as well before i save why would i save without check ... option to remove and attach another";
    "cant we pick odometer start and end ... make sure this api km arent the final user can edit as well";
    then "improve the paste box make bigger and show a very small paste preview ... if a doc is required
    like toll is there in MIS but no toll doc so it will show the count in column ... 5/4 also show count of
    doc incomplete trip next to pipeline" and "odometer isnt working for few vehicles ... skip for those
    vehicle which has not working gps"). Built by one session and finished by the next after the first
    died mid-check (its last step, ruff and the suite, had passed).
    **Paste.** Excel puts a picture of the copied cell on the clipboard beside the number, and the form-wide
    paste listener took any picture anywhere. It is gone: **each row has its own paste box** (`.mis-doc-pastebox`,
    224px, a dashed input that keeps no text) and only a paste *in that box* lands on that row
    (`misDocsPasteInto`); the Paste button that read the clipboard is gone with it. **Every number box takes
    digits and one point, typed or pasted** (`data-num`, `misNumericBox`; Driver Hours also `4:30`), so the
    cell paste gives the odometer its number. A picked file shows a 48px thumbnail.
    **The map before the save.** **Preview the map** on the GPS row draws it for the times as typed
    (`POST /mis/{id}/gps-map/preview`, a PNG back, filed nowhere); it shows as a dashed chip with Open and an
    x; the x sets the tracker's map aside (`_docNoAuto`) so one can be attached or pasted instead; a changed
    drop time marks the preview stale. On save the **previewed PNG itself is filed** (`POST .../gps-map/keep`),
    so the tracker is asked once; with no preview the map is drawn at save **on any save once pick-up and
    drop are in, closed or not**, unless a map of the dispatcher's own stands (`misDocsSend`). Redraw stays.
    **The km.** `tracker_km` in `eee_taxi_trip_docs.py` (`POST /mis/{id}/tracker-km`) asks `getdistancetravelled`
    for the bare pick-up to drop window (`window(trip, pad=False)`) and offers distance and the two odometers;
    the form fills the empty boxes **when the drop time is typed** and all three on **Fill from the tracker**
    (`misTrackerFill`, the `tracker` field kind), each marked `data-auto="tracker"` until typed over; **nothing
    is written by the server**. Measured 23 Dec 2026 on three trips: one cab's tracker odometer equals the
    dash, one is 40,000 km off, one reports 0 km; so the odometers are offered only when both come back and
    end >= start, and the km alone otherwise. **A cab whose tracker fell silent before the pick-up is not
    asked** (`EeeTaxiVehicleState.seen_at` before the window's start gives a note, never a figure); a hired
    cab, a platform day and a new trip show no button (`misRecalc`). The answer is always 200 with `filled`
    and a `note`.
    **The Documents column and the Docs to file tab.** `required_for` / `scan` / `to_file` in
    `eee_taxi_trip_docs.py` read the invoice's own rule off the MIS row (DS and map for EY and PWC rentals,
    e-mail screenshot for EY, parking when parking > 0, toll when toll or MCD > 0) against what is filed:
    five fields a row and one grouped count a client, never the JSON. Each listed trip carries `docs`
    (`need`, `have`, `missing`, `closed`); the column reads **2/3** green when complete and amber when short
    with what is missing in the tooltip (`misDocsCell`, plain, no filter arrow); the **Docs to file** tab
    (`view=docs`, `summary.docs_missing`) is the closed EY and PWC trips in the dates short of a document,
    counted beside Pipeline. A client outside the two profiles has an empty cell.
    Tests: the required rule, the column and tab, the preview, the kept map and the tracker's km in
    `tests/test_eee_taxi_trip_map.py`. Checked with Playwright at 1400px and 390px against a throwaway
    database with the tracker faked: a paste on the odometer box picks nothing, in the DS box one file with
    a thumbnail; `ab12.3.4km` becomes `12.34`; the drop time fills 158152, 158189 and 37 from the tracker;
    Preview draws 280 points, a changed time marks it stale, the save files it ("1 document filed. Map filed");
    the EY row reads 2/3 and Docs to file counts 1 and lists it; the PWC cab fills 21.9 km alone; no console
    error, no sideways scroll.
    **My readings, not confirmed:** an open trip is never in Docs to file (its documents do not exist yet by
    nature); the preview costs one of the cab's 24 daily history calls, the same as the save's draw; Total kms
    is end minus start when both odometers come, else the distance; a preview older than the typed times is
    not filed (the save draws afresh).
  - **My readings, not confirmed:** the section shows on Edit as well as Close so a forgotten slip can be added
    later; the map is drawn for
    the trip's own times as typed, so a mistyped drop time gives a wrong map until the trip is corrected and
    the map redrawn by hand (`force`); Dalmia, Decathlon and the rest carry no documents until the invoice
    side says otherwise.
- **Hub In and Hub Out** (the user, 10 Dec 2026): a **PWC or Decathlon Rental** has Hub In **"20km hub to hub"**, set by the server and locked on the form (`HUB_TO_HUB`); **a PWC trip has no Hub Out** (hidden and blanked; my reading: every PWC trip, not its rentals only, as no PWC trip ever had one); a **Decathlon** trip's Hub Out offers **the stores kept in its rate card** (`DecathlonRates.stores`, seeded with the seven of the past trips: Vasant Kunj, Huda City Center, Mall Of India, Select City, Dwarka City, Decathlon Greater Noida, Decathlon Warehouse) and takes a typed place; a store typed in another spelling is saved as the card spells it. They moved out of the code into the master on 17 Dec 2026 (the user: "if we have a master for something make sure the drop down for that should reference the master only"), edited on Masters, Decathlon rates, card **Stores (Hub Out)**, one a line, with the masters password; blanks and repeats are dropped (`tidy_stores`). The trip's own validator has no database session, so the MIS router hands it the saved list at the start of every request (`set_stores`), as it does the client list. The 414 old trips with Hub Out "Decathlon" alone name no store and are not on the list.

**Readings of mine the user has not confirmed:** hired cabs are left out of the report; a pick-up to drop of more than 7 days is taken as a mistyped date and counts no hours; the heading is spelled "Rapido" where the workbook has "Repido"; "Updated By" is whoever entered the Uber or Rapido row.

---

## User context & preferences

**Who they are:** Pallia Trans Logistics ops team. Not a software developer day-to-day, but capable of running commands and following step-by-step instructions. Uses Windows. Has a Claude account.

**Strong preferences (do not violate):**

- **Local-first, then VM.** User explicitly said: build and verify on their PC first, only then deploy to a GCP VM. Don't bundle deployment work (Docker, docker-compose, systemd, GCP) until they ask for it.
- **Python-first.** Most business logic in Python; UI stays lightweight (vanilla HTML + JS, no React/build step).
- **Step-by-step verification.** When something doesn't work, give one concrete next step and ask them to paste output. Don't dump a wall of options.
- **Cost-conscious about cloud services.** Default to free tiers and to what is already paid for, and say what a proposal would cost. Every byte read from Supabase or its storage is egress, which is why a list endpoint never pulls a file and why a page fetches nothing until Get data is pressed.

**Things they want next (in their words):**

1. **The quality upgrade, Q-1 to Q-18, is finished** (25 Dec 2026). What each step left for the user to confirm stands under its own "My readings".
2. **The second review's list, R-1 to R-8, waits for his word** (25 Dec 2026; its section follows the Q list), with four things that are his to decide.
3. **The driver app and the duty flow that replaces Autologix**, D-1 to D-9 (31 Dec 2026): the plan is `docs/driver-app-plan.md`, proposed and waiting for his word.
4. An **LLM agent that talks to the database** for natural-language questions. Not started; the idea predates the deletion of the LR bot and is the only piece of that plan still wanted.

---

## Gotchas & non-obvious decisions

The eleven gotchas that stood here were all the LR billing bot's (the Gujarat template's sheet-name
typo, the DO rows, the OCR plate fixes, the Gemini free-tier quotas, the dormant worker). They went
with it on 19 Dec 2026. What is left that is not obvious from the code:

1. **A changed model needs a schema revision** (Alembic, since 24 Dec 2026): `python -m scripts.new_revision
   "what changed"`, read the file it writes, commit it; the deploy runs it on live. `tests/test_migrations.py` fails
   without one. Older sections of this file that say "an ALTER TABLE check" describe how it was done before.
2. **`tests/conftest.py` blanks the Supabase and external keys** so the suite can never reach live.
   Keep it that way, and run with `-p no:randomly`.
3. **No background threads on Vercel**, and the disk is per-instance and temporary. That is why files
   live in Supabase Storage and uploads in the database, and why the browser drives long jobs a
   request at a time.
4. **`ExternalApiEvent.api_name` still holds `gemini`, `easyocr` and `ollama_llm`** on rows from before
   those engines were deleted. The API Dashboard groups by it; do not tidy the old values away.
5. **No page asks for an edit password** (31 Dec 2026); an `edit_password` an older page still sends is ignored like any unknown field.
6. **A rate lives in the `eee_taxi_rate_card` row, never in the code.** The figures in the six rate modules are a
   seed, written into the row once (`app/services/rate_cards.py`); changing them in the code changes nothing on a
   database that has started once. To change a rate, change it on the Masters page. (Until 24 Dec 2026 five of the
   six cards were priced from the code because their rows had never been saved.)
7. **A cab and a driver are rows** (`eee_taxi_vehicles`, `eee_taxi_drivers`, Q-18), read and written through
   `app/services/master_rows.py` alone. The `rows` list on the two master records is a copy nobody reads; do not
   read it, and do not write a master by assigning it.
8. **Postgres refuses a GROUP BY that SQLite takes, and a figure that fails is hidden** (found 26 Dec 2026).
   `query(..., field("trip_type"), ...).group_by(..., field("trip_type"))` builds the expression twice, each with
   parameters of its own; psycopg sends them as `$1` and `$12`, and Postgres answers that the column "must appear in
   the GROUP BY clause". On SQLite every test passed. On live the six rate cards' strip of figures had **never** shown,
   since 18 Dec 2026, and nothing said so: a figure that cannot be read is logged and its page drawn without it
   (`_safe` on the home and the vehicle master's Overview, `beside` on a master, `read` on a driver's and a cab's
   dashboard), so there is no 5xx and no message. It came out only because a page left open from before Q-15 still asked
   the old `/masters/summary`, which answers 500. **The rules:** a query names what it groups by once, a variable or a
   label by its name, and builds nothing inside `group_by(...)`
   (`test_no_query_groups_by_an_expression_it_builds_a_second_time`); and **a new figure of that hidden kind adds
   itself to `test_every_figure_a_page_is_drawn_without_is_read_on_postgres`** (`tests/test_postgres_migration.py`, a
   real Postgres), which reads them all and refuses one that is logged or marked as failed. To look at live itself,
   read only: the sweep of that morning called each of those functions in a `SET TRANSACTION READ ONLY` session with
   loguru's warnings caught; the home, the four period chips, the vehicle overview and both dashboards read clean.

9. **Tables dropped, 30 Dec 2026** (the user: "check if these 4 really not impact anything if yes then delete"):
   `eee_taxi_platform_earnings` (9,117 Uber/Rapido days to 2 Dec, all in the MIS since 3 Dec), `eee_taxi_expense_types`
   (empty, replaced by the Expense master), `invoices` and `lrs` (the LR bot's). Checked first: no code, script, page,
   view, function or foreign key used them but two foreign keys from `external_api_events`, whose 11 rows had both
   columns empty; revision **0015** drops those keys (the columns stay) and the four tables. A copy of the four as they
   stood is `data/backups/tables_dropped_2026-12-30.json`, on this PC only. **Still in the database and not needed:**
   about 830 MB of invoice and document bytes already copied to storage (`scripts.move_files_to_storage clear`), the
   user's to decide; and the masters' old `rows` copy (Q-18).

## How to verify any change

Minimum before declaring done:

1. `.\.venv\Scripts\python.exe -m ruff check app scripts tests` — passes.
2. `.\.venv\Scripts\python.exe -m scripts.run_tests` — the whole suite in 4 parts at once, about a minute, green
   (1,470 passed, 3 skipped on 31 Dec 2026; the 3 skips are the USB-token tests, which need `pkcs11`). When the PC is short of memory a part
   hangs or node dies: run the files in four quarters, one after another (3.5 minutes).
   `-m pytest -p no:randomly -q` runs the same tests one after another. A failure here is a real
   regression, not environment noise.
3. For anything on screen, open the page in Playwright at **1400px and 390px** against a throwaway
   SQLite database, with every external key blanked. A hash `goto` no longer activates a pane: open
   the page through `shellOpen` / the rail, as the shell does. **Press the page's own buttons**: a check that calls
   the function or the API behind a button does not see a button that does nothing.
**When the Postgres tests all fail in a second, or writes fail oddly, look at the disk first** (`df -h /c`). On 31 Dec 2026 C: was full, 11 GB
of it the folders the suite left in Temp; it removes its own now (`tests/conftest.py`, `pg_url`).

4. `tests/test_static_page_ids.py` and `tests/test_pg_standard.py` are the cheap guards for a new page:
   every element a script looks up must exist, and the page standard's rules must hold.

---

## Conventions

- **No emojis in code or commit messages** unless explicitly asked.
- **Commit and push after every code change** once tests pass (see "Hosting" above for the push command). In the `Desktop\pallia_webapp` checkout the deployed repo is the **`origin`** remote; there is no `pallia` remote here.
- **Conservative file changes** — prefer `Edit` over `Write` for existing files.
- **Don't add Docker / docker-compose / GCP artifacts** until the user asks. They are deliberately deferred per the "local-first" preference.
- **When proposing changes, default to one clear option** with the trade-off explained, not a multi-choice menu, unless the choice is genuinely meaningful.
- **Frontend stays vanilla HTML/CSS/JS** in a single `static/index.html`. No build tools, no bundlers.

---

## Useful commands reference

```powershell
# Run the app (reaches the LIVE database unless overridden -- see "Run it locally")
.\.venv\Scripts\python.exe run.py

# Lint and tests
.\.venv\Scripts\python.exe -m ruff check app scripts tests
.\.venv\Scripts\python.exe -m pytest -p no:randomly -q

# Reset the local throwaway state
Remove-Item data\scratch.db
```

---

## When in doubt

- Read this file first. If something here contradicts what you'd guess from the code, this file wins — it captures decisions that aren't visible in code alone.
- Ask the user one targeted question rather than guessing. They prefer step-by-step verification.
- Keep the app working end-to-end at every commit: the suite green, and the page you touched opened in a browser at both widths before you call it done.
