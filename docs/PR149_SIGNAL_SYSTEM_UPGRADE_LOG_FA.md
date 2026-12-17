# برنامه و ثبت تغییرات ارتقای سیستم سیگنال‌دهی ELIA QUANT — PR #149

تاریخ: 2026-12-17  
شاخه: `work/eu-gu-strengths-from-usdjpy-baseline`  
مبنای تغییر: `baseline/elia-quant-1.4.1-approved-20261213`  
سیاست: Draft / unmerged / no deployment / no APK.

## 1. تغییرات کد انجام‌شده در این مرحله

### 1.1 اصلاح timestamp خبرهای High Impact در موتور اسکالپ
در `app/quant_lab/scalping.py`:
- فیلد صریح `event_at_ms` اکنون به‌عنوان epoch milliseconds تفسیر می‌شود.
- فیلدهای عددی عمومی `timestamp/ts/time` با تشخیص مقیاس epoch seconds یا milliseconds تفسیر می‌شوند.
- timestampهای ISO-8601 همچنان پشتیبانی می‌شوند.
- رویدادهای نامعتبر بدون ایجاد blackout ساختگی نادیده گرفته می‌شوند؛ رویداد معتبر آینده در پنجره blackout طبق سیاست قبلی کنترل می‌شود.

### 1.2 جلوگیری از گزارش سود خالص جعلی در Backtest
در `ScalpBacktest`:
- اگر commission یا slippage ارائه نشده باشد، هزینه گمشده دیگر در خروجی به‌عنوان صفرِ قطعی جا زده نمی‌شود.
- gross metrics همچنان قابل گزارش‌اند.
- `mean_pnl_pips`, `sum_pnl_pips`, و `expectancy_pips` در نبود هر یک از هزینه‌های لازم برابر null هستند.
- وضعیت صریح `net_metrics_state=UNAVAILABLE_MISSING_COMMISSION_OR_SLIPPAGE` اضافه شده است.
- وقتی هر دو هزینه موجود و معتبر باشند، net metrics محاسبه می‌شوند.
- spread همچنان از مسیر bid/ask شبیه‌سازی‌شده همین backtest لحاظ می‌شود و نباید دوباره از نتیجه کم شود.

### 1.3 Regression tests
در `tests/test_quant_scalping.py` دو آزمون اضافه شد:
- تشخیص درست epoch milliseconds برای خبر High Impact.
- عدم تولید net expectancy در صورت فقدان commission/slippage و فعال‌شدن محاسبه پس از تکمیل هزینه‌ها.

## 2. کنترل‌هایی که بررسی شدند و نباید حذف شوند

این کنترل‌ها در head فعلی از قبل وجود دارند؛ بنابراین دوباره‌نویسی یا حذف آن‌ها لازم نیست:
- `REGIME_ENGINE_MISMATCH` در Meta Controller در مجموعه hard vetoها نیست و فقط counterfactual/audit reason ثبت می‌شود.
- DXY به‌عنوان زمینه تحلیلی استفاده می‌شود، نه وتوی مستقل جهت معامله.
- اخبار در Adapter زمینه/ریسک‌اند و رأی‌دهنده سخت جهت سیگنال نیستند.
- سیگنال‌های پژوهشی Overlay به `result.signals` عملیاتی تزریق نمی‌شوند.
- Carry فقط context غیرجهت‌دار است و بدون منبع رسمی timestamped unavailable می‌ماند.
- USDJPY در صورت خطای محاسبه/quote به quarantine می‌رود؛ تا تأیید مستقل pip-value و قرارداد بروکر، این حفاظت حذف نمی‌شود.
- CORE-SCALP در اصلاح تکمیلی این سند از quarantine سراسری خارج شده است؛ فقط همان شواهد و gateهای مشترک سایر موتورهای تکنیکال روی آن اعمال می‌شود.
- مدیریت همبستگی و بودجه ریسک صرفاً توصیه‌ای است و اجرای بروکری ندارد.

## 3. مواردی که عمداً هنوز به‌عنوان «حل‌شده» معرفی نمی‌شوند

