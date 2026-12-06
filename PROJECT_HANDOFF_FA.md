# تحویل پروژه — وضعیت معتبر ۶ دسامبر ۲۰۲۶

## هدف محصول
اپلیکیشن Android برای تحلیل درخواستی و هشدار EUR/USD و GBP/USD؛ کاربر اسکن را دستی فعال/متوقف می‌کند. این محصول ربات معامله‌گر نیست و هیچ سفارشی به بروکر نمی‌فرستد.

## آخرین نسخه
نسخه پایه مراحل ۱۰۰۲۷ تا ۱۰۰۳۰ دریافت و بررسی شد؛ بسته جدید مراحل ۱۰۰۳۱ تا ۱۰۰۴۰ روی همان سورس ساخته شد.

## آخرین خروجی
`forex_project_cloud_server_10031-10040_2026-12-06.zip`

## وضعیت مراحل سرور ابری
- Compose دو سرویسه FastAPI/Caddy و شبکه خصوصی ساخته شد؛ پورت 8765 عمومی نیست.
- volumeهای پایدار DB، backup و Caddy تعریف شدند.
- hardening کانتینر و TLS reverse proxy پیکربندی شد.
- ابزار bootstrap env، cloud preflight، SQLite backup/verify و runbook مالک اضافه شدند.
- آزمون‌ها: ۱۰۹۲ passed و ۶ subtests passed؛ پنج تست جدید Cloud موفق.
- **سرور آنلاین provision/deploy نشده است.** Docker/Compose در محیط ساخت نیست و دامنه/IP/اکانت Cloud و DNS مالک در اختیار نیست. TLS عمومی و آزمون staging بیرونی انجام نشده‌اند.
- استقرار فعلی تک‌نمونه‌ای است؛ snapshot و state اسکن حافظه‌ای‌اند و پس از restart پاک می‌شوند. برای چند replica بازطراحی storage لازم است.

## راه‌اندازی توسط مالک
۱. `CLOUD_SERVER_DEPLOYMENT_FA.md` و `CLOUD_SERVER_OWNER_RUNBOOK_FA.md` را بخوان.
۲. DNS دامنه را به IP سرور متصل و Docker Engine/Compose را نصب کن.
۳. `python3 scripts/bootstrap_cloud_env.py` را اجرا کن؛ رمز مدیر را در password manager نگه دار.
۴. `python3 scripts/cloud_preflight.py` را اجرا کن.
۵. `docker compose -f docker-compose.cloud.yml up -d --build` را اجرا کن.
۶. پس از TLS، `scripts/staging_acceptance.py` را از بیرون سرور اجرا و backup/restore واقعی را تمرین کن.

## Android و داده بازار
APK بومی هنوز ساخته/نصب نشده؛ Gradle/SDK و دستگاه واقعی نیاز است. Providerهای واقعی، DXY، اخبار، Bid/Ask مستقل، Push/FCM و forward-paper مستقل هنوز پذیرش عملی ندارند.

## خط قرمزهای دائمی
`execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`. داده ناقص، کهنه، نامعتبر یا زمینه ناشناخته => WAIT. هیچ معامله خودکار اضافه نشود.

## آخرین نسخه سرور ابری — مراحل ۱۰۰۴۱ تا ۱۰۰۴۳
- ورودی: `forex_project_cloud_server_10031-10040_2026-12-06.zip`.
- اسکریپت نصب Docker/Compose و فایروال برای Ubuntu 24.04 در `scripts/provision_ubuntu_cloud_host.sh` اضافه شد؛ پورت 8765 بسته است.
- `scripts/cloud_external_preflight.py` برای DNS، تطبیق IP، TCP، TLS، پاسخ 401 و HSTS اضافه شد.
- فرمان‌های npm برای host-prep، preflight و staging اضافه شدند.
- گزارش و راهنمای فارسی: `STEP10041_10043_CLOUD_LAST_MILE_REPORT_FA.md` و `CLOUD_SERVER_LAST_MILE_STEPS10041_10043_FA.md`.
- این نسخه هنوز سرور آنلاین ندارد؛ VM/دامنه باید توسط مالک تهیه شود و preflight بیرونی واقعی پس از deploy اجرا شود.

