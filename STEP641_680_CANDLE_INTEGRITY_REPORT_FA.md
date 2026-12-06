# گزارش مراحل ۶۴۱ تا ۶۸۰ — ممیزی یکپارچگی کندل
تاریخ: ۶ دسامبر ۲۰۲۶

## مبنا
- ZIP ورودی: `forex_project_steps601-640_2026-12-06.zip`
- اجرای کامل پیش از تغییر: ۷۵۴ passed و ۶ subtests passed.

## تغییرات واقعی
- افزودن `candle_integrity_bridge_steps641_680.py`.
- ممیزی کندل برای timestamp تکراری/نامرتب، gap، OHLC نامعتبر، NaN/Infinity، timestamp آینده و تازگی.
- ممیزی snapshot دو نماد EURUSD و GBPUSD؛ الزام M5/M15/H1.
- رفتار fail-closed: داده ناقص یا نامعتبر => WAIT.
- هیچ ترمیم، interpolation، forward-fill، fetch شبکه‌ای یا معامله‌ای انجام نمی‌شود.

## آزمون‌ها
- آزمون جدید: ۱۶ passed.
- کل suite پس از تغییر: ۷۷۰ passed و ۶ subtests passed.
- `python -m compileall -q .`: موفق.

## مرزهای مهم
این بسته صرفاً لایه ممیزی را اضافه می‌کند؛ هنوز به مسیر اسکن/API متصل نشده است. اتصال زنده Provider، staging، داده مستقل، هزینه واقعی بروکر، Android واقعی، Push و APK انجام/تأیید نشده‌اند.
`execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.

## گام بعدی
۶۸۱ تا ۷۲۰: اتصال ممیزی به API/اسکن با کنترل fail-closed و آزمون‌های یکپارچه، بدون تغییر اصل محصول (تحلیل درخواستی و هشدار، بدون ارسال سفارش).
