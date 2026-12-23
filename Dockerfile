# تكنو تك ستوديو — صورة Docker للاستضافة المجانية
# بتشتغل على Hugging Face Spaces (Docker) أو Render أو أي منصة بتشغّل حاوية.
FROM python:3.11-slim

# ffmpeg ضروري للرندر، والخطوط العربية للكروت
RUN apt-get update && apt-get install -y --no-install-recommends \
        ffmpeg fonts-noto-core fonts-noto-color-emoji \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY . /app

RUN pip install --no-cache-dir -r requirements.txt

# المنصات المجانية بتحقن بورت في المتغير PORT (Spaces بيستخدم 7860)
ENV PORT=7860
EXPOSE 7860

# الأرشيف الدائم (اختياري لكن مهم على الاستضافة المجانية):
#   TT_ARCHIVE=hf  TT_ARCHIVE_REPO=<user>/technotech-archive  HF_TOKEN=<secret>
# مفتاح الدخول إجباري على الاستضافة العامة: لو مش متظبط، التطبيق بيقول كده في اللوج
CMD ["python", "app.py"]
