# ممیزی مستقیم Walk-Forward برای موتورهای پژوهشی EURUSD/GBPUSD — PR #149

تاریخ ممیزی: 2026-12-17  
شاخه: `work/eu-gu-strengths-from-usdjpy-baseline`  
وضعیت: طرح آزمون؛ هنوز نتیجه OOS برای چهار موتور جدید تولید نشده است.

## 1) یافته قطعی: زیرساخت تاریخی موجود است، اما آزمون قبلی آزمون این overlay نیست

در شاخه، فایل‌های M15 تاریخی BID/ASK برای هر دو نماد وجود دارند:

- EURUSD: `history/eurusd-m15-bid-2024-12-01-2026-12-05T07-08.csv` و `history/eurusd-m15-ask-2y.csv`
- GBPUSD: `history/gbpusd-m15-bid-2024-12-01-2026-12-05T07-10.csv` و `history/gbpusd-m15-ask-2y.csv`

موتور `bid_ask_backtest_v1.py` تطبیق کامل timestampهای BID/ASK را الزام می‌کند و قیمت ورود/خروج سمت اجرایی را به کار می‌برد. گزارش‌های STEP25 و STEP26 نیز شش بلوک زمانی متوالی را گزارش کرده‌اند.

اما `validate_walkforward_step25.py` از `forex_dual_research_2y_audit.build_signals` استفاده می‌کند، نه از `analyze_eu_gu_overlay`. بنابراین آمار STEP25/26 به موتورهای جدید BREAKOUT، MOMENTUM و SESSION_BREAKOUT در PR #149 قابل انتساب نیست و نباید به‌عنوان اعتبارسنجی آن‌ها معرفی شود.

## 2) وضعیت چهار موتور در مسیر آزمون

- BREAKOUT: باید فقط پس از بسته‌شدن H1 و با 20 کندل قبلی محاسبه شود.
- MOMENTUM: به H1 و M15 بسته‌شده، ATR واقعی هر دو افق و کنترل gap نیاز دارد.
- SESSION_BREAKOUT: به پنجره محلی لندن/نیویورک با DST و فقط کندل‌های بسته نیاز دارد؛ overlap باید دقیقاً اشتراک دو پنجره باشد.
- CARRY: از آزمون directional حذف است؛ فقط context غیرجهت‌دار است. چون snapshot فعلی rate differential معتبر و provider نرخ ندارد، در replay باید UNAVAILABLE بماند، مگر داده نرخ رسمی timestamped و pair-specific فراهم شود.

## 3) طراحی لازم برای replay بدون look-ahead

1. بارهای M15 BID/ASK را با timestamp دقیق join کن؛ timestamp تکراری، missing pair، ASK کمتر از BID، OHLC نامعتبر یا کندل ناتمام باید رد شود.
2. H1 و D1 را فقط از M15های بسته‌شده و با مرز UTC مشخص بساز؛ هیچ کندل ناقص یا آینده‌ای وارد ویژگی‌ها نشود.
3. در هر timestamp تصمیم، به تابع overlay فقط history تا همان لحظه داده شود. استفاده از آخرین quote/کندل بعد از timestamp ممنوع است.
4. زمان تصمیم پس از بسته‌شدن trigger bar ثبت شود؛ ورود در اولین قیمت قابل اجرا پس از تصمیم، با ASK برای BUY و BID برای SELL انجام شود.
5. foldها chronological باشند؛ هیچ shuffle انجام نشود. افق برچسب/معامله نباید از مرز train/test نشت کند. برای labelهای هم‌پوشان purge و embargo متناسب با حداکثر holding horizon اعمال شود.
6. پارامترها و thresholds پیش از مشاهده test fold منجمد شوند. هر تغییر پارامتر فقط در train/validation مجاز است؛ test نهایی فقط یک بار گزارش شود.
7. نتایج جداگانه برای EURUSD/GBPUSD، هر موتور، هر افق SCALP/SWING/MULTI-DAY، جهت و رژیم گزارش شوند. تعداد نمونه و بازه اطمینان کنار هر metric درج شود.

## 4) هزینه اقتصادی و وضعیت fail-closed

- Spread تاریخی در fillهای BID/ASK لحاظ می‌شود؛ نباید دوباره از نتیجه کم شود.
- کمیسیون، لغزش و swap واقعی هنوز برای حساب/نماد تأیید نشده‌اند. سناریوهای فرضی STEP26، هزینه واقعی بروکر نیستند.
- `broker_cost_model_v1.py` نیازمند پنج مقدار مستقل برای هر نماد است: کمیسیون رفت‌وبرگشت، pip value متناسب با نماد/حجم/ارز حساب، لغزش رفت‌وبرگشت، swap خرید و swap فروش.
- تعداد rollover باید از timezone و سیاست واقعی بروکر تعیین شود؛ از مدت نگهداری حدس زده نشود.
- اگر هر مقدار هزینه یا rollover نامعلوم باشد، `NET_AFTER_BROKER_COST` باید `UNAVAILABLE` باشد؛ مقدار گمشده هرگز صفر فرض نشود.
- Carry بدون feed معتبر باید unavailable باشد و هیچ جهت BUY/SELL نسازد.

## 5) معیار گزارش و عدم‌تأیید

برای هر fold و تجمیع: تعداد معاملات، win rate، gross/net pips (با تفکیک هزینه‌های واقعاً موجود)، expectancy، median، profit factor، max drawdown، سهم پنج معامله برتر، bootstrap CI و پایداری بین foldها گزارش شود. در نمونه کم، metric باید با برچسب insufficient sample مشخص شود.

هیچ موتور با یک PF تجمیعی مثبت یا یک fold موفق تأیید نمی‌شود. هر پنج gate ریاضی، آماری، OOS/اطلاعاتی، زمانی و اقتصادی باید مستقل پاس شوند. تا آن زمان همه خروجی‌ها RESEARCH_ONLY باقی می‌مانند و وارد `result.signals` یا مسیر اجرا نمی‌شوند.

## 6) گام اجرایی بعدی

یک replay runner مستقل بساز که مستقیماً `analyze_eu_gu_overlay` را در هر timestamp تاریخی فراخوانی کند، خروجی هر موتور را ثبت کند و با موتور BID/ASK فقط پس از timestamp سیگنال، outcome را ارزیابی کند. ابتدا تست‌های واحد برای عدم look-ahead، مرز fold، purge/embargo، gap، هزینه ناقص و timestampهای تکراری اضافه شود؛ سپس اجرای واقعی روی فایل‌های تاریخی و گزارش raw قابل بازتولید انجام شود.

**این سند طرح ممیزی است، نه ادعای اجرای replay یا تأیید آماری.**
