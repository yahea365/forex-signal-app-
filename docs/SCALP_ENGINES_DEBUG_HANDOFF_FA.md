# بسته تحویل ایرادیابی موتورهای اسکالپ ELIA QUANT

تاریخ تهیه: 2026-12-17  
مخزن: https://github.com/yahea365/forex-signal-app-  
شاخه: `work/eu-gu-strengths-from-usdjpy-baseline`  
PR: #149 — Draft / Open / Not merged  
Base: `baseline/elia-quant-1.4.1-approved-20261213`  
Head هنگام تهیه: `0d5b6265321ca4a5ba5801ecec23e671dc5a0249`

> این سند برای بررسی مستقل کد است. هیچ‌یک از موتورهای پژوهشی این سند تأییدشده برای معامله واقعی نیستند. execution_enabled=false باقی می‌ماند. تغییر در baseline، سرور اصلی، Railway و APK انجام نشده است.

## 1. تفکیک معماری — دو مجموعه متفاوت

### A) موتور اسکالپ کلاسیک / Shadow Scalp Engine
- فایل اصلی: `app/quant_lab/scalping.py` (794 خط؛ حدود 39.2 KB)
- تست‌ها: `tests/test_quant_scalping.py`
- ورودی: snapshot شامل quotes، کندل‌های M15/H1، تقویم خبر و وضعیت مدل‌های پیش‌بینی
- کلاس تصمیم‌گیر: `ScalpDecisionEngine`
- مدیریت چرخه سیگنال آزمایشی: `ScalpTracker`
- بک‌تست داخلی: `ScalpBacktest`
- کنترل کیفیت مدل: `ScalpModelGate`
- ثبت رویداد: `ScalpLogger`
- خروجی فقط مشاوره‌ای/آزمایشی است؛ هیچ سفارش بروکری ارسال نمی‌کند و نباید موتورهای اصلی را veto کند.

### B) Overlay پژوهشی اختصاصی EURUSD/GBPUSD در PR #149
- فایل اصلی: `app/quant_lab/eu_gu_research_overlay.py`
- تست‌ها: `tests/test_eu_gu_research_overlay.py`
- اتصال read-only: `app/elia_v3_adapter.py`
- replay مستقیم: `scripts/replay_eu_gu_overlay.py`
- تست replay: `tests/test_eu_gu_direct_replay.py`
- گزارش نتایج: `docs/PR149_EU_GU_DIRECT_WALKFORWARD_AUDIT_FA.md`
- این overlay با ScalpDecisionEngine یکی نیست و خروجی آن در وضعیت RESEARCH_ONLY جدا از سیگنال‌های عملیاتی نگه داشته می‌شود.

## 2. کد منبع کامل — لینک مستقیم برای متخصص

همه لینک‌ها به همان شاخه ایزوله اشاره دارند؛ فایل‌ها را می‌توان از GitHub باز کرد یا Raw دریافت کرد:

- Scalp engine کامل: https://github.com/yahea365/forex-signal-app-/blob/work/eu-gu-strengths-from-usdjpy-baseline/app/quant_lab/scalping.py
- Scalp engine خام: https://raw.githubusercontent.com/yahea365/forex-signal-app-/work/eu-gu-strengths-from-usdjpy-baseline/app/quant_lab/scalping.py
- تست‌های Scalp: https://github.com/yahea365/forex-signal-app-/blob/work/eu-gu-strengths-from-usdjpy-baseline/tests/test_quant_scalping.py
- Overlay EURUSD/GBPUSD: https://github.com/yahea365/forex-signal-app-/blob/work/eu-gu-strengths-from-usdjpy-baseline/app/quant_lab/eu_gu_research_overlay.py
- تست‌های Overlay: https://github.com/yahea365/forex-signal-app-/blob/work/eu-gu-strengths-from-usdjpy-baseline/tests/test_eu_gu_research_overlay.py
- Adapter اتصال: https://github.com/yahea365/forex-signal-app-/blob/work/eu-gu-strengths-from-usdjpy-baseline/app/elia_v3_adapter.py
- Runner بک‌تست مستقیم: https://github.com/yahea365/forex-signal-app-/blob/work/eu-gu-strengths-from-usdjpy-baseline/scripts/replay_eu_gu_overlay.py
- تست‌های Runner: https://github.com/yahea365/forex-signal-app-/blob/work/eu-gu-strengths-from-usdjpy-baseline/tests/test_eu_gu_direct_replay.py
- گزارش replay: https://github.com/yahea365/forex-signal-app-/blob/work/eu-gu-strengths-from-usdjpy-baseline/docs/PR149_EU_GU_DIRECT_WALKFORWARD_AUDIT_FA.md

