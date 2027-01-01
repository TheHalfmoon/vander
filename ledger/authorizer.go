// Package ledger admits synthetic initial holds against the control store.
// The transaction owner must roll back on every error.
package ledger

import (
	_ "embed"
	"errors"
)

// Scalar is a parameterized, single-row query bound to one open READ COMMITTED transaction.
type Scalar = func(string, ...any) (string, error)

var (
	ErrBudget = errors.New("BUDGET")
	ErrFence  = errors.New("INVALID_HOLD")
	//go:embed reserve.sql
	reserveSQL string
)

// Reserve records an initial movement for a staged box. The hold key is the
// immutable sandbox ID, and epoch is its original revision. No transaction control.
func Reserve(tx Scalar, task string, epoch, amount int64, holdKey string) error {
	if tx == nil || task == "" || epoch != 1 || amount != 140 || holdKey == "" {
		return ErrFence
	}
	if _, err := tx("SELECT pg_advisory_xact_lock_shared(80731429)"); err != nil {
		return err
	}
	if _, err := tx("SELECT pg_advisory_xact_lock(301,hashtext($1))", task); err != nil {
		return err
	}
	if _, err := tx("SELECT pg_advisory_xact_lock(302,hashtext(org)) FROM tasks WHERE id=$1", task); err != nil {
		return err
	}
	// Create both period rows before the locking query takes its statement snapshot.
	if _, err := tx(`WITH periods AS (
 SELECT 'period/'||t.org||'/'||left(to_char(to_timestamp(b.touched) AT TIME ZONE 'UTC','YYYY-MM-DD'),n) id, o.cap
 FROM tasks t JOIN boxes b ON b.task=t.id JOIN budgets o ON o.id='org/'||t.org
 CROSS JOIN (VALUES (7),(10)) lengths(n)
 WHERE t.id=$1 AND b.id=$2 AND b.hold_day IS NULL AND b.revision=1 AND b.state='READY'
 AND (SELECT backend FROM profile WHERE id=1)='simulation'
 ), added AS (INSERT INTO budgets(id,cap) SELECT id,cap FROM periods ORDER BY id ON CONFLICT DO NOTHING RETURNING id)
 SELECT count(*) FROM added`, task, holdKey); err != nil {
		return err
	}
	status, err := tx(reserveSQL, task, holdKey, epoch, amount)
	if err != nil {
		return err
	}
	switch status {
	case "held", "replay":
		return nil
	case "denied":
		return ErrBudget
	default:
		return ErrFence
	}
}
