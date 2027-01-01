-- Initial synthetic hold only. Existing control tables remain authoritative.
WITH candidate AS (
    SELECT b.id, b.task, b.hold_day, t.org, t.project, t.agent,
           to_char(to_timestamp(b.touched) AT TIME ZONE 'UTC','YYYY-MM-DD') AS day
    FROM boxes b JOIN tasks t ON t.id=b.task
    WHERE b.task=$1 AND b.id=$2 AND b.revision=$3 AND b.state='READY'
      AND (SELECT backend FROM profile WHERE id=1)='simulation'
    FOR UPDATE OF b
), locked AS MATERIALIZED (
    SELECT p.id, p.cap, p.held, p.spent
    FROM budgets p, candidate c
    WHERE p.id IN ('task/'||c.task,'box/'||c.id,'agent/'||c.agent,'project/'||c.project,
                   'org/'||c.org,'wallet/'||c.org,'period/'||c.org||'/'||c.day,
                   'period/'||c.org||'/'||left(c.day,7))
    ORDER BY p.id FOR UPDATE OF p
), verdict AS (
    SELECT CASE
        WHEN count(*)<>8 THEN 'invalid'
        WHEN (SELECT hold_day IS NOT NULL FROM candidate) THEN
            CASE WHEN EXISTS (SELECT 1 FROM movements m JOIN candidate c ON m.box=c.id
                              WHERE m.seq=1 AND m.delta_hold=$4 AND m.day=c.hold_day)
                 AND (SELECT count(*) FROM movements WHERE box=$2)=1
                 AND bool_and(held >= $4) THEN 'replay' ELSE 'invalid' END
        WHEN EXISTS (SELECT 1 FROM movements WHERE box=$2) THEN 'invalid'
        WHEN bool_or(cap-held-spent<$4) THEN 'denied'
        ELSE 'held' END AS result
    FROM locked
), charged AS (
    UPDATE budgets SET held=held+$4 WHERE id IN (SELECT id FROM locked)
    AND (SELECT result FROM verdict)='held' RETURNING id
), recorded AS (
    INSERT INTO movements(box,seq,day,delta_hold,delta_spent)
    SELECT id,1,day,$4,0 FROM candidate WHERE (SELECT count(*) FROM charged)=8
    RETURNING box,day
), marked AS (
    UPDATE boxes b SET hold_day=r.day FROM recorded r WHERE b.id=r.box RETURNING b.id
)
SELECT CASE WHEN result='held' AND (SELECT count(*) FROM marked)<>1 THEN 'invalid'
            ELSE result END FROM verdict
