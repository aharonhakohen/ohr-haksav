# Ohr HaKsav (אור הכתב) — Complete Tutorial for All Versions
### Including a Deep Dive into How the Self-Learning Memory System Works

This guide covers **every edition** of Ohr HaKsav: the **Windows Desktop App** (`v1.7.0+`, 100% offline), the **Online Web Studio** (`Ohr HaKsav Online`), and **Running from Source / Optional Power-User Add-Ons** — plus a version-by-version history (`v1.6.0`–`v1.7.0`) and a complete breakdown of how the **Learning** engine really works behind the scenes.

---

## 1. Which Version / Edition Should You Use?

| Feature | Windows Desktop App (`OhrHaKsav.exe`) | Online Web Studio (`Ohr HaKsav Online`) | Source / Power-User CLI |
| :--- | :--- | :--- | :--- |
| **Where it runs** | Windows 64-bit PC (installed locally) | Any modern browser (Windows, Mac, Chromebook, iPhone, Android) | Python 3.12+ (Windows / Linux / macOS) |
| **Privacy & network** | **100% offline** (no note images leave your PC). Optional Strict Air-Gap Mode blocks even update checks. | Processed strictly in server **RAM** and discarded immediately after scanning. Never saved on disk. | 100% local offline (plus optional loopback-only Ollama VLM) |
| **Batch size & formats** | Unlimited multi-page notebooks & saved `.ksav` projects (JPG, PNG, WebP, BMP, TIFF, PDF; HEIC with `pillow-heif`) | Up to **20 pages** per scan (`25 MB` per file, `80 MB` total), including iPhone `.heic`/`.heif` & `.pdf` | Same as Desktop/Web |
| **Draft recovery** | Auto-saved session restore + named **`.ksav` Project** files (`Ctrl+Alt+S`) | Browser **IndexedDB** draft recovery banner | Depends on mode run |
| **OCR engines bundled** | Mishkefet-v1 (HE handwriting), TrOCR-small (EN handwriting), `heocr-reader-modern` (printed HE/EN), `heocr-reader-print-v1.1` (sefer/Rashi/niqqud) | Same 4 engines on the server | Can also download optional larger **`trocr-base-handwritten`** (`--english-base`) |
| **Learned rules storage** | **SQLite `.db` per scribe profile** in `%APPDATA%\OhrHaKsav\profiles\` | Browser **`localStorage`** per named scribe profile | Same as Desktop or Web |
| **Advanced Learning features** | Exact rules, contextual acronyms, **character-confusion tracking**, **WordLM beam-search vocab fusion**, **profile stacking**, **History & Undo snapshots**, **line-crop dataset export** | Exact rules, contextual acronyms, built-in cursive swaps, **WordLM beam-search vocab fusion** (sent per scan), per-profile **`.json`** import/export, **Applied Auto-Fixes** 1-click Disable & Undo | Full access to both |
| **Rule sharing between editions** | Export/Import **`.json`** directly in Memory Studio (`Ctrl+M`) | Export/Import **`.json`** directly in **My Learned Rules** | Compatible **`.json`** format |
| **Exports** | `.docx`, `.txt`, `.md`, BiDi `.html`, `.pdf` (if LibreOffice installed) | `.docx`, `.md`, BiDi `.html`, `.pdf` (server LibreOffice) | Same |

> **Upgrading from an older version or `Ksav Kooker`?**
> Your learned rules, profiles, and settings live in `%APPDATA%\OhrHaKsav` (and older `%APPDATA%\KsavKooker` profiles migrate automatically). Installing a newer `OhrHaKsav_Setup_vX.Y.Z.exe` **never** deletes your profiles.

### Version History at a Glance (`v1.6.0` – `v1.7.0`)
Check **Help → About Ohr HaKsav...** (Desktop) or the version pill next to the title (Web Studio):

| Version | Major Additions |
| :--- | :--- |
| **`v1.6.0` – `v1.6.1`** | Atomic Torah abbreviation learning (`רש"י`, `בס"ד`, `תוס'`), isolated scribe profiles, History & Undo, Memory Studio redesign, `WordUnigramLM` beam search, online Web Studio. |
| **`v1.6.2`** | **Auto Hebrew & English OCR** by default with lazy loading (pure-Hebrew pages skip loading TrOCR); *Chelek b'Torah* Terms & Privacy Notice. |
| **`v1.6.3`** | Eliminated `000 000...` blank-line hallucinations; blank underline & empty checkbox filtering; dim-paper normalization; English beam rescoring & optional `trocr-base-handwritten`; Web click-to-remove line & drag-to-rescan region. |
| **`v1.6.4`** | Stopped partial-page drops (indented paragraphs, half-shadowed desks, margin notes); Torah/Aramaic vocab boost; writer-specific `char_confusions` tracking; exact Undo snapshots; Desktop visual QA (`Remove Line`, `Cleaned` preview, amber uncertain boxes). |
| **`v1.6.5`** | Fail-closed SHA-256 updater & staged installer; stopped unconditional rewriting of valid Torah words (`שיעורא`, `שיעורה`, `שיעורו`); per-acronym disable; full Hebrew RTL Web Studio modals. |
| **`v1.6.6`** | Replaced pickle lexicon with safe UTF-8 JSON (`hebrew_words.json`, 216k entries); lazy PyTorch load; Web IndexedDB draft autosave & full-res region crop; strict CSP; clarified `Ctrl+S` (`.txt`) vs `Ctrl+Alt+S` (`.ksav`). |
| **`v1.6.7`** | Ink-safe perspective dewarp; cool/gray margin-line detection; 6 handwriting presets; Bleed-Through Cleaner; opt-in loopback-only local Ollama VLM; dual-font smart `.docx` + `.md`/`.html`/`.pdf` exports; Auto-Sort pages; corrected line-crop dataset export; 1-click `RTL ⇄ LTR` toggle. |
| **`v1.6.8`** | Fixed Setup Wizard license checkbox bug; added offline **Typed / Printed Hebrew & English OCR** (`heocr-reader-modern`, ~16.9 MB) and automatic typed-page rescue in `Auto` mode. |
| **`v1.6.9`** | Added **Sefer / Rashi / Niqqud** preset (`heocr-reader-print-v1.1`, ~16.6 MB, combining-mark-safe BiDi), opt-in **Fast-Extract Digital PDF Text**, and Web Studio **HEIC upload + direct `.pdf` export**. |
| **`v1.6.10`** | Drops orphan bottom descender/ruled-line slivers, blocks TrOCR alphabet-sequence hallucinations (`a b c d...`) and stray short English hallucinations on Hebrew-majority pages, fixes Qt6 RTL wrapped-line alignment (`AlignAbsolute`), adds safe Torah/Aramaic rules & lexicon priors, and adds live elapsed timer/ETA/bilingual progress ticks to Web Studio. |
| **`v1.6.11`** | Paper-relative yellow/warm legal-pad rule cleaning, crescent binder-hole cleanup, margin list-marker protection (`1)`–`9)`), single-column gutter guard & LTR row stitching, mixed English/Hebrew BiDi reading order & inline-word preservation, Yeshivish vocabulary & safe incremental rule sync, newest-first camera-batch auto-ordering, Desktop toolbar OCR mode selector & cosmetic zoom boxes, plus Web Studio bilingual direction detection & 1-click `⇄ RTL/LTR` toggle. |
| **`v1.7.0`** | Background startup pre-warming of all OCR models, 2400px working-image scaling with exact original-pixel box mapping, default **Fast-Extract Digital PDF Text** (`<0.1s`), upfront ~50ms automatic Printed & Sefer/Niqqud detection in default `Auto (HE+EN)` mode (~2s/page instead of ~50s), exact combining-mark *niqqud* cluster order & *maqaf* lexicon validation, improved mixed Hebrew + English handwritten word splitting & Stage 2 word classification, native Desktop `.heic`/`.heif` support, and `engineVersion: "1.7"` self-healing updater check. |