1. قرارداد بسته‌بودن آخرین کندل در مسیر مستقیم `evaluate_scalp_snapshot` باید با semantics timestamp منبع داده اثبات و سپس تست شود.
2. Backtest کلاسیک اسکالپ هنوز replay واقعی کامل روی BID/ASK تاریخی متغیر و هزینه‌های واقعی بروکر نیست.
3. هزینه‌های واقعی commission، slippage، swap و ارزش pip به ازای حجم/ارز حساب برای هر نماد باید از مشخصات حساب/بروکر اخذ شوند.
4. `ScalpModelGate` نسبت کلاس مثبت را با نام قدیمی `win_rate` گزارش می‌کند؛ این نرخ برد معاملاتی نیست و باید در تغییر مستقل، با سازگاری API اصلاح شود.
5. `max_probability` در config فعلی استفاده نمی‌شود؛ پیش از حذف باید مصرف‌کنندگان و قرارداد تنظیمات بررسی شوند.
6. پنجره سشن اسکالپ کلاسیک ثابت UTC است؛ جایگزینی با زمان محلی DST-aware نیازمند تعریف دقیق سیاست بازار و آزمون تاریخی است.
7. همزمانی چند worker در `ScalpTracker` و قفل/اتمیک‌بودن state هنوز باید با آزمون چندپردازه اثبات شود.

## 4. تصمیم موتورهای جدید EURUSD/GBPUSD

نتیجه replay مستقیم ثبت‌شده در `PR149_EU_GU_DIRECT_WALKFORWARD_AUDIT_FA.md` برای BREAKOUT، MOMENTUM و SESSION_BREAKOUT در شش بلوک زمانی expectancy ناخالص منفی و PF زیر 1 نشان داده است. بنابراین:
- هر سه موتور در `RESEARCH_ONLY` باقی می‌مانند.
- آستانه‌ها با همان test folds تنظیم نمی‌شوند.
- Carry بدون feed رسمی معتبر فقط `UNAVAILABLE` است.
- هیچ موتور جدیدی به مسیر سفارش یا سیگنال عملیاتی ارتقا داده نمی‌شود.

## 5. برنامه تکمیل ممیزی

1. اجرای CI اختصاصی و broad regression روی commit نهایی این شاخه.
2. بررسی قرارداد timestamp و بسته‌بودن کندل در adapter و مسیر scalp shadow.
3. طراحی replay اختصاصی ScalpDecisionEngine کلاسیک با BID/ASK واقعی، ورود بعد از close کندل، هزینه کامل و chronological OOS.
4. اصلاح نام/معنای معیارهای ScalpModelGate بدون شکستن مصرف‌کنندگان فعلی.
5. آزمون DST و session boundaries.
6. آزمون restart، corrupt state و multi-process tracker.
7. گزارش per-pair / per-engine / per-fold با confidence interval و برچسب صریح GROSS، NET یا UNAVAILABLE.
8. حفظ همه تغییرات در همین PR Draft تا پاس‌شدن آزمون‌ها و تأیید صریح صاحب پروژه.

## 6. مرزهای غیرقابل‌تغییر

- نسخه پایه و کد عملیاتی آن تغییر نمی‌کند.
- Railway، سرور اصلی، APK و order routing دست‌نخورده‌اند.
- هیچ ادعای نرخ برد/سودآوری یا تأیید علمی بدون داده و آزمون مستقل منتشر نمی‌شود.
- پیچیدگی جدید فقط در صورت داشتن فرضیه، معیار ابطال و آزمون مستقل پذیرفته می‌شود.


## 7. اصلاح تکمیلی در معنای خروجی ScalpModelGate

در `app/quant_lab/scalping.py`:
- نرخ `positives / n` دیگر با نام `win_rate` منتشر نمی‌شود؛ این مقدار شیوع کلاس مثبت در برچسب‌های OOS است و به‌تنهایی نرخ برد معاملات را نشان نمی‌دهد.
- خروجی اکنون `positive_class_rate`, `positive_class_count`, و `negative_class_count` دارد.
- علت رد مربوط به این معیار `POSITIVE_CLASS_RATE_LOW` است.
- تنظیم جدید `model_min_positive_class_rate` اضافه شد.
- نام قدیمی `model_min_win_rate` به‌عنوان alias سازگاری پذیرفته می‌شود، اما در خروجی دیگر win_rate جعلی وجود ندارد.
- دو آزمون regression برای قرارداد جدید و سازگاری alias افزوده شد.

