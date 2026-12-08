# ELIA Scenario Forecast V1

وضعیت: پژوهشی و مستقل؛ بدون اتصال به production و بدون اجرای معامله.

این ماژول پیش‌بینی قطعی یا احتمال تولید نمی‌کند. برای هر snapshot بسته‌شده، سه سناریوی شرطی می‌سازد:
- صعودی: شرط عبور و بسته‌شدن بالای سقف مرجع + buffer مبتنی بر ATR؛
- نزولی: شرط بسته‌شدن زیر کف مرجع - buffer؛
- خنثی: ماندن قیمت در دامنه مرجع.

هر سناریو سطح فعال‌سازی شرطی و سطح ابطال ساختاری دارد. این سطوح stop-loss یا take-profit نیستند. خروجی به‌صورت جداگانه جهت پیشرو را از ELIA V2 می‌گیرد؛ scenario module خودش جهت را حدس نمی‌زند.

## مبنای پژوهشی
- پیش‌بینی نوسان با انتخاب رویدادهای کلان و seasonality درون‌روزی می‌تواند بهبود یابد؛ پس activity/risk باید از direction جدا بماند. Martins & Lopes (2025): https://www.sciencedirect.com/science/article/pii/S1062976925001140
- walk-forward، هزینه معامله و benchmarkهای ساده باید اجباری باشند؛ Enkhbayar & Ślepaczuk (2025): https://www.sciencedirect.com/science/article/pii/S095741742501351X
- نتایج ML در FX ممکن است اندک و شکننده باشند و retraining دوره‌ای لازم است؛ Reikard (2026): https://www.tandfonline.com/doi/full/10.1080/10168737.2026.2630319
- ensemble هزینه‌محور چندپنجره‌ای و walk-forward غیرهمپوشان یک الگوی قابل آزمون است، نه تضمین edge؛ Complexity (2026): https://onlinelibrary.wiley.com/doi/10.1155/cplx/1155228

## محدودیت‌ها
- سطوح صرفاً شرطی‌اند؛ هیچ دستور ورود، SL/TP یا probability نیستند.
- فقط OHLC بسته‌شده استفاده می‌شود.
- داده اقتصادی، DXY و جریان سفارش در این ماژول وارد نشده‌اند.
- قبل از استفاده عملی باید با Bid/Ask و هزینه واقعی، برچسب‌های آینده و walk-forward ارزیابی شود.