## 3. مشخصات ScalpDecisionEngine

### نمادها و تایم‌فریم
- enabled_pairs پیش‌فرض: EURUSD، GBPUSD، USDJPY
- تایم‌فریم‌ها: M15 و H1
- حداقل تاریخچه: 200 کندل M15 و 100 کندل H1
- حداکثر نسبت داده نامعتبر/NaN: 1%
- حداکثر gap مجاز M15: 30 دقیقه؛ H1: حداکثر 120 دقیقه
- ترتیب timestamp باید صعودی و بدون duplicate باشد؛ OHLC باید معتبر و مثبت باشد.

### فیلترهای ورود
- سشن ثابت UTC: 06:00 تا قبل از 20:00
- فقط خبر High-impact برای ارزهای همان جفت‌ارز بررسی می‌شود.
- blackout پیش از انتشار خبر: 30 دقیقه؛ خبر منتشرشده به‌تنهایی blackout ایجاد نمی‌کند.
- حداکثر spread: 1.5 pip
- حداقل TP / spread: چهار برابر
- ATR(14) در M15؛ percentile با lookback=200 و محدوده مجاز 5 تا 95
- هم‌جهتی روند H1: EMA20 بالاتر از EMA50 برای BUY و پایین‌تر برای SELL
- خروجی مدل باید سه کلاس DOWN/FLAT/UP معتبر و نرمال‌شده داشته باشد؛ احتمال دودویی UP به‌تنهایی کافی نیست.
- حداقل احتمال جهت: 0.56؛ FLAT اگر غالب یا مساوی بیشترین کلاس باشد، NO_TRADE.
- حداقل confirmation: یک مورد از M15 EMA alignment، توافق امتیاز موتور پایه، یا volume spike بیش از 1.2 برابر میانگین 20 کندل.

### حد سود و ضرر
- TP = clamp(1.2 × ATR M15، بین 5 تا 12 pip)
- SL = clamp(1.0 × ATR M15، بین 4.5 تا 8 pip)
- حداقل TP/SL = 1.0
- حداقل TP/spread = 4.0
- ورود BUY با ASK و SELL با BID
- pip size جفت‌های غیر JPY برابر 0.0001 و JPY برابر 0.01

### Shadow lifecycle
- سقف همزمان پیش‌فرض: 3 کاندید
- حداکثر یک کاندید هم‌جهت برای هر pair
- Break-even پس از MFE برابر 3 pip
- trailing از MFE برابر 6 pip با فاصله 2 pip
- timeout: 90 دقیقه
- ذخیره پایدار JSON در `ELIA_QUANT_SCALP_STATE`؛ پیش‌فرض `/data/elia_quant_scalp.json`
- حداکثر 2000 معامله بسته‌شده نگهداری می‌شود.
- JSONL audit log در `ELIA_QUANT_SCALP_LOG`؛ پیش‌فرض `/data/logs/scalp.jsonl`

## 4. مدل‌های پیش‌بینی مورد استفاده در Scalp

- خروجی قابل استفاده فقط از مدل‌های فهرست‌شده در `verified_models` و دارای state=READY پذیرفته می‌شود.
- CNN-BiLSTM و XGBoost هرکدام مستقل بررسی می‌شوند؛ مدل نامعتبر یا sibling نامعتبر وارد میانگین نمی‌شود.
- خروجی سه احتمال DOWN/FLAT/UP باید هر کدام در [0,1] باشند و مجموعشان در محدوده خطای 0.03 از 1 قرار گیرد.
- میانگین فقط روی اعضای verified + READY انجام می‌شود.
- وضعیت کلی aggregate مدل به‌تنهایی ملاک نیست؛ یک عضو معتبر READY می‌تواند استفاده شود، حتی اگر عضو دیگر WAIT باشد.
- نبود احتمال معتبر مساوی NO_TRADE برای این scalp overlay است، نه veto برای موتورهای اصلی.

## 5. ScalpBacktest و ScalpModelGate — نکته‌های حساس

