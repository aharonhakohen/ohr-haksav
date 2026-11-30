# -*- coding: utf-8 -*-
"""
Helper script to download Ohr HaKsav offline neural OCR model weights:
  - Mishkefet-v1 (Hebrew handwriting) -> model_assets/mishkefet-v1.pt
  - TrOCR-small-handwritten (English handwritten & printed) -> model_assets/trocr-small-handwritten/
"""

import argparse
import os
import shutil
import sys
import urllib.request

MODEL_URL = "https://github.com/aharonhakohen/TorahNotesOCR/releases/download/v1.0.0/mishkefet-v1.pt"
ENGLISH_MODEL_ID = "microsoft/trocr-small-handwritten"
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TARGET_PATH = os.path.join(BASE_DIR, "model_assets", "mishkefet-v1.pt")
ENGLISH_TARGET_DIR = os.path.join(BASE_DIR, "model_assets", "trocr-small-handwritten")


def reporthook(count, block_size, total_size):
    percent = int(count * block_size * 100 / total_size)
    sys.stdout.write(f"\rDownloading Mishkefet-v1 model: {percent}% ({count * block_size / (1024*1024):.1f} MB / {total_size / (1024*1024):.1f} MB)")
    sys.stdout.flush()


def ensure_model():
    if os.path.exists(TARGET_PATH) and os.path.getsize(TARGET_PATH) > 100 * 1024 * 1024:
        print(f"Mishkefet-v1 weights already present ({os.path.getsize(TARGET_PATH)/(1024*1024):.1f} MB) at {TARGET_PATH}")
        return True

    print("Downloading Mishkefet-v1 neural OCR weights from GitHub Releases...")
    print(f"Target: {TARGET_PATH}")
    os.makedirs(os.path.dirname(TARGET_PATH), exist_ok=True)
    try:
        urllib.request.urlretrieve(MODEL_URL, TARGET_PATH, reporthook)
        print("\nDownload completed successfully!")
        return True
    except Exception as e:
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Download Ohr HaKsav offline OCR models.")
    parser.add_argument("--english", action="store_true", help="Also download the offline English TrOCR model.")
    parser.add_argument("--english-only", action="store_true", help="Download only the offline English TrOCR model.")
    args = parser.parse_args()

    ok = True
    if not args.english_only:
        ok = ensure_model() and ok
    if args.english or args.english_only:
        ok = ensure_english_model() and ok
    sys.exit(0 if ok else 1)
