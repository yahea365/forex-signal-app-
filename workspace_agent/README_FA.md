# ELIA FOREX RESEARCH AGENT — اجرای مستقل و staging

این Worker سرویس مستقل و قابل حذف است. سرویس اصلی ELIA QUANT از طریق سه مسیر محدود و موجود در quant_lab API داده و سیگنال را در اختیار آن می‌گذارد؛ هیچ تغییر یا بازنویسی هسته اصلی لازم نیست.

## دامنه پایش
- EURUSD، GBPUSD و USDJPY.
- بازه‌های M5، M15، H1، H4 و D1؛ فقط کندل‌های بسته و معتبر.
- هر چرخه به‌صورت پیش‌فرض هر ۶۰ ثانیه اجرا می‌شود.
- داده‌ها از snapshot پیوسته و اعتبارسنجی‌شده ELIA QUANT دریافت می‌شوند؛ منبع مستقل یا کندل مصنوعی جایگزین نمی‌شود.
- DXY و فقط اخبار/شاخص‌های اقتصادی با Impact=HIGH وارد تحلیل می‌شوند.
- داده ناقص، قدیمی یا نامعتبر به WAIT/UNKNOWN تبدیل می‌شود.
- USDJPY با pip=0.01 و کنترل محدوده قیمت جداگانه بررسی می‌شود.

## خروجی‌ها
- چهار کارت مستقل برای هر نماد: SCALP، SWING، MULTI_DAY و FUTURE_TURNING_POINT؛ مجموعاً ۱۲ کارت.
- هشت slot موتور پژوهشی: چهار تحلیل تکنیکال، مدل آماری baseline، AI غیرفعال تا زمان ارائه مدل نسخه‌دار و اعتبارسنجی‌شده، DXY زمینه‌ای و اخبار/ماکرو زمینه‌ای.
- کارت‌های پژوهشی همیشه RESEARCH_ONLY / OBSERVE_ONLY هستند و به‌تنهایی سیگنال ورود محسوب نمی‌شوند.
- سیگنال معاملاتی فقط از تحلیل خودکار موجود ELIA QUANT دریافت می‌شود؛ Worker اسکن یا معامله جداگانه‌ای را تحریک نمی‌کند.
- فقط وضعیت صریح ACTIVE با ورود، حد ضرر و هدف معتبر وارد صف اعلان می‌شود.
- سیگنال‌های WATCHLIST، WAIT، REJECTED، داده ناقص و داده قدیمی هرگز به‌عنوان سیگنال قطعی ارسال نمی‌شوند.
- امتیاز فنی، احتمال آماری برد نیست. هیچ درصد برد تضمین نمی‌شود.

## اتصال‌های محدود API فعال quant_lab
1. GET /api/quant/research-agent/snapshot با هدر X-Elia-Quant-Readonly؛ snapshot شامل کندل‌های تأییدشده سه نماد، DXY و اخبار است.
2. GET /api/quant/research-agent/signals با هدر X-Elia-Research-Agent؛ توکن اختصاصی ELIA_QUANT_SIGNAL_SINK_TOKEN باید با ELIA_RESEARCH_AGENT_TOKEN سرویس API یکسان باشد. این مسیر فقط تحلیل خودکار و سیگنال‌های فعلی ELIA QUANT را می‌خواند.
3. POST /api/quant/research-agent/ingest با هدر X-Elia-Research-Ingest؛ فقط ۱۲ کارت پژوهشی را در فایل مستقل ثبت می‌کند.
4. GET /api/quant/research-agent/cards برای نمایش کارت‌های ذخیره‌شده در نرم‌افزار.

توکن‌های read-only، signal و ingest مستقل هستند و فقط در Railway Variables نگهداری می‌شوند. هیچ توکنی به رابط کاربر یا گزارش لاگ وارد نمی‌شود.

## تاریخچه و عملکرد مستقل Workspace

