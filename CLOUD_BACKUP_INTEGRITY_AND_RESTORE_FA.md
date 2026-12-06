# راهنمای تمامیت پشتیبان و بازیابی ابری

## ایجاد نسخه پشتیبان چرخشی
`npm run cloud:backup-rotate -- <directory> --keep 14`

هر نسخه جدید دارای فایل `.manifest.json` است. مانیفست SHA-256 را با اندازه و نام فایل نگهداری می‌کند.

## بررسی مانیفست
`python scripts/cloud_backup_manifest.py <path-to-backup>` برای ساخت مانیفست و
`python scripts/cloud_backup_manifest.py <path-to-backup> --verify` برای بررسی آن.

## تمرین بازیابی محلی
`npm run cloud:restore-drill`
این فرمان backup را به یک دیتابیس موقت جداگانه بازمی‌گرداند و schema fingerprint، تعداد ردیف‌ها و سلامت SQLite را مقایسه می‌کند. دیتابیس اصلی تغییر نمی‌کند.

## تفسیر صحیح
PASS در این تمرین فقط بازیابی محلی از یک فایل backup را اثبات می‌کند؛ به معنی backup خارج از میزبان یا بازیابی روی سرور ابری واقعی نیست. برای پذیرش production باید فایل backup در مقصد مستقل/رمزشده ذخیره و restore روی میزبان staging جداگانه انجام شود.