> If upgrading Desktop from **`v1.6.x` or older**, install the **full Setup installer** (`OhrHaKsav_Setup_v1.7.0.exe`) so you receive the bundled `onnxruntime` printed/sefer models and `pillow-heif` HEIC support (the in-app updater selects the full installer automatically when `engineVersion` changes).

---

## 2. Quick-Start Workflow (Every Edition)

### A. Windows Desktop App (100% Offline)
1. **Add Pages (`Ctrl+O`)**: Click **📁 Attach Pages** / **+ Add**, or drag-and-drop photos/PDFs into the left sidebar. Use **File → Auto-Sort Pages by Page #** if phone photos came in out of order.
2. **Choose the right Language & Style (if needed)**:
   - Open **Scan & OCR → OCR Language**: keep **Auto — Hebrew & English** for mixed notes, or choose **Force Hebrew Only** for pure Hebrew handwritten notes (fastest and prevents stray English hallucinations on specks/descenders!).
   - Open **Scan & OCR → Text & Style Preset** to match your page (see Section 3 below).
   - Enable **✨ High-Accuracy Mode** (`beam=10`) to fuse your profile's Torah vocabulary directly into the neural decoder.
3. **Scan**: Press **`F5`** (current page) or **`Shift+F5`** (all unscanned pages). Use **`Scan ▾ → Re-scan All Pages`** if you want to re-run pages with newer settings or models.
4. **Proofread side-by-side**:
   - Click any dashed amber box (or press **`F8`**) to jump straight to uncertain lines (`< 55%` EN, `< 75%` HE/Mixed).
   - Click a bad overlay box → **Remove Line** (with **Undo Remove**) to drop stray/noise boxes without losing `Ctrl+Z` text undo.
   - Draw a box with **✂ Region (`Ctrl+R`)** to re-scan just a margin note (*hagahah*) or stubborn word.
   - Press **`Ctrl+F` / `Ctrl+H`** for Find & Replace across the page or the entire notebook.
   - Click **🧼 Cleaned** to see the exact preprocessed image the OCR engine read.
