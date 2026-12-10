# Pallia Trans Billing Automation Bot

This file briefs Claude (in VSCode / Claude Code) on the state, decisions, and conventions of this project. Read it fully before making any change.

---

## What this project does

Python-first FastAPI app that automates billing-document data entry for **Pallia Trans Logistics Private Limited**. The flow:

1. User opens **Billing** tab → starts a new Invoice draft (auto-suggested suffix, today's date).
2. User uploads one or more **LR (Lorry Receipt / Goods Consignment Note)** images. Each LR is an image of a Mahindra Logistics consignment note.
3. Bot extracts structured fields from each LR (currently EasyOCR + regex — being upgraded to Ollama vision).
4. User confirms / edits fields per LR. **Each Delivery Order Number on the LR becomes its own row** in the final Excel, with its own Total Amount.
5. User clicks "Generate Excel + PDF". The bot fills a Mahindra-Gujarat Excel template and converts it to PDF via LibreOffice headless.
6. User downloads the PDF (or future: submits it to the Pallia TMS portal — that button is currently disabled).

The user's broader goal is also an **LLM agent that talks to the TMS database** for natural-language queries. That's a separate future track — the current project is a foundation for it.

---

## Current state (as of handoff)

**Working end-to-end:**
- Tabbed UI (Billing / Tracking / Accounts / Others) — only Billing is implemented; the other tabs are placeholders.
- New-invoice draft creation with auto-suggested suffix (looks at last `GENERATED` invoice, increments).
- LR image upload, runs OCR + regex extraction inline.
- User confirmation screen with editable fields and dynamic Delivery Order rows.
- Excel template fill (openpyxl) — verified against the real template, multi-row + multi-LR works.
- LibreOffice headless PDF conversion.
- Indian-format amount-in-words (num2words, en_IN locale) replaces the template's external `=[1]!SpellCurr(L41)` macro.
- Backup of all generated files under `data/uploads/invoices/<invoice_id>/`.

**Stubbed / disabled:**
- "Submit to TMS Portal" button — returns 501. The Playwright skeleton in `app/services/tms_automation.py` has TODO selectors waiting for a `playwright codegen` session on the real portal.
- Tracking / Accounts / Others tabs.

**Known weak spots:**
- **OCR + regex extraction is fragile.** EasyOCR mangles digits as letters (O/U/Q→0, I/L→1), reads "G.C.N." as "GChNo", drops leading digits ("7412304508" → "12304508"). Current regexes are tolerant but the user has explicitly said this approach is too brittle and wants vision-LLM extraction instead. See **"Next priority"** below.
- Handwritten POD delivery date is intentionally left blank for the user to type.
- "To" city (destination) is intentionally left blank — OCR doesn't preserve the To-label adjacency on this LR layout.

---

## Next priority (per user, not yet built)

**Replace the OCR+regex extractor with an Ollama vision-LLM call.** User chose **Ollama + Llama 3.2 Vision 11B** for fully offline, $0, local extraction.

Required work:
1. Add `app/services/ollama_extractor.py` — POST to `http://localhost:11434/api/generate` with `format: "json"`, base64-encoded image, and a prompt asking for the canonical field schema (see below).
2. In `app/api/billing.py::upload_lr`, call Ollama first. On `OllamaUnavailable` (connection refused / model not pulled), fall back to existing EasyOCR + regex path so the bot still functions if Ollama isn't running.
3. Add config knobs: `OLLAMA_BASE_URL` (default `http://localhost:11434`), `OLLAMA_MODEL` (default `llama3.2-vision`), `EXTRACTION_ENGINE` (`ollama` | `easyocr`, default `ollama`).
4. Add Ollama install instructions to README:
   - Install from https://ollama.com/download (Windows installer)
   - `ollama pull llama3.2-vision` (~6 GB download)
   - Service auto-runs at localhost:11434
5. The expected JSON schema from the model should match `LRConfirmedFields` in `app/schemas.py`:
   ```json
   {
     "vehicle_no": "NL01AK0496",
     "gcn_no": "112032145",
     "gcn_date": "07-Apr-2026",
     "from_city": "Rajkot",
     "destination": "Gabhana",
     "delivery_date": "15/04/2026",
     "qty": "9 Units",
     "do_rows": [
       {"delivery_order_no": "7412304508", "total_amount": ""},
       {"delivery_order_no": "7412304561", "total_amount": ""}
     ]
   }
   ```

After Ollama vision works, the longer-term direction is a **tool-using agent** (Claude Agent SDK or LangGraph) that orchestrates extract → validate → fill → convert → optionally portal-submit, with the LLM as the controller. User is open to this once Level 1 (vision extraction) is proven.

---

## Architecture

```
app/
├── main.py                       FastAPI app, lifespan, mounts /api/billing + static UI
├── config.py                     Pydantic-settings, reads .env
├── database.py                   SQLAlchemy engine, session, Base
├── models.py                     Invoice + LR ORM models (replaced old Job model)
├── schemas.py                    Pydantic request/response schemas
├── api/
│   ├── billing.py                Invoice + LR endpoints (the only live router)
│   ├── upload.py, jobs.py        Deprecated stubs, kept so legacy imports don't break
├── services/
│   ├── ocr.py                    EasyOCR wrapper (lazy-loaded)
│   ├── extraction.py             Regex extractor — OCR-tolerant, to be superseded by Ollama
│   ├── excel_filler.py           openpyxl fill of the Swaraj Gujarat template
│   ├── pdf_converter.py          LibreOffice headless subprocess
│   ├── amount_words.py           Indian-format Rupees-in-words (num2words en_IN)
│   ├── invoice_numbering.py      Suggest next invoice suffix
│   ├── queue.py                  Dormant; reserved for future TMS portal submission
│   ├── tms_automation.py         Playwright skeleton; selectors are TODO
├── workers/
│   └── job_worker.py             Dormant; future portal-submission worker
├── templates/
│   └── swaraj_invoice_gujarat.xlsx   Mahindra-Gujarat invoice template (the source of truth)
├── static/
│   └── index.html                Single-page tabbed UI
├── utils/logging_config.py       loguru setup
data/                             Runtime artifacts (SQLite DB, uploaded images, generated files) — gitignored
logs/                             Rotating logs — gitignored
tests/test_extraction.py         Regex tests; not pytest-compatible without deps; useful as reference
```

The async worker (`app/workers/job_worker.py`) and queue (`app/services/queue.py`) are intentionally dormant. They were built for the original async portal-submission flow and will come back when "Submit to TMS Portal" is enabled.

---

## Excel template — cell map (critical reference)

Template: `app/templates/swaraj_invoice_gujarat.xlsx`
Sheet name: **`Gujarat sawraj`** (note the typo in the original — do NOT correct it).

**Header cells the bot writes:**

| Cell  | Value                                                  |
|-------|--------------------------------------------------------|
| I14   | `Invoice No : PTLM-2627SWM-{suffix}`                   |
| I15   | `Invoice Date : DD/MM/YYYY`                            |

**Data rows (one per Delivery Order No., starting row 27, max row 38 — 12 rows max):**

| Col   | Header                  | Source                                                       |
|-------|-------------------------|--------------------------------------------------------------|
| B     | S.No.                   | Already in template, do not touch                            |
| C     | Invoice No.             | Delivery Order No. from LR                                   |
| D     | LR No.                  | G.C.N. No. from LR                                           |
| E     | LR Date                 | G.C.N. Date from LR                                          |
| F     | Vehicle No.             | Vehicle No. from LR                                          |
| G     | Place of Destination    | "To" city from LR's BA-code box                              |
| H     | Delivery Date           | Hand-written POD date — user types in                        |
| I     | Qty.                    | "9 Units" style — kept as text                               |
| J     | Rate Per Tractor        | **Literal text `"Fixed"`** (merged with K)                   |
| L     | Total Amount            | User input per DO row                                        |

**Template-driven cells (don't touch except L39):**

- `L39` = template ships with `=+L27`. We REPLACE this with `=SUM(L27:L{last_used_row})` when multi-row.
- `L40` = `=+L39*18%` (IGST)
- `L41` = `=+L39+L40` (Grand total)
- `B41` = template formula `=[1]!SpellCurr(L41)` references external macro that LibreOffice cannot resolve. We **overwrite** this cell with the Python-computed Indian-format amount-in-words.

**Merged ranges to be aware of** (openpyxl writes to top-left of merge): `J27:K27`, `J28:K28`, …, `J38:K38` for "Rate Per Tractor" rows; `B25:B26` and other header cells span rows 25–26.

---

## Data model

```
Invoice (id, suffix, invoice_date, status, excel_path, pdf_path, error_message, created_at, updated_at)
  └── LR (id, invoice_id, status, image_path, ocr_text, extracted_fields, confirmed_fields, ...)
        confirmed_fields shape:
          {
            "vehicle_no", "gcn_no", "gcn_date",
            "from_city", "destination",
            "delivery_date", "qty",
            "do_rows": [{"delivery_order_no", "total_amount"}, ...]
          }
```

`InvoiceStatus`: draft | generated | submitted | failed
`LRStatus`: uploaded | ocr_processing | awaiting_confirmation | confirmed | failed

Cascade-delete is on Invoice → LR. Deleting an Invoice removes all its LRs and their image files.

---

## Run it locally (Windows)

User's machine: Windows 11, Python 3.12.10 via `py -3.12`, project in `C:\Users\Admin\Documents\Claude\Projects\Biling Automation Bot`.

```powershell
cd "C:\Users\Admin\Documents\Claude\Projects\Biling Automation Bot"
# First-time setup:
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip setuptools wheel
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium
copy .env.example .env

# Every run:
.\.venv\Scripts\python.exe run.py
```

LibreOffice required for PDF generation: install from libreoffice.org. Bot auto-finds `C:\Program Files\LibreOffice\program\soffice.exe`.

To wipe state and start fresh: `Remove-Item data\app.db` (and optionally `Remove-Item -Recurse data\uploads`).

---

## Hosting: GitHub, Supabase, Vercel

All tokens live only in `.env` (gitignored). Some lines have spaces around `=` (e.g. `VERCEL_TOKEN = ...`), so always read a key with the `envget` helper below, never `grep '^KEY='`. **Never print, echo, commit or paste a token value**, and never write one into this file, git config, a URL saved in a remote, or a log. Read it from `.env` into a shell variable for the one command that needs it. Never `cat`/`sed`/`grep` lines of `.env` to the output: short values such as the DB password show up even when long ones are masked. List key names only: `grep -oE '^[A-Za-z_][A-Za-z0-9_]*\s*=' .env`. Pushing code is standing-approved (see **Push after every code change** below). Anything else that deploys or changes production data still needs the user to ask.

**Push after every code change (standing instruction from the user).** When a code change is done and its tests pass, commit it right away (conventional message, see Conventions) and push `main` to the `pallia` remote using the command below. Don't wait to be asked. A push to `pallia/main` **deploys to production on Vercel**. After pushing, check that the deployment for your commit reaches `READY` (command below) and tell the user if it fails. Don't push if tests that passed before your change now fail; fix them first. Never stage `.env`, `build/`, `data/` or `logs/`.

| Service  | Where                                                                 | `.env` keys                                                        |
|----------|-----------------------------------------------------------------------|--------------------------------------------------------------------|
| GitHub   | https://github.com/dpakkaushikdev/pallia (git remote `pallia`)         | `GITHUB_PALLIA_TOKEN`                                              |
| Supabase | https://supabase.com/dashboard/project/gwbaysnqswoiqhfqcial           | `SUPABASE_DB_URL`, `SUPABASE_URL`, `SUPABASE_KEY`, `SUPABASE_ANALYTICS_TABLE` |
| Vercel   | https://vercel.com/dpakkaushikdev, project `pallia-eee-billing` (`prj_OqoD2E43o0zOo9Vl9Q6BlK1PgWFG`), live at https://pallia-eee-billing.vercel.app | `VERCEL_TOKEN` |

**GitHub.** `pallia` is the repo the app is deployed from; `origin` (`dpakkaushik/freight-billing-automation`) is the original source repo. `gh` is not installed, so use `git` and the REST API. Push without storing the token anywhere (Git Bash):

```bash
envget() { grep -E "^$1\s*=" .env | head -1 | sed -E 's/^[^=]*=\s*//' | tr -d '\r" '; }
TOKEN=$(envget GITHUB_PALLIA_TOKEN)
AUTH=$(printf 'x-access-token:%s' "$TOKEN" | base64 -w0)
git -c credential.helper= -c "http.https://github.com/.extraheader=Authorization: Basic $AUTH" push pallia main
# REST API: curl -H "Authorization: Bearer $TOKEN" https://api.github.com/repos/dpakkaushikdev/pallia
```

**Supabase.** When `SUPABASE_DB_URL` is set it replaces `DATABASE_URL` (`app/config.py::sqlalchemy_database_url`). So `run.py` on this PC uses that Supabase database, not `data/app.db`. **Caution (5 Oct 2026):** the `.env` value points to project `gwbaysnqswoiqhfqcial`, but the live Vercel app uses a *different* database. It had 109+ invoices and newer batches, while this one has 76 and nothing after 2 Oct. Vercel's `SUPABASE_DB_URL` is a sensitive env var and can't be read back. Until the user copies the live value into `.env`, nothing you query or change locally reaches the live app. For read-only checks use the app's engine (`from app.database import engine`). There is no Alembic: new columns are added by the `ALTER TABLE` checks in `app/database.py`, which run at startup. Every new model column needs one there, or Postgres will be missing it. `tests/conftest.py` blanks the Supabase keys so tests never touch production. Keep it that way. `scripts/migrate_sqlite_to_supabase.py` copies an old SQLite DB into Supabase. Ask before writing or deleting production rows.

**Vercel.** The app runs there as a serverless FastAPI function. Two consequences: no background threads (the browser drives generation one invoice per request), and the disk is per-instance and temporary. That is why uploaded CSVs and rate snapshots are stored in the database, and invoice PDFs and uploaded documents in Supabase Storage (see **File storage** below). Runtime secrets (`SUPABASE_DB_URL`, `AUTH_JWT_SECRET`, ...) are set in the Vercel project settings, not read from this `.env`. The project is Git-linked to `dpakkaushikdev/pallia` with production branch `main`, so every push to `pallia/main` deploys. The Vercel CLI isn't installed; use the REST API (or `npx vercel ... --token "$VT"`):

```bash
VT=$(envget VERCEL_TOKEN)   # envget from the GitHub block above
# Latest deployments: state (BUILDING / READY / ERROR), commit sha, url
curl -s -H "Authorization: Bearer $VT" "https://api.vercel.com/v6/deployments?projectId=prj_OqoD2E43o0zOo9Vl9Q6BlK1PgWFG&limit=3"
```

**File storage.** EEE-Taxi invoice PDFs and Documents-tab uploads go to the private Supabase Storage bucket `billing-files` (`app/services/file_store.py`); the row keeps only a key (`pdf_key`, `signed_pdf_key`, `signed_invoice_key`, `storage_key`). Storage is on only when `SUPABASE_URL` and `SUPABASE_KEY` (service role) are set, on Vercel as well as in `.env`; without them, and in tests, the bytes stay in the row's `*_data` column. Always read and write these files through `app/services/eee_taxi_files.py`, which checks the key first and the column second. The `*_data` columns and the batch's CSV and snapshots are deferred so that lists and status checks never pull a file; don't touch them in list endpoints, because every byte read from the database or storage counts as Supabase egress. `python -m scripts.move_files_to_storage status|copy|clear` moves older rows; `clear` empties the database copies and can't be undone, so ask first.

---

## EEE-Taxi users: rights by page (built 9 Dec 2026)

The user (9 Dec 2026): each EEE-Taxi user is given, page by page, **See, Add, Edit, Delete**; Pallia users are not touched. Code: `app/services/eee_rights.py` (the page list, what each request needs, how rights are kept), `check_eee_right` in `app/services/auth.py` (added to every EEE-Taxi router in `app/main.py`), the grid on the Users page and `eeeCan` in `app/static/index.html`, tests in `tests/test_eee_rights.py`.

- **21 pages**: MIS (Trips, Driver Revenue), Billing (Invoices, Invoice History, Tally Export, Documents), Operations (Driver Debit Credit, Uniform & Kit, Cash Collection, Cash Pending, IN/OUT), Maintenance (Master, Challan, Maintenance Debit), HR (Salary, Attendance), Masters (Rate cards, Client entities, Cost centres, Vehicle master, Driver master). The page list is in `eee_rights.PAGES` and `EEE_PAGES` in `index.html`: change both together.
- **User types** (the user, 9 Dec 2026: "create sub groups and make user right based on the group ... this user table over rides that we can give more access to a specific user ... add another type driver ... create user masters"): a master of types an admin keeps from **User types** on the Users page (table `eee_taxi_user_groups`, `app/services/eee_user_groups.py`, `/api/auth/groups`, `ut*` and `rightsGrid` in `index.html`). A type has a name, a note and rights by page; it starts with Office staff (what the old EEE-Taxi tick gave), HR, Dispatcher, Maintenance, Director, Guard and **Driver** (no page yet: the drivers' own login is not built). Each EEE-Taxi user is of one type (`g:<type id>` in `permissions`) and has its rights; **ticks on the user add to the type and never take away** (my reading of "give more access"), kept as `r:` entries only for what goes beyond the type. Changing a type changes every user of it at once; a type with users cannot be deleted. In the user's pop-up the type's ticks are grey and locked. A user with no type has only their own ticks, as before. Admin is still the Role, not a type.
- **User Rights is a screen of its own** (the user, 9 Dec 2026, after the types were first a pop-up on the Users page: "i wanted a user based right separate module, where there are also masters example user type master ... when i add a user i will select the EEE and User Type and the user will inherit the rights from the user Type itself and the edit button then can allow additional rights"): sidebar **User Rights** (admins only, tab `user-rights`, `#pane-user-rights`, `urLoad`), with the **User type master** (add, Edit rights in a pop-up, delete) and **Users and their rights** (each user's type and what they have beyond it, with Edit). **Admin is shown as a user type** (fixed, first row; `UM_ADMIN_TYPE` in the user's pop-up): underneath it is still the Role, and `PATCH /api/auth/users/{id}` takes `role` (nobody takes Admin from their own account). **Add User** for EEE-Taxi asks only the business and the user type (required; the Role box is hidden); the grid of extra ticks is in **Edit** only.
- **Kept in `permissions`**, one entry a page: `r:mis.trips=sae` (s see, a add, e edit, d delete), plus `eee_taxi` and, when an HR page is seen, `eee_hr` (the routers' own checks). Add, Edit or Delete brings See with it.
- **A user with no `r:` entry keeps the old ticks**: `eee_taxi` = See, Add, Edit, Delete on every page but HR, without Delete where removing was admin only (Driver Debit Credit, Uniform & Kit, Cash Collection, Cash Pending, Maintenance Debit, Invoice History); `eee_hr` = See, Add, Edit on HR. So nobody gained or lost anything on the day. Admins have every right.
- **The server checks every request**, by address and method (GET see, POST add, PUT edit, DELETE delete, with the exceptions listed in `_RULES`); a Driver Debit Credit entry is checked on the page of its own section. The lists the forms need (drivers, vehicles, clients, cost centres, rate cards, MIS lookups) are open to any EEE-Taxi user. **A new EEE-Taxi endpoint needs a line in `_RULES`**: `test_every_eee_route_has_a_right` fails otherwise.
- **The Delete tick replaced "only an admin removes"** (the user): removing a Driver Debit Credit, Cash Collection, Uniform & Kit bill or issue, or an Invoice History invoice now needs Delete on its page. Still admin only: the debit credit master, the asset item master and opening count, reopening a salary, the rate card password reset.
- The sidebar shows only the pages a user may see; Delete buttons follow the Delete tick. Other Add and Edit buttons still show, and the server refuses them with "You do not have the right to ...".
- **IN/OUT** (the user, 9 Dec 2026): an empty Operations page (`#eee-operations/in-out`, `#ioPane`) for the guard's IN/OUT duty of AppSheet, to be built later. The guard's account (security@eeetaxi.com) has See and Add on it and nothing else.
- **Change my password**: the key button beside Sign out (`POST /api/auth/me/password`).
- **The user's choices for people (9 Dec 2026):** Deepak and Sanjay are admins; Jishnu and Vivaan are directors with See on every page and nothing else; Aman Kapoor and Manoj (driverhiring@) left and their accounts are switched off; Nitin is HR (hr@); dispatchers create and close trips (MIS Trips See, Add, Edit) and add on Operations (See, Add); AppSheet's Maintenance role gets the Maintenance pages (See, Add, Edit), Driver Hiring the Driver master (See, Add, Edit), AppSheet Admin See, Add, Edit everywhere.

## EEE-Taxi on a phone (built 9 Dec 2026)

The user (9 Dec 2026): the ops team is to work from the phone as in AppSheet (photos for Debit Credit and Cash Collection), in **AppSheet's layout**: a home screen of round icon tiles, entries listed newest first, search and filter at the top, a **+** at the bottom right, edit and delete on every entry, all by the user's rights. An APK is wanted. Plan agreed: **1. the phone view (built)**, **2. installable from Chrome** (manifest, icon, service worker: not built), **3. an APK that wraps the live site** (TWA; needs step 2 and Android build tools or PWABuilder: not built, not tried).

- **Code:** `app/static/eee_mobile.js` (prefix `m`) and `app/static/eee_mobile.css`. Everything is under `body.m-on`, set only on a screen up to 760px wide for a user with an EEE-Taxi page (`mStart` from `showApp`); a computer is untouched. `switchTab` ends with `mPageOpened()`, `logout` calls `mSignedOut()`, and `cxRender` / `dcRender` end with `mCards(kind, rows)`.
- **Home** (`mHome`, `M_TILES`): one tile a page, by group, shown only with **See** on the page (`eeeCan`); the pages rebuilt for the phone have a solid tile, the others open as on a computer. A new page needs a line in `M_TILES`. The bar has the menu (the sidebar as a drawer, with everything else and Sign out) or Back; the phone's Back button closes what is open, then goes home.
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

## EEE-Taxi HR: salary logic

The rules below are HR's (note of 25 Nov 2026) and the user's (2 Dec 2026). The sheet is on the HR page (sidebar: EEE-Taxi, HR, Salary). Code: `app/services/eee_taxi_salary.py`, `app/api/eee_taxi_hr.py`, `app/static/eee_hr.js`, tests in `tests/test_eee_taxi_salary.py`. Attendance is read live from Truein each time; nothing is stored. Change a rule only when the user says so, and update this section in the same commit.

**Built:**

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
- **Debit, Salary advance and Maintenance debit are three columns** (the user, 7 Dec 2026: "show salary advance and Maintenance debit as a separate column in salary sheet"), on the sheet, the summary cards and the Excel: **Debit** is the debits of Driver Debit Credit other than HR's advance (penalties and operation advances; the user had the two "of it" cards taken off the dashboard on 7 Dec 2026, and that split is in the Excel only). **Card order after Total, set by the user:** Debit, Credit, Challan debit, Maintenance debit, Salary advance (HR), Driver room charge, Net pay, Drivers to check, Missed punch-outs, **Salary advance (HR)** the entries under the Salary Advance line, **Maintenance debit** the entries of Maintenance, Maintenance Debit (`kind_of` in the entries service; `debit`, `salary_advance`, `maintenance_debit` on each row and in the totals). Since then a fourth, **Uniform and kit debit**, the entries of Operations, Uniform & Kit. **Arrear** is a column of its own too (the user, 7 Dec 2026: "add arrear for all in a new column named arrear"): the credits under the Arrear line of the master (`kind_of` gives "arrear"); Credit is the other credits, and Net pay adds both. **On the cards there is no Arrear card** (the user, 9 Dec 2026): the Credit card shows every credit, arrears included, with "of which Arrear" in small type below; the sheet and the Excel keep the two columns. HR's five November arrears (13,329) are in: Ajeet Kumar Yadav's 2,000 from AppSheet and four loaded from HR's payout sheet on 7 Dec 2026 (MD Aslam Ali 3,222, Priyakant Bhardwaj 4,444, Mohammad Muneerudeen 1,346, Reena Devi 2,317). Net pay = Total - Challan debit - Debit - Salary advance - Maintenance debit - Uniform and kit debit + Credit - Driver room charge. November 2026: Debit 28,350, Salary advance 19,000, Maintenance debit 0, Credit 2,000. The user asked for "Debit 30,850" (AppSheet's November debits) beside "Salary advance 19,000", but Abdhesh Singh's 2,500 salary advance is in both, so the Debit shows 28,350 (my decision, told to the user). HR's own payout sheet has the same split ("Pens" and "Advance"); for November 2026 its Pens 24,200 equals the app's penalties, and its Advance 26,650 equals the app's two advances 23,150 plus the 3,500 Recoverable of Nitish Singh, which is not on the salary sheet.
- **Attendance is read live from Truein**, so Pay for hours moves when HR corrects a punch there (7 Dec 2026: 14,54,994 became 14,55,764 because Daleep Singh's November went from 23 to 24 days). Only a submitted month stays fixed.
- **Submit salary** (the user, 4 Dec 2026): once a month is over and paid, HR submits it with the proof of payment (PDF or photo). The sheet is kept as it is in `eee_taxi_salary_months` (`app/services/eee_taxi_salary_months.py`); from then on that month's sheet is the kept one, and attendance changed in Truein afterwards does not move it. Submitting marks the month's challans debited. **Only an admin can reopen**, with a reason: the row stays as "reopened" and its challans go back to not debited.

**Not built yet (HR's rules, waiting on data):**

- **Recovery of Recoverable entries:** waits for Cash Collection and the khata book.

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
- **The form** has three parts: **From Truein** (read only: name, mobile, father, joining date, branch, department, DL number and expiry, emergency contact; changed in Truein), **Details kept here** (Aadhaar number, DL issue date, PAN, bank name, branch, account number, IFSC, account holder, emergency contact's Aadhaar; each checked when typed: Aadhaar 12 digits, PAN, IFSC, account 6 to 20 digits) and **Documents**.
- **Documents** (`DOCS` in the service, AppSheet's twelve): Driver photo, Aadhaar front and back, Driving licence front and back, PAN card, Police verification, Bank proof, Signed document, Medical proof, Permanent address proof, Additional documents (up to 10). **Seven are required** and count as missing: Driver photo, Aadhaar front, Driving licence front, PAN card, Police verification, Bank proof, Signed document (the seven AppSheet had filled for nearly every driver). One document a kind except Additional; Change replaces it. A photo or PDF up to 4 MB, shrunk in the browser and on the server, kept in `billing-files` under `driver-docs/` with a small picture (`store_proof(..., thumb=True)`). **Unlike Cash Collection's, neither the document nor its small picture is kept by the browser or the phone** (`no-store`, `mPictureUrl(..., false)`): they show an Aadhaar, a PAN or a bank proof, and a file opens one driver at a time. One document a kind is also a unique index in the database (`ux_eee_taxi_driver_docs_one_a_kind`), so Change removes the old row before adding the new. Opening, adding, changing and removing a document and saving the details each write a log line (kind, driver, who; never the numbers). The list sends no personal numbers and no files. **Aadhaar, PAN and account numbers are kept and shown in full to anyone with See on the page** (as AppSheet did); masking them for See-only users was suggested by the security check and is the user's to decide (not built).
- **Rights:** page `hr.hiring` (HR group; `eee_rights.PAGES`, `HR_PAGES`, `_RULES`, `EEE_PAGES` in `index.html`, a tile in `M_TILES`). The router also asks for `eee_hr`. The old HR tick gives See, Add and Edit; removing a document needs the Delete tick.
- **AppSheet's old data** is loaded with `python -m scripts.load_driver_hiring "<workbook.xlsx>" [--images "<folder>"] [--write]` (a check without `--write`; `--write` on this PC writes to the live database). A driver is found as the Cash Collection loader finds him (Truein ID, the same mobile under the same name, `KNOWN_DRIVERS`); of the sheet's 346 drivers 299 are in our master (100 of the 102 Active), and 42 (41 Deactive) are not in Truein and are left out. **Details:** a cell that does not look right (#N/A, an IFSC or Aadhaar of the wrong shape) is left empty and listed; a file HR has saved in the web app (`source` no longer "appsheet") is never overwritten. AppSheet has no account number, PAN number or bank name: HR types them. **Photos:** the workbook has only their names ("Driver Master_Images/5a6380e9.Driver Image.064516.jpg"); with `--images` each is found by file name anywhere under the downloaded folder, shrunk and put on its driver's document. A photo already loaded is known by its AppSheet name (`source_name`) and skipped, and a document the driver already has here is left alone, so it can be run again. **Loaded to live on 9 Dec 2026** from "Appsheet.xlsx" and "Driver Master_Images-20261209T122743Z-1-001": 2,400 photos for 293 drivers (146.8 MB), none missing or unreadable; the folder's other 244 files belong to the 42 drivers not in Truein. In AppSheet itself 8 drivers have one file under two documents (Signed document = PAN for 3, Police verification for 3, Bank proof for 2): loaded as AppSheet had them, for HR to replace.
- **The driver's photo outside HR** (the user, 10 Dec 2026): the photo of a driver's file (kind `photo`, an image) shows in a circle beside his name in **Masters, Driver master**, in the **trip form's Driver Name list** (see the MIS notes) and in the Driver Hiring list, with his initials when there is none. **The driver master holds no picture**: `/api/eee-taxi/drivers` (`photos`, by Truein ID) and `/api/eee-taxi/mis/lookups` (`photo` on each driver) carry only the photo document's id (`photo_ids` in the hiring service). The small picture comes from **`GET /api/eee-taxi/drivers/photos/{doc id}`**, which gives out a document of kind `photo` and nothing else (404 for Aadhaar, PAN, bank proof, ...), to anyone with See on MIS Trips, Driver master or Driver Hiring (its line in `_RULES`), so a dispatcher without HR sees the photo and not the file. It is sent `private, max-age=31536000, immutable`, as Change gives a document a new id. The page fetches a picture only when it comes near the screen, once a visit (`app/static/eee_faces.js`: `driverFace`, `facesWatch`; CSS `.drv-face`). The Driver Hiring file's own documents still come from the HR route, `no-store`.
- **My readings, not confirmed:** which seven documents are required; the typed details do not count as missing; a driver's file cannot be opened for someone not in the master; Deactive drivers' files stay as they are (nothing is removed when a driver leaves).

## EEE-Taxi Maintenance: Master, Challan, Maintenance Debit

The sidebar's **Challans** tab is **Maintenance** since 7 Dec 2026 (the user), a group like HR and Operations with three pages (`MAINT_PAGES`, `maintOpen` and `switchTab(tabId, maintPage)` in `app/static/index.html`; addresses `#eee-maintenance/master|challan|debit`, and the old `#eee-challans` opens Challan). No page was rebuilt: each shows a pane that already existed.

- **Master** is the vehicle master of the Masters page, shown alone (`#pane-eee-rates.maint-master` hides the other masters' buttons). It is still under Masters too.
- **Challan** is the challan register, unchanged.
- **Maintenance Debit** is the Driver Debit Credit page in its maintenance mode (`_dc.section = "maintenance"` in `app/static/eee_ops.js`; the API takes `?section=maintenance`). Same table, form, evidence, master pop-up and permissions.
- **Maintenance debits are not part of Driver Debit Credit** (the user, 7 Dec 2026). A line of the debit credit master is a maintenance line when `maintenance` is true: First Accident (1006), Second Accident (1002), Third Accident (1001), Maintenance (1020), and **Accident/Incident (1017), my reading** (the user named the first four, but all 39 accident debits ever entered are under Accident/Incident and none under the three numbered lines). Each page offers and lists only its own lines and entries, and the server refuses a line on the wrong page. A line added from the Maintenance debit master is a maintenance line; a line never changes sides.
- **Debit month, as for challans:** a maintenance debit (`section` = "maintenance" on the entry) is taken from the salary of its `debit_month`, not of the month it is dated in (`month_of`, `entries_by_driver`). The form offers the current month; with no debit month it is taken from no salary and costs no quality incentive yet. The debit month cannot be before November 2026 or a month whose salary is submitted. On the salary sheet it is still in the **Debit** column with the other debits (my reading: no column of its own), and submitting, Recoverable and reopening work as for any entry.
- **The old records were moved** by the column check in `app/database.py` (run once, when `section` is added): every Debit named First, Second or Third Accident, Accident/Incident or Maintenance got `section` = "maintenance" and its own month as the debit month, so nothing changed on any salary. On live: 39 Accident/Incident (55,774) and 3 Maintenance (6,200). The AppSheet loader does the same for new rows.

## EEE-Taxi Operations: Driver Debit Credit

Operations is a sidebar group like HR (EEE-Taxi, Operations, Driver Debit Credit; address `#eee-operations/debit-credit`), open to anyone with the `eee_taxi` permission. It takes over the ops team's AppSheet app one sheet at a time; the reference is the workbook "Appsheet (1).xlsx" (26 sheets). **Only Driver Debit Credit is built** (the user, 7 Dec 2026). A new Operations page is one more line in `OPS_PAGES` in `app/static/index.html`. Code: `app/services/eee_taxi_driver_entries.py`, `app/api/eee_taxi_driver_entries.py` (`/api/eee-taxi/driver-entries`), `app/static/eee_ops.js`, tests in `tests/test_eee_taxi_driver_entries.py`.

- **Uniform & Kit** (the user, 7 Dec 2026) is the second Operations page (`#eee-operations/uniform-kit`; `OPS_PAGES`, `OPS_SECTIONS` and `_opsPage` in `app/static/index.html`). Its **Debit** tab is what a driver is charged for the uniform and kit given to him, such as on leaving within six months (the user's rule; the app does not check the six months). It is the same page code and table as Driver Debit Credit and Maintenance Debit, as section `uniform`: one master line, Uniform & Kit (1025, Not Fixed, Quality incentive No), the items written in the remarks, a debit month as in Challans, and its own column "Uniform and kit debit" on the salary sheet. The page has since grown into the driver asset inventory (next bullet); I chose the name and the place (under Operations) and told the user. HR's list of 7 (12,400) was loaded on 7 Dec 2026 with debit month November 2026 (my reading: HR's November payout sheet has a Uniform Debit column), and Rohit Kumar (EEED/VK/UDH/0534, left) as Recoverable by hand.
- **Driver asset inventory: decided 9 Dec 2026, built 9 Dec 2026.** It takes over AppSheet's five sheets "Add Driver Asset Parent/Child" (purchase bills: Bill No., Vendor Name, Bill Copy, item lines with Quantity and Amount; 50 bills), "Issue Driver Asset Parent/Child" (issues: Driver, Vehicle, Remarks, item lines with Quantity and Cost; 784 issues, about 20 to 50 a month, mostly by munesh@) and "Driver Assets Inventory" (16 items: Shirt, Pants, Cleaning Cloth, Sanitizer, Tissue Box, Perfume, Umbrella, Fire Extinguisher, Torch, First Aid Kit, Micro Fibre Cloth, Winter Jacket, Staff uniform, Mobile Holder, two air fresheners). AppSheet's stock is wrong (Shirt -16, Pants -98, First Aid Kit -30: issued without the bill entered). The user's answers: **it lives on the Uniform & Kit page** (Operations), which grows into tabs Stock, Bills (stock in), Issue, Debit; **the opening balance is a physical count** per item (quantity and value) on a chosen date, not AppSheet's figures; **AppSheet's past issues and bills are loaded as history only** (each driver's past kit is visible; they do not change the opening stock); **issues go to drivers from the driver master only** (no staff), **no returns** (a driver who leaves within six months is debited for his dress and kit instead, under Uniform & Kit), and no write-off was asked for. Built as proposed and accepted in outline: an item master (name, category Uniform or Car kit, low-stock level); a bill needs its photo or PDF and adds to stock at an average cost; an issue cannot take more than the stock, is costed at the average cost and cannot be dated before the opening count; a Stock tab with quantity, value, low-stock flag, each item's movements and each driver's kit history; the Debit tab can list what a leaving driver was issued. From the opening count on, issuing is through the web app only. **Code:** `app/services/eee_taxi_assets.py`, `app/api/eee_taxi_assets.py` (`/api/eee-taxi/assets`), `app/static/eee_assets.js` (prefix `ak`; pane `#akPane`, tabs Stock, Bills (stock in), Issue, Debit; the Debit tab is the Uniform & Kit entries pane `#dcPane` with a Driver's kit lookup whose **Debit this kit** opens the debit form with the Uniform & Kit line, the kit's cost and its items in the remarks, to be checked and saved by hand), tests in `tests/test_eee_taxi_assets.py`. Tables `eee_taxi_asset_items` (seeded with AppSheet's 16 items and Item Codes in `source_code` the first time it is empty), `eee_taxi_asset_docs` (`kind` opening, bill or issue; `history` for AppSheet's; the bill copy as `proof_key` in `billing-files` under `asset-bills/`, or `proof_data`) and `eee_taxi_asset_lines` (quantity and the line's amount). Stock = opening + bills - issues, not history; an issue line is costed at the average cost when saved and kept so, and the last units out take the value left. **Nothing can be billed or issued until an admin enters the opening count**; it cannot be dated after the first bill or issue, nor lower an item below what was issued since. Removing (admin) a bill is refused when the stock or its value would go below 0. A quantity needs its value (opening) or amount (bill), so no issue is costed at 0; a bill with the same vendor, number and date is refused as a double entry (the number alone repeats: shops write 0001 again and again); stock changes take a Postgres advisory lock (`lock_stock`) so two issues cannot both take the last pieces. **AppSheet's history** is loaded with `python -m scripts.load_driver_assets "<workbook.xlsx>" [--write]` (checked on a scratch database 9 Dec 2026: 25 bills, 769 issues; the 24 bills before 4 Mar 2025 are AppSheet test rows and are left out, as are 15 issues with no item lines; run again, it updates, never removes; `--write` on this PC writes to the live database, so ask first; **not loaded on live yet**). **My readings, not confirmed:** anyone with `eee_taxi` adds bills and issues, only an admin removes them, sets the opening count or changes the master; bills and issues are not edited (removed and entered again); kit goes to Active drivers only; the low-stock level starts at 5 for every item; the vehicle on an issue is typed, not checked against the vehicle master; the stock check is against the stock now, not on the issue's date.
- **Cash Pending** (the user, 8 Dec 2026) is the third Operations page (`#eee-operations/cash-pending`, section `cash`): cash a driver collected on MMT, Uber or Rapido and has not handed in, one entry a driver a platform for the collection period, the total of the ops team's cash sheet's **DIFF** column (MMT and Uber: sheet "summary" of "Driver Cash Collection- <period>.MMT/UBER.xlsx"; Rapido: the last sheet of "Driver Cash Collection Rapido.xlsx"). Three master lines (1026 MMT, 1027 Uber, 1028 Rapido Cash Pending, Quality incentive No), each with **its own column on the salary sheet** and its own card; Net pay takes all three off and **is the last card** (the user). Loaded with `python -m scripts.load_cash_pending <salary month> --mmt <file> --uber <file> --rapido <file> [--map <sheet mobile>=<Truein ID>] [--write]`: a driver is found **by name first** (the user, 8 Dec 2026: drivers use each other's phones), the phone settling a tie, else by phone; his totals under every phone and spelling are added. **+ is a debit, - a credit** (cash handed in beyond what was collected is credited back; the page takes minus amounts, kept as a Credit, and shows them as -). A driver not in the master or Deactive is Recoverable. **The collection runs from the 6th to the 6th, and 6 Nov to 6 Dec is the November salary** (the user). The page has an **Outstanding by driver** table (MMT, Uber, Rapido, total); an entry taken from a submitted salary counts 0, so a paid driver reads 0. The user's answers for Nov 2026: FAISAL on 9873038324 is Faisal Khan, AMAN on 8006372633 is Aman Mishra (`--map`). "Imamul Hak and Heera are different person": I read it as each being his own record (Imamulhak EEED/VK/0296, Heera Singh Rawat EEED/VK/UDH/0499) and matched them by name, which the user has not confirmed. Later the cash to collect is to come from AppSheet's cash collection and the Rapido, MMT and Uber MIS (not built). The page is to grow into Cash Collection with its khata book.
- **Cash Collection** (the user, 8 Dec 2026) is an Operations page of its own (`#eee-operations/cash-collection`, between Uniform & Kit and Cash Pending), taking over AppSheet's "Cash Collection Form": what a driver hands in at the branch. Code: `app/services/eee_taxi_cash_collection.py`, `app/api/eee_taxi_cash_collection.py` (`/api/eee-taxi/cash-collections`), `app/static/eee_cash.js` (prefix `cx`: `cc` is Cost centres), tests in `tests/test_eee_taxi_cash_collection.py`. Tables `eee_taxi_cash_collections` (one row a collection, each client's cash, online and order ID in columns of its own) and `eee_taxi_cash_files` (the photos, kind `online` or `expense`). The form as AppSheet's: Date, Branch buttons, Driver (driver master), Client Name buttons (Uber, MMT, Rapido, Daily Rental); the client picked opens its cash, online, order ID and evidence (Daily Rental also the vehicle no.); then Parking/Toll, miscellaneous expense with - and + by 10, Expense Evidence, Remarks. **A photo is required only when its amount is filled** (the user, 8 Dec 2026, as AppSheet does): the client's evidence when its online amount is above 0, the Expense Evidence when Parking/Toll or miscellaneous expense is above 0; cash needs none. An AppSheet row's photos in AppSheet count as attached (`appsheet_photos`). **My readings, not confirmed:** an online amount needs its order ID; at least one amount must be above 0; anyone with `eee_taxi` adds and changes, only an admin removes. The list loads a month at a time (year and month picker). **AppSheet's rows** are loaded with `python -m scripts.load_cash_collection "<workbook.xlsx>" [--write]` (sheet "Cash Collection", 4,446 rows 1 Jan to 7 Dec 2026; run again, it adds new rows and never removes; a row changed in the web app is left alone). **The driver** (the user, 9 Dec 2026: "all driver names should match the driver master") is found by AppSheet's Truein ID, which is typed by hand and wrong now and then (EEED/VK/606, another driver's number, 00000); then **the same mobile under the same name** is the driver (`phone_index`, `_driver` in `scripts/load_debit_credit.py`; a mobile two drivers share places nobody), and `--map <AppSheet Driver ID>=<Truein ID>` places one by hand. Two drivers are placed by the user's word (9 Dec 2026) and kept in `KNOWN_DRIVERS` in the loader, so every load places them: AppSheet's MUNESH SINGH (EEED/VK/0000, another mobile, 62 rows) is EEED/VK/0608 ("Munesh Singh is same"), and PANKAJ KUMAR (1 row, 8 Jun 2026) is EEED/VK/0492 PANKAJ PANKAJ ("also keep Pankaj": I read it as place him too). Loaded to live on 9 Dec 2026: 4,459 rows to 9 Dec, every one with a driver from the master. The Debit Credit loader does not use the mobile yet. 3,569 have no Client Name (AppSheet's older form had every client at once): they show the client they have money on, or "Several", and a Several row is not edited here. The photos stay in AppSheet ("In AppSheet"). Two rows of 15 Sep 2026 were saved shifted: 473c16ef is read as Uber 100 cash, 775 online, order 86611; 8cffdd6e keeps its figure 1263 in the remarks with no amount. **It does not touch the salary or Cash Pending yet**; Cash Pending is still loaded from the cash sheet.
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
- **Who can do what:** anyone with `eee_taxi` adds and changes; only an admin removes.
- **AppSheet's rows** are loaded with `python -m scripts.load_debit_credit "<workbook.xlsx>" [--write]` (a check without `--write`; `--write` on this PC writes to the live database, so ask first). A row is known by its AppSheet ID: running it again adds the new rows, updates the ones it added, leaves alone a row since changed in the web app and never removes anything. 1,300 rows (Feb 2025 to 7 Dec 2026), debits 9,84,443, credits 29,441. The photos are not in the workbook, only their file names, so those rows say "In AppSheet". One row with a challan number typed as its amount is left out, and one typed a column to the left is put right.
- **In the salary:** the entries dated in a month are that month's Debit and Credit on the salary sheet, and the "In the salary" column here says Debited, Credited, Not debited or Not credited (see the salary logic above).
- **Not built:** the driver's side (login, notification, accepting an entry); Cash Collection and the khata book that clears a Recoverable entry; the other AppSheet sheets (Trip Allocation, Branch Expense, Job Card, Bench).

**Readings of mine the user has not confirmed:** a Fixed amount cannot be typed over; delete and the master are admin only; an entry cannot be dated in the future; **Salary Advance and Operation Advance start at Quality incentive No** (the user said "rest of debits Yes", but an advance is not a penalty); Vehicle Cleanliness (500) is Yes, though it was inside the cells the user had highlighted; a credit with no pay to go on reads Payable and is taken off the Recoverable total; a Recoverable entry is locked like a Debited one.

---

## EEE-Taxi: Uber and Rapido in the MIS, and the Driver Revenue report

**Uber and Rapido are part of the MIS, not a tab of their own** (the user, 3 Dec 2026, after a separate "Uber & Rapido" page had been built and was taken out again). Before adding a new kind of data, ask where in the existing MIS it belongs and show the column mapping first. Code: `app/services/eee_taxi_mis_platforms.py` (the day's row, saving), `app/services/eee_taxi_earnings.py` (reading Uber's file), `app/api/eee_taxi_mis.py` (`/upload-uber`), `misUber*` and `MIS_PLATFORM*` in `app/static/eee_mis.js`, tests in `tests/test_eee_taxi_revenue.py`.

- **One MIS row a driver a day a platform.** Uber and Rapido give the day's totals, not trips, while corporate trips are entered one by one. Company Name is `Uber` or `Rapido` (`PLATFORMS` in `eee_taxi_mis_zones.py`). The user's mapping: **Trip Fare** = the day's earnings (Total Trip Fare the same), **Driver Hours** = hours online (Rapido: total login time), Driver ID, name and mobile from the driver master, Duty closed by = who uploaded or typed it. Everything else stays empty.
- **The MIS has one column more, after the sheet's own 40: `No of Trips`**, filled on Uber and Rapido rows only (the server blanks it on a corporate trip): the rides the one row stands for. **Cash to be Collected** (the sheet's "Cash to be Recieved", renamed by the user on 8 Dec 2026; old sheets with the old heading still import) is the cash the driver must hand in, for all three: MMT's **Amount To Be Collected**, Uber's **Cash Collected** (until 8 Dec 2026 a column of its own, moved by `python -m scripts.move_platform_cash [--write]`; a row saved with the old key still reads), and on a Rapido row **the Trip Fare** (Rapido's earnings are all cash; the server sets it). Do not add more MIS columns without asking. Uber's other figures (hours on trip, confirmation rate, ...) ride on the row in `platform_details`, which is not a sheet column and is only read by the Driver Revenue report.
- Such a row is **Closed once Trip Fare is in** (no drop time or kms), is **not flagged for a missing cab**, and a driver can have **only one a day on each platform** (a second is refused with 409).
- **Uber** is uploaded with "Upload Uber file" on the MIS page: the "driver performance" file of Uber's portal (`20261202-20261203-driver_performance-....csv`). It has no date inside, no trips and no trip ids (one line a driver with the day's totals), and no Driver ID (the driver is found by phone in the driver master). **The day of the trips is the first date of the file's name** (the user, 10 Dec 2026, replacing the date picker of 9 Dec: "20261209-20261210-driver_performance-..." is data for 9th December ... trips till 4 am in 10th we keep as 9th December"): `_uber_day` in `app/api/eee_taxi_mis.py` takes the first date, refuses a name with no dates, a name spanning more than the day and the next (several days added together) and a day that is not over; no date is asked (`day` is ignored). **Duplicate check** (the user: "all cells of a row shouldnt be exactly same for the past two dates"): `repeated_rows` in `app/services/eee_taxi_mis_platforms.py` refuses the file (409, at the check step) when any driver's figures (earnings, hours online, rides, cash and Uber's other columns) are exactly those of his Uber row on one of the two days before (`REPEAT_DAYS`); my reading: one such driver refuses the whole file, as it means an earlier day's file uploaded again. Before 9 Dec 2026 a two-date name was read as the first day alone, and a file of 7 Dec downloaded at 15:17 on 8 Dec also held the 8th's trips so far: 12 of the 24 rows of 7 Dec were too high (cash 745.30, fare 2,634.54) and were put right on live on 9 Dec 2026 from the ops team's sheet through `save_days`; 7 and 8 Dec now equal the sheet (cash 14,096.60). So the file must be downloaded for the day and the next morning only. It is checked first and added on confirming; the same day again updates, never removes, and does not undo what a person typed on the row.
- **Rapido** is typed in with New trip, choosing Rapido as the client; the form then shows only the fields a day has. Rapido started in September 2026. **There is no Rapido uploader** (the user, 8 Dec 2026): it stays typed in from the Rapido fleet page (driver, earnings, login hours).
- **MMT upload** (the user, 8 Dec 2026): Amount To Be Collected goes to Cash to be Collected, and MMT's Trip Duration ("1 Hrs 57 Min") to **Driver Hours**: the minutes rounded up to the hour, plus one hour (15 min is 2, 3 h 5 min is 5; exactly 2 h is 3, my reading). Trip Duration stays pick-up to drop. A re-upload leaves trips already in the MIS as they are (the user's choice).
- **Cash pending from the MIS** (the user, 8 Dec 2026; `app/services/eee_taxi_cash_pending.py`, tests in `tests/test_eee_taxi_cash_pending.py`): the ops team's own cash report stands up to 6 Dec 2026 (loaded with `scripts.load_cash_pending`, which now refuses December 2026 on). **From the December 2026 salary on** the app works it out: for each driver (by Truein ID) and platform, over **the 7th to the 6th** (the 6th ends a period; 7 Dec to 6 Jan is December), Cash to be Collected in the MIS less what he handed in on Cash Collection: the client's **cash + online + the row's Parking/Toll and misc expense** (with the row's client; an older several-client row gives them to its largest; Daily Rental is left out). It is kept as Cash Pending entries (`source` = "mis", one a driver a platform a month, + Debit, - Credit, a Deactive or unknown driver Recoverable), brought up to date by `sync` whenever the Cash Pending page (all months from December 2026 to today's) or that month's salary sheet is opened, so the salary columns, submitting and Outstanding by driver work as before. An entry a submitted salary has dealt with, a manual entry, and a submitted month are never changed. MIS rows with cash but no Driver ID are counted (`unplaced`) and left out. **Cash Pending page layout** (the user, 8 Dec 2026): the top cards show the position (`dcCashCards`): Cash pending now, **Till 6 <month>** (open entries of an earlier salary month, cleared when HR submits it), **Since 7 <month>** (the current salary month so far), Recoverable, Debited. Then the **Cash report** (formerly Cash by day): From/To (default the 7th to today), client and driver filters, cards a platform (pending, to collect, collected), and a table By driver (with each platform's pending when All) or By day. It is a table at the top of the Cash Pending page (`cxd*` in `app/static/eee_ops.js`, `GET /api/eee-taxi/driver-entries/cash-by-day?date_from&date_to&client`, `by_day` in the service; at most 93 days): From/To dates, client (All, MMT, Uber, Rapido) and a driver search, one line a driver a day a client with To collect (MIS), Collected (Cash Collection: cash + online + the row's expenses, on the day it was handed in) and Pending; the figures come to the paisa and the page rounds what it shows (`cxdMoney`), so a total agrees with Uber's own; a MIS row with no Driver ID is shown under its own name. The MIS trip list shows "To collect" under the fare. **Daily Rental drivers have no cash pending** (the user, 9 Dec 2026: "rental drivers pay us daily rent so their collection doesnt matter also they dont give cash colection rather give rent"): a driver whose department in Truein is Daily Rental (`is_rental`, `rental_keys` in the service) is left out of `due`, `collected`, `sync` and the Cash report, both his rides and what he hands in; an entry worked out for him before goes on the next sync. On 9 Dec 2026 none of the five (Ajay Kumar Kohli, Shashi Kant Singh, Ramashankar Pandey, Hari Prakash, Abdul Hannan) had a ride in the December MIS, so no figure moved. **By driver, with All clients chosen, the Cash report has a group of columns a client** (the user, 9 Dec 2026): MMT, Uber and Rapido each with To collect, Collected and Pending, then All clients with the three together (`cxdTable`, `tr.cxd-groups` / `tr.cxd-sub`; I kept the cards' order MMT, Uber, Rapido).
- A driver the master cannot place is still kept, by phone or name, without a Driver ID, and shows under Needs fixing.
- **Uber name** (the user, 9 Dec 2026: Uber's MANOJ SINGH on 9214507045 is Mantu Singh EEED/VK/0034): a driver master column kept in the web app (`uber_name`, kept through each Truein sync), set only when Uber shows the driver under another name. `Masters.driver` looks for it after the phone and before the master's own names, so an Uber line with that name is that driver, even if another driver has that name; another driver's own phone still finds him.
- **Driver Revenue** report (its own page, `app/services/eee_taxi_revenue_report.py`, `app/api/eee_taxi_revenue.py`, `app/static/eee_revenue.js`): a month, one row a driver a day, in the 28 columns of the ops team's workbook ("DRIVER REVENUE & MASTER DELHI NCR 2026.xlsx"), with an Excel download in the same columns and a month-total-per-driver view. All of it is read from the MIS: Uber and Rapido from their rows, and the user's rules for the rest (3 Dec 2026): **Corporate Revenue** = the day's Trip Fare of the other trips, **No. of Trips** = those trips, **Corporate Hour** = pick-up to drop; **Bench, Bench Hour, OT and Truein Hours stay empty**, as in the workbook. Total Hours = Rapido Hours + Uber Hours Online + Corporate Hour; EPH = Total Revenue / Total Hours. Hired cabs are left out and the page says how many. The Corporate figures are our own working from the MIS, not copied from the workbook, and have not been checked against it.
- **MIS dashboard cards** (the user, 3 Dec 2026): the top row adds up, for the year and month chosen: **Total trips** (Corp + Uber + Rapido, the two by their No of Trips), **Corp revenue** (the Trip Fare of the corporate trips, with their count below), **Uber** and **Rapido** (earnings and trips), **Total revenue** (the three together). The four cards after it are corporate only (kms, fare per km, average fare, and "Corp billing" = fare with GST, MCD, parking and toll). No of Trips is **not a required field** (the user, 3 Dec 2026): Rapido rows from the workbook have none, they add nothing to Total trips, and the cards do not point it out. Hired cabs are in the dashboard's Corp figures (it counts every corporate MIS trip) but not in the Driver Revenue report. In the summary table a Uber or Rapido line counts its rides, not its rows. Code: `eee_taxi_mis_query.dashboard`, `misDashCards` in `app/static/eee_mis.js`.
- **Tata Play ETS, a fixed monthly contract** (the user, 3 Dec 2026, from a handwritten note): Basic 10,00,000 a month from January 2026, + GST 1,80,000 + toll and parking 24,000 = 12,04,000 billed; TDS 20,480, so 11,83,520 received. It is separate from the Tata Play trips in the MIS. The user left the choice of figure to me: **revenue is the Basic** (GST, toll and parking and TDS are not revenue). "For now add it automatically, later we will do": it is not an MIS row yet; `app/services/eee_taxi_contracts.py` keeps the figures and the dashboard adds them for every month from the first to the one in progress (counted in full, my reading) into Corp revenue, Total revenue and Corp billing, and says so on the cards. It is not in the trip count, the per-km and per-trip rates, the MIS list, the Driver Revenue report or anyone's salary. When the amount changes, the contract needs the new figure and its first month.
- **Salary reads the same rows:** `fare_by_driver` adds a driver's Uber and Rapido days to the corporate Trip Fare. The user confirmed on 3 Dec 2026 that this holds for both the 65,000 of the senior incentive and the 35% paid to Tata Play and Part Time drivers (35% of Corp + Uber + Rapido).
- Two drivers can have the same phone in the workbook on one day (13 such Uber days in 2026): rows with two different Driver IDs are never one driver (`same_driver`).
- January to 2 December 2026 Uber and Rapido were first loaded from the workbook into the old table `eee_taxi_platform_earnings`, then moved into the MIS with `python -m scripts.move_earnings_to_mis [--write]` (9,117 rows; the old table is kept as it was and nothing reads it now). `python -m scripts.load_revenue_workbook <workbook.xlsx> [--write]` now loads straight into the MIS. In the workbook the 1st to 12th of each month have day and month turned round; the loader puts them right from the sheet's own month. Both can be run again: they update, never remove.

**New trip form and Capgemini fares (the user, 8 Dec 2026; built 8 Dec 2026).** Code: `BOOKING_KEYS`, `booking_gaps`, `DEAD_RUN_*` in `app/services/eee_taxi_mis.py`, `_check_booking`, `_capgemini_fare` and `/capgemini-rates` in `app/api/eee_taxi_mis.py`, `app/services/capgemini_rates.py`, `MIS_BOOKING`, `misCapgeminiFare` in `app/static/eee_mis.js`, the master in `app/static/eee_capgemini.js`; tests in `tests/test_eee_taxi_mis_booking.py` (other MIS tests build a full booking with `_booked` in `tests/test_eee_taxi_mis.py`).

- **Opening a trip from the New trip form needs every booking field** (the user): Date, Company Name, DS no/Route No, Dispatcher Name, Guest Name, Cab and driver from, Driver Name, Driver ID (Truein), Driver Cont No, Cab No, Pickup Address, Pickup Zone, Pick up Time, Drop Location, Drop Zone (marked * on the form). The same for every corporate client, **hired cabs included**. Uber and Rapido keep their own short form. **The MMT and MongoDB uploaders and Copy to date are not held to it.** The server checks it on every trip created by hand, and on the edits of trips created by hand from 8 Dec 2026 00:00 IST (`BOOKING_RULE_FROM`), so an older trip can still be closed as it is (my choice: the close form sends the booking unchanged). **My readings:** a hired driver has no Truein ID, so a hired trip is not asked for Driver ID (its name, contact and cab are asked); the server does not guess a driver from the name alone (as before), the form fills ID and mobile when a name is picked from the list; a hired driver's contact is typed.
- **Dispatcher Name is whoever creates the trip and cannot be typed** (the user, 10 Dec 2026: "Dispatcher name should be auto filled the user who creating the trip ... it should be uneditable"): the New trip form and Book again show the signed-in user's full name (Users page; else his e-mail) in a read-only field. The server sets it on `create` whatever is sent (full name, else e-mail) and keeps a trip's dispatcher on an edit (`update`). Every active account was given a full name on 10 Dec 2026 (Deepak Kaushik's, deepakkaushik8919@gmail.com, at his word). The page's own Dispatcher box is still the name for the MMT and MongoDB uploads.
- **Cab No is like XX12XX1234** (the user, 10 Dec 2026: "even if cab is Hired there should be data validation in Cab number"): two letters, two digits, one or two letters, four digits (`CAB_NO` in `app/api/eee_taxi_mis.py`, `MIS_CAB_NO` in `eee_mis.js`), own fleet and hired, on every hand-made trip (`_check_booking`); written in capitals without spaces. All 90 cabs of the vehicle master fit; of 70 hired numbers typed before, 8 did not ("3245", "HR55AM9641INNOVA", "T0526DL92700", "HR5AV8836", "DL1ZC5740" and the like). **Not confirmed:** an old Delhi plate with a one-digit RTO (DL1ZC5740) is refused; uploads (MMT, MongoDB, Uber) are not checked.
- **A chosen driver is locked; Driver Cont No is 10 digits** (the user, 10 Dec 2026: "once driver selected ID and name should be uneditable"): when the trip's driver is one of the master (own fleet), Driver Name, Driver ID and Driver Cont No are read-only, filled from the master (the server already replaces them with the master's on save, `MasterIndex.fill`); the x beside the name clears the three to choose another (`misDriverLock`). A hired driver is typed. Driver Cont No keeps digits only as typed (a pasted +91 or leading 0 is dropped) and must be 10 digits: the form says so and the server refuses another length on a hand-made trip (`_check_booking`).
- **A pipeline booking may wait for its cab and driver** (the dispatchers, through the user, 9 Dec 2026: for a later day they do not know which cab or driver will be free). **Add to pipeline** saves a new trip without Driver Name, Driver ID, Driver Cont No and Cab No (`CREW_KEYS`, `MIS_CREW` on the page); every other booking field is still needed, and plain Save still needs all of them (its message points to Add to pipeline when only the cab and driver are missing). While it is in the pipeline the trip is saved again without them, shows **To assign** in the driver and cab cells, and is **not counted under Needs fixing** for lacking them (`crew_issues(awaiting_crew=...)`, `awaiting` on `Crew`); a cab or driver it does name is still checked against the masters. **My readings, not confirmed:** the cab and driver must be in before the duty is closed ("Before closing the duty fill in ...") and before the trip is taken out of the pipeline (`_check_leaving_pipeline`: "... Assign the cab and driver first, or delete the trip if the booking is cancelled"), so the pipeline is not a way round the booking rule; a cancelled booking is deleted; the leniency does not look at the trip's date. Tests: the pipeline tests at the end of `tests/test_eee_taxi_mis_booking.py`.
- **Hub Out is in the closing part** of the form and is not carried by Book again or Copy to date.
- **Closing needs** Trip Fare, Drop Time and Total kms, and, for trips dated **from 8 Dec 2026** (`CLOSING_RULES_FROM`), **Trip End Date** too and **Dead Run Kms for Decathlon** (the user; the date is my choice, so older closed trips, 24 sheet rows without an end date and 38 Decathlon trips without dead run, do not reopen). Marked * on the form. The status rule is in `MisTrip.closing_keys` and in SQL in `eee_taxi_mis_query._closed`: change both together. **Close duty saves whatever is filled in and the trip stays Open** until every closing field is in (the user, 10 Dec 2026, reversing the rule of 8 Dec that refused to save: drop time and kms typed before the fare is known were lost on Cancel); a pipeline trip saved still Open need not have its cab and driver yet. **A closed duty cannot be emptied back to Open** (form and server, 422). The Close duty pop-up has no Delete or Book again, and the Edit pop-up no Delete (the user: delete only from the list).
- **Driver Hours** (the user, 8 Dec 2026): worked out from Trip Duration, the minutes rounded up to the hour plus one (35 min is 2, as the MMT upload; `hours_for_duration`), by the form and by the server when it is empty; a typed figure is kept. **Needed to close for all** trips dated from 8 Dec 2026, Uber and Rapido included (their hours online or login time).
- **PWC and EY fares from their rate cards** (the user, 8 Dec 2026: "use the same code that is correct and proven, don't disturb that"): a PWC or EY trip has a **Trip Type**, P2P or Rental (`trip_type`, not a sheet column). On a Rental the user **does not choose the package**: the rate card starts from the smallest package and the invoice code's own upgrade rule picks the one the hours and km reach (71 km is EY 8/80), shown in a locked Package drop-down. **Package holds that package's fare** (1800), as the old Excel MIS did for the invoice uploader, and a P2P trip keeps no rental package fare in Package (the invoice code would read it as a rental). `app/services/eee_taxi_mis_fares.py` hands the trip to the invoice code unchanged: PWC Rental `calculate_rental_fare`, PWC P2P `RateCard.card_fare` (route fare by the zones), EY both `calculate_ey_fare`; Total kms is used as the billing kms, Trip Duration as the duration. The form asks `POST /api/eee-taxi/mis/quote` as you type and fills Trip Fare, Km/Extra, Time Extra and Night Charge ; a typed fare is kept. The server fills the fare when such a trip comes with none. Edit the code of the invoices, not this, to change a rule.
- **Driver Name is a list with photos** (the user, 10 Dec 2026): the native `<datalist id="misDriverNames">` is gone (it cannot show pictures); `misDriverPick` in `app/static/eee_mis.js` draws the driver master from `_mis.lookups.drivers` with each driver's photo (`eee_faces.js`), in the old order and labels (clocked in today first, Deactive left out, "NAME (TRUEIN ID) - In"), so `misFillDriver` still fills Driver ID and mobile. Type to search (every word must be in the label; 80 shown at most), arrow keys and Enter, mouse or tap; Escape closes the list and not the form; a field already holding a driver opens on the whole list. The photos in the list are 56px (the user, 10 Dec 2026: 28px was too small to recognise a driver). Once the driver is known his face shows inside the field (`misDriverFace`, from `misRecalc`). A hired cab's driver is typed freely: no list, no face.
- **Row click selects, Edit button** (the user, 8 Dec 2026): clicking a trip in the list only ticks it; **Edit** beside Copy to date and Delete opens the one trip ticked. Close duty still opens from its own button on the row.
- **Capgemini rate master** (Masters, Capgemini rates; row 4 of `eee_taxi_rate_card`, the masters password): Pickup or Drop Zone in the flat zones (Noida, Ghaziabad) = **1200, whatever the kms**; else Total kms up to 25 = **850**, up to 60 = **900** (so 25.5 is 900); above the last slab the fare is typed by hand. The zones, fares, slabs and guard fare are editable. A **Guard route** tick box (`guard_route`, not a sheet column, Capgemini only) adds **350**. The form fills Trip Fare from the master and refills it while it has not been typed over; the server fills it when a Capgemini trip comes with no fare. Greater Noida is not a flat zone unless ticked (the user named Noida and Ghaziabad). **Not done, awaiting the user:** ticking Guard route on old rows whose Remarks say "Guard route" (my suggestion).
- **Dalmia rate card** (the user, 10 Dec 2026, from Dalmia Bharat's sheet; Masters, **Dalmia rates**; row 5 of `eee_taxi_rate_card`, the masters password). Code: `app/services/dalmia_rates.py`, `_dalmia` / `with_dalmia_model` / `cab_models` in `app/services/eee_taxi_mis_fares.py`, `/dalmia-rates` in `app/api/eee_taxi_mis.py`, `misDalmiaControls` in `app/static/eee_mis.js`, the master in `app/static/eee_dalmia.js` (prefix `dl`: `dm` is the Driver master); tests in `tests/test_eee_taxi_mis_dalmia.py`. Dalmia has a **Trip Type** like PWC and EY (`RATE_CLIENTS`, `MIS_RATE_CLIENTS`), and the fare comes through `/quote` as theirs does:
  - **Rental**: `calculate_rental_fare` with **PWC's rate card and rules** (upgrade minutes and kms, the partial hour) but the vehicle's own 4/40 and 8/80 fares, extra km and extra hour rates, and **no night charge** (the sheet has none; told to the user). Package holds the package fare, as for PWC; the Package list shows the trip's vehicle's packages only (Tigor and Citroen are both 900 for 4/40). BYD 1400/2700, 20/km, 260/hr; MGZS 1290/2150, 17.9, 180; Tigor 900/1600, 15, 150; Citroen 900/1700, 14.5, 150.
  - **P2P = airport transfer**: one end's zone is Airport; the fare is the card's for the trip's **Dalmia location** and vehicle. A P2P with no Airport end, or one the card has no fare for, is typed by hand.
  - **Dalmia location** (`dalmia_location`, not a sheet column, Dalmia only): the sheet's 10 (Gurgaon, Noida, Greater Noida, Ghaziabad, Faridabad, North, East, South, West, Central Delhi), a box of its own on Dalmia trips; the MIS zones are untouched. Filled from the other end's zone when that names one (`ZONE_LOCATIONS`: not Delhi, which has five), by the form and the server, and can be changed.
  - **Model Name** (`vehicle_model`, not a sheet column, Dalmia only): BYD, MGZS, Tigor, Citroen, Non EV. An **own cab's is its make in the vehicle master** (TIGOR-EV is Tigor, CITREON -EC3 Citroen; `vehicle_type`), set by the server whatever is sent and locked on the form. A **hired cab's is chosen and is needed to open a hired Dalmia trip** (`booking_gaps`; a pipeline booking waiting for its cab and driver waits for it too). **Non EV** has no rates: its fare is typed.
  - **Outstation** (extra km, night allowance: BYD 20/260, MGZS 17.9/250, Tigor 15/200, Citroen 14.5/200) is kept on the card for later; **an outstation fare is typed by hand** (the user's decision). The vehicle types and locations are fixed; their figures are edited.

**Readings of mine the user has not confirmed:** hired cabs are left out of the report; a pick-up to drop of more than 7 days is taken as a mistyped date and counts no hours; the heading is spelled "Rapido" where the workbook has "Repido"; "Updated By" is whoever entered the Uber or Rapido row.

---

## User context & preferences

**Who they are:** Pallia Trans Logistics ops team. Not a software developer day-to-day, but capable of running commands and following step-by-step instructions. Uses Windows. Has a Claude account.

**Strong preferences (do not violate):**

- **Local-first, then VM.** User explicitly said: build and verify on their PC first, only then deploy to a GCP VM. Don't bundle deployment work (Docker, docker-compose, systemd, GCP) until they ask for it.
- **Python-first.** Most business logic in Python; UI stays lightweight (vanilla HTML + JS, no React/build step).
- **Step-by-step verification.** When something doesn't work, give one concrete next step and ask them to paste output. Don't dump a wall of options.
- **Cost-conscious about cloud services.** They chose Ollama specifically to avoid recurring API costs. Default to free/local when proposing solutions.

**Things they want next (in their words):**

1. Vision-LLM extraction (Ollama + Llama 3.2 Vision) — most important next step.
2. A real "AI agent" workflow eventually — LLM as orchestrator, tools for extract/fill/convert/submit. They're open to Level 2 once Level 1 works.
3. LLM-over-DB agent (separate future track, not started).

---

## Gotchas & non-obvious decisions

1. **Sheet name has a typo (`Gujarat sawraj`).** Don't "fix" it — the template is user-owned and renaming the sheet would break callers.

2. **DO Rows are 1:1 with Excel rows.** If a single LR has 3 Delivery Order Numbers, that LR contributes 3 rows to the Excel. All other fields (vehicle, GCN, etc.) are duplicated across those rows. Total Amount is **per DO row** — the user decided this explicitly. Don't change to "one total per LR" without re-asking.

3. **Invoice suffix auto-numbering only considers `GENERATED` invoices.** Drafts that get abandoned don't bump the counter — `app/services/invoice_numbering.py`.

4. **B41 amount-in-words is computed on the **grand total** (L41 = L39 + 18% IGST), not the pre-tax subtotal.** This matches what the user expects.

5. **The template's `L39 = =+L27` only covers row 27.** `excel_filler.fill_invoice()` rewrites this to `=SUM(L27:L{last_used_row})` when more than one row is used.

6. **OCR-error tolerance is hard-coded in `_normalize_plate()`.** It only fixes O/U/Q→0 and I/L→1 in *known digit positions* (chars 2–3 and last 4) of the vehicle plate. Don't blanket-replace — would corrupt the letter portions.

7. **Playwright TMS automation is intentionally a skeleton.** Filling in real selectors requires `playwright codegen` on the live portal with valid credentials. The user will do that interactively when they're ready — don't try to guess selectors from the public URL.

8. **The async worker and queue are dormant by design.** They aren't imported by `main.py`. Don't start them up "just in case" — they'll re-enter the picture only when TMS portal submission is enabled.

9. **`api/upload.py` and `api/jobs.py` are deprecated stubs.** Don't import them. The live router is `api/billing.py`.

10. **EasyOCR's first run downloads ~64 MB of model weights** into `~/.EasyOCR/model/`. This is normal; mention it to the user if they see a 30-second pause on the first upload.

11. **Gemini model is `gemini-2.5-flash-lite` in `.env`.** Free tier quotas (as of mid-2026): `gemini-2.5-flash-lite` = 1,000 RPD (best for free use), `gemini-2.5-flash` = 250 RPD, `gemini-2.5-pro` = 0 free, `gemini-2.0-flash` = removed from free tier, `gemini-1.5-flash` = 404 on v1beta API. If extraction fails with 429, the daily quota is exhausted — it resets at **midnight Pacific Time (PT) = 12:30 PM IST** (in summer/PDT). NOT midnight UTC. The `.env` line must read: `GEMINI_MODEL=gemini-2.5-flash-lite`.

---

## How to verify any change

Minimum smoke test before declaring done:

1. `pip install -r requirements.txt` (or just the new pkg) in the venv — succeeds.
2. `python run.py` — server boots, prints "Application startup complete".
3. http://localhost:8000/ loads. The Billing tab is active by default.
4. Create new invoice → upload `LR1.png` (use the sample from the user's earlier chat or any Mahindra LR) → verify fields extract.
5. Confirm fields → Generate Excel + PDF → open the PDF and verify:
   - Row 27/28 layout matches cell map above
   - L39, L40, L41 totals correct
   - B41 has Indian Rupees-in-words
   - Header I14, I15 strings correct

If extraction doesn't work, the `"Show raw OCR text"` toggle in the LR card exposes whatever the extractor produced — used heavily during debugging.

---

## Open issues / things the user has flagged

- Truncated DO numbers on noisy LR scans (e.g. `7412304508` → `12304508`). Will be solved by switching to vision-LLM.
- "To" city not extracted; user types manually. Will be solved by vision-LLM.
- Handwritten POD date never extracted; user types manually. Vision-LLM may catch some, not all handwriting.

---

## Conventions

- **No emojis in code or commit messages** unless explicitly asked.
- **Commit and push to `pallia` after every code change** once tests pass (see "Hosting" above for the push command).
- **Conservative file changes** — prefer `Edit` over `Write` for existing files.
- **Don't add Docker / docker-compose / GCP artifacts** until the user asks. They are deliberately deferred per the "local-first" preference.
- **When proposing changes, default to one clear option** with the trade-off explained, not a multi-choice menu, unless the choice is genuinely meaningful.
- **Frontend stays vanilla HTML/CSS/JS** in a single `static/index.html`. No build tools, no bundlers.

---

## Useful commands reference

```powershell
# Run the app
.\.venv\Scripts\python.exe run.py

# Reset state
Remove-Item data\app.db
Remove-Item -Recurse data\uploads

# Install Playwright browsers (if you ever wipe .venv)
.\.venv\Scripts\python.exe -m playwright install chromium

# Quick OCR sanity check on a single image
.\.venv\Scripts\python.exe -c "from app.services.ocr import run_ocr; print(run_ocr(r'path\to\image.png'))"

# Quick extraction sanity check
.\.venv\Scripts\python.exe -c "from app.services.extraction import extract_lr_fields; from app.services.ocr import run_ocr; print(extract_lr_fields(run_ocr(r'path\to\image.png')))"
```

---

## When in doubt

- Read this file first. If something here contradicts what you'd guess from the code, this file wins — it captures decisions that aren't visible in code alone.
- Ask the user one targeted question rather than guessing. They prefer step-by-step verification.
- Keep the Billing flow working end-to-end at every commit. Don't refactor large surfaces without verifying the LR → Excel → PDF path still produces a correct PDF.
