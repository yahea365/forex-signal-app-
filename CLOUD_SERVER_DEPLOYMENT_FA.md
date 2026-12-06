# بسته استقرار سرور ابری — راه‌اندازی تک‌نمونه‌ای امن

تاریخ بسته: ۶ دسامبر ۲۰۲۶  
دامنه کار: آماده‌سازی کامل کد و بسته استقرار سرور ابری برای یک نمونه (single replica)؛ نه ادعای ایجاد حساب ابری یا انتشار عمومی.

## معماری تحویل‌شده

- `fx-app`: سرویس FastAPI موجود در Docker، فقط در شبکه خصوصی Docker و روی پورت داخلی 8765.
- `caddy`: reverse proxy عمومی روی 80/443 با TLS خودکار؛ گواهی و داده ACME در volume پایدار Caddy.
- `fx_app_data`: volume پایدار SQLite و نشست‌های قابل ابطال.
- شبکه `app_private` از بیرون قابل دسترسی نیست؛ تنها Caddy به آن متصل است.
- برنامه با کاربر غیرریشه، root filesystem فقط‌خواندنی، `cap_drop: ALL`، `no-new-privileges` و log rotation اجرا می‌شود.
- یک replica و یک process برنامه الزام معماری فعلی است؛ state اسکن/قیمت در حافظه است و session store فعلی SQLite محلی است. چند replica یا autoscaling مجاز نیست.

## فایل‌های جدید

- `docker-compose.cloud.yml`
- `deploy/cloud/Caddyfile`
- `scripts/bootstrap_cloud_env.py`
- `scripts/cloud_preflight.py`
- `scripts/cloud_db_backup.py`
- `CLOUD_SERVER_DEPLOYMENT_FA.md`
- `CLOUD_SERVER_OWNER_RUNBOOK_FA.md`
- `test_cloud_deployment_package.py`

## آماده‌سازی روی سرور مالک

پیش‌نیاز میزبان: Linux پشتیبانی‌شده، Docker Engine و Docker Compose plugin، دامنه واقعی، دسترسی DNS، پورت‌های ورودی 80/443، فضای دیسک پایدار و روش backup خارج از سرور.

1. ZIP را روی سرور امن استخراج کنید.
2. رکورد DNS دامنه را به IP عمومی سرور متصل کنید.
3. در ریشه پروژه اجرا کنید: `python3 scripts/bootstrap_cloud_env.py`؛ دامنه و نام مدیر را وارد کنید. فایل `.env` با مجوز 600 و رمز تصادفی مدیر ساخته می‌شود. رمز فقط یک‌بار چاپ می‌شود؛ آن را در password manager ذخیره کنید.
4. خروجی پیش‌بررسی را بخوانید: `python3 scripts/cloud_preflight.py`. این مرحله تا زمانی که Docker و `.env` حاضر نباشند BLOCKED خواهد بود.
5. اجرا: `docker compose -f docker-compose.cloud.yml up -d --build`.
6. وضعیت: `docker compose -f docker-compose.cloud.yml ps` و `docker compose -f docker-compose.cloud.yml logs --tail=100 fx-app caddy`.
7. پس از فعال‌شدن TLS، آزمون بیرونی را اجرا کنید:
   `FX_STAGING_URL=https://YOUR_DOMAIN FX_ADMIN_USERNAME=... FX_ADMIN_PASSWORD=... python3 scripts/staging_acceptance.py`
   رمز را در shell history یا command line قرار ندهید؛ آن را از محیط امن/secret manager تزریق کنید.

## کلیدهای Provider

کلیدهای `TIINGO_API_TOKEN`، `REALMARKETAPI_KEY` و `FC_API_KEY` در کلاینت یا ZIP قرار نمی‌گیرند. برای اتصال زنده، مالک باید کلیدهای مجاز را مستقیماً در secret manager میزبان قرار دهد. فایل `.env` محلی صرفاً برای bootstrap تک‌سرور است و باید فقط برای کاربر مدیر خواندنی باشد؛ در محیط سازمانی secret manager ترجیح دارد. کلید خالی یعنی منبع آماده نیست و خروجی تحلیل باید WAIT بماند.

## Backup و بازیابی

Backup آنلاین SQLite داخل کانتینر:

`docker compose -f docker-compose.cloud.yml exec -T fx-app python scripts/cloud_db_backup.py /var/lib/fxapp-backups/fx-app-$(date -u +%Y%m%dT%H%M%SZ).sqlite3`

مسیر backup باید volume یا mount جداگانه و ترجیحاً مقصد خارج از میزبان باشد؛ این مسیر روی volume جداگانه `fx_backup_data` قرار دارد؛ برای تاب‌آوری در برابر خرابی میزبان، backup را به مقصد خارج از میزبان نیز کپی کنید. اعتبار backup:

`docker compose -f docker-compose.cloud.yml exec -T fx-app python scripts/cloud_db_backup.py /PATH/TO/BACKUP.sqlite3 --verify`

بازیابی فقط در پنجره نگهداری: سرویس را متوقف کنید، فایل backup تأییدشده را جایگزین فایل DB در volume کنید، مالکیت فایل را به UID 10001 بدهید و سرویس را دوباره اجرا کنید. قبل از restore از DB فعلی backup بگیرید. تمرین restore روی میزبان واقعی الزامی است.

## دروازه‌های امنیتی و محدودیت‌ها

- `deployment_allowed=false`، `execution_enabled=false` و `orders_sent=0` ثابت می‌مانند.
- فقط Caddy پورت عمومی دارد؛ پورت 8765 روی host publish نمی‌شود.
- endpointهای خصوصی نیازمند Bearer هستند؛ TLS در reverse proxy خاتمه می‌یابد.
- سرویس تک‌نمونه‌ای است. وضعیت اسکن و snapshot بازار حافظه‌ای است و پس از restart پاک می‌شود؛ نشست‌ها و فایل DB روی volume باقی می‌مانند.
- این نسخه PostgreSQL/Redis، چند replica، HA، autoscaling یا failover بین منطقه‌ای ندارد؛ افزودن آن‌ها نیازمند بازطراحی تراکنشی state و session است.
- DNS، صدور گواهی واقعی، firewall میزبان، Docker build، اجرای container، backup/restore بیرونی و staging در این محیط اجرا نشده‌اند.
- وجود Dockerfile و Compose به معنی سرور ابری خریداری/ایجادشده نیست. برای provision واقعی به حساب/مجوز cloud و دامنه مالک نیاز است.
- API صرفاً تحلیل و هشدار است؛ هیچ سفارش معاملاتی ارسال نمی‌کند.
