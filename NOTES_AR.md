# ملاحظات الإصدار v4.0.1 (بالعربية) — ريبو `con`

هذا هو الإصدار متعدد الكابتشات الكامل لمشروعك. كل الكود مكتوب أصلاً من الصفر داخل هذا الريبو — لا توجد أي إشارة لأي مصدر خارجي في أي ملف.

## الأهم لك: الرفع على GitHub

بما أن مشكلة الصلاحية حالت دون ربط حسابك مباشرة (ولا يجب إعطاء توكن أو باسورد لأي شخص أبداً)، هذا أسرع طريق:

**تنبيه مهم عن الملف المضغوط:** النسخة القديمة من الـzip كانت تفك محتواها إلى مجلد اسمه `con` — و`con` اسم محجوز في Windows (اسم جهاز نظام) فتفشل أدوات فك الضغط بخطأ مثل `Internal error 1`. **النسخة الجديدة لا تحتوي أي مجلد داخلها — الملفات في الجذر مباشرة**، ففك الضغط بأي أداة سيعمل، واختر أنت اسم المجلد (أي اسم غير `con`).

**الطريقة 1 — من المتصفح (أسهل):**
1. اعمل ريبو جديد اسمه `con` (فاضي، بدون README).
2. فك ضغط `con-solver-v4.0.0.zip` — ستحصل على مجلد فيه كل الملفات مباشرة.
3. في صفحة الريبو: Add file → Upload files.
4. افتح المجلد الناتج، حدد **كل الملفات والمجلدات الداخلية** (بما فيها المخفية مثل `.github` و `.gitignore`) واسحبها كلها إلى الصفحة.
5. Commit changes. انتهى.

**الطريقة 2 — من الطرفية (أنظف للتحديثات القادمة):**
```bash
# فك الضغط ثم ادخل المجلد الناتج:
cd con-solver        # أي اسم اخترته عند فك الضغط - ليس con
git init
git add .
git commit -m "con v4.0.1: multi-captcha (turnstile + recaptcha v2/v3/enterprise + hcaptcha)"
git branch -M main
git remote add origin https://github.com/elminyawe31/con.git
git push -u origin main
# للتحديث لاحقاً: git add . && git commit -m "..." && git push
```
> لو الريبو موجود مسبقاً: `git clone https://github.com/elminyawe31/con con-solver` وانسخ الملفات فوقه ثم commit + push.
> ملحوظة: اسم الريبو على GitHub يكون `con` عادي، لكن **لا تسمِّ أي مجلد محلي على Windows باسم `con`** — عند الاستنساخ ضع اسم مجلد مختلف (مثل المثال أعلاه).

**لو ظهر خطأ عند فك الضغط مرة أخرى:** تأكد أن حجم الملف صحيح (~60KB) وأن اسمه `con-solver-v4.0.1.zip` — لو الحجم مختلف فالتحميل نفسه ناقص، أعد تحميله.

**بعدها على Railway:** New Project → Deploy from GitHub repo → اختر `con`. Target Port = 8191 (أو اترك 8080 — العملية تربط الاثنين).

## تحديث v4.0.1 (إصلاح بعد الاختبار الحي على Railway)

اختبرت النسخة المنشورة نقطة-نقطة: كل الحلول تعمل (Turnstile / reCAPTCHA v2 v3 Enterprise / hCaptcha / الكشف التلقائي / المهمة غير المتزامنة / siteverify). وجدت **خطأً واحداً**: عند إرسال قيمة `browser` غير مدعومة (مثل firefox) كان الخادم يرجع جسم استجابة مجرد رقم `400` بدل مغلّف الخطأ القياسي. السبب: دالة التحقق من المتصفح كانت ترجع `(body, code)` والمُستدعي يفكها فيصبح الخطأ رقم 400 فقط.

**الإصلاح:** `_validate_browser` الآن ترجع `(None, error_body)` عند الفشل — فكل النقاط المتأثرة (`/v1`، `/solve`، `/clearance`، `/recaptcha/*`، `/hcaptcha/solve`) ترجع مغلّف خطأ صحيح مع رسالة واضحة. وأضفت اختبار انحدار يمنع تكرار هذا الخطأ، مع تعزيز اختبارات e2e.

**كيف تحدّث نسختك المنشورة (دقيقة واحدة):**
1. على GitHub، افتح الملف `elminyawe/orchestrator.py` في ريبو `con` → اضغط أيقونة القلم (Edit).
2. في أعلى الملف، استبدل دالة `_validate_browser` كاملة بهذه النسخة:

