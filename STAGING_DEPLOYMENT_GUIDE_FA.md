# راهنمای استقرار امن staging — مراحل ۱۷۶ تا ۱۸۵

این بسته زیرساخت و کنترل‌های برنامه را آماده می‌کند، اما خودش به سرور عمومی متصل نشده و staging واقعی ایجاد نمی‌کند. تا وقتی مالک پروژه دامنه، سرور، DNS، TLS و مقادیر secret را در محیط خودش تنظیم و آزمایش نکرده، `deployment_allowed` عمداً false می‌ماند.

## پیش‌نیازهای مالک سرویس

- دامنه اختصاصی با DNS معتبر و TLS خودکار/معتبر (نمونه reverse proxy در `Caddyfile.example`).
- پورت برنامه 8765 فقط در شبکه خصوصی کانتینر؛ اینترنت فقط به reverse proxy روی 443 دسترسی داشته باشد.
- volume پایدار برای `/var/lib/fxapp` و پشتیبان‌گیری/بازیابی آزموده‌شده.
- secret manager یا متغیرهای محیطی امن؛ فایل `.env` نباید commit یا در APK قرار گیرد.
- تأیید مجوز و تنظیم server-side برای providerها؛ هیچ کلید provider به مرورگر ارسال نمی‌شود.

## متغیرهای لازم

```sh
FX_DEPLOYMENT_MODE=production
FX_PUBLIC_BASE_URL=https://app.example.com
FX_ALLOWED_HOSTS=app.example.com
FX_ALLOWED_ORIGINS=https://app.example.com
FX_TRUST_PROXY_TLS=true
FX_AUTH_SECRET=<at-least-32-random-characters>
FX_ADMIN_USERNAME=<operator-name>
FX_ADMIN_PASSWORD=<at-least-14-characters>
FX_APP_DB_PATH=/var/lib/fxapp/fx_app_history.sqlite3
```

ساخت secret در محیط خود مالک:

```sh
openssl rand -hex 32
```

گذرواژه مدیر باید منحصربه‌فرد و در secret manager ذخیره شود. هیچ ثبت‌نام عمومی یا بازیابی گذرواژه عمومی وجود ندارد. endpoint ورود `POST /api/auth/login` یک Bearer token با اعتبار ۳۰ دقیقه صادر می‌کند. APIهای خصوصی در production به `Authorization: Bearer ...` نیاز دارند. خروج از رابط PWA توکن را از `sessionStorage` همان مرورگر پاک می‌کند؛ در نسخه فعلی، نشست در SQLite پایدار ثبت می‌شود و endpoint خروج `POST /api/auth/logout` توکن جاری را در سمت سرور فوراً باطل می‌کند. حداکثر پنج نشست فعال برای مدیر نگهداری می‌شود؛ ورود ششمین دستگاه، قدیمی‌ترین نشست را باطل می‌کند. این پیاده‌سازی برای یک replica روی دیسک پایدار طراحی شده است؛ برای چند replica باید session store مشترک تراکنشی (مانند PostgreSQL/Redis با سیاست مناسب) جایگزین شود.

## ساخت و اجرای کانتینر

```sh
docker build -t fx-analyst:staging .
```

کانتینر را با کاربر غیرریشه اجرا کنید، volume پایدار `/var/lib/fxapp` بدهید و فقط در شبکه خصوصی reverse proxy قرار دهید. پورت 8765 را روی رابط عمومی host منتشر نکنید. `FX_TRUST_PROXY_TLS=true` فقط وقتی مجاز است که backend از بیرون قابل دسترسی مستقیم نباشد و تنها proxy مورداعتماد بتواند به آن وصل شود؛ proxy باید `X-Forwarded-Proto: https` را خودش تنظیم کند.

## آزمون پذیرش روی staging

