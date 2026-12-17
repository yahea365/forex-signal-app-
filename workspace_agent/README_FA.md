# ELIA FOREX RESEARCH AGENT — اجرای مستقل و staging

این Worker سرویس مستقل و قابل حذف است. سرویس اصلی ELIA QUANT فقط از مسیرهای محدود و مشخص به آن داده می‌دهد؛ هیچ تغییری در قواعد موتور اصلی، حساب‌ها، تنظیمات یا اجرای سفارش لازم نیست.

## دامنه پایش
- EURUSD، GBPUSD و USDJPY.
- بازه‌های M5، M15، H1، H4 و D1؛ فقط کندل‌های بسته و معتبر.
- هر چرخه به‌صورت پیش‌فرض هر ۶۰ ثانیه اجرا می‌شود.
- داده قیمت از GET /api/market-candles و زمینه DXY/اخبار از GET /api/market-context سرویس staging ELIA QUANT خوانده می‌شود.
- اخبار و شاخص‌های اقتصادی فقط با Impact=HIGH وارد تحلیل می‌شوند. داده ناقص یا قدیمی به WAIT/UNKNOWN تبدیل می‌شود؛ هیچ کندل یا قیمت مصنوعی ساخته نمی‌شود.
- USDJPY با pip=0.01 و کنترل محدوده قیمت جداگانه بررسی می‌شود.

## خروجی‌ها
- چهار کارت مستقل: SCALP، SWING، MULTI_DAY و FUTURE_TURNING_POINT.
- هشت slot موتور پژوهشی: چهار تحلیل تکنیکال، مدل آماری baseline، AI غیرفعال تا زمان ارائه مدل نسخه‌دار و اعتبارسنجی‌شده، DXY زمینه‌ای و اخبار/ماکرو زمینه‌ای.
- کارت‌های پژوهشی همیشه RESEARCH_ONLY / OBSERVE_ONLY هستند و به‌تنهایی سیگنال ورود محسوب نمی‌شوند.
- سیگنال‌های معاملاتی فقط از موتور موجود ELIA QUANT V4 دریافت می‌شوند؛ فقط وضعیت صریح ACTIVE با ورود، حد ضرر و هدف معتبر وارد صف اعلان می‌شود.
- سیگنال‌های WATCHLIST، WAIT، REJECTED، داده ناقص و داده قدیمی هرگز به‌عنوان سیگنال قطعی ارسال نمی‌شوند.
- امتیاز فنی، احتمال آماری برد نیست. هیچ درصد برد تضمین نمی‌شود.

## اتصال‌های محدود API
1. GET /api/market-candles?symbol=...&timeframe=... با هدر X-Elia-Quant-Readonly؛ فقط EURUSD/GBPUSD/USDJPY و فقط M5/M15/H1/H4/D1.
2. GET /api/market-context با همان توکن read-only؛ فقط زمینه DXY و خبر/تقویم.
3. POST /api/research-agent/scan با هدر X-Elia-Research-Agent؛ تنها مجوز این توکن اجرای اسکن V4 موجود و ثبت رویداد سیگنال است. این مسیر هیچ مجوز حساب، بروکر یا سفارش ندارد.
4. POST /api/quant/research-agent/ingest با هدر X-Elia-Research-Ingest؛ تنها مجوز این توکن ثبت کارت‌های پژوهشی در دفتر جداگانه است.
5. رابط ELIA QUANT می‌تواند کارت‌های ذخیره‌شده را از GET /api/quant/research-agent/cards بخواند.

هر توکن باید مستقل، محرمانه و فقط در Railway Variables تنظیم شود. توکن read-only نباید جای توکن اسکن یا ingest استفاده شود.

