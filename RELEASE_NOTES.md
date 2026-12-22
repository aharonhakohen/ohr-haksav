# Release Notes — Ohr HaKsav (אור הכתב)

## [v1.7.0] — 2026-12-22

### Explanatory Title:
**Much Faster Page Scanning, Automatic Printed & Niqqud Text Recognition in Auto Mode, Accurate Mixed Hebrew/English Lines & Default Digital PDF Extraction**

### Summary in Plain English:
Version `v1.7.0` solves three major pain points reported in daily Torah note scanning: **(1) slow scan times**, **(2) printed/typed text failing to transcribe unless you manually switched presets**, and **(3) poor accuracy on lines combining Hebrew and English**. Previously, scanning a printed page in default **Auto (Hebrew & English)** mode ran both handwriting engines and word-by-word beam search for ~50 seconds and failed to trigger the printed OCR engine because random vowel-containing English guesses were scored as "plausible." Now, Ohr HaKsav detects printed Hebrew, English, mixed handouts, pointed (*niqqud*) text, and Rashi/sefer print upfront in ~50 milliseconds—finishing a full printed page in ~2 seconds—and extracts embedded Unicode text from digital Word/Google Docs/Sefaria PDFs instantaneously by default (`<0.1s`, automatically falling back to visual OCR on scanned pages). Handwritten phone photos also scan over **2× faster** with zero fake English words (like `"worker"` on `"שיעור ט"`), pointed Hebrew keeps every vowel and dagesh on its proper letter, and mixed Hebrew + English handwritten lines split and transcribe cleanly in natural reading order.

> **Upgrade Note:** Because `v1.7.0` bumps `engineVersion` to **`1.7`** (and adds local runtime/model verification to the updater), **all Desktop users upgrading from `v1.6.x` should install `OhrHaKsav_Setup_v1.7.0.exe`** (the in-app updater will automatically select the full installer rather than a code-only patch so every PC is guaranteed to have `onnxruntime`, both offline printed/sefer ONNX models, and `pillow-heif` iPhone `.heic` support). Your profiles, mistake memory bank, and settings in `%APPDATA%` are preserved automatically.

### What Changed & How to Use It:
1. **Much Faster Scanning & Background Startup Pre-Warming (`ui/main_window.py`, `core/ocr_engine.py`, `core/bilingual_ocr.py`)**:
   - **No More 17-Second First-Scan Pause**: When you open the Desktop app, `ModelPreWarmWorker` now pre-loads Mishkefet (Hebrew), the Printed ONNX engine, and TrOCR (English) quietly in the background so your first scan starts right away.
   - **2.5× Faster High-Res Photo Cleaning**: 12MP+ phone camera photos (`3072×4080`) are now processed internally at `2400px` (`MAX_OCR_WORK_SIDE`) with proportional red-margin detection and exact inverse coordinate mapping back to your full-resolution viewer boxes.
   - **Fast Standard Decoding & Smart Hebrew Fast-Skip**: Standard mode now uses fast greedy English decoding (`num_beams=1`; **High-Accuracy Mode** uses `num_beams=3` + Hebrew `beam=10` WordLM) with aspect-ratio-capped token limits, and recognizes Torah gematria headers (`שיעור ט`, `דף כד`, `פרק טו`) and common cursive forms so pure-Hebrew lines skip redundant English passes (cutting warm camera-photo scans from ~25–30s down to ~12s and eliminating fake English hallucinations).
2. **Instant Digital PDF Extraction On by Default (`core/ocr_engine.py`, `ui/main_window.py`, `web/app.py`, `web/templates/index.html`)**:
   - **Fast-Extract Text from Digital PDFs** is now **enabled by default** on both Desktop and Web Studio. Born-digital PDFs exported from Word, Google Docs, or Sefaria open in under `0.1` seconds with 100% exact Unicode text and clickable line boxes, while scanned/image-only PDF pages automatically fall back to visual OCR. (Uncheck **Scan & OCR → Fast-Extract Text from Digital PDFs** anytime if you want to force visual re-OCR.)
3. **Automatic Printed & Sefer Recognition in Default `Auto` Mode (`core/ocr_engine.py`, `core/rule_engine.py`, `core/learning_engine.py`)**:
   - You no longer need to switch **Style** away from **Auto** for printed pages: right after line segmentation, Ohr HaKsav probes a 4-line sample with strict dictionary validation and zero script-mashing checks, automatically routing printed Hebrew, printed English, mixed handouts, and classic sefarim (including upside-down 180° scans) directly to the offline ONNX printed/sefer reader (~2s per page instead of ~50s!).
   - Hybrid worksheets containing both printed prompts and handwritten answers still upgrade individual printed lines cleanly, and printed/sefer lines automatically skip handwriting-only cursive letter swaps (`ביון → כיון`) while still applying your explicit personal rules.
4. **Exact Niqqud Vowel Placement & Printed Mixed-Line BiDi Fixes (`core/printed_ocr.py`, `core/bilingual_ocr.py`)**:
   - Fixes an off-by-one combining-mark bug where HeOCR's character-reversed CTC output shifted *niqqud*, *dagesh*, and *shin/sin* dots one letter to the left (e.g., `בְּרֵאשִׁית` and `תֹהוּ וָבֹהוּ` now keep every vowel on its exact base letter).
   - `HebrewLexicon` now strips vowel marks (while keeping *maqaf* `־` intact to validate compound words like `עַל־פְּנֵי`).
   - Fixes Samekh-vs-`o` homoglyphs at word edges and before geresh (`'oות → תוס'`, `קוoפ → פסוק`), keeps compound RTL runs with adjacent parenthesized Hebrew (`רש"י (ד"ה מאימתי)`) and Hebrew-flanked numbers (`פרק 2 הלכה`) in proper order inside English sentences, restores dotted initialisms inside RTL parentheses (`(B.K.)`, `(e.g.)`), and masks out stray Hebrew letters when **Force English Only** is selected.
5. **Accurate Mixed Hebrew + English Handwritten Lines (`core/bilingual_ocr.py`)**:
   - `split_line_into_word_crops()` now measures the actual vertical ink body height (`core_h`, preserving top crossbars like `T` and `ת`) and uses halo-free dilation normalization + bimodal gap detection so connected cursive and mixed lines split cleanly into words instead of collapsing into 1 block.
   - Filters out rare 3-letter Wikipedia noise strings (`count < 45`) so Mishkefet's overconfident scores on English cursive never turn words like `"See"`, `"on"`, or `"daf"` into fake Hebrew or flip English-framed sentences backwards, while catching numeric/year placeholders (`1950`, `1960s`, `000`, `#`) that TrOCR emits over inline Hebrew words.
6. **Desktop iPhone `.heic` Support & Self-Healing Updater (`ui/main_window.py`, `ui/update_dialog.py`, `build_exe.py`)**:
   - Desktop **Attach Pages** and drag-and-drop now accept iPhone `.heic` and `.heif` photos directly.
   - `_can_use_delta_patch()` now verifies that `onnxruntime` and all bundled offline models physically exist locally before allowing a lightweight code-only patch, preventing incomplete installations.

---

## [v1.6.11] — 2026-12-20

### Explanatory Title:
**Yellow Legal-Pad & Mixed English/Hebrew Line Accuracy, BiDi Reading Order, Camera Batch Auto-Sort & Web Direction Parity**

### Summary in Plain English:
Version `v1.6.11` fixes the exact real-world issues discovered when scanning canary-yellow ruled legal pads containing handwritten English Torah notes with inline Hebrew terms (such as a Hebrew header like `פרק א / מאימתי` above numbered English points). Previously, faint horizontal rules on warm-lit yellow paper and left-margin list numbers (`1)`–`9)`) caused single-column pages to fragment into dozens of scrambled pieces with reversed clauses and missed inline Hebrew words. This release cleans yellow-pad rules safely, keeps single-column pages unified in natural reading order, improves mixed English/Hebrew OCR and BiDi clause order, adds Yeshivish transliterations and safe built-in Torah abbreviations, auto-reverses newest-first camera photo batches on both Desktop and Web Studio, and fixes Web Studio bilingual editor direction with a 1-click `⇄ RTL/LTR` toggle.

