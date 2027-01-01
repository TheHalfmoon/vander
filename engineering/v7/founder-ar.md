# تقرير المؤسس عن المرحلة السابعة وجولات التكامل اللاحقة

**القرار هو إبقاء الإطلاق معلقاً.** جرى فحص المتطلبات الثلاثين بالترتيب. قُبلت ثلاثة ضمن نطاقها، واكتملت هندسة ستة بانتظار التأهيل، وبقي 21 جزئياً. لم يُصنّف أي منها كغير منفذ أو مؤجل بموافقة أو متوقف بالكامل على طرف خارجي. من أصل 71 هناك 38 مقبولاً و6 بانتظار التأهيل و21 جزئياً و6 خارجية هي R025 وR063 وR065 وR067 وR068 وR070. إضافات المرحلة الثانية العشر منفصلة. من [أوامر العمل العشرين](work-orders.csv) قُبل W00 وبقي W03 مشروطاً و18 جزئياً.

## سجل القرارات

A مقبول، B مكتمل هندسياً وينتظر تأهيلاً، C جزئي. تشير كل وصلة إلى النسخة المثبتة للدليل أو المراجعة. تعرض [البيانات الكاملة](closure.csv) معرّفات النسخ كاملة والعمل المتبقي لكل بند. تعني النتيجة الجزئية أن التغطية غير مكتملة حتى إن نجحت الاختبارات المتاحة.

