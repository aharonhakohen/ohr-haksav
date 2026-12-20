# -*- coding: utf-8 -*-
"""
Helper script to download Ohr HaKsav offline neural OCR model weights:
  - Mishkefet-v1 (Hebrew handwriting) -> model_assets/mishkefet-v1.pt
  - TrOCR-small-handwritten (Fast English handwritten & printed) -> model_assets/trocr-small-handwritten/
  - TrOCR-base-handwritten (Optional Enhanced English accuracy) -> model_assets/trocr-base-handwritten/
  - HeOCR heocr-reader-modern (Typed / printed Hebrew & English, Apache-2.0) -> model_assets/heocr-reader-modern/
  - HeOCR heocr-reader-print v1.1 (Rashi, older sefarim & niqqud, Apache-2.0) -> model_assets/heocr-reader-print/
"""

import argparse
import hashlib
import os
import shutil
import sys
import urllib.request

MODEL_URL = "https://github.com/aharonhakohen/ohr-haksav/releases/download/v1.0.0/mishkefet-v1.pt"
ENGLISH_MODEL_ID = "microsoft/trocr-small-handwritten"
ENGLISH_BASE_MODEL_ID = "microsoft/trocr-base-handwritten"
PRINTED_MODEL_BASE_URL = "https://huggingface.co/HeOCR/heocr-reader-modern/resolve/main"
PRINTED_MODEL_FILENAME = "heocr_lines_modern.onnx"
PRINTED_MODEL_SHA256 = "e541e4b3c271e75876200eba6d406a6c955f9ed9206d99d72632ad549f9ebd18"
PRINTED_EXTRA_FILES = ("LICENSE", "NOTICE", "CREDITS.heocr_lines_modern.txt")
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET_PATH = os.path.join(BASE_DIR, "model_assets", "mishkefet-v1.pt")
ENGLISH_TARGET_DIR = os.path.join(BASE_DIR, "model_assets", "trocr-small-handwritten")
ENGLISH_BASE_TARGET_DIR = os.path.join(BASE_DIR, "model_assets", "trocr-base-handwritten")
PRINTED_TARGET_DIR = os.path.join(BASE_DIR, "model_assets", "heocr-reader-modern")
SEFER_MODEL_BASE_URL = "https://huggingface.co/HeOCR/heocr-reader-print/resolve/main"
SEFER_MODEL_FILENAME = "heocr-reader-print-v1.1.onnx"
SEFER_MODEL_SHA256 = "5575f751902fc9095c83d5ea8aaff2692ae770585e180a789f901690e8b9796d"
SEFER_EXTRA_FILES = ("LICENSE", "NOTICE", "CREDITS.heocr_lines_print.txt")
SEFER_TARGET_DIR = os.path.join(BASE_DIR, "model_assets", "heocr-reader-print")


def reporthook(count, block_size, total_size):
    downloaded_mb = count * block_size / (1024 * 1024)
    if total_size and total_size > 0:
        percent = min(100, int(count * block_size * 100 / total_size))
        sys.stdout.write(
            f"\rDownloading Mishkefet-v1 model: {percent}% ({downloaded_mb:.1f} MB / {total_size / (1024 * 1024):.1f} MB)"
        )
    else:
        sys.stdout.write(f"\rDownloading Mishkefet-v1 model: {downloaded_mb:.1f} MB")
    sys.stdout.flush()


def ensure_model():
    if os.path.exists(TARGET_PATH) and os.path.getsize(TARGET_PATH) > 100 * 1024 * 1024:
        print(f"Mishkefet-v1 weights already present ({os.path.getsize(TARGET_PATH)/(1024*1024):.1f} MB) at {TARGET_PATH}")
        return True

    print("Downloading Mishkefet-v1 neural OCR weights from GitHub Releases...")
    print(f"Target: {TARGET_PATH}")
    os.makedirs(os.path.dirname(TARGET_PATH), exist_ok=True)
    tmp_path = TARGET_PATH + ".tmp"
    try:
        urllib.request.urlretrieve(MODEL_URL, tmp_path, reporthook)
        os.replace(tmp_path, TARGET_PATH)
        print("\nDownload completed successfully!")
        return True
    except Exception as e:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        print(f"\nFailed to download weights automatically: {e}")
        print(f"Please manually download mishkefet-v1.pt from {MODEL_URL} and place it in {os.path.dirname(TARGET_PATH)}")
        return False


