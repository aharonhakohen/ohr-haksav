# -*- coding: utf-8 -*-
"""
Helper script to download Ohr HaKsav offline neural OCR model weights:
  - Mishkefet-v1 (Hebrew handwriting) -> model_assets/mishkefet-v1.pt
  - TrOCR-small-handwritten (Fast English handwritten & printed) -> model_assets/trocr-small-handwritten/
  - TrOCR-base-handwritten (Optional Enhanced English accuracy) -> model_assets/trocr-base-handwritten/
"""

import argparse
import os
import shutil
import sys
import urllib.request

MODEL_URL = "https://github.com/aharonhakohen/ohr-haksav/releases/download/v1.0.0/mishkefet-v1.pt"
ENGLISH_MODEL_ID = "microsoft/trocr-small-handwritten"
ENGLISH_BASE_MODEL_ID = "microsoft/trocr-base-handwritten"
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET_PATH = os.path.join(BASE_DIR, "model_assets", "mishkefet-v1.pt")
ENGLISH_TARGET_DIR = os.path.join(BASE_DIR, "model_assets", "trocr-small-handwritten")
ENGLISH_BASE_TARGET_DIR = os.path.join(BASE_DIR, "model_assets", "trocr-base-handwritten")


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
    args = parser.parse_args()

    ok = True
    if not args.english_only and not args.english_base_only:
        ok = ensure_model() and ok
    if args.english or args.english_only:
        ok = ensure_english_model() and ok
    if args.english_base or args.english_base_only:
        ok = ensure_english_base_model() and ok
    sys.exit(0 if ok else 1)
