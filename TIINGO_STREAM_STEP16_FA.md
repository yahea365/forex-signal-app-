# گزارش مرحله ۱۶ — کلاینت WebSocket و اتصال اولیه به چرخه اسکن

تاریخ: ۵ دسامبر ۲۰۲۶

## موارد پیاده‌سازی‌شده

- فایل `tiingo_fx_stream.py` اضافه شد و با `websocket-client` کار می‌کند.
- اتصال به endpoint رسمی `wss://api.tiingo.com/fx` و ارسال پیام subscribe با `service=fx` و `thresholdLevel=5`.
- نگهداری آخرین quote معتبر EURUSD و GBPUSD.
- رد quoteهای خارج از ترتیب زمانی؛ داده قدیمی‌تر جایگزین quote جدیدتر نمی‌شود.
- reconnect خودکار با تأخیر افزایشی محدود (از ۱ تا ۳۰ ثانیه).
- ping هر ۲۰ ثانیه و timeout ده ثانیه.
- خطاها به‌صورت محدود و بدون چاپ متن دلخواه کتابخانه یا Token ثبت می‌شوند.
- اگر callback مصرف‌کننده خطا بدهد، پردازش پیام‌های بعدی متوقف نمی‌شود.
- API هنگام شروع اسکن، اگر `TIINGO_API_TOKEN` در محیط سرور موجود باشد، جریان را شروع می‌کند؛ با توقف اسکن، جریان نیز بسته می‌شود.
- endpoint تشخیصی `GET /api/provider/tiingo/status` اضافه شد.
- quoteهای دریافت‌شده در snapshot فعلی ادغام می‌شوند؛ DXY، اخبار و کندل‌ها از این مسیر ساخته یا جعل نمی‌شوند.

## تست‌ها

- کل تست‌ها: **۶۲ موفق**.
- تست‌های جدید: نبود Token، دریافت quote، رد پیام قدیمی، مدیریت خطای callback، عدم افشای Token در خطا و وضعیت quote تازه/ناموجود.
- تست‌ها با پیام‌های ساختگی و بدون اتصال اینترنت/حساب Tiingo اجرا شدند.

## محدودیت‌های مهم

- هنوز Token واقعی در اختیار نیست و WebSocket زنده به Tiingo وصل نشده است.
- اتصال WebSocket فقط قیمت Bid/Ask را تأمین می‌کند؛ کندل‌های M5/M15/H1/H4/D1 باید از مسیر تاریخچه REST به‌روزرسانی شوند.
- DXY و تقویم اقتصادی هنوز تأمین‌کننده مستقل ندارند؛ در نتیجه موتور تحلیل باید WAIT بماند.
- reconnect در تست شبکه واقعی یا قطع و وصل اینترنت آزمایش نشده است.
- برنامه هنوز PWA است، نه APK بومی اندروید.
- endpointهای محلی API برای استقرار عمومی ایمن نشده‌اند؛ پیش از VPS باید احراز هویت، TLS، محدودیت نرخ و کنترل دسترسی اضافه شود.

## راه‌اندازی محلی پس از دریافت Token (اختیاری و فقط در دستگاه خود کاربر)

```bash
export TIINGO_API_TOKEN='توکن را در محیط محلی وارد کن'
python -m uvicorn app.api_server:app --host 127.0.0.1 --port 8765
```

با زدن شروع اسکن، برنامه تلاش می‌کند WebSocket را باز کند. وضعیت از این مسیر قابل بررسی است:

`GET /api/provider/tiingo/status`

Token را داخل چت، سورس، گزارش یا ZIP قرار نده.

## مرجع رسمی

- Forex REST: https://www.tiingo.com/documentation/forex
- Forex WebSocket: https://www.tiingo.com/documentation/websockets/forex
- Connecting: https://www.tiingo.com/documentation/general/connecting
