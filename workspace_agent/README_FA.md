# ELIA FOREX RESEARCH AGENT — اجرای مستقل

این Worker سرویس جدا و قابل حذف است. چرخه پژوهش، دفتر SQLite و گزارش‌ها در Worker اجرا می‌شوند. معماری هدف چهار خروجی مستقل در سند ARCHITECTURE_V2_FA.md تعریف شده است؛ وضعیت فعلی هنوز همه آن قابلیت‌ها را پیاده‌سازی نکرده است و نباید با نسخه کامل اشتباه گرفته شود.

## معماری هدف
- قرارداد کامل چهار خروجی SCALP، SWING، MULTI_DAY و FUTURE_TURNING_POINT، تحلیل صرفاً اخبار HIGH-impact، معیارهای علمی و آزمون‌های پذیرش در `ARCHITECTURE_V2_FA.md` ثبت شده است.
- وضعیت فعلی: صفحه مستقل Workspace Agent به رابط وب و Android اضافه شده و چهار کارت پژوهشی برای هر نماد ذخیره/نمایش داده می‌شوند. مدل AI پیش‌بینی‌کننده مستقل هنوز نسخه‌دار و اعتبارسنجی نشده است؛ ارسال واقعی تلگرام پس از فعال‌سازی تنظیمات staging و دریافت یک سیگنال ACTIVE جدید باید در لاگ چرخه end-to-end تأیید شود.

## اجرای ۲۴/۷
- Worker به‌صورت پیوسته اجرا می‌شود؛ فاصله پیش‌فرض چرخه‌ها ۶۰ ثانیه است؛ API اصلی ELIA QUANT نیز snapshot و تحلیل را به‌صورت خودکار و مستقل به‌روزرسانی می‌کند.
- خطای یک چرخه (از جمله اختلال تلگرام یا منبع داده) نباید حلقه را متوقف کند؛ خطا ثبت و چرخه بعدی تکرار می‌شود.
- SQLite روی Volume پایدار `/data` ذخیره می‌شود.
- Worker هر ۶۰ ثانیه داده‌های واقعی و معتبر سه نماد را از مسیرهای GET محدود `/api/market-candles` و `/api/market-context` می‌خواند، سپس مسیر POST محدود `/api/research-agent/scan` را برای اجرای تحلیل V4 موجود فراخوانی می‌کند؛ هیچ سفارش معاملاتی ثبت نمی‌کند.

## اتصال به موتور و دفتر سیگنال ELIA QUANT
- Worker مسیرهای GET محدود `/api/market-candles` و `/api/market-context` را با `X-Elia-Quant-Readonly` می‌خواند؛ مسیر POST `/api/research-agent/scan` با `X-Elia-Research-Agent` فقط تحلیل V4 موجود را اجرا و رویدادهای سیگنال را ثبت می‌کند؛ مسیر POST `/api/quant/research-agent/ingest` با `X-Elia-Research-Ingest` فقط چهار کارت پژوهشی را ذخیره می‌کند. هیچ‌یک مجوز سفارش یا معامله ندارد.
- Worker اسکن V4 موجود را هر چرخه فراخوانی می‌کند؛ منطق موتور و قواعد Meta-Controller تغییر نمی‌کنند و اجرای سفارش همچنان غیرفعال است.
- مجوزها جدا هستند: read-only برای دو GET بازار، service-token فقط برای POST اسکن V4، و ingest-token فقط برای POST ذخیره کارت‌ها. هیچ endpoint حساب، MT4 یا سفارش در دسترس Worker نیست.
- شناسه هر سیگنال در SQLite Outbox ذخیره می‌شود؛ ارسال ناموفق تا وقتی سیگنال در اسکن بعدی همچنان ACTIVE باشد تازه‌سازی می‌شود؛ اگر دیگر ACTIVE نباشد لغو می‌شود؛ رویداد تکراری پس از ارسال دوباره ارسال نمی‌شود.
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
- ارسال فقط هنگام وجود سیگنال ACTIVE جدید انجام می‌شود؛ حداکثر یک بسته در هر چرخه ۶۰ثانیه‌ای ارسال می‌شود و هر بسته حداکثر سه سیگنال دارد.
- خطای Telegram API به‌صورت خلاصه و بدون نمایش token ثبت می‌شود؛ خطای ارسال، چرخه پژوهش را از کار نمی‌اندازد.
- پیام شامل نماد، افق/موتور، جهت، ورود، حد ضرر، اهداف و توضیح اعتبار است. امتیاز فنی، احتمال برد کالیبره‌شده نیست.