- دفتر تاریخچه Workspace فقط از `facts.candidate` کارت‌هایی تغذیه می‌شود که همین Worker تولید کرده است؛ `active_signals` و رویدادهای پل ELIA QUANT وارد آن نمی‌شوند.
- شناسه اصلی `candidate_id` حفظ می‌شود و هر رکورد با `workspace_project_id` و `source=WORKSPACE_AGENT` مشخص است؛ درج مجدد همان شناسه رکورد تکراری نمی‌سازد.
- کارت پس از ۳ دقیقه از فهرست جاری کنار می‌رود و در صفحه «تاریخچه Workspace» نمایش داده می‌شود. انتقال به تاریخچه بررسی کندل را متوقف نمی‌کند.
- بررسی TP1/TP2/TP3 و SL روی کندل‌های بسته و معتبر انجام می‌شود؛ زمان هر برخورد جداگانه ثبت می‌شود. برخورد هم‌زمان TP و SL در یک کندل «مبهم» می‌ماند و ترتیب ساختگی ندارد.
- انقضا فقط وقتی ثبت می‌شود که خود سیگنال `expires_at_ms` یا `valid_until_ms` صریح داشته باشد و آخرین کندل معتبر از آن زمان عبور کرده باشد.
- گزارش عملکرد فقط رکوردهای Workspace با `performance_eligible=true` و `validation_state=APPROVED/VALIDATED` را می‌شمارد؛ RESEARCH_ONLY، نظری، آزمایشی، ردشده و سیگنال‌های پل ELIA QUANT حذف می‌شوند.
- اگر هیچ خروجی واجد شرایط وجود نداشته باشد، درصد موفقیت «ناموجود» نمایش داده می‌شود، نه صفر ساختگی. TOUCHهای OHLC معیار لمس سطح هستند و اجرای واقعی، اسپرد، لغزش و کمیسیون را اثبات نمی‌کنند.

## Telegram و جلوگیری از پیام تکراری
- ارسال تلگرام فقط برای سیگنال ACTIVE موتور اصلی ELIA QUANT انجام می‌شود، نه کارت‌های پژوهشی.
- شناسه پایدار signal_id در SQLite Outbox ذخیره می‌شود؛ یک شناسه پس از ارسال دوباره ارسال نمی‌شود.
- اگر ارسال موقتاً شکست بخورد، سیگنال تا زمانی که در snapshot بعدی ACTIVE بماند در صف retry می‌ماند؛ با خروج از ACTIVE صف لغو می‌شود.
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
- ELIA_QUANT_READONLY_BASE_URL: origin دامنه HTTPS سرویس ELIA QUANT staging، بدون path.
- ELIA_QUANT_READONLY_TOKEN: متناظر با ELIA_QUANT_READONLY_TOKEN سرویس API؛ فقط GET snapshot.
- ELIA_AGENT_DB_PATH=/data/elia_research.sqlite3
- ELIA_AGENT_INTERVAL_SECONDS=60
- ELIA_AGENT_SIGNAL_SINK_ENABLED=true
- ELIA_QUANT_SIGNAL_SINK_URL=https://elia-quant-1-3-7-staging-production.up.railway.app/api/quant/research-agent/signals
- ELIA_QUANT_SIGNAL_SINK_TOKEN دیگر مصرف نمی‌شود؛ دریافت سیگنال از همان ELIA_QUANT_READONLY_TOKEN استفاده می‌کند، چون API این توکن را فقط برای GET snapshot و GET signals می‌پذیرد.
- ELIA_AGENT_CARDS_SINK_ENABLED=true
- ELIA_QUANT_CARDS_SINK_URL=https://elia-quant-1-3-7-staging-production.up.railway.app/api/quant/research-agent/ingest
- ELIA_QUANT_CARDS_SINK_TOKEN: متناظر با ELIA_RESEARCH_INGEST_TOKEN سرویس API؛ فقط POST کارت.
- ELIA_AGENT_DRY_RUN=false فقط برای اجرای آزمایشی اعلان پس از تأیید اتصال.
- TELEGRAM_ENABLED=true، TELEGRAM_BOT_TOKEN و TELEGRAM_CHAT_ID فقط در Railway Variables.

