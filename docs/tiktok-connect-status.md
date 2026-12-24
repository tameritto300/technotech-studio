# حالة ربط تيك توك — 24 ديسمبر 2026، 22:30

## اللي خلص
- التطبيق: Techno Tech Studio — app id `7722557324590745620`
- Sandbox: `technotech-sandbox` — id `7722935378604443649`
- المنتجات مضافة: Login Kit + Content Posting API، الأيقونة، الوصف، التصنيف (Entertainment)، Terms وPrivacy على دومين التطبيق، Web platform — كله محفوظ (Save).
- حساب تيك توك بتاع القناة: **@technotech.eg** — دخلنا عليه فعليًا (كود 2FA على الإيميل t***o@yahoo.com).
- **Target user اتضاف**: technotech.eg — Dec 24, 2026 10:25 PM (متأكد من ليستة Target users في الكونسول).

## المفتاح مشكلة
| المفتاح | القيمة | النتيجة على /v2/auth/authorize |
|---|---|---|
| Production client key | `awuz0yorbk4hwr45` | unauthorized_client / error_type=client_key |
| Sandbox client key | `sbawe50xweivu5mwff` | unauthorized_client / error_type=client_key |
| Sandbox + سكوب user.info.basic لوحده | — | نفس الخطأ |

يعني المشكلة مش في السكوب. الاحتمالات المرتبة:
1. **Redirect URI مش متسجل في URL properties بتاعة الساندبوكس** (متسجل في Production بس).
2. **Scopes لسه «No scopes yet»** في تبويب Scopes بتاع الساندبوكس — التطبيق محتاج يضيف/يحفظ السكوبس.
3. التطبيق Draft: ممكن authorize يشتغل للساندبوكس بس بعد ما الإعدادات تتحفظ Save في تبويب الساندبوكس نفسه.

## الخطوة الجاية (بالترتيب)
1. افتح Sandbox → URL properties، سجّل `https://technotech-wu4m.onrender.com/tiktok/callback` كـRedirect URI، واضغط Save.
2. افتح Sandbox → Scopes، ضيف `user.info.basic` و`video.publish` لو ظاهرين، Save.
3. جرّب authorize بمفتاح الساندبوكس:
   `https://www.tiktok.com/v2/auth/authorize/?client_key=sbawe50xweivu5mwff&scope=user.info.basic,video.publish&response_type=code&redirect_uri=https%3A%2F%2Ftechnotech-wu4m.onrender.com%2Ftiktok%2Fcallback&state=probe`
4. لو نجح: خد الـSandbox client secret من Credentials، حدّث إعدادات التطبيق (client_key + client_secret) للساندبوكس، وأعد /tiktok/start.
5. لو لسه بيفشل: المسار الوحيد الباقي هو Submit for review (تفعيل التطبيق) — وده محتاج موافقة تامر.

## ملاحظات تشغيل
- المتصفح: lease `L-tivuzfsn27qof7puycfvde5ge5ynk3yw`، config-b، IP مصري (41.237.3.167)، مسجل دخول على tiktok.com كـ@technotech.eg وعلى developers.tiktok.com.
- صفحات developers.tiktok.com بترجع أحيانًا صفحة فاضية (453 حرف) — اعمل reload واستنى 8–10 ثواني.
- زرار «Continue» في صفحة tt4d بيشتغل فعلًا لكن الصفحة مش بتتنقل — اعتمد على ليستة Target users مش على الصفحة.

## حالة الساندبوكس الفعلية (اتأكدت 22:30)
تبويب **Production** هو اللي اتحفظ فيه كل حاجة. تبويب **Sandbox** فاضي:
- App name: «Techno Tech Studio» (محفوظ)
- Description: فاضي 0/120
- Terms URL: فاضي · Privacy URL: فاضي
- Platforms: Web/Desktop/Android/iOS كلهم مش متعلمين → مفيش redirect URI متسجل في الساندبوكس
- Products: مفيش حاجة مضافة (زرار Add products بس)
- Scopes: «No scopes yet» — والمتاح: `user.info.profile`, `user.info.stats`, `smb.partner_event.write`, `smb.creator_data.read`…
- **`video.publish` مش موجود في المتاح خالص** (بحثت: No scopes found) و`user.info.basic` كمان مش موجود
- Target users: technotech.eg — Dec 24, 2026 10:25 PM

### نتيجة المحاولات
unauthorized_client / error_type=client_key في كل الحالات:
| client key | scope | النتيجة |
|---|---|---|
| awuz0yorbk4hwr45 (Production) | user.info.basic,video.publish | فشل |
| sbawe50xweivu5mwff (Sandbox) | user.info.basic,video.publish | فشل |
| sbawe50xweivu5mwff | user.info.basic | فشل |
| sbawe50xweivu5mwff | user.info.profile | فشل |

### الاستنتاج
1. الساندبوكس محتاج يتظبط ويُحفظ (Save) جوه تبويب الساندبوكس نفسه: الوصف + Terms + Privacy + Web platform + redirect URI `https://technotech-wu4m.onrender.com/tiktok/callback`.
2. **Content Posting API (video.publish) محتاج موافقة تيك توك** — مش إعداد ناقص عندنا. يعني النشر الآلي على تيك توك مستحيل قبل Submit for review + الموافقة، وده محتاج موافقة تامر.
