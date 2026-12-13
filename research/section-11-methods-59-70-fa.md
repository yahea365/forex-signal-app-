# بخش یازدهم — Price Path Intelligence: ممیزی روش‌های ۵۹ تا ۷۰

تاریخ ثبت: 2026-12-13
وضعیت: ثبت شرح پژوهشی ارائه‌شده و ممیزی مفهومی اولیه؛ بدون ادعای تأیید تجربی یا پذیرش اجرایی.

## جایگاه این بخش

این بخش از تولید مسیر به ارزیابی توزیع مسیر، ریسک وابسته به کل مسیر، وابستگی چنددارایی، اطلاعات، افق پیش‌بینی، کالیبراسیون، توقف تصمیم، پایش Drift، قابلیت معامله و سازگاری چندمقیاسی می‌پردازد.

این مجموعه یک فهرست پژوهشی شماره‌گذاری‌شده است؛ هنوز نباید آن را بدون حل تعارض نسخه‌بندی، معادل قطعی مدل ۵×۱۲ یا معماری اجرایی هشت موتور دانست.

## روش ۵۹ — Optimal Transport for Probabilistic Path Comparison

### تعریف
مقایسهٔ توزیع مسیرهای احتمالی با هزینهٔ انتقال جرم احتمالاتی:

\[
W_p(\mu,\nu)=
\left(
\inf_{\pi\in\Pi(\mu,\nu)}
\int d(x,y)^p\,d\pi(x,y)
\right)^{1/p}
\]

در این رابطه، \(\mu\) و \(\nu\) توزیع‌های مسیر، \(\pi\) یک coupling با حاشیه‌های تعیین‌شده و \(d\) هزینهٔ تطبیق دو مسیر است.

### گونه‌ها و ابزارهای مرتبط
- Wasserstein Distance؛
- Sliced Wasserstein؛
- Entropic/Sinkhorn Regularized OT؛
- Unbalanced Optimal Transport؛
- هزینه‌های مسیرمحور با مؤلفه‌های قیمت، زمان، نوسان و برخورد به موانع.

### نکتهٔ اصلاحی مهم
Dynamic Time Warping (DTW) روش هم‌ترازسازی/فاصلهٔ مسیر است، اما به‌خودی‌خود گونه‌ای از Optimal Transport نیست. می‌توان آن را در کنار OT مقایسه کرد یا از هزینهٔ مسیر الهام گرفت، ولی باید از نظر ریاضی جدا نام‌گذاری شود.

اگر هزینهٔ مرکب تعریف شود:
\[
d(X,Y)=\lambda_1d_{price}+\lambda_2d_{timing}
+\lambda_3d_{volatility}+\lambda_4d_{barrier}
\]
واحدها باید نرمال‌سازی شوند؛ وزن‌ها فقط روی train/validation انتخاب شوند؛ و اگر ادعای metric بودن داریم، خواص لازم مانند تقارن و نامنفی‌بودن و در صورت نیاز نامتمایزبودن و نابرابری مثلثی بررسی شوند. هر هزینهٔ مرکبی الزاماً metric نیست.

### کاربرد و محدودیت
مقایسهٔ مدل‌های Monte Carlo، Diffusion، TimeGAN و Neural SDE از منظر توزیع کامل مسیر. نتیجه به تعریف هزینه حساس است؛ OT ابزار ارزیابی/مقایسه است، نه موتور پیش‌بینی.

## روش ۶۰ — Functional Data Analysis (FDA)

### تعریف
هر مسیر در پنجره‌ای نرمال‌شده به‌صورت تابع در نظر گرفته می‌شود:
\[
X_i(\tau),\quad \tau\in[0,1]
\]

### روش‌های مهم
- Functional PCA؛
- Functional Regression؛
- Functional Clustering؛
- Functional Autoregressive Models؛
- Functional Outlier Detection؛
- Amplitude/Phase Variation Analysis.

### ارزش افزوده
تفکیک تغییر شکل مسیر از تغییر سرعت/زمان‌بندی؛ تحلیل شکست و بازگشت، اصلاح و ادامهٔ روند، و الگوهای چندروزه.

### محدودیت
هموارسازی ممکن است جهش‌ها را محو کند. هم‌ترازسازی و مشتق‌گیری نباید از آینده استفاده کنند؛ فیلترهای دوطرفه یا smoothing با دادهٔ پس از زمان تصمیم برای ارزیابی زنده ممنوع‌اند. مکمل احتمالی Signature methods است، اما گسترهٔ آماری آن متفاوت است.

