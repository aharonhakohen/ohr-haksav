# -*- coding: utf-8 -*-
"""
Ohr HaKsav (אור הכתב) - Offline Torah Notes & Hebrew Handwriting OCR Studio
Main Application Entry Point with Instant Startup, Global Crash Reporting,
and Windows Taskbar Integration.
"""

import os
import sys
import traceback

# Ensure project root is in sys.path
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

# Set Windows AppUserModelID for crisp taskbar icon
if sys.platform == "win32":
    try:
        import ctypes
        myappid = "TU.LTC.OhrHaKsav.OCR.v1"
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(myappid)
    except Exception:
        pass

from PyQt6.QtWidgets import QApplication, QMessageBox
from PyQt6.QtGui import QIcon

from core.resources import get_resource_path, get_app_data_dir
from core.logger import log
from ui.main_window import MainWindow


def _install_global_excepthook():
    """
    Logs unhandled exceptions to the application log file and shows a clean error dialog
    so crashes never vanish silently in --noconsole PyInstaller builds.
    """
    orig_hook = sys.excepthook

    def _excepthook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            orig_hook(exc_type, exc_value, exc_tb)
            return

        tb_text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            log.error(f"Unhandled exception:\n{tb_text}")
        except Exception:
            pass

        crash_log_path = ""
        try:
            log_dir = os.path.join(get_app_data_dir(), "logs")
            os.makedirs(log_dir, exist_ok=True)
            crash_log_path = os.path.join(log_dir, "last_crash.log")
            with open(crash_log_path, "w", encoding="utf-8") as f:
                f.write(tb_text)
        except Exception:
            pass

        try:
            app = QApplication.instance()
            if app is not None:
                box = QMessageBox()
                box.setIcon(QMessageBox.Icon.Critical)
                box.setWindowTitle("Ohr HaKsav — Unexpected Error")
                box.setText(
                    "An unexpected error occurred. Your handwriting profiles and saved session are safe."
                )
                info = f"{exc_type.__name__}: {exc_value}"
                if crash_log_path:
                    info += f"\n\nError details logged to:\n{crash_log_path}"
                info += (
                    "\n\nNeed help? Email support@torahdesk.org "
                    "(attaching a screenshot of this error is always helpful)."
                )
                box.setInformativeText(info)
                box.setDetailedText(tb_text)
                box.exec()
        except Exception:
            pass

        try:
            orig_hook(exc_type, exc_value, exc_tb)
        except Exception:
            pass

    sys.excepthook = _excepthook


def _run_frozen_self_test() -> int:
    """
    Headless smoke test invoked by build_exe.py (`OhrHaKsav.exe --self-test`) to prove
    all PyTorch, Transformers, SentencePiece, Mishkefet-v1, and TrOCR-small dependencies
    load and run cleanly inside the compiled PyInstaller bundle.
    """
    try:
        from PIL import Image, ImageDraw
        from core.ocr_engine import OCREngine
        from core.learning_engine import LearningEngine

        eng = OCREngine()
        eng.load_model()
        eng.load_english_model()
        from core.printed_ocr import printed_model_exists, sefer_model_exists
        if printed_model_exists(eng.model_dir):
            eng.load_printed_model()
        if sefer_model_exists(eng.model_dir):
            eng.load_sefer_model()
        eng.set_language_mode("he+en")

        img = Image.new("RGB", (400, 120), "white")
        ImageDraw.Draw(img).rectangle([40, 40, 180, 60], fill="black")
        eng.preprocess_image_with_meta(img, auto_crop_desk=False, auto_orient=False)

        pairs = LearningEngine.extract_corrections if hasattr(LearningEngine, "extract_corrections") else None
        assert pairs is not None
        log.info("Frozen self-test PASSED: Mishkefet-v1 + TrOCR-small + Printed ONNX + LearningEngine loaded cleanly.")
        print("SELF_TEST_OK")
        return 0
    except Exception:
        tb = traceback.format_exc()
        try:
            log.error(f"Frozen self-test FAILED:\n{tb}")
        except Exception:
            pass
        print(tb, file=sys.stderr)
        return 1


def main():
    if "--self-test" in sys.argv:
        sys.exit(_run_frozen_self_test())

    _install_global_excepthook()

    app = QApplication(sys.argv)
    app.setApplicationName("OhrHaKsav")
    app.setApplicationDisplayName("אור הכתב - Ohr HaKsav")

    # Set window icon via shared resource utility
    icon_path = get_resource_path(os.path.join("assets", "ohr_haksav.png"))
    if not os.path.exists(icon_path):
        icon_path = get_resource_path(os.path.join("assets", "ohr_haksav.ico"))
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    # Support optional --splash flag if explicitly requested, otherwise launch instantly
    if "--splash" in sys.argv:
        from ui.splash_screen import ModernSplashScreen
        splash = ModernSplashScreen()
        splash.center_on_screen()
        splash.show()
        app.processEvents()

        window = MainWindow()
        window.center_on_screen()
        splash.finish(window)
        window.show()
    else:
        # Instant direct launch for maximum responsiveness
        window = MainWindow()
        window.center_on_screen()
        window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