def ensure_english_model():
    cfg_path = os.path.join(ENGLISH_TARGET_DIR, "config.json")
    sp_path = os.path.join(ENGLISH_TARGET_DIR, "sentencepiece.bpe.model")
    weights_path = os.path.join(ENGLISH_TARGET_DIR, "model.safetensors")
    if os.path.isfile(cfg_path) and os.path.isfile(sp_path) and os.path.isfile(weights_path):
        print(f"Offline English TrOCR weights already present at {ENGLISH_TARGET_DIR}")
        return True

    print(f"Downloading offline English OCR model ({ENGLISH_MODEL_ID})...")
    print(f"Target: {ENGLISH_TARGET_DIR}")
    os.makedirs(ENGLISH_TARGET_DIR, exist_ok=True)
    try:
        from huggingface_hub import hf_hub_download
        from transformers import VisionEncoderDecoderModel

        sp_dl = hf_hub_download(ENGLISH_MODEL_ID, "sentencepiece.bpe.model")
        shutil.copy2(sp_dl, sp_path)
        model = VisionEncoderDecoderModel.from_pretrained(ENGLISH_MODEL_ID)
        model.save_pretrained(ENGLISH_TARGET_DIR)
        print("Offline English TrOCR model saved successfully!")
        return True
    except Exception as e:
        print(f"Failed to download English TrOCR model: {e}")
        return False


def ensure_english_base_model():
    cfg_path = os.path.join(ENGLISH_BASE_TARGET_DIR, "config.json")
    tok_ready = os.path.isfile(os.path.join(ENGLISH_BASE_TARGET_DIR, "tokenizer.json")) or (
        os.path.isfile(os.path.join(ENGLISH_BASE_TARGET_DIR, "vocab.json"))
        and os.path.isfile(os.path.join(ENGLISH_BASE_TARGET_DIR, "merges.txt"))
    )
    weights_ready = os.path.isfile(os.path.join(ENGLISH_BASE_TARGET_DIR, "model.safetensors")) or os.path.isfile(
        os.path.join(ENGLISH_BASE_TARGET_DIR, "pytorch_model.bin")
    )
    if os.path.isfile(cfg_path) and tok_ready and weights_ready:
        print(f"Enhanced offline English TrOCR-base weights already present at {ENGLISH_BASE_TARGET_DIR}")
        return True

    print(f"Downloading Enhanced offline English OCR model ({ENGLISH_BASE_MODEL_ID}, ~334M params)...")
    print(f"Target: {ENGLISH_BASE_TARGET_DIR}")
    os.makedirs(ENGLISH_BASE_TARGET_DIR, exist_ok=True)
    try:
        from transformers import AutoTokenizer, VisionEncoderDecoderModel

        tokenizer = AutoTokenizer.from_pretrained(ENGLISH_BASE_MODEL_ID)
        tokenizer.save_pretrained(ENGLISH_BASE_TARGET_DIR)
        model = VisionEncoderDecoderModel.from_pretrained(ENGLISH_BASE_MODEL_ID)
        model.save_pretrained(ENGLISH_BASE_TARGET_DIR)
        print("Enhanced offline English TrOCR-base model saved successfully!")
        return True
    except Exception as e:
        print(f"Failed to download Enhanced English TrOCR-base model: {e}")
        return False


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1024 * 256)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest().lower()


def ensure_printed_model():
    model_path = os.path.join(PRINTED_TARGET_DIR, PRINTED_MODEL_FILENAME)
    if os.path.isfile(model_path) and os.path.getsize(model_path) > 10 * 1024 * 1024:
        if _sha256_file(model_path) == PRINTED_MODEL_SHA256:
            print(f"Offline printed Hebrew/English OCR model already present at {model_path}")
            return True

    print(f"Downloading offline printed Hebrew/English OCR model ({PRINTED_MODEL_FILENAME}, ~16.9 MB, Apache-2.0)...")
    print(f"Target: {PRINTED_TARGET_DIR}")
    os.makedirs(PRINTED_TARGET_DIR, exist_ok=True)
    tmp_path = model_path + ".tmp"
    try:
        urllib.request.urlretrieve(f"{PRINTED_MODEL_BASE_URL}/{PRINTED_MODEL_FILENAME}", tmp_path)
        actual_sha = _sha256_file(tmp_path)
        if actual_sha != PRINTED_MODEL_SHA256:
            raise ValueError(
                f"SHA-256 mismatch for {PRINTED_MODEL_FILENAME}: expected {PRINTED_MODEL_SHA256}, got {actual_sha}"
            )
        os.replace(tmp_path, model_path)
        for extra in PRINTED_EXTRA_FILES:
            extra_dest = os.path.join(PRINTED_TARGET_DIR, extra)
            if not os.path.isfile(extra_dest):
                extra_tmp = extra_dest + ".tmp"
                try:
                    urllib.request.urlretrieve(f"{PRINTED_MODEL_BASE_URL}/{extra}", extra_tmp)
                    os.replace(extra_tmp, extra_dest)
                except Exception as exc:
                    print(f"Notice: could not download {extra}: {exc}")
                    if os.path.exists(extra_tmp):
                        os.remove(extra_tmp)
        print("Offline printed Hebrew/English OCR model saved & verified successfully!")
        return True
    except Exception as e:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        print(f"Failed to download printed OCR model: {e}")
        return False