5. **Save & Learn (`Ctrl+L`)**: Approve safe correction pairs into your writer profile (deep dive in Section 4!).
6. **Save Project vs. Export**:
   - **`Ctrl+Alt+S`** — Save **Project (`.ksav`)**: preserves all pages, rotations, edits, and your linked scribe profile so you can resume later.
   - **`Ctrl+E`** — Export **Microsoft Word (`.docx`)** (Standard, Continuous, or Two-Column Sefer/Kuntres, dual Hebrew/English fonts, smart headings/underlines).
   - **`Ctrl+S`** — Export **Plain Text (`.txt`)** (text only, UTF-8).
   - **File menu** also exports **Markdown (`.md`)**, **BiDi HTML / Google Docs (`.html`)**, and **Print-Ready PDF (`.pdf`)** (PDF requires LibreOffice installed locally; otherwise export `.docx`/`.html` and Print → Save as PDF).

### B. Online Web Studio (Browser / Mobile / Mac / Chromebook)
1. **Attach pages**: Drop up to 20 images/PDFs (including iPhone `.heic`/`.heif`), or tap **📷 Take Photo** on a phone/tablet. Rotate sideways thumbnails directly in the queue before scanning.
2. **Pick options**:
   - **🌐 Language**: `Auto (Hebrew & English)`, `Force Hebrew Only` *(best for pure Hebrew notes!)*, or `Force English Only`.
   - **✍ / 🖨 Style**: Pick from the same 10 presets (`Auto`, `Typed / Printed`, `Sefer / Rashi / Niqqud`, `Hebrew Cursive`, etc.).
   - Toggle **Looseleaf Paper Cleaner** (on by default), **Shadow & Lighting Cleaner**, **Bleed-Through Cleaner**, **Auto-Crop & Flatten Desk** (on by default), **Split Two-Page Spread**, **Fast-Extract Digital PDF Text**, and **High-Accuracy Mode**.
3. **Click ⚡ Scan Pages**: Progress streams live; you can **⏹ Cancel Scan** anytime.
4. **Proofread & fix**:
   - Tap/click any line box on the left to jump right to that line; press **`F8`** for adaptive low-confidence highlights (`0.68–0.88` EN, `0.80–0.945` HE/Mixed).
   - Use **×** on a selected box (**✕ Remove Line** + **↩ Undo**) to delete false lines.
   - Click **✂ Region** and drag over any area (mouse or touch) to re-scan at full resolution, then **Replace Selected Line**, **Insert at Cursor**, **Append Line**, or **Copy**.
   - Toggle **✒ Ink** for a visual contrast boost while proofreading faint writing.
   - Use **Ctrl+F** Find & Replace — check **Learn as rule** to save a replacement directly into your active browser profile!
   - Drafts auto-save in your browser's **IndexedDB** so a closed tab shows a **Restore Draft** banner next time.