## روش ۶۱ — Path-Dependent Risk and Drawdown Modeling

### تعریف
ریسک با ترتیب مسیر و قله‌ها/کف‌های میانی سنجیده می‌شود، نه فقط قیمت نهایی یا فاصله تا Stop Loss.

\[
M_t=\max_{s\le t}V_s,\qquad DD_t=M_t-V_t
\]

و یک کمیت هدف می‌تواند احتمال عبور بیشینهٔ افت از آستانه باشد:
\[
P\left(\max_{0\le s\le H}DD_{t+s}>d\mid\mathcal F_t\right)
\]

### معیارها
- Maximum/Conditional Drawdown؛
- Drawdown Duration و Recovery Time؛
- Ulcer Index؛
- Expected Shortfall؛
- First-Passage Drawdown Probability؛
- MAE/MFE و ریسک ترتیب برخورد به TP/SL.

### محدودیت و نقش
تعریف drawdown باید روشن کند که V نمایندهٔ equity، ارزش موقعیت یا منحنی بازده تجمعی است. معیارهای drawdown و زیان دنباله‌ای جایگزین یکدیگر نیستند. این روش لایهٔ ریسک مسیر است، نه موتور پیش‌بینی مستقل.

## روش ۶۲ — Multi-Asset Joint Trajectory Modeling

### تعریف
مدل‌سازی توزیع مشترک مسیر EUR/USD و GBP/USD:
\[
P(X^{EUR}_{t+1:t+H},X^{GBP}_{t+1:t+H}\mid\mathcal F_t)
\]

### خانواده‌ها
- Multivariate Gaussian Processes؛
- Copula-Based Trajectory Models؛
- Multivariate State-Space Models؛
- Cross-Asset Diffusion؛
- Dynamic Correlation؛
- Joint Monte Carlo.

### خروجی‌ها
احتمال حرکت مشترک، واگرایی و شوک مشترک؛ وابستگی هم‌زمان و دنباله‌ای باید سنجیده شوند.

### هشدار
DXY از نظر ترکیب ارزی با EUR/USD و GBP/USD مستقل نیست؛ استفاده از آن به‌عنوان شاهد مستقل می‌تواند دوباره‌شماری ایجاد کند. ساختار وزن‌دهی شاخص و هم‌پوشانی ارزها باید در طراحی ویژگی‌ها لحاظ شود. این روش لایهٔ وابستگی/سناریوسازی است.

## روش ۶۳ — Causal Discovery in Dynamic Market Systems

### هدف
کشف گراف‌های علّی فرضی با لحاظ ترتیب زمانی، خودهمبستگی و عوامل مخدوش‌گر.

### خانواده‌ها
- Granger Causality؛
- PCMCI و PCMCI+؛
- LPCMCI؛
- Nonlinear Causal Discovery؛
- Structural Causal Models؛
- Time-Varying Causal Graphs.

### الزامات
زمان واقعی انتشار خبر و نسخهٔ داده‌ای که در زمان تصمیم در دسترس بوده ثبت شود؛ عوامل مشترک و متغیرهای پنهان بررسی شوند؛ پایداری گراف در پنجره‌ها و رژیم‌ها آزموده شود؛ falsification و حساسیت به وقفه‌ها انجام شود.

### هشدار
تقدم زمانی، Granger predictability، Transfer Entropy یا Conditional MI به‌تنهایی علیت مداخله‌ای را اثبات نمی‌کنند. خروجی این روش فرضیه/ساختار قابل آزمون است، نه مجوز ادعای علیت قطعی.

## روش ۶۴ — Information-Theoretic Path Selection

### مفاهیم
\[
H(X)=-\sum_xp(x)\log p(x)
\]
\[
I(X;Y)=H(Y)-H(Y\mid X)
\]
و اطلاعات متقابل شرطی:
\[
I(X;Y\mid Z)
\]

Information Bottleneck به‌صورت کلی:
\[
\min I(X;Z)-\beta I(Z;Y)
\]

### کاربرد
تشخیص اطلاعات افزودهٔ خبر پس از کنترل DXY، شناسایی دوباره‌شماری بین موتورهای تحلیلی، و انتخاب سناریو/ویژگی.