|البند|الأصل|التنفيذ|التكامل|الاختبار|المراجعة|دليل SHA|المتطلب الخارجي|القرار|
|---|---|---|---|---|---|---|---|---|
|R027|جزئي|ناجح|ناجح|ناجح|[ناجح](https://github.com/TheHalfmoon/vander/blob/2abbacb52218bd811e8c87808cef2618c21b84cf/engineering/v7/pg-review.md)|[188c2b20e4c7](https://github.com/TheHalfmoon/vander/blob/188c2b20e4c76e179250075dc994b13b8437aa0c/engineering/v7/pg.md)|مضيف مستقل وتقييم أمني|B|
|R028|جزئي|ناجح|ناجح|ناجح|[ناجح](https://github.com/TheHalfmoon/vander/blob/e37fbb670f1b6c04f1248aa0bf7fde9b33374b2f/engineering/v7/identity-review.md)|[c55fb0116eb3](https://github.com/TheHalfmoon/vander/blob/c55fb0116eb382d64a1a0500e82884571e93a925/engineering/v7/wire.md)|لا شيء|A|
|R029|جزئي|ناجح|ناجح|ناجح|[ناجح](https://github.com/TheHalfmoon/vander/blob/e37fbb670f1b6c04f1248aa0bf7fde9b33374b2f/engineering/v7/identity-review.md)|[4b157f287945](https://github.com/TheHalfmoon/vander/blob/4b157f287945936d3190dd1b57c2572dd7025e08/engineering/v7/identity.md)|موفر هوية مُدار ومراجعة أمنية|B|
|R023|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/964544dd3301feb630cda512d22922f9c41aa3b8/engineering/v7/panel-a.md)|[7bff042fadac](https://github.com/TheHalfmoon/vander/blob/7bff042fadac9bf341ab1d21c012a46701378787/engineering/v7/provenance.md)|إثباتات الناشر وحقوق التوزيع|C|
|R024|جزئي|ناجح|ناجح|ناجح|[ناجح](https://github.com/TheHalfmoon/vander/blob/193d38226bcaf189c2fe43891bdb1d894e92ea6c/engineering/v7/upgrade-review.md)|[c3bf8da3fe84](https://github.com/TheHalfmoon/vander/blob/c3bf8da3fe843587fc51bf2e6f49b7b1ede0b579/engineering/v7/upgrade.md)|نطاق توزيع معتمد وإذن إنتاج|B|
|R030|جزئي|ناجح|ناجح|ناجح|[ناجح](https://github.com/TheHalfmoon/vander/blob/e689880ccd4278f91a3a79f11ca0c58d9b33034b/engineering/v7/guardian-review.md)|[a0c3e54fde9a](https://github.com/TheHalfmoon/vander/blob/a0c3e54fde9ac27bba8ea8579271b903f0f63d54/lab/test_guardian.py)|سلطة مستقلة ومضيف فعلي ومراجعة أمنية|B|
|R031|متعذر|ناجح|ناجح|ناجح|[ناجح](https://github.com/TheHalfmoon/vander/blob/a5af2af12ad2110d556d1c0270945099420995ce/engineering/v7/native-review.md)|[f99353ca7d34](https://github.com/TheHalfmoon/vander/blob/f99353ca7d34368d3d8b409e6f284c6866f699a1/engineering/v7/native/matrix/README.md)|لا شيء|A|
|R032|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/6510aed36b318c41674188fb6322a7bd0fcb6f1c/engineering/v7/grant-review.md)|[bc7dc96d26c0](https://github.com/TheHalfmoon/vander/blob/bc7dc96d26c064ba56788f07830623db652123cc/engineering/v7/grants.md)|مصدر تمويل وصلاحية معتمدان|C|
|R033|جزئي|ناجح|ناجح|ناجح|[ناجح](https://github.com/TheHalfmoon/vander/blob/12e291b8d7240cecad763119666af0978a931358/engineering/v7/reconciliation-review.md)|[7a88cddaf2df](https://github.com/TheHalfmoon/vander/blob/7a88cddaf2df5fc4b45b0a465208bcc979e719e1/engineering/v7/reconciliation.md)|معالج مستقل وتحقق تجاري|B|
|R036|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/78324f473a2e36c9f2da54fe76eef8e025d40390/engineering/v7/interval-review.md)|[82be5536cbc6](https://github.com/TheHalfmoon/vander/blob/82be5536cbc6c1eeb1af28688a9bd157fb6bd8ef/engineering/v7/intervals.md)|مضيف مستقل وتأهيل العتاد|C|
|R037|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/6ed5c3405260c7955e08edaf799a8a1f0407d653/engineering/v7/sleep-review.md)|[3cd908c5edbf](https://github.com/TheHalfmoon/vander/blob/3cd908c5edbf55e7c8150aa1df758a1e1c9fd126/engineering/v7/sleep.md)|مضيف وتخزين دائم مؤهلان|C|
|R038|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/6ed5c3405260c7955e08edaf799a8a1f0407d653/engineering/v7/sleep-review.md)|[3cd908c5edbf](https://github.com/TheHalfmoon/vander/blob/3cd908c5edbf55e7c8150aa1df758a1e1c9fd126/engineering/v7/vault.md)|حفظ مستقل وإدارة مفاتيح|C|
|R039|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/6ed5c3405260c7955e08edaf799a8a1f0407d653/engineering/v7/isolation-review.md)|[0cb0797236d4](https://github.com/TheHalfmoon/vander/blob/0cb0797236d428677f9fe10246f958007e77790d/engineering/v7/jailer.md)|مضيف معزول وتفويض الإدخال والإخراج|C|
|R040|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/6ed5c3405260c7955e08edaf799a8a1f0407d653/engineering/v7/isolation-review.md)|[336b61703b0c](https://github.com/TheHalfmoon/vander/blob/336b61703b0c344902aa05e41e1a08c212a79281/engineering/v7/network.md)|بيئة خروج شبكي معتمدة|C|
|R041|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/af6f20939b24997c9a6d0c86fb4cbf0e6dd823ee/engineering/v7/edge-review.md)|[d4b77aa3cfd9](https://github.com/TheHalfmoon/vander/blob/d4b77aa3cfd9a5877908bbf9e793f94d57446c69/engineering/v7/stream.md)|بوابة موثوقة ومراجعة عزل|C|
|R042|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/964544dd3301feb630cda512d22922f9c41aa3b8/engineering/v7/appeal-panel.md)|[964544dd3301](https://github.com/TheHalfmoon/vander/blob/964544dd3301feb630cda512d22922f9c41aa3b8/engineering/v7/incidents.md)|مكافحة احتيال واستئناف مستقل|C|
|R045|جزئي|ناجح|ناجح|ناجح|[ناجح](https://github.com/TheHalfmoon/vander/blob/cd14b3ce700671bfc14c5bb923c229b845b04338/engineering/v7/parity-panel.md)|[964544dd3301](https://github.com/TheHalfmoon/vander/blob/964544dd3301feb630cda512d22922f9c41aa3b8/engineering/v7/terminal.md)|لا شيء|A|
|R046|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/a4a27f31d7491b0b5dd63771603af7c624f07de3/engineering/v7/catalog-review.md)|[a06930696a59](https://github.com/TheHalfmoon/vander/blob/a06930696a59e6cc5bf8597a8039823ef33b8c0c/engineering/v7/catalog.md)|حقوق توزيع وتوقيع إنتاجي|C|
|R048|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/641028b810cd734a64a6dbe8a08eec2fe97bea76/engineering/v7/payment-review.md)|[9a29c9cc6fd2](https://github.com/TheHalfmoon/vander/blob/9a29c9cc6fd2ec169fd792af1f517d2d2e794842/engineering/v7/payment.md)|حساب اختبار وكشف تسوية مستقل|C|
|R049|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/641028b810cd734a64a6dbe8a08eec2fe97bea76/engineering/v7/record-review.md)|[4743c3673b7e](https://github.com/TheHalfmoon/vander/blob/4743c3673b7ef2aa3b059fb56ef97a7e6dbd603e/engineering/v7/recording.md)|مراجعة خصوصية وحفظ مفاتيح|C|
|R050|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/7131952aeb6899efaa874b52c8ab2d8989de79ff/engineering/v7/vm-review.md)|[d058406ee7dc](https://github.com/TheHalfmoon/vander/blob/d058406ee7dc1679624ad1787d35019de886b235/engineering/v7/desktop.md)|تأهيل X11 ومراجعة نشر|C|
|R051|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/964544dd3301feb630cda512d22922f9c41aa3b8/engineering/v7/panel-b.md)|[7bff042fadac](https://github.com/TheHalfmoon/vander/blob/7bff042fadac9bf341ab1d21c012a46701378787/engineering/v7/fanout.md)|تأهيل مضيف مستقل|C|
|R052|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/7131952aeb6899efaa874b52c8ab2d8989de79ff/engineering/v7/ops-review.md)|[df8a5ade4794](https://github.com/TheHalfmoon/vander/blob/df8a5ade479448376f5bcdc56484030f089dc9f4/engineering/v7/volumes.md)|تأهيل عزل التخزين|C|
|R053|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/7131952aeb6899efaa874b52c8ab2d8989de79ff/engineering/v7/ops-review.md)|[0ca1303d9f7f](https://github.com/TheHalfmoon/vander/blob/0ca1303d9f7f22d9fc2bb9ca16117d09554b640a/engineering/v7/placement.md)|تجربة متعددة المضيفين|C|
|R054|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/7131952aeb6899efaa874b52c8ab2d8989de79ff/engineering/v7/ops-review.md)|[22b9f7ff0cc3](https://github.com/TheHalfmoon/vander/blob/22b9f7ff0cc3bf42cacb4d17b97ad5dd03ac3916/engineering/v7/deploy.md)|عتاد واعتمادات مستقلة|C|
|R055|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/7131952aeb6899efaa874b52c8ab2d8989de79ff/engineering/v7/ops-review.md)|[fed909b747fd](https://github.com/TheHalfmoon/vander/blob/fed909b747fdb2ebfd9efcf14f419a48076b20ac/engineering/v7/provider.md)|حسابات مزود وساعة ومخزن ثقة مستقلان|C|
|R056|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/c934d5eeac3914e77c51d6d3f4ad55a4260d1f54/engineering/v7/last-review.md)|[6dd533c920b0](https://github.com/TheHalfmoon/vander/blob/6dd533c920b0ac90730e461e5e44643f701004ba/engineering/v7/deletion.md)|سجل مرجعي مستقل وسياسة احتفاظ|C|
|R066|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/c934d5eeac3914e77c51d6d3f4ad55a4260d1f54/engineering/v7/last-review.md)|[f48e23781497](https://github.com/TheHalfmoon/vander/blob/f48e23781497d1cd6e586ae530a1b1f317135341/engineering/v7/patches.md)|اعتماد أمني واستجابة للحوادث|C|
|R069|متعذر|ناجح|ناجح|ناجح|[ناجح](https://github.com/TheHalfmoon/vander/blob/c934d5eeac3914e77c51d6d3f4ad55a4260d1f54/engineering/v7/client-review.md)|[ca5d64bc3004](https://github.com/TheHalfmoon/vander/blob/ca5d64bc30045b0f93647fb444d4053c9bb9d95e/engineering/v7/capabilities.md)|عتاد GPU وتأهيل النظام والمراجعة القانونية|B|
|R071|جزئي|جزئي|جزئي|جزئي|[جزئي](https://github.com/TheHalfmoon/vander/blob/964544dd3301feb630cda512d22922f9c41aa3b8/engineering/v7/panel-c.md)|[7bff042fadac](https://github.com/TheHalfmoon/vander/blob/7bff042fadac9bf341ab1d21c012a46701378787/engineering/v7/compatibility.md)|اختبار عمل العميل|C|

## ماذا تغيّر

في [المراحل السابقة](../v6/acceptance.md) كانت الأعداد بالترتيب المقبول والجزئي والمتعذر 20 و41 و10 في V1 وV2، ثم 35 و28 و8 من V3 إلى V6. بلغ عدد الاختبارات المتميزة المسجلة في أول خمس مراحل 79 ثم 117 ثم 186 ثم 221 ثم 223. مجموعات V6 وما بعدها متداخلة. لا يجوز جمعها. عند انتهاء المرور الأول في V7 قُبل بندان من الثلاثين. بعد التكامل قُبل R045 أيضاً إثر [مراجعة مستقلة](parity-panel.md) لرأس التنفيذ e80546bb558b7fbbfbeb86a978404b2a077eaa11.

على WSL2 شغّلنا ضيوف Firecracker حقيقيين ببيانات اصطناعية، مع إيقاف واستعادة وتفرع وحساب استخدام. الطرفية محصورة في حاسبة محددة. تحققت أربع واجهات من الإلغاء والمهلة وانتهاء الصلاحية وسحب المفتاح. عولج بقاء المخرجات بعد الإنهاء وعند فتح قاعدة قديمة. اجتاز [التثبيت](self-hosted.md) نسختين فعليتين موقعتين محلياً وخمس بيئات منتهية، مع استعادة وعودة إلى إصدار مصحح وبقاء اعتماد محذوف محجوباً. سطح المكتب ضيف مستقل. تظل صلاحية التوزيع والتمهيد المستقل وحذف سائر فئات البيانات مفتوحة.

تشرح [خريطة التنفيذ](implementation.md) و[مصادر الشيفرة](source-reuse.md) ما أُعيد استخدامه وتعديله وكتابته. بقيت آلية الدفع اصطناعية، وعمليات BYOC ومزودي المؤسسات خططاً محلية، والربط مع مكتبات المزودين محدوداً بدورة الحياة. لا يوجد إثبات لتشغيل عملاء غير موثوقين أو لشبكة ضيوف إنتاجية. لا نوصي بإعادة كتابة العامل بلغة أخرى بناءً على القياس الحالي.

في [القياسات](performance.md) الأولى على 70 مهمة بلغ وسيط الجاهزية 4264 ملي ثانية دون تحضير و645 مع التجهيز المسبق. في مجموعة لاحقة من 15 تجربة بلغ الوسيط المجهز 635.08 والمئين 95 نحو 874.77 ملي ثانية. استغرقت الاستعادة 406.18 و513.96 ملي ثانية على الترتيب ونجحت 13 من 15 تحت 500. بلغت الذروة 361856 كيلوبايت ثنائي واستهلكت الآلات 14.636672 ثانية معالج. هذه عينات تطوير سابقة للنسخة الأخيرة. لا يصح تعميمها.

تحت [افتراضات الجدوى](blockers.md) يبلغ هامش الاستضافة الذاتية بسعر 199 دولاراً وساعة دعم 55.82٪. بسعر 299 دولاراً ينخفض هامش BYOC من 37.48٪ عند ساعتين إلى سالب 36.10٪ عند ست ساعات. الأولوية للتحقق من كلفة دعم الاستضافة الذاتية. لم تُفعّل مدفوعات أو موارد مدفوعة.

## قرارات الجاهزية

|المحور|سبب التعليق|
|---|---|
|اكتمال الهندسة|21 بنداً جزئياً، منها تجديد الميزانية الموزع|
|اكتمال الوظائف|18 أمر عمل جزئياً|
|بيئة التشغيل|مضيف فعلي مؤهل وتفويض إدخال وإخراج|
|الأمن|عزل jailer مستقل ومراجعة أمنية|
|الأداء|عينات محدودة واستعادة تتجاوز الهدف|
|الجدوى|غياب قياسات العملاء وكلفة الدعم الفعلية|
|الاستضافة الذاتية|تثبيت مستقل وسلسلة توزيع معتمدة|
|BYOC|تنفيذ سحابي معتمد واستعادة فعلية|
|المؤسسات|فصل السلطات والتحقق من الإقامة والمفاتيح|
|تجربة العملاء|غياب تأهيل التجربة والعزل|
|الإطلاق التجاري|التأهيل والموافقة الصريحة|

راجع [نتائج الاختبار](acceptance.md) و[المراجعات والمعالجات](review.md) و[الخطوات المتبقية](resume.md) و[طلب السحب](https://github.com/TheHalfmoon/vander/pull/7) لمعرف التسليم وشجرة Git والاختبارات النهائية والتنظيف. يبقى هذا تسليماً مرحلياً.
