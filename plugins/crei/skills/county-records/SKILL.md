---
name: county-records
description: >
  Use when the user wants motivated-seller or distressed-property leads,
  pre-foreclosure records, lis pendens filings, HOA/condo lien cases, tax
  deeds, county official-records searches, or a scored/ranked lead list for a
  county. Trigger on: "find motivated sellers", "pull pre-foreclosures",
  "lis pendens in <county>", "distressed leads", "who's getting foreclosed",
  "HOA lien cases", "score these leads".
compatibility: >
  Requires (1) a real Chrome browser driven by Claude (Claude in Chrome or
  equivalent) on a residential connection — county portals and appraiser sites
  may block datacenter IPs; and (2) a Python 3 code-execution environment for
  the bundled scripts (stdlib only, no pip installs).
---

# County Records — Motivated-Seller Lead Pipeline

## What this does

Pulls fresh distress filings (lis pendens and similar) from a county's official
records portal, parses each record's legal description into a parcel ID, joins
county appraiser ownership data, and produces a **tiered, explainable lead
list**. Each lead gets two independent scores — a **Motivation** score (how
badly the owner needs to sell, knowable from the filing + owner profile) and an
**Equity** deal-margin proxy (measured from the appraiser data, blank when the
join refuses) — and an **A/B/C/D tier** from the two. Every score is a sum of
named contributions from `config/scoring.json`; "why is this an A?" always has
an exact answer.

**Hard boundaries — never violate:**
- Produce the list and STOP. Never contact, skip-trace, or solicit property
  owners, and never build output designed for automated outreach.
- Never create accounts, log in with stored credentials, or enter payment on
  any county site. If a portal requires login, tell the user and stop.
- Records name individuals in financial distress. Keep all pulled files in the
  working session; never commit them to a repo or paste them into chat beyond
  the summary the user asked for.

## Pipeline at a glance

| Stage | Where | What |
|---|---|---|
| 0. Route | — | Find the county in `config/counties.json`; unknown → vendor router |
| 1. Pull | Browser | Acclaim portal → doc-type search → CSV export |
| 2. Parse | Python | `run_pipeline.py parse` → parcel IDs (or lookup list) + review file |
| 2b. Lookup | Browser+Python | `joinStrategy: subdivision-lookup` counties only: appraiser sub search → `run_pipeline.py match` |
| 3. Enrich | Browser | Fetch each parcel's appraiser record → normalized contract |
| 4. Score | Python | `run_pipeline.py score` → ranked CSV/JSON + summary |

The county's `joinStrategy` decides how a record becomes a parcel ID:
**`construct`** (e.g. Brevard) builds the ID from the legal description string;
**`subdivision-lookup`** (e.g. Pinellas) searches the appraiser by subdivision
NAME and matches block/lot; **`owner-lookup`** (e.g. Highlands) searches the
appraiser by the DEFENDANT'S NAME and accepts a parcel only when its legal
description cross-checks against the recorded lot/block/subdivision. All three
are live-verified; the county entry says which applies.

Scripts live at `${CLAUDE_SKILL_DIR}/scripts/`, configs at
`${CLAUDE_SKILL_DIR}/config/`. Work in a scratch directory; suggested layout:
`work/raw.csv`, `work/parsed.json`, `work/review.csv`, `work/parcels.json`,
`work/leads.csv`.

## Stage 0 — Classify the record system, then route

Never assume which record system a county runs — **classify it, then route.**

Look up the county in `config/counties.json`:

- **Found, `"verified": true`** → follow its entry (base URL, doc-type codes,
  join strategy). Proceed to Stage 1. If the portal doesn't match what the
  config describes (counties migrate vendors), fall through to classification.
- **Found, `"verified": false`** → the portal flow works but the parcel join
  is unverified there. Tell the user leads will ship without appraiser
  enrichment unless you verify 3 real parcel joins first (procedure in
  `references/acclaim.md` § Verifying a new county). To map an unverified or
  unmapped county's appraiser join from scratch — which platform, which
  strategy, the cross-check discipline — follow
  **`references/appraiser-bootstrap.md`**.
- **Not found** → run the full classification in
  `references/vendor-router.md`: fingerprint the VENDOR (Acclaim classic /
  Acclaim v2 / Tyler / custom), detect the ACCESS REGIME (open vs gated —
  per deployment, never per vendor), then classify the DATA CAPABILITY from a
  small test pull — the CSV's legal-field content tells you which parser
  style and join strategy apply (`str-subid` → construct, `name-based` →
  subdivision-lookup, `case-comments` → owner-lookup, empty → pull-only).
  Record the new county in `config/counties.json` as unverified, and tell
  the user what was classified and what that means for their leads.

