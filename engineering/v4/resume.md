# Vander · V4 integrated development cell

**Continue at [V5](../v5/resume.md)** for the latest package digest, operator retention and PostgreSQL rollback drill. [Draft PR 5](https://github.com/TheHalfmoon/vander/pull/5) stacks on PR 4, then PR 3, PR 2 and PR 1. Preserve the stack. Use the latest branch head for documentation and the exact reviewed implementation for release comparison.

```sh
git clone -b codex/vander-full-product-completion-v4 https://github.com/TheHalfmoon/vander.git
cd vander
git rev-parse HEAD
python3 -B engineering/v4/check.py
```

|Round|Original verified / partial / blocked or deferred|Orders accepted|Passing executions / distinct|Scope|
|---|---|---|---|---|
|1|20 / 41 / 10|1|87 / 79|Local simulation|
|2|20 / 41 / 10|1|139 / 117|Measured restricted Linux process|
|3|35 / 28 / 8|1|216 / 186|Standalone guest proof|
|4|35 / 28 / 8|1|256 / 221|Signed local cell and real guest API through clients and console|
|5|35 / 28 / 8|1|260 / 223|Retired response replay and previous-reader outbox drill|

V4 reviewed implementation f0353d818dd3d63573eb8d65d76d0d4a904ea3d9. V5 reviewed implementation b0c7148fce5970c3303c636c30c27c85e7d1575a. Keep 30 engineering and six external items open. The wider original criteria still apply even where a subtest passed.

[Run a guest](runtime.md) · [Install](../../distribution/README.md) · [Client examples](../../clients/README.md) · [Source reuse](source-reuse.md) · [Evidence](acceptance.md) · [Performance](performance.md) · [Raw observations](perf.json) · [Review](review.md) · [Eleven decisions](blockers.md) · [71 requirements plus ten extensions](requirements.csv) · [20 orders](work-orders.csv) · [Offline bilingual dashboard](dashboard.html)

Open the dashboard locally from a reviewed clone. The interface and counts switch languages. Technical requirements stay in English. The product console is a separate application at /overview. No tenant traffic, real payments or live deployment.
