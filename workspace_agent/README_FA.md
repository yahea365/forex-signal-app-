# ELIA FOREX RESEARCH AGENT — اجرای مستقل

این Worker سرویس جدا و قابل حذف است. چرخه پژوهش، دفتر SQLite و گزارش‌ها در Worker اجرا می‌شوند. معماری هدف چهار خروجی مستقل در سند ARCHITECTURE_V2_FA.md تعریف شده است؛ وضعیت فعلی هنوز همه آن قابلیت‌ها را پیاده‌سازی نکرده است و نباید با نسخه کامل اشتباه گرفته شود.

## معماری هدف
- قرارداد کامل چهار خروجی SCALP، SWING، MULTI_DAY و FUTURE_TURNING_POINT، تحلیل صرفاً اخبار HIGH-impact، معیارهای علمی و آزمون‌های پذیرش در `ARCHITECTURE_V2_FA.md` ثبت شده است.
- وضعیت فعلی: مدل AI مستقل و صفحه اختصاصی Workspace Agent هنوز تکمیل نشده‌اند؛ ارسال واقعی تلگرام نیز تا دریافت یک رویداد جدید end-to-end اثبات نشده است.

## اجرای ۲۴/۷
- Worker به‌صورت پیوسته اجرا می‌شود؛ فاصله پیش‌فرض چرخه‌ها ۶۰ ثانیه است؛ API اصلی ELIA QUANT نیز snapshot و تحلیل را به‌صورت خودکار و مستقل به‌روزرسانی می‌کند.
- خطای یک چرخه (از جمله اختلال تلگرام یا منبع داده) نباید حلقه را متوقف کند؛ خطا ثبت و چرخه بعدی تکرار می‌شود.
- SQLite روی Volume پایدار `/data` ذخیره می‌شود.
- پایش مستقل پژوهشی از API فقط با GET و فقط برای `/api/quant/research-agent/snapshot` و `/api/quant/research-agent/signals` انجام می‌شود.

## اتصال به موتور و دفتر سیگنال ELIA QUANT
- Worker مسیرهای GET محدود و read-only را می‌خواند: `/api/market-candles` و `/api/market-context` با توکن `X-Elia-Quant-Readonly`؛ و `/api/quant/research-agent/signals` با توکن مستقل `X-Elia-Research-Agent`. دریافت سیگنال فقط خواندن دفتر رویداد است و اسکن تازه یا POST اجرا نمی‌کند.
- موتور خودکار هشت‌هسته‌ای خود ELIA QUANT با تغییر snapshot اجرا می‌شود؛ Worker اسکن یا سفارش جدیدی اجرا نمی‌کند.
- مجوز Worker فقط به همین دو GET محدود است؛ هیچ POST، حساب، تنظیمات، MT4 یا endpoint سفارش در دسترس Worker نیست.
- شناسه هر رویداد در دفتر سیگنال با SQLite Outbox ذخیره می‌شود؛ ارسال ناموفق برای چرخه بعدی باقی می‌ماند و رویداد تکراری دوباره ارسال نمی‌شود.
- رابط برنامه، USD/JPY را در کارت‌های موتور و تاریخچه نمایش می‌دهد؛ اگر feed معتبر موجود نباشد، وضعیت WAIT/DATA_UNAVAILABLE می‌ماند.

## نمادها و محدودیت داده
- EURUSD و GBPUSD: از snapshot معتبر و read-only سرویس اصلی ELIA QUANT.
- USDJPY: در snapshot اصلی از مسیر مستقل قیمت/تاریخچه واقعی و با کنترل سه رقم اعشار و pip=0.01 دریافت می‌شود؛ اگر quote یا کندل معتبر نباشد، همان افق در WAIT می‌ماند. هیچ کندل مصنوعی یا قیمت حدسی مجاز نیست.
- هیچ قیمت یا کندل مصنوعی، منبع جایگزین تأییدنشده یا مقدار حدسی ساخته نمی‌شود.
- DXY و خبر فقط زمینه تحلیلی هستند؛ رأی مستقل یا veto سخت نیستند.

## موتورهای پژوهشی
- چهار slot تکنیکال: SCALP، SWING، MULTI_DAY و REVERSAL.
- مدل آماری AR(1) با جداسازی زمانی ۷۰/۳۰ و مقایسه با baseline بازده صفر.
- AI تا زمان وجود مدل نسخه‌دار و اعتبارسنجی مستقل غیرفعال است.
- DXY و NEWS/MACRO زمینه‌ای‌اند.
- خروجی این هشت slot در وضعیت RESEARCH_ONLY / OBSERVE_ONLY می‌ماند. این‌ها هشت مدل علمی تأییدشده یا تضمین نرخ برد نیستند.
- بک‌تست فقط وقتی اجرا می‌شود که هزینه رفت‌وبرگشت و سوآپ معتبر برای نماد فراهم شده باشد.