## 8. وضعیت آزمون‌ها و CI در آخرین بازبینی

- فایل workflow فعال `.github/workflows/elia-quant-ci.yml` شامل `app/quant_lab/**` و `tests/test_quant_scalping.py` در فهرست مسیرهای trigger است و آزمون‌های Meta Controller، Portfolio Intelligence، Scalp و Overlay را در job خود اجرا می‌کند.
- workflow دارای `workflow_dispatch` نیز هست.
- در زمان ثبت این گزارش، برای آخرین head از طریق API قابل دسترسی، run قابل انتساب به commit برنگشت؛ بنابراین وضعیت تست‌های commit نهایی **NOT VERIFIED** است، نه PASS.
- اجرای CI باید پیش از هر ادغام یا promotion بررسی شود.


## 9. اصلاح ممیزی ScalpModelGate — اعتبارسنجی برچسب‌های OOS پیش از تبدیل

در بازبینی head قبلی مشخص شد که `ScalpModelGate.check` ابتدا `y_true` را با `astype(int)` تبدیل می‌کرد و سپس اعتبار برچسب‌ها را بررسی می‌کرد. این ترتیب می‌توانست برچسب اعشاری نامعتبر مانند `0.9` را بی‌صدا به `0` تبدیل کند و محاسبات شیوع کلاس، Brier و AUC را بر داده دست‌کاری‌شده انجام دهد.

اصلاح ایزوله در `app/quant_lab/scalping.py`:
- ورودی برچسب و احتمال ابتدا به آرایه عددی تبدیل می‌شود.
- هر دو ورودی باید بردار یک‌بعدی هم‌اندازه باشند.
- برچسب‌ها باید دقیقاً 0 یا 1 و متناهی باشند؛ هیچ truncation یا coercion ضمنی پذیرفته نیست.
- احتمال‌ها باید متناهی و در بازه [0,1] باشند.
- ورودی نامعتبر با `INVALID_LABELS_OR_PROBABILITIES` یا برای شکل/طول نامعتبر با `OOS_SAMPLE_COUNT_INVALID` رد می‌شود.

آزمون‌های regression افزوده‌شده:
- `test_model_gate_rejects_fractional_labels_before_integer_cast`
- `test_model_gate_rejects_non_vector_inputs`

این اصلاح فقط کیفیت ورودی gate را سخت‌گیرانه‌تر می‌کند؛ آستانه‌های مدل، موتورهای عملیاتی، مسیر سیگنال و اجرای سفارش را تغییر نمی‌دهد. اجرای تست‌ها و CI برای head جدید باید جداگانه تأیید شود؛ تا قبل از دریافت نتیجه run، وضعیت این اصلاح **IMPLEMENTED / CI NOT VERIFIED** است.


## 10. اصلاح حفاظت ورودی قیمت در ScalpTracker

در ممیزی چرخه Shadow Tracker مشخص شد شرط قبلی `0 < bid <= ask` به‌تنهایی مقادیر مثبت بی‌نهایت را رد نمی‌کند؛ در نتیجه فراخوانی مستقیم tracker با `bid=ask=inf` می‌توانست MFE/MAE و وضعیت ذخیره‌شده را آلوده کند، حتی اگر مسیر اصلی quote validation چنین مقداری را رد کند.

اصلاح انجام‌شده:
- bid و ask پیش از هر محاسبه به float تبدیل می‌شوند.
- هر دو باید `math.isfinite` و شرط `0 < bid <= ask` را پاس کنند.
- quote نامعتبر بدون تغییر candidate نادیده گرفته می‌شود.
- آزمون `test_tracker_rejects_non_finite_quotes_without_mutating_candidate` اضافه شد.

این patch صرفاً ورودی حفاظتی Tracker را محدودتر می‌کند؛ منطق حدضرر/حدسود، موتورهای اصلی، یا execution را تغییر نمی‌دهد. نتیجه CI این head جدید باید جداگانه بررسی شود.


## اصلاح فیلترهای مزاحم — 2026-12-17 (فقط شاخه PR #149)