## آخرین نسخه سرور ابری — مراحل ۱۰۰۴۴ تا ۱۰۰۴۶
- ورودی: `forex_project_cloud_lastmile_10041-10043_2026-12-06.zip`.
- `scripts/cloud_ops_monitor.py`: پایش Docker Compose، تک‌نمونه‌بودن، سلامت سرویس‌ها، مجوز فایل env، فضای دیسک و دو endpoint عمومی.
- `scripts/cloud_backup_retention.py`: backup اتمیک SQLite با integrity check و نگهداری حداقل دو نسخه؛ فقط backupهای معتبر قدیمی prune می‌شوند.
- `scripts/cloud_release_evidence_gate.py`: ارزیابی تازگی شواهد ۲۴ ساعته، preflight بیرونی، staging، backup/restore و تأیید مالک؛ فقط `READY_FOR_OWNER_REVIEW` می‌دهد.
- شش آزمون جدید؛ کل آزمون‌ها ۱۱۰۱ passed و ۶ subtests passed.
- اجرای واقعی سرور هنوز انجام نشده است. VM/دامنه، DNS/TLS عمومی، Docker میزبان، backup خارج از میزبان و restore drill نیازمند زیرساخت و دسترسی مالک هستند.
- ثابت‌های ایمنی: `execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.

## آخرین نسخه — مراحل ۱۰۰۴۷ تا ۱۰۰۴۹
- ورودی: `forex_project_cloud_operations_10044-10046_2026-12-06.zip`.
- محدودسازی sliding-window برای عملیات POST پرهزینه اضافه شد؛ شروع اسکن، اسکن فوری و snapshot سهمیه‌های مستقل دارند.
- پاسخ محدودسازی 429 با Retry-After است؛ limiter حافظه محدود دارد و هنگام پرشدن fail-closed عمل می‌کند.
- limiter process-local است؛ برای معماری چندنمونه‌ای باید به storage مشترک اتمیک منتقل شود.
- آزمون کل پروژه: ۱۱۰۸ passed و ۶ subtests passed.
- استقرار واقعی ابری، TLS عمومی و آزمون VM انجام نشده‌اند؛ به زیرساخت و حساب مالک نیاز دارند.
- ثابت‌های ایمنی: `execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.

