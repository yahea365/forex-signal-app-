# ELIA V2 — اصلاح معماری و یافته‌های ممیزی

تاریخ: ۸ دسامبر ۲۰۲۶  
شاخه: `research-v3-liquidity-forecast`  
وضعیت: پژوهشی، جدا از production، بدون اتصال به اپ و بدون اجرای معامله.

## یافته‌های ممیزی V1
1. پیش‌بینی چندروزه به‌اشتباه به تأیید SBT در هر دو H4 و D1 وابسته شده بود. SBT یک trigger ساختاری برای ورود است و نباید شرط لازم برای پیش‌بینی جهت ۲ تا ۵ روز باشد.
2. سوئینگ فقط H1 را ارزیابی می‌کرد و زمینه H4/D1 را در خروجی ثبت نمی‌کرد.
3. آزمون استقلال اسکالپ در V1 ضعیف بود؛ صرفاً وجود خروجی را می‌سنجید و واقعاً اجازه countertrend را ثابت نمی‌کرد.
4. در V1 یک SBT تأییدشده حتی وقتی رژیم بازار WAIT بود می‌توانست به BUY/SELL تبدیل شود؛ V2 این حالت را به WAIT تنزل می‌دهد.
5. تست‌های موجود unit-level هستند؛ اجرای کل suite و ارزیابی روی quoteهای واقعی هنوز مشاهده نشده است.

## اصلاحات V2
- سه لایه از هم جدا شدند: (الف) forecast جهت چندروزه، (ب) زمینه روند/رژیم، (ج) trigger ورود.
- Multi-day از اجماع H4/D1 استفاده می‌کند و H1 فقط شاهد کمکی است؛ نیاز به SBT در H4 و D1 حذف شد.
- خروجی چندروزه صریحاً `ELIA_FORECAST_UP/DOWN` و `is_entry_signal=false` است؛ این پیش‌بینی جهت است، نه دستور ورود.
- Swing از H1 برای trigger استفاده می‌کند و H4/D1 را در زمینه خروجی ثبت می‌کند. مخالفت زمینه بالاتر با سیگنال H1، سیگنال را از ورود قطعی به EARLY تنزل می‌دهد.
- Scalp مستقل از H4/D1 باقی می‌ماند.
- trigger ساختاری در رژیم WAIT دیگر به ورود مستقیم تبدیل نمی‌شود.
- امتیازها probability نیستند و این نسخه هنوز live integration ندارد.

## شواهد جدید وب
- Filippou, Rapach, Taylor & Zhou (2026), *Economic Fundamentals and Short-Run Exchange Rate Prediction: A Machine-Learning Perspective*, JFQA, online 4 Nov 2026. تعامل متغیرهای بنیادی کشورها با وضعیت مالی جهانی/نوسان می‌تواند مهم باشد؛ ایده بعدی: رژیم ریسک جهانی به‌عنوان context کم‌وزن، نه سیگنال مستقل. منبع: https://www.cambridge.org/core/journals/journal-of-financial-and-quantitative-analysis/article/economic-fundamentals-and-shortrun-exchange-rate-prediction-a-machinelearning-perspective/CDC0098EA9A18DB84D02F84899711227
- Bortnikova (2026), *Macroeconomic News and Exchange Rates: A Meta-Analysis of Event Studies*, Journal of Economic Surveys. پس از تعدیل سوگیری انتشار، میانگین اثر خبر نزدیک صفر گزارش شده و نتیجه به تعریف surprise و event window حساس است؛ بنابراین خبر را برای volatility/risk gate و نه جهت قطعی به کار ببریم. https://doi.org/10.1111/joes.70159
- Martins & Lopes (2025), *What events matter for exchange rate volatility?*, QREF. انتخاب داده‌محور رویدادهای اقتصادی به پیش‌بینی realized volatility کمک کرده و فصل‌مندی intraday نیز مهم است؛ کاربرد محتمل در تقویم ریسک و هشدار نوسان. https://www.sciencedirect.com/science/article/pii/S1062976925001140
- Petrova, Vilhelmsson & Nordén (2026), *Assessing cross-currency predictability...*, International Journal of Forecasting. پیش‌بینی‌پذیری کلی با داده order-book پایین است و اطلاعات microstructure ممکن است کوتاه‌عمر باشد؛ feed فعلی ما order-book واقعی ندارد، پس tick volume را order flow فرض نمی‌کنیم. https://www.sciencedirect.com/science/article/pii/S0169207025001281
- *Cost-Aware Multiwindow Ensemble Decision Support...* (2026), Complexity. ensemble چندپنجره‌ای با وزن‌دهی براساس utility خالص هزینه‌محور و پروتکل walk-forward غیرهم‌پوشان پیشنهاد می‌کند؛ ایده قابل آزمون برای مرحله بعد، نه نتیجه تضمین‌شده. https://onlinelibrary.wiley.com/doi/10.1155/cplx/1155228

## کارهای بعدی پیش از هر ادغام
1. اجرای CI واقعی و تمام تست‌ها؛ فعلاً run مربوط به commit قبلی پیدا نشده است.
2. افزودن تست fixture برای countertrend scalp واقعی، reversal، range false trigger و missing/partial data.
3. ساخت برچسب‌های مستقل move-occurrence و direction با first-passage/triple-barrier برای افق‌های 5m/15m/1h/4h/1d/2d/5d.
4. purged/embargo walk-forward؛ هزینه Bid/Ask، spread، slippage، commission.
5. مقایسه Logistic Regression ساده با baselineهای random-walk/EMA و مدل‌های پیچیده‌تر؛ کالیبراسیون probability فقط روی validation مجزا.
6. گزارش جداگانه EURUSD/GBPUSD، BUY/SELL، سشن و رژیم؛ سپس forward-paper.

## محدودیت صریح
این commitها اصلاح معماری و تست نرم‌افزاری‌اند، نه شواهد سودآوری. هیچ سیگنال live، اتصال اپ، دیپلوی production یا معامله خودکار انجام نشده است.
