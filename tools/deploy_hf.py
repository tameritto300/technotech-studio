"""نشر تكنو تك ستوديو على Hugging Face Spaces + إنشاء مستودع الأرشيف."""
import os
import secrets
import sys
import time
from pathlib import Path

from huggingface_hub import HfApi

TOKEN = os.environ["HF_DEPLOY_TOKEN"]
USER = "tameritto"
SPACE = f"{USER}/technotech"
ARCHIVE = f"{USER}/technotech-archive"
SRC = Path("/workspace/technotech-studio")

api = HfApi(token=TOKEN)

print("1) المستخدم:", api.whoami()["name"])

print("2) مستودع الأرشيف (خاص):")
try:
    api.create_repo(repo_id=ARCHIVE, repo_type="dataset", private=True, exist_ok=True)
    print("   ok", ARCHIVE, "private")
except Exception as exc:
    print("   فشل:", exc)

print("3) الـ Space (Docker):")
try:
    api.create_repo(repo_id=SPACE, repo_type="space", space_sdk="docker", private=False, exist_ok=True)
    print("   ok", SPACE)
except Exception as exc:
    print("   فشل:", exc)

# README للـ Space
readme = (SRC / "README-hf.md").read_text("utf-8")

IGNORE = ["projects/**", "data/**", "logs/**", "backups/**", "build/**", "**/__pycache__/**",
          "android-app/build/**", "android-app/.keystore-pass", "android-app/keystore.jks",
          ".git/**", "README-hf.md", "README.md", "*.log", "**/*.mp4", "**/*.png"]


def upload():
    api.upload_folder(
        repo_id=SPACE, repo_type="space", folder_path=str(SRC),
        ignore_patterns=IGNORE, commit_message="deploy technotech studio 1.3.0",
    )
    api.upload_file(path_or_fileobj=readme.encode("utf-8"), path_in_repo="README.md",
                    repo_id=SPACE, repo_type="space", commit_message="space config")


print("4) رفع الملفات:")
try:
    upload()
    print("   تم")
except Exception as exc:
    print("   فشل:", str(exc)[:400])

print("5) الـ Secrets:")
access_key = os.environ["TT_ACCESS_KEY_VALUE"]
for k, v in [("TT_ACCESS_KEY", access_key),
             ("TT_ARCHIVE", "hf"),
             ("TT_ARCHIVE_REPO", ARCHIVE),
             ("HF_TOKEN", TOKEN)]:
    try:
        api.add_space_secret(repo_id=SPACE, key=k, value=v)
        print("   ", k, "✓")
    except Exception as exc:
        print("   ", k, "فشل:", str(exc)[:200])

try:
    info = api.space_info(SPACE)
    print("6) حالة الـ Space:", info.runtime.stage if info.runtime else "?")
except Exception as exc:
    print("6) حالة الـ Space: غير متاح:", str(exc)[:120])
print("URL: https://tameritto-technotech.hf.space")
print("ACCESS_KEY:", access_key)