- `HIDDEN_SELF_HEDGE_WITHIN_SPREAD` دیگر هر دو نامزد را به‌صورت قطعی حذف نمی‌کند؛ هر دو با دلیل `HIDDEN_SELF_HEDGE_WITHIN_SPREAD_REVIEW` در وضعیت `REVIEW` باقی می‌مانند تا Observer نتیجه خلاف‌واقع را ثبت کند. این وضعیت مجوز فعال‌سازی یا اجرا نیست.
- `HIGH_MODEL_UNCERTAINTY` بالاتر از 0.60 از رد قطعی به `HIGH_MODEL_UNCERTAINTY_REVIEW` تغییر کرد؛ نامزد برای ممیزی حفظ می‌شود اما از مسیر promotion عبور نمی‌کند.
- هم‌راستایی H1 در موتور سایه اسکالپ از veto سخت به context تبدیل شد. مخالفت H1، سشن، خبر، spread و volatility هشدارند؛ candidate جهت‌دار پس از عبور از کیفیت داده، احتمال سه‌کلاسه معتبر و حداقل یک تأیید مستقل M15/base/volume حفظ می‌شود.
- کنترل‌های تمامیت (جهت، قیمت، حدضرر نامعتبر، اهداف نامعتبر، داده قیمت نامعتبر) و قرنطینه محاسباتی USDJPY دست‌نخورده ماندند. پنجره خبر High-impact، سقف spread و نسبت TP به spread حفظ شده‌اند اما در مسیر scalp فقط advisory/economic-risk هستند و candidate را حذف نمی‌کنند.
- این تغییرات فقط برای نمایش/ممیزی research-shadow هستند؛ هیچ سیگنال عملیاتی، سفارش، baseline، Railway یا APK تغییر نکرده است. تا پایان CI و بررسی خروجی Observer هیچ ادعای بهبود نرخ برد یا سودآوری مطرح نیست.


## ادامه ارتقای مرحله‌ای طبق طرح سیگنال — 2026-12-17

- ScalpModelGate دیگر برای ROC-AUC به نصب اختیاری scikit-learn وابسته نیست؛ AUC با تعریف رتبه‌ای Mann–Whitney و میانگین رتبه در tieها محاسبه می‌شود. در محیط سبک CI، fallback ثابت 0.5 حذف شد؛ این fallback قبلاً مدل‌های دارای جداسازی عالی را اشتباهاً رد می‌کرد.
- هشدارهای LOW_LIQUIDITY_SESSION، STRONG_MTF_OPPOSITION، UNRESOLVED_HIGH_IMPACT_RELEASE و SPREAD_CONSUMES_RISK_BUDGET در Meta Controller به risk annotation با ضریب پژوهشی 0.5 تبدیل شدند؛ هر هشدار جدا ثبت می‌شود، اما یک هشدار زمینه‌ای به‌تنهایی نامزد را حذف نمی‌کند. اگر veto-health آن هشدار DISABLED/SOFT_MODE تشخیص دهد، همین وضعیت در reason code و risk governance حفظ می‌شود.
- HIGH_MODEL_UNCERTAINTY همچنان REVIEW می‌ماند و promotion آن تابع شرط عدم‌قطعیت است؛ از فهرست Hard Veto در VetoBalancer حذف شد. HIDDEN_SELF_HEDGE نیز همچنان REVIEW است و از Hard Veto طبقه‌بندی‌شده خارج شد.
- تأیید برگشت SWING اکنون بر H1/H4 و شکست ساختار تکمیل‌شده H1 تکیه دارد؛ مخالفت D1 در advisory_warnings ثبت می‌شود و veto نیست.
- ScalpDecisionEngine کلاسیک از پنجره ثابت پیش‌فرض UTC به سشن‌های محلی لندن/نیویورک با DST تغییر کرد؛ blackout رول‌اور حفظ شد. override صریح FIXED_UTC و پنجره‌های سفارشی برای سازگاری موجودند.
- Observer اکنون افت نرخ TP-first هر ترکیب engine/symbol/cycle را در دو پنجره زمانی متوالی 50تایی اندازه می‌گیرد. افت حداقل 15 واحد درصد، recommended_state=WATCHLIST می‌دهد؛ این توصیه صرفاً گزارش است و موتور را خودکار خاموش یا به سفارش متصل نمی‌کند.
- موارد باز: بک‌تست کلاسیک با Bid/Ask تاریخی و هزینه‌های واقعی بروکر، اثبات closed-candle contract در caller، ارزش پولی pip/contract USDJPY، و تست‌های قدیمی UI که با baseline 1.4.1 هم‌نسخه نیستند. هیچ‌یک با داده ساختگی پر نشده‌اند.


