(function () {
  const APP_CONFIG = (function () {
    try {
      const el = document.getElementById("app-config");
      if (el && el.textContent) {
        const parsed = JSON.parse(el.textContent);
        if (parsed && typeof parsed === "object") return parsed;
      }
    } catch (_) {}
    return {};
  })();
  void APP_CONFIG;

  const LEGACY_STORAGE_KEY = "ohr_haksav_user_rules_v1";
  const PROFILES_STORAGE_KEY = "ohr_haksav_profiles_v2";
  const ACTIVE_PROFILE_KEY = "ohr_haksav_active_profile_v2";
  const THEME_STORAGE_KEY = "ohr_haksav_theme";
  const UI_LANG_STORAGE_KEY = "ohr_haksav_ui_lang";
  const DEFAULT_PROFILE = "Default";

  const DRAFT_DB_NAME = "ohr_haksav_drafts";
  const DRAFT_STORE_NAME = "drafts";
  const DRAFT_KEY = "latest";
  const DRAFT_AUTOSAVE_DEBOUNCE_MS = 1200;
  const MAX_REGION_CROP_SIDE = 2400;

  const MAX_PAGES = 20;
  const MAX_FILE_BYTES = 25 * 1024 * 1024;
  const MAX_TOTAL_BYTES = 80 * 1024 * 1024;
  const ALLOWED_EXTS = [".jpg", ".jpeg", ".png", ".webp", ".heic", ".heif", ".bmp", ".tif", ".tiff", ".pdf"];
  const TORAH_CHIPS = ['בס"ד', 'רש"י', "תוס'", 'רמב"ם', "גמ'", 'עיי"ש', 'קמ"ל', 'נפק"מ', 'א"כ', 'עכ"ל'];

  // Compact EN / HE UI translations
  const I18N = {
    en: {
      brand_sub: "Hebrew handwriting transcription, proofreading & Word export in your browser",
      all_tools: "← All Tools",
      download_windows_btn: "Download Windows App (Offline) ↗",
      privacy_notice_short: "<strong>Privacy &amp; Speed:</strong> Processed in RAM, discarded right after scanning.",
      details_btn: "Details",
      privacy_notice: "<strong>Privacy &amp; Speed:</strong> Notebook photos are processed in server RAM and discarded immediately after scanning — never saved on disk. Learned corrections are stored privately in your browser.",
      offline_prompt: "Need 100% offline use or 50+ page batches?",
      offline_link: "Get the Windows Desktop App",
      step1_title: "1. Attach Notebook Pages",
      step1_sub: "Upload photos or PDFs (up to 20 pages per scan), rotate if sideways, and choose cleaning options.",
      drop_main: "<strong>Drop notebook photos or PDFs here</strong> or click to browse",
      drop_hint: "Supports <bdi dir=\"ltr\">.jpg</bdi>, <bdi dir=\"ltr\">.png</bdi>, <bdi dir=\"ltr\">.webp</bdi>, <bdi dir=\"ltr\">.heic</bdi>, <bdi dir=\"ltr\">.bmp</bdi>, <bdi dir=\"ltr\">.tif</bdi>, <bdi dir=\"ltr\">.tiff</bdi>, and <bdi dir=\"ltr\">.pdf</bdi> (max 25 MB per file, 80 MB total)",
      camera_hint: "On a phone or tablet?",
      take_photo: "📷 Take Photo",
      opt_lang: "🌐 OCR Language:",
      opt_lang_aria: "OCR Language",
      default_profile_label: "Default",
      rules_empty: "No personal rules saved in this profile yet. Built-in Yeshiva abbreviations are already active automatically.",
      rules_no_match: "No matching rules found.",
      rule_disabled_tag: "Disabled",
      opt_lang_auto: "✨ Auto (Hebrew & English)",
      opt_lang_he: "Force Hebrew Only",
      opt_lang_en: "Force English Only",
      opt_looseleaf: "Looseleaf Paper Cleaner",
      opt_shadows: "Shadow & Lighting Cleaner",
      opt_bleedthrough: "Bleed-Through Cleaner",
      opt_preset: "✍ / 🖨 Style:",
      opt_autocrop: "Auto-Crop & Flatten Desk",
      opt_spread: "Split Two-Page Spread",
      opt_digital_pdf: "Fast-Extract Digital PDF Text",
      opt_beam: "High-Accuracy Mode",
      opt_slower: "(slower)",
      scan_pages: "⚡ Scan Pages",
      clear_pages: "Clear Pages",
      cancel_scan: "⏹ Cancel Scan",
      upload_more: "➕ Upload More / Re-scan",
      clear_session_btn: "Clear Draft",
      restore_draft_btn: "Restore Draft",
      discard_draft_btn: "Discard",
      rules_short: "Rules",
      step2_title: "2. Proofread, Teach & Export",
      step2_sub: "Click any handwritten line on the left (or press F8 for uncertain lines) to jump cleanly to that line.",
      export_docx: "📝 Export to Word (.docx)",
      orig_page: "Original Page",
      show_boxes: "Boxes",
      copy_page: "📋 Copy",
      copy_all: "📋 Copy All",
      learn_as_rule: "Learn as rule",
      editor_tip: "Dashed amber boxes mark uncertain lines · Press F8 to cycle · Ctrl+F to Find & Replace.",
      terms_btn: "📜 Terms & Privacy",
      close_label: "Close",
      done_btn: "Done",
      cancel_btn: "Cancel",
      learn_modal_title: "🎓 Save & Learn Mistakes",
      select_all_btn: "Select All",
      deselect_all_btn: "Deselect All",
      col_your_fix: "Your Fix",
      reapply_other_pages: "⚡ Also apply new rules to my other scanned pages",
      manage_rules_btn: "Manage Rules",
      save_selected_rules_btn: "Save Selected Rules",
      applied_fixes_title: "✨ Applied Auto-Fixes on This Page",
      applied_fixes_desc: "Review exact replacements automatically applied to this page. Click <strong>Disable &amp; Undo</strong> on any unwanted fix to revert it immediately and disable that rule (including built-in defaults) for your active profile.",
      export_modal_title: "📝 Export to Microsoft Word (<bdi dir=\"ltr\">.docx</bdi>)",
      exp_doc_title_lbl: "Document Title",
      exp_doc_subtitle_lbl: "Subtitle (optional)",
      exp_doc_subtitle_ph: "e.g. Tractate Bava Kamma",
      exp_author_lbl: "Author / Maggid Shiur (optional)",
      exp_author_ph: "Author name",
      exp_font_lbl: "Hebrew Font",
      exp_en_font_lbl: "English Font",
      exp_smart_structure: "Smart formatting (headings, bold item #s, underlines, sub-lists)",
      exp_layout_lbl: "Page Layout",
      exp_layout_standard: "Standard (Page Break per Page)",
      exp_layout_continuous: "Continuous Flow",
      exp_layout_two_col: "Two-Column Sefer / Kuntres",
      exp_direction_lbl: "Text Direction",
      exp_dir_auto: "Auto (match dominant language)",
      exp_dir_ltr: "English-base (LTR with inline Hebrew)",
      exp_dir_rtl: "Hebrew-base (RTL with inline English)",
      exp_include_headers: "Include per-page headers and page numbers",
      download_docx_btn: "Download <bdi dir=\"ltr\">.docx</bdi>",
      rules_modal_title: "📚 My Learned Rules & Scribe Profiles",
      profile_select_lbl: "✍ Scribe Profile:",
      new_profile_btn: "+ New Profile",
      delete_profile_btn: "Delete Profile",
      rules_modal_desc: "Rules are saved locally per writer profile in your browser and sent alongside built-in Yeshiva abbreviations. Export or import <code><bdi dir=\"ltr\">.json</bdi></code> to share rules seamlessly with the Windows desktop app.",
      rule_raw_ph: "OCR misread (e.g. קוס)",
      rule_corr_ph: "Correct word (e.g. תוס')",
      add_rule_btn: "+ Add Rule",
      rules_search_ph: "Search rules...",
      export_rules_btn: "Export <bdi dir=\"ltr\">.json</bdi>",
      import_rules_btn: "Import <bdi dir=\"ltr\">.json</bdi>",
      clear_rules_btn: "Clear All",
      col_ocr_read: "OCR Read",
      col_ocr_read_html: "<bdi dir=\"ltr\">OCR</bdi> Read",
      col_correction: "Correction",
      col_active: "Active",
      col_action: "Action",
      terms_modal_title: "📜 Terms of Use, Privacy & Chelek b'Torah",
      terms_ded_title: "Free Use & Spiritual Dedication (Chelek b'Torah)",
      terms_privacy_title: "Privacy Notice",
      terms_privacy_body: "Uploaded notebook photos and PDFs are processed strictly in memory for OCR transcription and immediately discarded when your scan finishes. Notes are never stored, sold, or used to train external AI models. Learned correction rules and scribe profiles stay locally inside your own browser. For 100% offline use with zero network transfer, use the Windows Desktop App.",
      terms_disclaimer_title: "Proofreading Disclaimer (\"As-Is\") & License",
      terms_disclaimer_body: "Ohr HaKsav is provided <strong>\"AS IS\"</strong> under the MIT License as a handwriting transcription and proofreading aid. Please review all transcribed <em>Divrei Torah</em> and citations before publishing or relying on them.",
      terms_support_title: "Feedback & Bug Reports",
      terms_support_body: "Questions, suggestions, or bug reports: email <a href=\"mailto:support@torahdesk.org?subject=Ohr%20HaKsav%20Support\" style=\"color:var(--accent);font-weight:700;\">support@torahdesk.org</a>. Attaching a screenshot of any error is always helpful!"
    },
    he: {
      brand_sub: "תמלול כתב יד עברי, הגהה וייצוא לוורד ישירות בדפדפן",
      all_tools: "→ כל הכלים",
      download_windows_btn: "הורדת תוכנת Windows (אופליין) ↗",
      privacy_notice_short: "<strong>פרטיות ומהירות:</strong> מעובד בזיכרון השרת ונמחק מיד לאחר הסריקה.",
      details_btn: "פרטים",
      privacy_notice: "<strong>פרטיות ומהירות:</strong> תמונות המחברת מעובדות בזיכרון השרת ונמחקות מיד לאחר הסריקה — לעולם אינן נשמרות בדיסק. כללי התיקון שנלמדו נשמרים באופן פרטי בדפדפן שלכם.",
      offline_prompt: "צריכים עבודה אופליין מלאה או סריקת 50+ עמודים?",
      offline_link: "הורדת תוכנת Windows",
      step1_title: "1. צירוף דפי מחברת",
      step1_sub: "העלו תמונות או קבצי PDF (עד 20 עמודים לסריקה), סובבו בעת הצורך ובחרו אפשרויות ניקוי.",
      drop_main: "<strong>גררו לכאן תמונות מחברת או קבצי <bdi dir=\"ltr\">.pdf</bdi></strong> או לחצו לבחירה",
      drop_hint: "תומך ב-<bdi dir=\"ltr\">.jpg</bdi>, <bdi dir=\"ltr\">.png</bdi>, <bdi dir=\"ltr\">.webp</bdi>, <bdi dir=\"ltr\">.heic</bdi>, <bdi dir=\"ltr\">.bmp</bdi>, <bdi dir=\"ltr\">.tif</bdi>, <bdi dir=\"ltr\">.tiff</bdi> ו-<bdi dir=\"ltr\">.pdf</bdi> (עד 25MB לקובץ, 80MB סה\"כ)",
      camera_hint: "בטלפון או בטאבלט?",
      take_photo: "📷 צלם דף",
      opt_lang: "🌐 שפת סריקה:",
      opt_lang_aria: "שפת זיהוי OCR",
      default_profile_label: "ברירת מחדל",
      rules_empty: "אין עדיין כללים אישיים בפרופיל זה. קיצורי ישיבה מובנים כבר פעילים באופן אוטומטי.",
      rules_no_match: "לא נמצאו כללים תואמים.",
      rule_disabled_tag: "מושבת",
      opt_lang_auto: "✨ אוטומטי (עברית ואנגלית)",
      opt_lang_he: "עברית בלבד",
      opt_lang_en: "אנגלית בלבד",
      opt_looseleaf: "ניקוי דף שורות וחורי קלסר",
      opt_shadows: "ניקוי צללים ותאורה",
      opt_bleedthrough: "ניקוי כתב מהצד השני",
      opt_preset: "✍ / 🖨 סגנון:",
      opt_autocrop: "חיתוך ויישור רקע שולחן",
      opt_spread: "פיצול כפולת עמודים (ימין-שמאל)",
      opt_digital_pdf: "חילוץ טקסט מהיר מ-PDF דיגיטלי",
      opt_beam: "מצב דיוק גבוה",
      opt_slower: "(איטי יותר)",
      scan_pages: "⚡ סרוק עמודים",
      clear_pages: "נקה רשימה",
      cancel_scan: "⏹ בטל סריקה",
      upload_more: "➕ העלה עוד / סרוק שוב",
      clear_session_btn: "נקה טיוטה",
      restore_draft_btn: "שחזר טיוטה",
      discard_draft_btn: "מחק",
      rules_short: "כללים",
      step2_title: "2. הגהה, לימוד כתב יד וייצוא",
      step2_sub: "לחצו על שורה בתמונה (או F8 לשורות לא ודאיות) כדי לקפוץ ישירות לשורה בעורך.",
      export_docx: "📝 ייצוא ל-Word (<bdi dir=\"ltr\">.docx</bdi>)",
      orig_page: "דף מקורי",
      show_boxes: "מסגרות",
      copy_page: "📋 העתק עמוד",
      copy_all: "📋 העתק הכל",
      learn_as_rule: "למד ככלל קבוע",
      editor_tip: "מסגרות כתומות מקווקוות מסמנות שורות לבדיקה · F8 לדילוג · Ctrl+F לחיפוש והחלפה.",
      terms_btn: "📜 תנאי שימוש ופרטיות",
      close_label: "סגור",
      done_btn: "סיום",
      cancel_btn: "ביטול",
      learn_modal_title: "🎓 שמירה ולמידת טעויות",
      select_all_btn: "בחר הכל",
      deselect_all_btn: "נקה בחירה",
      col_your_fix: "התיקון שלך",
      reapply_other_pages: "⚡ החל את הכללים החדשים גם על שאר העמודים שנסרקו",
      manage_rules_btn: "ניהול כללים",
      save_selected_rules_btn: "שמור כללים שנבחרו",
      applied_fixes_title: "✨ תיקונים אוטומטיים שהוחלו בעמוד זה",
      applied_fixes_desc: "עברו על ההחלפות שהופעלו אוטומטית בעמוד זה. לחצו על <strong>השבת ובטל</strong> בכל תיקון לא רצוי כדי להחזיר את הטקסט מיד ולהשבית את הכלל (כולל ברירות מחדל מובנות) בפרופיל הפעיל.",
      export_modal_title: "📝 ייצוא ל-Microsoft Word (<bdi dir=\"ltr\">.docx</bdi>)",
      exp_doc_title_lbl: "כותרת המסמך",
      exp_doc_subtitle_lbl: "כותרת משנה (לא חובה)",
      exp_doc_subtitle_ph: "לדוגמה: מסכת בבא קמא",
      exp_author_lbl: "מחבר / מגיד שיעור (לא חובה)",
      exp_author_ph: "שם המחבר",
      exp_font_lbl: "גופן עברי",
      exp_en_font_lbl: "גופן אנגלי",
      exp_smart_structure: "עיצוב חכם (כותרות, מספור מודגש, קו תחתון ותתי-רשימות)",
      exp_layout_lbl: "פריסת עמוד",
      exp_layout_standard: "רגילה (מעבר עמוד בין דפים)",
      exp_layout_continuous: "רצף אחד",
      exp_layout_two_col: "ספר / קונטרס בשתי עמודות",
      exp_direction_lbl: "כיוון טקסט",
      exp_dir_auto: "אוטומטי (לפי השפה הדומיננטית)",
      exp_dir_ltr: "בסיס אנגלית (LTR עם עברית משולבת)",
      exp_dir_rtl: "בסיס עברית (RTL עם אנגלית משולבת)",
      exp_include_headers: "כלול כותרות ומספרי עמודים לכל דף",
      download_docx_btn: "הורד <bdi dir=\"ltr\">.docx</bdi>",
      rules_modal_title: "📚 הכללים שלמדתי ופרופילי כתב יד",
      profile_select_lbl: "✍ פרופיל כותב:",
      new_profile_btn: "+ פרופיל חדש",
      delete_profile_btn: "מחק פרופיל",
      rules_modal_desc: "הכללים נשמרים באופן מקומי בדפדפן עבור כל פרופיל ונשלחים יחד עם ראשי התיבות המובנים. ניתן לייצא או לייבא קובץ <code><bdi dir=\"ltr\">.json</bdi></code> לשיתוף מול תוכנת Windows.",
      rule_raw_ph: "טעות זיהוי (לדוגמה: קוס)",
      rule_corr_ph: "תיקון נכון (לדוגמה: תוס')",
      add_rule_btn: "+ הוסף כלל",
      rules_search_ph: "חיפוש בכללים...",
      export_rules_btn: "ייצוא <bdi dir=\"ltr\">.json</bdi>",
      import_rules_btn: "ייבוא <bdi dir=\"ltr\">.json</bdi>",
      clear_rules_btn: "נקה הכל",
      col_ocr_read: "זיהוי OCR",
      col_ocr_read_html: "זיהוי <bdi dir=\"ltr\">OCR</bdi>",
      col_correction: "תיקון",
      col_active: "פעיל",
      col_action: "פעולה",
      terms_modal_title: "📜 תנאי שימוש, פרטיות וזכות בתורה",
      terms_ded_title: "שימוש חופשי וזכות בתורה (חלק בתורה)",
      terms_privacy_title: "הודעת פרטיות",
      terms_privacy_body: "תמונות המחברת וקבצי PDF מעובדים בזיכרון השרת בלבד לצורך פענוח ונמחקים מיד עם סיום הסריקה. הדפים אינם נשמרים, אינם נמכרים ואינם משמשים לאימון מודלים חיצוניים. כללי התיקון ופרופילי הכתב נשמרים מקומית בדפדפן שלכם. לעבודה אופליין מלאה ללא שום תעבורת רשת השתמשו בתוכנת Windows.",
      terms_disclaimer_title: "הבהרת הגהה ורישיון",
      terms_disclaimer_body: "תוכנת אור הכתב מסופקת <strong>כמות שהיא (AS IS)</strong> תחת רישיון MIT ככלי עזר לתמלול והגהה. אנא עברו על כל דברי התורה וההפניות לפני פרסום או הסתמכות.",
      terms_support_title: "משוב ודיווח על תקלות",
      terms_support_body: "לשאלות, הצעות או דיווח על שגיאות: שלחו מייל אל <a href=\"mailto:support@torahdesk.org?subject=%D7%AA%D7%95%D7%9B%D7%A0%D7%AA%20%D7%90%D7%95%D7%A8%20%D7%94%D7%9B%D7%AA%D7%91\" style=\"color:var(--accent);font-weight:700;\">support@torahdesk.org</a>. צירוף צילום מסך של השגיאה תמיד עוזר מאוד!"
    }
  };

  // DOM elements
  const themeToggleBtn = document.getElementById("themeToggleBtn");
  const uiLangToggleBtn = document.getElementById("uiLangToggleBtn");
  const backToHubLink = document.getElementById("backToHubLink");

  const uploadPanel = document.getElementById("uploadPanel");
  const uploadSummaryBar = document.getElementById("uploadSummaryBar");
  const uploadSummaryLabel = document.getElementById("uploadSummaryLabel");
  const summaryCheckIcon = document.getElementById("summaryCheckIcon");
  const summaryRulesBtn = document.getElementById("summaryRulesBtn");
  const summaryClearBtn = document.getElementById("summaryClearBtn");
  const expandUploadBtn = document.getElementById("expandUploadBtn");
  const uploadSetupArea = document.getElementById("uploadSetupArea");

  const draftBanner = document.getElementById("draftBanner");
  const draftBannerMsg = document.getElementById("draftBannerMsg");
  const restoreDraftBtn = document.getElementById("restoreDraftBtn");
  const discardDraftBtn = document.getElementById("discardDraftBtn");

  const dropzone = document.getElementById("dropzone");
  const fileInput = document.getElementById("fileInput");
  const cameraBtn = document.getElementById("cameraBtn");
  const cameraInput = document.getElementById("cameraInput");
  const queueGrid = document.getElementById("queueGrid");
  const scanBtn = document.getElementById("scanBtn");
  const clearQueueBtn = document.getElementById("clearQueueBtn");
  const cancelScanBtn = document.getElementById("cancelScanBtn");

  const optLanguage = document.getElementById("optLanguage");
  const optLooseleaf = document.getElementById("optLooseleaf");
  const optShadows = document.getElementById("optShadows");
  const optBleedthrough = document.getElementById("optBleedthrough");
  const optPreset = document.getElementById("optPreset");
  const optAutoCrop = document.getElementById("optAutoCrop");
  const optSpread = document.getElementById("optSpread");
  const optDigitalPdf = document.getElementById("optDigitalPdf");
  const optBeam = document.getElementById("optBeam");
  const scanEstimateHint = document.getElementById("scanEstimateHint");

  const progressWrap = document.getElementById("progressWrap");
  const progressStage = document.getElementById("progressStage");
  const progressPct = document.getElementById("progressPct");
  const progressFill = document.getElementById("progressFill");
  const progressMeta = document.getElementById("progressMeta");
  const progressElapsed = document.getElementById("progressElapsed");
  const progressEta = document.getElementById("progressEta");
  const statusEl = document.getElementById("statusEl");
  const supportErrorHint = document.getElementById("supportErrorHint");

  const studioPanel = document.getElementById("studioPanel");
  const pageTabs = document.getElementById("pageTabs");
  const imagePane = document.getElementById("imagePane");
  const toggleMobileImageBtn = document.getElementById("toggleMobileImageBtn");
  const imageViewport = document.getElementById("imageViewport");
  const imageStage = document.getElementById("imageStage");
  const studioImg = document.getElementById("studioImg");
  const overlaySvg = document.getElementById("overlaySvg");
  const activeBoxDeleteBtn = document.getElementById("activeBoxDeleteBtn");
  const regionScanBtn = document.getElementById("regionScanBtn");
  const regionResultBar = document.getElementById("regionResultBar");
  const regionStatusLabel = document.getElementById("regionStatusLabel");
  const regionResultInput = document.getElementById("regionResultInput");
  const regionReplaceLineBtn = document.getElementById("regionReplaceLineBtn");
  const regionInsertBtn = document.getElementById("regionInsertBtn");
  const regionAppendBtn = document.getElementById("regionAppendBtn");
  const regionCopyBtn = document.getElementById("regionCopyBtn");
  const regionDismissBtn = document.getElementById("regionDismissBtn");
  const removeLineBtn = document.getElementById("removeLineBtn");
  const undoRemoveLineBtn = document.getElementById("undoRemoveLineBtn");
  const inkEnhanceBtn = document.getElementById("inkEnhanceBtn");
  const zoomOutBtn = document.getElementById("zoomOutBtn");
  const zoomFitBtn = document.getElementById("zoomFitBtn");
  const zoom100Btn = document.getElementById("zoom100Btn");
  const zoomInBtn = document.getElementById("zoomInBtn");
  const toggleBoxes = document.getElementById("toggleBoxes");

  const editorPaneLabel = document.getElementById("editorPaneLabel");
  const activeLinePill = document.getElementById("activeLinePill");
  const uncertainJumpBtn = document.getElementById("uncertainJumpBtn");
  const toggleFindBtn = document.getElementById("toggleFindBtn");
  const findReplaceBar = document.getElementById("findReplaceBar");
  const frFindInput = document.getElementById("frFindInput");
  const frReplaceInput = document.getElementById("frReplaceInput");
  const frMatchCount = document.getElementById("frMatchCount");
  const frPrevBtn = document.getElementById("frPrevBtn");
  const frNextBtn = document.getElementById("frNextBtn");
  const frReplaceBtn = document.getElementById("frReplaceBtn");
  const frReplaceAllBtn = document.getElementById("frReplaceAllBtn");
  const frLearnRuleCb = document.getElementById("frLearnRuleCb");
  const frCloseBtn = document.getElementById("frCloseBtn");
  const torahChipsBar = document.getElementById("torahChipsBar");

  const pageTitleInput = document.getElementById("pageTitleInput");
  const editorTextarea = document.getElementById("editorTextarea");
  const toggleDirBtn = document.getElementById("toggleDirBtn");
  const fontDecBtn = document.getElementById("fontDecBtn");
  const fontIncBtn = document.getElementById("fontIncBtn");
  const copyPageBtn = document.getElementById("copyPageBtn");
  const copyAllBtn = document.getElementById("copyAllBtn");
  const learnBtn = document.getElementById("learnBtn");
  const openExportBtn = document.getElementById("openExportBtn");

  // Rules & Modals
  const openRulesBtn = document.getElementById("openRulesBtn");
  const rulesBtnLabel = document.getElementById("rulesBtnLabel");
  const rulesCountBadge = document.getElementById("rulesCountBadge");

  const learnModalBackdrop = document.getElementById("learnModalBackdrop");
  const closeLearnModal = document.getElementById("closeLearnModal");
  const cancelLearnBtn = document.getElementById("cancelLearnBtn");
  const learnManageBtn = document.getElementById("learnManageBtn");
  const confirmLearnBtn = document.getElementById("confirmLearnBtn");
  const learnModalDesc = document.getElementById("learnModalDesc");
  const learnControlsBar = document.getElementById("learnControlsBar");
  const learnSelectAllBtn = document.getElementById("learnSelectAllBtn");
  const learnDeselectAllBtn = document.getElementById("learnDeselectAllBtn");
  const learnSelectedSummary = document.getElementById("learnSelectedSummary");
  const learnColHeaders = document.getElementById("learnColHeaders");
  const learnPairsList = document.getElementById("learnPairsList");
  const reapplyOtherWrap = document.getElementById("reapplyOtherWrap");
  const reapplyOtherPagesCb = document.getElementById("reapplyOtherPagesCb");

  const appliedFixesModalBackdrop = document.getElementById("appliedFixesModalBackdrop");
  const closeAppliedFixesModal = document.getElementById("closeAppliedFixesModal");
  const doneAppliedFixesBtn = document.getElementById("doneAppliedFixesBtn");
  const appliedFixesList = document.getElementById("appliedFixesList");

  const rulesModalBackdrop = document.getElementById("rulesModalBackdrop");
  const closeRulesModal = document.getElementById("closeRulesModal");
  const doneRulesBtn = document.getElementById("doneRulesBtn");
  const profileSelect = document.getElementById("profileSelect");
  const newProfileBtn = document.getElementById("newProfileBtn");
  const deleteProfileBtn = document.getElementById("deleteProfileBtn");
  const newRuleRaw = document.getElementById("newRuleRaw");
  const newRuleCorr = document.getElementById("newRuleCorr");
  const addManualRuleBtn = document.getElementById("addManualRuleBtn");
  const rulesSearchInput = document.getElementById("rulesSearchInput");
  const exportRulesBtn = document.getElementById("exportRulesBtn");
  const importRulesBtn = document.getElementById("importRulesBtn");
  const importRulesInput = document.getElementById("importRulesInput");
  const clearAllRulesBtn = document.getElementById("clearAllRulesBtn");
  const rulesTableBody = document.getElementById("rulesTableBody");

  const exportModalBackdrop = document.getElementById("exportModalBackdrop");
  const closeExportModal = document.getElementById("closeExportModal");
  const cancelExportBtn = document.getElementById("cancelExportBtn");
  const confirmExportBtn = document.getElementById("confirmExportBtn");

  const termsModalBackdrop = document.getElementById("termsModalBackdrop");
  const openTermsBtn = document.getElementById("openTermsBtn");
  const closeTermsModal = document.getElementById("closeTermsModal");
  const okTermsBtn = document.getElementById("okTermsBtn");
  const expDocTitle = document.getElementById("expDocTitle");
  const expDocSubtitle = document.getElementById("expDocSubtitle");
  const expAuthor = document.getElementById("expAuthor");
  const expFont = document.getElementById("expFont");
  const expEnglishFont = document.getElementById("expEnglishFont");
  const expLayout = document.getElementById("expLayout");
  const expDirection = document.getElementById("expDirection");
  const expSmartStructure = document.getElementById("expSmartStructure");
  const expIncludeHeaders = document.getElementById("expIncludeHeaders");
  const exportMdBtn = document.getElementById("exportMdBtn");
  const exportHtmlBtn = document.getElementById("exportHtmlBtn");
  const exportPdfBtn = document.getElementById("exportPdfBtn");
  const toastEl = document.getElementById("toastEl");

  // State
  let queue = [];
  let scannedPages = [];
  let activePageIdx = 0;
  let activeLineIdx = -1;
  let zoomMode = "fit";
  let editorFontPx = 19;
  let inkEnhanced = false;
  let isScanning = false;
  let scanAbortController = null;
  let pendingLearnPairs = [];
  let pendingLearnPageIndices = [];
  let toastTimer = null;
  let uiLang = "en";
  let currentFindIdx = -1;
  let suppressBoxClickUntil = 0;
  let hasUnsavedEditsSinceExport = false;
  let draftSaveTimer = null;
  let pendingDraftData = null;

  // Saved OCR language preference
  try {
    const savedLang = localStorage.getItem("ohr_haksav_ocr_language");
    if (savedLang && ["he", "he+en", "en"].includes(savedLang)) {
      optLanguage.value = savedLang;
    }
  } catch (_) {}

  // Theme management
  function syncBackToHubLink() {
    if (!backToHubLink) return;
    const base = backToHubLink.getAttribute("data-base-href") || backToHubLink.href;
    if (!base) return;
    try {
      const url = new URL(base, window.location.origin);
      url.searchParams.set("lang", uiLang);
      url.searchParams.set("theme", document.documentElement.dataset.theme === "dark" ? "dark" : "light");
      backToHubLink.href = url.toString();
    } catch (_) {}
  }

  const SUN_ICON_SVG = '<svg class="icon-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><circle cx="12" cy="12" r="4"></circle><path d="M12 2v2M12 20v2M4.93 4.93l1.41 1.41M17.66 17.66l1.41 1.41M2 12h2M20 12h2M6.34 17.66l-1.41 1.41M19.07 4.93l-1.41 1.41"></path></svg>';
  const MOON_ICON_SVG = '<svg class="icon-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 12.79A9 9 0 1 1 11.21 3a7 7 0 0 0 9.79 9.79z"></path></svg>';

  const noticeBar = document.getElementById("noticeBar");
  const noticeToggleBtn = document.getElementById("noticeToggleBtn");
  if (noticeBar && noticeToggleBtn) {
    noticeToggleBtn.addEventListener("click", function () {
      const collapsed = noticeBar.classList.toggle("mobile-collapsed");
      noticeToggleBtn.setAttribute("aria-expanded", collapsed ? "false" : "true");
    });
  }

  function syncUrlQueryParams() {
    try {
      const url = new URL(window.location.href);
      url.searchParams.set("lang", uiLang);
      url.searchParams.set("theme", document.documentElement.dataset.theme === "dark" ? "dark" : "light");
      window.history.replaceState(null, "", url.toString());
    } catch (_) {}
  }

  function syncThemeButton() {
    const isDark = document.documentElement.dataset.theme === "dark";
    themeToggleBtn.innerHTML = isDark ? SUN_ICON_SVG : MOON_ICON_SVG;
    const label = isDark
      ? (uiLang === "he" ? "מעבר למצב בהיר" : "Switch to Light Mode")
      : (uiLang === "he" ? "מעבר למצב כהה" : "Switch to Dark Mode");
    themeToggleBtn.title = label;
    themeToggleBtn.setAttribute("aria-label", label);
    themeToggleBtn.setAttribute("aria-pressed", isDark ? "true" : "false");
  }

  themeToggleBtn.addEventListener("click", function () {
    const nextDark = document.documentElement.dataset.theme !== "dark";
    if (nextDark) {
      document.documentElement.dataset.theme = "dark";
    } else {
      delete document.documentElement.dataset.theme;
    }
    try { localStorage.setItem(THEME_STORAGE_KEY, nextDark ? "dark" : "light"); } catch (_) {}
    syncThemeButton();
    syncBackToHubLink();
    syncUrlQueryParams();
  });
  syncThemeButton();

  // EN / HE UI Language toggle
  function applyUiLang(lang) {
    uiLang = lang === "he" ? "he" : "en";
    const dict = I18N[uiLang];
    document.documentElement.lang = uiLang;
    document.documentElement.dir = uiLang === "he" ? "rtl" : "ltr";
    document.documentElement.dataset.uiLang = uiLang;
    uiLangToggleBtn.textContent = uiLang === "he" ? "EN" : "עברית";
    uiLangToggleBtn.setAttribute(
      "aria-label",
      uiLang === "he"
        ? "EN — החלף שפת ממשק לאנגלית"
        : "עברית — Switch interface language to Hebrew"
    );
    document.querySelectorAll("[data-i18n]").forEach(function (el) {
      const key = el.getAttribute("data-i18n");
      if (dict[key]) {
        el.textContent = dict[key];
      }
    });
    document.querySelectorAll("[data-i18n-html]").forEach(function (el) {
      const key = el.getAttribute("data-i18n-html");
      if (dict[key]) {
        el.innerHTML = dict[key];
      }
    });
    document.querySelectorAll("[data-i18n-placeholder]").forEach(function (el) {
      const key = el.getAttribute("data-i18n-placeholder");
      if (dict[key]) {
        el.setAttribute("placeholder", dict[key]);
      }
    });
    document.querySelectorAll("[data-i18n-aria-label]").forEach(function (el) {
      const key = el.getAttribute("data-i18n-aria-label");
      if (dict[key]) {
        el.setAttribute("aria-label", dict[key]);
      }
    });
    try { localStorage.setItem(UI_LANG_STORAGE_KEY, uiLang); } catch (_) {}
    syncThemeButton();
    syncBackToHubLink();
    syncUrlQueryParams();
    updateUploadSummaryBar();
    updateRulesBadge();
    updateScanEstimate();
    if (isScanning || (progressMeta && !progressMeta.classList.contains("hidden"))) {
      refreshProgressMetaDisplay();
    }
    if (pendingDraftData) {
      updateDraftBannerText();
    }
    applyEditorDirection(scannedPages[activePageIdx] ? scannedPages[activePageIdx].language_mode : optLanguage.value);
    if (scannedPages.length) {
      renderPageTabs();
      updatePendingLearnUI();
    }
    if (appliedFixesModalBackdrop && !appliedFixesModalBackdrop.classList.contains("hidden")) {
      renderAppliedFixesList();
    }
    if (rulesModalBackdrop && !rulesModalBackdrop.classList.contains("hidden")) {
      renderProfileSelector();
      renderRulesTable();
    }
    if (learnModalBackdrop && !learnModalBackdrop.classList.contains("hidden")) {
      if (learnPairsList.querySelector("input[type='checkbox']")) {
        updateLearnSelectedSummary();
      }
    }
  }

  uiLangToggleBtn.addEventListener("click", function () {
    applyUiLang(uiLang === "en" ? "he" : "en");
  });
  try {
    const qLang = new URLSearchParams(window.location.search).get("lang");
    const savedUi = qLang || localStorage.getItem(UI_LANG_STORAGE_KEY);
    if (savedUi === "he") applyUiLang("he");
  } catch (_) {}
  syncBackToHubLink();

  // Helpers
  function showToast(msg) {
    toastEl.textContent = msg;
    toastEl.classList.remove("hidden");
    if (toastTimer) clearTimeout(toastTimer);
    toastTimer = setTimeout(function () {
      toastEl.classList.add("hidden");
    }, 3400);
  }

  function formatBytes(bytes) {
    if (!bytes) return "0 B";
    const units = ["B", "KB", "MB", "GB"];
    let idx = 0;
    let val = bytes;
    while (val >= 1024 && idx < units.length - 1) {
      val /= 1024;
      idx++;
    }
    return (idx === 0 ? val : val.toFixed(1)) + " " + units[idx];
  }

  function setStatus(msg, kind) {
    statusEl.textContent = msg || "";
    statusEl.className = "status" + (kind ? " " + kind : "");
    if (supportErrorHint) {
      if (kind === "error" && msg) {
        const he = uiLang === "he";
        supportErrorHint.dir = he ? "rtl" : "ltr";
        supportErrorHint.innerHTML = he
          ? 'נתקלתם בשגיאה או בבאג? שלחו מייל אל <a href="mailto:support@torahdesk.org?subject=Ohr%20HaKsav%20Online%20Error" style="color:var(--accent);font-weight:700;">support@torahdesk.org</a> (צירוף צילום מסך של השגיאה תמיד עוזר מאוד).'
          : 'Ran into an error or bug? Email <a href="mailto:support@torahdesk.org?subject=Ohr%20HaKsav%20Online%20Error" style="color:var(--accent);font-weight:700;">support@torahdesk.org</a> (attaching a screenshot of the error is always helpful).';
        supportErrorHint.classList.remove("hidden");
      } else {
        supportErrorHint.classList.add("hidden");
      }
    }
  }

  function setProgress(pct, stage) {
    const clamped = Math.max(0, Math.min(100, Math.round(pct || 0)));
    progressWrap.classList.remove("hidden");
    progressPct.textContent = clamped + "%";
    progressFill.style.width = clamped + "%";
    if (stage) progressStage.textContent = stage;
  }

  // ---- Elapsed Timer & Smoothed ETA (client-side only, zero server telemetry) ----
  const TIMING_STORAGE_KEY = "ohr_haksav_timing_v1";
  let scanTimerId = null;
  let scanTimingState = null;

  function formatDurationClock(totalSec) {
    const s = Math.max(0, Math.floor(totalSec || 0));
    const h = Math.floor(s / 3600);
    const m = Math.floor((s % 3600) / 60);
    const r = s % 60;
    const rs = r < 10 ? "0" + r : String(r);
    if (h > 0) {
      const ms = m < 10 ? "0" + m : String(m);
      return h + ":" + ms + ":" + rs;
    }
    return m + ":" + rs;
  }

  function formatEtaFriendly(sec, he) {
    if (!Number.isFinite(sec) || sec <= 0) {
      return he ? "מסיים..." : "Finishing up...";
    }
    if (sec <= 3) {
      return he ? "מסיים..." : "Finishing up...";
    }
    if (sec < 15) {
      const rounded = Math.max(5, Math.ceil(sec / 5) * 5);
      return he ? ("עוד כ-" + rounded + " שנ'") : ("~" + rounded + "s left");
    }
    if (sec < 90) {
      const rounded = Math.round(sec / 5) * 5;
      return he ? ("עוד כ-" + rounded + " שנ'") : ("~" + rounded + "s left");
    }
    if (sec < 3600) {
      const mins = Math.floor(sec / 60);
      const rem = sec % 60;
      if (mins < 5 && rem >= 20) {
        return he
          ? ("עוד כ-" + mins + " דק' ו-30 שנ'")
          : ("~" + mins + "m 30s left");
      }
      const roundedMins = Math.max(1, Math.round(sec / 60));
      return he ? ("עוד כ-" + roundedMins + " דק'") : ("~" + roundedMins + " min left");
    }
    const hrs = Math.round((sec / 3600) * 10) / 10;
    return he ? ("עוד כ-" + hrs + " שעות") : ("~" + hrs + " hr left");
  }

  function formatRangeShort(minSec, maxSec, he) {
    function unit(s) {
      if (s < 60) {
        const r = Math.max(5, Math.round(s / 5) * 5);
        return he ? (r + " שנ'") : (r + "s");
      }
      const m = Math.max(1, Math.round(s / 60));
      return he ? (m + " דק'") : (m + " min");
    }
    const lo = unit(minSec);
    const hi = unit(maxSec);
    if (lo === hi) return "~" + lo;
    return "~" + lo + "–" + hi;
  }

  function getScanModeKey() {
    const lang = optLanguage ? optLanguage.value : "he+en";
    const preset = optPreset ? optPreset.value : "auto";
    const beam = optBeam && optBeam.checked ? "beam" : "std";
    let modeGroup = "hw";
    if (preset === "sefer_rashi_niqqud") modeGroup = "sefer";
    else if (preset === "typed_print" || preset === "typed_he" || preset === "typed_en") modeGroup = "printed";
    return lang + "|" + modeGroup + "|" + beam;
  }

  function getDefaultSecPerPage() {
    const lang = optLanguage ? optLanguage.value : "he+en";
    const preset = optPreset ? optPreset.value : "auto";
    const beam = optBeam && optBeam.checked;
    if (preset === "sefer_rashi_niqqud" || preset === "typed_print" || preset === "typed_he" || preset === "typed_en") {
      return 12;
    }
    let base = 45;
    if (lang === "he") base = 30;
    else if (lang === "en") base = 60;
    else base = 95;
    if (beam) base *= 1.8;
    return base;
  }

  function loadTimingStore() {
    try {
      const raw = localStorage.getItem(TIMING_STORAGE_KEY);
      if (!raw) return {};
      const parsed = JSON.parse(raw);
      return parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : {};
    } catch (_) {
      return {};
    }
  }

  function saveCalibratedSecPerPage(modeKey, secPerPage) {
    if (!Number.isFinite(secPerPage) || secPerPage < 1 || secPerPage > 900) return;
    try {
      const store = loadTimingStore();
      const prev = Number(store[modeKey]);
      const next = Number.isFinite(prev) && prev >= 1 && prev <= 900
        ? (0.4 * secPerPage + 0.6 * prev)
        : secPerPage;
      store[modeKey] = Math.round(next * 10) / 10;
      localStorage.setItem(TIMING_STORAGE_KEY, JSON.stringify(store));
    } catch (_) {}
  }

  function getPriorSecPerPage(modeKey) {
    const store = loadTimingStore();
    const saved = Number(store[modeKey]);
    if (Number.isFinite(saved) && saved >= 1 && saved <= 900) return saved;
    return getDefaultSecPerPage();
  }

  function updateScanEstimate() {
    if (!scanEstimateHint) return;
    if (!queue.length || isScanning) {
      scanEstimateHint.classList.add("hidden");
      scanEstimateHint.textContent = "";
      return;
    }
    const he = uiLang === "he";
    const allPdf = queue.every(function (item) { return Boolean(item.isPdf); });
    const hasPdf = queue.some(function (item) { return Boolean(item.isPdf); });
    const digital = Boolean(optDigitalPdf && optDigitalPdf.checked);
    const spread = Boolean(optSpread && optSpread.checked);
    const pageMult = spread ? 1.8 : 1.0;

    if (allPdf && digital) {
      scanEstimateHint.textContent = he
        ? "הערכה: כ-1–5 שנ' ל-PDF דיגיטלי (קובץ סרוק יזדהה ב-OCR)"
        : "Est. ~1–5s for digital PDF (scanned PDFs fall back to OCR)";
      scanEstimateHint.classList.remove("hidden");
      return;
    }

    const estPages = Math.max(1, queue.length * pageMult);
    const prior = getPriorSecPerPage(getScanModeKey());
    const minSec = Math.max(5, estPages * prior * 0.6);
    const maxSec = Math.max(minSec + 10, estPages * prior * 1.45 + 15);
    const rangeTxt = formatRangeShort(minSec, maxSec, he);
    const pdfNote = hasPdf ? (he ? "+ (PDF עשוי לכלול כמה עמודים)" : "+ (PDF may have multiple pages)") : "";
    scanEstimateHint.textContent = he
      ? ("זמן משוער: " + rangeTxt + (pdfNote ? " " + pdfNote : ""))
      : ("Est. " + rangeTxt + (pdfNote ? " " + pdfNote : ""));
    scanEstimateHint.classList.remove("hidden");
  }

  function stopScanTimer() {
    if (scanTimerId !== null) {
      clearInterval(scanTimerId);
      scanTimerId = null;
    }
  }

  function refreshProgressMetaDisplay() {
    if (!progressMeta || !progressElapsed || !progressEta || !scanTimingState) return;
    const st = scanTimingState;
    const he = uiLang === "he";
    const elapsedSec = st.done
      ? Math.max(0, (st.finishedAt - st.startedAt) / 1000)
      : Math.max(0, (Date.now() - st.startedAt) / 1000);
    progressMeta.classList.remove("hidden");

    if (st.done) {
      progressElapsed.textContent = he
        ? ("הושלם תוך " + formatDurationClock(elapsedSec))
        : ("Completed in " + formatDurationClock(elapsedSec));
      progressEta.textContent = "";
      return;
    }

    progressElapsed.textContent = he
      ? ("זמן שחלף: " + formatDurationClock(elapsedSec))
      : ("Elapsed: " + formatDurationClock(elapsedSec));

    if (st.phase === "uploading") {
      progressEta.textContent = he ? "מעלה עמודים..." : "Uploading...";
    } else if (st.phase === "model_load") {
      progressEta.textContent = st.modelWarm
        ? (he ? "מתחיל..." : "Starting...")
        : (he ? "טוען מודל (הפעם הראשונה ארוכה יותר)..." : "Warming up model (first run takes longer)...");
    } else if (st.phase === "digital") {
      progressEta.textContent = he ? "מחלץ טקסט מ-PDF..." : "Fast-extracting PDF text...";
    } else if (st.phase === "post" || st.pct >= 96) {
      progressEta.textContent = he ? "מסיים..." : "Finishing up...";
    } else if (st.smoothedEtaSec !== null) {
      const sinceUpdateSec = st.etaUpdatedAt ? Math.max(0, (Date.now() - st.etaUpdatedAt) / 1000) : 0;
      const liveEta = st.smoothedEtaSec - sinceUpdateSec;
      progressEta.textContent = liveEta <= 3
        ? (he ? "מסיים..." : "Finishing up...")
        : formatEtaFriendly(liveEta, he);
    } else if (elapsedSec >= 4) {
      const estPages = Math.max(1, st.totalPages || 1);
      const roughRemaining = Math.max(5, estPages * st.priorSecPerPage - Math.max(0, elapsedSec - st.warmupSec));
      progressEta.textContent = formatEtaFriendly(roughRemaining, he);
    } else {
      progressEta.textContent = he ? "מחשב זמן משוער..." : "Estimating...";
    }
  }

  function startScanTiming(modeKey) {
    stopScanTimer();
    scanTimingState = {
      startedAt: Date.now(),
      finishedAt: 0,
      done: false,
      modeKey: modeKey,
      priorSecPerPage: getPriorSecPerPage(modeKey),
      phase: "uploading",
      modelWarm: false,
      warmupSec: 0,
      ocrStartedAt: 0,
      pageStartedAt: 0,
      currentPageIdx: -1,
      totalPages: Math.max(1, queue.length),
      completedPages: 0,
      completedNonDigitalSec: 0,
      completedNonDigitalCount: 0,
      emaSecPerPage: null,
      pct: 3,
      smoothedEtaSec: null,
      etaUpdatedAt: 0,
      isDigitalPage: false
    };
    refreshProgressMetaDisplay();
    scanTimerId = setInterval(refreshProgressMetaDisplay, 1000);
  }

  function handleScanTimingProgress(ev) {
    if (!scanTimingState || !ev) return;
    const st = scanTimingState;
    const now = Date.now();
    if (typeof ev.pct === "number") st.pct = ev.pct;
    if (typeof ev.total_pages === "number" && ev.total_pages > 0) st.totalPages = ev.total_pages;
    if (typeof ev.model_warm === "boolean") st.modelWarm = ev.model_warm;
    if (typeof ev.is_digital_pdf === "boolean") st.isDigitalPage = ev.is_digital_pdf;

    const prevPhase = st.phase;
    if (ev.phase) st.phase = ev.phase;

    if (prevPhase === "model_load" && st.phase !== "model_load" && st.warmupSec === 0) {
      st.warmupSec = Math.max(0, (now - st.startedAt) / 1000);
    }
    if ((st.phase === "ocr" || st.phase === "preprocess") && st.ocrStartedAt === 0) {
      st.ocrStartedAt = now;
    }

    if (typeof ev.page_index === "number" && ev.page_index !== st.currentPageIdx) {
      st.currentPageIdx = ev.page_index;
      st.pageStartedAt = now;
    }

    const pagePct = typeof ev.page_pct === "number" ? ev.page_pct : null;
    if (!st.isDigitalPage && st.phase === "ocr" && pagePct !== null && pagePct >= 18 && pagePct < 96 && st.pageStartedAt > 0) {
      const pageElapsed = Math.max(0.5, (now - st.pageStartedAt) / 1000);
      const frac = Math.max(0.05, Math.min(0.98, (pagePct - 12) / 84));
      if (pageElapsed >= 3) {
        const measuredFullPage = Math.min(900, Math.max(1, pageElapsed / frac));
        const priorPage = st.emaSecPerPage !== null ? st.emaSecPerPage : st.priorSecPerPage;
        const trust = Math.min(1, frac * 1.4);
        const estFullPage = trust * measuredFullPage + (1 - trust) * priorPage;
        const curRem = Math.max(0, estFullPage - pageElapsed);
        const remainingFullPages = Math.max(0, st.totalPages - (st.currentPageIdx + 1));
        const nextPageEst = st.emaSecPerPage !== null ? st.emaSecPerPage : estFullPage;
        const rawEta = curRem + remainingFullPages * nextPageEst;
        st.smoothedEtaSec = st.smoothedEtaSec === null
          ? rawEta
          : (0.35 * rawEta + 0.65 * st.smoothedEtaSec);
        st.etaUpdatedAt = now;
      }
    }
    refreshProgressMetaDisplay();
  }

  function handleScanTimingPageComplete() {
    if (!scanTimingState) return;
    const st = scanTimingState;
    const now = Date.now();
    st.completedPages += 1;
    if (!st.isDigitalPage && st.pageStartedAt > 0) {
      const pageDur = Math.max(0.5, (now - st.pageStartedAt) / 1000);
      st.completedNonDigitalSec += pageDur;
      st.completedNonDigitalCount += 1;
      st.emaSecPerPage = st.emaSecPerPage === null
        ? pageDur
        : (0.5 * pageDur + 0.5 * st.emaSecPerPage);
      const remPages = Math.max(0, st.totalPages - st.completedPages);
      st.smoothedEtaSec = remPages > 0 ? remPages * st.emaSecPerPage : 0;
      st.etaUpdatedAt = now;
    }
    refreshProgressMetaDisplay();
  }

  function finishScanTiming(succeeded) {
    stopScanTimer();
    if (!scanTimingState) return;
    scanTimingState.finishedAt = Date.now();
    scanTimingState.done = succeeded;
    if (succeeded) {
      if (scanTimingState.completedNonDigitalCount > 0) {
        saveCalibratedSecPerPage(
          scanTimingState.modeKey,
          scanTimingState.completedNonDigitalSec / scanTimingState.completedNonDigitalCount
        );
      }
      refreshProgressMetaDisplay();
    } else if (progressMeta) {
      progressMeta.classList.add("hidden");
    }
  }

  function escapeRegExp(str) {
    return str.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  }

  function extractFilenameFromDisposition(headerVal, fallback) {
    if (!headerVal) return fallback;
    const utf8Match = /filename\*\s*=\s*UTF-8''([^;\r\n]+)/i.exec(headerVal);
    if (utf8Match && utf8Match[1]) {
      try {
        const decoded = decodeURIComponent(utf8Match[1].trim());
        if (decoded) return decoded;
      } catch (_) {}
    }
    const quotedMatch = /filename\s*=\s*"([^"]+)"/i.exec(headerVal);
    if (quotedMatch && quotedMatch[1]) return quotedMatch[1].trim();
    const plainMatch = /filename\s*=\s*([^;\r\n]+)/i.exec(headerVal);
    if (plainMatch && plainMatch[1]) return plainMatch[1].trim();
    return fallback;
  }

  // Named Scribe Profiles in localStorage (prototype-pollution hardened, seamless v1 migration)
  const FORBIDDEN_PROFILE_KEYS = new Set(["__proto__", "constructor", "prototype", "toString", "valueOf"]);
  function isSafeProfileName(name) {
    return typeof name === "string" && name.length > 0 && !FORBIDDEN_PROFILE_KEYS.has(name);
  }

  function loadProfilesStore() {
    let store = null;
    try {
      const raw = localStorage.getItem(PROFILES_STORAGE_KEY);
      if (raw) {
        const parsed = JSON.parse(raw);
        if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
          store = Object.create(null);
          Object.keys(parsed).forEach(function (k) {
            if (isSafeProfileName(k) && Array.isArray(parsed[k])) {
              store[k] = parsed[k];
            }
          });
        }
      }
    } catch (_) {}

    if (!store) {
      let legacy = [];
      try {
        const oldRaw = localStorage.getItem(LEGACY_STORAGE_KEY);
        if (oldRaw) {
          const p = JSON.parse(oldRaw);
          if (Array.isArray(p)) legacy = p;
        }
      } catch (_) {}
      store = Object.create(null);
      store[DEFAULT_PROFILE] = legacy;
      saveProfilesStore(store);
    }
    if (!Object.prototype.hasOwnProperty.call(store, DEFAULT_PROFILE) || !Array.isArray(store[DEFAULT_PROFILE])) {
      store[DEFAULT_PROFILE] = [];
    }
    return store;
  }

  function saveProfilesStore(store) {
    try {
      localStorage.setItem(PROFILES_STORAGE_KEY, JSON.stringify(store));
      if (Object.prototype.hasOwnProperty.call(store, DEFAULT_PROFILE) && Array.isArray(store[DEFAULT_PROFILE])) {
        localStorage.setItem(LEGACY_STORAGE_KEY, JSON.stringify(store[DEFAULT_PROFILE]));
      }
    } catch (_) {
      showToast("Warning: browser storage is full; rules kept for this session only.");
    }
  }

  function getActiveProfileName() {
    const store = loadProfilesStore();
    try {
      const saved = localStorage.getItem(ACTIVE_PROFILE_KEY);
      if (isSafeProfileName(saved) && Object.prototype.hasOwnProperty.call(store, saved) && Array.isArray(store[saved])) {
        return saved;
      }
    } catch (_) {}
    return DEFAULT_PROFILE;
  }

  function setActiveProfileName(name) {
    if (!isSafeProfileName(name)) return;
    const store = loadProfilesStore();
    if (!Object.prototype.hasOwnProperty.call(store, name) || !Array.isArray(store[name])) return;
    try { localStorage.setItem(ACTIVE_PROFILE_KEY, name); } catch (_) {}
    updateRulesBadge();
  }

  function loadUserRules() {
    const store = loadProfilesStore();
    const active = getActiveProfileName();
    return Object.prototype.hasOwnProperty.call(store, active) && Array.isArray(store[active]) ? store[active] : [];
  }

  function saveUserRules(rules) {
    const store = loadProfilesStore();
    const active = getActiveProfileName();
    store[active] = Array.isArray(rules) ? rules : [];
    saveProfilesStore(store);
    updateRulesBadge();
  }

  function updateRulesBadge() {
    const rules = loadUserRules();
    const activeCount = rules.filter(function (r) { return r && r.is_active !== false; }).length;
    const prof = getActiveProfileName();
    rulesCountBadge.textContent = String(activeCount);
    document.querySelectorAll(".rules-count-mirror").forEach(function (el) {
      el.textContent = String(activeCount);
    });
    rulesBtnLabel.textContent = prof === DEFAULT_PROFILE
      ? (uiLang === "he" ? "הכללים שלי" : "My Learned Rules")
      : ((uiLang === "he" ? "פרופיל: " : "Profile: ") + prof);
  }

  function upsertUserRules(pairs, forceActiveValue) {
    const rules = loadUserRules();
    const byRaw = new Map();
    rules.forEach(function (r) {
      if (r && r.raw_text && r.corrected_text) {
        byRaw.set(r.raw_text, r);
      }
    });
    let added = 0;
    pairs.forEach(function (p) {
      const raw = String(p.raw_text || "").trim();
      const corr = String(p.corrected_text || "").trim();
      if (!raw || !corr || raw === corr) return;
      const activeFlag = typeof forceActiveValue === "boolean"
        ? forceActiveValue
        : (p.is_active !== false);
      const existing = byRaw.get(raw);
      if (existing) {
        existing.corrected_text = corr;
        existing.count = (existing.count || 1) + 1;
        existing.is_active = activeFlag;
      } else {
        byRaw.set(raw, { raw_text: raw, corrected_text: corr, count: 1, is_active: activeFlag });
      }
      added++;
    });
    saveUserRules(Array.from(byRaw.values()));
    return added;
  }

  // Step 1 Collapse / Expand
  function updateUploadSummaryBar() {
    if (isScanning) {
      summaryCheckIcon.textContent = "⏳";
      uploadSummaryLabel.textContent = uiLang === "he"
        ? ("סורק " + queue.length + " קבצים... (" + scannedPages.length + " הושלמו)")
        : ("Scanning " + queue.length + " file(s)... (" + scannedPages.length + " ready)");
    } else {
      summaryCheckIcon.textContent = "✓";
      uploadSummaryLabel.textContent = uiLang === "he"
        ? (scannedPages.length + " עמודים נסרקו · מוכן להגהה")
        : (scannedPages.length + " page" + (scannedPages.length === 1 ? "" : "s") + " scanned · Ready to proofread");
    }
  }

  function setUploadCollapsed(collapsed) {
    if (collapsed) {
      uploadSetupArea.classList.add("hidden");
      uploadSummaryBar.classList.remove("hidden");
      uploadPanel.classList.add("compact-panel");
      updateUploadSummaryBar();
    } else {
      uploadSetupArea.classList.remove("hidden");
      uploadSummaryBar.classList.add("hidden");
      uploadPanel.classList.remove("compact-panel");
    }
  }

  // IndexedDB Draft Autosave (gracefully degrades if blocked/unavailable in private browsing)
  function openDraftDb() {
    return new Promise(function (resolve, reject) {
      let idb = null;
      try {
        idb = window.indexedDB;
      } catch (_) {
        reject(new Error("IndexedDB unavailable"));
        return;
      }
      if (!idb || typeof idb.open !== "function") {
        reject(new Error("IndexedDB unavailable"));
        return;
      }
      try {
        const req = idb.open(DRAFT_DB_NAME, 1);
        req.onupgradeneeded = function () {
          const db = req.result;
          if (!db.objectStoreNames.contains(DRAFT_STORE_NAME)) {
            db.createObjectStore(DRAFT_STORE_NAME);
          }
        };
        req.onsuccess = function () { resolve(req.result); };
        req.onerror = function () { reject(req.error || new Error("IndexedDB open failed")); };
        req.onblocked = function () { reject(new Error("IndexedDB blocked")); };
      } catch (err) {
        reject(err);
      }
    });
  }

  function buildDraftPayload() {
    return {
      savedAt: Date.now(),
      language_mode: (optLanguage && optLanguage.value) || "he+en",
      activePageIdx: activePageIdx,
      pages: scannedPages.map(function (pg, idx) {
        const lines = Array.isArray(pg.lines) ? pg.lines : [];
        return {
          page_num: pg.page_num || (idx + 1),
          title: pg.title || "",
          language_mode: pg.language_mode || (optLanguage ? optLanguage.value : "he+en"),
          image_data_url: pg.image_data_url || "",
          image_width: pg.image_width || 0,
          image_height: pg.image_height || 0,
          lines: lines,
          boxes: lines.map(function (ln) { return (ln && (ln.nbox || ln.box)) || null; }),
          text: pg.text || "",
          initialText: pg.initialText || "",
          editedText: pg.text || "",
          raw_text: pg.raw_text || "",
          corrections_applied: pg.corrections_applied || 0,
          appliedFixes: Array.isArray(pg.appliedFixes) ? pg.appliedFixes : []
        };
      })
    };
  }

  function isNonEmptyDraft(draft) {
    if (!draft || !Array.isArray(draft.pages) || draft.pages.length === 0) return false;
    return draft.pages.some(function (pg) {
      return Boolean(
        pg && (
          String(pg.editedText || pg.text || "").trim() ||
          String(pg.initialText || "").trim() ||
          String(pg.image_data_url || "").trim()
        )
      );
    });
  }

  async function saveDraftNow() {
    if (draftSaveTimer) {
      clearTimeout(draftSaveTimer);
      draftSaveTimer = null;
    }
    if (!scannedPages.length) return false;
    let db = null;
    try {
      db = await openDraftDb();
      const payload = buildDraftPayload();
      await new Promise(function (resolve, reject) {
        const tx = db.transaction(DRAFT_STORE_NAME, "readwrite");
        tx.objectStore(DRAFT_STORE_NAME).put(payload, DRAFT_KEY);
        tx.oncomplete = function () { resolve(); };
        tx.onerror = function () { reject(tx.error || new Error("Draft write failed")); };
        tx.onabort = function () { reject(tx.error || new Error("Draft write aborted")); };
      });
      return true;
    } catch (_) {
      return false;
    } finally {
      if (db && typeof db.close === "function") {
        try { db.close(); } catch (_) {}
      }
    }
  }

  function scheduleDraftAutosave() {
    if (draftSaveTimer) clearTimeout(draftSaveTimer);
    if (!scannedPages.length) return;
    draftSaveTimer = setTimeout(function () {
      draftSaveTimer = null;
      saveDraftNow();
    }, DRAFT_AUTOSAVE_DEBOUNCE_MS);
  }

  async function loadDraftFromDb() {
    let db = null;
    try {
      db = await openDraftDb();
      return await new Promise(function (resolve, reject) {
        const tx = db.transaction(DRAFT_STORE_NAME, "readonly");
        const req = tx.objectStore(DRAFT_STORE_NAME).get(DRAFT_KEY);
        req.onsuccess = function () { resolve(req.result || null); };
        req.onerror = function () { reject(req.error || new Error("Draft read failed")); };
      });
    } catch (_) {
      return null;
    } finally {
      if (db && typeof db.close === "function") {
        try { db.close(); } catch (_) {}
      }
    }
  }

  async function clearDraft() {
    if (draftSaveTimer) {
      clearTimeout(draftSaveTimer);
      draftSaveTimer = null;
    }
    pendingDraftData = null;
    let db = null;
    try {
      db = await openDraftDb();
      await new Promise(function (resolve, reject) {
        const tx = db.transaction(DRAFT_STORE_NAME, "readwrite");
        tx.objectStore(DRAFT_STORE_NAME).delete(DRAFT_KEY);
        tx.oncomplete = function () { resolve(); };
        tx.onerror = function () { reject(tx.error || new Error("Draft delete failed")); };
        tx.onabort = function () { reject(tx.error || new Error("Draft delete aborted")); };
      });
      return true;
    } catch (_) {
      return false;
    } finally {
      if (db && typeof db.close === "function") {
        try { db.close(); } catch (_) {}
      }
    }
  }

  function releasePageOriginalBlobs(pages) {
    (pages || []).forEach(function (pg) {
      if (pg && pg.originalBlob) {
        pg.originalBlob = null;
      }
    });
  }

  function formatDraftTimestamp(ts) {
    if (!ts) return "";
    try {
      return new Date(ts).toLocaleString(uiLang === "he" ? "he-IL" : undefined, {
        month: "short",
        day: "numeric",
        hour: "2-digit",
        minute: "2-digit"
      });
    } catch (_) {
      return "";
    }
  }

  function updateDraftBannerText() {
    if (!draftBannerMsg || !pendingDraftData) return;
    const count = pendingDraftData.pages.length;
    const tsStr = formatDraftTimestamp(pendingDraftData.savedAt);
    if (uiLang === "he") {
      draftBannerMsg.textContent =
        "נמצאה טיוטה שמורה (" + count + (count === 1 ? " עמוד" : " עמודים") +
        (tsStr ? " · " + tsStr : "") + "). לשחזר אותה?";
    } else {
      draftBannerMsg.textContent =
        "Saved draft found (" + count + " page" + (count === 1 ? "" : "s") +
        (tsStr ? " · " + tsStr : "") + "). Restore your work?";
    }
  }

  function hideDraftBanner() {
    if (draftBanner) draftBanner.classList.add("hidden");
  }

  async function checkForSavedDraft() {
    if (scannedPages.length > 0) return;
    const draft = await loadDraftFromDb();
    if (isNonEmptyDraft(draft)) {
      pendingDraftData = draft;
      updateDraftBannerText();
      if (draftBanner) draftBanner.classList.remove("hidden");
    }
  }

  function restoreSavedDraft() {
    if (!pendingDraftData || !isNonEmptyDraft(pendingDraftData)) {
      hideDraftBanner();
      return;
    }
    const draft = pendingDraftData;
    pendingDraftData = null;
    hideDraftBanner();
    releasePageOriginalBlobs(scannedPages);
    scannedPages = draft.pages.map(function (pg, idx) {
      const restoredText = typeof pg.editedText === "string" ? pg.editedText : (pg.text || "");
      return {
        page_num: pg.page_num || (idx + 1),
        title: pg.title || ("עמוד " + (idx + 1)),
        language_mode: pg.language_mode || draft.language_mode || "he+en",
        image_data_url: pg.image_data_url || "",
        image_width: pg.image_width || 0,
        image_height: pg.image_height || 0,
        lines: Array.isArray(pg.lines) ? pg.lines : [],
        text: restoredText,
        initialText: typeof pg.initialText === "string" ? pg.initialText : restoredText,
        raw_text: pg.raw_text || "",
        corrections_applied: pg.corrections_applied || 0,
        appliedFixes: Array.isArray(pg.appliedFixes) ? pg.appliedFixes : [],
        originalBlob: null,
        originalRotDeg: 0
      };
    });
    if (draft.language_mode && ["he", "he+en", "en"].includes(draft.language_mode)) {
      optLanguage.value = draft.language_mode;
    }
    activePageIdx = Math.max(0, Math.min(scannedPages.length - 1, Number(draft.activePageIdx) || 0));
    studioPanel.classList.remove("hidden");
    setUploadCollapsed(true);
    selectPage(activePageIdx);
    hasUnsavedEditsSinceExport = getEditedPages().length > 0;
    showToast(uiLang === "he" ? "הטיוטה שוחזרה בהצלחה." : "Saved draft restored.");
  }

  async function discardSavedDraft() {
    await clearDraft();
    hideDraftBanner();
    showToast(uiLang === "he" ? "הטיוטה נמחקה." : "Saved draft discarded.");
  }

  async function clearSessionAndDraft() {
    if (isScanning) return;
    const msg = uiLang === "he"
      ? "לנקות את העמודים הסרוקים והטיוטה השמורה?"
      : "Clear all scanned pages and the saved draft from this browser?";
    if (!window.confirm(msg)) return;
    releasePageOriginalBlobs(scannedPages);
    scannedPages = [];
    activePageIdx = 0;
    activeLineIdx = -1;
    hasUnsavedEditsSinceExport = false;
    await clearDraft();
    hideDraftBanner();
    studioPanel.classList.add("hidden");
    setUploadCollapsed(false);
    setStatus("");
    showToast(uiLang === "he" ? "הסשן והטיוטה נוקו." : "Session and draft cleared.");
  }

  if (restoreDraftBtn) restoreDraftBtn.addEventListener("click", restoreSavedDraft);
  if (discardDraftBtn) discardDraftBtn.addEventListener("click", discardSavedDraft);
  if (summaryClearBtn) summaryClearBtn.addEventListener("click", clearSessionAndDraft);

  expandUploadBtn.addEventListener("click", function () {
    setUploadCollapsed(false);
    uploadPanel.scrollIntoView({ behavior: "smooth", block: "start" });
  });
  summaryRulesBtn.addEventListener("click", openRulesModal);

  // Dynamic Editor Direction
  function detectDominantIsLtr(text) {
    const s = String(text || "");
    if (!s.trim()) return false;
    const hebCount = (s.match(/[\u0590-\u05FF]/g) || []).length;
    const latCount = (s.match(/[A-Za-z]/g) || []).length;
    if (latCount > 0 && hebCount === 0) return true;
    if (latCount > hebCount * 1.25) return true;
    if (hebCount >= latCount) return false;
    let ltrLead = 0;
    let rtlLead = 0;
    s.split("\n").forEach(function (rawLn) {
      const ln = rawLn.trim();
      if (!ln) return;
      if (/^(?:\d{1,3}[)\].:]|[A-Za-z]|#)/.test(ln)) {
        ltrLead++;
      } else if (/^[\u0590-\u05FF]/.test(ln)) {
        rtlLead++;
      }
    });
    return ltrLead >= rtlLead && ltrLead > 0;
  }

  function syncToggleDirBtn() {
    if (!toggleDirBtn) return;
    const curDir = editorTextarea.dir === "ltr" ? "ltr" : "rtl";
    toggleDirBtn.textContent = curDir === "ltr" ? "⇄ LTR" : "⇄ RTL";
  }

  function applyEditorDirection(lang, sampleText) {
    const mode = lang || (optLanguage ? optLanguage.value : "he");
    if (torahChipsBar) {
      torahChipsBar.classList.toggle("hidden", mode === "en");
    }
    const activePg = scannedPages[activePageIdx] || null;
    const overrideDir = activePg && (activePg.editorDirOverride === "ltr" || activePg.editorDirOverride === "rtl")
      ? activePg.editorDirOverride
      : "";
    if (mode === "en") {
      const d = overrideDir || "ltr";
      editorTextarea.dir = d;
      editorTextarea.style.textAlign = d === "ltr" ? "left" : "right";
      pageTitleInput.dir = "ltr";
      pageTitleInput.style.textAlign = "left";
      pageTitleInput.placeholder = "Page title (e.g., Page 1)";
      editorPaneLabel.textContent = uiLang === "he" ? "תמלול אנגלית (LTR)" : "English Transcription (LTR)";
    } else if (mode === "he+en") {
      const txt = typeof sampleText === "string"
        ? sampleText
        : ((activePg && activePg.text) || editorTextarea.value || "");
      if (overrideDir) {
        editorTextarea.dir = overrideDir;
        editorTextarea.style.textAlign = overrideDir === "ltr" ? "left" : "right";
      } else if (txt.trim()) {
        const isLtr = detectDominantIsLtr(txt);
        editorTextarea.dir = isLtr ? "ltr" : "rtl";
        editorTextarea.style.textAlign = isLtr ? "left" : "right";
      } else {
        editorTextarea.dir = "auto";
        editorTextarea.style.textAlign = "start";
      }
      pageTitleInput.dir = "auto";
      pageTitleInput.style.textAlign = "start";
      pageTitleInput.placeholder = "כותרת העמוד (לדוגמה: שיעור א')";
      editorPaneLabel.textContent = uiLang === "he" ? "תמלול דו-לשוני (אוטומטי)" : "Bilingual Transcription (Auto)";
    } else {
      const d = overrideDir || "rtl";
      editorTextarea.dir = d;
      editorTextarea.style.textAlign = d === "ltr" ? "left" : "right";
      pageTitleInput.dir = "rtl";
      pageTitleInput.style.textAlign = "right";
      pageTitleInput.placeholder = "כותרת העמוד (לדוגמה: שיעור א')";
      editorPaneLabel.textContent = uiLang === "he" ? "תמלול עברית (RTL)" : "Hebrew Transcription (RTL)";
    }
    syncToggleDirBtn();
  }

  if (toggleDirBtn) {
    toggleDirBtn.addEventListener("click", function () {
      const nextDir = editorTextarea.dir === "ltr" ? "rtl" : "ltr";
      editorTextarea.dir = nextDir;
      editorTextarea.style.textAlign = nextDir === "ltr" ? "left" : "right";
      if (scannedPages[activePageIdx]) {
        scannedPages[activePageIdx].editorDirOverride = nextDir;
        scheduleDraftAutosave();
      }
      syncToggleDirBtn();
    });
  }

  optLanguage.addEventListener("change", function () {
    try { localStorage.setItem("ohr_haksav_ocr_language", optLanguage.value); } catch (_) {}
    applyEditorDirection(optLanguage.value);
    updateScanEstimate();
  });
  [optPreset, optBeam, optDigitalPdf, optSpread].forEach(function (el) {
    if (el) el.addEventListener("change", updateScanEstimate);
  });
  applyEditorDirection(optLanguage.value);

  // Pending Edits Tracking
  function isPageEdited(pg) {
    return Boolean(pg && (pg.text || "") !== (pg.initialText || ""));
  }

  function getEditedPages() {
    const out = [];
    scannedPages.forEach(function (pg, idx) {
      if (isPageEdited(pg)) out.push({ idx: idx, pg: pg });
    });
    return out;
  }

  function updatePendingLearnUI() {
    const edited = getEditedPages();
    if (edited.length > 0) {
      learnBtn.textContent = uiLang === "he"
        ? ("🎓 שמור ולמד (" + edited.length + " עמ')*")
        : ("🎓 Save & Learn (" + edited.length + " page" + (edited.length === 1 ? "" : "s") + ")*");
      learnBtn.classList.add("has-pending");
    } else {
      learnBtn.textContent = uiLang === "he" ? "🎓 שמור ולמד תיקונים" : "🎓 Save & Learn Mistakes";
      learnBtn.classList.remove("has-pending");
    }
    // Refresh orange dots on page tabs cleanly without re-building everything
    pageTabs.querySelectorAll(".page-tab").forEach(function (tabBtn) {
      const idx = Number(tabBtn.dataset.pageIdx);
      const pg = scannedPages[idx];
      const existingDot = tabBtn.querySelector(".edited-dot");
      const editedNow = isPageEdited(pg);
      if (editedNow && !existingDot) {
        const dot = document.createElement("span");
        dot.className = "edited-dot";
        dot.title = "Edited — click Save & Learn to teach these corrections";
        tabBtn.appendChild(dot);
      } else if (!editedNow && existingDot) {
        existingDot.remove();
      }
    });
  }

  // Draft protection against accidental tab close
  window.addEventListener("beforeunload", function (e) {
    if (isScanning || hasUnsavedEditsSinceExport) {
      e.preventDefault();
      e.returnValue = "";
    }
  });

  // Torah Quick-Insert Chip Bar
  function insertAtCursor(str) {
    editorTextarea.focus();
    const start = editorTextarea.selectionStart || 0;
    const end = editorTextarea.selectionEnd || 0;
    let usedExec = false;
    try {
      if (document.queryCommandSupported && document.queryCommandSupported("insertText")) {
        usedExec = document.execCommand("insertText", false, str);
      }
    } catch (_) {}
    if (!usedExec) {
      const val = editorTextarea.value;
      editorTextarea.value = val.slice(0, start) + str + val.slice(end);
      editorTextarea.setSelectionRange(start + str.length, start + str.length);
    }
    if (scannedPages[activePageIdx]) {
      scannedPages[activePageIdx].text = editorTextarea.value;
      hasUnsavedEditsSinceExport = true;
      scheduleDraftAutosave();
    }
    updatePendingLearnUI();
    syncLineFromCursor();
    updateFindMatches();
  }

  TORAH_CHIPS.forEach(function (chipText) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "torah-chip";
    b.textContent = chipText;
    b.title = "Insert " + chipText;
    b.addEventListener("click", function () {
      insertAtCursor(chipText + " ");
    });
    torahChipsBar.appendChild(b);
  });

  // Queue rendering
  function renderQueue() {
    queueGrid.innerHTML = "";
    if (queue.length === 0) {
      queueGrid.classList.add("hidden");
      clearQueueBtn.classList.add("hidden");
      scanBtn.disabled = true;
      updateScanEstimate();
      return;
    }
    queueGrid.classList.remove("hidden");
    clearQueueBtn.classList.remove("hidden");
    scanBtn.disabled = isScanning;
    updateScanEstimate();

    queue.forEach(function (item, idx) {
      const card = document.createElement("div");
      card.className = "queue-item";

      const thumbWrap = document.createElement("div");
      thumbWrap.className = "queue-thumb-wrap";
      if (item.isPdf) {
        const pdfBadge = document.createElement("div");
        pdfBadge.className = "pdf-badge";
        pdfBadge.textContent = "PDF Document";
        thumbWrap.appendChild(pdfBadge);
      } else if (item.thumbUrl) {
        const img = document.createElement("img");
        img.src = item.thumbUrl;
        img.alt = item.name;
        img.style.transform = "rotate(" + item.rotDeg + "deg)";
        thumbWrap.appendChild(img);
      }

      const meta = document.createElement("div");
      meta.className = "queue-meta";
      const nameSpan = document.createElement("span");
      nameSpan.className = "queue-name";
      nameSpan.textContent = item.name;
      nameSpan.title = item.name;
      const sizeSpan = document.createElement("span");
      sizeSpan.className = "queue-size";
      sizeSpan.textContent = formatBytes(item.size);
      meta.appendChild(nameSpan);
      meta.appendChild(sizeSpan);

      const actions = document.createElement("div");
      actions.className = "queue-actions";

      const rotBtn = document.createElement("button");
      rotBtn.type = "button";
      rotBtn.className = "btn btn-ghost btn-xs";
      rotBtn.textContent = "↻ 90°" + (item.rotDeg ? " (" + item.rotDeg + "°)" : "");
      rotBtn.disabled = isScanning;
      rotBtn.addEventListener("click", function () {
        item.rotDeg = (item.rotDeg + 90) % 360;
        renderQueue();
      });

      const remBtn = document.createElement("button");
      remBtn.type = "button";
      remBtn.className = "btn btn-danger-soft btn-xs";
      remBtn.textContent = "×";
      remBtn.setAttribute("aria-label", "Remove " + item.name);
      remBtn.disabled = isScanning;
      remBtn.addEventListener("click", function () {
        if (item.thumbUrl) URL.revokeObjectURL(item.thumbUrl);
        queue.splice(idx, 1);
        renderQueue();
      });

      actions.appendChild(rotBtn);
      actions.appendChild(remBtn);

      card.appendChild(thumbWrap);
      card.appendChild(meta);
      card.appendChild(actions);
      queueGrid.appendChild(card);
    });
  }

  function extractCameraTimestampKey(filename) {
    const m = String(filename || "").match(
      /(?:^|[\\/])(?:IMG|PXL|DSC|MVIMG|VID|SCAN|Screenshot|Photo)?[_-]?((?:19|20)\d{6})[_-](\d{6})(?:[_-](\d{1,6}))?(?=[_.\-\sA-Za-z]|$)/i
    );
    if (!m) return null;
    const ymd = Number(m[1]);
    const hms = Number(m[2]);
    const sub = m[3] ? Number(m[3]) : 0;
    const mo = Math.floor((ymd % 10000) / 100);
    const dd = ymd % 100;
    const hh = Math.floor(hms / 10000);
    const mm = Math.floor((hms % 10000) / 100);
    const ss = hms % 100;
    if (mo < 1 || mo > 12 || dd < 1 || dd > 31 || hh > 23 || mm > 59 || ss > 59) return null;
    return [ymd, hms, sub];
  }

  function compareTsKeys(a, b) {
    for (let i = 0; i < 3; i++) {
      if (a[i] !== b[i]) return a[i] - b[i];
    }
    return 0;
  }

  function normalizeReverseCameraBatch(files) {
    if (!Array.isArray(files) || files.length < 2) return files;
    const keys = files.map(function (f) { return extractCameraTimestampKey(f && f.name); });
    if (keys.some(function (k) { return !k; })) return files;
    for (let i = 0; i < keys.length - 1; i++) {
      if (compareTsKeys(keys[i], keys[i + 1]) <= 0) return files;
    }
    return files.slice().reverse();
  }

  function addFilesToQueue(fileList) {
    const incoming = normalizeReverseCameraBatch(Array.from(fileList || []));
    if (!incoming.length) return;
    setStatus("");
    let skipped = [];
    let totalBytes = queue.reduce(function (acc, q) { return acc + (q.size || 0); }, 0);

    for (const f of incoming) {
      if (queue.length >= MAX_PAGES) {
        skipped.push(f.name + " (max " + MAX_PAGES + " files)");
        continue;
      }
      const lower = (f.name || "").toLowerCase();
      const hasAllowedExt = ALLOWED_EXTS.some(function (ext) { return lower.endsWith(ext); });
      if (!hasAllowedExt) {
        skipped.push(f.name + " (unsupported format)");
        continue;
      }
      if (f.size > MAX_FILE_BYTES) {
        skipped.push(f.name + " (exceeds 25 MB)");
        continue;
      }
      if (totalBytes + f.size > MAX_TOTAL_BYTES) {
        skipped.push(f.name + " (exceeds 80 MB total)");
        continue;
      }
      totalBytes += f.size;
      const isPdf = lower.endsWith(".pdf");
      const thumbUrl = isPdf ? null : URL.createObjectURL(f);
      queue.push({
        file: f,
        name: f.name || "page.jpg",
        size: f.size,
        isPdf: isPdf,
        thumbUrl: thumbUrl,
        rotDeg: 0
      });
    }

    if (skipped.length) {
      setStatus("Skipped: " + skipped.join(", "), "error");
    }
    renderQueue();
  }

  dropzone.addEventListener("click", function () { if (!isScanning) fileInput.click(); });
  dropzone.addEventListener("keydown", function (e) {
    if (!isScanning && (e.key === "Enter" || e.key === " ")) {
      e.preventDefault();
      fileInput.click();
    }
  });
  dropzone.addEventListener("dragover", function (e) { e.preventDefault(); dropzone.classList.add("dragover"); });
  dropzone.addEventListener("dragleave", function () { dropzone.classList.remove("dragover"); });
  dropzone.addEventListener("drop", function (e) {
    e.preventDefault();
    dropzone.classList.remove("dragover");
    if (!isScanning && e.dataTransfer && e.dataTransfer.files) {
      addFilesToQueue(e.dataTransfer.files);
    }
  });

  fileInput.addEventListener("change", function () {
    addFilesToQueue(fileInput.files);
    fileInput.value = "";
  });

  cameraBtn.addEventListener("click", function () { if (!isScanning) cameraInput.click(); });
  cameraInput.addEventListener("change", function () {
    addFilesToQueue(cameraInput.files);
    cameraInput.value = "";
  });

  clearQueueBtn.addEventListener("click", function () {
    if (isScanning) return;
    queue.forEach(function (item) { if (item.thumbUrl) URL.revokeObjectURL(item.thumbUrl); });
    queue = [];
    renderQueue();
    setStatus("");
  });

  // Adaptive Low-Confidence Cutoff (Desktop parity, calibrated for Hebrew CTC vs English TrOCR)
  function computeAdaptiveCutoff(lines) {
    const list = lines || [];
    const confs = list
      .map(function (ln) { return typeof ln.confidence === "number" ? ln.confidence : 1.0; })
      .filter(function (c) { return c > 0 && c <= 1.0; })
      .sort(function (a, b) { return a - b; });
    const enCount = list.filter(function (ln) { return ln && ln.language === "en"; }).length;
    const mostlyEnglish = list.length > 0 && enCount > list.length / 2;
    if (!confs.length) return mostlyEnglish ? 0.68 : 0.85;
    const mid = Math.floor(confs.length / 2);
    const median = confs.length % 2 === 1 ? confs[mid] : (confs[mid - 1] + confs[mid]) / 2;
    if (mostlyEnglish) {
      return Math.min(0.88, Math.max(0.68, median - 0.04));
    }
    return Math.min(0.945, Math.max(0.80, median - 0.02));
  }

  function getUncertainLineIndices(page) {
    if (!page || !Array.isArray(page.lines) || !page.lines.length) return [];
    const cutoff = computeAdaptiveCutoff(page.lines);
    const out = [];
    page.lines.forEach(function (ln, idx) {
      if (typeof ln.confidence === "number" && ln.confidence < cutoff) {
        out.push(idx);
      }
    });
    return out;
  }

  function updateUncertainBadge() {
    const page = scannedPages[activePageIdx];
    if (!page || !(page.lines && page.lines.length)) {
      uncertainJumpBtn.classList.add("hidden");
      return;
    }
    const uncertain = getUncertainLineIndices(page);
    uncertainJumpBtn.classList.remove("hidden");
    if (uncertain.length > 0) {
      uncertainJumpBtn.className = "btn btn-amber-pill";
      uncertainJumpBtn.disabled = false;
      uncertainJumpBtn.textContent = "⚠ " + uncertain.length + " Uncertain (F8)";
    } else {
      uncertainJumpBtn.className = "btn btn-confident-pill";
      uncertainJumpBtn.disabled = true;
      uncertainJumpBtn.textContent = "✓ All Confident";
    }
  }

  function jumpToNextUncertainLine() {
    const page = scannedPages[activePageIdx];
    if (!page) return;
    const uncertain = getUncertainLineIndices(page);
    if (!uncertain.length) {
      showToast("No uncertain lines on this page.");
      return;
    }
    let nextIdx = uncertain.find(function (i) { return i > activeLineIdx; });
    if (typeof nextIdx !== "number") nextIdx = uncertain[0];
    selectLineFromImage(nextIdx, true);
  }

  uncertainJumpBtn.addEventListener("click", jumpToNextUncertainLine);

  // Studio Image Zoom, Ink Enhancer, Drag-to-Pan & Ctrl+Wheel
  function applyImageZoom() {
    const page = scannedPages[activePageIdx];
    if (!page) return;
    imageStage.style.width = zoomMode === "fit" ? "100%" : (zoomMode + "%");
  }

  inkEnhanceBtn.addEventListener("click", function () {
    inkEnhanced = !inkEnhanced;
    studioImg.classList.toggle("ink-enhanced", inkEnhanced);
    inkEnhanceBtn.classList.toggle("active-toggle", inkEnhanced);
  });

  toggleMobileImageBtn.addEventListener("click", function () {
    const collapsed = imagePane.classList.toggle("image-collapsed");
    toggleMobileImageBtn.textContent = collapsed ? "Show Page Image" : "Hide Page Image";
  });

  imageViewport.addEventListener("wheel", function (e) {
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    const cur = zoomMode === "fit" ? 100 : zoomMode;
    const delta = e.deltaY < 0 ? 15 : -15;
    zoomMode = Math.max(50, Math.min(300, cur + delta));
    applyImageZoom();
  }, { passive: false });

  // Drag-to-pan without breaking SVG box clicks (paused during Region Select mode)
  let panState = null;
  let regionScanMode = false;
  let regionDragState = null;
  let lastRegionResult = null;

  imageViewport.addEventListener("mousedown", function (e) {
    if (e.button !== 0 || regionScanMode) return;
    panState = {
      startX: e.clientX,
      startY: e.clientY,
      scrollLeft: imageViewport.scrollLeft,
      scrollTop: imageViewport.scrollTop,
      moved: false
    };
  });
  window.addEventListener("mousemove", function (e) {
    if (!panState) return;
    const dx = e.clientX - panState.startX;
    const dy = e.clientY - panState.startY;
    if (!panState.moved && (Math.abs(dx) > 4 || Math.abs(dy) > 4)) {
      panState.moved = true;
      imageViewport.classList.add("is-panning");
    }
    if (panState.moved) {
      imageViewport.scrollLeft = panState.scrollLeft - dx;
      imageViewport.scrollTop = panState.scrollTop - dy;
    }
  });
  window.addEventListener("mouseup", function () {
    if (panState && panState.moved) {
      suppressBoxClickUntil = Date.now() + 140;
    }
    panState = null;
    imageViewport.classList.remove("is-panning");
  });

  function updateUndoRemoveUI() {
    const page = scannedPages[activePageIdx];
    const hasUndo = Boolean(page && Array.isArray(page._removedStack) && page._removedStack.length > 0);
    if (undoRemoveLineBtn) undoRemoveLineBtn.classList.toggle("hidden", !hasUndo);
  }

  function positionActiveBoxDeleteBtn() {
    const page = scannedPages[activePageIdx];
    if (!activeBoxDeleteBtn) return;
    if (
      !page ||
      !toggleBoxes.checked ||
      regionScanMode ||
      activeLineIdx < 0 ||
      !Array.isArray(page.lines) ||
      activeLineIdx >= page.lines.length
    ) {
      activeBoxDeleteBtn.classList.add("hidden");
      return;
    }
    const nb = page.lines[activeLineIdx] && page.lines[activeLineIdx].nbox;
    if (!nb || nb.w <= 0 || nb.h <= 0) {
      activeBoxDeleteBtn.classList.add("hidden");
      return;
    }
    activeBoxDeleteBtn.style.left = Math.min(98, (nb.x + nb.w) * 100) + "%";
    activeBoxDeleteBtn.style.top = Math.max(2, nb.y * 100) + "%";
    activeBoxDeleteBtn.classList.remove("hidden");
  }

  function removeLineAtIndex(lineIdx) {
    const page = scannedPages[activePageIdx];
    if (!page || !Array.isArray(page.lines) || lineIdx < 0 || lineIdx >= page.lines.length) return;
    if (!Array.isArray(page._removedStack)) page._removedStack = [];
    page._removedStack.push({
      lines: page.lines.map(function (ln) { return Object.assign({}, ln); }),
      text: editorTextarea.value,
      removedIdx: lineIdx
    });
    if (page._removedStack.length > 10) page._removedStack.shift();

    page.lines.splice(lineIdx, 1);
    page.lines.forEach(function (ln, i) { ln.index = i; });

    const textLines = editorTextarea.value.split("\n");
    if (lineIdx < textLines.length) {
      textLines.splice(lineIdx, 1);
      editorTextarea.value = textLines.join("\n");
      page.text = editorTextarea.value;
      hasUnsavedEditsSinceExport = true;
    }

    activeLineIdx = -1;
    renderOverlayBoxes();
    highlightActiveBox(false);
    updateUncertainBadge();
    renderPageTabs();
    updatePendingLearnUI();
    updateUndoRemoveUI();
    updateFindMatches();
    scheduleDraftAutosave();
    showToast("Removed line " + (lineIdx + 1) + ". Click Undo to restore.");
  }

  function undoLastRemovedLine() {
    const page = scannedPages[activePageIdx];
    if (!page || !Array.isArray(page._removedStack) || !page._removedStack.length) return;
    const snap = page._removedStack.pop();
    page.lines = snap.lines;
    editorTextarea.value = snap.text;
    page.text = snap.text;
    hasUnsavedEditsSinceExport = true;
    activeLineIdx = snap.removedIdx;
    renderOverlayBoxes();
    highlightActiveBox(false);
    updateUncertainBadge();
    renderPageTabs();
    updatePendingLearnUI();
    updateUndoRemoveUI();
    updateFindMatches();
    scheduleDraftAutosave();
    showToast("Restored removed line.");
  }

  if (activeBoxDeleteBtn) {
    activeBoxDeleteBtn.addEventListener("click", function (e) {
      e.stopPropagation();
      if (activeLineIdx >= 0) removeLineAtIndex(activeLineIdx);
    });
  }
  if (removeLineBtn) {
    removeLineBtn.addEventListener("click", function () {
      if (activeLineIdx >= 0) removeLineAtIndex(activeLineIdx);
    });
  }
  if (undoRemoveLineBtn) {
    undoRemoveLineBtn.addEventListener("click", undoLastRemovedLine);
  }

  function setRegionScanMode(enabled) {
    regionScanMode = Boolean(enabled);
    if (regionScanBtn) regionScanBtn.classList.toggle("active-region", regionScanMode);
    imageViewport.classList.toggle("region-selecting", regionScanMode);
    if (regionScanMode) {
      overlaySvg.style.display = "block";
      if (activeBoxDeleteBtn) activeBoxDeleteBtn.classList.add("hidden");
      showToast("Drag a rectangle over any word or region on the page to re-scan it.");
    } else {
      if (regionDragState && regionDragState.rectEl) {
        regionDragState.rectEl.remove();
      }
      regionDragState = null;
      renderOverlayBoxes();
      positionActiveBoxDeleteBtn();
    }
  }

  if (regionScanBtn) {
    regionScanBtn.addEventListener("click", function () {
      setRegionScanMode(!regionScanMode);
    });
  }

  function _clientToNormCoords(clientX, clientY) {
    const rect = studioImg.getBoundingClientRect();
    if (!rect || rect.width <= 0 || rect.height <= 0) return null;
    const x = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    const y = Math.max(0, Math.min(1, (clientY - rect.top) / rect.height));
    return { x: x, y: y };
  }

  async function decodeImageBlobForCrop(blob) {
    if (typeof createImageBitmap === "function") {
      try {
        const bitmap = await createImageBitmap(blob, { imageOrientation: "from-image" });
        return {
          source: bitmap,
          width: bitmap.width,
          height: bitmap.height,
          close: function () {
            try { bitmap.close(); } catch (_) {}
          }
        };
      } catch (_) {}
    }
    const objUrl = URL.createObjectURL(blob);
    try {
      const img = await new Promise(function (resolve, reject) {
        const el = new Image();
        el.onload = function () { resolve(el); };
        el.onerror = function () { reject(new Error("Image decode failed")); };
        el.src = objUrl;
      });
      return {
        source: img,
        width: img.naturalWidth || img.width,
        height: img.naturalHeight || img.height,
        close: function () {
          URL.revokeObjectURL(objUrl);
        }
      };
    } catch (err) {
      URL.revokeObjectURL(objUrl);
      throw err;
    }
  }

  async function cropFullResRegion(page, nbox) {
    if (!page || !page.originalBlob || !nbox) return null;
    let decoded = null;
    try {
      decoded = await decodeImageBlobForCrop(page.originalBlob);
      const sw = decoded.width;
      const sh = decoded.height;
      if (!sw || !sh) return null;
      const rot = (((Number(page.originalRotDeg) || 0) % 360) + 360) % 360;
      const effW = (rot === 90 || rot === 270) ? sh : sw;
      const effH = (rot === 90 || rot === 270) ? sw : sh;
      const cx = Math.max(0, Math.min(effW - 1, Math.round(nbox.x * effW)));
      const cy = Math.max(0, Math.min(effH - 1, Math.round(nbox.y * effH)));
      const cw = Math.max(8, Math.min(effW - cx, Math.round(nbox.w * effW)));
      const ch = Math.max(8, Math.min(effH - cy, Math.round(nbox.h * effH)));
      const scale = Math.min(1, MAX_REGION_CROP_SIDE / Math.max(cw, ch));
      const outW = Math.max(8, Math.round(cw * scale));
      const outH = Math.max(8, Math.round(ch * scale));

      const canvas = document.createElement("canvas");
      canvas.width = outW;
      canvas.height = outH;
      const ctx = canvas.getContext("2d");
      if (!ctx) return null;
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, outW, outH);
      if (scale < 1) ctx.scale(scale, scale);
      ctx.translate(-cx, -cy);
      if (rot === 90) {
        ctx.translate(sh, 0);
        ctx.rotate(Math.PI / 2);
      } else if (rot === 180) {
        ctx.translate(sw, sh);
        ctx.rotate(Math.PI);
      } else if (rot === 270) {
        ctx.translate(0, sw);
        ctx.rotate(-Math.PI / 2);
      }
      ctx.drawImage(decoded.source, 0, 0, sw, sh);

      const usePng = (outW * outH) <= 1800000;
      const dataUrl = usePng
        ? canvas.toDataURL("image/png")
        : canvas.toDataURL("image/jpeg", 0.94);
      if (!dataUrl || dataUrl.length < 40 || dataUrl.length > 16000000) return null;
      return dataUrl;
    } catch (_) {
      return null;
    } finally {
      if (decoded && typeof decoded.close === "function") decoded.close();
    }
  }

  function mapCroppedLinesToPage(lines, regionBox) {
    if (!Array.isArray(lines) || !regionBox) return lines;
    return lines.map(function (ln) {
      if (!ln || !ln.nbox) return ln;
      const nb = ln.nbox;
      return Object.assign({}, ln, {
        nbox: {
          x: Math.max(0, Math.min(1, regionBox.x + nb.x * regionBox.w)),
          y: Math.max(0, Math.min(1, regionBox.y + nb.y * regionBox.h)),
          w: Math.max(0, Math.min(1, nb.w * regionBox.w)),
          h: Math.max(0, Math.min(1, nb.h * regionBox.h))
        }
      });
    });
  }

  async function runRegionRescan(nbox) {
    const page = scannedPages[activePageIdx];
    if (!page || (!page.image_data_url && !page.originalBlob)) return;

    regionResultBar.classList.remove("hidden");
    regionStatusLabel.textContent = "Scanning region...";
    regionResultInput.value = "";
    regionResultInput.disabled = true;
    regionReplaceLineBtn.classList.toggle("hidden", activeLineIdx < 0);
    lastRegionResult = null;

    try {
      const fullResCropUrl = page.originalBlob ? await cropFullResRegion(page, nbox) : null;
      const useFullResCrop = Boolean(fullResCropUrl);
      const res = await fetch("/api/ocr/scan-region", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          image_data_url: useFullResCrop ? fullResCropUrl : page.image_data_url,
          nbox: useFullResCrop ? { x: 0, y: 0, w: 1, h: 1 } : nbox,
          ocr_language: page.language_mode || (optLanguage ? optLanguage.value : "he+en"),
          handwriting_preset: page.handwriting_preset || (optPreset ? optPreset.value : "auto"),
          clean_looseleaf: Boolean(optLooseleaf && optLooseleaf.checked),
          clean_shadows: Boolean(optShadows && optShadows.checked),
          high_accuracy: Boolean(optBeam && optBeam.checked),
          user_rules: loadUserRules()
        })
      });
      if (!res.ok) {
        let msg = "Region scan failed (" + res.status + ")";
        try {
          const ej = await res.json();
          if (ej && ej.detail) msg = ej.detail;
        } catch (_) {}
        throw new Error(msg);
      }
      const data = await res.json();
      if (useFullResCrop && Array.isArray(data.lines)) {
        data.lines = mapCroppedLinesToPage(data.lines, nbox);
      }
      lastRegionResult = data;
      const scannedText = (data.text || "").trim();
      regionResultInput.disabled = false;
      regionResultInput.value = scannedText;
      regionStatusLabel.textContent = scannedText ? "Region Result:" : "No text found in region:";
      regionReplaceLineBtn.classList.toggle("hidden", activeLineIdx < 0 || !scannedText);
      if (!scannedText) {
        showToast("No handwriting detected in that box — try drawing slightly wider margins.");
      }
    } catch (err) {
      regionResultInput.disabled = false;
      regionStatusLabel.textContent = "Region Error:";
      showToast(err && err.message ? err.message : "Region scan failed.");
    }
  }

  imageStage.addEventListener("pointerdown", function (e) {
    if (!regionScanMode) return;
    if (e.button !== 0 && e.pointerType === "mouse") return;
    const pt = _clientToNormCoords(e.clientX, e.clientY);
    if (!pt) return;
    e.preventDefault();
    try { imageStage.setPointerCapture(e.pointerId); } catch (_) {}
    const selRect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
    selRect.setAttribute("class", "region-select-rect");
    selRect.setAttribute("x", String(pt.x * 1000));
    selRect.setAttribute("y", String(pt.y * 1000));
    selRect.setAttribute("width", "0");
    selRect.setAttribute("height", "0");
    overlaySvg.style.display = "block";
    overlaySvg.appendChild(selRect);
    regionDragState = {
      pointerId: e.pointerId,
      startX: pt.x,
      startY: pt.y,
      curX: pt.x,
      curY: pt.y,
      rectEl: selRect
    };
  });

  imageStage.addEventListener("pointermove", function (e) {
    if (!regionDragState || e.pointerId !== regionDragState.pointerId) return;
    const pt = _clientToNormCoords(e.clientX, e.clientY);
    if (!pt) return;
    regionDragState.curX = pt.x;
    regionDragState.curY = pt.y;
    const x1 = Math.min(regionDragState.startX, pt.x);
    const y1 = Math.min(regionDragState.startY, pt.y);
    const w = Math.abs(pt.x - regionDragState.startX);
    const h = Math.abs(pt.y - regionDragState.startY);
    regionDragState.rectEl.setAttribute("x", String(x1 * 1000));
    regionDragState.rectEl.setAttribute("y", String(y1 * 1000));
    regionDragState.rectEl.setAttribute("width", String(w * 1000));
    regionDragState.rectEl.setAttribute("height", String(h * 1000));
  });

  function finishRegionDrag(e, cancelled) {
    if (!regionDragState || (e && e.pointerId !== regionDragState.pointerId)) return;
    const st = regionDragState;
    regionDragState = null;
    if (st.rectEl) st.rectEl.remove();
    if (cancelled) return;
    const x1 = Math.min(st.startX, st.curX);
    const y1 = Math.min(st.startY, st.curY);
    const w = Math.abs(st.curX - st.startX);
    const h = Math.abs(st.curY - st.startY);
    if (w < 0.015 || h < 0.015) {
      showToast("Drag a larger rectangle to re-scan a region.");
      return;
    }
    setRegionScanMode(false);
    runRegionRescan({ x: x1, y: y1, w: w, h: h });
  }

  imageStage.addEventListener("pointerup", function (e) { finishRegionDrag(e, false); });
  imageStage.addEventListener("pointercancel", function (e) { finishRegionDrag(e, true); });

  if (regionReplaceLineBtn) {
    regionReplaceLineBtn.addEventListener("click", function () {
      const page = scannedPages[activePageIdx];
      const txt = (regionResultInput.value || "").trim();
      if (!page || activeLineIdx < 0 || !txt) return;
      const textLines = editorTextarea.value.split("\n");
      if (activeLineIdx < textLines.length) {
        textLines[activeLineIdx] = txt;
        editorTextarea.value = textLines.join("\n");
        page.text = editorTextarea.value;
        hasUnsavedEditsSinceExport = true;
      }
      if (Array.isArray(page.lines) && activeLineIdx < page.lines.length) {
        page.lines[activeLineIdx].text = txt;
        if (lastRegionResult && Array.isArray(lastRegionResult.lines) && lastRegionResult.lines.length) {
          page.lines[activeLineIdx].confidence = lastRegionResult.lines[0].confidence;
          page.lines[activeLineIdx].language = lastRegionResult.lines[0].language;
        }
      }
      renderOverlayBoxes();
      highlightActiveBox(false);
      updateUncertainBadge();
      updatePendingLearnUI();
      updateFindMatches();
      scheduleDraftAutosave();
      regionResultBar.classList.add("hidden");
      showToast("Replaced line " + (activeLineIdx + 1) + " with region scan.");
    });
  }

  if (regionInsertBtn) {
    regionInsertBtn.addEventListener("click", function () {
      const txt = (regionResultInput.value || "").trim();
      if (!txt) return;
      insertAtCursor(txt);
      regionResultBar.classList.add("hidden");
      showToast("Inserted region text at cursor.");
    });
  }

  if (regionAppendBtn) {
    regionAppendBtn.addEventListener("click", function () {
      const page = scannedPages[activePageIdx];
      const txt = (regionResultInput.value || "").trim();
      if (!page || !txt) return;
      editorTextarea.value = editorTextarea.value ? (editorTextarea.value + "\n" + txt) : txt;
      page.text = editorTextarea.value;
      hasUnsavedEditsSinceExport = true;
      if (lastRegionResult && Array.isArray(lastRegionResult.lines) && lastRegionResult.lines.length) {
        const splitLines = txt.split("\n");
        lastRegionResult.lines.forEach(function (ln, idx) {
          const lineTxt = splitLines.length === lastRegionResult.lines.length ? splitLines[idx] : (ln.text || txt);
          page.lines.push(Object.assign({}, ln, { index: page.lines.length, text: lineTxt }));
        });
      }
      renderOverlayBoxes();
      updateUncertainBadge();
      renderPageTabs();
      updatePendingLearnUI();
      updateFindMatches();
      scheduleDraftAutosave();
      regionResultBar.classList.add("hidden");
      showToast("Appended region scan to page.");
    });
  }

  if (regionCopyBtn) {
    regionCopyBtn.addEventListener("click", function () {
      const txt = (regionResultInput.value || "").trim();
      if (!txt) return;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(txt).then(function () {
          showToast("Copied region text.");
        }).catch(function () {});
      }
    });
  }

  if (regionDismissBtn) {
    regionDismissBtn.addEventListener("click", function () {
      regionResultBar.classList.add("hidden");
    });
  }

  // SVG Line Overlay Rendering
  function renderOverlayBoxes() {
    overlaySvg.innerHTML = "";
    const page = scannedPages[activePageIdx];
    if (!page || !toggleBoxes.checked) {
      overlaySvg.style.display = "none";
      positionActiveBoxDeleteBtn();
      return;
    }
    overlaySvg.style.display = "block";
    const cutoff = computeAdaptiveCutoff(page.lines || []);
    (page.lines || []).forEach(function (line, idx) {
      const nb = line.nbox;
      if (!nb || nb.w <= 0 || nb.h <= 0) return;
      const rect = document.createElementNS("http://www.w3.org/2000/svg", "rect");
      rect.setAttribute("x", String(nb.x * 1000));
      rect.setAttribute("y", String(nb.y * 1000));
      rect.setAttribute("width", String(nb.w * 1000));
      rect.setAttribute("height", String(nb.h * 1000));
      rect.setAttribute("rx", "4");
      rect.setAttribute("vector-effect", "non-scaling-stroke");
      const conf = typeof line.confidence === "number" ? line.confidence : 1.0;
      const isLow = conf < cutoff;
      let cls = "line-box";
      if (isLow) cls += " low-conf";
      if (idx === activeLineIdx) cls += " active";
      rect.setAttribute("class", cls);
      rect.dataset.lineIdx = String(idx);

      const titleEl = document.createElementNS("http://www.w3.org/2000/svg", "title");
      const pct = Math.round(conf * 100);
      titleEl.textContent = "Line " + (idx + 1) + " · Confidence: " + pct + "%" + (isLow ? " (Uncertain — click to verify)" : "");
      rect.appendChild(titleEl);

      rect.addEventListener("click", function () {
        if (Date.now() < suppressBoxClickUntil || regionScanMode) return;
        selectLineFromImage(idx, false);
      });
      overlaySvg.appendChild(rect);
    });
    positionActiveBoxDeleteBtn();
  }

  function highlightActiveBox(scrollIntoView) {
    const rects = overlaySvg.querySelectorAll("rect.line-box");
    rects.forEach(function (r) {
      const idx = Number(r.dataset.lineIdx);
      r.classList.toggle("active", idx === activeLineIdx);
      if (idx === activeLineIdx && scrollIntoView) {
        const boxTop = r.getBoundingClientRect().top;
        const vpRect = imageViewport.getBoundingClientRect();
        if (boxTop < vpRect.top + 20 || boxTop > vpRect.bottom - 40) {
          r.scrollIntoView({ block: "center", behavior: "smooth" });
        }
      }
    });
    const page = scannedPages[activePageIdx];
    const totalLines = editorTextarea.value ? editorTextarea.value.split("\n").length : 0;
    const hasActiveBox = Boolean(page && Array.isArray(page.lines) && activeLineIdx >= 0 && activeLineIdx < page.lines.length);
    if (activeLineIdx >= 0 && totalLines > 0) {
      activeLinePill.textContent = "Line " + (activeLineIdx + 1) + " / " + totalLines;
      activeLinePill.classList.remove("hidden");
    } else {
      activeLinePill.classList.add("hidden");
    }
    if (removeLineBtn) removeLineBtn.classList.toggle("hidden", !hasActiveBox);
    if (regionReplaceLineBtn && !regionResultBar.classList.contains("hidden")) {
      regionReplaceLineBtn.classList.toggle("hidden", !hasActiveBox || !(regionResultInput.value || "").trim());
    }
    positionActiveBoxDeleteBtn();
  }

  function selectLineFromImage(lineIdx, scrollBoxIntoView) {
    activeLineIdx = lineIdx;
    highlightActiveBox(Boolean(scrollBoxIntoView));
    const lines = editorTextarea.value.split("\n");
    if (lineIdx < 0 || lineIdx >= lines.length) return;
    let startPos = 0;
    for (let i = 0; i < lineIdx; i++) {
      startPos += lines[i].length + 1;
    }
    editorTextarea.focus();
    // Place cursor cleanly at line start (never select-all so keypress won't overwrite the line!)
    editorTextarea.setSelectionRange(startPos, startPos);

    // Scroll textarea smoothly to bring target line into view
    const approxLinePx = editorFontPx * 1.75;
    const targetScroll = Math.max(0, lineIdx * approxLinePx - editorTextarea.clientHeight * 0.35);
    editorTextarea.scrollTop = targetScroll;

    // Brief visual focus highlight
    editorTextarea.classList.remove("line-jump-flash");
    void editorTextarea.offsetWidth;
    editorTextarea.classList.add("line-jump-flash");
  }

  function syncLineFromCursor() {
    const pos = editorTextarea.selectionStart || 0;
    const lineIdx = editorTextarea.value.slice(0, pos).split("\n").length - 1;
    if (lineIdx !== activeLineIdx) {
      activeLineIdx = lineIdx;
      highlightActiveBox(true);
    }
  }

  // Page Tabs & Clickable Applied Auto-Fixes Pill
  function renderPageTabs() {
    pageTabs.innerHTML = "";
    scannedPages.forEach(function (pg, idx) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "page-tab" + (idx === activePageIdx ? " active" : "");
      btn.dataset.pageIdx = String(idx);
      const lbl = document.createElement("span");
      lbl.textContent = (uiLang === "he" ? "עמוד " : "Page ") + (idx + 1);
      btn.appendChild(lbl);
      if (isPageEdited(pg)) {
        const dot = document.createElement("span");
        dot.className = "edited-dot";
        dot.title = "Edited — click Save & Learn to teach these corrections";
        btn.appendChild(dot);
      }
      btn.addEventListener("click", function () {
        selectPage(idx);
        scheduleDraftAutosave();
      });
      pageTabs.appendChild(btn);
    });

    const active = scannedPages[activePageIdx];
    if (active) {
      const statsGroup = document.createElement("div");
      statsGroup.className = "page-stats-group";

      const lineCount = (active.lines || []).length;
      const lineStats = document.createElement("span");
      lineStats.className = "page-stats-text";
      lineStats.textContent = lineCount + (uiLang === "he" ? " שורות" : " lines");
      statsGroup.appendChild(lineStats);

      const fixCount = (active.appliedFixes && active.appliedFixes.length) || active.corrections_applied || 0;
      const fixPill = document.createElement("button");
      fixPill.type = "button";
      fixPill.className = "autofix-pill";
      if (fixCount > 0) {
        fixPill.textContent = "✨ Applied " + fixCount + " auto-fix" + (fixCount === 1 ? "" : "es");
        fixPill.title = "Click to inspect applied auto-fixes or disable & undo any rule";
        fixPill.addEventListener("click", openAppliedFixesModal);
      } else {
        fixPill.textContent = "0 auto-fixes";
        fixPill.disabled = true;
      }
      statsGroup.appendChild(fixPill);
      pageTabs.appendChild(statsGroup);
    }
    copyAllBtn.classList.toggle("hidden", scannedPages.length <= 1);
  }

  function selectPage(idx) {
    if (idx < 0 || idx >= scannedPages.length) return;
    activePageIdx = idx;
    activeLineIdx = -1;
    const pg = scannedPages[idx];
    studioImg.src = pg.image_data_url;
    studioImg.classList.toggle("ink-enhanced", inkEnhanced);
    pageTitleInput.value = pg.title || ("עמוד " + (idx + 1));
    editorTextarea.value = pg.text || "";
    editorTextarea.style.fontSize = editorFontPx + "px";
    applyEditorDirection(pg.language_mode || optLanguage.value);
    applyImageZoom();
    renderPageTabs();
    renderOverlayBoxes();
    updateUncertainBadge();
    updatePendingLearnUI();
    activeLinePill.classList.add("hidden");
    if (removeLineBtn) removeLineBtn.classList.add("hidden");
    if (regionResultBar) regionResultBar.classList.add("hidden");
    setRegionScanMode(false);
    updateUndoRemoveUI();
    updateFindMatches();
  }

  pageTitleInput.addEventListener("input", function () {
    if (scannedPages[activePageIdx]) {
      scannedPages[activePageIdx].title = pageTitleInput.value;
      hasUnsavedEditsSinceExport = true;
      scheduleDraftAutosave();
    }
  });

  editorTextarea.addEventListener("input", function () {
    if (scannedPages[activePageIdx]) {
      scannedPages[activePageIdx].text = editorTextarea.value;
      hasUnsavedEditsSinceExport = true;
      scheduleDraftAutosave();
    }
    syncLineFromCursor();
    updatePendingLearnUI();
    updateFindMatches();
  });
  editorTextarea.addEventListener("click", syncLineFromCursor);
  editorTextarea.addEventListener("keyup", syncLineFromCursor);

  toggleBoxes.addEventListener("change", renderOverlayBoxes);
  zoomOutBtn.addEventListener("click", function () {
    const cur = zoomMode === "fit" ? 100 : zoomMode;
    zoomMode = Math.max(50, cur - 25);
    applyImageZoom();
  });
  zoomInBtn.addEventListener("click", function () {
    const cur = zoomMode === "fit" ? 100 : zoomMode;
    zoomMode = Math.min(300, cur + 25);
    applyImageZoom();
  });
  zoom100Btn.addEventListener("click", function () { zoomMode = 100; applyImageZoom(); });
  zoomFitBtn.addEventListener("click", function () { zoomMode = "fit"; applyImageZoom(); });

  fontDecBtn.addEventListener("click", function () {
    editorFontPx = Math.max(13, editorFontPx - 2);
    editorTextarea.style.fontSize = editorFontPx + "px";
  });
  fontIncBtn.addEventListener("click", function () {
    editorFontPx = Math.min(34, editorFontPx + 2);
    editorTextarea.style.fontSize = editorFontPx + "px";
  });

  copyPageBtn.addEventListener("click", async function () {
    const pg = scannedPages[activePageIdx];
    if (!pg) return;
    try {
      await navigator.clipboard.writeText(pg.text || "");
      if (scannedPages.length === 1) {
        hasUnsavedEditsSinceExport = false;
      }
      showToast("Copied Page " + (activePageIdx + 1) + " to clipboard.");
    } catch (_) {
      showToast("Select text and press Ctrl+C to copy.");
    }
  });

  copyAllBtn.addEventListener("click", async function () {
    if (!scannedPages.length) return;
    const combined = scannedPages.map(function (pg, i) {
      return "--- " + (pg.title || ("עמוד " + (i + 1))) + " ---\n" + (pg.text || "");
    }).join("\n\n");
    try {
      await navigator.clipboard.writeText(combined);
      hasUnsavedEditsSinceExport = false;
      showToast("Copied all " + scannedPages.length + " pages to clipboard.");
    } catch (_) {
      showToast("Copy failed; please copy from editor.");
    }
  });

  // Inline Find & Replace (with Learn as Rule)
  function getFindMatchPositions(query) {
    if (!query) return [];
    const hay = editorTextarea.value || "";
    const positions = [];
    let pos = 0;
    while (pos <= hay.length) {
      const found = hay.indexOf(query, pos);
      if (found === -1) break;
      positions.push(found);
      pos = found + Math.max(1, query.length);
    }
    return positions;
  }

  function updateFindMatches() {
    if (findReplaceBar.classList.contains("hidden")) return;
    const q = frFindInput.value || "";
    const matches = getFindMatchPositions(q);
    if (!q || !matches.length) {
      currentFindIdx = -1;
      frMatchCount.textContent = "0 / 0";
      return;
    }
    if (currentFindIdx < 0 || currentFindIdx >= matches.length) {
      currentFindIdx = 0;
    }
    frMatchCount.textContent = (currentFindIdx + 1) + " / " + matches.length;
  }

  function focusFindMatch(step) {
    const q = frFindInput.value || "";
    const matches = getFindMatchPositions(q);
    if (!matches.length) {
      frMatchCount.textContent = "0 / 0";
      return;
    }
    if (currentFindIdx < 0) {
      currentFindIdx = step < 0 ? matches.length - 1 : 0;
    } else {
      currentFindIdx = (currentFindIdx + step + matches.length) % matches.length;
    }
    const start = matches[currentFindIdx];
    editorTextarea.focus();
    editorTextarea.setSelectionRange(start, start + q.length);
    syncLineFromCursor();
    frMatchCount.textContent = (currentFindIdx + 1) + " / " + matches.length;
  }

  function openFindReplace(focusReplace) {
    findReplaceBar.classList.remove("hidden");
    toggleFindBtn.classList.add("active-toggle");
    // Pre-fill Find with selected editor text if non-empty and single-line
    const selStart = editorTextarea.selectionStart || 0;
    const selEnd = editorTextarea.selectionEnd || 0;
    if (selEnd > selStart) {
      const sel = editorTextarea.value.slice(selStart, selEnd);
      if (sel && sel.indexOf("\n") === -1 && sel.length <= 80) {
        frFindInput.value = sel;
      }
    }
    updateFindMatches();
    if (focusReplace) {
      frReplaceInput.focus();
      frReplaceInput.select();
    } else {
      frFindInput.focus();
      frFindInput.select();
    }
  }

  function closeFindReplace() {
    findReplaceBar.classList.add("hidden");
    toggleFindBtn.classList.remove("active-toggle");
  }

  toggleFindBtn.addEventListener("click", function () {
    if (findReplaceBar.classList.contains("hidden")) {
      openFindReplace(false);
    } else {
      closeFindReplace();
    }
  });
  frCloseBtn.addEventListener("click", closeFindReplace);
  frFindInput.addEventListener("input", function () {
    currentFindIdx = -1;
    updateFindMatches();
  });
  frFindInput.addEventListener("keydown", function (e) {
    if (e.key === "Enter") {
      e.preventDefault();
      focusFindMatch(e.shiftKey ? -1 : 1);
    }
  });
  frNextBtn.addEventListener("click", function () { focusFindMatch(1); });
  frPrevBtn.addEventListener("click", function () { focusFindMatch(-1); });

  function maybeLearnFromFindReplace(findStr, replStr) {
    if (!frLearnRuleCb.checked) return false;
    const r = findStr.trim();
    const c = replStr.trim();
    if (!r || !c || r === c || r.length > 120 || c.length > 120) return false;
    upsertUserRules([{ raw_text: r, corrected_text: c }], true);
    return true;
  }

  frReplaceBtn.addEventListener("click", function () {
    const q = frFindInput.value || "";
    const repl = frReplaceInput.value || "";
    if (!q) return;
    const matches = getFindMatchPositions(q);
    if (!matches.length) {
      showToast("No match found.");
      return;
    }
    const idx = currentFindIdx >= 0 && currentFindIdx < matches.length ? currentFindIdx : 0;
    const pos = matches[idx];
    const val = editorTextarea.value;
    editorTextarea.value = val.slice(0, pos) + repl + val.slice(pos + q.length);
    if (scannedPages[activePageIdx]) {
      scannedPages[activePageIdx].text = editorTextarea.value;
      hasUnsavedEditsSinceExport = true;
      scheduleDraftAutosave();
    }
    editorTextarea.setSelectionRange(pos + repl.length, pos + repl.length);
    const learned = maybeLearnFromFindReplace(q, repl);
    updatePendingLearnUI();
    updateFindMatches();
    showToast(learned ? ("Replaced & learned rule: " + q.trim() + " → " + repl.trim()) : "Replaced 1 occurrence.");
  });

  frReplaceAllBtn.addEventListener("click", function () {
    const q = frFindInput.value || "";
    const repl = frReplaceInput.value || "";
    if (!q) return;
    const matches = getFindMatchPositions(q);
    if (!matches.length) {
      showToast("No matches found.");
      return;
    }
    editorTextarea.value = editorTextarea.value.split(q).join(repl);
    if (scannedPages[activePageIdx]) {
      scannedPages[activePageIdx].text = editorTextarea.value;
      hasUnsavedEditsSinceExport = true;
      scheduleDraftAutosave();
    }
    const learned = maybeLearnFromFindReplace(q, repl);
    updatePendingLearnUI();
    updateFindMatches();
    showToast(
      "Replaced " + matches.length + " occurrence(s)" +
      (learned ? " & learned rule!" : ".")
    );
  });

  // Global Keyboard Shortcuts (F8, Ctrl+F, Ctrl+H, Escape) & Modal Focus Management
  let lastFocusedBeforeModal = null;
  function openModalWithFocus(backdrop) {
    if (!backdrop) return;
    lastFocusedBeforeModal = document.activeElement;
    backdrop.classList.remove("hidden");
    const focusable = backdrop.querySelector("button, [href], input:not([type='hidden']), select, textarea, [tabindex]:not([tabindex='-1'])");
    if (focusable && typeof focusable.focus === "function") {
      setTimeout(function () { focusable.focus(); }, 0);
    }
  }
  function hideModalAndRestoreFocus(backdrop) {
    if (!backdrop) return;
    backdrop.classList.add("hidden");
    if (lastFocusedBeforeModal && typeof lastFocusedBeforeModal.focus === "function") {
      const prev = lastFocusedBeforeModal;
      lastFocusedBeforeModal = null;
      setTimeout(function () { prev.focus(); }, 0);
    }
  }

  function isAnyModalOpen() {
    return !learnModalBackdrop.classList.contains("hidden") ||
      !rulesModalBackdrop.classList.contains("hidden") ||
      !exportModalBackdrop.classList.contains("hidden") ||
      !appliedFixesModalBackdrop.classList.contains("hidden") ||
      (termsModalBackdrop && !termsModalBackdrop.classList.contains("hidden"));
  }

  function closeAllModals() {
    learnModalBackdrop.classList.add("hidden");
    rulesModalBackdrop.classList.add("hidden");
    exportModalBackdrop.classList.add("hidden");
    appliedFixesModalBackdrop.classList.add("hidden");
    if (termsModalBackdrop) termsModalBackdrop.classList.add("hidden");
    if (lastFocusedBeforeModal && typeof lastFocusedBeforeModal.focus === "function") {
      const prev = lastFocusedBeforeModal;
      lastFocusedBeforeModal = null;
      setTimeout(function () { prev.focus(); }, 0);
    }
  }

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape") {
      if (isAnyModalOpen()) {
        closeAllModals();
        return;
      }
      if (regionScanMode) {
        setRegionScanMode(false);
        return;
      }
      if (regionResultBar && !regionResultBar.classList.contains("hidden")) {
        regionResultBar.classList.add("hidden");
        return;
      }
      if (!findReplaceBar.classList.contains("hidden")) {
        closeFindReplace();
        return;
      }
    }
    if (e.key === "F8" && !studioPanel.classList.contains("hidden") && !isAnyModalOpen()) {
      e.preventDefault();
      jumpToNextUncertainLine();
      return;
    }
    if ((e.ctrlKey || e.metaKey) && !studioPanel.classList.contains("hidden") && !isAnyModalOpen()) {
      const k = (e.key || "").toLowerCase();
      if (k === "f") {
        e.preventDefault();
        openFindReplace(false);
      } else if (k === "h") {
        e.preventDefault();
        openFindReplace(true);
      }
    }
  });

  // Backdrop click closes all modals
  [learnModalBackdrop, rulesModalBackdrop, exportModalBackdrop, appliedFixesModalBackdrop, termsModalBackdrop].forEach(function (backdrop) {
    if (!backdrop) return;
    backdrop.addEventListener("click", function (e) {
      if (e.target === backdrop) {
        backdrop.classList.add("hidden");
      }
    });
  });

  if (openTermsBtn && termsModalBackdrop) {
    openTermsBtn.addEventListener("click", function () {
      openModalWithFocus(termsModalBackdrop);
    });
  }
  if (closeTermsModal && termsModalBackdrop) {
    closeTermsModal.addEventListener("click", function () {
      hideModalAndRestoreFocus(termsModalBackdrop);
    });
  }
  if (okTermsBtn && termsModalBackdrop) {
    okTermsBtn.addEventListener("click", function () {
      hideModalAndRestoreFocus(termsModalBackdrop);
    });
  }

  // Cancel Scan Button
  cancelScanBtn.addEventListener("click", function () {
    if (scanAbortController) {
      cancelScanBtn.disabled = true;
      cancelScanBtn.textContent = "Cancelling...";
      scanAbortController.abort();
    }
  });

  // Scan via NDJSON streaming
  scanBtn.addEventListener("click", async function () {
    if (isScanning || queue.length === 0) return;

    if (getEditedPages().length > 0) {
      const confirmMsg = uiLang === "he"
        ? "יש לכם עריכות שלא נשמרו בעמודים שנסרקו. סריקה מחדש תמחק אותן. להמשיך?"
        : "You have unsaved edits on your scanned pages. Re-scanning will replace them. Continue?";
      if (!window.confirm(confirmMsg)) return;
    }

    isScanning = true;
    scanAbortController = new AbortController();
    cancelScanBtn.disabled = false;
    cancelScanBtn.textContent = uiLang === "he" ? "⏹ בטל סריקה" : "⏹ Cancel Scan";
    cancelScanBtn.classList.remove("hidden");
    renderQueue();
    setStatus("");
    startScanTiming(getScanModeKey());
    setProgress(3, uiLang === "he" ? "מעלה עמודים..." : "Uploading pages...");
    const activeScanFiles = queue.map(function (item) {
      return { file: item.file, isPdf: Boolean(item.isPdf), rotDeg: item.rotDeg || 0 };
    });
    releasePageOriginalBlobs(scannedPages);
    scannedPages = [];
    activePageIdx = 0;
    hasUnsavedEditsSinceExport = false;
    hideDraftBanner();
    clearDraft();
    studioPanel.classList.add("hidden");
    setUploadCollapsed(true);

    let scrolledToStudio = false;

    try {
      const fd = new FormData();
      const rotations = queue.map(function (item) { return item.rotDeg || 0; });
      queue.forEach(function (item) {
        fd.append("files", item.file, item.name);
      });
      fd.append("rotations", JSON.stringify(rotations));
      fd.append("ocr_language", optLanguage ? optLanguage.value : "he");
      fd.append("clean_looseleaf", String(optLooseleaf.checked));
      fd.append("clean_shadows", String(optShadows.checked));
      fd.append("clean_bleedthrough", String(optBleedthrough ? optBleedthrough.checked : false));
      fd.append("handwriting_preset", optPreset ? optPreset.value : "auto");
      fd.append("auto_crop_desk", String(optAutoCrop ? optAutoCrop.checked : true));
      fd.append("prefer_digital_pdf", String(optDigitalPdf ? optDigitalPdf.checked : false));
      fd.append("high_accuracy", String(optBeam.checked));
      fd.append("split_spread", String(optSpread.checked));
      fd.append("auto_orient", "true");
      fd.append("user_rules", JSON.stringify(loadUserRules()));

      const res = await fetch("/api/ocr/scan-stream", {
        method: "POST",
        body: fd,
        signal: scanAbortController.signal
      });
      if (!res.ok) {
        let msg = "Scan failed (" + res.status + ")";
        try {
          const errJson = await res.json();
          if (errJson && errJson.detail) msg = errJson.detail;
        } catch (_) {}
        throw new Error(msg);
      }

      if (!res.body) throw new Error("Streaming response unavailable in this browser.");

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = "";
      let gotDone = false;

      function handleEvent(ev) {
        if (!ev || !ev.type) return;
        if (ev.type === "progress") {
          setProgress(ev.pct, ev.stage);
          handleScanTimingProgress(ev);
        } else if (ev.type === "page_result") {
          handleScanTimingPageComplete();
          const appliedFlat = [];
          (ev.lines || []).forEach(function (ln) {
            if (Array.isArray(ln.applied)) {
              ln.applied.forEach(function (pair) {
                if (Array.isArray(pair) && pair.length >= 2) {
                  appliedFlat.push([String(pair[0]), String(pair[1])]);
                }
              });
            }
          });

          const srcMeta = (typeof ev.source_index === "number" && activeScanFiles[ev.source_index])
            ? activeScanFiles[ev.source_index]
            : null;
          const canKeepOriginal = Boolean(
            srcMeta && !srcMeta.isPdf && !ev.source_is_pdf && !ev.is_spread_split && srcMeta.file
          );
          const baseRot = typeof ev.source_rotation === "number"
            ? ev.source_rotation
            : (srcMeta ? srcMeta.rotDeg : 0);
          const totalRot = (baseRot + (ev.flipped_180 ? 180 : 0)) % 360;

          scannedPages.push({
            page_num: ev.page_num || (scannedPages.length + 1),
            title: ev.title || ("עמוד " + (scannedPages.length + 1)),
            language_mode: ev.language_mode || (optLanguage ? optLanguage.value : "he"),
            handwriting_preset: ev.handwriting_preset || (optPreset ? optPreset.value : "auto"),
            image_data_url: ev.image_data_url,
            image_width: ev.image_width,
            image_height: ev.image_height,
            lines: ev.lines || [],
            text: ev.full_text || "",
            initialText: ev.full_text || "",
            raw_text: ev.raw_text || "",
            corrections_applied: ev.corrections_applied || appliedFlat.length,
            appliedFixes: appliedFlat,
            originalBlob: canKeepOriginal ? srcMeta.file : null,
            originalRotDeg: totalRot
          });
          studioPanel.classList.remove("hidden");
          updateUploadSummaryBar();
          if (scannedPages.length === 1) {
            selectPage(0);
            if (!scrolledToStudio) {
              scrolledToStudio = true;
              studioPanel.scrollIntoView({ behavior: "smooth", block: "start" });
            }
          } else {
            renderPageTabs();
          }
          scheduleDraftAutosave();
        } else if (ev.type === "done") {
          gotDone = true;
          setProgress(100, ev.stage || "Scan complete!");
          finishScanTiming(true);
          setStatus("Scanned " + scannedPages.length + " page(s). Proofread side-by-side below.", "success");
          scheduleDraftAutosave();
        } else if (ev.type === "error") {
          throw new Error(ev.detail || "OCR scan failed");
        }
      }

      while (true) {
        const chunk = await reader.read();
        if (chunk.done) break;
        buffer += decoder.decode(chunk.value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop() || "";
        for (const line of lines) {
          const trimmed = line.trim();
          if (!trimmed) continue;
          let ev = null;
          try {
            ev = JSON.parse(trimmed);
          } catch (_) {
            continue;
          }
          handleEvent(ev);
        }
      }
      if (buffer.trim()) {
        try {
          handleEvent(JSON.parse(buffer.trim()));
        } catch (_) {}
      }
      if (!gotDone && scannedPages.length === 0) {
        throw new Error("Connection closed before scan completed.");
      }
    } catch (err) {
      finishScanTiming(false);
      progressWrap.classList.add("hidden");
      if (err && err.name === "AbortError") {
        setStatus(
          scannedPages.length > 0
            ? ("Scan cancelled. " + scannedPages.length + " scanned page(s) are ready below.")
            : "Scan cancelled.",
          ""
        );
        if (scannedPages.length === 0) setUploadCollapsed(false);
      } else {
        setStatus(err && err.message ? err.message : "Scan failed", "error");
        if (scannedPages.length === 0) setUploadCollapsed(false);
      }
    } finally {
      stopScanTimer();
      isScanning = false;
      scanAbortController = null;
      cancelScanBtn.classList.add("hidden");
      renderQueue();
      if (scannedPages.length > 0) {
        updateUploadSummaryBar();
      }
    }
  });

  // Fast server-side rule re-application helper
  async function reapplyRulesToPages(pageItems, langMode) {
    const res = await fetch("/api/ocr/reapply-rules", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        pages: pageItems,
        user_rules: loadUserRules(),
        language_mode: langMode || (optLanguage ? optLanguage.value : "he")
      })
    });
    if (!res.ok) throw new Error("Failed to re-apply rules");
    return await res.json();
  }

  // Applied Auto-Fixes Inspector Modal + 1-Click Disable & Undo
  function openAppliedFixesModal() {
    const pg = scannedPages[activePageIdx];
    if (!pg) return;
    renderAppliedFixesList();
    openModalWithFocus(appliedFixesModalBackdrop);
  }

  function renderAppliedFixesList() {
    const pg = scannedPages[activePageIdx];
    appliedFixesList.innerHTML = "";
    const fixes = (pg && Array.isArray(pg.appliedFixes)) ? pg.appliedFixes : [];
    if (!fixes.length) {
      const empty = document.createElement("p");
      empty.style.color = "var(--text-muted)";
      empty.style.textAlign = "center";
      empty.textContent = uiLang === "he"
        ? "אין תיקונים אוטומטיים פעילים בעמוד זה."
        : "No active auto-fixes on this page.";
      appliedFixesList.appendChild(empty);
      return;
    }

    const grouped = new Map();
    fixes.forEach(function (pair) {
      const raw = String(pair[0] || "");
      const corr = String(pair[1] || "");
      if (!raw || !corr) return;
      const key = raw + "\u0000" + corr;
      const prev = grouped.get(key);
      if (prev) {
        prev.count++;
      } else {
        grouped.set(key, { raw: raw, corr: corr, count: 1 });
      }
    });

    grouped.forEach(function (item) {
      const row = document.createElement("div");
      row.className = "autofix-row";

      const rawBox = document.createElement("div");
      rawBox.className = "autofix-token";
      rawBox.dir = "auto";
      rawBox.textContent = item.raw;

      const arrow = document.createElement("span");
      arrow.className = "rule-arrow";
      arrow.textContent = uiLang === "he" ? "←" : "→";

      const corrBox = document.createElement("div");
      corrBox.className = "autofix-token";
      corrBox.dir = "auto";
      corrBox.textContent = item.corr + (item.count > 1 ? (" (×" + item.count + ")") : "");

      const undoBtn = document.createElement("button");
      undoBtn.type = "button";
      undoBtn.className = "btn btn-danger-soft btn-xs";
      undoBtn.textContent = uiLang === "he" ? "השבת ובטל" : "Disable & Undo";
      undoBtn.addEventListener("click", async function () {
        undoBtn.disabled = true;
        try {
          // Persist inactive override (even disables built-in defaults via web/rules.py!)
          upsertUserRules([{ raw_text: item.raw, corrected_text: item.corr }], false);

          const hadManualEdits = isPageEdited(pg);
          if (!hadManualEdits && pg.raw_text) {
            const data = await reapplyRulesToPages(
              [{ page_index: activePageIdx, raw_text: pg.raw_text, text: pg.text }],
              pg.language_mode
            );
            const updated = data && data.pages && data.pages[0];
            if (updated) {
              pg.text = updated.text;
              pg.initialText = updated.text;
              pg.appliedFixes = Array.isArray(updated.applied) ? updated.applied : [];
              pg.corrections_applied = updated.corrections_applied || pg.appliedFixes.length;
            }
          } else {
            // Preserve user's manual edits while cleanly reverting this specific token
            const tokRe = new RegExp(
              "(?<![\\u0590-\\u05FFA-Za-z0-9'\"\\u05F3\\u05F4])" + escapeRegExp(item.corr) + "(?![\\u0590-\\u05FFA-Za-z0-9'\"\\u05F3\\u05F4])",
              "g"
            );
            pg.text = (pg.text || "").replace(tokRe, item.raw);
            pg.appliedFixes = (pg.appliedFixes || []).filter(function (p) {
              return !(p[0] === item.raw && p[1] === item.corr);
            });
            pg.corrections_applied = pg.appliedFixes.length;
          }

          editorTextarea.value = pg.text;
          renderPageTabs();
          updatePendingLearnUI();
          renderAppliedFixesList();
          scheduleDraftAutosave();
          showToast(
            uiLang === "he"
              ? ("הכלל הושבת ובוטל: '" + item.raw + " ← " + item.corr + "'.")
              : ("Disabled rule & undid '" + item.raw + " → " + item.corr + "'.")
          );
        } catch (_) {
          showToast(uiLang === "he" ? "לא ניתן לבטל את התיקון האוטומטי." : "Could not undo auto-fix.");
          undoBtn.disabled = false;
        }
      });

      row.appendChild(rawBox);
      row.appendChild(arrow);
      row.appendChild(corrBox);
      row.appendChild(undoBtn);
      appliedFixesList.appendChild(row);
    });
  }

  closeAppliedFixesModal.addEventListener("click", function () { hideModalAndRestoreFocus(appliedFixesModalBackdrop); });
  doneAppliedFixesBtn.addEventListener("click", function () { hideModalAndRestoreFocus(appliedFixesModalBackdrop); });

  // Save & Learn Mistakes Modal (Multi-page extraction + inline editing + Re-apply)
  function updateLearnSelectedSummary() {
    const cbs = Array.from(learnPairsList.querySelectorAll("input[type='checkbox']"));
    const checked = cbs.filter(function (c) { return c.checked; }).length;
    learnSelectedSummary.textContent = uiLang === "he"
      ? ("נבחרו " + checked + " מתוך " + cbs.length)
      : (checked + " of " + cbs.length + " selected");
    confirmLearnBtn.disabled = checked === 0;
  }

  learnSelectAllBtn.addEventListener("click", function () {
    learnPairsList.querySelectorAll("input[type='checkbox']").forEach(function (cb) { cb.checked = true; });
    updateLearnSelectedSummary();
  });

  learnDeselectAllBtn.addEventListener("click", function () {
    learnPairsList.querySelectorAll("input[type='checkbox']").forEach(function (cb) { cb.checked = false; });
    updateLearnSelectedSummary();
  });

  learnBtn.addEventListener("click", async function () {
    if (!scannedPages.length) return;
    const editedList = getEditedPages();
    const targetPages = editedList.length > 0
      ? editedList
      : [{ idx: activePageIdx, pg: scannedPages[activePageIdx] }];

    learnBtn.disabled = true;
    try {
      const responses = await Promise.all(
        targetPages.map(async function (entry) {
          const res = await fetch("/api/ocr/extract-rules", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              raw_text: entry.pg.initialText || "",
              corrected_text: entry.pg.text || ""
            })
          });
          if (!res.ok) throw new Error("Failed to extract rules (" + res.status + ")");
          const data = await res.json();
          return {
            pageIdx: entry.idx,
            pageNum: entry.idx + 1,
            pageTitle: entry.pg.title || ("Page " + (entry.idx + 1)),
            pairs: (data && Array.isArray(data.pairs)) ? data.pairs : []
          };
        })
      );

      const dedup = new Map();
      pendingLearnPairs = [];
      pendingLearnPageIndices = targetPages.map(function (e) { return e.idx; });

      responses.forEach(function (resp) {
        resp.pairs.forEach(function (pair) {
          const key = pair.raw_text + "\u0000" + pair.corrected_text;
          const pageLabel = (uiLang === "he" ? "עמוד " : "Page ") + resp.pageNum + (resp.pageTitle ? (" · " + resp.pageTitle) : "");
          if (dedup.has(key)) {
            const existing = dedup.get(key);
            if (existing.pages.indexOf(pageLabel) === -1) existing.pages.push(pageLabel);
          } else {
            const item = {
              raw_text: pair.raw_text,
              corrected_text: pair.corrected_text,
              context: pair.context || "",
              pages: [pageLabel]
            };
            dedup.set(key, item);
            pendingLearnPairs.push(item);
          }
        });
      });

      learnPairsList.innerHTML = "";
      if (pendingLearnPairs.length === 0) {
        learnModalDesc.textContent = uiLang === "he"
          ? "לא זוהו עדיין החלפות מילים בעמודים שערכתם. תקנו מילה שגויה בעורך תחילה, או לחצו על 'ניהול כללים' להוספת כלל ידנית."
          : "No word replacements detected yet across your edited pages. Edit any misread word in the editor first, or click 'Manage Rules' to add a rule manually.";
        learnControlsBar.classList.add("hidden");
        learnColHeaders.classList.add("hidden");
        reapplyOtherWrap.classList.add("hidden");
        confirmLearnBtn.disabled = true;
      } else {
        learnModalDesc.textContent = uiLang === "he"
          ? ("נמצאו " + pendingLearnPairs.length + " תיקונים ב-" + targetPages.length + " עמודים שנערכו. ניתן לדייק כל מילה לפני השמירה לפרופיל '" + getActiveProfileName() + "':")
          : ("Found " + pendingLearnPairs.length + " correction(s) across " + targetPages.length + " edited page(s). You can fine-tune any word before saving to profile '" + getActiveProfileName() + "':");
        learnControlsBar.classList.remove("hidden");
        learnColHeaders.classList.remove("hidden");
        reapplyOtherWrap.classList.toggle("hidden", scannedPages.length <= 1);
        reapplyOtherPagesCb.checked = true;

        pendingLearnPairs.forEach(function (pair, idx) {
          const card = document.createElement("div");
          card.className = "rule-pair-card";
          card.dataset.pairIdx = String(idx);

          const inputsRow = document.createElement("div");
          inputsRow.className = "rule-pair-inputs";

          const cb = document.createElement("input");
          cb.type = "checkbox";
          cb.checked = true;
          cb.style.width = "16px";
          cb.style.height = "16px";
          cb.addEventListener("change", updateLearnSelectedSummary);

          const rawInput = document.createElement("input");
          rawInput.type = "text";
          rawInput.className = "learn-raw-input";
          rawInput.dir = "auto";
          rawInput.value = pair.raw_text;
          rawInput.setAttribute("aria-label", uiLang === "he" ? "זיהוי OCR" : "OCR Read");

          const arrow = document.createElement("span");
          arrow.className = "rule-arrow";
          arrow.textContent = uiLang === "he" ? "←" : "→";

          const corrInput = document.createElement("input");
          corrInput.type = "text";
          corrInput.className = "learn-corr-input";
          corrInput.dir = "auto";
          corrInput.value = pair.corrected_text;
          corrInput.setAttribute("aria-label", uiLang === "he" ? "התיקון שלך" : "Your Fix");

          inputsRow.appendChild(cb);
          inputsRow.appendChild(rawInput);
          inputsRow.appendChild(arrow);
          inputsRow.appendChild(corrInput);
          card.appendChild(inputsRow);

          const metaRow = document.createElement("div");
          metaRow.className = "rule-pair-meta";
          pair.pages.forEach(function (pLbl) {
            const badge = document.createElement("span");
            badge.className = "page-badge-sm";
            badge.textContent = pLbl;
            metaRow.appendChild(badge);
          });
          if (pair.context) {
            const ctx = document.createElement("span");
            ctx.className = "context-snippet";
            ctx.dir = "auto";
            ctx.textContent = "“" + pair.context + "”";
            ctx.title = pair.context;
            metaRow.appendChild(ctx);
          }
          card.appendChild(metaRow);
          learnPairsList.appendChild(card);
        });
        updateLearnSelectedSummary();
      }
      openModalWithFocus(learnModalBackdrop);
    } catch (_) {
      showToast(uiLang === "he" ? "חילוץ הכללים מהעריכות נכשל." : "Failed to extract rules from edits.");
    } finally {
      learnBtn.disabled = false;
    }
  });

  function closeLearn() { hideModalAndRestoreFocus(learnModalBackdrop); }
  closeLearnModal.addEventListener("click", closeLearn);
  cancelLearnBtn.addEventListener("click", closeLearn);
  learnManageBtn.addEventListener("click", function () {
    closeLearn();
    openRulesModal();
  });

  confirmLearnBtn.addEventListener("click", async function () {
    const checked = [];
    learnPairsList.querySelectorAll(".rule-pair-card").forEach(function (card) {
      const cb = card.querySelector("input[type='checkbox']");
      if (!cb || !cb.checked) return;
      const rawVal = (card.querySelector(".learn-raw-input").value || "").trim();
      const corrVal = (card.querySelector(".learn-corr-input").value || "").trim();
      if (rawVal && corrVal && rawVal !== corrVal) {
        checked.push({ raw_text: rawVal, corrected_text: corrVal });
      }
    });

    if (checked.length === 0) {
      closeLearn();
      return;
    }

    confirmLearnBtn.disabled = true;
    try {
      const count = upsertUserRules(checked, true);
      // Mark edited pages that contributed to this learning pass as saved
      pendingLearnPageIndices.forEach(function (pIdx) {
        if (scannedPages[pIdx]) {
          scannedPages[pIdx].initialText = scannedPages[pIdx].text;
        }
      });

      let updatedOtherCount = 0;
      if (reapplyOtherPagesCb.checked && scannedPages.length > 1) {
        const editedSet = new Set(pendingLearnPageIndices);
        const otherPagesPayload = [];
        scannedPages.forEach(function (pg, idx) {
          if (!editedSet.has(idx)) {
            otherPagesPayload.push({
              page_index: idx,
              raw_text: isPageEdited(pg) ? "" : (pg.raw_text || pg.text || ""),
              text: pg.text || ""
            });
          }
        });

        if (otherPagesPayload.length > 0) {
          const byLang = new Map();
          otherPagesPayload.forEach(function (item) {
            const pg = scannedPages[item.page_index];
            const lg = (pg && pg.language_mode) || (optLanguage ? optLanguage.value : "he");
            if (!byLang.has(lg)) byLang.set(lg, []);
            byLang.get(lg).push(item);
          });
          for (const [lg, batch] of byLang.entries()) {
            const data = await reapplyRulesToPages(batch, lg);
            (data.pages || []).forEach(function (resPg) {
              const pg = scannedPages[resPg.page_index];
              if (!pg) return;
              const wasEdited = isPageEdited(pg);
              if (resPg.changed) {
                pg.text = resPg.text;
                if (!wasEdited) pg.initialText = resPg.text;
                updatedOtherCount++;
              }
              if (Array.isArray(resPg.applied)) {
                pg.appliedFixes = resPg.applied;
                pg.corrections_applied = resPg.corrections_applied || resPg.applied.length;
              }
            });
          }
          if (scannedPages[activePageIdx]) {
            editorTextarea.value = scannedPages[activePageIdx].text || "";
          }
        }
      }

      renderPageTabs();
      updatePendingLearnUI();
      if (getEditedPages().length === 0) {
        hasUnsavedEditsSinceExport = false;
      }
      scheduleDraftAutosave();
      closeLearn();
      showToast(
        uiLang === "he"
          ? (
              updatedOtherCount > 0
                ? ("נלמדו " + count + " כללים ועודכנו " + updatedOtherCount + " עמודים נוספים!")
                : ("נלמדו " + count + " כללים בפרופיל '" + getActiveProfileName() + "'!")
            )
          : (
              updatedOtherCount > 0
                ? ("Learned " + count + " rule(s) & updated " + updatedOtherCount + " other page(s)!")
                : ("Learned " + count + " rule(s) in profile '" + getActiveProfileName() + "'!")
            )
      );
    } catch (_) {
      showToast("Saved rules, but could not re-apply to other pages.");
      closeLearn();
    } finally {
      confirmLearnBtn.disabled = false;
    }
  });

  // Manage Rules & Scribe Profiles Modal
  function renderProfileSelector() {
    const store = loadProfilesStore();
    const active = getActiveProfileName();
    profileSelect.innerHTML = "";
    Object.keys(store).forEach(function (name) {
      const opt = document.createElement("option");
      opt.value = name;
      const count = Array.isArray(store[name]) ? store[name].length : 0;
      const displayName = name === DEFAULT_PROFILE ? (I18N[uiLang].default_profile_label || name) : name;
      opt.textContent = displayName + " (" + count + ")";
      if (name === active) opt.selected = true;
      profileSelect.appendChild(opt);
    });
    deleteProfileBtn.disabled = (active === DEFAULT_PROFILE);
  }

  profileSelect.addEventListener("change", function () {
    setActiveProfileName(profileSelect.value);
    renderProfileSelector();
    renderRulesTable();
    showToast("Switched to profile '" + profileSelect.value + "'.");
  });

  newProfileBtn.addEventListener("click", function () {
    const rawName = window.prompt("Enter a name for the new scribe/writer profile (e.g. 'Rabbi Cohen', 'Bava Kama'):");
    const name = (rawName || "").trim().slice(0, 48);
    if (!name) return;
    if (!isSafeProfileName(name)) {
      showToast("Please choose a different profile name.");
      return;
    }
    const store = loadProfilesStore();
    if (Object.prototype.hasOwnProperty.call(store, name)) {
      setActiveProfileName(name);
      renderProfileSelector();
      renderRulesTable();
      showToast("Switched to existing profile '" + name + "'.");
      return;
    }
    store[name] = [];
    saveProfilesStore(store);
    setActiveProfileName(name);
    renderProfileSelector();
    renderRulesTable();
    showToast("Created profile '" + name + "'.");
  });

  deleteProfileBtn.addEventListener("click", function () {
    const active = getActiveProfileName();
    if (active === DEFAULT_PROFILE) return;
    if (!window.confirm("Delete scribe profile '" + active + "' and all its rules?")) return;
    const store = loadProfilesStore();
    delete store[active];
    saveProfilesStore(store);
    setActiveProfileName(DEFAULT_PROFILE);
    renderProfileSelector();
    renderRulesTable();
    showToast("Deleted profile '" + active + "'.");
  });

  function renderRulesTable() {
    const filter = (rulesSearchInput.value || "").trim().toLowerCase();
    const rules = loadUserRules();
    rulesTableBody.innerHTML = "";
    const filtered = rules.filter(function (r) {
      if (!filter) return true;
      return (r.raw_text || "").toLowerCase().includes(filter) ||
             (r.corrected_text || "").toLowerCase().includes(filter);
    });

    if (filtered.length === 0) {
      const tr = document.createElement("tr");
      const td = document.createElement("td");
      td.colSpan = 4;
      td.style.textAlign = "center";
      td.style.color = "var(--text-muted)";
      td.style.padding = "18px";
      td.textContent = rules.length === 0
        ? (I18N[uiLang].rules_empty || "No personal rules saved in this profile yet. Built-in Yeshiva abbreviations are already active automatically.")
        : (I18N[uiLang].rules_no_match || "No matching rules found.");
      tr.appendChild(td);
      rulesTableBody.appendChild(tr);
      return;
    }

    filtered.forEach(function (rule) {
      const origIdx = rules.indexOf(rule);
      const tr = document.createElement("tr");

      const tdRaw = document.createElement("td");
      tdRaw.className = "he";
      tdRaw.textContent = rule.raw_text;

      const tdCorr = document.createElement("td");
      tdCorr.className = "he";
      tdCorr.textContent = rule.corrected_text;
      if (rule.is_active === false) {
        const tag = document.createElement("span");
        tag.className = "disabled-tag";
        tag.textContent = I18N[uiLang].rule_disabled_tag || "Disabled";
        tdCorr.appendChild(tag);
      }

      const tdActive = document.createElement("td");
      const cb = document.createElement("input");
      cb.type = "checkbox";
      cb.checked = rule.is_active !== false;
      cb.addEventListener("change", function () {
        const all = loadUserRules();
        if (all[origIdx]) {
          all[origIdx].is_active = cb.checked;
          saveUserRules(all);
          renderProfileSelector();
          renderRulesTable();
        }
      });
      tdActive.appendChild(cb);

      const tdAct = document.createElement("td");
      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-danger-soft btn-xs";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", function () {
        const all = loadUserRules();
        all.splice(origIdx, 1);
        saveUserRules(all);
        renderProfileSelector();
        renderRulesTable();
      });
      tdAct.appendChild(delBtn);

      tr.appendChild(tdRaw);
      tr.appendChild(tdCorr);
      tr.appendChild(tdActive);
      tr.appendChild(tdAct);
      rulesTableBody.appendChild(tr);
    });
  }

  function openRulesModal() {
    renderProfileSelector();
    renderRulesTable();
    openModalWithFocus(rulesModalBackdrop);
  }
  function closeRules() { hideModalAndRestoreFocus(rulesModalBackdrop); }

  openRulesBtn.addEventListener("click", openRulesModal);
  closeRulesModal.addEventListener("click", closeRules);
  doneRulesBtn.addEventListener("click", closeRules);
  rulesSearchInput.addEventListener("input", renderRulesTable);

  addManualRuleBtn.addEventListener("click", function () {
    const raw = (newRuleRaw.value || "").trim();
    const corr = (newRuleCorr.value || "").trim();
    if (!raw || !corr || raw === corr) {
      showToast("Enter both the misread word and its different correction.");
      return;
    }
    upsertUserRules([{ raw_text: raw, corrected_text: corr }], true);
    newRuleRaw.value = "";
    newRuleCorr.value = "";
    renderProfileSelector();
    renderRulesTable();
    showToast("Rule added.");
  });

  exportRulesBtn.addEventListener("click", function () {
    const rules = loadUserRules();
    const profSlug = getActiveProfileName().replace(/[^A-Za-z0-9_-]+/g, "_") || "Default";
    const blob = new Blob([JSON.stringify(rules, null, 2)], { type: "application/json;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "OhrHaKsav_Rules_" + profSlug + ".json";
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  });

  importRulesBtn.addEventListener("click", function () { importRulesInput.click(); });
  importRulesInput.addEventListener("change", async function () {
    const f = importRulesInput.files && importRulesInput.files[0];
    importRulesInput.value = "";
    if (!f) return;
    try {
      const text = await f.text();
      const parsed = JSON.parse(text);
      if (!Array.isArray(parsed)) throw new Error("Invalid JSON array");
      const count = upsertUserRules(parsed);
      renderProfileSelector();
      renderRulesTable();
      showToast("Imported " + count + " rule(s) into '" + getActiveProfileName() + "'.");
    } catch (_) {
      showToast("Could not import JSON rules file.");
    }
  });

  clearAllRulesBtn.addEventListener("click", function () {
    if (!loadUserRules().length) return;
    if (!window.confirm("Remove all saved rules in profile '" + getActiveProfileName() + "'?")) return;
    saveUserRules([]);
    renderProfileSelector();
    renderRulesTable();
  });

  // Export to Word Modal
  openExportBtn.addEventListener("click", function () {
    if (!scannedPages.length) return;
    openModalWithFocus(exportModalBackdrop);
  });
  function closeExport() { hideModalAndRestoreFocus(exportModalBackdrop); }
  closeExportModal.addEventListener("click", closeExport);
  cancelExportBtn.addEventListener("click", closeExport);

  function buildExportPayload() {
    const chosenDir = (expDirection && expDirection.value) || "auto";
    const allTextSample = scannedPages.map(function (pg) { return pg.text || ""; }).join("\n");
    const isLtrExport = chosenDir === "ltr" || (chosenDir === "auto" && detectDominantIsLtr(allTextSample));
    const defaultPagePrefix = isLtrExport ? "Page " : "עמוד ";
    return {
      pages: scannedPages.map(function (pg, idx) {
        return {
          page_num: idx + 1,
          title: pg.title || (defaultPagePrefix + (idx + 1)),
          text: pg.text || "",
          date: ""
        };
      }),
      document_title: expDocTitle.value || (isLtrExport ? "Handwritten Notes" : "שיעורי תורה וחידושים"),
      document_subtitle: expDocSubtitle.value || "",
      author_name: expAuthor.value || "",
      font_name: expFont.value || "David",
      english_font_name: (expEnglishFont && expEnglishFont.value) || null,
      layout_mode: expLayout.value || "standard",
      include_page_headers: Boolean(expIncludeHeaders.checked),
      base_direction: chosenDir,
      smart_structure: Boolean(expSmartStructure && expSmartStructure.checked)
    };
  }

  async function downloadAlternateExport(endpoint, fallbackName, btnEl) {
    if (!scannedPages.length) {
      showToast(uiLang === "he" ? "אין עמודים לייצוא." : "No pages to export.");
      return;
    }
    if (btnEl) btnEl.disabled = true;
    try {
      const res = await fetch(endpoint, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(buildExportPayload())
      });
      if (!res.ok) throw new Error("Export failed (" + res.status + ")");
      const filename = extractFilenameFromDisposition(res.headers.get("Content-Disposition") || "", fallbackName);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      showToast((uiLang === "he" ? "הקובץ הורד: " : "Downloaded ") + filename);
    } catch (e) {
      showToast(e && e.message ? e.message : "Export failed.");
    } finally {
      if (btnEl) btnEl.disabled = false;
    }
  }

  if (exportMdBtn) {
    exportMdBtn.addEventListener("click", function () {
      downloadAlternateExport("/api/ocr/export-markdown", "OhrHaKsav_Notes.md", exportMdBtn);
    });
  }
  if (exportHtmlBtn) {
    exportHtmlBtn.addEventListener("click", function () {
      downloadAlternateExport("/api/ocr/export-html", "OhrHaKsav_Notes.html", exportHtmlBtn);
    });
  }
  if (exportPdfBtn) {
    exportPdfBtn.addEventListener("click", function () {
      downloadAlternateExport("/api/ocr/export-pdf", "OhrHaKsav_Notes.pdf", exportPdfBtn);
    });
  }

  confirmExportBtn.addEventListener("click", async function () {
    if (!scannedPages.length) return;
    confirmExportBtn.disabled = true;
    confirmExportBtn.innerHTML = uiLang === "he"
      ? 'מייצר <bdi dir="ltr">.docx</bdi>...'
      : 'Generating <bdi dir="ltr">.docx</bdi>...';
    try {
      const payload = buildExportPayload();
      const res = await fetch("/api/ocr/export-docx", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload)
      });
      if (!res.ok) {
        let msg = "Export failed (" + res.status + ")";
        try {
          const errJson = await res.json();
          if (errJson && errJson.detail) msg = errJson.detail;
        } catch (_) {}
        throw new Error(msg);
      }
      const disposition = res.headers.get("Content-Disposition") || "";
      const filename = extractFilenameFromDisposition(disposition, "OhrHaKsav_Notes.docx");
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
      hasUnsavedEditsSinceExport = false;
      closeExport();
      showToast((uiLang === "he" ? "הקובץ הורד: " : "Downloaded ") + filename);
    } catch (e) {
      showToast(e && e.message ? e.message : (uiLang === "he" ? "ייצוא מסמך Word נכשל." : "Failed to export Word document."));
    } finally {
      confirmExportBtn.disabled = false;
      confirmExportBtn.innerHTML = I18N[uiLang].download_docx_btn;
    }
  });

  updateRulesBadge();
  checkForSavedDraft();
})();
