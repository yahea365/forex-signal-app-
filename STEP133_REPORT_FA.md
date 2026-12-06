# گزارش مرحله ۱۳۳ — واردکننده آفلاین Quote CSV با قرنطینه ردیفی

## خروجی
- `quote_csv_importer_step133.py` افزوده شد.
- CSV باید شامل `symbol,source_timestamp,received_timestamp,bid,ask,provider` باشد.
- timestampهای ISO-8601 بدون timezone رد می‌شوند؛ timestampهای پذیرفته‌شده به UTC میلی‌ثانیه تبدیل می‌شوند.
- نمادهای مجاز EUR/USD و GBP/USD هستند.
- Bid/Ask باید مثبت و finite باشند و Ask نباید از Bid کمتر باشد.
- زمان دریافت نباید پیش از زمان منبع باشد.
- duplicate و out-of-order برای هر نماد جداگانه قرنطینه می‌شوند.
- خطای یک ردیف، ردیف‌های مستقل بعدی را متوقف نمی‌کند؛ شماره خط و علت رد ثبت می‌شود.
- خروجی شامل SHA-256 فایل و QuoteRecordهای نرمال‌شده است.

## محدودیت ایمنی
این ورودی‌گیر فقط آفلاین است. خروجی صریحاً `is_live=false`، `signal_eligible=false` و `execution_enabled=false` دارد. واردکردن فایل به معنی احراز اصالت provider یا مجوز استفاده از داده نیست و این خروجی هنوز به اسکن سیگنال متصل نشده است.

## آزمون
- `tests/test_quote_csv_importer_step133.py`: دو تست موفق.
- آزمون‌ها timezone اجباری، Ask/Bid ناسازگار، duplicate timestamp و receive-before-source را پوشش می‌دهند.

## مرحله بعد
۱۳۴: تست سازگاری و قرارداد با QuoteRecordهای قبلی، کنترل headerهای اختیاری provider_symbol، و خروجی گزارش ممیزی قابل بازبینی؛ بدون تغییر دفترهای append-only قبلی.
