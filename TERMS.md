# Terms of Use, Privacy Notice & Chelek b'Torah Dedication
### Ohr HaKsav (אור הכתב) — Desktop App & Online Web Studio

---

## Free Use & Spiritual Dedication (*Chelek b'Torah*)

**English:**  
**Ohr HaKsav** is provided **100% free of charge** for personal, educational, and communal use and redistribution, on the condition and heartfelt request of the developer that he merit a small share (*chelek*) in the Torah learning, *chiddushim*, and *mitzvos* enhanced through the use of this software.

**עברית:**  
תוכנת **אור הכתב** ניתנת לשימוש והפצה בחינם לכל לומדי התורה, על מנת ולתנאי שלמפתח התוכנה יהיה חלק קטן וזכות בכל לימוד התורה, החידושים והשיעורים הנכתבים והנערכים באמצעותה.

---

## Privacy Notice

- **Windows Desktop App (Local OCR & Strict Offline Defaults):** All handwriting recognition, proofreading, personal scribe profiles, and exports run exclusively on your local computer — zero photos, PDFs, or notes ever leave your device. The optional English OCR model (`TrOCR`) is **strictly offline by default** and never downloads weights from Hugging Face unless you explicitly opt in (`OHR_HAKSAV_ALLOW_MODEL_DOWNLOAD=1` or `scripts/download_model.py`). On startup, the desktop app performs an optional read-only check against GitHub Releases (`version.json`) to notify you of updates; no user data is transmitted, and enabling **Strict Air-Gap Mode** (or setting `OHR_HAKSAV_OFFLINE_ONLY=1`) disables all outbound network probes completely.
- **Online Web Studio:** Uploaded notebook photos and PDFs are processed strictly in memory for OCR transcription and immediately discarded when your scan completes. We do not store, log, sell, or use your notes to train external AI models. Your learned correction rules and scribe profiles stay locally inside your own browser (`localStorage`), and optional unsaved proofreading drafts stay locally inside your browser (`IndexedDB`) until discarded or replaced.

---

## Proofreading Disclaimer ("As-Is")

Ohr HaKsav is an automated OCR and proofreading aid provided **"AS IS"** without warranty of any kind (see the [MIT License](LICENSE)). Handwriting recognition can occasionally misread letters, abbreviations, or citations — please review and proofread all transcribed *Divrei Torah* before relying on or publishing them.

---

## Open-Source License

Ohr HaKsav is released under the [MIT License](LICENSE). You are welcome to install, share, and distribute Ohr HaKsav freely across yeshivos, kollelim, schools, and personal computers while keeping this notice and the MIT License intact.
