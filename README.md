# Pallia webapp: EEE-Taxi operations, signing and verification

A FastAPI app, deployed on Vercel with a Supabase Postgres database, that runs EEE-Taxi's operations:
trips (MIS), the driver and vehicle masters, HR and salary, debit credit, cash collection, maintenance,
the khata book, the drivers' own login and the trackers in the cabs, with invoice signing (USB DSC) and
the vehicle verification API as modules.

`CLAUDE.md` is the full reference: what each module does, the rules behind it and how it is hosted.

## Run it locally

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt -r requirements-dev.txt
copy .env.example .env
```

**A start with the project's own `.env` reaches the live database.** For a throwaway run, start it from
Git Bash with the live keys blanked:

```bash
SUPABASE_DB_URL= SUPABASE_URL= SUPABASE_KEY= TRUEIN_SUBSCRIPTION_KEY= TRUEIN_ACCESS_KEY_ID= TRUEIN_SECRET_ACCESS_KEY= \
  INTELLICAR_USERNAME= INTELLICAR_PASSWORD= APP_PORT=8077 DATABASE_URL=sqlite:///./data/scratch.db .venv/Scripts/python.exe run.py
```

## Checks

```powershell
.\.venv\Scripts\python.exe -m ruff check app scripts tests
.\.venv\Scripts\python.exe -m scripts.run_tests
```

## EEE-Taxi batches on Vercel — the browser drives the work

Two constraints shape this flow, and both come from running on Vercel:

- **A serverless instance is suspended as soon as it sends the response.** Work
  started in a background thread stops getting CPU, so the batch stalls with no
  error. Generation therefore happens one invoice per HTTP request.
- **The server cannot reach a USB token** plugged into someone's desk, so the
  DSC signature has to be produced on that PC.

The browser orchestrates both steps:

1. `POST /api/eee-taxi/batch` records the batch and one row per invoice
   (`pending`) and stores the inputs needed to rebuild any row later: the CSV,
   the re-uploaded calculated CSV, the chosen card-fare rows and a snapshot of
   the rate card. Nothing is generated yet.
2. `POST /api/eee-taxi/batch/{id}/generate-next` generates **one** invoice and
   returns how many remain. The browser calls it in a loop. Each call rebuilds
   its row from the stored inputs, because consecutive requests may land on
   different instances and nothing survives in memory between them.
   In **USB DSC** mode the invoice becomes `awaiting_signature`; in **Dummy
   (Test)** mode it is stamped server-side and becomes `done`.
3. For each awaiting invoice the browser downloads the unsigned PDF, posts it to
   **PalliaSignHelper.exe** on `http://127.0.0.1:7777/sign` with the PIN and the
   signature box, and uploads the result to
   `POST /api/eee-taxi/batch/{id}/invoice/{inv}/signed`.
4. The server stores the signed bytes, marks the invoice `done`, and flips the
   batch to `completed` / `partial` once nothing is left to sign.

The PIN stays on the user's PC and the server never sees it. PDF bytes are
kept in the database rather than on disk, because a serverless disk is
per-instance and ephemeral; the unsigned copy is dropped once the signed one
arrives.

Because the browser is the driver, **the tab must stay open** until the batch
finishes. Closing it mid-run leaves the remaining invoices `pending` or
`awaiting_signature`.

### EEE-Taxi documents

Open **EEE-Taxi > Document**, enter **DS no/Route No**, select EY or PWC,
and click **Open / Create entry**. New documents are DS, Parking, Toll / MCD
and GPS for both clients, plus Email Screenshot for EY. Invoices are created
in Billing and cannot be uploaded as document attachments. A saved duplicate
is blocked here; open it from Saved document entries to edit it.

Each document category accepts multiple PDFs, PNG, JPG or WebP images (up to
3 MB per file). Click a category's paste area and press Ctrl+V to attach a clipboard screenshot, or
choose **Upload from PC**. Attachments save immediately in the database and
can be viewed or downloaded when the entry is reopened. **Save** makes a new
entry eligible for invoice matching and clears the form; **Cancel** discards a
new draft and its uploads. Past entries require the Masters
edit password before changing or removing attachments.
Access follows the EEE-Taxi permission, including attachment downloads.

