# ELIA FOREX RESEARCH AGENT — اجرای مستقل

این Worker مستقل و قابل حذف است؛ هیچ فایل اجرایی هسته ELIA QUANT، مسیرهای API، سیگنال‌ها یا منطق معامله را تغییر نمی‌دهد.

## قابلیت‌های پیاده‌سازی‌شده در این شاخه
- اجرای مستقل به‌صورت Worker زمان‌بندی‌شده؛ فاصله پیش‌فرض ۵ دقیقه و حداقل ۶۰ ثانیه.
- اتصال فقط‌خواندنی با HTTP GET به دو endpoint مجاز ELIA QUANT: `/api/market-candles` برای EURUSD/GBPUSD و `/api/market-context` برای DXY و اخبار/ماکرو.
- ارسال secret فقط در header اختصاصی `X-Elia-Quant-Readonly`؛ هیچ endpoint نوشتنی، snapshot ingest، scan، account یا order API فراخوانی نمی‌شود.
- اعتبارسنجی HTTPS، نماد، تایم‌فریم، timestamp صعودی، OHLC، تعداد کندل و کامل‌بودن کندل.
- هشت slot مستقل: چهار تحلیل تکنیکال (scalp/swing/multi-day/reversal)، مدل آماری AR(1) با ارزیابی زمانی ۷۰/۳۰، AI غیرفعال تا مدل معتبر، DXY context و news/macro context.
- ذخیره پایدار SQLite برای runها، کندل‌ها، نتایج موتور و گزارش‌ها.
- گزارش پژوهشی و آداپتور تلگرام. ارسال به‌صورت پیش‌فرض خاموش است.
- هیچ اتصال broker، MT4، VPS یا order placement وجود ندارد. همه خروجی‌ها OBSERVE_ONLY / RESEARCH_ONLY هستند.

## محدودیت داده
API فعلی ELIA QUANT فقط EURUSD و GBPUSD را از `/api/market-candles` ارائه می‌کند. USDJPY از این مسیر پشتیبانی نمی‌شود و در این Agent عمداً مسدود است. DXY و خبر از پاسخ `/api/market-context` دریافت می‌شوند؛ کیفیت، تازگی و مجوز منبع ثالث همچنان باید در محیط واقعی کنترل شوند. اگر endpoint یا provider معتبر در دسترس نباشد، خطا ثبت می‌شود و داده ساختگی یا جایگزینی نماد وجود ندارد.

## راه‌اندازی مستقل در Railway
یک سرویس Worker جدید از همین repository بسازید؛ سرویس اصلی ELIA QUANT را تغییر ندهید:
- Root Directory: ریشه repository
- Builder: Dockerfile
- Dockerfile Path: `/workspace_agent/Dockerfile`
- Persistent Volume: مسیر mount برابر `/data`
- Start Command داخل Dockerfile: `python -m workspace_agent.cli run`

متغیرهای Worker:
- `ELIA_QUANT_READONLY_BASE_URL`: دامنه HTTPS سرویس ELIA QUANT.
- `ELIA_QUANT_READONLY_TOKEN`: secret مشترک فقط‌خواندنی.
- `ELIA_AGENT_DB_PATH=/data/elia_research.sqlite3`
- `ELIA_AGENT_INTERVAL_SECONDS=300`\n- `ELIA_AGENT_REPORT_MIN_INTERVAL_SECONDS=900` (گزارش تغییرکرده حداکثر هر ۱۵ دقیقه؛ خروجی تکراری ارسال نمی‌شود)
- `ELIA_AGENT_DRY_RUN=true`
- `TELEGRAM_ENABLED=false`
- `TELEGRAM_BOT_TOKEN` و `TELEGRAM_CHAT_ID` فقط در صورت آماده‌شدن ارسال گزارش؛ secrets فقط در Railway Variables.

در سرویس ELIA QUANT باید همان مقدار تصادفی قوی برای `ELIA_QUANT_READONLY_TOKEN` تعریف شود. در Worker نیز همان مقدار را به‌عنوان `ELIA_QUANT_READONLY_TOKEN` قرار دهید. این مقدار را در Git، APK، فایل نمونه یا چت قرار ندهید. پل فقط‌خواندنی در ELIA 98 API باید با PR مستقل فعال شود؛ پس از ادغام، فقط GET روی `/api/market-candles` و `/api/market-context` با این token مجاز است.

## اجرای دستی
```bash
python -m workspace_agent.cli once
python -m workspace_agent.cli status
python -m workspace_agent.cli run
```

## راه‌اندازی امن
1. ابتدا Worker را با `ELIA_AGENT_DRY_RUN=true` اجرا کنید.
2. پس از اولین run، SQLite و لاگ‌ها را بررسی کنید؛ باید تعداد run، کندل و نتایج موتور ثبت شده باشد.
3. اگر خطای 401 دریافت شد، فقط وجود و یکسان‌بودن secret در دو سرویس را بررسی کنید؛ secret را برای هیچ‌کس ارسال نکنید.
4. پس از تأیید مالک، ارسال تلگرام را با `TELEGRAM_ENABLED=true` و `ELIA_AGENT_DRY_RUN=false` فعال کنید و دریافت واقعی پیام را در چت مقصد تأیید کنید.
5. این تنظیمات فقط گزارش پژوهشی می‌فرستد؛ هیچ سفارش معاملاتی ساخته نمی‌شود.

## وضعیت علمی
این نسخه موتورهای مشاهده‌گر و آمار توصیفی را اجرا می‌کند، نه هشت مدل علمی تأییدشده. موتور AI تا ارائه مدل نسخه‌دار و ارزیابی خارج از نمونه پیکربندی نمی‌شود. هیچ عنوانی برای METHOD-008 تا METHOD-012 حدس زده نشده و هیچ روش نظری اثبات‌شده معرفی نمی‌شود. پذیرش علمی نیازمند پنج gate ریاضی، آماری، OOS، زمانی و اقتصادی پس از هزینه‌ها و تأیید انسانی است.
