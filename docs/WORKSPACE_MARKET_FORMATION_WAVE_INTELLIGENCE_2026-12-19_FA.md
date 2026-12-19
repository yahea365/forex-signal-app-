# Market Formation & Wave Intelligence — گزارش پژوهش ایزوله

تاریخ: 2026-12-19
شاخه: research/workspace-four-family-lab-20261218
وضعیت: ابزار پژوهشی و Event Study؛ نه استراتژی تأییدشده

## هدف
به‌جای تحلیل صرفاً علامتی کندل، ویژگی‌های علّی-فرضیه‌ای درباره فشار جهت‌دار، تداوم مسیر، شتاب، فرسودگی موج، رد قیمت و خوشه‌بندی رویدادهای قیمتی تعریف و آزمون‌پذیر کنیم. «علّی» در این عنوان به معنی فرضیه درباره سازوکار است؛ ماژول فعلی علت واقعی حرکت را شناسایی نمی‌کند.

## کد افزوده
- `workspace_agent/market_formation.py`: اعتبارسنجی OHLC، ویژگی‌های causal closed-bar، directional pressure، path efficiency، acceleration، expansion، wick rejection، wave exhaustion proxy، event clustering proxy و forward labels.
- `scripts/workspace_market_formation_lab.py`: هم‌زمان‌سازی bid/ask M1، ساخت mid bars فقط از timestampهای مشترک، aggregation به M5/M15/H4 فقط برای bucketهای کامل و اجرای Event Study روی EURUSD/GBPUSD/USDJPY.
- `tests/test_workspace_market_formation.py`: آزمون عدم نشت آینده، داده ناقص، OHLC نامعتبر، timestamp تکراری/نامرتب، gap، forward label و وضعیت فرضیه.
- Workflow ایزوله، compile و تست ماژول را اجرا می‌کند و گزارش را به Artifact جداگانه اضافه می‌کند.

## فرضیه‌های آزمایشی
1. WAVE_EXHAUSTION_001: افت فشار موج نسبت به فشار قبلی با نرخ برگشت آینده ارتباط افزوده دارد.
2. PRICE_EVENT_CLUSTER_001: خوشه‌بندی پرش‌های قیمت اطلاعات زمان‌بندی افزوده دارد.
3. WAVE_PERSISTENCE_001: path efficiency و impulse نرمال‌شده کیفیت تشخیص ادامه حرکت را بهتر می‌کنند.
4. RANGE_REJECTION_001: wick rejection پس از کنترل رژیم نوسان به تشخیص برگشت کمک می‌کند.

## حدود استنباط
- Price-derived event clustering proxy، Hawkes Process برازش‌شده نیست.
- کندل/volume یک feed، جریان سفارش کل OTC فارکس نیست و adverse selection بازارساز را مستقیماً مشاهده نمی‌کند.
- DXY هم‌زمان در داده probe حاضر نیست؛ VAR و سهم واقعی کشف قیمت در این آزمایش اجرا نمی‌شوند.
- خروجی این کد Event Study است، نه استراتژی با سیگنال ورود/خروج.
- تخمین net فقط حساسیت اسپرد feed و 0.2 pip لغزش فرضی را کم می‌کند؛ کمیسیون و swap در آن نیست و broker-fill simulation محسوب نمی‌شود.
- هیچ holdout دست‌نخورده‌ای مصرف نمی‌شود و هیچ روش به خانواده عملیاتی منتقل نمی‌شود.

## شرط گزارش CI
موفقیت workflow به معنی سالم بودن کد/پروتکل آزمایش و تولید Artifact است؛ نه اثبات edge، win rate، سودآوری یا علت واقعی حرکت قیمت. نتایج مثبت احتمالی باید با baseline، اصلاح آزمون‌های متعدد، walk-forward، داده broker-like و هزینه کامل دوباره آزموده شوند.

## مسیر بعدی
- بررسی نتایج جدید در Artifact و تحلیل sample adequacy هر نماد/خانواده.
- افزودن fold-wise bootstrap/HAC و multiple-testing correction برای ویژگی‌های Wave.
- پس از منبع معتبر و timestamp-aligned: آزمون OFI/order-flow واقعی، Hawkes روی رویدادهای timestamped، GARCH/EGARCH در برابر EWMA و VAR با DXY.
- اصلاح/تعویض روش‌ها فقط در registry پژوهشی Shadow و با حفظ نسخه/شواهد؛ بدون تغییر مسیر live.