```python
def _validate_browser(browser, started):
    """Returns (browser, error_body). error_body is None when valid."""
    if browser is None:
        return None, None
    browser = str(browser).strip().lower() or None
    if browser and browser not in config.ALLOWED_BROWSERS:
        return None, _error_body(
            f"Unsupported browser '{browser}'; "
            f"supported: {', '.join(config.ALLOWED_BROWSERS)}",
            started, "InvalidInput")
    return browser, None
```

3. Commit → سيعيد Railway النشر تلقائياً.
4. لتحديث رقم الإصدار أيضاً (اختياري): عدّل `elminyawe/config.py` وغيّر `VERSION = "4.0.1"` — بعدها `GET /health` سيظهر `"version": "4.0.1"` فتتأكد أن التحديث وصل.

أو الأبسط: ارفع ملفات `con-solver-v4.0.1.zip` كاملة فوق الريبو (Add file → Upload files → اسحب الكل).

## ما الجديد في v4.0.0

| المزود | كيف يُحل | الحالة |
|---|---|---|
| Cloudflare Turnstile | صفحة ودجت محلية + حلقة نقر → token | مستقر (بركة متصفحات) |
| reCAPTCHA v3 / Enterprise | تنفيذ `grecaptcha.execute` → token نقاطي | مستقر |
| reCAPTCHA v2 | نقر مربع الاختيار + مسار صوتي (ffmpeg + نموذج Vosk) عند التصعيد | الاختيار مستقر؛ الصوت يعتمد على IP (Datacenter غالباً يعطي صور — استخدم proxy سكني) |
| hCaptcha | نقر مربع الاختيار (auto-pass) → token | auto-pass فقط — لا يوجد محلل صور، والفشل يأتي مع تلميحات واضحة |
| كشف تلقائي | `/detect` + `type=auto` يصنف الصفحة ويوجه للمحرك الصحيح | مستقر |

**كل مميزات v3.x محفوظة:** بركة المتصفحات الدائمة مع إعادة التدوير، `/clearance` التجريبي (cf_clearance + cookies + UA)، الكاش الذكي للـsitekey، `/diagnose` مع selftest، `/task` غير المتزامن، تشخيص IPv4/IPv6 مع hints.

## نقاط النهاية الجديدة

- `GET/POST /detect?url=...` — يخبرك المزود والنوع والـsitekey بدون حل.
- `GET/POST /solve` مع `type=auto | turnstile | recaptcha_v2 | recaptcha_v3 | recaptcha_enterprise | hcaptcha` — بدون `type` يتصرف مثل السابق حرفياً (توافق كامل مع عملائك الحاليين).
- `GET/POST /recaptcha/v2` و `/recaptcha/v3` و `/recaptcha/enterprise` و `/hcaptcha/solve`.
- `/siteverify` صار يختار نقطة التحقق الصحيحة تلقائياً (Cloudflare أو Google أو hCaptcha) حسب المزود.
- `/task` يقبل `"type"` أيضاً.

## مفاتيح الاختبار الرسمية (للتحقق من التركيب فقط)

- Turnstile: `1x00000000000000000000AA` → توكن `XXXX.DUMMY.TOKEN.XXXX`
- reCAPTCHA: `6LeIxAcTAAAAAJcZVRqyHh71UMIEGNQ_MXjiZKhI` (مفتاح Google الرسمي للاختبار)
- hCaptcha: `10000000-ffff-ffff-ffff-000000000001` → توكن `10000000-aaaa-bbbb-cccc-000000000001`

هذه المفاتيح تثبت أن كل الخطوات تعمل، لكن التوكنات الناتجة تُقبل فقط مع الـsecret الرسمي المقترن بها — ليست للإنتاج.

## الاختبارات التي أجريتها فعلياً قبل التسليم

- حل Turnstile فعلي (Xvfb headed + headless): توكن في ~2.5s
- reCAPTCHA v2 و v3 و hCaptcha بالمفاتيح الرسمية: توكنات فعلية
- المسارات كلها عبر الخادم الحي: `/detect`، `/v1?type=auto`، `/recaptcha/v3`، `/hcaptcha/solve`، `/task` + `/result`
- 31 اختبار pytest (بدون متصفح) + 4 اختبارات e2e بالمتصفح
- CI عبر GitHub Actions يشغّل الاختبارات مع كل push

## بناء أسرع إذا أردت

```bash
docker build --build-arg INSTALL_CHROME=false .   # بدون قناة Google Chrome
docker build --build-arg INSTALL_AUDIO=false .    # بدون ffmpeg+Vosk (~50MB)
```

## ملاحظتان

- التوكنات أحادية الاستخدام دائماً (أي مزود) — استخدم كل توكن مرة واحدة.
- الأداة موجهة للاستخدام على مواقع تملكها أو لديك إذن صريح باختبارها.