## متغیرهای Railway

Worker:
- `ELIA_QUANT_READONLY_BASE_URL`: دامنه HTTPS سرویس ELIA QUANT staging که snapshot هر سه جفت‌ارز را ارائه می‌کند.
- `ELIA_QUANT_READONLY_TOKEN`: secret فقط‌خواندنی برای endpointهای GET مجاز.
- `ELIA_AGENT_DATABASE_PATH=/data/elia_research.sqlite3`
- `ELIA_AGENT_INTERVAL_SECONDS=60`
- `ELIA_AGENT_SIGNAL_SINK_ENABLED=true`
- `ELIA_QUANT_SIGNAL_SINK_URL=https://elia-quant-1-3-7-staging-production.up.railway.app/api/research-agent/scan`
- `ELIA_AGENT_CARDS_SINK_ENABLED=true`
- `ELIA_QUANT_CARDS_SINK_URL=https://elia-quant-1-3-7-staging-production.up.railway.app/api/quant/research-agent/ingest`
- `ELIA_QUANT_CARDS_SINK_TOKEN`: secret مستقل برای ارسال کارت‌های پژوهشی؛ در سرویس API با نام `ELIA_RESEARCH_INGEST_TOKEN` تنظیم شود.
- `ELIA_QUANT_SIGNAL_SINK_TOKEN`: secret مستقل از token داده.
- `ELIA_AGENT_DRY_RUN=false` فقط پس از آماده‌بودن مقصد staging و تنظیم Telegram.
- `TELEGRAM_ENABLED=true`، `TELEGRAM_BOT_TOKEN` و `TELEGRAM_CHAT_ID` فقط در Railway Variables.

سرویس ELIA QUANT staging:
- `ELIA_RESEARCH_AGENT_TOKEN`: همان secret مستقل که در Worker با نام `ELIA_QUANT_SIGNAL_SINK_TOKEN` تنظیم می‌شود.
- `ELIA_RESEARCH_AGENT_TOKEN`: با `ELIA_QUANT_SIGNAL_SINK_TOKEN` در Worker یکسان باشد و فقط POST اسکن V4 را مجاز می‌کند.
- `ELIA_RESEARCH_INGEST_TOKEN`: با `ELIA_QUANT_CARDS_SINK_TOKEN` در Worker یکسان باشد و فقط POST ذخیره کارت‌های پژوهشی را مجاز می‌کند.
- `ELIA_QUANT_READONLY_TOKEN`: با `ELIA_QUANT_READONLY_TOKEN` در Worker یکسان باشد و فقط دو GET داده بازار را مجاز می‌کند.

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


## اتصال واقعی به ELIA QUANT staging (تغییر مسیر API)

- داده و زمینه بازار از `GET /api/quant/research-agent/snapshot` دریافت می‌شود؛ Worker فقط از snapshot معتبر و cacheشده ELIA QUANT استفاده می‌کند.
- وضعیت سیگنال‌های موتور اصلی از `GET /api/quant/research-agent/signals` خوانده می‌شود؛ Worker اسکن عملیاتی را از راه API تحریک نمی‌کند و فقط `meta_decision.state=ACTIVE` را می‌پذیرد.
- هر دو مسیر با هدر محدود `X-Elia-Research-Agent` احراز هویت می‌شوند.
- کارت‌های مشاهده‌ای مستقل از مسیر `POST /api/quant/research-agent/ingest` با هدر جداگانه `X-Elia-Research-Ingest` ثبت می‌شوند و از `GET /api/quant/research-agent/cards` برای UI خوانده می‌شوند.
- کارت‌های Worker همیشه `RESEARCH_ONLY` و `OBSERVE_ONLY` هستند؛ فقط سیگنال ACTIVE موتور اصلی می‌تواند به کانال اعلان برود. هیچ مسیر سفارش یا اجرای خودکار وجود ندارد.
