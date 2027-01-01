package control

import (
	"context"
	"database/sql"
	"errors"
	"regexp"
)

type Scalar = func(string, ...any) (string, error)
type Authorize func(Scalar, string, int64, int64, string) error

// CallerTx adapts an already-open transaction without exposing Commit or Rollback.
func CallerTx(ctx context.Context, tx *sql.Tx) Scalar {
	return func(q string, args ...any) (string, error) {
		var value string
		err := tx.QueryRowContext(ctx, q, args...).Scan(&value)
		if errors.Is(err, sql.ErrNoRows) {
			return "", nil
		}
		return value, err
	}
}

var reserveID = regexp.MustCompile("^[a-z0-9-]{1,48}$")
var ErrCreate = errors.New("INVALID_CREATE")

// ReserveCreate stages a simulation box for an authenticated caller. box is the
// stable ID resolved by the owner's request deduplication. Roll back on any error.
func ReserveCreate(tx Scalar, authorize Authorize, task, box string, ceiling, now int64) error {
	if tx == nil || authorize == nil || !reserveID.MatchString(task) || !reserveID.MatchString(box) || ceiling < 140 || now <= 0 {
		return ErrCreate
	}
	if _, err := tx("SELECT pg_advisory_xact_lock_shared(80731429)"); err != nil {
		return err
	}
	if _, err := tx("SELECT pg_advisory_xact_lock(301,hashtext($1))", task); err != nil {
		return err
	}
	status, err := tx(`SELECT CASE
 WHEN (SELECT backend FROM profile WHERE id=1) IS DISTINCT FROM 'simulation' THEN 'invalid'
 WHEN EXISTS (SELECT 1 FROM boxes b JOIN budgets p ON p.id='box/'||b.id
              JOIN journal j ON b.id=j.box AND j.reason='start'
              WHERE b.id=$1 AND b.task=$2 AND p.cap=$3 AND j.id='create/'||b.id) THEN 'replay'
 WHEN EXISTS (SELECT 1 FROM boxes WHERE id=$1) THEN 'invalid'
 WHEN EXISTS (SELECT 1 FROM budgets WHERE id='task/'||$2 AND cap>=$3) THEN 'new'
 ELSE 'invalid' END`, box, task, ceiling)
	if err != nil {
		return err
	}
	if status == "replay" {
		return nil
	}
	if status != "new" {
		return ErrCreate
	}
	if _, err = tx(`INSERT INTO boxes(id,task,state,revision,expires,touched)
 VALUES($1,$2,'READY',1,$3::bigint+600,$3) RETURNING id`, box, task, now); err != nil {
		return err
	}
	if _, err = tx("INSERT INTO budgets(id,cap) VALUES('box/'||$1,$2) RETURNING id", box, ceiling); err != nil {
		return err
	}
	if err = authorize(tx, task, 1, 140, box); err != nil {
		return err
	}
	key, err := tx(`INSERT INTO journal(id,box,day,cpu,ram,debit,reason)
 SELECT 'create/'||b.id,b.id,b.hold_day,0,0,0,'start' FROM boxes b
 JOIN movements m ON m.box=b.id AND m.day=b.hold_day AND m.seq=1 AND m.delta_hold=140
 WHERE b.id=$1 RETURNING id`, box)
	if err != nil {
		return err
	}
	if key != "create/"+box {
		return ErrCreate
	}
	return nil
}