5. **Click 🎓 Save & Learn Mistakes**: Check only safe rules, optionally check **⚡ Also apply new rules to my other scanned pages**, and click **Save Selected Rules**.
6. **Export**: Click **📝 Export to Word (.docx)** to download `.docx`, **Markdown (.md)**, **HTML / Docs**, or **PDF (.pdf)**.

### C. Running from Source & Power-User Add-Ons
```bash
git clone https://github.com/aharonhakohen/ohr-haksav.git
cd ohr-haksav
python -m venv venv
venv\Scripts\activate            # On macOS/Linux: source venv/bin/activate
pip install -r requirements.txt  # Or requirements-web.txt for Web Studio
```
**Download models** (offline-safe after downloading):
```bash
python scripts/download_model.py                 # Mishkefet-v1 Hebrew handwriting (required)
python scripts/download_model.py --english       # TrOCR-small English handwriting
python scripts/download_model.py --english-base  # Optional larger TrOCR-base (better on messy/ALL-CAPS EN)
python scripts/download_model.py --printed       # heocr-reader-modern (typed/printed HE & EN)
python scripts/download_model.py --sefer         # heocr-reader-print-v1.1 (Rashi, Vilna Talmud, niqqud)
```
**Run Desktop or Web Studio:**
```bash
python main.py                                   # Windows/PyQt6 Desktop Studio
uvicorn web.app:app --host 0.0.0.0 --port 8080   # Online Web Studio locally
```
**Optional environment variables:**
- `OHR_HAKSAV_OFFLINE_ONLY=1` — Strict air-gap policy (blocks every outbound network probe; TAG / filter safe).
- `OHR_HAKSAV_ENGLISH_MODEL=base` or `small` — Choose between `trocr-base-handwritten` and `trocr-small-handwritten` (`auto` prefers `base` if installed).
- `OHR_HAKSAV_LOCAL_VLM_ENABLED=1` — Enables opt-in **loopback-only** Ollama VLM refinement (`http://127.0.0.1:11434`, e.g., `qwen2.5vl:7b`). Strictly refuses non-loopback hosts and redirects so images never leave your PC.
- `OHR_HAKSAV_CPU_THREADS=4` — Override PyTorch CPU thread count.
- `OHR_HAKSAV_MODEL_DIR=/path/to/models` — Point to a shared model folder.

**School / Yeshiva Domain Deployments (Desktop):**
In **Check for Updates → Update Source & Settings**, point workstations to a local UNC share (e.g., `\\fileserver\Installs\OhrHaKsav`) containing `version.json` and the SHA-256-verified installer/patch, or enable **Strict Air-Gap Mode**. On shared lab PCs, run **File → Privacy Wipe** when done to clear open pages and temp caches while keeping user profiles intact.

---

## 3. Choosing the Best Preset & Language Settings

