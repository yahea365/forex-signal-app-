# گزارش مرحله ۱۵ — ساخت آداپتور آزمایشی Tiingo FX

تاریخ: ۵ دسامبر ۲۰۲۶

## آنچه واقعاً پیاده‌سازی شد

فایل `tiingo_fx_adapter.py` اضافه شد. این فایل:

- Token را فقط از آرگومان تابع یا متغیر محیطی `TIINGO_API_TOKEN` می‌گیرد؛ Token داخل سورس یا ZIP ذخیره نشده است.
- قرارداد REST مستندشده Tiingo را برای Top-of-Book و کندل‌های تاریخی مصرف می‌کند.
- Bid و Ask را جداگانه می‌خواند و midpoint را جایگزین آن‌ها نمی‌کند.
- timestamp را به UTC epoch milliseconds تبدیل می‌کند و timestamp بدون timezone را رد می‌کند.
- کندل‌های M5 را دریافت و M15/H1/H4 را فقط از گروه‌های کامل و پیوسته M5 می‌سازد؛ کندل ناقص یا گمشده را پر نمی‌کند.
- D1 را جداگانه از endpoint روزانه می‌گیرد.
- پیام‌های Q در ساختار مستندشده WebSocket را به quote داخلی تبدیل می‌کند و پیام heartbeat/نماد نامرتبط را نادیده می‌گیرد.
- پیام subscribe برای سرویس FX و thresholdLevel=5 را آماده می‌کند.
- DXY و اخبار را عمداً `UNKNOWN` نگه می‌دارد. بنابراین خروجی این آداپتور به‌تنهایی نباید سیگنال قابل معامله تولید کند.

## تست‌ها

- کل مجموعه: **۵۶ تست موفق**.
- تست‌های جدید آداپتور: اعتبارسنجی timezone، quote، رد نماد مفقود، تجمیع کندل کامل، عدم پرکردن gap، placeholderهای DXY/News، subscription و parser پیام WebSocket.
- `python -m compileall -q tiingo_fx_adapter.py` موفق.
- هیچ درخواست زنده‌ای به Tiingo انجام نشده؛ Token واقعی در اختیار نبود. بنابراین اتصال، دسترسی حساب، نام‌گذاری نمادها و محتوای واقعی پاسخ هنوز تأیید نشده‌اند.

## نکته معماری مهم که در بررسی رسمی روشن شد

صفحه محصول Tiingo Forex پلن Free را با سقف ۵۰ درخواست در ساعت و ۱۰۰۰ درخواست در روز فهرست می‌کند. گرفتن یک snapshot کامل با REST در نسخه فعلی حدود ۵ درخواست (یک quote تجمیعی + دو درخواست M5 + دو درخواست D1) مصرف می‌کند. پس اجرای آن در هر دقیقه از سقف ۵۰ درخواست در ساعت عبور می‌کند.

مستندات رسمی Forex WebSocket می‌گوید دسترسی firehose در پلن Free هم ارائه می‌شود و quoteهای Top-of-Book را هنگام تغییر می‌فرستد. بنابراین طراحی نهایی باید به این سمت برود:

1. WebSocket پایدار برای Bid/Ask زنده؛
2. REST برای تاریخچه و تازه‌سازی دوره‌ای کندل‌ها، نه هر ۶۰ ثانیه؛
3. کنترل reconnect، heartbeat، قطع اتصال و age؛
4. رد کامل سیگنال اگر آخرین quote بیش از ۳۰ ثانیه قدیمی باشد.

در این مرحله فقط envelope اشتراک و parser پیام WebSocket پیاده‌سازی و تست شده‌اند؛ کلاینت سوکت پایدار، reconnect و اتصال آن به API هنوز ساخته نشده است.

## محدودیت‌ها و عدم ادعا

- Tiingo Forex در مستندات REST هنوز Beta اعلام شده است.
- تست زنده و مقایسه با قیمت بروکر انجام نشده است.
- DXY و تقویم اقتصادی هنوز متصل نیستند.
- آداپتور هنوز به چرخه اسکن FastAPI وصل نشده است.
- REST quote به‌تنهایی برای تأمین مداوم quote تازه هر ۳۰ ثانیه کافی/تأییدشده نیست.
- هیچ معامله‌ای باز یا بسته نمی‌شود.

## اجرای آزمایش REST (فقط پس از ساخت حساب و دریافت Token)

Linux/Termux:

```bash
export TIINGO_API_TOKEN='TOKEN را فقط در محیط محلی وارد کن'
python tiingo_fx_adapter.py
```

خروجی شامل DXY و News با وضعیت UNKNOWN است و برای سیگنال‌دهی کامل آماده نیست. Token را در چت، اسکرین‌شات، کد یا فایل ZIP قرار نده.

## منابع رسمی

- REST FX: https://www.tiingo.com/documentation/forex
- FX WebSocket: https://www.tiingo.com/documentation/websockets/forex
- FX product/pricing: https://www.tiingo.com/products/forex-api
- General WebSocket connection: https://www.tiingo.com/documentation/general/connecting