Document entries require **Save** after uploading; saving clears the form for
another DS/Route entry. The saved list shows ten records per page, total counts,
and filters for DS/Route, client and updated date (India time). It lists each
document name with a view option; viewing a saved attachment does not require
the edit password. Past-entry edits
and deletion require the shared Masters edit password. The latest editor/date
and a separate audit log are stored; deleting source files preserves the audit.

Invoice generation matches saved documents by client and normalized DS/Route
number, copies the files into the invoice record, and marks the entry **used**.
The two billing ZIP downloads contain either invoices only or invoices plus
supporting pages combined into one PDF per invoice. The invoice is page one,
followed by DS, parking, toll / MCD, GPS and EY email screenshot pages. These
pages are added before DSC signing so the signature covers the complete PDF. **Document
History** shows the latest 30 saved entries, with date/client/status filters and
checkboxes for password-protected bulk deletion of source uploads; completed invoice attachment copies remain available. Saving later
edits makes the changed document revision ready for another attachment.

### Installing the signing helper on a PC

```powershell
cd signing_helper
build.bat                       # produces dist\PalliaSignHelper.exe
copy dist\PalliaSignHelper.exe %LOCALAPPDATA%\PalliaSignHelper\
%LOCALAPPDATA%\PalliaSignHelper\PalliaSignHelper.exe
```

The helper sits in the system tray and registers itself to start with Windows.
It needs the token driver (`C:\Windows\System32\CryptoIDA_pkcs11.dll`) that the
DSC vendor's software installs. Helper 1.4.0 or newer is required. It supports
invoice `sig_box` signing and the Billing dashboard's ZIP workflow. The page
first inspects the ZIP and lists its invoice PDFs. After the user starts
signing, it shows per-invoice progress and downloads the signed archive when
all PDFs are done. Other files and folders are preserved, and the source ZIP
remains unchanged. ZIPs are limited to 100 MB compressed, 200 MB uncompressed
and 500 entries. The helper trims invalid non-PDF bytes after a valid PDF EOF
marker in its temporary signing copy; originals remain unchanged. Rebuild and
copy the helper after updating this repository; the dashboard checks its
version before inspection.

Accounts ZIP signing requires helper **1.10.0 or newer**. Accounts reviews
each PDF for a single page and both Pallia footer lines, then places the
signature between those lines. Each uploaded ZIP produces a downloadable
ZIP containing the signed PDFs, unchanged unsigned PDFs and other files,
and `accounts-signing-summary.txt` with unsigned filenames and reasons.
The completion screen also shows signed/unsigned counts and reasons.
Accounts accepts up to 50 PDFs and 100 MB of PDF contents per review.
After replacing the helper executable, stop the old tray helper and start
the new executable so the browser uses the updated version.

Helper **1.11.0** also supports compact Accounts footers with at least
20 points between the two lines. DSC selection uses a current signing
certificate with a matching private key, excluding issuer certificates,
expired certificates and encryption-only certificates. If multiple signing
identities remain, it reports an explicit selection error instead of guessing.
The PIN forms offer a connected DSC device selector, remembered separately
for EEE, Pallia Billing and Pallia Accounts on this browser. Select the intended
device and refresh the list after swapping tokens. A disconnected saved
device never falls back to another token or sends its PIN to another device.

Helper **1.12.0** uses a plain black signature appearance with the signer name
in capitals on two whole-word lines (for example, RAMASHANKAR above SHARMA),
without the decorative red initial. Certificate details stay in the right column.

Helper **1.13.0** also supports Mahindra landscape invoices with a left-side
Pallia footer. It locates both footer lines per PDF and keeps the signature
on their side, following changing vertical positions. Billing ZIP signing
rejects missing or cramped footer anchors before opening the DSC session.
Tata and Accounts right-side footer placement remains supported.

Helper **1.14.0** names connected signing certificates and enforces the
intended signer: EEE = JISHNU NANDA, Pallia Billing (Tata and Mahindra) = VINOD,
and Pallia Accounts = RAMASHANKAR SHARMA. The public certificate is checked
before attempting a PIN, and the actual signing certificate is checked again
before signing. Other-flow devices are disabled in each DSC selector. Token
refresh queries only currently occupied reader slots, avoiding empty-slot
errors after a USB device is unplugged.

Helper **1.15.0** refreshes the CryptoID driver when listing or selecting a
token, so USB swaps replace the previous cached signer. Refresh and signing
share a lock: the driver is never reset while a PDF is being signed.
