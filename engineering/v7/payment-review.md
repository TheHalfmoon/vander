# R048 independent functional review

Decision — changes required for offline refund accounting. Hosted qualification remains separate and untested. No live payments or network calls.

## High — confirmed refunds can leave spendable credit

Requirement — R048 refund reconciliation, duplicate handling and auditability.

Source — commercial/webhook.py TestWebhook._apply, commercial/adapter.py Wallet.apply refund branch, commercial/test_webhook.py test_atomic_failure_and_hold and engineering/v7/payment.md step 3.

Evidence — all 15 tests passed with python -B -m unittest -v commercial.test_adapter commercial.test_webhook commercial.test_handoff. In a disposable ProcessorTests fixture, settle A for 200 cents, subscribe for 100 cents, then send a signed succeeded refund for 200 cents with refund ID re_test_all. Both attempts returned unavailable. Reconciliation against the 200-cent statement returned matched false and net 200. A subsequent 100-cent reserve succeeded. The README documents manual handling but the wallet remains usable.

Impact — an already completed provider refund can leave the project spending returned funds. Retries alone cannot recover spent credit.

Correction — distinguish a confirmed provider debit from a voluntary local refund. Release conflicting holds, record the full amount once, apply remaining paid funds and suspend on shortfall. Update documentation and retain voluntary refund limits.

Retest — repeated delivery reproduced the rejection on the reviewed implementation. After correction rerun the suites and check a full refund with a hold, a refund after spending, exact replay after restart, zero net, shortfall suspension and unchanged local limits. Post-fix verification pending.

Scope — pre-correction working tree. Bind follow-up review to the implementation commit.
## Independent retest at 9a29c9cc6fd2ec169fd792af1f517d2d2e794842

Decision — high finding closed for local simulation. The commercial adapter, webhook and handoff suites passed all 16 tests. The signed provider refund branch releases holds, applies paid credit once, records any unpaid remainder and suspends further use on shortfall. The voluntary refund branch retains its limits.

In separate disposable ProcessorTests fixtures I settled A for 200 cents, then subscribed for 100 cents or reserved 100 cents. A voluntary 200-cent refund returned unavailable in each case. A confirmed 200-cent refund cleared paid and held balances in both. Reopening the endpoint and delivering the exact event and a new delivery ID for the same refund returned the original receipt. Both statements matched with net zero. The subscription case showed a 100-cent shortfall and a suspended 100-cent reserve. The hold case had zero shortfall and the reserve returned unavailable. Wallet units are 10,000 per cent.

No hosted provider account, real payment or external network was used. This decision covers only the local correction.