def ensure_sefer_model():
    model_path = os.path.join(SEFER_TARGET_DIR, SEFER_MODEL_FILENAME)
    if os.path.isfile(model_path) and os.path.getsize(model_path) > 10 * 1024 * 1024:
        if _sha256_file(model_path) == SEFER_MODEL_SHA256:
            print(f"Offline Sefer / Rashi / Niqqud OCR model already present at {model_path}")
            return True

    print(f"Downloading offline Sefer / Rashi / Niqqud OCR model ({SEFER_MODEL_FILENAME}, ~16.6 MB, Apache-2.0)...")
    print(f"Target: {SEFER_TARGET_DIR}")
    os.makedirs(SEFER_TARGET_DIR, exist_ok=True)
    tmp_path = model_path + ".tmp"
    try:
        urllib.request.urlretrieve(f"{SEFER_MODEL_BASE_URL}/{SEFER_MODEL_FILENAME}", tmp_path)
        actual_sha = _sha256_file(tmp_path)
        if actual_sha != SEFER_MODEL_SHA256:
            raise ValueError(
                f"SHA-256 mismatch for {SEFER_MODEL_FILENAME}: expected {SEFER_MODEL_SHA256}, got {actual_sha}"
            )
        os.replace(tmp_path, model_path)
        for extra in SEFER_EXTRA_FILES:
            extra_dest = os.path.join(SEFER_TARGET_DIR, extra)
            if not os.path.isfile(extra_dest):
                extra_tmp = extra_dest + ".tmp"
                try:
                    urllib.request.urlretrieve(f"{SEFER_MODEL_BASE_URL}/{extra}", extra_tmp)
                    os.replace(extra_tmp, extra_dest)
                except Exception as exc:
                    print(f"Notice: could not download {extra}: {exc}")
                    if os.path.exists(extra_tmp):
                        os.remove(extra_tmp)
        print("Offline Sefer / Rashi / Niqqud OCR model saved & verified successfully!")
        return True
    except Exception as e:
        try:
            if os.path.exists(tmp_path):
                os.remove(tmp_path)
        except OSError:
            pass
        print(f"Failed to download sefer/Rashi/niqqud OCR model: {e}")
        return False


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download Ohr HaKsav offline OCR models.")
    parser.add_argument("--english", action="store_true", help="Also download the fast English TrOCR-small model.")
    parser.add_argument("--english-only", action="store_true", help="Download only the fast English TrOCR-small model.")
    parser.add_argument(
        "--english-base",
        action="store_true",
        help="Also download the Enhanced English TrOCR-base-handwritten model (~334M params, higher accuracy on messy/all-caps handwriting).",
    )
    parser.add_argument(
        "--english-base-only",
        action="store_true",
        help="Download only the Enhanced English TrOCR-base-handwritten model.",
    )
    parser.add_argument(
        "--printed",
        action="store_true",
        help="Also download the typed/printed Hebrew & English HeOCR modern ONNX model (~16.9 MB, Apache-2.0).",
    )
    parser.add_argument(
        "--printed-only",
        action="store_true",
        help="Download only the typed/printed Hebrew & English HeOCR modern ONNX model.",
    )
    parser.add_argument(
        "--sefer",
        action="store_true",
        help="Also download the Sefer / Rashi / Niqqud HeOCR print v1.1 ONNX model (~16.6 MB, Apache-2.0).",
    )
    parser.add_argument(
        "--sefer-only",
        action="store_true",
        help="Download only the Sefer / Rashi / Niqqud HeOCR print v1.1 ONNX model.",
    )
    args = parser.parse_args()

    ok = True
    if not args.english_only and not args.english_base_only and not args.printed_only and not args.sefer_only:
        ok = ensure_model() and ok
    if args.english or args.english_only:
        ok = ensure_english_model() and ok
    if args.english_base or args.english_base_only:
        ok = ensure_english_base_model() and ok
    if args.printed or args.printed_only:
        ok = ensure_printed_model() and ok
    if args.sefer or args.sefer_only:
        ok = ensure_sefer_model() and ok
    sys.exit(0 if ok else 1)
