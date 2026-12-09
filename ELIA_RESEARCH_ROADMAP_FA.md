# نقشه‌راه پژوهشی ELIA Trade — به‌روزرسانی 2026-12-09

## وضعیت فعلی
- شاخه پژوهشی مستقل: `research/elia-first-passage-model-v1`
- شاخه مرجع پایه `backup/base-reference-2026-12-09` دست‌نخورده باقی می‌ماند.
- PR پژوهشی: https://github.com/yahea365/forex-signal-app-/pull/20
- آخرین commit ثبت‌شده در زمان این نقشه‌راه: `7fdeba516df54638ebaded247b5f667e9981e229`
- هیچ‌یک از ماژول‌های جدید به موتور عملیاتی یا APK وصل نشده‌اند.

## ماژول‌های پژوهشی موجود در این شاخه
1. First-Passage Analogue V1: مقایسه نمونه‌های تاریخی مشابه و سه نتیجه upper-first/lower-first/neither؛ با حذف کندل مبهم و embargo افق.
2. Regime Shift Monitor V1: CUSUM دوطرفه برای جابه‌جایی پایدار میانگین بازده و EWMA برای تغییر نوسان.
3. Forecast feature V1/V2، market path V3، pre-move watch، sweep-break-trigger، scenario forecast و ELIA indicator V2 از شاخه پایه پژوهشی به‌عنوان زمینه تحقیقاتی.

## محدودیت‌های مهم
- مدل First-Passage فقط فراوانی تجربی نمونه‌های مشابه را می‌دهد؛ کالیبره نیست.
- CUSUM/EWMA فقط شواهد تغییر رژیم هستند، نه تشخیص قطعی برگشت روند.
- CI به‌صورت push trigger روی شاخه پژوهشی تنظیم شده، اما اجرای موفق GitHub Actions هنوز مشاهده نشده است.
- تست‌ها هنوز به‌طور مستقل در محیط اجرای واقعی تأیید نشده‌اند.
- داده واقعی broker-matched Bid/Ask و اجرای walk-forward هنوز وارد این شاخه نشده است.
- هیچ دسترسی مستقیمی به دیتاسنترهای کوانتومی یا دیتاست‌های خصوصی ادعا نمی‌شود؛ توسعه بر اساس فایل‌ها و داده‌هایی است که واقعاً در مخزن/اتصال موجودند.

## مراحل بعدی — به ترتیب
1. دریافت وضعیت اجرای GitHub Actions؛ رفع هر خطا و اجرای کامل تست‌ها.
2. تهیه datasetهای تاریخی EURUSD و GBPUSD با Bid/Ask و timestamp معتبر، ثبت منبع و timezone.
3. پیاده‌سازی walk-forward purged/embargo با split زمانی؛ تمام scaler/feature selection/tuning فقط داخل train fold.
4. مقایسه First-Passage با base rate، random-walk/no-change، momentum ساده و موتور frozen V2.
5. سنجش Brier/log loss و calibration/ECE برای پیش‌بینی؛ expectancy خالص، drawdown، spread/commission/slippage برای معامله.
6. گزارش جداگانه اسکالپ، اینترادی، سویینگ و افق چندروزه؛ تفکیک سشن‌ها و رژیم‌های بازار.
7. فقط در صورت مزیت افزایشی پایدار و forward-paper، طراحی adapter برای موتور عملیاتی؛ بدون اتصال مستقیم ماژول تحقیقاتی.
8. پس از یکپارچه‌سازی، اجرای تست regression، build APK و ارائه artifact واقعی. تا پیش از آن هیچ APK جدیدی اعلام نمی‌شود.

## ایمنی و معماری
- تحلیل و سیگنال فقط؛ `trade_execution=false`.
- شاخه مرجع و نسخه پایه حفظ شوند.
- پیش‌بینی، سناریو، کیفیت داده، ریسک خبر و سیگنال ورود از هم جدا باشند.
- درصدها تا قبل از کالیبراسیون walk-forward با برچسب «تخمین تجربی/غیرکالیبره» نمایش داده شوند.
- هر تغییر پیش‌بینی چندروزه باید همراه علت، شواهد و زمان ثبت شود؛ نویز M15 نباید به‌تنهایی چشم‌انداز D1 را برگرداند.
