#!/bin/bash
# نشر كود التطبيق في مستودع عام على Hugging Face (عشان Render يبنيه)
set -e
TOKEN="${HF_DEPLOY_TOKEN}"
REPO="tameritto/technotech-code"
SRC=/workspace/technotech-studio
WORK=/tmp/coderepo
rm -rf "$WORK"
mkdir -p "$WORK"

python3 - <<'PY'
import os
from huggingface_hub import HfApi
api = HfApi(token=os.environ["HF_DEPLOY_TOKEN"])
api.create_repo(repo_id="tameritto/technotech-code", repo_type="dataset", private=False, exist_ok=True)
print("repo ok")
PY

cd "$WORK"
git init -q
git config user.email "tameritto200@gmail.com"
git config user.name "Techno Tech"
git lfs install --skip-repo >/dev/null 2>&1 || true

# ننسخ الملفات المطلوبة فقط
rsync -a --exclude '.git' --exclude 'projects' --exclude 'data' --exclude 'logs' --exclude 'backups' \
      --exclude 'build' --exclude '__pycache__' --exclude '*.pyc' --exclude 'android-app/build' \
      --exclude 'android-app/keystore.jks' --exclude 'android-app/.keystore-pass' \
      --exclude 'README.md' --exclude 'README-hf.md' "$SRC"/ "$WORK"/ || \
  cp -r "$SRC"/app.py "$SRC"/requirements.txt "$SRC"/Dockerfile "$SRC"/ttstudio "$SRC"/ui "$SRC"/assets "$SRC"/docs "$SRC"/tools "$WORK"/

cp "$SRC/README-hf.md" "$WORK/README.md"
printf '.env\n*.mp4\ndata/\nprojects/\nlogs/\n' > "$WORK/.gitignore"

git add -A
git -c user.email=deploy@local -c user.name=deploy commit -q -m "technotech studio 1.3.0" || echo "nothing to commit"
git remote add origin "https://user:${TOKEN}@huggingface.co/datasets/${REPO}"
git push -q -f origin HEAD:main
echo "pushed: https://huggingface.co/datasets/${REPO}"
