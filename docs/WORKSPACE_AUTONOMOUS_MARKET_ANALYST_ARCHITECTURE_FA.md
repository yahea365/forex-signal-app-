# معماری هدف Workspace به‌عنوان تحلیلگر مستقل هوشمند بازار

تاریخ: 2026-12-18
وضعیت: معماری هدف + پیاده‌سازی مرحله‌ای؛ این سند ادعای اتصال همه منابع یا اثبات سودآوری نیست.

## مأموریت
Workspace باید مانند یک تحلیلگر کمی مستقل با توان پردازش گسترده رفتار کند: هر چرخه داده‌های معتبر سه جفت‌ارز EURUSD، GBPUSD و USDJPY را در چند افق زمانی دریافت کند؛ ساختار کندل‌ها را از ابتدا تا انتهای تاریخچه تحلیل کند؛ بازارهای مرتبط، شاخص‌ها و اخبار مهم را در صورت وجود منبع معتبر هم‌زمان بررسی کند؛ رژیم بازار و سناریوهای احتمالی را بسازد؛ فرضیه‌های جدید را ثبت و آزمایش کند؛ و برای چهار خانواده خروجی‌های مستقل و قابل ممیزی تولید کند.

«ابرکامپیوتر» در این سند به معنی معماری محاسباتی موازی، تاریخچه قابل جست‌وجو، آزمایش‌های تکرارپذیر و ارکستراسیون چندمرحله‌ای است، نه ادعای دسترسی نامحدود به داده، سخت‌افزار یا سرویس‌های پولی.

## اصول غیرقابل مذاکره
1. هسته عملیاتی ELIA QUANT فقط منبع read-only است؛ Workspace مستقل، افزایشی و قابل حذف می‌ماند.
2. سه نماد اجباری‌اند. نبود داده USDJPY یا هر تایم‌فریم به‌صورت coverage gap ثبت می‌شود، نه قیمت/کندل جایگزین.
3. کندل جاری تا بسته‌شدن برای سیگنال قطعی استفاده نمی‌شود. همه ویژگی‌ها باید timestamp و آخرین زمان قابل‌دسترسی داشته باشند.
4. خبر، DXY و متغیرهای کلان context هستند؛ بدون سیاست مستقل آزموده‌شده حق veto سخت ندارند.
5. هر فید خارجی باید نام provider، مجوز، زمان دریافت، منطقه زمانی، واحد، کیفیت، پوشش، revision و hash داشته باشد.
6. هیچ مدل یا اندیکاتور صرفاً با backtest درون‌نمونه‌ای تأیید نمی‌شود.
7. هدف روزانه سیگنال، هدف اندازه‌گیری ظرفیت است، نه سهمیه اجباری. سیگنال کم‌کیفیت برای تکمیل تعداد ساخته نمی‌شود.
8. خروجی پیش‌بینی نقطه برگشت باید ناحیه/توزیع/عدم‌قطعیت باشد، نه ادعای دانستن کف یا سقف دقیق.
9. execution_enabled=false در تمام اجزا ثابت است. هیچ سفارش، بروکر، MT4 یا VPS در این پروژه فعال نمی‌شود.

## لایه‌های تحلیل و ابزار
### A. داده قیمت و کندل
- Bid/Ask tick و M1/M5 برای SCALP؛ M15/H1 برای SWING؛ H4/D1 برای MULTI_DAY و TURNING_POINT.
- تجمیع تایم‌فریم فقط از کندل‌های کامل، متوالی و دارای یک قرارداد قیمت واحد.
- تحلیل candle anatomy: body/wicks/range/close location، engulfing، inside/outside bar، gaps، rejection، compression/expansion.
- market structure: confirmed swing highs/lows، HH/HL/LH/LL، BOS/CHOCH، liquidity sweep و failed breakout؛ pivot فقط پس از تأیید کندل‌های سمت راست شناخته می‌شود.
- volatility: True Range/ATR، realized volatility، range percentile، volatility clustering، gap و session range.
- trend/momentum: EMA/SMA slopes، MACD، RSI، stochastic، ADX/DMI، ROC، CCI و ابزارهای هم‌خانواده؛ هرکدام باید baseline و ablation داشته باشند.
- range/mean reversion: Bollinger/Keltner، z-score، VWAP فقط در صورت داشتن volume معتبر، Donchian، percentile bands.
- levels: prior day/week high-low، session high-low، pivot zones، Fibonacci فقط به‌عنوان فرضیه قابل آزمون.
- همه ابزارها باید در هر نماد/تایم‌فریم با تنظیمات versioned باشند؛ عدد پیش‌فرض اندیکاتور حقیقت علمی محسوب نمی‌شود.