ScalpBacktest:
- فقط DataFrame احتمالات timestamped با سه ستون DOWN/FLAT/UP را می‌پذیرد.
- سیگنال‌ها با ترتیب زمانی و بدون هم‌پوشانی معاملات (next_free) بررسی می‌شوند.
- برخورد هم‌زمان SL و TP در یک کندل به‌صورت محافظه‌کارانه SL محسوب می‌شود.
- spread ورودی به شکل half-spread اطراف mid اعمال می‌شود.
- commission و slippage به‌صورت round-trip از caller دریافت می‌شوند.
- اگر commission_pips یا slippage_pips برابر None باشد، gross metrics حفظ می‌شوند ولی net metrics برابر None/UNAVAILABLE هستند؛ هزینه گمشده صفر فرض نمی‌شود.
- stop gap-through در بک‌تست با بدترِ stop price و executable-side open پر می‌شود؛ fill خوش‌بینانه روی stop ثابت گزارش نمی‌شود.
- منطق backtest فعلی روی OHLC mid با spread ثابت تقریبی است؛ با replay واقعی Bid/Ask و spread متغیر یکسان نیست.

ScalpModelGate:
- حداقل OOS=500
- Brier حداکثر 0.18
- AUC حداقل 0.58
- حداقل 100 نمونه از هر کلاس
- positive_class_rate فقط برای توصیف توازن label گزارش می‌شود؛ نه نرخ برد است و نه شرط پذیرش مدل. حداقل نمونه در هر کلاس، مشکل عدم‌توازن شدید را کنترل می‌کند.
- فقط آرایه OOS زمانی از قبل آماده‌شده می‌پذیرد؛ random split انجام نمی‌دهد.
- ROC-AUC با رتبه‌بندی Mann–Whitney و tie-average در NumPy محاسبه می‌شود؛ به نصب اختیاری scikit-learn وابسته نیست.

## 6. مشخصات چهار موتور Overlay در EURUSD/GBPUSD

Pair config:
- EURUSD: pip=0.0001، precision=5، activation threshold=0.24، carry formula=ECB_MINUS_FED
- GBPUSD: pip=0.0001، precision=5، activation threshold=0.26، carry formula=BOE_MINUS_FED
- session zones: Europe/London و America/New_York با DST از ZoneInfo
- quote باید bid/ask معتبر و تازه (حداکثر 90 ثانیه) باشد.

### BREAKOUT
- فقط H1 بسته‌شده.
- close آخرین H1 باید از high/low بیست H1 کامل قبلی عبور کند.
- score: +0.8 یا -0.8؛ cycle خروجی SWING.
- در gap/تاریخچه ناکافی unavailable.

### MOMENTUM
- ATR واقعی و مثبت در M15 و H1؛ هیچ epsilon fallback ندارد.
- حرکت H1: تغییر close طی چهار فاصله کندلی تقسیم بر 2×ATR(H1)
- حرکت M15: تغییر close طی هشت فاصله کندلی تقسیم بر 2×ATR(M15)
- score = clamp(0.45×H1_move + 0.55×M15_move, -1, +1)
- cycle خروجی SCALP.

### SESSION_BREAKOUT
- محدوده محلی 08:00 تا 17:00 در لندن و نیویورک، با DST.
- در هم‌پوشانی، اشتراک واقعی دو پنجره استفاده می‌شود.
- حداقل 9 کندل بسته M15؛ آخرین کندل trigger است و از محاسبه range قبلی حذف می‌شود.
- close آخرین کندل بسته باید از high/low محدوده قبلی عبور کند.
- score: +0.75 یا -0.75؛ cycle خروجی SCALP.

### CARRY
- EURUSD: نرخ ECB منهای FED؛ GBPUSD: BOE منهای FED.
- داده باید source، formula، status=VALIDATED و timestamp تازه حداکثر 24 ساعت داشته باشد.
- score=clamp(rate differential / 5, -0.35, +0.35)
- فقط macro context غیرجهت‌دار است؛ هیچ BUY/SELL تولید نمی‌کند.
- بدون feed معتبر، UNAVAILABLE.

### ساخت candidate / risk fallback
- stop distance = max(1.5×ATR، 3 pip)
- target distance = max(1.35×stop distance، 4 pip)
- سه TP در ضرایب 1.0، 1.7 و 2.4 از target distance
- expiry: SCALP=240 دقیقه، SWING=1440 دقیقه، MULTI_DAY=5 روز
- این risk fallback صراحتاً RESEARCH / NOT VALIDATED است، نه حد ضرر عملیاتی مصوب.

## 7. یافته‌های مهم اولیه برای متخصص

