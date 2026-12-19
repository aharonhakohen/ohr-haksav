(function () {
  try {
    var sp = new URLSearchParams(window.location.search);
    var qTheme = sp.get("theme");
    if (qTheme === "dark" || qTheme === "light") {
      localStorage.setItem("ohr_haksav_theme", qTheme);
    }
    var qLang = sp.get("lang");
    if (qLang === "he" || qLang === "en") {
      localStorage.setItem("ohr_haksav_ui_lang", qLang);
    }
    var t = qTheme || localStorage.getItem("ohr_haksav_theme");
    if (t === "dark" || (!t && window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches)) {
      document.documentElement.dataset.theme = "dark";
    }
  } catch (_) {}
})();
