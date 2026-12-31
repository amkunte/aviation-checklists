# AGENTS.md — Aviation Checklists (`amkunte/aviation-checklists`)

Instructions for `agy` CLI (`abhi-mini`) when authoring, updating, or auditing aircraft checklists in this repository.

## 1. Repository & Tooling
- **Repo:** `github.com/amkunte/aviation-checklists` (fork of `alexnj/aviation-checklists`)
- **Local workspace:** `/Users/abhi-mini/Code/aviation-checklists`
- **Authoring schema:** [EFIS editor](https://rdamazio.github.io/efis-editor/) (`rdamazio/efis-editor` `checklist.proto`), pinned in [`.github/workflows/build.yml`](.github/workflows/build.yml) to commit `995a2ef` (2026-06-04)
- **Compiler action:** `alexnj/aviation-checklist-compiler-action`, pinned to commit `914036e` (2026-02-03)
- **Release action:** `softprops/action-gh-release` v2.6.2 (pinned to `3bb1273`)
- **Local CLI tools:**
  - `git` and `/opt/homebrew/bin/gh` (use `/opt/homebrew/bin/gh` directly to use macOS Keychain auth as `amkunte` and avoid plugin shim TLS errors)
  - `/opt/homebrew/bin/pdftoppm` (`poppler`) and `/opt/homebrew/bin/tesseract` for PDF rendering + OCR
  - `python3 scripts/validate.py` (stdlib EFIS Protobuf JSON + house-style validator; unit tests via `python3 -m unittest discover -s tests -v`)

## 2. Folder & File Rules
- **Layout:** `checklists/<Make>/<Model>/<TAIL>.json` (exact 3-level relative path under `checklists/`).
- **NO spaces in any folder or file name.** Always use hyphens (e.g., `checklists/Piper/Archer-II/N5525V.json`, `checklists/Mooney/M20J/N5772R.json`). GitHub converts spaces in uploaded release assets to dots, which breaks the release markdown download table.
- **JSON only in git.** Never commit `.fmd`, PDF, or temporary OCR/test files under `checklists/`. GitHub Actions compiles ForeFlight (`.fmd`), Garmin, Dynon, GRT, and kneeboard PDF artifacts automatically on PRs and pushes to `main`.
- **Never edit a base checklist in place.** Copy the closest reference tail into the new target folder first:
  - `checklists/Piper/Archer-II/N5525V.json` — Piper Archers and fixed-gear low-wing aircraft
  - `checklists/Mooney/M20J/N5772R.json` — Mooney M20J and retractable / constant-speed low-wing aircraft
  - `checklists/Cessna/182Q/N100FP.json` — Cessna 182 / high-wing aircraft and Piper/Cessna walkaround structure

## 3. Phase A — Intake Checklist
Before drafting a new aircraft checklist, confirm all five inputs with the pilot:
1. **Aircraft identity:** Year, Make, Model, Tail number (`<Make>/<Model>/<TAIL>.json`), and closest base checklist (`N5525V`, `N5772R`, or `N100FP`).
2. **Source documents:** Exact paths to the aircraft POH/AFM PDF and Flying Particles (or club) checkout sheet / equipment supplement.
3. **Installed equipment:** Autopilot model (or none), fuel injection vs. carbureted, constant-speed prop / cowl flaps / retractable gear, annunciators, and avionics master arrangement.
4. **GoPro `ON` placement:** Confirm whether `GoPro Recording: ON` belongs in *Clear for Takeoff* (`N5525V` / `N5772R` split flow) or at the end of *Before Takeoff* (`N100FP` single flow).

## 4. Phase B — Transcription & Dual-Pass Safety Rules
- **Render + OCR into scratch (never inside the repo):** For scanned or image-based PDFs, export 300-DPI grayscale PNG pages into the `agy` session `scratch/` folder using `pdftoppm`, then run `tesseract` across the pages:
  ```bash
  /opt/homebrew/bin/pdftoppm -png -r 300 -gray /path/to/source.pdf "$SCRATCH_DIR/page"
  for img in "$SCRATCH_DIR"/page-*.png; do
    /opt/homebrew/bin/tesseract "$img" "${img%.png}" --psm 6
  done
  ```
- **Never trust raw OCR for numbers.** Visually inspect the source PDF / rendered PNG pages with `agy`'s `read_file` tool (`MediaResolution: "high"`) for every speed (KIAS vs. MPH), RPM/MP setting, weight, CG/moment, fuel total/usable/tab quantity, oil min/max, tire pressure, and electrical/vacuum limit.
- **Mandatory independent second pass:** Before finalizing the JSON, invoke a fresh `research` subagent (`invoke_subagent` with `TypeName: "research"`) to audit every numeric value, memory item, and Abnormal/Emergency checklist in the drafted JSON directly against the source page images/PDFs. Fix every discrepancy found.
- **Flag POH vs. club checkout disagreements explicitly.** Present a comparison table showing both values and source page numbers so the pilot makes the call. Never pick one silently.

## 5. Phase C & D — House Style, Required Items & Local Validation
- **Group categories (ForeFlight tabs):** Every group must set lowercase `"category"` to `"normal"`, `"abnormal"`, or `"emergency"` (`checklist.proto` `ChecklistGroup.Category`).
- **Standard Normal flow order:**
  `Preflight Inspection` → `Before Starting Engine` (or `Before Starting`) → `Normal Start` / `Engine Start` → `Before Taxi` → `Taxiing` / `Taxi` → `Ground Check` / `Runup` → `Before Takeoff` (→ optional `Clear for Takeoff`) → `Takeoff` → `After Takeoff/Climb` / `Climb` → `Cruising` / `Cruise` → `Descent` / `Approach` → `Before Landing` → `Landing` / `Go Around` → `After Landing` → `Shutdown` → `Securing` → `Aircraft Data`, followed by `Abnormal Procedures` and `Emergency Procedures` groups.
- **EFIS item types (`checklist.proto`):**
  `ITEM_CHALLENGE`, `ITEM_CHALLENGE_RESPONSE`, `ITEM_TITLE`, `ITEM_PLAINTEXT`, `ITEM_WARNING`, `ITEM_CAUTION`, `ITEM_NOTE`, `ITEM_SPACE`.
  - Use check items (`ITEM_CHALLENGE_RESPONSE` with non-empty `expectation`, or `ITEM_CHALLENGE`) for anything the pilot must act on or confirm.
  - One action and one response per line. Never bury emergency procedures inside normal flow.
- **Required standard items in every house-style checklist:**
  - **Before Starting (`Before Starting Engine` / `Before Starting`):**
    - `Preflight Inspection` → `COMPLETE`
    - `Passenger Briefing` → `COMPLETE`
    - `Foreflight & Recorders` (`ITEM_TITLE`, `centered: true`): `Sentry On` (`CHECK`), `Foreflight Devices` (`CONNECTED`), `Foreflight Track Recording` (`ON`), `Audio Recorder` (`ON`), `GoPro Recorder` (`Mounted`).
  - **Before Taxi:** Include `Headset ANR` → `ON` (plus Intercom, ATIS, Altimeter, HI/DG, Compass Deviation Card, double-check Flaps Retracted, Ground `CONTACT`).
  - **Before Takeoff (and optional `Clear for Takeoff`):** `Sentry` (`CONFIRM TRAFFIC`), `Navigation` (`SET`), `Frequencies` (`SET`), `Autopilot` (`OFF` — include **only** if aircraft is autopilot-equipped), `Tower` (`CONTACT`), `USEFUL SPEEDS TO REMEMBER` block, and `GoPro Recording` → `ON`.
  - **Before Landing:** `GUMPS CHECK` (`ITEM_TITLE`) followed by five `ITEM_CHALLENGE_RESPONSE` check items (`Gas`, `Undercarriage`, `Mixture`, `Propeller`, `Seat Belts`) — never plain text.
  - **After Landing:** `GoPro Recording` → `OFF` and `Audio Recorder` → `OFF`.
  - **Securing:** `Flight Plan` → `CLOSE` and `PERSONAL ITEMS` (`ITEM_TITLE`, `centered: true`) with `REMOVE` check items for `GoPro`, `Audio Recorder`, `SENTRY`, `iPad and Mount`, `Headset`, `Kneepad`, and `VLD / Foggles`.
- **Local validation gate (run before every commit):**
  ```bash
  python3 scripts/validate.py checklists/<Make>/<Model>/<TAIL>.json
  python3 scripts/validate.py
  python3 -m unittest discover -s tests -v
  ```

## 6. Phase E & F — Git, PR & Release Verification
1. **Branch:** Create a dedicated feature branch (`checklist/<tail>-YYYY-MM-DD` or `fixes-YYYY-MM-DD`). Never push directly to `main`.
2. **Verify scope:** Run `git status -sb` and `git diff --stat` to confirm only intended files changed and no temporary artifacts exist under `checklists/`.
3. **Commit:** Use conventional commit messages (`feat: add <Year Make Model> <TAIL> checklist`, `fix: ...`, `docs: ...`).
4. **Push & open PR:** Write the PR description (including sources used, any pilot-resolved POH vs. club differences, and validation summary) to a scratch markdown file and open the PR via `/opt/homebrew/bin/gh`:
   ```bash
   git push -u origin "$(git branch --show-current)"
   /opt/homebrew/bin/gh pr create \
     --repo amkunte/aviation-checklists \
     --base main \
     --title "feat: add <Make Model> <TAIL> checklist" \
     --body-file "$SCRATCH_DIR/pr-body.md"
   ```
5. **Verify PR & release output:**
   - Confirm the `Build Checklists` GitHub Action passes on the PR (`/opt/homebrew/bin/gh pr checks`) and posts the compiled checklists artifact download comment.
   - After merge to `main`, verify both the rolling `latest` release and permanent dated `vYYYY.MM.DD-N` release publish with intact download links, and test the compiled `.fmd` in ForeFlight on the ground before flight use.