## Telegram و جلوگیری از پیام تکراری
- ارسال تلگرام فقط برای سیگنال ACTIVE موتور اصلی ELIA QUANT انجام می‌شود، نه کارت‌های پژوهشی.
- شناسه پایدار signal_id در SQLite Outbox ذخیره می‌شود؛ یک شناسه پس از ارسال دوباره ارسال نمی‌شود.
- اگر ارسال موقتاً شکست بخورد، سیگنال تا زمانی که در اسکن بعدی ACTIVE بماند در صف retry می‌ماند؛ با خروج از ACTIVE صف لغو می‌شود.
- ارسال تنها با TELEGRAM_ENABLED=true و ELIA_AGENT_DRY_RUN=false فعال می‌شود.
- خطاهای Telegram بدون افشای token ثبت می‌شوند. نبود سیگنال تازه به معنی عدم ارسال پیام سیگنال است.

## Railway
- Project: passionate-serenity
- Service: elia-forex-research-agent
- Repository: yahea365/forex-signal-app-
- Branch: feature/elia-forex-research-agent-staging-20261217
- Dockerfile: /workspace_agent/Dockerfile
- Volume: /data
- Start command: python -m workspace_agent.cli run
- SQLite پایدار: /data/elia_research.sqlite3

## متغیرهای Worker
- ELIA_QUANT_READONLY_BASE_URL: فقط origin دامنه HTTPS سرویس ELIA QUANT staging، بدون path.
- ELIA_QUANT_READONLY_TOKEN: توکن GETهای read-only؛ متناظر با ELIA_QUANT_READONLY_TOKEN سرویس API.
- ELIA_AGENT_DB_PATH=/data/elia_research.sqlite3
- ELIA_AGENT_INTERVAL_SECONDS=60
- ELIA_AGENT_SIGNAL_SINK_ENABLED=true
- ELIA_QUANT_SIGNAL_SINK_URL=https://elia-quant-1-3-7-staging-production.up.railway.app/api/research-agent/scan
- ELIA_QUANT_SIGNAL_SINK_TOKEN: متناظر با ELIA_RESEARCH_AGENT_TOKEN سرویس API؛ فقط POST اسکن.
- ELIA_AGENT_CARDS_SINK_ENABLED=true
- ELIA_QUANT_CARDS_SINK_URL=https://elia-quant-1-3-7-staging-production.up.railway.app/api/quant/research-agent/ingest
- ELIA_QUANT_CARDS_SINK_TOKEN: متناظر با ELIA_RESEARCH_INGEST_TOKEN سرویس API؛ فقط POST کارت.
- ELIA_AGENT_DRY_RUN=false فقط پس از تأیید end-to-end در staging.
- TELEGRAM_ENABLED=true، TELEGRAM_BOT_TOKEN و TELEGRAM_CHAT_ID فقط در Railway Variables.

## متغیرهای سرویس ELIA QUANT staging
- ELIA_QUANT_READONLY_TOKEN: توکن GET بازار.
- ELIA_RESEARCH_AGENT_TOKEN: توکن POST اسکن.
- ELIA_RESEARCH_INGEST_TOKEN: توکن POST کارت.
- FX_DEPLOYMENT_MODE=production و FX_ALLOWED_HOSTS/FX_ALLOWED_ORIGINS مطابق دامنه Railway.

## محدودیت‌ها و پذیرش
- معامله خودکار، broker API، MT4، VPS و order placement در این Worker وجود ندارد.
- USDJPY در نبود quote یا کندل معتبر در وضعیت DATA_UNAVAILABLE/WAIT می‌ماند.
- هیچ خبر یا پیش‌بینی به‌تنهایی hard veto برای موتور اصلی نیست؛ نقش آن زمینه‌ای است.
- مدل AI تا زمان artifact نسخه‌دار، آزمون خارج از نمونه و کالیبراسیون معتبر غیرفعال است.
- پذیرش هر روش پژوهشی به gateهای ریاضی، آماری، OOS، زمانی و اقتصادی پس از spread/commission/slippage/swap نیاز دارد.
- METHOD-008 تا METHOD-012 حدس زده نمی‌شوند و روش نظری، پیاده‌سازی یا اثبات‌شده معرفی نمی‌شود.
- اجرای خودکار معامله همیشه خاموش می‌ماند.

## اجرای دستی
python -m workspace_agent.cli once
python -m workspace_agent.cli status
python -m workspace_agent.cli run