## تکمیل کیفیت بازار و بک‌تست — 2026-12-17

- Governance اکنون یک market_quality snapshot قابل‌اندازه‌گیری می‌دهد: spread، M5 ATR، spread/ATR، spread/stop-risk، پوشش کندل‌های بسته‌شده، وزن سشن DST-aware و وضعیت tick-volume proxy. نبود حجم مرکزی FX صریحاً گزارش می‌شود؛ هیچ حجم یا نقدشوندگی مصنوعی ساخته نمی‌شود و این snapshot به‌تنهایی جهت معامله را veto نمی‌کند.
- ScalpBacktest در gap-through stop، قیمت بدترِ stop و executable-side open را ثبت می‌کند؛ برای هدف قیمتی همچنان fill محافظه‌کارانه روی سطح TP لحاظ می‌شود.
- positive class prevalence در ScalpModelGate صرفاً شاخص توصیفی است و از معیار قبولی حذف شد؛ حداقل نمونه هر دو کلاس، Brier، ROC-AUC و OOS همچنان معیار هستند.
- CI متمرکز PR اکنون تست‌های market quality و quality governance را نیز اجرا می‌کند.


## اصلاح ضدحذف سیگنال — بازبینی تکمیلی 2026-12-17

- قرنطینه سراسری CORE-SCALP برداشته شد. این موتور اکنون مانند سایر موتورهای تکنیکال باید از کنترل داده/قیمت، کیفیت احتمال، امتیاز و تأیید مستقل عبور کند؛ نتایج منفی گذشته همچنان در Observer باقی می‌مانند و هیچ مجوز اجرای سفارش ایجاد نمی‌شود.
- CORE-SCALP دیگر از فهرست موتورهای تأییدکننده مستقل حذف نمی‌شود؛ موتورهای پیش‌بینی پژوهشی، DXY و خبر همچنان رأی‌دهنده جهت نیستند.
- بسته‌بودن سشن از شرط ارتقای ACTIVE حذف شد و صرفاً به‌عنوان SESSION_CONTEXT_CLOSED ثبت می‌شود. وضعیت بازار بسته نباید یک candidate پژوهشی را از دفتر سیگنال حذف کند.
- در ScalpDecisionEngine کلاسیک، سشن، خبر High-impact پیش از انتشار، spread بالا و ATR خارج از محدوده از NO_TRADE سخت به هشدارهای زمینه‌ای تبدیل شدند. نامزد BUY/SELL حفظ می‌شود، اما ضریب بودجه پژوهشی در حضور این هشدارها 0.5 است و اجرای سفارش همچنان غیرفعال است.
- نسبت TP/SL و TP/spread دیگر باعث حذف candidate نمی‌شود؛ هر دو به هشدار اقتصادی تبدیل می‌شوند. داده OHLC خراب/ناکافی، quote نامعتبر، احتمال نامعتبر/فاقد کالیبراسیون، کلاس FLAT غالب و نبود تأیید حداقلی همچنان از تولید جهت جعلی جلوگیری می‌کنند.
- آزمون‌های regression اضافه شدند تا candidate در حضور هم‌زمان هشدارهای سشن، خبر، spread و volatility حفظ شود و بسته‌بودن سشن promotion را مسدود نکند.


- Anti-chasing ورود نامطلوب از WATCHLIST اجباری به risk annotation با ضریب پژوهشی 0.5 تبدیل شد؛ candidate در دفتر سیگنال و خروجی باقی می‌ماند. کنترل کیفیت ورود همچنان ثبت می‌شود، اما حذف/پنهان‌سازی خودکار انجام نمی‌دهد.


## اصلاح قرارداد کندل بسته‌شده در مسیر Scalp Snapshot — 2026-12-17

- ممیزی caller نشان داد Adapter اصلی از validate_bars استفاده می‌کند و فقط complete=true با ts + timeframe <= now را می‌پذیرد، اما مسیر evaluate_scalp_snapshot قبلاً raw M15/H1 را مستقیماً به frame_from_snapshot می‌داد.
- این مسیر اکنون نیز complete=true و پایان بازه کندل <= now_ms را الزام می‌کند؛ کندل در حال تشکیل یا فاقد نشانگر صریح تکمیل وارد تصمیم اسکالپ نمی‌شود.
- مسیرهای تاریخی و تستی که frame_from_snapshot را بدون timeframe صدا می‌زنند برای سازگاری حفظ شده‌اند.
- آزمون regression برای کندل ناقص، کندل آینده/باز و timestamp پایان بازه اضافه شد.