### محدودیت
کاهش entropy الزاماً مطلوب نیست؛ ممکن است سناریوهای نادر حذف شوند یا مدل بیش‌ازحد مطمئن شود. تخمین MI در ابعاد بالا سوگیرانه/ناپایدار است؛ cross-fitting، آزمون permutation یا conditional null و تحلیل حساسیت لازم‌اند. PID وابسته به تعریف و روش تجزیه است. EVSI باید ارزش تصمیم مورد انتظار را پس از هزینهٔ اطلاعات بسنجد.

## روش ۶۵ — Adaptive Forecast Horizon and Time-to-Event Modeling

### هدف
تعیین افق پیش‌بینی با توجه به وضعیت بازار و توزیع زمان تا رخداد، نه الزاماً استفاده از افق ثابت.

\[
F(h\mid\mathcal F_t)=P(T\le h\mid\mathcal F_t),\qquad
S(h)=P(T>h\mid\mathcal F_t)
\]

برای رخدادهای رقیب، مانند TP، SL یا خروج ناشی از برگشت ساختار، از Competing Risks استفاده می‌شود.

### خانواده‌ها
- Dynamic Survival Models؛
- Discrete-Time Hazard Models؛
- DeepHit؛
- Dynamic Deep Survival؛
- Adaptive Horizon Selection؛
- Time-Varying Hazard Models.

### تمایز
این روش با روش‌های پیشین Time-to-Event/First-Passage هم‌پوشانی دارد. ارزش افزودهٔ مستقل آن فقط زمانی پذیرفته می‌شود که خروجی زمان رخداد را به انتخاب افق، cadence بازنگری و تصمیم عملی متصل کند و در برابر سیاست افق ثابت بهبود نشان دهد.

### محدودیت
تغییر افق با هر نوسان کوچک باعث بی‌ثباتی می‌شود. حداقل ماندگاری افق، آستانهٔ تغییر، hysteresis و هزینهٔ تغییر تصمیم باید تعریف شوند.

## روش ۶۶ — Conditional Path Calibration

### هدف
بررسی اعتبار احتمال‌های پیش‌بینی‌شده به‌صورت شرطی بر رژیم و زمینهٔ بازار.

برای رخداد A:
\[
P(A\mid\hat p(A)=p, C=c)\approx p
\]
که C می‌تواند رژیم، افق، نوسان، سشن، نوع سیگنال و فاصله تا موانع باشد.

### روش‌ها
- Isotonic Calibration؛
- Platt Scaling؛
- Beta Calibration؛
- Conditional/Group Calibration؛
- Multicalibration؛
- Regime-Conditional Calibration.

### خروجی‌های مهم
کالیبراسیون احتمال TP1/TP2/TP3، SL، تغییر ساختار و پوشش مسیر در زیرگروه‌های بازار.

### محدودیت
تقسیم بیش‌ازحد به زیرگروه‌ها نمونه را کم و عدم‌قطعیت را زیاد می‌کند. کالیبراتور باید روی دادهٔ جدا از آموزش مدل fit شود و با دادهٔ زمانی خارج از نمونه ارزیابی شود. هم‌پوشانی با روش‌های قبلی uncertainty/interval calibration باید بررسی شود.

## روش ۶۷ — Optimal Stopping and Sequential Decision Theory

### صورت کلی
\[
V_t=\max\{G_t,\;E[V_{t+1}\mid\mathcal F_t]\}
\]

که در آن G ارزش اقدام/توقف فوری و جملهٔ دوم ارزش ادامهٔ انتظار است.

### خانواده‌ها
- Optimal Stopping؛
- Sequential Probability Ratio Test؛
- Dynamic Programming؛
- POMDP؛
- Value of Information؛
- Sequential Decision Policies.

### کاربرد
حفظ یا لغو سیگنال، خروج در برابر ریسک برگشت، انتظار برای تأیید، بازنگری هدف/حدضرر و توقف تصمیم وقتی ارزش اطلاعات تازه ناچیز است.

### محدودیت
تابع ارزش به هزینهٔ معامله، لغزش، اسپرد، محدودیت اجرا و تابع زیان وابسته است. سیاست باید در برابر بیش‌برازش تاریخی، هزینهٔ تغییر تصمیم و قیود اجرایی آزموده شود. این لایهٔ تصمیم/چرخهٔ عمر است، نه پیش‌بینی‌گر مستقل.

