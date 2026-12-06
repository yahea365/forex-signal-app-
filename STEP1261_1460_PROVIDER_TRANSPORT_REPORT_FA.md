# گزارش مراحل ۱۲۶۱ تا ۱۴۶۰ — قرارداد Transport و پذیرش چندمنبعی
تاریخ: ۶ دسامبر ۲۰۲۶

## دامنه واقعی این بسته
این بسته چهار محور ۵۰ مرحله‌ای را در قالب یک ماژول قراردادی آفلاین و آزمون‌های خودکار پیاده‌سازی می‌کند. شماره‌گذاری، به معنی ۲۰۰ قابلیت مستقل یا اتصال زنده نیست.

### ۱۲۶۱ تا ۱۳۱۰ — قرارداد Connector/Transport
- تعریف پاسخ استاندارد Transport و تزریق وابستگی؛ بدون Transport تزریق‌شده هیچ درخواست شبکه‌ای انجام نمی‌شود.
- فقط GET، مقصد HTTPS، میزبان allowlist، بدون userinfo/پورت غیرمجاز/fragment و بدون credential در query.
- timeout محدود، سقف اندازه پاسخ، پذیرش پاسخ JSON object/list و رد پاسخ نامعتبر.

### ۱۳۱۱ تا ۱۳۶۰ — Retry و مدیریت خطا
- Retry محدود با backoff نمایی و سقف تأخیر.
- retry فقط برای timeout و statusهای موقت مشخص؛ خطاهای 4xx غیرقابل‌تکرار.
- متن exception و credential در خروجی افشا نمی‌شود.

### ۱۳۶۱ تا ۱۴۱۰ — Provenance و Clock Skew
- fingerprint قطعی SHA-256 برای payload canonical.
- ثبت provider/source/time و اندازه payload؛ احراز هویت و استقلال منبع صریحاً تأییدنشده می‌ماند.
- سنجش اختلاف ساعت با tolerance محدود؛ نتیجه خارج از حد WAIT.

### ۱۴۱۱ تا ۱۴۶۰ — تطبیق چندمنبعی و قرارداد پذیرش
- تطبیق ۲ تا ۵ quote با منبع یکتا، Bid/Ask معتبر و انحراف midpoint برحسب bps.
- منبع تکراری، بازار crossed، مقدار boolean/non-finite و outlier رد می‌شوند.
- PASS تطبیق عددی به معنی استقلال یا اعتبارسنجی هویت منابع نیست.

## آزمون‌ها
- پیش از تغییر: ۸۳۷ passed و ۶ subtests passed.
- پس از تغییر: ۸۸۸ passed و ۶ subtests passed.
- آزمون جدید: ۵۱ مورد.
- Python compileall: موفق.
- JavaScript node --check: اگر فایل app/static/app.js موجود باشد اجرا شد؛ این فرمان در این بسته خطایی گزارش نکرد.

## محدودیت‌ها و موارد انجام‌نشده
- هیچ API واقعی فراخوانی نشد؛ هیچ کلید یا secret واقعی وارد پروژه/ZIP نشد.
- TLS واقعی، certificate pinning، staging، اعتبارسنجی token، feed مستقل و reconciliation روی quote زنده هنوز انجام نشده‌اند.
- این ماژول قرارداد transport است و به‌تنهایی به معنای اتصال providerهای کنونی نیست.
- APK بومی، Push واقعی و آزمایش دستگاه Android انجام نشده‌اند.
- برای اجرای live بعدی باید میزبان‌های رسمی هر provider، secret manager امن، محیط staging و مجوز اپراتور فراهم باشد.

## خط قرمزها
`execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.