### B. زمینه بین‌بازاری و کلان
- cross-pair returns/correlation/lead-lag با timestamp مشترک؛ همبستگی به‌تنهایی علیت نیست.
- DXY و اجزای دلاری آن، نرخ‌های سیاستی، بازده اوراق کوتاه/بلند، اختلاف نرخ‌ها و شاخص‌های نوسان در صورت دسترسی.
- داده positioning/sentiment، options implied volatility/skew، futures positioning و order-flow فقط با provider و مجوز معتبر.
- نگاشت اثر هر متغیر بر USD/EUR/GBP/JPY باید جداگانه، با پنجره زمانی و OOS بررسی شود.
- missing feed برابر UNKNOWN است، نه صفر و نه مقدار تخمینی.

### C. اخبار و رویدادهای اقتصادی
- رویدادهای High-impact با timestamp دقیق، currency، previous، forecast، actual، revision و provider ثبت می‌شوند.
- pre-event risk و post-release surprise/price reaction جداگانه اندازه‌گیری می‌شوند.
- رویدادهای هم‌زمان، تفاوت timezone/DST، تعطیلات و تأخیر انتشار ثبت می‌شوند.
- متن خبر می‌تواند با NLP دسته‌بندی شود، اما خروجی sentiment بدون dataset timestamped و validation صرفاً exploratory می‌ماند.
- هیچ خبری از وب‌سایت‌ها بدون بررسی terms/robots/licensing و provenance scrape نمی‌شود.

### D. مدل‌ها و علوم قابل پژوهش
هر مدل باید در hypothesis registry ثبت شود و مقایسه شود با baseline ساده:
- time-series: AR/ARIMA، state-space/Kalman، GARCH/EGARCH، regime-switching/HMM.
- machine learning: regularized logistic/linear models، tree ensembles، gradient boosting.
- sequence models: TCN/LSTM/Transformer فقط پس از وجود حجم داده کافی و split زمانی صحیح.
- probabilistic forecasting: quantile regression، conformal intervals، Bayesian models و calibration.
- change-point/regime: CUSUM، Bayesian online change-point، HMM و clustering.
- information theory: entropy، mutual information با leakage controls، transfer entropy فقط با نمونه و تست null معتبر.
- causal/event studies: event windows، matched controls، counterfactual methods فقط در حدی که فرض‌ها قابل دفاع باشند.
- microstructure: order-flow imbalance، quote/trade imbalance، spread dynamics و toxicity فقط با tick/quote/trade واقعی.
- reinforcement learning یا meta-learning تنها پس از ساخت simulator بدون leakage، offline policy evaluation معتبر و مقایسه با سیاست‌های ساده؛ در غیر این صورت نظری/غیرفعال می‌ماند.

«ساخت ابزار جدید» مجاز است، اما ابزار جدید باید مسئله مشخص، تعریف ریاضی، baseline، تست واحد، تست داده مصنوعی صرفاً برای صحت حساب، تست داده واقعی، OOS و تحلیل شکست داشته باشد. ابزار نوآورانه تا آن زمان RESEARCH_ONLY است.

## چهار خانواده و هدف فراوانی
| خانواده | هدف پژوهشی روزانه برای هر نماد | افق/منبع اصلی |
|---|---:|---|
| SCALP | 15–20 فرصت | M1/M5 Bid/Ask؛ M15 فقط context |
| SWING | 3–5 فرصت | M15/H1/H4 |
| MULTI_DAY | 1–2 فرصت | H4/D1 |
| FUTURE_TURNING_POINT | فقط هنگام وجود شواهد معتبر | چندافقی، zone/probability |

برای هر خانواده خروجی‌های زیر جداگانه سنجیده می‌شوند:
- opportunities_detected؛ candidates_after_quality_filter؛ executable_after_data/cost checks؛ trades_simulated.
- win rate و confidence interval، net expectancy، profit factor، average win/loss، drawdown، tail loss، duration و turnover.
- روزهای بدون سیگنال، روزهای تعطیل و روزهای دارای gap در مخرج فراوانی حفظ می‌شوند.
- تعداد فرصت‌ها به‌تنهایی امتیاز کیفیت نیست. هر افزایش فراوانی باید با net expectancy و drawdown پایدار بماند.

## چرخه محاسباتی هدف
1. Acquire: snapshot read-only و provider adapters؛ immutable raw data + manifest.
2. Validate: timestamps, OHLC, bid/ask, spread, stale/gap/duplicates, market session.
3. Explore: multi-timeframe indicators، candle/structure، regime، cross-asset و event context.
4. Generate hypotheses: ثبت قواعد و فرضیه‌های قابل ابطال؛ بدون hard-coded claim.
5. Experiment: موازی‌سازی مستقل family × symbol × timeframe × hypothesis × cost scenario.
6. Evaluate: chronological nested walk-forward، locked holdout، multiple-testing correction، calibration و regime stability.
7. Ablate: حذف تک‌به‌تک ابزارها برای سنجش ارزش افزوده واقعی.
8. Promote: پنج gate ریاضی، آماری، OOS، زمانی و اقتصادی؛ تا قبل از PASS فقط RESEARCH_ONLY.
9. Shadow observe: پس از تأیید پژوهشی، فقط shadow monitoring با داده زنده و بدون order routing.
10. Audit: نسخه کد، data hashes، model id، parameters، folds، failed runs و rejection reasons ذخیره شود.

