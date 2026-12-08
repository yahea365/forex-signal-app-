# پژوهش و قابلیت‌های پیش‌بینی V3 — بسته تحقیقاتی ۱

## تصمیم معماری
این بسته صرفاً پژوهشی است و به مسیر صدور سیگنال زنده متصل نشده است. ابتدا باید آزمون واحد، آزمون ضد نشت اطلاعات، walk-forward و forward-paper با Bid/Ask و هزینه واقعی را بگذراند. هیچ خروجی این ماژول احتمال برد کالیبره‌شده نیست.

## قابلیت‌های پیاده‌سازی‌شده در شاخه پژوهشی
1. **Liquidity Sweep + Reclaim**: عبور قیمت از سقف/کف N کندل بسته‌شده و بازگشت/بسته‌شدن مجدد داخل سطح. سطح مرجع کندل سیگنال را شامل نمی‌شود؛ بنابراین سطح با خود کندل سیگنال آلوده نمی‌شود. خروجی فقط bias و score ساختاری است.
2. **Directional Change**: تغییر جهت تأییدشده با آستانه مبتنی بر ATR؛ مناسب استخراج نقاط تغییر ساختاری و مقایسه با HMM در فاز بعد.
3. **افق‌سنجی H1/H4/D1**: جهت و کارایی حرکت را در هر تایم‌فریم می‌سنجد و اجماع وزن‌دار H1/H4/D1 می‌دهد؛ H4 و D1 وزن بیشتری برای چشم‌انداز ۲ تا ۵ روزه دارند. اگر پوشش/اجماع کافی نباشد MIXED/UNKNOWN می‌دهد.
4. داده ناکافی/نامعتبر => UNKNOWN/WAIT؛ هیچ سیگنال یا سفارش خودکاری تولید نمی‌شود.

## نکته مهم درباره شکار نقدینگی
واژه‌های «شکار نقدینگی» و «استاپ‌هانت» نباید به‌عنوان اثبات قصد بازیگر نهادی تفسیر شوند. این اندیکاتور صرفاً یک الگوی قابل‌اندازه‌گیری قیمت (sweep و reclaim) را شناسایی می‌کند. اعتبار آن باید برای هر جفت‌ارز، سشن، تایم‌فریم و رژیم بازار جداگانه سنجیده شود.

## مبنای پژوهشی و محدودیت شواهد
- مدل‌های regime-switching با زنجیره مارکوف پنهان برای مدل‌سازی تغییر رژیم‌های FX بررسی شده‌اند؛ مقاله Feng, Lee & Leung (2025)، DOI: 10.1108/SEF-08-2024-0510.
- ترکیب پیش‌بینی‌های چند مدل و متغیرهای مالی/اقتصادی، همراه با تجزیه موجک، در پیش‌بینی نوسان ارز مفید گزارش شده؛ مقاله 2024، DOI: 10.1016/j.intfin.2024.102067.
- order flow در بعضی داده‌های خرد می‌تواند اطلاعات کوتاه‌مدت داشته باشد، اما شواهد نشان می‌دهد پیش‌بینی‌پذیری آینده ممکن است ضعیف و ناپایدار باشد؛ بنابراین بدون داده واقعی order-book/tick از feed بروکر، از tick-volume به‌عنوان جانشین order flow استفاده نمی‌کنیم.
- شواهد جدید limit-order-book نیز پیش‌بینی‌پذیری کلی را پایین می‌داند و مزیت microstructure را کوتاه‌مدت و محدود توصیف می‌کند؛ DOI: 10.1016/j.ijforecast.2025.12.007.

## آزمون‌های لازم قبل از ادغام
- برچسب‌گذاری outcome در افق‌های 5m/15m/1h/4h/1d/2d/5d با barrierهای ATR و محاسبه هزینه round-trip.
- Purged/embargoed walk-forward؛ جداسازی زمانی train/validation/test و جلوگیری از هم‌پوشانی برچسب‌ها.
- مقایسه baseline ساده (random walk، EMA/ATR) با logistic regression، gradient boosting و HMM؛ مدل پیچیده فقط اگر بهبود خالص پایدار در چند fold نشان دهد.
- سنجش Brier score، log loss، calibration curve برای probability، به‌علاوه expectancy خالص، drawdown، turnover و پوشش سیگنال.
- گزارش جداگانه EURUSD و GBPUSD، BUY/SELL، سشن‌ها و رژیم‌ها؛ هزینه اسپرد، لغزش، کمیسیون و تأخیر.
- آزمون نهایی روی forward-paper مستقل؛ نسخه V3 فعلی و نسخه پژوهشی موازی بمانند.

## منابع
- Feng, Q., Lee, K., Leung, T. (2025), *A flexible regime-switching framework for foreign exchange dynamics*, DOI 10.1108/SEF-08-2024-0510.
- *Forecasting exchange rate volatility: An amalgamation approach* (2024), DOI 10.1016/j.intfin.2024.102067.
- Petrova, Vilhelmsson & Nordén (2026), *Assessing cross-currency predictability in forex markets: Insights from limit order book data*, DOI 10.1016/j.ijforecast.2025.12.007.
- *Exchange Rate Determination and Forecasting: Can the Microstructure Approach Rescue Us from the Exchange Rate Disparity?* (2013), DOI 10.1155/2013/724259.
