# مراحل ۱۰۰۴۱ تا ۱۰۰۴۳ — آماده‌سازی سه پیش‌نیاز آخر سرور ابری

تاریخ: ۶ دسامبر ۲۰۲۶

این بسته سه مسیر اجرایی را آماده می‌کند، اما جایگزین خرید سرور/دامنه یا دسترسی مالک به پنل Cloud نیست.

## ۱۰۰۴۱ — آماده‌سازی میزبان Ubuntu 24.04

فایل `scripts/provision_ubuntu_cloud_host.sh` برای Ubuntu 24.04 LTS ساخته شد. با اجرای root:
- Docker Engine و Docker Compose plugin از مخازن توزیع نصب می‌شوند.
- سرویس Docker فعال می‌شود.
- UFW برای SSH و TCPهای 80/443 تنظیم می‌شود.
- پورت 8765 صراحتاً بسته می‌ماند.
- اسکریپت فقط Ubuntu 24.04 را می‌پذیرد و روی سیستم دیگر بدون تغییر متوقف می‌شود.
- سیاست SSH تغییر نمی‌کند و کاربر جدید یا دسترسی Docker group ساخته نمی‌شود.

اجرا روی خود سرور پس از تهیه VM:
`sudo bash scripts/provision_ubuntu_cloud_host.sh`

## ۱۰۰۴۲ — بررسی DNS و TLS عمومی

فایل `scripts/cloud_external_preflight.py` اضافه شد. با `FX_DOMAIN` و در صورت تمایل `FX_EXPECTED_SERVER_IP`:
- DNS A/AAAA را resolve می‌کند.
- تطبیق IP مورد انتظار را بررسی می‌کند.
- دسترسی TCP 80/443 را می‌سنجد.
- گواهی HTTPS را با اعتبارسنجی پیش‌فرض TLS بررسی می‌کند.
- انتظار دارد API خصوصی `/api/health` برای درخواست ناشناس 401 بدهد.
- وجود HSTS را بررسی می‌کند.
- هیچ اعتبارنامه‌ای نمی‌گیرد و هیچ secretی چاپ نمی‌کند.

اجرا:
`FX_DOMAIN=fx.example.com FX_EXPECTED_SERVER_IP=203.0.113.10 python3 scripts/cloud_external_preflight.py`

IP نمونه بالا مستنداتی است و باید با IP واقعی سرور جایگزین شود.

## ۱۰۰۴۳ — مسیر پذیرش staging و عملیات

فرمان‌های package.json برای host-prep، local preflight، external preflight و staging acceptance اضافه شدند. مسیر نهایی:
1. تهیه VM و دامنه توسط مالک.
2. اجرای host-prep روی Ubuntu 24.04.
3. تنظیم DNS و انتظار برای انتشار رکورد.
4. ساخت `.env` روی سرور با `scripts/bootstrap_cloud_env.py`.
5. عبور از `scripts/cloud_preflight.py`.
6. اجرای Compose و بررسی سلامت سرویس‌ها.
7. اجرای `scripts/cloud_external_preflight.py` از شبکه بیرونی.
8. اجرای `scripts/staging_acceptance.py` با اعتبارنامه‌ای که فقط از محیط امن تزریق شده باشد.
9. تمرین backup و restore و ثبت شواهد مالک.

## آزمون‌ها و محدودیت‌ها

- سه آزمون جدید برای preflight خارجی و guard اسکریپت میزبان اضافه شده‌اند.
- آزمون‌های شبکه‌ای در این بسته mock هستند؛ DNS/TLS واقعی این دامنه یا میزبان آزمایش نشده است.
- هیچ VM یا دامنه‌ای خریداری/ایجاد نشده، هیچ سروری provision نشده و Docker روی میزبان واقعی اجرا نشده است.
- پس از ساخت VM، اجرای واقعی دستورها و ثبت خروجی‌ها هنوز ضروری است.
- staging acceptance کامل هنوز نیازمند میزبان HTTPS و رمز مدیر است؛ credential نباید در چت یا ZIP ارسال شود.

## خط قرمزها

`deployment_allowed=false`، `execution_enabled=false`، `orders_sent=0`.
این محصول فقط تحلیل و هشدار می‌دهد؛ معامله خودکار انجام نمی‌دهد. تا زمان تأیید feed معتبر، خروجی باید WAIT بماند.
