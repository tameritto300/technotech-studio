# حزمة Submit for review — تيك توك (تجهيز، مش إرسال)

التقديم بيتم من تامر بنفسه. الملف ده فيه النصوص الجاهزة والخطوات بالحرف.

## 1) Usage description (النص اللي يتحط في الخانة)
> Techno Tech Studio is an internal publishing tool used by the Techno Tech channel team (an Arabic tech-news channel). It turns a single tech story into a short vertical video and uploads it to the channel's own TikTok account.
>
> How we use each scope:
> - user.info.basic / user.info.profile — to show the operator which TikTok account is connected before publishing (display name and avatar only).
> - video.publish — to upload a finished video to the connected account, either as a direct post or as a draft the operator reviews inside TikTok.
>
> The app does not post on behalf of other users, does not read other users' content, does not display TikTok data to third parties, and does not store TikTok user data beyond the access token needed to publish for the connected account. Publishing is always initiated by the channel owner; nothing is posted automatically without the owner's action.

## 2) Scopes to request
- `user.info.basic` (Login Kit) — identify the connected account
- `video.publish` (Content Posting API) — upload/post the channel's videos
- `video.upload` لو ظهر في الليستة (رفع كمسودة بدل نشر مباشر)
- ملاحظة: في الساندبوكس دلوقتي المتاح فعليًا `user.info.profile`, `user.info.stats`, `smb.*` — و`video.publish` مش موجود. لازم المنتج Content Posting API يتضاف/يتوافق عليه الأول.

## 3) Demo video (سكربت التسجيل، 60–90 ثانية)
مش ممكن يتسجل غير لما الـauthorize يشتغل. السكربت:
1. افتح `https://technotech-wu4m.onrender.com` وسجّل الدخول بمفتاح التطبيق (ثانية واحدة).
2. اختار مشروع فيديو جاهز من القايمة، وورّي الكروت والفيديو.
3. اضغط «اربط تيك توك» → صفحة موافقة تيك توك → وافق.
4. ارجع للتطبيق، ورّي إن الحساب المتصل ظاهر باسم @technotech.eg.
5. اضغط نشر → ورّي الفيديو وهو بيرفع → ورّي الفيديو على حساب تيك توك.
6. اقفل التسجيل. ممنوع يظهر أي توكن أو باسورد في التسجيل.

بديل مؤقت لو التسجيل اتأخر: تسجيل لنفس التطبيق وهو بينشر على يوتيوب (نفس التدفق) + لقطة من صفحة الموافقة، مع تعليق إن الفرق بس اختيار المنصة.

## 4) خطوات التقديم في الكونسول
1. افتح `https://developers.tiktok.com/app/7722557324590745620`
2. تأكد إن تبويب Production مكتمل: الأيقونة 1024، الاسم، الوصف، التصنيف Entertainment، Terms، Privacy، Web platform + redirect URI `https://technotech-wu4m.onrender.com/tiktok/callback`.
3. تأكد إن المنتجات مضافة في Production: Login Kit + Content Posting API، والسكوبس `user.info.basic` + `video.publish`.
4. زرار **Submit for review** → الصق الـusage description → ارفع الديمو → راجع السكوبس → Submit.
5. مدة المراجعة عادة أيام عمل. لحد الموافقة: النشر على تيك توك يدوي زي النهاردة.

## 5) اللي لسه ناقص عندنا
- الساندبوكس: الوصف وTerms وPrivacy اتكتبوا في الفورم لكن **Save مش بيتم** («This form has unsaved changes» بيفضل ظاهر) وPlatforms (Web) مش بتتعلم. محتاج محاولة تانية أو إكمال من تامر بنفسه.
- authorize بيرجع unauthorized_client على المفتاحين، و`video.publish` مش في السكوبس المتاحة.
