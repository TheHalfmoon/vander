# Independent implementation reviews

See [R023](review23.md), [R032](review32.md), [R036](review36.md), [R037](review37.md), [R038](review38.md), [R039](review39.md), [R040](review40.md), [R041](review41.md) and [R042](review42.md). These are scoped implementation-readiness reviews by separate agents. The principal integrated changes and reran tests. No external certification or Google endorsement is implied.

Additional focused reviews cover [R046](review46.md), [R048](review48.md), [R049](review49.md), [R050](review50.md), [R051](review51.md), [R052](review52.md), [R053](review53.md), [R054](review54.md), [R055](review55.md), [R056](review56.md), [R066](review66.md), [R071](review71.md).

## Integration panels

- Panels 1–4, 14, 16 and 18–20 at d048966 independently reproduced the register totals. Blocking replay error at replay.sh line 32 reproduced in the clean Linux clone. Corrected the unset shell variable in 640da36. Major stale R050 and R055 evidence references required regeneration. Major separate browser fixture in web/cross_vm.py required a shared installed journey.
- Panels 5, 8, 9, 15 and 17 at 259ad87 checked 41 provenance pins including 11 matching local files and six economic tests. See [performance](performance.md). Two major [PG18 defects](grant-retest.md) and [receipt recovery](review55.md) were independently retested at 640da36, 39 passes without skips. Closed for the dedicated local profile.
- Panels 6, 7, 10–13 at 259ad87 ran 92 offline checks and skipped four opt-ins. Major [wake authorization](review37.md) and [frame-audit](review50.md) failures reproduced. Separate reviewers passed five mocked wake checks at 640da36 and five Linux viewer checks at d048966. Fixed the R040 test count in [network](network.md).

These decisions apply only to the reviewed behavior. Full release approval remains withheld.

The independent reviewer at 29edf91 reran installed Edge, Python and TypeScript in a clean archive. The shared receipt issue is closed for these clients. Installed desktop and language guests still use separate lifecycles. Corrected registers and replay syntax were rechecked. At 7db6af1 the PG reviewer independently passed both new R032-04 checks in 1.645 seconds without skips. The safe refusal can leave the full hold outstanding indefinitely. This is a financial recovery limitation.

Panel 20 at 8a22b00 independently rebuilt the two package inventories and confirmed only control/recovery.py changed in the current ZIP after 29edf91. All register checks and four collector tests passed. Major finding in engineering/v8/qualify.py. Zero direct, HTTP or installed samples could count as measurement evidence. The principal reproduced all three failures. Require each sample count to be a positive integer. The expanded five-case suite passed.

The reviewer rechecked all three zero-sample cases at 397b64a and confirmed rejection. An independent reviewer also repeated R023 cache verification at 03851c1 after the Cargo.lock correction. Package bytes and inventory remain bound to 7db6af1. No external certification.