لطفاً حداقل این موارد را مستقل بررسی کنید و نتیجه هر مورد را با فایل/خط کد و تست بازتولیدپذیر ارائه دهید:

1. **Backtest cost accounting:** هزینه‌های None اکنون صفر وارد PnL می‌شوند؛ خروجی net باید در نبود کمیسیون/لغزش UNAVAILABLE باشد.
2. **Backtest fill realism:** OHLC mid + spread ثابت در برابر داده واقعی Bid/Ask؛ اثر spread متغیر و gap و quote timing بررسی شود.
3. **M15/H1 candle closure:** ورودی ScalpDecisionEngine آخرین ردیف DataFrame را بدون فیلد complete بررسی می‌کند. تضمین بسته بودن آخرین کندل باید در adapter/caller اثبات شود.
4. **Fixed UTC session:** پنجره 06–20 UTC با تغییر DST لندن/نیویورک هم‌راستا نیست؛ سیاست دقیق سشن باید تعیین شود.
5. **News event timestamps:** gate_news مقادیر event_at_ms/time_utc/timestamp/ts/time را با یک parser datetime می‌خواند؛ اگر event_at_ms عدد epoch milliseconds باشد، سازگاری parser بررسی شود.
6. **Unused configuration:** max_probability=0.44 در تصمیم‌گیری فعلی استفاده نمی‌شود؛ روشن شود dead config است یا منطق ناقص.
7. **Confirmation logic:** min_confirmations=1 باعث می‌شود فقط یک تأیید کافی باشد؛ volume در FX ممکن است tick-volume باشد، نه حجم متمرکز بازار.
8. **Risk/target asymmetry:** TP/SL از ATR مستقل clamp می‌شوند؛ بررسی کنید پس از clamp، نسبت واقعی و spread-adjusted reward/risk کافی است یا خیر.
9. **Tracker execution semantics:** trailing و break-even روی tick quote shadow شبیه‌سازی می‌شوند؛ رفتار در gap، جهش قیمت، persistence failure و چند worker همزمان بررسی شود.
10. **ModelGate prevalence:** positive class ratio فقط توصیفی است و در پذیرش مدل دخالت ندارد؛ معیارهای کیفیت Brier، ROC-AUC، OOS و حداقل نمونه هر دو کلاس‌اند.
11. **Scalp pair coverage:** کد کلاسیک سه جفت را فعال می‌کند، اما این به‌تنهایی اثبات کیفیت/تأیید USDJPY یا EURUSD/GBPUSD نیست.
12. **No operational promotion:** هیچ تغییر پژوهشی نباید candidate را به result.signals یا order routing وصل کند مگر بعد از gateهای مستقل و مجوز صریح.

## 8. نتایج replay فعلی Overlay — فقط برای اطلاع، نه تأیید

گزارش مستقیم PR #149:
- EURUSD: 5,990 معاملات؛ win rate=39.82%؛ gross expectancy=-0.830 pip؛ gross PF=0.862.
- GBPUSD: 6,021 معاملات؛ win rate=36.52%؛ gross expectancy=-1.946 pip؛ gross PF=0.745.
- BREAKOUT/MOMENTUM/SESSION_BREAKOUT در هر دو جفت PF تجمیعی زیر 1 داشتند.
- کمیسیون، لغزش و swap معتبر بروکر در این replay لحاظ نشده‌اند؛ net result=UNAVAILABLE.
- بنابراین سه موتور جهت‌دار Overlay در RESEARCH_ONLY می‌مانند.

توجه: این آمار مربوط به Overlay و runner مستقیم آن است؛ این آمار بک‌تست ScalpDecisionEngine کلاسیک نیست.

## 9. درخواست خروجی از متخصص

لطفاً یک گزارش ایرادیابی با این قالب تحویل دهد:
- Critical bugs (مانع اعتبار نتایج یا تولید تصمیم)
- High-risk design flaws
- Data/time alignment and look-ahead
- Cost/fill realism
- Signal/SL/TP/trailing correctness
- Pair-specific precision and pip-value issues
- Tests missing / tests that pass falsely
- Minimal isolated patches (بدون بازنویسی هسته)
- تست‌های regression برای هر patch
- نتیجه نهایی هر موتور: PASS / FAIL / INSUFFICIENT EVIDENCE

هیچ نرخ برد، سودآوری یا تأیید عملیاتی بدون replay مستقل و هزینه‌های واقعی بروکر اعلام نشود.


