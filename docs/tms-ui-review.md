# TMS Live (operations.tmslive.in) — UI tour, and what it means for our app

Toured 18 Dec 2026 with Playwright, signed in as Deepak Kaushik on the PTLPL tenant.
7 modules, 438 routes, captured at 1400px and 390px, light and dark.
Screenshots: `docs/tms-review/` (git-ignored — local reference only).

The portal is built by Kataria Software Solutions. Angular + Tailwind + Material Symbols.
It is a mature, well-made product and worth learning from, but it is a 400-route
generic TMS: some of what it does is right for us and some of it is the opposite
of what we want. This note separates the two, then sets out what to change.

---

## 1. How their app is put together

### The shell

| Element | What it is |
|---|---|
| Top bar | Hamburger, home, breadcrumb `OPS / PTLPL / Pallia Trans Logistics Private Limited`, then dark-mode toggle, favourites star, search, keyboard-shortcuts, chat, notifications, avatar |
| Left rail | ~56px, icons only, always visible, one icon a page within the current module |
| Hamburger | Expands the rail into a labelled accordion menu (one group open at a time) |
| Module switcher | A row of illustrated image cards on the home: Admin, Operations, Accounting, Tracking, Inventory, Human Resource, Repair & Maintenance. Each has a small "New Tab" button to open the module in a browser tab |
| Home body | "Welcome, Deepak Kaushik" + a **Favourites** panel where a user builds their own groups of frequently used pages |
| Breadcrumb | Module code is the first crumb (`OPS`, `ADM`, `ACC`), so you always know which of the seven apps you are in |

Modules and their routes: `#/adm`, `#/` (ops), `#/acc`, `#/tr`, `#/inv`, `#/hrm`, `#/mtn`.

### The dashboard standard (`trips-dashboard`)

Header card: round icon chip, title, **date range as the subtitle** ("01/12/2026 – 18/12/2026"),
an inline **Group By** select, then on the right: a search box, a **view-mode toggle**
(table / chart), **colour-coded export buttons** (green Excel, teal CSV, red PDF) and a
**Filters** button.

Body is **two columns**: the table on the left, and a **right-hand insight rail**:

- Two large gradient hero cards — Trips **2690** (blue, "Tap for detail"), Freight **₹12,21,75,094** (green, "Net total")
- Two small workflow cards — Checker Pending 0 (amber), Approver Pending 0 (red)
- Then grouped breakdown cards, each with sub-pills: Pending Settlements 310 (Load 142 / Empty 168), Today Bookings 123 (Load 57 / Empty 66 / ₹49,22,956), Yesterday Bookings 173, This Week Bookings 775

The table itself: every column sortable, a **Total row** pinned at the foot, money
right-aligned in Indian format, and **actionable numbers rendered as coloured pills**
that drill through (29, 57745, 168, 142).

### The list / master standard (`vendor`, `vehicle`)

1. **A chip row of workflow states across the top** — All 3956, Checker 0, Approver 0,
   Active 3915 (selected, green ring), Rejected 0, Issue Raised 0, Deactive 0,
   Deleted 41, Altered 0. Each is icon + label + count and is a one-click filter.
   On the vehicle master the same row also carries **Audit Log**, **Lifecycle** and
   **Page Tour** as chips.
2. **The table in a card** with a small title and a **compact icon toolbar**:
   search, refresh, filter, upload (bulk import), add, bolt (quick actions),
   download, fullscreen, settings (gear).
3. **A right rail** with a donut chart (Owned 85% / Hired 15%, Commercial 93.4% / Personal 2.2%)
   and a category breakdown list (Head Office 700, Ranjangaon 4, Hosur 1, Carterpuri 16),
   each row a filter.
4. **Server-side pagination**: page-size select (10 / 25 / 50 / 100 / 500 / 1,000 / 2,000)
   bottom-left, numbered pages with ellipsis (1 2 3 4 5 … 392) bottom-right.

### The three dialogs that carry the app

**Filters** (`50_filters_panel.png`) — one modal, two columns, floating labels, every
filter defaulting to "All Branches" / "All Customers" etc. **Reset** and **Search** at
the top right, Search being the primary. At the bottom, under a DOWNLOAD label:
**CSV · Excel · PDF · Email**. Nothing is fetched until Search is pressed, and the
export always matches what you filtered.

**Rearrange** (`6_col_settings.png`) — the gear. A searchable list of every column with
a drag handle, a show/hide checkbox and an explicit order number, with Reset and a
green Save. Saved per user.

**Add / entry** (`90_entry_form.png`) — a wide modal, not a full page. Back arrow +
title, **Import** and **Next >** at the top right. **Tabs inside the modal**
(Basic Details | Additional Details). A 3-column field grid, floating labels, red
asterisks on required fields, DD/MM/YYYY date fields with a calendar icon, and
per-field action buttons (Registration No. has inline upload/download for the RC).
It is a wizard, not one long form.

### Mobile (390px)

- **A bottom tab bar** — Admin, Ops, Accounts, Tracking — with a **raised centre FAB**.
  This is the primary navigation; the hamburger still exists but is secondary.