## ارسال تلگرام
- پیام تلگرام فقط برای رویداد سیگنال جدیدی که موتور موجود ELIA QUANT در دفتر برنامه ثبت کرده باشد ارسال می‌شود؛ گزارش تکراری یا WAIT پیام سیگنال تولید نمی‌کند.
- فاصله ارسال حداقل ۹۰۰ ثانیه است و گزارش‌های بدون تغییر deduplicate می‌شوند.
- خطای Telegram API به‌صورت خلاصه و بدون نمایش token ثبت می‌شود؛ خطای ارسال، چرخه پژوهش را از کار نمی‌اندازد.
- پیام شامل نماد، افق/موتور، جهت، ورود، حد ضرر، اهداف و توضیح اعتبار است. امتیاز فنی، احتمال برد کالیبره‌شده نیست.

## متغیرهای Railway

Worker:
- `ELIA_QUANT_READONLY_BASE_URL`: دامنه HTTPS سرویس ELIA QUANT staging که snapshot هر سه جفت‌ارز را ارائه می‌کند.
- `ELIA_QUANT_READONLY_TOKEN`: secret فقط‌خواندنی برای endpointهای GET مجاز.
- `ELIA_AGENT_DB_PATH=/data/elia_research.sqlite3`
- `ELIA_AGENT_INTERVAL_SECONDS=60`
- `ELIA_AGENT_REPORT_MIN_INTERVAL_SECONDS=900`
- `ELIA_AGENT_SIGNAL_SINK_ENABLED=true`
- `ELIA_QUANT_SIGNAL_SINK_URL=https://elia-98-api-production.up.railway.app/api/quant/research-agent/signals`
- `ELIA_AGENT_CARDS_SINK_ENABLED=true`
- `ELIA_QUANT_CARDS_SINK_URL=https://elia-98-api-production.up.railway.app/api/quant/research-agent/ingest`
- `ELIA_QUANT_CARDS_SINK_TOKEN`: secret مستقل برای ارسال کارت‌های پژوهشی؛ در سرویس API با نام `ELIA_RESEARCH_INGEST_TOKEN` تنظیم شود.
- `ELIA_QUANT_SIGNAL_SINK_TOKEN`: secret مستقل از token داده.
- `ELIA_AGENT_DRY_RUN=false` فقط پس از تکمیل آزمون‌های staging.
- `TELEGRAM_ENABLED=true`، `TELEGRAM_BOT_TOKEN` و `TELEGRAM_CHAT_ID` فقط در Railway Variables.

سرویس ELIA QUANT staging:
- `ELIA_RESEARCH_AGENT_AUTO_SCAN=true`: فقط در محیط staging، اسکن زمان‌بندی‌شده موجود موتور اصلی را هنگام startup فعال می‌کند؛ الگوریتم، قواعد سیگنال و اجرای سفارش تغییر نمی‌کنند.
- `ELIA_RESEARCH_AGENT_TOKEN`: همان secret مستقل که در Worker با نام `ELIA_QUANT_SIGNAL_SINK_TOKEN` تنظیم می‌شود.
- توکن فقط برای دو GET مسیر `/api/quant/research-agent/snapshot` و `/api/quant/research-agent/signals` معتبر است؛ هیچ دسترسی نوشتن یا سفارش ایجاد نمی‌کند.

توکن ingest کارت و توکن read-only/agent باید مستقل و محرمانه بمانند؛ آن‌ها را در Git، APK، فایل نمونه یا چت قرار ندهید. در این گردش‌کار، فقط محیط staging هدف است و هسته/سرویس production اصلی ELIA QUANT نباید تغییر کند.

## Railway Docker setup
- Service: `elia-forex-research-agent`
- Repository: `yahea365/forex-signal-app-`
- Root Directory: ریشه repository
- Builder: Dockerfile
- Dockerfile Path: `/workspace_agent/Dockerfile`
- Persistent Volume mount: `/data`
- Start: `python -m workspace_agent.cli run`

## اجرای دستی
```bash
python -m workspace_agent.cli once
python -m workspace_agent.cli status
python -m workspace_agent.cli run
```

## وضعیت علمی و مرزهای ایمنی
هیچ اتصال broker، MT4، VPS یا order placement وجود ندارد. اجرای خودکار معامله غیرفعال می‌ماند. عنوان METHOD-008 تا METHOD-012 حدس زده نمی‌شود و روش‌های نظری اثبات‌شده معرفی نمی‌شوند. پذیرش علمی هر روش به پنج gate ریاضی، آماری، OOS، زمانی و اقتصادی پس از spread/commission/slippage/swap و تأیید انسانی نیاز دارد.