Hard rules regardless of classification outcome: gated portals mean the user
logs in themselves or we stop — never register or pay; unknown vendors mean
"not supported yet," said plainly, never improvised scraping of a system this
skill has no map for.

## Stage 1 — Pull the records (browser)

Follow the county's `vendor` entry to its verified handler:

- **`acclaim` / `acclaim-v2`** → `references/acclaim.md`
- **`landmark`** → `references/landmark.md` (disclaimer modal per session;
  doc type set via a picker, never typed. **Regime is per-deployment:** FL
  (Palm Beach) has an on-form **reCAPTCHA** — user clicks, you submit
  immediately — and an **XLSX export** with **pre-parsed legal columns**
  (`xlsx_to_csv.py`). **GA (DeKalb) has NO reCAPTCHA** (fully open) and
  **labeled legals embedding a direct parcel** (`legalStyle: ga-landmark`,
  join = direct-parcel on the county tax site). Read the county entry.)
- **`newvision`** → `references/newvision.md` (BrowserView SPA, no CAPTCHA;
  results are one row PER PARTY — `*` marks the plaintiff; ingest via the
  **Print Results** page saved as text, then
  `python ${CLAUDE_SKILL_DIR}/scripts/newvision_tsv_to_csv.py print.tsv raw.csv`;
  no case numbers in the data. NOT the ClickOnce "SearchNG" variant — that
  one is unautomatable.)
