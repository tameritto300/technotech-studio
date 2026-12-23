# الحسابات والتوكنز المطلوبة (خطوة بخطوة)

التطبيق بيشتغل كامل من غير أي توكنز ما عدا **النشر**. تحت كل منصة بالخطوات واسم كل خانة في شاشة «إعدادات» جوه التطبيق.

---

## 1) يوتيوب — 4 قيم

1. افتح https://console.cloud.google.com → **New Project** → الاسم: `techno-tech-studio`.
2. **APIs & Services → Library** → دوّر على **YouTube Data API v3** → **Enable**.
3. **APIs & Services → OAuth consent screen**:
   - User type: **External** → App name: `Techno Tech Studio` → إيميلك → Save.
   - **Scopes**: ضيف `https://www.googleapis.com/auth/youtube.upload` و `https://www.googleapis.com/auth/youtube.readonly`.
   - **Test users**: ضيف إيميل القناة (tameritto@yahoo.com).
   - مهم: اضغط **Publish app** (لو سبتها Testing، الـrefresh token بيبطل بعد 7 أيام).
4. **Credentials → Create credentials → OAuth client ID → Desktop app** → انسخ:
   - `client_id` و `client_secret` → حطهم في الإعدادات.
5. توليد `refresh_token` (مرة واحدة، من أي جهاز فيه بايثون):
   ```bash
   python3 tools/get_youtube_token.py --client-id ... --client-secret ...
   ```
   هيفتح لينك موافقة، توافق، وبعدين يطبع الـ`refresh_token` → الصقه في الإعدادات.

**الخانات في التطبيق:** `يوتيوب — Client ID` / `Client Secret` / `Refresh Token`.

> ملاحظة: أول 2–3 فيديوهات ممكن تترفع **private** لحد ما القناة تتأكد (سياسة جوجل للحسابات الجديدة) — ده من عند جوجل مش من التطبيق.

---

## 2) فيسبوك — 2 قيم

1. https://developers.facebook.com → **My Apps → Create App** → نوع **Business**.
   - لو ظهرت شاشة **Business verification**: ده اللي وقفنا عنده قبل كده؛ لازم توثيق البيزنس (سجل تجاري أو بطاقة ضريبية) أو استخدم حساب بيزنس موجود.
2. ضيف المنتج **Facebook Login for Business** + **Graph API**.
3. من **Graph API Explorer** (https://developers.facebook.com/tools/explorer):
   - اختار التطبيق → **Get User Access Token** بالصلاحيات: `pages_show_list`, `pages_manage_posts`, `pages_read_engagement`, `pages_manage_engagement`.
   - بعدين استدعِ: `GET /me/accounts` → هيرجّع `id` الصفحة و`access_token` بتاعها.
   - حوّل التوكن لـ**long-lived**: `GET /oauth/access_token?grant_type=fb_exchange_token&client_id=...&client_secret=...&fb_exchange_token=...`
4. الصفحة «تكنو تك» موجودة في Business portfolio — اتأكد إن حسابك أدمن عليها قبل ما تعمل التوكن.

**الخانات:** `فيسبوك — Page ID` / `Page Access Token`.

---

## 3) تيك توك — 1 قيمة (+ refresh)

1. https://developers.tiktok.com → **Manage apps → Connect an app** → الاسم: `Techno Tech Studio`.
2. ضيف منتج **Content Posting API** → **Direct Post**.
3. **Login Kit**: Redirect URI = `https://<الدومين>/tiktok/callback` (أي دومين عندك؛ مفيش دومين؟ استخدم `http://localhost:8756/tiktok/callback`).
4. Scopes المطلوبة: `video.upload`, `video.publish`.
5. خد **Client key/secret** → OAuth → توكن `access_token` (بيعيش 24 ساعة) + `refresh_token`.
6. **مهم:** قبل الـAudit من تيك توك، كل النشر بيبقى **SELF_ONLY (خاص)**. لازم تعمل **Submit for review** لمنتج Content Posting عشان تقدر تنشر Public.

**الخانة:** `تيك توك — Access Token` (والـrefresh محتاج تحديث كل 24 ساعة — قولّي وأنا أضيف التجديد التلقائي لما تسجّله).

---

## 4) اختياري — مفتاح LLM

سكربت أقوى (هوك + مشاهد + صياغة مصرية أفضل من القالب):
- OpenAI: https://platform.openai.com/api-keys → `sk-...` (موديل `gpt-4o-mini` كفاية)
- أو أي مزوّد متوافق مع OpenAI (OpenRouter / Groq / Together) — تكتب `base_url` واسم الموديل في `config.json`.

**الخانة:** `مفتاح LLM`.

---

## ملخص الخانات

| المنصة | القيم المطلوبة |
|---|---|
| يوتيوب | client_id, client_secret, refresh_token |
| فيسبوك | page_id, page_access_token |
| تيك توك | access_token (+ refresh كل 24 ساعة) |
| LLM (اختياري) | api_key |

كل حاجة تتحفظ في `config.json` على السيرفر ومش بتظهر تاني في الواجهة.