## آخرین نسخه — مراحل ۱۰۰۵۰ تا ۱۰۰۵۲
- ورودی: `forex_project_cloud_security_10047-10049_2026-12-06.zip`.
- limiter اتمیک SQLite پایدار به مسیر ابری اضافه شد؛ Compose آن را روی volume ماندگار تنظیم می‌کند. در حالت توسعه، limiter حافظه‌ای قبلی باقی است.
- endpoint metrics عملیاتی فقط شمارش ۲۴ ساعته را نمایش می‌دهد و شناسه peer خام را افشا نمی‌کند.
- اسکریپت `scripts/cloud_restore_drill.py` backup موقت و اعتبارسنجی integrity/restore را بدون دست‌کاری دیتابیس اصلی انجام می‌دهد.
- آزمون کل پروژه: ۱۱۱۳ passed و ۶ subtests passed؛ compileall، JS checks و Compose structural checks موفق.
- محدودیت: تک‌نمونه‌ای؛ SQLite روی volume محلی برای چند replica یا NFS تأیید نشده است. اجرای واقعی Docker/VM، DNS/TLS عمومی و backup off-host هنوز انجام نشده‌اند.
- خط قرمزها: `execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.


## آخرین وضعیت — مراحل ۱۰۰۵۳ تا ۱۰۰۵۵ (۶ دسامبر ۲۰۲۶)
- ورودی: نسخه مراحل ۱۰۰۵۰ تا ۱۰۰۵۲؛ baseline آزمون‌ها ۱۱۱۳ passed و ۶ subtests passed.
- ۱۰۰۵۳: `scripts/cloud_restore_drill.py` اکنون restore واقعی به دیتابیس scratch جداگانه انجام می‌دهد؛ integrity، schema fingerprint، row counts و عدم تغییر منبع را بررسی می‌کند.
- ۱۰۰۵۴: `scripts/cloud_backup_manifest.py` مانیفست SHA-256 اتمیک با مجوز 0600 می‌سازد و دست‌کاری فایل، metadata mismatch و symlink را رد می‌کند.
- ۱۰۰۵۵: چرخه retention مانیفست را تولید می‌کند و فقط backup قدیمی دارای SQLite integrity و checksum معتبر را حذف می‌کند؛ فایل‌های legacy بدون مانیفست حفظ می‌شوند.
- پنج آزمون اختصاصی جدید اضافه شد؛ نتیجه نهایی پس از اجرای کامل suite در گزارش تحویل ثبت شده است.
- محدودیت: این‌ها آزمون‌های محلی هستند؛ off-host backup، restore روی VM staging و RPO/RTO واقعی هنوز اثبات نشده‌اند. سرور ابری واقعی همچنان نیازمند VM، دامنه و دسترسی مالک است.
- گزارش: `STEP10053_10055_CLOUD_RECOVERY_REPORT_FA.md`؛ راهنما: `CLOUD_BACKUP_INTEGRITY_AND_RESTORE_FA.md`.
- ثابت‌های ایمنی: `execution_enabled=false`، `deployment_allowed=false`، `orders_sent=0`.

## آخرین نسخه — مراحل ۱۰۰۵۶ تا ۱۰۰۶۰ (Off-host DR و دروازه نهایی)
- ورودی: `forex_project_cloud_recovery_10053-10055_2026-12-06.zip`.
- ۱۰۰۵۶: سرویس profile شده `backup-runner` با rclone، آپلود backup+manifest، byte check دانلودی و تطبیق manifest؛ credential فقط در فایل config خارج از repo.
- ۱۰۰۵۷: بازیابی offsite به مسیر `restore-drill-*` در volume پشتیبان و بررسی manifest/SQLite؛ دیتابیس زنده هرگز overwrite نمی‌شود.
- ۱۰۰۵۸: systemd service/timer روزانه UTC با Persistent و ثبت خطا در journal.
- ۱۰۰۵۹: رسیدهای redacted و بسته شواهد دارای SHA-256.
- ۱۰۰۶۰: دروازه fail-closed؛ حتی PASS فقط `READY_FOR_OWNER_REVIEW` می‌دهد و deployment را فعال نمی‌کند.
- فایل‌های اصلی: `scripts/cloud_offsite_backup.py`, `scripts/cloud_offsite_receipt.py`, `scripts/cloud_offsite_evidence.py`, `scripts/cloud_final_acceptance_gate.py`, `scripts/run_cloud_offsite_backup.sh`, `scripts/restore_cloud_offsite_backup.sh`, `deploy/systemd/fx-offsite-backup.*`.
- آزمون کامل: ۱۱۲۶ passed و ۶ subtests passed؛ ۸ تست اختصاصی جدید؛ compileall، shell syntax، YAML parse و Compose structural checks موفق.
- هنوز هیچ میزبان/remote واقعی در دسترس نبود؛ پس offsite upload/restore، systemd activation، DNS/TLS عمومی، staging بیرونی و alert delivery واقعی انجام نشده‌اند.
- راهنمای مالک: `CLOUD_OFFSITE_OWNER_SETUP_FA.md` و گزارش: `CLOUD_OFFSITE_DR_COMPLETION_STEPS10056_10060_FA.md`.
- همچنان APK واقعی، Provider live، DXY/news، Bid/Ask مستقل، Push و آزمون دستگاه واقعی باقی‌اند.
- خط قرمزها: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.


## آماده‌سازی ساخت APK با GitHub Actions
- گردش‌کار `.github/workflows/android-debug-apk.yml` اضافه شده تا روی runner لینوکس Gradle 8.9 و Android SDK 35 را آماده کند، asset آفلاین را بسازد، APK debug را ممیزی کند و Artifact بدهد.
- کل suite پس از تغییرات: ۱۱۲۶ passed و ۶ subtests passed؛ ممیزی ایستا ۱۶/۱۶.
- محیط محلی فاقد Gradle/SDK/Build Tools است؛ APK هنوز ساخته نشده و نصب دستگاه واقعی انجام نشده است.
- اجرای workflow نیازمند بارگذاری ZIP در GitHub و اجرای Actions توسط مالک است. خروجی فعلی فقط پوسته آفلاین است و بازار زنده ندارد.
- جزئیات: `ANDROID_APK_DELIVERY_STATUS_FA.md` و `ANDROID_APK_CLOUD_BUILD_FA.md`.
