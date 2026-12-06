# Flat Finder — End-to-End Build Plan (for Claude Code in VS Code)

Goal: one dark "night map" of every housing society in a city (Gurugram first). You set the smallest bedroom you can live with, BHK, size, amenities and budget, and matching societies light up. Every number links back to its source.

How to use this file: open an empty folder in VS Code, run `claude` in the terminal, and paste the prompts below **one phase at a time**. Check each phase works before you start the next. Copy this file into the project root as `PLAN.md` so Claude can read it.

---

## 0. Architecture at a glance

```
            ┌──────────────── Python data pipeline (offline, run on your PC) ────────────────┐
 Sources →  │ listings → societies.json → OSM footprints → floor-plan OCR → bedroom sizes →  │ → data/*.json
            │ prices/rents → status (bright/amber/faint/dark inputs) → build_site_data.py    │
            └────────────────────────────────────────────────────────────────────────────────┘
                                                   ↓
            ┌──────────── Static web app (Vite + TypeScript + MapLibre GL + deck.gl) ───────┐
            │ night map · 3D extruded towers · filter panel · society card · counts         │
            └────────────────────────────────────────────────────────────────────────────────┘
                                                   ↓
                         Cloudflare Pages / GitHub Pages (free static hosting)
```

**Stack**
| Layer | Choice | Why |
|---|---|---|
| Pipeline | Python 3.12, `requests`, `httpx`, `pandas`, `shapely`, `pydantic` | Simple, scriptable |
| OCR (Windows) | `rapidocr-onnxruntime` or Tesseract (the video used macOS Vision, which isn't available on Windows) | Free, runs on your PC |
| Vision cross-check | Claude API (`claude-sonnet-5-5`), vision + structured JSON output (stands in for the "Jev" model from the video) | Reads plan images when OCR is unsure |
| Footprints | OpenStreetMap via Overpass API | Free building outlines |
| Frontend | Vite + TypeScript, MapLibre GL JS, deck.gl `PolygonLayer` (extruded) | Free and fast, with 3D towers |
| Basemap | A free dark style (e.g. OpenFreeMap "dark"), or your own style built on OSM vector tiles | No API key needed |
| Hosting | Cloudflare Pages | Free, with `*.pages.dev` URLs |

**Data rules (copied from the original README; keep them):**
- Every number has a `source` (URL + page, or the listing ID).
- Shapes are only for display; **numbers are never estimated** unless they're marked `~` with the working shown.
- Four bedroom-size sources, most trusted first: `hand` > `plan_ocr` > `brochure_ocr` > `vision_model`.
- Bedrooms under 8 ft wide count as mis-pairings and are dropped. 3D renders that have no printed sizes are skipped.
- A society's status for your search:
  - **Bright**: every unit of the chosen BHK passes.
  - **Amber (likely)**: the rooms read so far pass, but not every bedroom has been read, or the only source is the vision model or a brochure.
  - **Faint outline**: no room sizes yet.
  - **Dark**: fails.

> ⚠️ **Data source caveat:** Magicbricks, 99acres and similar sites have Terms of Service that may forbid scraping. Check them first, keep request rates low and cache everything, or use their official/partner APIs. HRERA (haryanarera.gov.in) documents are public filings.

---

## Folder layout (Claude builds this in Phase 1)

```
flat-finder/
  PLAN.md  CLAUDE.md  README.md
  pipeline/
    config.py            # city bbox, rate limits, paths
    models.py            # pydantic: Society, Unit, Room, PriceStat, Source
    fetch_listings.py    # projects + live sale/rent listings
    fetch_osm.py         # building footprints (Overpass)
    match_footprints.py  # society ↔ OSM polygons; fallback "approximate shape"
    fetch_docs.py        # brochures + HRERA approved plans (PDF/images)
    plan_ocr.py          # OCR floor plans → (room label, WxL) pairs
    brochure_ocr.py      # OCR brochure pages
    hrera.py             # HRERA search + download
    vision_reader.py     # Claude vision cross-check / fallback
    hand_checked.csv     # rooms you verified by hand (page cited)
    resolve_rooms.py     # merge sources by trust, apply 8-ft rule, 2-inch agreement
    prices.py            # medians/ranges/counts; ~estimates via rental yield
    build_site_data.py   # → web/public/data/*.json (+ geojson)
  data/raw/ data/cache/ data/interim/   (gitignored)
  web/
    index.html  src/main.ts  src/map.ts  src/filters.ts  src/card.ts  src/status.ts
    public/data/societies.json  public/data/footprints.geojson
  tests/
```

---

## Phase 1: Project setup
**Prompt to Claude Code:**
```
Read PLAN.md. Set up the flat-finder repo exactly as in "Folder layout": git init, a Python venv with
requirements.txt (requests, httpx, pandas, shapely, pydantic, pytest, rapidocr-onnxruntime, pymupdf, anthropic, tqdm),
and a Vite + TypeScript app in web/ with maplibre-gl and deck.gl. Add .gitignore (data/raw, data/cache, .env, node_modules, .venv).
Write a CLAUDE.md with project conventions: every number carries a Source; never invent data; cache all HTTP;
Windows paths; run tests with pytest. Create pipeline/models.py with pydantic models:
Source(kind: hand|plan_ocr|brochure_ocr|vision_model|listing|osm, url, page, note),
Room(label, width_in, length_in, source), Unit(bhk, carpet_sqft, rooms[], source, complete: bool),
Society(id, name, sector, lat, lon, builder, towers, amenities[], units[], prices{}, footprint_ids[], approx_shape: bool).
Commit.
```
✅ Done when: `npm run dev` shows a blank page, `pytest` runs, and the first commit exists.

## Phase 2: Society list for Gurugram
```
Implement pipeline/fetch_listings.py: build a list of Gurugram housing projects (target ~2,700) with name, sector,
builder, lat/lon, BHK configs, carpet areas, amenities, project URL. Respect robots.txt/ToS, add 1–2s delays,
cache every response under data/cache keyed by URL hash, and make it resumable. Write data/interim/societies.json.
Add a --limit flag so I can test with 20 projects first. Add tests for parsing using saved HTML fixtures.
```
✅ Done when: `python -m pipeline.fetch_listings --limit 20` produces 20 valid societies.

## Phase 3: Building footprints (OSM)
```
Implement pipeline/fetch_osm.py: query Overpass for all building=* and landuse=residential polygons inside the Gurugram
bbox (tile the bbox to avoid timeouts, cache results). Implement match_footprints.py: match each society to OSM polygons
by name similarity + distance (<300m) + residential landuse containment. If none match, generate N approximate square
towers from the listed tower count around the society point and set approx_shape=true. Store building:levels/height
when present, else estimate floors for display only. Output data/interim/footprints.geojson.
```
✅ Done when: most societies have polygons, and the unmatched ones show up as approximate towers.

## Phase 4: Web map v1 (look and feel)
```
Build the web app: full-screen dark MapLibre map centred on Gurugram, sector boundaries/labels, and a deck.gl
PolygonLayer of footprints extruded by height. Left panel: "FLAT FINDER · GURUGRAM", heading "Find the flat that fits.",
search box (society, developer or sector), Buy/Rent toggle, Type (Apartments, Builder floors, Villas, Plots), BHK 1–5+,
smallest bedroom slider (ft × ft), budget slider, amenities chips, and a live count of matching societies at the bottom.
Top bar: Guide, Replay, Tour, Research log, Hide panels. Load web/public/data/*.json. Night-map styling: glowing amber
#f5c86b for matches, dim for non-matches. Keep it fast with 3,000+ societies.
```
✅ Done when: the map renders all footprints and the panel controls update the count live.

## Phase 5: Floor-plan documents
```
Implement fetch_docs.py and hrera.py: for each society, collect floor-plan images and brochure PDFs from the project
page, plus HRERA "approved building plans" from the Haryana RERA site. Save under data/raw/docs/<society_id>/ with a
manifest.json (url, page, type). Rate-limit and cache. Convert PDF pages to PNG at 200 dpi with PyMuPDF.
```

## Phase 6: Reading bedroom sizes (the core)
```
Implement plan_ocr.py using rapidocr: detect every dimension string (formats like 10'6" x 12'0", 3.2 x 3.6 m,
10'-6"X12'-0"), detect room labels (BEDROOM, BED, M.BED, MBR, BR, KIDS, GUEST, LIVING, KITCHEN, TOILET...), and pair each
dimension with its nearest label by bounding-box geometry. Normalise to inches. Per unit, keep bedrooms only, drop any
under 8 ft wide (mis-pairing), skip images with no printed sizes (3D renders). Implement brochure_ocr.py with the same
reader on brochure pages; mark units from brochures/HRERA as complete=false because a page may hold two plans.
Write unit tests with 10 sample plan images I'll put in tests/fixtures/plans/ plus their expected answers in a CSV.
```
```
Implement vision_reader.py with the Anthropic SDK (model claude-sonnet-5-5, key from .env ANTHROPIC_API_KEY): send the
plan image and ask for strict JSON {units:[{bhk, bedrooms:[{label,width_in,length_in}]}], has_printed_sizes: bool}.
Use it (a) as a cross-check where OCR exists: both must agree within 2 inches, otherwise flag it, and (b) as a fallback
where OCR fails. A vision-only reading can never give more than "likely". Cache responses by image hash. Add a
--budget-usd cap.
```
```
Implement resolve_rooms.py: merge hand_checked.csv > plan_ocr > brochure_ocr > vision_model per unit, record which
source each room came from, and write data/interim/rooms.json plus a research_log.md of conflicts and skips.
```
✅ Done when: OCR scores at least 90% on your fixtures and every room records its source.

## Phase 7: Buy / rent prices
```
Implement prices.py: from live sale and rent listings, compute per society × BHK the median, range and count for buy
price and monthly rent. Measure rental yield on society/BHK pairs that have both (report the pair count and the
log-price vs log-rent correlation). Where a society lacks listings, estimate rent from price (or price from rent) using
the locality yield, mark it "~", and store the working shown in the card.
```

## Phase 8: Matching logic + society card
```
Implement web/src/status.ts: given filters, classify each society as bright / amber / faint / dark exactly per PLAN.md
"Data rules". Unit tests with vitest. Build card.ts: clicking a tower opens a right-side card: name, sector, builder,
score, configs with carpet sqft and each bedroom size + a source badge (hand / OCR / brochure / vision) linking to the
document URL and page, buy/rent stats (with ~ estimates explained), amenities, "approximate shape" note, Google Maps link.
Camera flies to the society in 3D.
```
✅ Done when: the colours and the count change correctly as you move the smallest-bedroom slider.

## Phase 9: Polish
```
Add: "Load my search" preset (saved in localStorage + shareable URL params), Guide modal (how colours work),
guided Tour, Replay (animate societies lighting up), Research log page rendering research_log.md, mobile layout,
loading skeletons, and the "Every number links to where it came from" footer. Lighthouse performance >90.
```

## Phase 10: Build, test, deploy
```
Add pipeline/run_all.py that runs every stage in order with --limit and --city flags. Add a GitHub Actions workflow
for the web app: lint, vitest, then build. Write README.md (what it is, colour meanings, how bedroom sizes are read,
buy/rent method, data sources and caveats). Deploy web/dist to Cloudflare Pages and give me the exact steps.
```

---

## Suggested order and timeline
| Day | Phases |
|---|---|
| 1 | 1–2 (setup + 20 societies) |
| 2 | 3–4 (footprints + the map looks right) |
| 3–4 | 5–6 (documents + OCR, the hardest part; most of the iteration happens here) |
| 5 | 7–8 (prices + matching + card) |
| 6 | 9–10 (polish + deploy) |

## Tips for driving Claude Code
- Start each session with: `Read PLAN.md and CLAUDE.md, then do Phase N.`
- Run every pipeline stage with `--limit 20` first, then scale up.
- After each phase: `Run the tests and show me what's left from Phase N`, then commit.
- Hand-check about 20 societies into `hand_checked.csv`. That becomes your ground truth for scoring OCR.
- Keep your API key in `.env` only, never in code.
- Once Gurugram works, adding a new city only means a new bbox and new sources in `config.py`.