## الحاقیه وضعیت پس از اصلاحات 2026-12-17

این الحاقیه بر نسخه قبلی سند مقدم است؛ نکته‌های قدیمی زیر نباید به‌عنوان وضعیت فعلی کد خوانده شوند:

### اصلاحات اعمال‌شده در head فعلی PR #149
- parser خبرهای High Impact، `event_at_ms` را به‌عنوان epoch milliseconds و timestampهای عمومی را با تشخیص seconds/milliseconds می‌خواند.
- ScalpBacktest در صورت نبود commission یا slippage، مقادیر net PnL/expectancy را `None` و وضعیت net را `UNAVAILABLE_MISSING_COMMISSION_OR_SLIPPAGE` گزارش می‌کند؛ بنابراین ایراد قدیمی «هزینه گمشده صفر فرض می‌شود و net PnL جعلی گزارش می‌شود» در کد فعلی رفع شده است.
- ScalpModelGate نسبت کلاس مثبت را با نام صریح `positive_class_rate` گزارش می‌کند، نه `win_rate`. `model_min_win_rate` و `model_min_positive_class_rate` فقط برای سازگاری config باقی مانده‌اند و در پذیرش دخالت ندارند.
- ScalpModelGate برچسب‌ها را قبل از تبدیل integer اعتبارسنجی می‌کند؛ تنها 0/1 متناهی و آرایه‌های یک‌بعدی هم‌اندازه پذیرفته می‌شوند.
- ScalpTracker اکنون bid/ask غیرمتناهی (از جمله infinity) را رد می‌کند تا MFE/MAE و state ذخیره‌شده آلوده نشوند.

### آزمون‌های regression افزوده‌شده
- epoch milliseconds برای خبر
- net metrics unavailable در نبود هزینه کامل
- قرارداد جدید positive class prevalence و alias قدیمی config
- رد برچسب fractional و ورودی چندبعدی در ModelGate
- رد quote غیرمتناهی در Tracker بدون mutation

### وضعیت اعتبارسنجی
- CI اختصاصی Overlay قبلاً با موفقیت اجرا شده است؛ این run شامل تست‌های Overlay و Adapter است و جایگزین broad suite یا تست‌های جدید Scalp نیست.
- اجرای broad CI شامل `tests/test_quant_scalping.py` برای commit کد اخیر در حال اجرا/انتظار نتیجه است؛ تا زمان مشاهده conclusion موفق، نتیجه را PASS اعلام نکنید.
- هیچ replay کامل موتور کلاسیک با Bid/Ask متغیر و هزینه‌های واقعی بروکر انجام نشده است.
- آخرین head مستند: `ceae9aa6c33735871bd0e8f4964be4d5b059c45a`.
- PR #149 همچنان Draft و unmerged؛ baseline، Railway، سرور اصلی و APK تغییر نکرده‌اند.

### موارد باز که همچنان نیازمند داده/قراردادند
- اثبات رسمی بسته‌بودن کندل در ورودی مستقیم Scalp snapshot، با قرارداد timestamp و complete از provider.
- session کلاسیک 06:00–20:00 UTC هنوز DST-aware نیست؛ تغییر آن بدون تعریف دقیق سیاست سشن انجام نشود.
- `max_probability` هنوز مصرف نمی‌شود؛ پیش از حذف باید compatibility و مصرف‌کنندگان بررسی شوند.
- Tracker state file اتمیک rename می‌شود اما تضمین multi-process locking ندارد؛ تا تعیین مدل استقرار و آزمون همزمانی، استفاده چند worker از یک فایل state تأییدشده نیست.
- replay واقعی و خالص با spread متغیر، کمیسیون، لغزش، swap و ارزش pip/قرارداد هر نماد هنوز در دسترس نیست.


### اصلاح تکمیلی 2026-12-17
- positive class prevalence دیگر معیار قبولی/رد ModelGate نیست؛ Brier، AUC، تعداد OOS و حداقل حضور هر دو کلاس معیارهای کیفیت‌اند.
- session اسکالپ در حالت پیش‌فرض DST-aware لندن/نیویورک است؛ FIXED_UTC و پنجره سفارشی فقط برای سازگاری قابل انتخاب‌اند.
- فیلترهای MTF/session/news زمینه‌ای به risk annotation تبدیل شده‌اند؛ extreme volatility همچنان manual review می‌ماند و dead-volatility scalp صرفاً ضریب ریسک کاهنده دارد.