- The page header card keeps title + Group By, and the toolbar wraps to a second row
  of thumb-sized buttons.
- On a dashboard the **right rail becomes the page**: hero cards 2-up, breakdown cards
  full width. The table is swapped out behind a view toggle.
- On a master list the status chips become a **2-column swipeable carousel** (dot pager),
  the toolbar icons become large tinted circles, and the table **stays a table** and
  scrolls sideways.
- No horizontal page overflow anywhere (scrollWidth == clientWidth == 390).

### Other shell features

- **Command palette**: Ctrl+Space opens quick navigation / search, ↑ ↓ to move,
  Esc to close. Ctrl+Q opens support.
- **Dark mode** across the whole app.
- **Reports as a gallery** (`96_reports.png`): a grid of illustrated tiles —
  Vehicle Profitability, Hub Report, Toll vs Route Analysis, Driver Take Home,
  Vehicle P&L, Customer 360 Dashboard, Customer Pendencies, Cash Conversion Cycle —
  browsable instead of buried in a menu.
- **Favourites**: user-built groups of pages, on the home.
- **Maker–checker** is visible everywhere: Checker / Approver / Issue Raised / Altered
  are first-class states on every master.

---

## 2. What they get wrong

Not everything there is worth copying.

- **The illustrated AI image tiles** (module cards, report gallery) look impressive on
  a demo and cost real bandwidth on every load. We are on Vercel + Supabase and you have
  explicitly asked to keep egress under control. Icons and colour do the same job for
  a few hundred bytes.
- **Icon-only toolbars.** Eight unlabelled icons in a row (search, refresh, filter,
  upload, add, bolt, download, fullscreen, settings) is guesswork for anyone who is not
  a daily user. Our guards, dispatchers and drivers are not daily users of every page.
- **The mobile master list keeps a wide sideways-scrolling table** — exactly what you
  rejected for our list pages. Their bottom bar also **overlaps the pagination control**
  on that screen, so you cannot reach the page numbers.
- **Their own dark mode is incomplete** — the "Yesterday Bookings" card stays light in
  dark mode on the trips dashboard.
- **Seven modules and 438 routes** with one-group-open accordions. Depth like that is
  what the Favourites panel and the command palette exist to paper over. We have 21
  pages; we should not need either feature for navigation alone.
- **The mobile home is empty** — just "Welcome, Deepak Kaushik" and the bottom bar.
  Our tile home is better.

---

## 3. Side by side with our app

Our shell: `app/static/shell.js` (`SHELL_GROUPS`, 10 groups, 21 EEE-Taxi pages),
tile home + 68px icon rail. Our page standard: the `.pg-*` block in `index.html`.
Our mobile: `eee_mobile.css` under `body.m-on` (≤760px).

| Area | TMS Live | Us today | Verdict |
|---|---|---|---|
| Home | Module image cards + user Favourites | Tile home by group, only pages you may see | **Ours is better.** Keep it. Favourites would help only if we grow past ~30 pages |
| Side navigation | 56px icon rail + accordion drawer | 68px icon rail + flyout, old sidebar hidden | Level. Ours is fine |
| Page header | Icon chip, title, date-range subtitle, inline Group By, toolbar | `.pg-head` — title, `.pg-sub` one line of state, one primary + "i" + "..." menu | Level in intent. **Steal the date-range-as-subtitle** and the inline grouping select |
| Filters | **One modal. Reset + Search. Exports inside it** | `.pg-filters` chips + search inline; "Get data" on 4 pages (Cash Collection, HR Attendance, Driver Revenue, Khata); Download Excel a separate button per page | **They are ahead.** Their modal is the clean form of the rule you set on 17 Dec |
| Column control | Excel-like filter **plus** a Rearrange dialog: show/hide, reorder, **saved per user** | `eee_hr_filter.js` — filter + sort per column, nothing saved, no reorder, no hide | **They are ahead.** Biggest single quality-of-life gap |
| KPI presentation | **Right-hand insight rail**, hero cards + grouped breakdown cards with sub-pills, donut charts | `.pg-stats` — equal cards across the top, each a one-click filter | Different, not worse. **Steal the sub-pill breakdown and the drill-through number pills**; our top-row filter cards are the better interaction |
| Table | Sortable, **Total row at the foot**, drill-through pills, server pagination with page-size select | Sortable, column filters, no foot total on most pages, mostly all-rows-in-browser | **Steal the Total row.** Our in-browser approach is right for our data sizes and your egress rule |
| Entry form | Modal with **tabs + Next wizard**, 3-col grid, inline per-field actions, required asterisks | `rcModal` / `mstRowForm` — sections in one scroll, full-screen on phone | Theirs is better for long forms (vehicle has ~30 fields). **Steal tabs for forms over ~15 fields** |
| Mobile nav | **Bottom tab bar + centre FAB** | Top bar `#mBar` 54px + Back, corner FAB `#mFab` | **They are ahead.** This is the single biggest mobile gap |
| Mobile lists | Tables that scroll sideways | **Cards** (`.pg-list` / `.m-card`), with faces, badges, View/Edit/Delete | **Ours is better.** Do not change |
| Dark mode | Yes, app-wide | No | Gap, low priority |
| Command palette | Ctrl+Space quick nav | No | Gap, low priority at 21 pages |
| Onboarding | "Page Tour" chip per page | "i" button opening `.pg-help` | Level |
| Record history | Audit Log + Lifecycle chips on masters | Partial (settled/debited states, `updated_by`) | Gap, but not a UI problem |
| Consistency | **One standard, applied to all 438 routes** | `pg-*` on ~6 panes and 5 JS modules of ~30 | **This is our actual problem** |

