# مراحل ۱۰۰۴۴ تا ۱۰۰۴۶ — پایش، پشتیبان‌گیری و دروازه شواهد سرور ابری
تاریخ: ۶ دسامبر ۲۰۲۶

## ۱۰۰۴۴ — پایش عملیاتی امن
فایل `scripts/cloud_ops_monitor.py` وضعیت Docker Compose، وجود دقیق دو سرویس مورد انتظار، تک‌نمونه‌بودن، running بودن سرویس‌ها، مجوز فایل `.env`، فضای آزاد دیسک، پاسخ عمومی `/readyz` و رد دسترسی ناشناس به `/api/health` را بررسی می‌کند. خروجی فقط وضعیت و کد HTTP را نشان می‌دهد و هیچ secret یا بدنه پاسخ را چاپ نمی‌کند. این پایش در صورت نبود Docker یا URL عمومی fail-closed است.

اجرا روی میزبان واقعی:
`FX_PUBLIC_BASE_URL=https://YOUR_DOMAIN python3 scripts/cloud_ops_monitor.py`

## ۱۰۰۴۵ — چرخش نسخه‌های پشتیبان
فایل `scripts/cloud_backup_retention.py` از SQLite online backup استفاده می‌کند، فایل موقت می‌سازد، integrity را بررسی می‌کند، سپس به‌صورت atomic نام نهایی می‌دهد و مجوز فایل را 600 می‌کند. فقط backupهای معتبر با الگوی نام مشخص و قدیمی‌تر از سقف retention حذف می‌شوند. حداقل دو نسخه نگه داشته می‌شود. فایل‌های ناشناخته، symlinkها و backupهای خراب حذف نمی‌شوند.

اجرا:
`python3 scripts/cloud_backup_retention.py /var/lib/fxapp-backups --keep 14`

این ابزار backup خارج از میزبان یا restore کامل سرویس را جایگزین نمی‌کند؛ کپی off-host و تمرین restore روی میزبان واقعی همچنان لازم است.

## ۱۰۰۴۶ — دروازه تجمیع شواهد پذیرش
فایل `scripts/cloud_release_evidence_gate.py` یک سند JSON شواهد را بررسی می‌کند: پایش عملیاتی، preflight بیرونی، پذیرش امن staging، اعتبار backup، تمرین restore، تازگی ۲۴ ساعته و ثبت تأیید مالک. تنها در صورت تکمیل همه موارد خروجی `READY_FOR_OWNER_REVIEW` می‌دهد. این ابزار هیچ deployی انجام نمی‌دهد و `deployment_allowed=false` را ثابت نگه می‌دارد.

نمونه ساختار سند در `deploy/cloud/cloud_release_evidence.example.json` قرار دارد. فقط نتایج واقعی میزبان را وارد کنید؛ مقدارهای نمونه عمداً وضعیت موفق را جعل نمی‌کنند.

## آزمون‌ها
شش آزمون جدید برای retention، integrity، حداقل نگهداری، تازگی شواهد، تأیید مالک و رفتار fail-closed پایش افزوده شد. آزمون‌ها محلی و mock هستند و جای اجرای واقعی روی VM را نمی‌گیرند.

## وضعیت بیرونی
در زمان ساخت این بسته VM، دامنه، DNS، Docker میزبان، TLS عمومی، backup خارجی و restore واقعی در دسترس نبودند؛ بنابراین این مراحل به معنی آنلاین‌شدن سرور نیستند. خروجی مجاز فقط `READY_FOR_OWNER_REVIEW` است و انتشار همچنان نیازمند تصمیم صریح مالک است.

## خط قرمزها
`deployment_allowed=false`، `execution_enabled=false`، `orders_sent=0`. محصول فقط تحلیل و هشدار می‌دهد.