- **`tyler-selfservice`** → `references/tyler-selfservice.md` (Tyler's
  current `/ssweb` product; reCAPTCHA gates the entry disclaimer — one user
  click per session; Advanced Document Search has stable field IDs; native
  **Export as CSV**, then
  `python ${CLAUDE_SKILL_DIR}/scripts/tylerss_csv_to_csv.py SearchResults.CSV raw.csv`;
  labeled-token legals; timeshares → review. Open Tyler deployments exist —
  don't assume Tyler means gated.)
- **`govos`** → `references/govos.md` (GovOS Cloud Search SPA at
  `{county}.{st}.publicsearch.us` — Texas majors; no CAPTCHA, no disclaimer;
  Advanced Search with a live doc-type picker; results URL is a constructible
  GET; **the Export button is login-gated — ingest by transcribing the
  results grid**, which carries full labeled-token legals; Grantee = the
  lead; no case numbers in the data.)
- **`aumentum`** → `references/aumentum.md` (Harris "Aumentum Recorder Public
  Access" ASP.NET, `/RealEstate/` paths; open, no CAPTCHA; doc types are a
  checkbox list; ingest by transcribing the results grid; parties tagged
  `[R]` plaintiff / `[E]` defendant=lead; subdivision-first legals reuse
  `name-based-subfirst`; `PIN {digits}` legals are direct parcels via
  directFormat; no case numbers. Verified FL only — TX deployments differ.)

### CAPTCHA policy (applies everywhere)

A CAPTCHA that the site officially presents (Landmark's on-form reCAPTCHA,
Lee's Akamai interstitial) is completed **by the user** — tell them exactly
what to click and continue once they confirm. That is the site's intended
flow for humans, and the human is present. What is NEVER done: solving or
automating a CAPTCHA yourself, scripting around it, or replaying tokens.
CAPTCHA tokens are single-use — have the form fully valid before the user
clicks, and submit immediately after.

### Acclaim flow summary (details in references/acclaim.md)

1. Load the county's landing page; **discover the base path** from where the
   search tiles link (`/AcclaimWeb/...` on some counties, domain root on
   others — never hardcode).
2. Accept the disclaimer ("I accept the conditions above.").
3. Read the **released-through date** from the banner. Cap the search range at
   it — querying past it returns silently empty results.
4. Open Document Type search. Enumerate lis pendens codes by typing `LIS` into
   the autocomplete and reading the options (e.g. Brevard: `LP`, `LP1`).
   **The autocomplete REPLACES the selection instead of adding** — verify the
   input shows exactly what you intend; run multiple codes as separate
   searches if needed.
5. Set the date range **by typing into the date fields** (setting values via
   JavaScript does not register with the widget), then Search.
6. Confirm results loaded, then click the **Export to CSV** button on the
   results grid (equivalently: navigate to `Search/ExportCsv` relative to the
   base path in the same session — the browser downloads the file). Judge
   success by the downloaded file's content, not by HTTP status or error
   noise. Zero results with codes-you-verified is legitimate (try a wider
   window), not an error.
7. Get the CSV into the working directory. In Cowork the download lands in the
   user's Downloads folder — ask the user to attach it to the session if you
   cannot read it directly. Do not proceed on a partial grid scrape when the
   export exists.

**Politeness rules (county government servers):** serial requests only, 2–3s
between actions, never re-pull data you already have this session, stop and
report rather than retry-loop on repeated errors.

## Stage 2 — Parse legal descriptions

```
python ${CLAUDE_SKILL_DIR}/scripts/run_pipeline.py parse \
    --csv work/raw.csv --county brevard-fl --out work/
```

Writes `work/parsed.json`, `work/review.csv` (records that could not be
parsed — condo/timeshare units, metes-and-bounds, unexpected tokens — and
records whose defendant is a lender, see below), and the
Stage-3 worklist: `parcel_ids.txt` for construct counties, `lookups.txt`
(subdivision names) for lookup counties. **Review rows are never dropped**;
mention their count and reasons to the user. Condo-heavy counties legitimately
send many rows to review; the script only warns when >30% fail for
*unexpected* reasons — if it warns, stop and investigate.

**`lender_is_defendant`**: an individual is suing a lender (quiet title, a
disputed foreclosure), so the defendant is the creditor and not a distressed
owner. The row parsed fine; it goes to review because the defendant is not a
lead. The check honors the county's `partyRoles` and is skipped where parties
are undifferentiated.

### Stage 2b — subdivision lookup (lookup counties only)

For each name in `lookups.txt`, run the appraiser's subdivision/sub-condo
search in the browser (Pinellas: Quick Search → "Sub/Condo" mode). **Recorded
names may be word-reordered vs the appraiser's names** ("EDGEWATER SECTION OF
SHORE ACRES" is filed as "SHORE ACRES EDGEWATER SEC") — if a name returns
nothing, try reordered/shortened variants; that judgment is yours. Save all
result rows as `work/subdivisions.json`:
`{ "<name as it appears in lookups.txt>": [{"pid": "...", "legal": "..."}] }`
— then:

```
python ${CLAUDE_SKILL_DIR}/scripts/run_pipeline.py match \
    --parsed work/parsed.json --subdivisions work/subdivisions.json --out work/
```

Matching is strict (exact lot token + block agreement + exactly one
candidate); unmatched records ship unenriched rather than mis-joined.

### Stage 2c — owner lookup (owner-lookup counties only)

For each name in `work/owners.txt`, search the appraiser by the defendant's
name (Highlands: `https://www.hcpao.org/Search?id=<name>`). For each candidate
parcel, open its detail page and **cross-check the legal description** against
the record's lot/block/subdivision (names may be abbreviated differently —
"SUN'N LAKES EST SEB UNIT 12" vs "SUN N LAKE EST OF SEBRING UNIT 12" — the
LOT and BLK numbers are the reliable anchors). Accept only a match where lot
and block agree; zero or ambiguous candidates ship unenriched. Because you're
already on the accepted parcel's detail page, record its normalized parcel
contract (Stage 3) immediately, keyed by the record's **InstrumentNumber** in
`work/parcels.json` — owner-lookup records have no parcel ID until this step.

## Stage 3 — Enrich from the appraiser (browser)

For each parcel ID in `work/parcel_ids.txt`, fetch the county appraiser
record per the `appraiser` entry in `counties.json` and record it in the
**normalized parcel contract** — the shape `enrich.py` consumes for every
county:

```json
{"siteAddress": "…", "owner": "…",
 "mailingAddress": {"addr1": "…", "city": "…", "state": "…", "isForeign": false},
 "saleInfo": "MM/DD/YYYY …", "propertyUse": {"description": "…"},
 "marketValue": "…", "totalBaseArea": 1455}
```

`totalBaseArea` is the building area in square feet. Include it whenever the
appraiser shows one, and record `0` when the appraiser shows zero. Leave the
key out when the appraiser shows no building area at all: missing means
unknown, and only a reported zero raises the `possible_no_structure` flag.

- **Brevard (JSON API):** navigate to
  `https://www.bcpao.us/api/v1/search?parcel=<id>` (read the account number
  and `totalBaseArea`), then `https://www.bcpao.us/api/v1/account/<account>` —
  the response already IS the contract shape (a superset). Add the search
  row's `totalBaseArea` to the saved record.
- **Pinellas (page-read):** open
  `https://www.pcpao.gov/property-details?s=<strap>` — the strap is the
  parcel ID with its first three segments REVERSED, then concatenated without
  dashes (verified: `28-30-16-71496-001-0040` → `163028714960010040`); the
  subdivision search results also link each parcel's details page directly.
  Read Owner Name,
  Site Address, Mailing Address, most recent sale date, and Property Use off
  the page into the contract yourself.

Serial navigation, ~1–2s apart.

Collect results into `work/parcels.json` as `{ "<parcelID>": <account JSON> }`.
**Only an exact single match (`totalCount: 1`) counts.** Zero matches OR
multiple matches (e.g. a subdivided lot — `…-85` matching 85, 85.01, 85.02…,
common when the legal description has a `BEG @`/`FROM` partial-lot fragment)
go in as `null` — the scorer ships those leads unenriched and flagged rather
than risking a wrong join.

## Stage 4 — Score

```
python ${CLAUDE_SKILL_DIR}/scripts/run_pipeline.py score \
    --parsed work/parsed.json --parcels work/parcels.json \
    --county brevard-fl --out work/
```

Writes `work/leads.csv` + `work/leads.json` (sorted by tier, then motivation;
one row per lead) and `work/summary.md`. Each lead carries two scores and a
tier:

- **Motivation (0-100)** — call-order priority from the filing + owner profile,
  so it's present on *every* lead, even unenriched ones. Distress **type** is
  read from the plaintiff name (`ASSOCIATION` / `LENDER` / `GOVERNMENT` /
  `INDIVIDUAL`, honoring the county's `partyRoles`), which works on every vendor
  including case-number-less GovOS — it replaces the old case-number-only
  `cc_case` signal. A confidence-graded **family/divorce** detector, owner
  **occupancy** (homestead), recency, and tenure modulate it. **Institutional**
  owners (REITs/funds, or any entity on a commercial-use parcel) are floored
  to ~0 and flagged. A named person is `INDIVIDUAL` even on a commercial
  parcel, unless that parcel is valued at $1.5M or more.
- **Equity (0-100 + confidence)** — a deal-margin *proxy* from CAD evidence
  (Save-Our-Homes cap-gap, appreciation vs last sale, tenure); **no lien
  balance exists in the data, so no dollar-equity figure is invented.** Blank
  with `equity_confidence = NONE` when the lead is unenriched. The last sale
  is the most recent one of at least `minSalePrice` ($1,000), so a $100
  quit-claim is not read as the purchase price. A property worth less than
  that price is capped at `belowPurchaseCap` (40), below the high-equity line.
- **Tier** — `A` (motivated + equity-confirmed), `A_UNVERIFIED` (motivated but
  unenriched — verify equity, don't bury), `B` (one axis strong), `C`
  (middling), `D` (weak / institutional).

The `flags` column carries cautions that move no score. Today there is one:
`possible_no_structure` — the appraiser reports a building area of zero on a
parcel that is not classed as vacant land, so the house may be gone. Tell the
user about every flagged lead you present.

Weights, plaintiff priors, and tier thresholds all live in
`config/scoring.json` — the user may edit them; never hardcode. Present the
summary and top tiers; offer the CSV as the deliverable.

## Error handling

| Situation | Action |
|---|---|
| Portal bounces to login | Gated deployment — tell the user, stop. Never register or pay. |
| CAPTCHA / bot challenge | Ask the user to complete it (see CAPTCHA policy); if no user is available or it keeps re-firing, stop and report. Never bypass. |
| "Invalid Captcha" after submit | The single-use token was burned (usually by a form-validation error). Fix the form, ask the user to click again. |
| Doc-type autocomplete shows no lis pendens option | Enumerate what IS offered; ask the user which distress doc types to pull. |
| Zero results in window | Legitimate — released-through lag or quiet week. Widen the window within the banner date. |
| Export returns error page instead of CSV | Retry once after 3s; then fall back to paging `Search/GridResults` (see references). |
| >30% of rows in review file | Stop; county format likely differs — re-verify before shipping leads. |
| Appraiser API unreachable / blocked | Ship leads unenriched (distress signals only) and say so. |