### The honest conclusion

Their app does not look better than ours because of any one component. It looks better
because **every page is the same page**. You started the `pg-*` standard on 16 Dec and
it has reached Uniform & Kit, the vehicle master, the hub gate, branch expenses and the
day report. Cash Pending, Debit Credit, Cash Collection, Driver Hiring, Salary, Challans,
Khata, MIS and Users are still each their own design.

If we add a filter modal, a column manager and a bottom tab bar but leave two-thirds of
the pages off the standard, the app will feel exactly as inconsistent as it does now.
**Finishing the migration is worth more than any new feature on this list** — and every
pattern below should go into the `pg-*` standard itself, so the pages still to be migrated
get it for free rather than being retrofitted twice.

---

## 4. Plan

Three stages. Each change goes into the shared standard first, then the pages follow.

### Stage 1 — upgrade the standard (before migrating more pages)

**1.1 A Filters modal in `pg-*`.** One `pgFilters(id, fields)` helper that renders the
page's filters in a two-column modal with **Reset** and **Search**, and a DOWNLOAD row
at the foot (Excel / CSV / PDF where the page supports it). Nothing fetches until
Search — which is the 17 Dec "Get data" rule, generalised, and keeps egress down by
construction. Replaces the ad-hoc From/To + Get data on Cash Collection, HR Attendance,
Driver Revenue and the Khata book, and gives every page a single place for filters
instead of a second toolbar.

**1.2 Column manager in `eee_hr_filter.js`.** Add show/hide, drag-reorder and a saved
layout per user to the existing Excel-like filter popup. Save to `localStorage` keyed by
table id first; move it to the user row later if you want it to follow people between
devices. Pays off most on MIS (17 desk columns) and the salary sheet.

**1.3 Table foot totals.** A `pg-total` row convention for money and count columns.
Trivial, and it is the thing you look for first on Cash Collection, the Khata book,
the day report and the salary sheet.

**1.4 Breakdown sub-pills on `.pg-stat`.** Let a stat card carry two or three labelled
sub-pills (their "Load 57 / Empty 66 / ₹49,22,956"). Our cards currently carry one
figure plus a `small` line. This is a small CSS + markup addition that makes the
dashboards much denser without a second row of cards.

**1.5 Drill-through number pills.** Where a figure in a table is actionable (pending
settlements, documents missing, cash pending), render it as a coloured pill that applies
the matching filter. We already do one-click filtering from the stat cards; this extends
it into the table.

### Stage 2 — mobile

**2.1 A bottom tab bar.** Replace the lone top bar with a 4-slot bottom bar plus a
centre FAB, driven by `SHELL_GROUPS` and the user's rights — Home, the two or three
groups they use most, and the FAB as the current page's Add. Keep the top bar for the
title and Back. This is the change that will make the app feel like an app on a phone,
and it is the one thing on this list the drivers and guards will notice immediately.

**2.2 Keep our cards.** Do not copy their sideways-scrolling mobile tables. Our
`.pg-list` / `.m-card` pattern is better and you already decided it.

### Stage 3 — finish the migration

Move the remaining pages onto the upgraded standard, in your earlier order of worst
first, one at a time with a screenshot before the next: **Cash Pending → Driver Debit
Credit → Cash Collection → Driver Hiring → Salary → the masters → Challans → Khata →
MIS → Users.** Each lands with the filter modal, the column manager, foot totals and
the bottom bar already in place.

### Deferred, with reasons

- **Dark mode** — real work across ~30 files for a preference nobody has asked for.
- **Command palette** — solves navigation depth we do not have at 21 pages.
- **Favourites / pinned pages** — same.
- **Report gallery** — worth revisiting once we have more than a handful of reports.
- **Illustrated tiles** — no. Egress.
- **Form wizard tabs** — worth it only for the vehicle master and the trip form;
  do it when those two are next touched, not as a sweep.

---

## 5. Housekeeping found on the way

`TMS_USERNAME` / `TMS_PASSWORD` in `.env` are **stale**: `operations.tmslive.in` answers
"User name is invalid." for them, and `TMS_BASE_URL` still points at `pallia.tmslive.in`,
which does not serve that login form at all. The working credentials are the
`TMS_OPS_*` pair added during this session. Worth deciding whether the old keys should be
deleted or corrected — `app/services/tms_automation.py` (the dormant portal-submission
skeleton) still reads the old three.

The login page selectors are now known, if that skeleton is ever revived:
`#user_name`, `#password`, `button[type=submit]`, and the SPA never reaches a
network-idle state, so navigation must use `domcontentloaded` plus a fixed wait.
