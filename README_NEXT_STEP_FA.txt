ادامه پروژه Forex از نسخه مراحل ۱۸۶۱ تا ۲۱۶۰.

فایل مبنا: forex_project_hardening_1861-2160_2026-12-06.zip
آخرین مرحله کدنویسی: ۲۱۶۰
آخرین آزمون کل: ۹۶۰ passed و ۶ subtests passed.
آزمون‌های جدید این بسته: ۲۸.

افزوده‌ها: قرارداد fixture نسخه‌بندی‌شده، manifest شواهد SHA-256، پشتیبان‌گیری قابل‌راستی‌آزمایی SQLite، ماتریس خطای fail-closed و دروازه کامل‌بودن شواهد.
گزارش: STEP1861_2160_RELEASE_EVIDENCE_REPORT_FA.md

محدودیت مهم: این بسته APK تولید نمی‌کند. پروژه همچنان PWA است. Provider زنده، TLS/staging، Push واقعی و نصب روی Android واقعی تأیید نشده‌اند. برای APK باید مسیر wrapper/native و وجود Android SDK/Gradle بررسی و سپس build/device test واقعی انجام شود.

هدف قطعی: فقط تحلیل و سیگنال؛ هیچ معامله خودکاری انجام نمی‌شود. خط قرمزها: execution_enabled=false، deployment_allowed=false، orders_sent=0.

دستور ادامه: ZIP را استخراج کن؛ گزارش و نقشه‌راه را بخوان؛ ابتدا کل pytest را اجرا کن؛ سپس از مرحله ۲۱۶۱ ادامه بده. اولویت بعدی بررسی عملی ساخت APK و آزمون موبایل است. هیچ credential واقعی داخل چت یا ZIP قرار نگیرد.
