# تکمیل پنج مرحله اصلی سرور ابری — ۱۰۰۵۶ تا ۱۰۰۶۰
تاریخ: ۶ دسامبر ۲۰۲۶

## خلاصه
این بسته پنج قابلیت عملیاتی را برای خارج‌کردن نسخه پشتیبان از میزبان، بازیابی آزمایشی مستقل، زمان‌بندی، ساخت شواهد و دروازه پذیرش نهایی اضافه می‌کند. این قابلیت‌ها در محیط محلی با mock و تست ساختاری بررسی شده‌اند؛ هیچ فضای ابری واقعی در دسترس محیط ساخت نبوده و هیچ آپلود یا TLS عمومی واقعی ادعا نمی‌شود.

## مرحله ۱۰۰۵۶ — انتشار off-host با rclone
- سرویس اختیاری `backup-runner` در Compose با profile مستقل `backup` اضافه شد.
- سرویس فقط volume پشتیبان را read-only می‌بیند، فایل پیکربندی rclone را read-only می‌گیرد، پورت منتشر نمی‌کند و capabilityها حذف شده‌اند.
- `scripts/run_cloud_offsite_backup.sh` ابتدا backup محلی SQLite و manifest را ایجاد/اعتبارسنجی می‌کند، سپس هر دو را به remote می‌فرستد، byte-check دانلودی (`rclone check --download`) و تطبیق manifest راه دور را انجام می‌دهد.
- رسید محلی فقط نام فایل، SHA-256 و نتیجه بررسی را ثبت می‌کند؛ آدرس remote و مقادیر محرمانه ثبت نمی‌شوند.

## مرحله ۱۰۰۵۷ — بازیابی از remote در مسیر قرنطینه
- `scripts/restore_cloud_offsite_backup.sh` فقط نام فایل با قالب مشخص را می‌پذیرد.
- فایل و manifest به مسیر `restore-drill-*` در volume پشتیبان دانلود می‌شوند.
- manifest و `PRAGMA integrity_check` بررسی می‌شوند.
- دیتابیس زنده جایگزین یا دست‌کاری نمی‌شود؛ خروجی یک نسخه قرنطینه‌شده برای بررسی است.

## مرحله ۱۰۰۵۸ — زمان‌بندی systemd
- واحدهای `deploy/systemd/fx-offsite-backup.service` و `.timer` اضافه شدند.
- زمان‌بندی روزانه 02:17 UTC با تأخیر تصادفی و `Persistent=true` است.
- سرویس شکست را در systemd ثبت می‌کند؛ اعلان به انسان یا PagerDuty/ایمیل در این بسته ادعا نشده است.

## مرحله ۱۰۰۵۹ — رسید و بسته شواهد بازیابی بحران
- `scripts/cloud_offsite_receipt.py` رسید backup/restore کم‌اطلاعات و با مجوز فایل 0600 می‌سازد.
- `scripts/cloud_offsite_evidence.py` تنها وقتی رسیدهای دو طرف برای همان فایل، manifest، checksum و عدم تغییر DB زنده را تأیید کنند، بسته شواهد hash-addressed می‌سازد.
- مقصد remote، رمزها و کلیدها در بسته شواهد قرار نمی‌گیرند.

## مرحله ۱۰۰۶۰ — دروازه نهایی سرور
- `scripts/cloud_final_acceptance_gate.py` تازگی شواهد، هش بسته، یکسان‌بودن artifact، backup/restore مستقل، staging بیرونی، پایش/هشدار و تأیید مالک را الزام می‌کند.
- خروجی مثبت فقط `READY_FOR_OWNER_REVIEW` است؛ این ابزار هرگز deploy یا معامله را فعال نمی‌کند.
- تا وقتی شواهد بیرونی واقعی فراهم نشده‌اند، نتیجه باید `BLOCKED` باشد.

## راه‌اندازی مالک — نیازمند حساب/میزبان واقعی
۱. rclone را روی میزبان نصب و remote را با `rclone config` تنظیم کنید؛ credentialها فقط در `/etc/fx-market-analyst/rclone/rclone.conf` بمانند.
۲. پوشه را با `install -d -o root -g 10001 -m 0750 /etc/fx-market-analyst/rclone` بسازید؛ فایل پیکربندی را `root:10001` و mode `0440` قرار دهید. هرگز این فایل را به ZIP یا Git اضافه نکنید.
۳. فایل `/etc/fx-market-analyst/offsite-backup.env` را با مالک root و mode `0600` بسازید و فقط این متغیر غیرمحرمانه را قرار دهید: `FX_OFFSITE_REMOTE=remote-name:fx-market-analyst/production`.
۴. سرویس را در مسیر `/opt/fx-market-analyst` نصب کنید و واحدهای systemd را در `/etc/systemd/system/` کپی کنید؛ سپس `systemctl daemon-reload` و `systemctl enable --now fx-offsite-backup.timer` را اجرا کنید.
۵. اجرای دستی: `systemctl start fx-offsite-backup.service` و مشاهده نتیجه با `journalctl -u fx-offsite-backup.service`.
۶. برای تمرین بازیابی، نام دقیق backup را از volume بگیرید و با `FX_OFFSITE_REMOTE=... FX_BACKUP_NAME=fx-app-YYYYMMDDTHHMMSSZ.sqlite3 bash scripts/restore_cloud_offsite_backup.sh` اجرا کنید. فایل در مسیر قرنطینه می‌ماند.
۷. رسیدهای `*.offsite-backup.json` و `*.offsite-restore.json` را به محیطی امن منتقل و با `cloud_offsite_evidence.py` بسته شواهد بسازید؛ سپس سند staging/monitoring/owner را به دروازه نهایی بدهید.

## محدودیت‌ها و عدم ادعا
- هنوز ماشین مجازی، حساب object storage، remote rclone، دامنه و secret manager پروژه به محیط ساخت متصل نشده‌اند؛ upload/restore واقعی off-host اجرا نشده است.
- این پیاده‌سازی یک مقصد rclone سازگار را می‌پذیرد؛ نسخه‌بندی/immutability/object-lock باید در provider انتخابی و با حساب مالک فعال و آزمایش شود.
- فایل‌های backup و رسیدهای محلی داخل volume هم‌میزبان هستند؛ در برابر نابودی کامل میزبان، فقط کپی remote محافظت می‌کند.
- زمان‌بندی systemd به نصب روی میزبان نیاز دارد؛ در این محیط فعال نشده است.
- اعلان on-call واقعی، بازیابی در VM مستقل، RPO/RTO اندازه‌گیری‌شده، DNS/TLS عمومی و staging بیرونی هنوز تأیید نشده‌اند.
- محصول هنوز آماده انتشار عمومی/استفاده معاملاتی نیست؛ داده Provider واقعی، DXY/اخبار، Bid/Ask مستقل، Android APK و دستگاه واقعی نیازمند پذیرش جداگانه‌اند.

## نتایج آزمون محلی
- baseline قبل از این بسته: ۱۱۱۸ passed و ۶ subtests passed.
- ۸ آزمون اختصاصی جدید برای مسیر offsite، restore، receipt، evidence و gate.
- نتیجه کل پس از تغییر: ۱۱۲۶ passed و ۶ subtests passed.
- compileall، bash -n، parse YAML و آزمون ساختاری Compose موفق.
- هیچ درخواست شبکه/آپلود واقعی انجام نشده است.

## خط قرمزها
`execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.