## اصلاح اعتبارسنجی Observer — 2026-12-17

ممیزی مسیر Observer نشان داد که یک quote لحظه‌ای برای اثبات ترتیب برخورد TP/SL کافی نیست و OHLC تک‌قیمتی نیز معادل fill اجرایی Bid/Ask نیست. بنابراین:

- quote تازه و دارای timestamp/source فقط برای mark و MFE/MAE استفاده می‌شود؛ عبور فعلی quote از TP یا SL دیگر به‌تنهایی نتیجه تاریخی قطعی نمی‌سازد.
- کندل counterfactual فقط با `complete=true` و پس از بسته‌شدن کامل بازه زمانی آن، با timestamp بعد از candidate و نه بعد از زمان فعلی پذیرفته می‌شود. کندل ناقص، فاقد نشانگر تکمیل، تکراری یا آینده حذف می‌شود.
- نتایج OHLC تک‌قیمتی با کیفیت `PROXY_OHLC_NOT_EXECUTABLE_SIDE` جداگانه گزارش می‌شوند. آن‌ها در آمار اجرایی، کالیبراسیون احتمال، تشخیص افت کیفیت و نتیجه‌گیری درباره مؤثر بودن veto دخالت داده نمی‌شوند.
- خروجی Signal Auditor تفکیک‌شده است: نتیجه executable Bid/Ask، نتیجه proxy، quote mark و داده حل‌نشده. نرخ TP/SL اجرایی فقط از نمونه‌هایی محاسبه می‌شود که provenance آن‌ها صریحاً `EXECUTABLE_BID_ASK` باشد.
- در نبود تاریخچه اجرایی Bid/Ask متصل به candidate، وضعیت کالیبراسیون `NOT_CALIBRATED/COLLECTING` می‌ماند؛ هیچ نرخ برد یا احتمال مصنوعی ساخته نمی‌شود.

این اصلاح محافظه‌کارانه است و ممکن است تعداد نتایج قابل‌استفاده برای کالیبراسیون را کاهش دهد؛ اما از یادگیری برچسب‌های غیرقابل‌اجرا و نتیجه‌گیری اشتباه درباره فیلترهای ردکننده جلوگیری می‌کند.


- کالیبراتورهای قدیمی که منشأ داده آن‌ها قابل اثبات نیست، با migration به `LEGACY_UNVERIFIED` علامت می‌خورند و در خروجی احتمال/Meta feedback استفاده نمی‌شوند. فقط کالیبراسیون تازه با `EXECUTABLE_BID_ASK_ONLY_V1` قابل خواندن است.
- گزارش Observer تفکیک کیفیت نتیجه را نمایش می‌دهد؛ proxy TP/SL دیگر با نتیجه اجرایی جمع نمی‌شود و افت کیفیت/اثر veto فقط از نمونه‌های executable معتبر محاسبه می‌شود.


## تکمیل مسیر ضدسرکوب در Meta Controller — 2026-12-17

- `REGIME_ENGINE_MISMATCH` در مسیر Meta فقط به‌صورت counterfactual ثبت می‌شود و veto عملیاتی نیست.
- تعارض DXY و مخالفت D1، در صورت حضور به‌عنوان warning، زمینه/ریسک هستند و به‌تنهایی promotion را متوقف نمی‌کنند.
- `HIDDEN_SELF_HEDGE_WITHIN_SPREAD_REVIEW` همچنان ثبت می‌شود، اما دیگر دو candidate را از promotion محروم نمی‌کند؛ هر دو قابل مشاهده می‌مانند و با ضریب بودجه پژوهشی 0.5 و marker صریح در risk governance ثبت می‌شوند. این تغییر مجوز اجرای هم‌زمان یا معامله واقعی نیست؛ execution همچنان خاموش است.
- آزمون regression جدید رفتار حفظ هر دو candidate و advisory بودن self-hedge/D1/DXY را بررسی می‌کند.