## روش ۶۸ — Online Drift Detection and Path Model Monitoring

### انواع تغییر
- Covariate Shift؛
- Concept Drift؛
- Calibration Drift.

### روش‌ها
- CUSUM؛
- Page-Hinkley؛
- ADWIN؛
- Sequential Change-Point Detection؛
- Residual Monitoring؛
- Online Calibration Monitoring.

### پایش
خطای پیش‌بینی، امتیاز احتمالاتی، خطای کالیبراسیون، تغییر توزیع ورودی و احتمال تغییر رژیم باید جدا ثبت شوند.

### قاعدهٔ حاکمیتی
هشدار Drift نباید خودکار و فوری موتور را حذف یا وزن آن را شدیداً تغییر دهد. ابتدا هشدار، سپس تأیید در Shadow، ارزیابی پایداری و بعد تصمیم کنترل‌شده. نرخ هشدار کاذب و تأخیر کشف نیز باید سنجیده شوند.

## روش ۶۹ — Execution-Aware Price Path Modeling

### هدف
مدل‌سازی مسیر قابل معامله به‌جای اتکا به قیمت نموداری/منتشرشده.

برای خرید، تقریب اجرایی:
\[
P_{entry}\approx Ask_t,\qquad P_{exit}\approx Bid_{t+h}
\]
و برای فروش جهت Bid/Ask معکوس می‌شود.

\[
R_{net}=R_{gross}-C_{spread}-C_{slippage}
-C_{commission}-C_{other}
\]

### خانواده‌ها
- Bid/Ask Path Modeling؛
- Spread-Conditional Forecasting؛
- Slippage Distribution Modeling؛
- Latency-Aware Forecasting؛
- Liquidity-Conditional Path Modeling؛
- Net-Barrier Hitting Probability.

### ارزش افزوده
احتمال برخورد قیمت قابل اجرا به TP پیش از SL، پس از spread و لغزش، از احتمال برخورد mid-price یا قیمت نمودار مهم‌تر است.

### محدودیت
مدل باید quote timestamp، اندازه/عمق قابل دسترس در صورت وجود، latency، قواعد اجرای سفارش، partial fill و لغزش را لحاظ کند. اگر دادهٔ سطح سفارش موجود نیست، محدودیت این تقریب صریح ثبت شود. این لایهٔ تبدیل پیش‌بینی به ارزیابی اقتصادی است.

## روش ۷۰ — Multi-Resolution Path Coherence

### هدف
بررسی سازگاری پیش‌بینی در مقیاس‌های زمانی مختلف بدون تحمیل یکسان‌بودن جهت تمام افق‌ها.

\[
P(X_{future}\mid\mathcal F_{M5},\mathcal F_{M15},
\mathcal F_{H1},\mathcal F_{H4},\mathcal F_{D1})
\]

### خانواده‌ها
- Hierarchical Time-Series Forecasting؛
- Multi-Scale State-Space Models؛
- Wavelet-Based Multi-Resolution Analysis؛
- Cross-Horizon Consistency Constraints؛
- Temporal Aggregation؛
- Hierarchical Probabilistic Forecasting.

### سه نوع سازگاری
1. قیمت: مسیرهای تجمیع‌شده در افق‌ها از نظر حسابی/زمانی سازگار باشند.
2. زمانی: حرکت کوتاه‌مدت در متن مسیر بلندمدت قابل توضیح باشد.
3. احتمالاتی: توزیع‌های افق‌های مختلف تعارض غیرقابل توجیه نداشته باشند.

### محدودیت
حرکت صعودی M5 می‌تواند اصلاحی درون روند نزولی H4 باشد؛ بنابراین سازگاری به معنی اجبار جهت یکسان نیست. باید قیود aggregation، هم‌پوشانی افق‌ها و وابستگی خطاها به‌درستی لحاظ شوند.

## ماتریس نقش روش‌های ۵۹ تا ۷۰