| If your page is… | Best Language | Best Style Preset | Extra Toggles |
| :--- | :--- | :--- | :--- |
| **Pure Hebrew cursive notes** (like Dovid's *chiddushim*) | **Force Hebrew Only** | **Hebrew Cursive** | **High-Accuracy Mode** ON, Looseleaf Cleaner ON |
| **Hebrew block / square handwriting** | **Force Hebrew Only** | **Hebrew Block** | Looseleaf Cleaner ON |
| **Mixed Hebrew + English notes** | **Auto (Hebrew & English)** | **Auto** | **High-Accuracy Mode** ON |
| **English-only handwriting** | **Force English Only** | **English Block Print** or **English Cursive** | High-Accuracy ON (`num_beams=3` + English LM) |
| **Faint pencil or thin paper (ink showing from back)** | Match page | **Faint Pencil / Thin Paper** | Automatically enables **Bleed-Through Cleaner** + contrast boost |
| **Printed handout / Word / Google Docs photo** | Match page or Auto | **Typed / Printed (HE & EN / HE / EN)** | Reads in ms/line via `heocr-reader-modern` |
| **Gemara / Rashi / Vilna Talmud / siddur / niqqud** | **Force Hebrew Only** | **Sefer / Rashi / Niqqud** | Preserves vowel points & combining marks |
| **Born-digital PDF from Word, Google Docs, or Sefaria** | Match page | Any | Enable **Fast-Extract Digital PDF Text** (auto-falls back to OCR on scanned pages!) |
| **Open two-page notebook photo** | Match page | Match page | Enable **Split Two-Page Spread** (splits Right → Left for Hebrew) |

> **Why did `he+en` produce weird English on pure Hebrew notes?**
> On pure Hebrew pages, `Auto (Hebrew & English)` skips English OCR on high-confidence Hebrew lines. However, if a speck, ascender loop, or thin bottom descender strip fails Hebrew confidence, TrOCR tries to read that strip as English and can hallucinate short words (`it`) or nonsense (`a b c d...`). Switching to **Force Hebrew Only** eliminates that completely.

---

## 4. Deep Dive: How the "Learning" System Really Works

**Important to know:** Clicking **Save & Learn** does **not** retrain the neural-network weights on your computer during proofreading (retraining a vision model takes hundreds/thousands of labeled lines and a GPU). Instead, it powers a **fast, 4-layer adaptive memory engine** that takes effect **immediately on the very next scan** — with zero wait, zero cloud upload, and full 1-click Undo!

```mermaid
flowchart TD
    A["1. Page Image -> Line Crops"] --> B["2. Neural OCR (Mishkefet-v1 / TrOCR)"]
    L4["Layer 4: Profile Vocabulary (vocabulary table)"] -. "Fuses into beam search when High-Accuracy is ON" .-> B
    B --> C["3. Layer 1: Exact Replacement Rules (Single-pass, longest-first, atomic abbreviations)"]
    C --> D["4. Layer 2: Context-Gated Torah Acronyms (e.g. 'כתב ראש' -> 'כתב רא&quot;ש')"]
    D --> E["5. Layer 3: Smart Cursive-Confusion Swaps (Built-in + learned writer char_confusions >= 2x)"]
    E --> F["6. Editor Text + 'Applied auto-fixes' Inspector"]
    F --> G{"You proofread & fix errors"}
    G --> H["Save & Learn (Ctrl+L) / Right-Click Teach / Find & Replace"]
    H --> I["Updates Active Profile DB / Browser JSON"]
    I --> L4
    I --> C
    I --> E
    G -. "Optional (Desktop)" .-> J["Export Corrected Line Crops (crops/*.png + manifest.jsonl) for future neural fine-tuning"]
```

### Layer 1: Exact Replacement Rules (`replacements`)
- Compares **baseline post-OCR text** against **edited text** using an **atomic Hebrew tokenizer** (`core/rule_engine.py`) that keeps geresh (`'`, `׳`) and gershayim (`"`, `״`) glued to the word (`רש"י`, `בס"ד`, `תוס'`, `רמב"ם`, `נפק"מ`).
- Ignores punctuation-only noise edits and identical pairs, extracts up to **3-word spans**, and shows a **preview checklist** with surrounding context so *you* choose which rules to save.
- Applies in a **single longest-first pass** using Unicode word boundaries (`'`, `"`, `׳`, `״` included).
- **English isolation**: Hebrew rules and cursive swaps never fire on pure-English lines (`line_lang == "en"`). English capitalization variants (`"in"` vs `"In"`) coexist cleanly.
- Repeated confirmations increment `count`; changing the target resets `count` to `1`.

### Layer 2: Context-Gated Torah Acronyms
Ambiguous everyday Hebrew words (`ראש`, `הנציב`, `פני`, `תום`, `צל`) are **never** rewritten unconditionally.
- `ראש` → `רא"ש` and `הנציב` → `הנצי"ב` expand **only** inside unambiguous rabbinic phrases (e.g., `דברי ראש`, `שיטת ראש`, `לדעת ראש`, `כתב ראש`, `בשיטת הנציב`, `עיין הנציב`).
- Each contextual acronym can be disabled individually.

### Layer 3: Smart Cursive-Confusion Swaps (`char_confusions`, Desktop + Built-in Pairs)
For remaining unknown Hebrew words (4+ letters) that are not common dictionary words:
1. Tests stripping a phantom trailing `ן` glued from a vertical red margin line.
2. Tests single-character swaps across built-in pairs (`ב↔כ↔צ`, `ד↔ר`, `ו↔י↔ן`, `ק↔ת`, `ת↔ח↔ה`, `ס↔ם`, `נ↔ז`) **plus** writer-specific substitutions learned automatically in `char_confusions` once seen **≥ 2 times** (Desktop).
3. Replaces **only** on a **unique** match in `TORAH_CURSIVE_TARGETS` / profile vocabulary (`frequency >= 2`) or an unambiguous high-frequency lexicon word (`count >= 120`, `5×` ahead of any runner-up). Common real Hebrew words (`count >= 20`) and disabled words are protected.

### Layer 4: High-Accuracy Beam-Search WordLM Fusion (`vocabulary`)
- Every Hebrew word (2+ chars, keeping geresh/gershayim attached) in your **corrected text** increments its frequency in `vocabulary` (Desktop) or is extracted from active browser rules (Web Studio).
- With **High-Accuracy Mode** (`beam_width=10`) enabled, those words are fused into `WordUnigramLM` alongside the 216k-word Hebrew dictionary and permanent Torah/Aramaic priors — guiding the neural decoder **while** it reads the handwriting strokes.

### Bonus Layer 5 (Desktop Only): Active-Learning Dataset Export
Under **Learning & Profiles → Export Corrected Line Crops (Dataset)...**, aligned edited lines (pages where line count did not change) export as `crops/*.png` + `manifest.jsonl` strictly to a local folder for optional future neural fine-tuning.

---

### Real Worked Example: What to Teach vs. What NOT to Teach
From real Bava Kamma cursive notes:
- **DO check** unambiguous OCR errors:
  - `עמב → עמ"ב`, `במ → ב"מ`, `אצ → א"צ`, `אהן → אה"נ`, `עג → ע"ג`
  - `מיקיה → מיניה` (also teaches `ק → נ`!), `שנקגלגל → שנתגלגל` (also teaches `ק → ת`!)
  - `צרורון / צרורום / צרורוך → צרורות`, `עביין → עדיין`, `ואפיו → ואפילו`, `ישלהעיר → יש להעיר`, `ומילאי → וממילא`
- **UNCHECK ambiguous real Hebrew words** so they don't corrupt future notes:
  - `בליל → הדליל` (breaks `בליל שבת`), `קש → נ"ש` (straw), `אם → א"כ` (if), `בלי → כלי` (without), `ציון → כיון` (Zion), `מיה`, `כ`, `כחלה`, `אפם`, `אכיש`.
  - Tip: Fix them in the editor and uncheck the rule — your page stays fixed, your **WordLM vocabulary** still learns the true word (`הדליל`, `מיניה`, `נ"ש`), and no risky global rule is saved!

### All 4 Ways to Teach & 3 Ways to Undo
- **Teach**: (1) **Save & Learn** (`Ctrl+L`), (2) Right-click word → **Teach OCR Correction for Selection...** (Desktop), (3) **Find & Replace** (`Ctrl+F` / `Ctrl+H`) with **"Also learn as rule"** checked, (4) Manual Add in **Memory Studio** (`Ctrl+M` Desktop / **My Learned Rules** Web).
- **Undo / Fix a bad rule**: (1) Click **`✨ N auto-fixes ▾`** → **Disable & Undo** (overrides built-ins & stacked profiles too!), (2) Desktop **`Ctrl+M` → History & Undo → Undo Last Learn** (restores exact pre-edit rule snapshots, `vocabulary`, and `char_confusions`), (3) Uncheck **Active** or delete rules in Memory Studio / My Learned Rules.

---

## 5. Managing Scribe Profiles, Stacking & Sharing
- **Keep separate profiles per writer** (`Dovid`, `Rav's Shiur 5786`, `Chavrusa`). Profiles are isolated by default.
- **Stacking (Desktop only)**: Check multiple profiles in **`Ctrl+M` → Profiles & Users**. Your **Active Profile** always wins, and rules disabled (`is_active = 0`) in your Active Profile stay disabled even if a secondary profile enables them.
- **Share rules between Desktop and Web**: Export/Import **`.json`** seamlessly in both apps.
- **Backups (Desktop)**: `Ctrl+M` → **Backup & Restore** supports Quick Backup, Save As (`.db` / `.ohrhaksav` / `.ksavbackup`), Restore as New Profile, Restore into Active Profile, and Merge Rules from File.
- **Web Studio storage**: Rules live locally in browser `localStorage` — click **Export `.json`** periodically to back them up across browsers/devices.

---

## 6. Exporting Clean Documents
Both Desktop (`Ctrl+E`) and Web Studio (**Export to Word**) support `Standard`, `Continuous Flow`, and `Two-Column Sefer / Kuntres` layouts, dual **Hebrew + English fonts**, **Auto / LTR / RTL** base direction, **Smart Formatting** (headings, bold item numbers, underlines, `[unclear]` tags, sub-lists), **Markdown (`.md`)**, **BiDi HTML / Google Docs (`.html`)**, and **PDF (`.pdf`)** (local Desktop PDF requires LibreOffice; otherwise print `.docx`/`.html` to PDF).

---

## 7. Quick Keyboard Shortcuts (Desktop)

| Shortcut | Action |
| :--- | :--- |
| `Ctrl+O` | Add notebook pages / PDFs |
| `F5` / `Shift+F5` | Scan current page / Scan all unscanned pages |
| `Ctrl+Shift+F5` | Re-scan all pages (overwrite) |
| `Ctrl+R` | Scan drawn region (margin note / single word) |
| `F8` | Jump to next uncertain line |
| `Ctrl+F` / `Ctrl+H` | Find / Find & Replace (+ Learn rule option) |
| `Ctrl+L` | Save & Learn Mistakes (review checklist) |
| `Ctrl+M` | Open Memory Studio (Rules, Profiles, History & Undo, Backup) |
| `Ctrl+Alt+S` / `Ctrl+Shift+O` | Save / Open multi-page Project (`.ksav`) |
| `Ctrl+E` / `Ctrl+S` | Export Word (`.docx`) / Export Plain Text (`.txt`) |
| `Ctrl+I` | Enhance ink / contrast |
| `Ctrl+]` / `Ctrl+[` | Rotate 90° CW / CCW |
| `Ctrl++` / `Ctrl+-` / `Ctrl+0` | Zoom in / Zoom out / Fit window |
| `Ctrl+T` / `Ctrl+Shift+S` | Toggle Dark/Light theme / Toggle word stats bar |
| `Ctrl+U` / `F1` | Check for updates / Open built-in User Guide |

---

## 8. Troubleshooting Checklist

| Symptom | Cause | Fix |
| :--- | :--- | :--- |
| **Random English lines (`it`, `a b c d...`) on Hebrew notes** | `Auto (he+en)` sent a speck or bottom descender strip to TrOCR | Switch **OCR Language → Force Hebrew Only**, or remove the line box via **Remove Line** |
| **Wrapped Hebrew words stick to the left edge (Desktop)** | Qt6 mirrored `AlignRight` without `AlignAbsolute` | Update to the build with `AlignRight | AlignAbsolute` in `ui/text_editor.py` |
| **Good words suddenly getting replaced** | An ambiguous rule (`אם → א"כ`, `בליל → הדליל`) was learned | Click **`✨ N auto-fixes ▾`** → **Disable & Undo**, or uncheck in **Memory Studio** |
| **Typed PDF / handout outputs gibberish** | Scanned with cursive handwriting model | Switch **Text & Style Preset → Typed / Printed** (or **Sefer / Rashi / Niqqud**), or enable **Fast-Extract Digital PDF Text** for digital PDFs |
| **Faint pencil or bleed-through** | Low contrast / reverse-side ink | Select **Faint Pencil / Thin Paper** preset |
| **Sideways photo or missed margin note** | Bad orientation or margin noise filter | Rotate with `Ctrl+]` / `Ctrl+[` before scanning; use **✂ Region (`Ctrl+R`)** for margin notes |
| **Still stuck?** | App crash / unexpected scan | Email `support@torahdesk.org` with a screenshot of the error and (if safe) a cropped example of the misread line. |