> **Upgrade Note:** Users on **`v1.6.9` or `v1.6.10`** can update quickly via the lightweight **`OhrHaKsav_Patch_v1.6.11.zip`** delta patch or run **`OhrHaKsav_Setup_v1.6.11.exe`**. Users upgrading from **`v1.6.7` or older** should install **`OhrHaKsav_Setup_v1.6.11.exe`** to receive all bundled models and dependencies. Your profiles, mistake memory bank, and settings in `%APPDATA%` are preserved automatically.

### What Changed & How to Use It:
1. **Yellow & Warm-Lit Legal-Pad Cleaning + Margin List Protection (`core/ocr_engine.py`)**:
   - Adds paper-relative vertical-baseline detection in `clean_looseleaf_artifacts()` so cyan, greenish, and gray ruled lines are cleanly removed even on canary-yellow or warm-lit paper (where lines aren't blue in RGB), while leaving crossing pen ink intact.
   - Relaxes outer-edge circularity/fill thresholds to clean crescent-shaped binder holes along the page edge, while explicitly exempting numbered list markers (`1)`, `2)`, `5)`, etc.) from margin-noise removal.
2. **Single-Column Gutter Guard & LTR Row Stitching (`core/hebocr/page/segment.py`, `core/ocr_engine.py`)**:
   - Adds tight line pre-merging before column-gutter detection, row-based crossing checks, stricter minimum gutter width, real column-width/bilateral row verification, and post-merge orphan-sliver filtering so single-column pages and indented lists stop splitting into fake multi-column fragments—while preserving genuine two-column sefer/kuntres pages.
   - Adds `_normalize_bilingual_ltr_rows()` to order same-row fragments left-to-right and stitch left-margin list markers (`5)`) directly onto their adjacent line.
   - Sets default English beam search to `num_beams=2` (`4` in High-Accuracy mode).
3. **Mixed English + Inline-Hebrew Recognition & BiDi Clause Order (`core/bilingual_ocr.py`)**:
   - Fixes `resolve_english_model_dir()` to locate local HuggingFace TrOCR snapshots without ever nesting `trocr-small-handwritten` inside Mishkefet's cache folder.
   - Caps contrast stretching in `_preprocess_trocr_image()`, strips horizontal rules before ink-box cropping, preserves natural height on narrow word crops, skips blank/rule-only strips in `EnglishRecognizer.read()`, and catches 3-letter ascending alphabet glitches (`a b c`).
   - Protects strong inline Hebrew and English words in Stage 1, balances Stage 2 word classification (reusing single-word span decodes), and updates `_reassemble_bidi_spans()` with `page_dir_hint` so English-framed sentences stay in natural left-to-right order.
4. **Yeshivish Vocabulary, Safe Built-In Rule Sync & Camera Batch Auto-Sort (`core/english_vocab.py`, `core/rule_engine.py`, `core/learning_engine.py`, `core/page_sorter.py`)**:
   - Adds common Yeshivish/Torah transliterations (`lein`, `leins`, `leined`, `lains`, `lained`, `posuk`, `pesukim`, `mishmar`, `mishmaros`, `simanim`, `galus`, `golus`, `hamikdash`, `rabbanan`, `eliezer`, `gamliel`) and unambiguous gershayim defaults (`ביהמק → ביהמ"ק`, `ביהכ → ביה"כ`, `הקבה → הקב"ה`).
   - Adds safe incremental `DEFAULT_CORRECTIONS` sync (`INSERT OR IGNORE`) for upgraded default profiles so new built-in rules arrive automatically without re-enabling rules you intentionally disabled or altering custom empty profiles (`seed_defaults=False`).
   - Adds `extract_camera_timestamp_key()` and `normalize_reverse_camera_batch()` so phone camera sub-second digits aren't misread as page numbers, and strictly newest-first camera selections (`IMG_YYYYMMDD_HHMMSS_mmm`) automatically reverse into chronological order.
5. **Desktop Quick-Mode Selector, Cosmetic Zoom Boxes & Web Studio RTL/LTR Parity (`ui/`, `core/docx_exporter.py`, `web/`)**:
   - Desktop adds a 1-click toolbar OCR language selector (`Auto: HE+EN` / `Hebrew Only` / `English Only` with full EN/HE i18n parity), zoom-independent cosmetic bounding-box pens (clearly visible even at 16% zoom), and tie-band direction detection (`heb_n < lat_n <= heb_n * 1.25`) using line-leading characters.
   - Web Studio replaces raw HTML5 `<textarea dir="auto">` (which forces an entire English page into RTL if Line 1 is a Hebrew header like `פרק א`) with dominant-direction detection (`detectDominantIsLtr`), adds a 1-click **`⇄ RTL` / `⇄ LTR`** toolbar button with per-page override persistence, updates Word export direction tie-band detection, and auto-reverses newest-first camera photo batches on upload.

---

## [v1.6.10] — 2026-12-19

### Explanatory Title:
**Fix Descender-Sliver & TrOCR Hallucinations, Qt6 RTL Alignment, Safe Torah Rules, Live ETA & Full Tutorial**

### Summary in Plain English:
Version `v1.6.10` eliminates phantom English gibberish lines on handwritten Hebrew notes, fixes wrapped Hebrew lines sticking to the left edge in the Desktop editor, adds safe Torah/Aramaic abbreviations, cursive fixes, and WordLM beam-search priors, adds a live elapsed timer with smoothed ETA and bilingual progress ticks to Ohr HaKsav Online, and includes a thorough `TUTORIAL.md` covering all editions and how the 4-layer Self-Learning Memory System works.

> **Upgrade Note:** Users on **`v1.6.9`** can update quickly via the lightweight **`OhrHaKsav_Patch_v1.6.10.zip`** delta patch or run **`OhrHaKsav_Setup_v1.6.10.exe`**. Users upgrading from **`v1.6.7` or older** should install **`OhrHaKsav_Setup_v1.6.10.exe`** to receive all bundled models and dependencies. Your profiles, mistake memory bank, and settings in `%APPDATA%` are preserved automatically.

### What Changed & How to Use It:
1. **Orphan Descender & Ruled-Line Sliver Filter (`core/hebocr/page/segment.py`)**:
   - Filters out shallow, wide, sparse strips containing only bottom descender tails (`ץ`, `ן`, `ק`, `ך`) and leftover faint ruled lines sitting immediately beneath a full line of text, preventing phantom empty-strip line boxes while preserving real short text lines.
2. **TrOCR Hallucination Guards on Hebrew Pages (`core/bilingual_ocr.py`)**:
   - Rejects ascending single-letter alphabet-sequence hallucinations (e.g., `"a b c d e f g h / k. I want to know"`) inside `_is_degenerate_repetition()`.
   - Adds a page-level **majority-Hebrew sliver guard** so stray short, low/mid-confidence English fragments (e.g., `"it"`) are dropped when the page is overwhelmingly confident Hebrew with zero confident English lines, while preserving genuine confident English citations (e.g., `"Bava Kamma 18a"`, `"Summary"`).
   - Adds `אה"נ`, `צ"ל`, `אח"כ`, `עמ"ב`, `הרשב"א`, and `הרי"ף` to `_KNOWN_HEBREW_ABBREVIATIONS`.
3. **Qt6 RTL Wrapped-Line Alignment Fix (`ui/text_editor.py`)**:
   - Combines `Qt.AlignmentFlag.AlignAbsolute` with `AlignRight` / `AlignLeft` so Qt6 stops mirroring `AlignRight` to the left edge for wrapped Hebrew paragraphs in the Desktop editor.
4. **Safe Torah/Aramaic Rules & WordLM Priors (`core/rule_engine.py`)**:
   - Adds unambiguous abbreviations (`עמב → עמ"ב`, `במ → ב"מ`, `אצ → א"צ`, `אהן/אהנ → אה"נ`, `עג → ע"ג`) and unambiguous cursive typos (`שנקגלגל → שנתגלגל`, `מיקיה → מיניה`, `צרורון/צרורום/צרורוך → צרורות`, `עביין → עדיין`, `ואפיו → ואפילו`, `ישלהעיר → יש להעיר`, `ומילאי → וממילא`) while deliberately excluding ambiguous real Hebrew words (`בליל`, `קש`, `אם`, `בלי`, `ציון`, `מיה`, `קמי`, `אפם`, `כחלה`, `אכיש`).
   - Seeds key Gemara/Aramaic terms (`דאזלינן`, `הלכך`, `אמרינן`, `נתגלגל`, `שנתגלגל`, `מיניה`, `הכא`, `התם`, `דליל`, `הדליל`, `והדליל`, `אורחיה`, `באורחיה`, `דהילכתא`, `מתרץ`, `סתירת`, `צרורות`, `כחלק`, `האמרי`, `הרשב"א`, `הרי"ף`, `הראב"ד`, etc.) into `TORAH_ARAMAIC_DOMAIN_VOCAB` for High-Accuracy beam search.
5. **Web Studio Live Timer/ETA & Complete Tutorial (`web/`, `TUTORIAL.md`)**:
   - Includes PR #59's live elapsed timer, smoothed ETA, and bilingual OCR progress ticks in Ohr HaKsav Online.
   - Adds `TUTORIAL.md` covering every edition (Desktop, Web Studio, Source/CLI), version history, preset/cleaner guidance, troubleshooting, and a deep dive into the 4-layer learning engine.

---

## [v1.6.9] — 2026-12-19

### Explanatory Title:
**Sefer / Rashi / Niqqud OCR Preset, Opt-In Digital PDF Fast-Extract & Web Studio HEIC/PDF Parity**

### Summary in Plain English:
Version `v1.6.9` adds offline OCR support for classic Hebrew sefarim, Vilna Talmud, Rashi script, and pointed (*niqqud*) text, adds an opt-in fast text extractor for born-digital Word/Google Docs/Sefaria PDFs across both Desktop and Web Studio, and brings iPhone `.heic`/`.heif` uploads and direct `.pdf` export to Web Studio.

> **Upgrade Note:** Please install **`OhrHaKsav_Setup_v1.6.9.exe`** (rather than a code-only delta patch) if you are upgrading from `v1.6.7` or older, or to receive the newly bundled `heocr-reader-print-v1.1.onnx` model and `pillow-heif` HEIC support. Your profiles, mistake memory bank, and settings in `%APPDATA%` are preserved automatically.

### What Changed & How to Use It:
1. **Sefer / Rashi / Niqqud OCR Preset (`core/printed_ocr.py`, `core/ocr_engine.py`, `ui/main_window.py`, `web/templates/index.html`)**:
   - Bundles HeOCR's quantized Apache-2.0 `heocr-reader-print-v1.1.onnx` (~16.6 MB) for older Hebrew print, Vilna Talmud, Rashi commentary, and voweled Hebrew text.
   - Select **📜 Sefer / Rashi / Niqqud** under **Scan & OCR → Text & Style Preset** (Desktop) or the **Style** dropdown (Web Studio).
   - Uses combining-mark-safe BiDi reversal so Hebrew vowel points (*niqqud*), *dagesh*, and *shin/sin* dots stay attached *after* their base letter.
2. **Opt-In Fast-Extract Text from Digital PDFs (`core/digital_pdf.py`, `ui/main_window.py`, `web/app.py`)**:
   - Enable **📄 Fast-Extract Text from Digital PDFs (Opt-In)** under **Scan & OCR** (Desktop, saved in `ui_settings.json`) or in Web Studio's scan options.
   - When a PDF already has clean embedded Unicode text (exported directly from Word, Google Docs, or Sefaria), Ohr HaKsav reads it instantaneously with pixel-accurate line highlight boxes, handles legacy visually reversed Hebrew PDFs, applies your correction rules, and automatically falls back to normal OCR for scanned/image-only pages.
3. **Web Studio HEIC Upload & Direct PDF Export Parity (`web/app.py`, `web/templates/index.html`, `web/static/app.js`, `Dockerfile`)**:
   - Adds `pillow-heif>=0.16.0` and `.heic`/`.heif` upload support via `core.image_loader.open_image_safe()` so iPhone photos upload directly without converting to JPG first.
   - Adds `POST /api/ocr/export-pdf` and a **PDF (.pdf)** button in the Web Studio Export modal, backed by headless LibreOffice + Culmus/DejaVu Hebrew fonts in Docker (returning a clear tip if LibreOffice is absent locally).
4. **Build, Download Script & CI Parity (`scripts/download_model.py`, `build_exe.py`, `main.py`, `.gcloudignore`, `.github/workflows/ci.yml`)**:
   - Adds `--sefer`/`--sefer-only` with SHA-256 verification and Apache-2.0 `LICENSE`/`NOTICE`/`CREDITS` downloads, updates `build_exe.py` and `OhrHaKsav.exe --self-test` to verify all four models, updates `.gcloudignore` for Cloud Run uploads, and updates CI.

---

## [v1.6.8] — 2026-12-19

### Explanatory Title:
**Fix Windows Installer License Checkbox & Add Offline Typed/Printed Hebrew & English OCR**

### Summary in Plain English:
Version `v1.6.8` fixes a bug in the Windows Setup Wizard where **Next >** was disabled while the Free Use Terms checkbox was checked (and only enabled when unchecked), and adds fast, 100% offline scanning and OCR for **typed / printed Hebrew, English, and mixed notes** powered by HeOCR's lightweight Apache-2.0 `heocr-reader-modern` ONNX model (~16.9 MB).

> **Upgrade Note:** Because both the Windows installer wizard itself and the new bundled `onnxruntime` + printed OCR model are updated, please install **`OhrHaKsav_Setup_v1.6.8.exe`** (rather than a code-only delta patch). Your handwriting profiles, mistake memory bank, and settings in `%APPDATA%` are completely preserved during upgrade.

### What Changed & How to Use It:
1. **Fixed Windows Setup Wizard License Checkbox (`installer/setup_gui.py`)**:
   - Qt's mandatory-field check (`accept_terms*`) previously treated the checkbox's initial checked state as "incomplete," inverting the **Next >** button.
   - A dedicated `_TermsWelcomePage` now explicitly keeps **Next >** enabled when **I accept the Free Use Terms & Chelek b'Torah Dedication** is checked and disabled whenever it is unchecked.
2. **Offline Typed & Printed Hebrew / English OCR (`core/printed_ocr.py`, `core/ocr_engine.py`)**:
   - Previously, `Mishkefet-v1` (trained strictly on cursive Hebrew handwriting) produced garbled output on printed/typed Hebrew fonts.
   - Bundles `heocr_lines_modern.onnx` (~16.9 MB, Apache-2.0, CPU ONNX Runtime) to transcribe typed Hebrew, English, numbers, punctuation, and mixed lines (David, Arial, FrankRuehl, Times New Roman, Calibri, Tahoma, etc.) accurately in milliseconds per line—even from tilted/shadowed phone photos.
   - Includes a pure-Python visual-to-logical Unicode BiDi converter (mirroring brackets in RTL runs, preserving embedded English phrases, dates, times, citations, geresh/gershayim, and fixing Hebrew-flanked Latin `o` misreads).
3. **New Presets & Automatic Typed-Page Rescue (`ui/main_window.py`, `ui/i18n.py`, `web/app.py`, `web/templates/index.html`, `web/static/app.js`)**:
   - Choose **Typed / Printed (Hebrew & English)**, **Typed / Printed Hebrew**, or **Typed / Printed English** under **Scan & OCR → Text & Style Preset** (Desktop) or the **Style** dropdown (Web Studio) for the fastest printed-text workflow.
   - Even if you leave **Auto (Default — Handwriting & Typed)** selected, Ohr HaKsav automatically detects when a Hebrew page reads as typed gibberish and rescues it with the offline printed model whenever confidence is ≥ 90% and dictionary validity improves substantially.
   - Supports 180° upright auto-flip, region re-scanning, and automatic editor RTL/LTR switching for typed pages.
4. **Build, Download Script & CI Parity (`scripts/download_model.py`, `build_exe.py`, `main.py`, `requirements.txt`, `requirements-web.txt`, `Dockerfile`, `.github/workflows/ci.yml`)**:
   - Adds `python scripts/download_model.py --printed` (and `--printed-only`) with SHA-256 verification and Apache-2.0 `LICENSE`/`NOTICE`/`CREDITS` downloads.
   - Bundles `onnxruntime` and `core.printed_ocr` into the standalone Windows build and verifies loading inside `OhrHaKsav.exe --self-test`.

---

## [v1.6.7] — 2026-12-19

### Explanatory Title:
**Ink-Safe Desk Cropping, Mixed Hebrew/English BiDi Fixes, Handwriting Presets, Dual-Font Smart Word/MD/HTML/PDF Exports & Desktop Tools**

### Summary in Plain English:
Version `v1.6.7` resolves real-world scanning issues found on looseleaf notebook photos containing mixed English and Hebrew/Aramaic notes, prevents perspective dewarping from wiping out or clipping lines, keeps English-primary mixed notes reading smoothly left-to-right across the editor and exported files, and adds major usability upgrades for different handwriting styles, thin paper, and multi-format exports — available across both the Windows Desktop App and Online Web Studio.

### What Changed & How to Use It:
1. **Ink-Safe Desk Cropping, Margin Cleaning & Safer Orientation (`core/ocr_engine.py`, `core/hebocr/page/segment.py`)**:
   - Rejects blank or skewed perspective warps and protects ink near the page rim (maximum 3% stroke loss, ignoring dark desk background pixels), so bottom and edge lines are never clipped or blanked out.
   - Detects both white-balance-shifted red margin lines and shadowed/desaturated gray margin lines, suppresses thin pale-blue horizontal ruled lines without erasing leading `1` digits, guards against line-pitch doubling, and checks the 4 widest central lines before rotating a page 180°.
   - **Auto-Crop & Flatten Desk (Ink-Safe)** is now toggleable and persisted under **Scan & OCR** (Desktop) and the Web Studio scan panel, and the Desktop **Cleaned** preview honors it.
2. **Accurate Mixed Hebrew/English Recognition & BiDi Ordering (`core/bilingual_ocr.py`, `core/english_vocab.py`, `core/rule_engine.py`)**:
   - English-primary mixed lines (including numbered lines starting with markers like `13) from the פסוק...`) stay Left-to-Right while inline Hebrew spans stay isolated Right-to-Left.
   - Expands Torah/Aramaic abbreviations (`כ"י`, `ש"ע`, `שמו"ע`, `בי"כ`, `ע"ז`, `ק"ש`, 1-letter abbreviations like `ה'`/`ר'`), English shorthand (`bef.`, `bec.`, `prob.`, `w/o`, `s/o`), Yeshivish transliterations (`daven`, `shul`, `chazan`, `minyan`), and Yiddish vocabulary (`ערלייכער`, `דאווענען`, `שול`, `אידן`), plus protects high-confidence Hebrew words from English TrOCR hallucinations.
   - Adds read-only `suggest_fuzzy_rule_matches()` in the rule engine for surfacing potential typo fixes.
3. **Handwriting Style Presets, Bleed-Through Cleaner & Opt-In Local Ollama VLM (`core/ocr_engine.py`, `core/local_vlm.py`)**:
   - Choose among 6 presets (**Auto**, **Hebrew Cursive**, **Hebrew Block / Print**, **English Block Print**, **English Cursive**, **Faint Pencil / Thin Paper**) from **Scan & OCR > Handwriting Style Preset** or the Web Studio scan options.
   - Toggle **Bleed-Through Cleaner (Thin Paper)** to gently lift faint reverse-side ghost ink without fading dark pen strokes.
   - Optionally enable **Local Ollama VLM Refinement** (strictly disabled by default and restricted to `127.0.0.1` / `localhost` / `::1` loopback only so note images never leave your PC). The Desktop toggle probes Ollama before enabling without slowing down startup.
4. **Dual-Font Smart Word (`.docx`) & Markdown / BiDi HTML / PDF Exports (`core/docx_exporter.py`, `core/exporters.py`, `ui/export_dialog.py`)**:
   - Word exports now support **Text Direction** (`Auto`, `English-base LTR`, `Hebrew-base RTL`), separate **Hebrew Font** (`w:cs`) and **English Font** (`w:ascii`/`w:hAnsi`) pairing, and **Smart formatting** (centered `##`/`###` headings, bold item numbers, `__underline__`, amber `[unclear]`/`[Wite-Out]` highlights, and indented sub-lists).
   - Export directly to **Markdown (`.md`)**, **BiDi HTML / Google Docs (`.html`)** with `<bdi dir="rtl">` isolation, or **Print-Ready PDF (`.pdf`)** (requires LibreOffice installed locally; otherwise a clear tip guides you to export `.docx`/`.html` and Print → Save as PDF).
5. **Auto-Sort, Active-Learning Dataset Export & HEIC Guard (`core/page_sorter.py`, `core/dataset_exporter.py`, `core/image_loader.py`, `ui/main_window.py`, `ui/i18n.py`)**:
   - **File > Auto-Sort Pages by Page #** orders out-of-order photos using detected corner numbers, headers, or filenames while preserving your selected page.
   - **Learning & Profiles > Export Corrected Line Crops (Dataset)...** exports aligned local `crops/` images and `manifest.jsonl` for future fine-tuning.
   - Includes a 1-click **RTL ⇄ LTR** toggle in the Desktop editor, optional `pillow-heif` HEIC/HEIF image loading with a helpful message when missing, and full English & Hebrew localization plus `ui_settings.json` persistence for every new Desktop toggle and menu item.

---

## [v1.6.6] — 2026-12-19

### Explanatory Title:
**Safe JSON Lexicon (Zero Pickle), IndexedDB Draft Autosave, Full-Res Region Rescan, Responsive Async Desktop Loading & Strict Web CSP**

### Summary in Plain English:
Ohr HaKsav (אור הכתב) v1.6.6 replaces the legacy pickle lexicon with a safe UTF-8 JSON dictionary (216,108 entries, zero pickle loading left anywhere), lazy-loads PyTorch for faster startup, extracts Web Studio scripts and styles to static files to enforce strict `script-src 'self'` CSP, adds IndexedDB draft autosave and full-resolution client-side crops for Region Rescan, moves Windows Desktop PDF/orientation/thumbnail loading onto cancellable background workers, clarifies `Ctrl+S` vs `Ctrl+Alt+S` shortcuts, adds Linux CI checks, and syncs documentation.

---

## [v1.6.5] — 2026-12-18

### Explanatory Title:
**Fail-Closed Updater & Safe Installer, Torah-Word Rule Fixes, Learning DB Integrity, Offline Guarantee & Full Hebrew Web/Desktop Polish**

### Summary in Plain English:
Version `v1.6.5` delivers comprehensive security, OCR accuracy, Learning Memory, and UX hardening across both the Windows Desktop App and Online Web Studio. Updates now enforce strict fail-closed SHA-256 verification and Zip-Slip-safe patch extraction, upgrades validate the new payload before replacing existing files, English OCR strictly stays offline unless explicitly allowed, valid Torah/Aramaic words (`שיעורא`, `שיעורה`, `שיעורו`) are no longer rewritten unconditionally, Learning Memory backups/merges/undo preserve active states and vocabulary counts safely, and Web Studio brings full Hebrew RTL localization and readable dark-mode Terms.

### What Changed & How to Use It:
1. **Safer Auto-Updater & Staged Installer Upgrades**: Requires a valid 64-hex SHA-256 digest before running any downloaded or local installer/patch, validates versions and HTTPS GitHub URLs, removes legacy repo fallbacks, extracts delta patches safely with rollback, and stages setup files before removing an existing installation (plus escaped uninstall paths).
2. **Torah/Aramaic Rule & OCR Engine Fixes**: Stops unconditionally rewriting everyday Torah words (`שיעורא`, `שיעורה`, `שיעורו`), allows disabling one contextual acronym without disabling others, adds Unicode geresh/gershayim (`׳`/`״`) word boundaries, adds cancellation and progress callbacks for Hebrew-only scanning, fixes aspect-ratio orientation and transparent PNG handling, and makes English OCR strictly offline by default.
3. **Hardened Learning Memory & Thread Safety**: Preserves active/disabled flags during JSON/SQLite backup, restore, and merge; rolls back vocabulary counts on vocab-only Undo; copies SQLite WAL/SHM files during legacy Ksav Kooker migration; unifies app data paths; locks concurrent cursive swap and WordLM access; and fails closed if the Hebrew lexicon fails to load.
4. **Desktop Safety & Comfort**: Disables Region Lasso while viewing warped Cleaned images (preventing mis-cropped scans), guards page deletion/clear/split during active scans, confirms before overwriting manual edits on re-scan, closes the database cleanly on exit, adds keyboard focus outlines across themes, fixes `Ctrl+ZoomIn`, and includes `support@torahdesk.org` screenshot guidance across error dialogs.
5. **Web Studio Security, Dark Mode & Full Hebrew RTL**: Fixes the semaphore leak on early disconnects, adds CSP/HSTS/Permissions-Policy headers, favicon, and meta description, fixes unreadable dark-mode Terms and WCAG gold contrast, translates all remaining modals (My Rules, Save & Learn, Applied Fixes, Export) cleanly into Hebrew RTL, removes the duplicate desktop privacy banner line, syncs language/theme URL parameters, and confirms before clearing unsaved edits on re-scan.

---

## [v1.6.4] — 2026-12-17

### Explanatory Title:
**Fix Partial-Document OCR Drops, Upgrade Torah/Bilingual AI & BiDi DOCX Export, Harden Learning DB Integrity & Add Desktop Visual QA Tools**

### Summary in Plain English:
Version `v1.6.4` eliminates every remaining cause of pages scanning only partway through, dramatically improves Torah/Aramaic and handwritten English recognition, fixes parentheses and English headers in exported Word (`.docx`) documents, protects your learned handwriting rules from accidental loss on Undo/profile stacking/upgrades, and brings the Web Studio's visual review tools directly into the offline Windows Desktop app.

### What Changed & How to Use It:
1. **Complete Page & Batch Reading — No More Dropped Sections (`core/hebocr/page/segment.py`, `core/ocr_engine.py`, `ui/main_window.py`)**:
   - **Indented / Irregular Paragraphs Preserved**: Welded multi-line handwritten paragraphs with uneven line lengths are now verified by inner text strokes rather than whole-box fill ratio, preventing multi-line blocks from being mistaken for empty rectangles and dropped.
   - **Half-Shadowed Desk Photos & Dark Margins Protected**: Desk cropping anchors from the dark table edge, merges bright and shadowed halves of the same page, and checks candidate trimmed strips for ink strokes so dark paper margins containing writing are never cut off.
   - **Margin Notes (*Hagahos*) & Wide Lines Preserved**: Selecting a region with **`✂ Region`** next to a looseleaf margin line disables border-noise dropping, `auto_orient_if_sideways` avoids falsely turning open 2-page spreads sideways, and `MAX_WIDTH` expands to `3840px` so wide lines are not cramped.
   - **Reliable Multi-Page Batch Scanning & Full English Lines**: Desktop batch scanning (`Scan All Pages`) chains directly to thread exit instead of racing a 150 ms timer, while TrOCR output limits increase (`192` full lines, `128` mixed spans) and short known English words (`in`, `to`, `of`, `on`) stay intact.
2. **Upgraded Torah/Aramaic AI, Bilingual Vocabulary & Word Export (`core/hebocr/wordlm.py`, `core/rule_engine.py`, `core/english_vocab.py`, `core/docx_exporter.py`)**:
   - Seeded core Talmudic, Aramaic & Yeshivish domain vocabulary (`אמאי`, `תיובתא`, `קשיא`, `רש"י`, `נפק"מ`, etc.) permanently into WordLM, kept Hebrew gershayim/geresh attached in beam search across Desktop and Web Studio, expanded symmetric cursive confusions with lexicon validation + per-profile `char_confusions` tracking, and expanded the offline English dictionary.
   - Mixed-script Word exports now keep balanced parentheses inside English runs (`ראה Rashi (p. 24a) שם`), and pure-English exports automatically use Left-to-Right layout and English headings (`Page N`, `Notes by ...`).
3. **Hardened Learning DB Integrity & Seamless Upgrade from `Ksav Kooker` (`core/learning_engine.py`, `core/resources.py`)**:
   - Disabled rules in your active profile now override secondary stacked profiles; **Undo Last Learn** restores exact pre-edit rule snapshots instead of deleting overwritten rules and reverts vocabulary/confusion counters; English capitalization pairs (`"in"` vs `"In"`) coexist cleanly without colliding; `profiles_config.json` writes atomically; and existing `%APPDATA%\KsavKooker` profiles migrate automatically to `%APPDATA%\OhrHaKsav`.
4. **Desktop Visual QA Parity (`ui/image_viewer.py`, `ui/main_window.py`, `ui/text_editor.py`)**:
   - Uncertain OCR lines (`< 55%` English, `< 75%` Hebrew) now display as **dashed amber boxes** on the page image.
   - Use **🗑 Remove Line** (or right-click any box) and **↩ Undo Remove** to drop false boxes while preserving `Ctrl+Z` editor history, toggle **🧼 Cleaned** to inspect the exact preprocessed image OCR reads, enjoy automatic RTL/LTR editor switching per scanned page, synced 90°/180° box rotations, Windows domain redirected `Documents` support, and capped `2400px` PDF imports.

---

## [v1.6.3] — 2026-11-30

### Explanatory Title:
**Fix English OCR `000` Hallucinations, Blank Line & Checkbox Filtering, Dim-Paper Normalization, English Beam LM Rescoring & Web Studio Region Tools**

### Summary in Plain English:
Version `v1.6.3` eliminates runaway `000 000 000 ...` hallucination loops on blank fill-in lines, dramatically improves English handwriting accuracy on dimly lit phone photos, and adds interactive line-removal and drag-to-rescan region tools to the Online Web Studio.

### What Changed & How to Use It:
1. **Blank Fill-in Lines & Empty Checkboxes Filtered Automatically (`core/hebocr/page/segment.py`)**:
   - Hand-drawn blank underlines (`_____`) and empty rectangular checkboxes (`[ ]`) are now detected and skipped during page segmentation, stopping blank lines from producing `000 000 ...` or stray words and keeping checkboxes from merging into nearby text lines.
   - Numbered blanks like `1. _____` still preserve `1.`, and standalone letters (`O`, `0`, `ם`, `ס`) are never dropped.
2. **Dim-Paper Phone Photo Normalization & Runaway Repetition Guard (`core/bilingual_ocr.py`)**:
   - Fixed the dim-paper ink-crop bug (`max(160.0, bg - 28.0)`) and added halo-free morphological background flattening so gray/shadowed phone photos lift cleanly to bright white before English TrOCR recognition.
   - Added `no_repeat_ngram_size=3`, degenerate repetition-loop rejection (`000 000 000 ...`), and automatic IAM punctuation spacing cleanup (`yes ,` → `yes,`, `don 't` → `don't`).
3. **English Beam Word-Frequency Rescoring & Optional `trocr-base-handwritten` (`core/bilingual_ocr.py`, `scripts/download_model.py`)**:
   - Enabling **High-Accuracy** mode now runs multi-beam English decoding (`num_beams=3`) rescored with an expanded offline English lexicon so near-tied beams choose real English words (e.g., `NUMBERS` over `NUBRIS`).
   - Power users can optionally install the larger `microsoft/trocr-base-handwritten` model via `python scripts/download_model.py --english-base` for even higher accuracy on messy or ALL-CAPS English handwriting (auto-detected when installed).
4. **Single-Edge Dark Desk Trimming, Clean Mobile Titles & English 180° Orientation Check (`core/ocr_engine.py`, `web/app.py`)**:
   - Dark table strips visible along only 1–2 edges of a photo are trimmed cleanly without clipping edge handwriting.
   - Web Studio now runs 180° upside-down orientation verification for English-only scans too, and converts long numeric/UUID mobile camera filenames (like `17960600063811269097836975124732`) into clean `Page 1`, `Page 2` titles.
5. **Web Studio Click-to-Remove Line (+ Undo), Drag-to-Rescan Region & English UI Polish (`web/templates/index.html`, `web/app.py`, `ui/text_editor.py`)**:
   - Click any overlay box on a scanned page and press its red `×` badge (or **`✕ Remove Line`**) to remove a noisy line and its box—with a 1-click **`↩ Undo`** button.
   - Click **`✂ Region`** and drag over any word, margin note, or paragraph (mouse or touch) to re-scan just that area, then **Replace Selected Line**, **Insert at Cursor**, **Append Line**, or **Copy**.
   - Hebrew Torah quick-insert chips (`בס"ד`, `רש"י`, etc.) now hide automatically in English-only (`LTR`) mode across both Web Studio and Desktop, and the Uncertain-line confidence cutoff adapts cleanly for English TrOCR (`0.68`) vs. Hebrew CTC (`0.80`).

---

## [v1.6.2] — 2026-11-29

### Explanatory Title:
**Automatic Hebrew & English OCR by Default (Lazy Loading), Cleaner Toolbar & Terms / Chelek b'Torah Dedication**

### Summary in Plain English:
Version `v1.6.2` makes Hebrew + English recognition completely automatic by default across both the Desktop app and Online Web Studio, with truly on-demand lazy loading so pure-Hebrew pages never waste RAM or time loading the English model. The language dropdown has been removed from the primary Desktop toolbar for a cleaner workspace (manual overrides remain available under **Scan & OCR > OCR Language**). This release also adds the bilingual **Terms of Use, Privacy Notice, and Free Use *Chelek b'Torah* Dedication** to the Setup Wizard, Desktop About dialog, Online Web Studio footer/modal, and `TERMS.md`.

---

## [v1.6.1] — 2026-11-29

### Explanatory Title:
**Fix Frozen PyTorch/Transformers Bundle (`torchgen`) & Clean 2-Row Page Viewer Toolbar**

### Summary in Plain English:
Version `v1.6.1` fixes a packaging regression in the `v1.6.0` Windows standalone executable where PyInstaller excluded PyTorch's internal `torchgen` module (causing `ModuleNotFoundError: No module named 'torchgen'` when switching OCR language or scanning). All required PyTorch and Transformers runtime modules have been restored, an automatic `--self-test` verification gate now runs against the compiled `OhrHaKsav.exe` during every build, and the Page Image viewer toolbar has been organized into a crisp 2-row layout so buttons never clip.

---

## [v1.6.0] — 2026-11-29

### Explanatory Title:
**Redesigned Learning Studio & UX Overhaul, 2x Faster Bilingual OCR, WordLM Beam Search & Security Hardening**

### Summary in Plain English:
Version `v1.6.0` is a comprehensive usability, AI accuracy, and reliability upgrade across both the **Windows Desktop App** and the **Online Web Studio**. The self-learning workflow has been redesigned from the ground up so it works *with* you instead of fighting you: Torah abbreviations like `רש"י`, `בס"ד`, and `תוס'` are learned cleanly as atomic words, everyday Hebrew words like `ראש השנה` and `מהו הדין` are never corrupted, scribe profiles stay cleanly isolated by default, and exporting or closing never silently commits unreviewed rules. You can now right-click any word to teach a correction, check **"Also learn as OCR rule"** right inside Find & Replace, click the **"Applied Auto-Fixes"** pill to inspect or undo any auto-fix in 1 click, instantly apply newly learned rules across other scanned pages without re-OCR, and undo mistakes in the new **History & Undo** tab. Under the hood, scans run 2×–3× faster and cleaner with TrOCR KV-caching, WordLM-fused High-Accuracy decoding, sparse & 2-column page segmentation fixes, red/blue pen preservation in the looseleaf cleaner, WCAG AA Light & Dark themes, and proper Hebrew bold/font sizing in exported Word (`.docx`) documents.

### What Changed & How to Use It:
1. **Redesigned Self-Learning Studio (Desktop & Web)**:
   - Atomic Hebrew abbreviation tokenization preserves geresh (`'`) and gershayim (`"`) in learned rules.
   - Right-click any word in the Desktop editor -> **🎓 Teach OCR Correction**, or check **Also learn as OCR rule** inside Find & Replace.
   - Click the **✨ Applied N auto-fixes** badge to view exact changes and undo/disable any rule in 1 click.
   - Use **⚡ Apply New Rules to Other Scanned Pages** after learning to update already-scanned pages instantly.
   - Open **Memory Studio** for the inline **Quick Add Rule** bar, inline table editing, multi-row delete, filter pills, and the new **🕘 History & Undo** tab.
   - On the Web Studio, **Save & Learn** now reviews edits across *all* scanned pages with inline editing and browser-local named scribe profiles.
2. **Desktop & Web UX Overhaul**:
   - Fixed all Light Mode and Dark Mode contrast issues across every dialog + full English/Hebrew UI parity & RTL layouts.
   - Added **Cancel Scan**, safe `Delete` scoping with confirmation, fixed page-deletion text bug, debounced atomic session saves, Undo-preserving Replace All, and `Ctrl+Wheel` zoom + inviting drag-and-drop empty state.
   - Web Studio auto-collapses Step 1 after scanning, adds adaptive low-confidence highlights (`F8` jump), mobile sticky collapsible image view, Torah abbreviation quick-insert chips, Find & Replace, CSS Ink Enhancer, Dark Mode, and EN/עברית switcher.
3. **AI, OCR & Word Export Upgrades**:
   - Enabled TrOCR KV-caching (`use_cache=True`), eliminated duplicate full-page segmentation, skipped TrOCR on confident Hebrew lines in mixed mode, and batched Stage 2 bilingual spans.
   - Wired `WordUnigramLM` (`hebrew_words.pkl`) + personal profile vocabulary fusion into High-Accuracy beam search.
   - Fixed sparse-page and 2-column RTL segmentation, dual-side red margin & pen-preserving looseleaf cleaning, and Complex-Script OOXML (`w:szCs`/`w:bCs`/`w:iCs`) in Word `.docx` exports.
4. **Security, Updater & Slimmer Packaging**:
   - Hardened `web/app.py` (streaming upload/PDF/pixel limits, background-thread offloading, HTTP 429 concurrency guard, disconnect cancellation, security headers).
   - Fixed `UpdateDialog` (never launches on "No", copies UNC shared patches to temp before extracting, escaped PowerShell + PID polling, fail-closed SHA-256) and installer/uninstaller cleanup for redirected domain folders.
   - Slimmed PyInstaller build & delta patch (`engineVersion: 1.5` lets `v1.5.0` installs upgrade via the slim delta patch) and pinned CPU-only PyTorch in Docker.

---

## [v1.5.0] — 2026-11-29

### Explanatory Title:
**Offline Simultaneous Hebrew + English OCR (Handwritten & Printed Mixed-Language Notes) and BiDi Word Export**

### Summary in Plain English:
Version `v1.5.0` adds **100% offline simultaneous Hebrew and English OCR** across both the Windows Desktop App and the Online Web Studio. Previously, Ohr HaKsav used only the Hebrew handwriting model (Mishkefet-v1), which turned English words into gibberish Hebrew letters. With v1.5.0, you can select **Hebrew Only (Fast)**, **Hebrew + English (Mixed)**, or **English Only** right from the toolbar or **Scan > OCR Language** menu. In Mixed mode, Ohr HaKsav reads both handwritten and printed English alongside Hebrew handwriting — even when Hebrew and English appear on the exact same line — and exports Microsoft Word (`.docx`) documents with proper Right-to-Left and Left-to-Right formatting.

### What Changed & How to Use It:
1. **Offline Hybrid Bilingual OCR Engine (`core/bilingual_ocr.py`, `core/ocr_engine.py`)**:
   - Combines Mishkefet-v1 (Hebrew handwriting) with Microsoft TrOCR-small-handwritten (handwritten & printed English), bundled locally for 100% offline use.
   - Uses two-stage routing: fast whole-line scoring with neural confidence + Hebrew/English word validation, plus horizontal word-valley splitting and Unicode BiDi reassembly for mixed-script lines.
2. **One-Click OCR Language Selector (`ui/main_window.py`, `web/templates/index.html`)**:
   - Choose **Hebrew Only (Fast)**, **Hebrew + English (Mixed)**, or **English Only** in the Desktop toolbar / `Scan > OCR Language` menu or the Web Studio scan options panel.
3. **BiDi-Aware Microsoft Word (`.docx`) Export (`core/docx_exporter.py`)**:
   - Pure English paragraphs export Left-to-Right, pure Hebrew paragraphs stay Right-to-Left, and mixed lines split into RTL Hebrew runs and LTR English runs so punctuation stays properly ordered in Word.

---

## [v1.2.1] — 2026-11-05

### Explanatory Title:
**Light Mode Default UX, Domain Roaming Desktop/Start Menu Shortcuts, and Reliable Process Launching**

### Summary in Plain English:
Version `v1.2.1` addresses workstation installation issues in Windows Server domain environments (such as Torah U'Mesorah) and switches the default application theme to **Light Mode**. When installing on domain workstations with Folder Redirection or Roaming Profiles, the user's Desktop and Start Menu are often hosted on a network share (e.g. `\\fileserver\userdata$\<user>\Desktop`). Previous versions attempted to write shortcuts to the local `C:\Users\<user>\Desktop` path, which is hidden by Windows Explorer. Version `v1.2.1` queries the Windows Shell APIs and Registry to resolve redirected network folders, OneDrive, and local paths, installing shortcuts in all active locations using native Windows Script Host (avoiding domain PowerShell restrictions). Furthermore, the installer now launches Ksav Kooker as an independent, detached process with the correct application working directory upon clicking **Finish**.

### What Changed & What Is Included:
1. **Light Mode Default Interface (`ui/main_window.py`)**:
   - The application now defaults to crisp, high-contrast Light Mode upon fresh launch.
   - Theme toggle button prominently displays a moon icon (`🌙`) in Light Mode and a sun icon (`☀`) in Dark Mode.
   - User theme preferences are automatically saved in `%APPDATA%\KsavKooker\ui_settings.json` and preserved across sessions.
2. **Windows Server Domain & Folder Redirection Support (`installer/setup_gui.py`)**:
   - Implemented `get_windows_desktop_dirs()` and `get_windows_start_menu_dirs()` querying `SHGetFolderPathW` (`CSIDL_DESKTOPDIRECTORY`, `CSIDL_PROGRAMS`) and Windows Explorer User Shell Folders.
   - Accurately detects and installs shortcuts to redirected domain server shares (e.g. `\\fileserver\userdata$\...\Desktop`), OneDrive, and local directories simultaneously.
3. **Zero-Dependency Native Shortcut Creation**:
   - Replaced PowerShell with native Windows Script Host (`cscript //nologo`), ensuring shortcuts are created reliably even on domain workstations with restricted PowerShell execution policies or AppLocker rules.
4. **Reliable Post-Install App Launching**:
   - Placed an explicit **"Launch Ksav Kooker now"** checkbox directly on the final wizard page.
   - Application launch now uses `subprocess.Popen` with `DETACHED_PROCESS` and `CREATE_NEW_PROCESS_GROUP`, explicitly setting `cwd` to the application directory so `KsavKooker.exe` loads its dependencies and stays running when the installer exits.

---

## [v1.2.0] — 2026-11-05

### Explanatory Title:
**In-App Update Checker (GitHub Cloud & Local Network Share Channels) with Clean Upgrade Process**

### Summary in Plain English:
Version `v1.2.0` introduces a dedicated **"Check for Updates..."** tool inside the **Help** menu (<kbd>Ctrl+U</kbd>), paired with an intelligent upgrade engine that resolves file-locking conflicts and purges obsolete application binaries. Users and network administrators can configure where Ksav Kooker looks for updates: either from the official **GitHub Cloud** (for internet-connected systems) or from a **Local Network Share / Windows Server Domain Share / USB Drive** (such as `\\fileserver\Installs\KsavKooker` or a mapped drive) for offline institutional environments. When upgrading via the setup executable, the installer automatically detects any active instance of Ksav Kooker and closes it, removes old binary files from the program directory, and ensures that personal handwriting profiles, mistake memories, custom dictionaries, and backups in `%APPDATA%` are completely preserved and untouched.

### What Changed & What Is Included:
1. **In-App Update Checker (`ui/update_dialog.py`)**:
   - Added **Help > Check for Updates...** (<kbd>Ctrl+U</kbd>) to the main menu bar.
   - Dual-channel update architecture:
     - **Official GitHub Cloud**: Fetches `version.json` over HTTPS and displays release notes and download links.
     - **Local Network Share / USB / Server Folder**: Scans a UNC path (e.g. `\\fileserver\Installs\KsavKooker`) or local drive containing `version.json` and `KsavKooker_Setup.exe`.
   - Rich update card displaying the new version number, release date, plain-English summary, and bulleted features list.
   - One-click action buttons: Launch local installer directly or open the web release page.
   - User configuration saved to `%APPDATA%\KsavKooker\ui_settings.json`.
2. **Clean Upgrade Process & Process-Lock Protection (`installer/setup_gui.py`)**:
   - **Active Process Detection**: Setup checks if `KsavKooker.exe` is currently running and terminates it before extracting files, completely avoiding Windows `PermissionError` file-locking failures.
   - **Obsolete Binary Purge**: When upgrading over an existing installation, setup purges old application binaries (`_internal/`, old `.dll`, `.pyd`, and `.exe` files) before extracting the new release, preventing orphaned file bloat and library mismatch errors.
   - **Guaranteed User Data Isolation**: Explicitly isolates application program files from user data; all personal handwriting profiles, mistake memory rules, and backups stored in `%APPDATA%\KsavKooker` remain 100% untouched.
   - **Upgrade Mode Indicator**: The setup wizard displays a clear green confirmation banner when an existing installation is detected, assuring the user that their data is safe.
3. **Automated Deployment with `version.json` (`build_exe.py`)**:
   - Deploy script now copies `version.json` alongside `OhrHaKsav_Setup.exe` into destination staging folders (e.g. `\\fileserver\Installs\OhrHaKsav` or local USB media), enabling instant offline update checking across network workstations.

---

## [v1.1.2] — 2026-11-05

### Explanatory Title:
**High-Contrast Installer & Streamlined Studio UX Overhaul (Native Menu Bar, Stacked Dropdowns, Fixed Font Clipping)**

### Summary in Plain English:
Version `v1.1.2` delivers a comprehensive visual and user experience overhaul for **Ksav Kooker**. It resolves the "washed out" low-contrast text reported in the Windows Setup Wizard, ensures the custom 3D dual-page emblem is always displayed, and reorganizes the main studio interface to eliminate button squishing, font truncation, and empty square character boxes. Actions have been grouped into intuitive stacked dropdowns (`⚡ Scan ▾`, `📄 Export ▾`, and a unified Profile Hub), complemented by a native Windows Menu Bar (`File`, `Scan & OCR`, `Learning & Profiles`, `View`, `Language`, `Help`) with industry-standard keyboard shortcuts.

### What Changed & What Is Included:
1. **High-Contrast Windows Setup Wizard (`installer/setup_gui.py`)**:
   - **Fixed Washed-Out Text**: Replaced pale colors on white wizard pages with deep slate WCAG AAA typography (`#0f172a` headings, `#1e293b` body text, `#047857` version badge).
   - **Guaranteed 3D Logo Rendering**: Implemented PyInstaller `sys._MEIPASS` dynamic resource locator so the brand emblem always loads correctly inside the compiled single-file installer.
   - **Standard Windows Controls**: Form directory inputs now display crisp white backgrounds with slate borders, blue focus outlines, and standard checkbox indicators.
   - **High-Visibility Navigation**: Primary `Next >` / `Finish` buttons styled in bold blue (`#2563eb`) and emerald green (`#16a34a`) with white text.
2. **Native Windows Menu Bar (`ui/main_window.py`)**:
   - Added a full top menu bar (`QMenuBar`) providing structured access to every feature:
     - **File**: Add Pages (`Ctrl+O`), Remove Page (`Del`), Clear All, Export to Word (`Ctrl+E`), Export to Text, Exit (`Alt+F4`).
     - **Scan & OCR**: Scan Current Page (`F5`), Scan All Pages (`Shift+F5`), Enhance Ink Contrast.
     - **Learning & Profiles**: Save Corrections (`Ctrl+L`), Memory Studio (`Ctrl+M`), Create New Profile.
     - **View**: Rotate Clockwise (`Ctrl+]`), Rotate Counter-Clockwise (`Ctrl+[`), Zoom In (`Ctrl++`), Zoom Out (`Ctrl+-`), Fit Window (`Ctrl+0`), Dark/Light Theme (`Ctrl+T`).
     - **Language**: English (`Ctrl+Shift+E`), עברית (`Ctrl+Shift+H`).
     - **Help**: User Guide & Documentation (`F1`), About Ksav Kooker.
3. **Streamlined Top Action Toolbar**:
   - Replaced overcrowded 13-button toolbar with an ergonomic, uncluttered layout:
     - **Brand Hub**: 3D emblem and non-collapsible `Ksav Kooker` title.
     - **`📁 Add Pages`**: Primary entry point.
     - **`⚡ Scan ▾` (Stacked Dropdown)**: Click directly to scan the current page (`F5`), or click the arrow for `Scan All Pages (Shift+F5)`.
     - **`💾 Save`**: Instantly records proofreading edits into the self-learning memory engine (`Ctrl+L`).
     - **`📄 Export ▾` (Stacked Dropdown)**: Clean menu to export to Microsoft Word (`.docx`) or Plain Text (`.txt`).
     - **Unified Profile Hub**: Shows active profile name and learned rule count (e.g., `👤 ברירת מחדל (כללי) (66) ▾`). Clicking lets the user switch profiles, add a new profile, or open the Memory Studio.
     - **Direct Shortcuts**: Quick access to `🧠 Memory`, `🌓` theme switch, `🌐 Language` pill, and `ℹ` About.
4. **Sidebar & Viewer Font / Icon Clipping Fix (`ui/theme.py`, `ui/main_window.py`)**:
   - Reduced button horizontal padding and refined CSS so small buttons (`+ Add`, `Delete`, `↻ 90°`, `↺ 90°`, `✨ Ink Enhancer`, `⛶ Fit`, `+`, `−`) render with full text and proper glyphs without clipping into empty squares.
5. **Categorized Torah Abbreviations Menu (`ui/text_editor.py`)**:
   - Sprawling inline buttons replaced with top 3 favorites (`[בס"ד] [רש"י] [תוס']`) and a stacked `[⚡ Torah Abbreviations ▾]` menu categorized into *Seforim & Rishonim* (רמב"ם, ראב"ד, רי"ף, רא"ש, etc.) and *Talmudic Terms* (נפק"מ, קמ"ל, סד"א, ח"נ, etc.).
6. **English Default Localization (`ui/i18n.py`)**:
   - Default interface launches in English with full bilingual parity.

---

## [v1.1.1] — 2026-11-04

### Explanatory Title:
**English Default UI Localization with Dynamic Language Toggle (🌐 עברית / English)**

### Summary in Plain English:
Version `v1.1.1` sets English as the default interface language across all application menus, buttons, toolbars, tooltips, dialogs, and the Windows Setup Wizard, in accordance with standard Windows productivity software conventions. For users who prefer a Hebrew interface, a prominent **"🌐 עברית / English"** language toggle has been added to the top toolbar, enabling seamless, instant runtime switching between English and Hebrew without restarting the app.

### What Changed & What Is Included:
1. **English Default User Interface (`ui/i18n.py`)**:
   - Built a comprehensive internationalization engine defaulting to clean, modern English.
   - All top-toolbar action buttons, sidebar headers, viewer controls, status messages, and proofreader tools display in English by default.
2. **Dynamic Language Switcher**:
   - Added a **"🌐 עברית / English"** button in the main top bar.
   - Clicking the toggle immediately retranslates all menus, toolbars, buttons, tooltips, and dialogs on-the-fly and remembers the user's preference in `%APPDATA%\KsavKooker\ui_settings.json`.
3. **English Windows Setup Wizard (`installer/setup_gui.py`)**:
   - Updated the setup wizard to present in clear, professional English by default with standard navigation controls (`Next >`, `< Back`, `Finish`, `Cancel`).
4. **Preserved Hebrew RTL Proofreader & Export**:
   - The document editor remains optimized for Right-to-Left Hebrew typing and Talmudic abbreviation expansion, while its surrounding statistical indicators and controls are in English.
   - Word (`.docx`) export remains formatted Right-to-Left with traditional David Hebrew typography.

---

## [v1.1.0] — 2026-11-04

### Explanatory Title:
**Multi-User Handwriting Profiles, Multi-Profile Stacking During OCR, and One-Click Backup/Restore Studio**

### Summary in Plain English:
Version `v1.1.0` introduces comprehensive multi-user handwriting profile management, multi-profile stacking during OCR, and automated backup/restore tools for Ksav Kooker. Different students, scribes, or family members often have distinct handwriting quirks and preferred abbreviations; users can now create isolated profiles for each person, switch profiles on-the-fly, or even stack multiple profiles together so the OCR engine checks rules from multiple people simultaneously during a scan. Furthermore, users can now create instant timestamped backups, save backups to USB or network storage, restore profiles with safety pre-backups, and merge colleagues' learned rules directly into their active profile.

### What Changed & What Is Included:
1. **Multi-User Handwriting Profiles (`core/learning_engine.py`)**:
   - Store learned corrections in isolated databases per scribe/student/book inside `%APPDATA%\KsavKooker\profiles\`.
   - Seamlessly creates, renames, duplicates, and deletes profiles.
   - Backward-compatible: Automatically migrates existing single-database corrections to the default profile without data loss.
2. **Top Toolbar Quick Profile Selector (`ui/main_window.py`)**:
   - Added a profile dropdown and quick "+" button right in the main window header.
   - Switch active profiles instantly while transcribing without needing to restart the app.
3. **Multi-Profile Stacking (Simultaneous Multi-Person Rules)**:
   - When transcribing notes, users can check multiple profiles in the Profile Manager.
   - Ksav Kooker dynamically stacks rules from all checked profiles during OCR, allowing a student to benefit from both a shared Yeshiva profile and their personal handwriting profile simultaneously.
4. **Backup & Restore Center (`ui/dictionary_dialog.py`)**:
   - **Quick Backup**: One-click instant timestamped backup saved to `%APPDATA%\KsavKooker\backups`.
   - **Save Backup As**: Export `.ksavbackup` files directly to a USB flash drive, external drive, or cloud folder.
   - **Safe Restore**: Restore any `.ksavbackup`, `.db`, or `.json` file as a new profile or over the active profile (with automatic safety pre-backup).
   - **Rule Merging**: Import and combine a colleague's or teacher's rules into your active profile without overwriting existing rules.
5. **Modern Tabbed Memory Studio**:
   - Redesigned the Memory Manager dialog into three organized tabs:
     - **Tab 1: 📚 כללים נלמדים בפרופיל (Active Profile Rules)**
     - **Tab 2: 👥 פרופילים ומשתמשים (Profile Manager & Stacking Checkboxes)**
     - **Tab 3: 💾 גיבוי ושחזור (Backup, Restore & JSON Sharing)**
6. **Installer Package Optimization (`build_exe.py`)**:
   - Excluded unused sub-packages (`transformers`, `scipy`, `matplotlib`, `pandas`, `onnxruntime`, `av`), significantly trimming the standalone installer and download size from 568 MB to 409 MB.

---

## [v1.0.1] — 2026-11-04

### Explanatory Title:
**Brand Visual Upgrade: Integrating Option 2 (Dual-Page Transformation Stream) Across Application, Icons, and Setup Wizard**

### Summary in Plain English:
In response to user feedback, version `v1.0.1` transitions the visual identity of **Ksav Kooker** to the **"Dual-Page Digital Transformation Stream"** 3D design (Option 2). The new emblem represents the core mission of the software: taking personal handwritten yeshiva notes and watching them dynamically transform into clean, structured, printed pages.

---

## [v1.0.0] — 2026-11-04 (Initial Release)

### Explanatory Title:
**Initial Release of Ksav Kooker: Offline Hebrew Handwriting & Torah Notes OCR Desktop Studio with Continuous Self-Learning Memory, 3D Emblem Branding, and Word Export**
