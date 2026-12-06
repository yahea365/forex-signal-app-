# گزارش سخت‌سازی مراحل ۱۱۰۱ تا ۱۱۱۰
تاریخ: ۶ دسامبر ۲۰۲۶

## تغییرات کد
1. اتصال دروازه ممیزی کندل به مسیر اجرای اسکن فوری و اسکن دوره‌ای در `app/api_server.py`.
2. جلوگیری از اجرای موتور استراتژی در حالت WAIT؛ خروجی چهارگانه EURUSD/GBPUSD و SCALP/SWING با وضعیت WAIT ثبت می‌شود.
3. تثبیت `execution_enabled=false` در مرز API حتی پس از عبور از دروازه داده.
4. رد timestampهای bool/اعشاری در ممیزی کندل و رد قیمت‌های bool در ممیزی Bid/Ask.
5. افزودن آزمون‌های end-to-end برای endpoint ممیزی، مسیر واقعی اسکن، fail-closed و عدم دستکاری snapshot.

## آزمون‌ها
- پایه پیش از این بسته: ۷۷۷ passed و ۶ subtests passed.
- پس از تغییرات: ۷۸۴ passed و ۶ subtests passed.
- Python compileall: موفق.
- Node.js syntax check برای `app/static/sw.js`: موفق.
- `app/static/app.js` وجود ندارد و در نتیجه برای آن فایل آزمون syntax قابل اجرا نیست؛ رابط کاربری از ساختار فعلی HTML/دارایی‌های موجود استفاده می‌کند.

## مرزهای تأیید
- این آزمون‌ها محلی و خودکارند؛ اتصال واقعی provider، اعتبار کلید API، TLS/staging، داده مستقل زنده، APK بومی، نصب روی گوشی و Push واقعی را اثبات نمی‌کنند.
- این بسته مجوز انتشار صادر نمی‌کند و هیچ سفارش معاملاتی نمی‌فرستد.
- وضعیت‌های ایمنی: `execution_enabled=false`, `deployment_allowed=false`, `orders_sent=0`.