## متغیرهای سرویس ELIA QUANT staging
- ELIA_QUANT_READONLY_TOKEN: توکن GET snapshot.
- ELIA_QUANT_READONLY_TOKEN: توکن مشترک دو مسیر GET snapshot و GET signals؛ هیچ مجوز POST یا سفارش ندارد.
- ELIA_RESEARCH_INGEST_TOKEN: توکن اختصاصی POST کارت.
- FX_DEPLOYMENT_MODE و host/origin allowlist مطابق تنظیمات staging حفظ می‌شوند.

## محدودیت‌ها و پذیرش
- معامله خودکار، broker API، MT4، VPS و order placement در این Worker وجود ندارد.
- USDJPY در نبود quote یا کندل معتبر در وضعیت DATA_UNAVAILABLE/WAIT می‌ماند.
- خبر و DXY نقش زمینه‌ای دارند؛ رأی سخت برای حذف سیگنال نیستند.
- مدل AI تا زمان artifact نسخه‌دار، آزمون خارج از نمونه و کالیبراسیون معتبر غیرفعال است.
- پذیرش هر روش پژوهشی به gateهای ریاضی، آماری، OOS، زمانی و اقتصادی پس از spread/commission/slippage/swap نیاز دارد.
- METHOD-008 تا METHOD-012 حدس زده نمی‌شوند و روش نظری، پیاده‌سازی یا اثبات‌شده معرفی نمی‌شود.
- اجرای خودکار معامله همیشه خاموش می‌ماند.

## اجرای دستی
python -m workspace_agent.cli once
python -m workspace_agent.cli status
python -m workspace_agent.cli run


## لایه جدید هوش بازار چندتایم‌فریمی

ماژول مستقل `market_intelligence.py` پس از دریافت داده هر سه نماد، یک‌بار روی کل snapshot اجرا می‌شود و:
- EMA20/50/200، RSI14، ATR14، ADX14، MACD، Bollinger z-score، Donchian breakout، ساختار کندل و pivotهای تأییدشده را برای تایم‌فریم‌های موجود محاسبه می‌کند.
- هم‌جهتی ساختار روند M15/H1/H4/D1 را بدون پرکردن تایم‌فریم مفقود گزارش می‌کند.
- همبستگی بازده EURUSD/GBPUSD/USDJPY را فقط با timestampهای مشترک محاسبه می‌کند.
- پوشش DXY و خبر/شاخص High-impact را گزارش می‌کند و فیدهای متصل‌نشده را UNKNOWN می‌گذارد.
- خروجی‌ها در دفتر پژوهشی ذخیره و در گزارش چرخه خلاصه می‌شوند؛ هیچ رأی سخت یا مجوز معامله ایجاد نمی‌کنند.

## دامنه واقعی دسترسی داده

در نسخه فعلی، ورودی چرخه همان snapshot read-only موجود ELIA QUANT است. نمونه Dukascopy M1 Bid/Ask یک‌روزه برای هر سه نماد با موفقیت audit شده، اما تاریخچه کامل M1/M5 چندساله هنوز به چرخه Worker متصل نشده است. منبع DXY و رویدادهای HIGH فقط در صورت حضور و اعتبار در snapshot مصرف می‌شوند. نرخ‌های اوراق، نرخ‌های سیاستی، implied volatility، positioning، sentiment، order-flow و اجرای واقعی بروکر فعلاً feed متصل‌شده ندارند و به‌صورت NOT_CONNECTED ثبت می‌شوند.

Workspace چهار کارت پژوهشی و نامزدهای اولیه را از داده خودش می‌سازد، اما این نامزدها با قواعد محدود EMA/RSI/ATR و امتیازدهی اکتشافی ساخته می‌شوند؛ آن‌ها هنوز سامانه تحلیل جامع یا استراتژی سودآور تأییدشده نیستند. خروجی مستقل چهار خانواده باید در مراحل بعد با فرضیه‌های قابل آزمون، M1/M5 واقعی، زمینه تاریخی اخبار/شاخص‌ها، آزمایش‌های موازی و گیت‌های OOS توسعه یابد.

مشخصات معماری هدف و فهرست مدل‌ها/علوم قابل بررسی در `docs/WORKSPACE_AUTONOMOUS_MARKET_ANALYST_ARCHITECTURE_FA.md` ثبت شده است.