1. HTTPS و زنجیره گواهی را از یک دستگاه خارج از سرور بررسی کنید.
2. `GET /api/deployment/preflight` باید فقط حضور تنظیمات را گزارش کند؛ هیچ secret را برنگرداند.
3. `GET /api/readiness` بدون توکن باید 401 بدهد.
4. ورود با حساب مدیر و دریافت توکن ۳۰ دقیقه‌ای را آزمایش کنید؛ `/api/health` نیز در production باید بدون توکن 401 بدهد.
5. درخواست بدون توکن، توکن خراب و توکن منقضی باید رد شوند.
6. خروج را آزمایش کنید: پس از `POST /api/auth/logout` همان Bearer باید بلافاصله 401 بگیرد؛ نشست‌های قدیمی‌تر از سقف پنج‌گانه نیز باید رد شوند.
7. مبدأ و Host خارج از allowlist باید رد شوند.
8. restart کانتینر، ماندگاری تاریخچه و نشست‌ها، backup و restore را آزمایش کنید.
9. PWA را روی گوشی Android نصب کنید و RTL، حالت قطع/وصل اینترنت، شروع/توقف اسکن و مجوز اعلان را بررسی کنید.
10. تأیید کنید داده ناقص/کهنه همچنان WAIT است و هیچ endpoint سفارش/معامله وجود ندارد.

## محدودیت‌های باقی‌مانده

- این پروژه در این مرحله روی staging عمومی deploy نشده است؛ DNS، TLS، firewall، secret manager و دستگاه Android در اختیار محیط ساخت نیستند.
- نشست‌های قابل ابطال در SQLite پایدار ثبت می‌شوند؛ این پیاده‌سازی برای یک replica روی دیسک محلی پایدار است. برای چند replica باید session store مشترک تراکنشی جایگزین شود.
- احراز هویت فعلی تک‌مدیره و با credentialهای محیطی است؛ برای چندکاربره/OIDC باید provider هویت مستقل انتخاب و ممیزی شود.
- Push پس‌زمینه، FCM، APK بومی، کلیدهای واقعی provider و feed زنده تأییدشده هنوز آماده نیستند.
- این API صرفاً تحلیل/هشدار است؛ هیچ معامله‌ای ارسال نمی‌کند.

## آزمون پذیرش خودکار staging — مراحل ۲۶۱ تا ۲۷۰

پس از راه‌اندازی واقعی HTTPS و ثبت اعتبارنامه مدیر در secret manager، اسکریپت `scripts/staging_acceptance.py` را از یک سیستم اپراتوری اجرا کنید. اسکریپت TLS را با اعتبارسنجی پیش‌فرض گواهی بررسی می‌کند، redirect را نمی‌پذیرد، ورود و هویت را آزمایش می‌کند، وضعیت providerها و دروازه انتشار را بدون چاپ پاسخ خام می‌خواند، سپس خروج سمت سرور و ردشدن توکن باطل‌شده را می‌آزماید.

متغیرهای لازم فقط در محیط امن همان سیستم اپراتوری:

```sh
export FX_STAGING_URL='https://your-real-staging-host'
export FX_ADMIN_USERNAME='your-operator-name'
export FX_ADMIN_PASSWORD='your-secret-password'
python scripts/staging_acceptance.py
```

کد خروج ۰ فقط وقتی صادر می‌شود که همه آزمون‌های جریان امن موفق باشند و release gate نیز READY باشد؛ کد ۳ یعنی جریان ورود/امنیت موفق بوده اما انتشار هنوز مسدود است. کد ۱ یا ۲ نشان‌دهنده شکست آزمون یا نبود تنظیمات است. اسکریپت هیچ رمز، توکن Bearer یا کلید provider را چاپ نمی‌کند. این اسکریپت جای بررسی دستی DNS، گواهی TLS، فایروال، دیسک پایدار، backup/restore و آزمون گوشی را نمی‌گیرد.

**نام دقیق کلیدهای provider در کد فعلی** (این‌ها را فقط در secret manager یا محیط سرور تنظیم کنید): `TIINGO_API_TOKEN`، `REALMARKETAPI_KEY` و `FC_API_KEY`. نام متغیرها را تغییر ندهید؛ کلید RealMarketAPI در درخواست فروشنده در query parameter استفاده می‌شود، پس query string باید از access log و APM حذف/ماسک شود. هیچ‌یک از این کلیدها را در چت یا فایل پروژه نفرستید.