## وضعیت دسترسی داده و ابزار در نسخه فعلی
| حوزه | وضعیت اثبات‌شده در شاخه فعلی |
|---|---|
| EURUSD/GBPUSD historical paired Bid/Ask | موجود در M15؛ منبع تاریخی اصلی هنوز نیازمند provenance/coverage طولانی‌تر |
| Dukascopy M1 Bid/Ask | یک روز نمونه برای سه نماد با parser audit موفق؛ اثبات دسترسی نمونه است نه backtest چندساله |
| USDJPY historical paired M15 | در dataset فعلی آزمایش چهارفامیلی موجود نیست؛ در M1 probe یک‌روزه نمونه وجود دارد |
| M5/M1 full history | هنوز برای آزمایش گسترده تأیید نشده |
| DXY | فقط اگر snapshot آن را معتبر علامت بزند؛ تاریخچه هم‌زمان/پوشش هنوز کامل اثبات نشده |
| High-impact news | فقط رویدادهای موجود در snapshot؛ پوشش تاریخی، revisions و surprise history اثبات نشده |
| Yields/rates/options/positioning/order flow | اتصال معتبر فعلی ثبت نشده |
| Broker execution/slippage/swap | داده اجرای واقعی متصل نشده؛ فقط sensitivity scenario |
| AI model | مدل نسخه‌دار OOS-calibrated پیکربندی نشده |

## پیاده‌سازی افزوده در این مرحله
workspace_agent/market_intelligence.py یک لایه تشخیصی چندتایم‌فریمی افزوده است که در هر چرخه:
- EMA20/50/200، RSI14، ATR14، ADX14، MACD line، Bollinger z-score، Donchian breakout، candle anatomy و confirmed pivots را محاسبه می‌کند.
- هم‌جهتی روند بین M15/H1/H4/D1 را فقط از تایم‌فریم‌های موجود گزارش می‌دهد.
- correlation بازده سه جفت‌ارز را فقط بر timestampهای مشترک می‌سنجد.
- وضعیت DXY و شمار رویدادهای High-impact را گزارش می‌کند.
- فیدهای متصل‌نشده را صریحاً UNKNOWN/NOT_CONNECTED می‌نویسد.
- تمام خروجی‌ها RESEARCH_ONLY / OBSERVE_ONLY هستند و به موتور عملیاتی رأی نمی‌دهند.

این مرحله هنوز اتصال فیدهای خارجی، اخبار تاریخی، M1/M5 چندساله، مدل AI یا تولید سیگنال مستقل تأییدشده را تکمیل نمی‌کند. این‌ها مراحل بعدی و وابسته به دسترسی واقعی داده و پذیرش علمی‌اند.


## افزوده‌های ممیزی محاسباتی در ادامه کار

- همبستگی بین‌بازاری اکنون فقط بازده‌های دارای timestamp مشترک و کندل‌های مجاور با فاصله دقیق همان تایم‌فریم را می‌پذیرد. پس از gap، بازده چندکندلی به‌اشتباه با بازده یک‌کندلی مقایسه نمی‌شود.
- به ویژگی‌های قیمت، **Efficiency Ratio 20** (جابجایی خالص تقسیم بر طول مسیر) و **Realized Volatility Ratio 5/20** اضافه شده‌اند تا حرکت جهت‌دار از حرکت پرنویز و انبساط/انقباض کوتاه‌مدت نوسان بهتر تفکیک شود. این‌ها هنوز صرفاً featureهای پژوهشی‌اند؛ آستانه ورود یا فیلتر سیگنال ندارند.
- ممیزی داده Dukascopy از probe یک‌روزه به بازه چند هفته‌ای 2026-10-01 تا 2026-12-01 توسعه یافته است. پس از دریافت، فقط bucketهای کامل و پیوسته M1 به M5/M15/H1/H4/D1 تبدیل می‌شوند؛ هیچ دقیقه گمشده‌ای پر نمی‌شود. این مجموعه برای آزمایش مستقل اسکالپ و ساخت تایم‌فریم‌های بالاتر قابل استفاده خواهد بود.
- دریافت چند هفته داده هنوز به معنی اتصال دائمی Worker یا پوشش چندساله نیست؛ ابتدا باید حجم، gap، اسپرد، ساعات تعطیلی، تفاوت OHLC با تاریخچه موجود و اجرای کامل CI ممیزی شود.