| روش | حوزه | نقش غالب | نوع مؤلفه |
|---|---|---|---|
| ۵۹ | Optimal Transport | مقایسهٔ توزیع مسیر | ارزیابی |
| ۶۰ | FDA | نمایش و تحلیل شکل مسیر | ویژگی/تحلیل |
| ۶۱ | Path-Dependent Risk | ریسک کل مسیر | ریسک |
| ۶۲ | Joint Trajectory | وابستگی چنددارایی | مدل مشترک |
| ۶۳ | Causal Discovery | ساختار علّی فرضی | تحلیل |
| ۶۴ | Information Theory | انتخاب اطلاعات و سناریو | انتخاب/کنترل |
| ۶۵ | Adaptive Horizon | افق و زمان رخداد | زمان‌بندی پیش‌بینی |
| ۶۶ | Conditional Calibration | اعتبار احتمال‌ها | کالیبراسیون |
| ۶۷ | Optimal Stopping | توقف/ادامهٔ تصمیم | تصمیم‌گیری |
| ۶۸ | Drift Detection | سلامت و تغییر مدل | پایش |
| ۶۹ | Execution-Aware Paths | قیمت قابل اجرا و هزینه | اجرا/ارزیابی اقتصادی |
| ۷۰ | Multi-Resolution Coherence | هماهنگی افق‌ها | هماهنگ‌سازی |

## روابط مکمل و هم‌پوشانی‌های کلیدی

- ۵۹ با ۵۶ مکمل است: Proper Scoring Rules کیفیت احتمالات را می‌سنجد؛ OT فاصلهٔ هندسی/توزیعی مسیرها را.
- ۶۰ با ۵۱ هم‌پوشانی دارد، اما FDA چارچوب آماری وسیع‌تری برای دادهٔ تابعی است.
- ۶۱ با First-Passage و ریسک TP/SL مرتبط است، ولی drawdown و ترتیب مسیر را نیز پوشش می‌دهد.
- ۶۲ با ۶۳ و ۶۴ ارتباط دارد؛ مدل مشترک وابستگی را می‌آموزد، کشف علّی ساختار فرضی را بررسی می‌کند و نظریه اطلاعات ارزش افزوده را می‌سنجد.
- ۶۵ با Survival/First-Passage قبلی هم‌پوشانی دارد؛ باید ارزش افزودهٔ انتخاب افق اثبات شود.
- ۶۶ با کالیبراسیون و پیش‌بینی احتمالاتی قبلی هم‌پوشانی دارد؛ شرطی‌بودن و multicalibration وجه تمایز پیشنهادی است.
- ۶۷ لایهٔ تصمیم‌گیری است، نه موتور پیش‌بینی.
- ۶۸ لایهٔ پایش است، نه مدل مولد سیگنال.
- ۶۹ لایهٔ execution-aware است و باید با دادهٔ Bid/Ask و هزینهٔ واقعی آزموده شود.
- ۷۰ لایهٔ سازگاری زمانی است؛ نباید استقلال تصمیم سه افق را از بین ببرد.

## دروازه‌های آزمون پذیرش

برای هر روش:
1. تعریف ریاضی و پیاده‌سازی بازبینی‌پذیر؛
2. کنترل look-ahead، leakage و هم‌پوشانی پنجره‌ها؛
3. baseline و ablation؛
4. Conditional Information Gain در صورت ادعای اطلاعات افزوده؛
5. Proper Score و آزمون کالیبراسیون برای خروجی احتمالاتی؛
6. Walk-Forward، رژیم‌ها و bootstrap بلوکی؛
7. هزینهٔ محاسباتی و تأخیر؛
8. آزمون Bid/Ask و هزینه‌های اجرا برای ادعای اقتصادی؛
9. ثبت نتیجهٔ منفی و عدم‌قطعیت؛
10. پذیرش اجرایی فقط پس از اثبات ارزش افزوده و سازگاری با حاکمیت معماری.

## جمع‌بندی وضعیت

روش‌های ۵۹ تا ۷۰ در این سند به‌عنوان ۱۲ موضوع/روش پژوهشی ثبت شده‌اند. این ثبت به معنای ۱۲ موتور مستقل نیست. روش‌های ارزیابی، ریسک، تحلیل، پایش، تصمیم و اجرا باید در نقش درست خود باقی بمانند.

گام بعد: ممیزی انسجام علمی کل فهرست ۱ تا ۷۰، حل تعارض شماره‌گذاری و خانواده‌بندی، شناسایی وابستگی و دوباره‌شماری، و سپس تهیهٔ نقشهٔ اتصال محتاطانه به معماری هشت موتور. هیچ روش به معماری اجرایی اضافه نشده است.
