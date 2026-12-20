# Ohr HaKsav (אור הכתב) — v1.6.10
### Offline Torah Notes & Bilingual Hebrew/English Handwriting OCR Studio
*דער קלוגער כתב-אויסלייגער פאר שיעורים און חידושי תורה • Light of the Script*

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Platform: Windows 64-bit](https://img.shields.io/badge/Platform-Windows%2064--bit-0078D6.svg?logo=windows)](https://github.com/aharonhakohen/ohr-haksav)
[![Offline: 100%](https://img.shields.io/badge/Offline-100%25%20No%20Internet-brightgreen.svg)](#key-features)
[![GUI: PyQt6](https://img.shields.io/badge/GUI-PyQt6-41CD52.svg?logo=qt)](https://www.riverbankcomputing.com/software/pyqt/)
[![Web Studio: FastAPI](https://img.shields.io/badge/Web%20Studio-FastAPI-009688.svg?logo=fastapi)](web/app.py)

---

<p align="center">
  <img src="assets/ohr_haksav.png" alt="Ohr HaKsav 3D Emblem" width="220" />
</p>

## Overview
**Ohr HaKsav (אור הכתב)** ("Light of the Script") is a **100% offline** Windows desktop application and FastAPI Online Web Studio built for yeshiva students, rebbeim, and Torah scholars. It transcribes handwritten and printed **Hebrew and English** notes (including mixed Hebrew + English lines), provides side-by-side interactive proofreading with line-box synchronization, continuously learns from your corrections, and exports properly formatted BiDi Microsoft Word documents (`.docx`).

---

## Key Features

1. **100% Offline Simultaneous Hebrew + English OCR**
   - Combines **Mishkefet-v1** (Hebrew cursive & print handwriting) with **Microsoft TrOCR-small-handwritten** (handwritten & printed English) completely offline — no internet connection or API key required.
   - Choose **Auto (Hebrew & English)**, **Force Hebrew Only**, or **Force English Only** from **`Scan & OCR > OCR Language`** in the Desktop app (or directly in the Web Studio scan options).
   - Handles both mixed pages and lines combining Hebrew and English words on the same line, with smart BiDi reading-order reassembly.
2. **WordLM-Enhanced High-Accuracy Decoding & Smart Page Cleaning**
   - High-Accuracy beam search fuses `model_assets/hebrew_words.json` with your personal scribe profile vocabulary to resolve ambiguous cursive strokes (`ב`/`כ`, `ד`/`ר`, `ו`/`י`) directly inside the neural decoder.
   - Automatic perspective dewarping, looseleaf binder-hole & margin/ruled-line cleaning (preserving red and blue pen handwriting), two-page notebook spread splitting, multi-column gutter detection, and dense handwriting line recovery.
3. **Intuitive Self-Learning Memory Studio**
   - **Atomic Hebrew Abbreviation Learning**: Cleanly learns Torah abbreviations (`רש"י`, `בס"ד`, `תוס'`, `רמב"ם`, `נפק"מ`) without mangling geresh or gershayim.
   - **Low-Friction Teaching**: Right-click any word (`🎓 Teach OCR Correction`), check **"Also learn as OCR rule"** in Find & Replace, or review all edited pages in the visual `LearnPreviewDialog`.
   - **Instant Re-Apply & Transparency**: Click **"Applied N auto-fixes"** to inspect and undo/disable any auto-applied rule in 1 click, apply newly learned rules to already-scanned pages in milliseconds without re-OCR, and undo mistakes from the **History & Undo** tab.
   - **Isolated Scribe Profiles**: Keep separate handwriting profiles per scribe/rebbe (with explicit opt-in profile stacking), stored locally in `%APPDATA%\OhrHaKsav\profiles\`.
4. **BiDi-Aware Microsoft Word (`.docx`) Export**
   - Exports Standard, Continuous, and Two-Column Sefer/Kuntres layouts with proper `<w:bidi>`, `<w:rtl>`, `<w:szCs>`, `<w:bCs>`, and `<w:iCs>` typography for Hebrew, English, and mixed paragraphs.
5. **Online Web Studio (`web/app.py`)**
   - Full side-by-side browser proofreading studio with live NDJSON progress streaming, adaptive low-confidence highlights (`F8` jump), mobile-friendly sticky line view, Find & Replace, Torah abbreviation chips, Dark Mode, English/Hebrew UI toggle, and browser-local named scribe profiles.

---

## Quick Start

### Windows Desktop App
Download **`OhrHaKsav_Setup_v1.6.10.exe`** (or latest) from [GitHub Releases](https://github.com/aharonhakohen/ohr-haksav/releases).

### Running from Source
```bash
git clone https://github.com/aharonhakohen/ohr-haksav.git
cd ohr-haksav
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python scripts/download_model.py --english
python main.py
```

### Running the Online Web Studio Locally
```bash
pip install -r requirements-web.txt
uvicorn web.app:app --host 0.0.0.0 --port 8080
```

### Running Tests
```bash
pytest tests/ -v
```

### Building the Windows Installer & Delta Patch
```bash
python build_exe.py --force
```

---

## Free Use, Terms & *Chelek b'Torah* Dedication
**Ohr HaKsav** is provided **100% free of charge** for personal, educational, and communal use and redistribution, on the condition and heartfelt request of the developer that he merit a small share (*chelek*) in the Torah learning, *chiddushim*, and *mitzvos* enhanced through the use of this software.

> תוכנת **אור הכתב** ניתנת לשימוש והפצה בחינם לכל לומדי התורה, על מנת ולתנאי שלמפתח התוכנה יהיה חלק קטן וזכות בכל לימוד התורה, החידושים והשיעורים הנכתבים והנערכים באמצעותה.

See [TERMS.md](TERMS.md) for the full Terms of Use & Privacy Notice, and [LICENSE](LICENSE) for the MIT License. Developed for Torah u'Mesorah Lakewood Teachers Center & the Yeshiva community.
