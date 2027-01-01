//go:build pg18

package control_test

import (
	"context"
	"crypto/rand"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"testing"
	"time"

	"vander.local/acceptance/control"
	"vander.local/acceptance/ledger"
)

type reply struct{ Value, Error string }

func rpc(t *testing.T, schema string, init bool) control.Scalar {
	t.Helper()
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	t.Cleanup(cancel)
	cmd := exec.CommandContext(ctx, "python3", "-B", "-m", "ledger.pg_fixture", schema, fmt.Sprint(init))
	cmd.Dir = ".."
	cmd.Stderr = os.Stderr
	in, err := cmd.StdinPipe()
	if err != nil {
		t.Fatal(err)
	}
	out, err := cmd.StdoutPipe()
	if err != nil {
		t.Fatal(err)
	}
	if err = cmd.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		in.Close()
		if err := cmd.Wait(); err != nil {
			t.Error(err)
		}
	})
	enc, dec := json.NewEncoder(in), json.NewDecoder(out)
	var r reply
	if err = dec.Decode(&r); err != nil || r.Value != "ready" {
		t.Fatal("PG18 fixture unavailable", err)
	}
	return func(q string, args ...any) (string, error) {
		if err := enc.Encode([]any{q, args}); err != nil {
			return "", err
		}
		var row reply
		if err := dec.Decode(&row); err != nil {
			return "", err
		}
		if row.Error != "" {
			return "", errors.New(row.Error)
		}
		return row.Value, nil
	}
}

func TestCapCaller(t *testing.T) {
	var id [16]byte
	if _, err := rand.Read(id[:]); err != nil {
		t.Fatal(err)
	}
	schema := fmt.Sprintf("cap_%x", id)
	tx := rpc(t, schema, true)
	other := rpc(t, schema, false)
	must := func(run control.Scalar, q, want string) {
		t.Helper()
		if got, err := run(q); err != nil || got != want {
			t.Fatalf("%s: got %q want %q err=%v", q, got, want, err)
		}
	}
	const counts = "SELECT concat_ws(',',(SELECT count(*) FROM boxes),(SELECT count(*) FROM movements),(SELECT count(*) FROM journal),(SELECT sum(held) FROM budgets))"
	create := func(run control.Scalar, box, task string, cap int64) error {
		return control.ReserveCreate(run, ledger.Reserve, task, box, cap, 1800000000)
	}
	if create(tx, "small", "demo-task", 139) == nil {
		t.Fatal("subminimum")
	}
	if err := create(tx, "lost", "demo-task", 200); err != nil {
		t.Fatal(err)
	}
	must(tx, counts, "1,1,1,1120")
	must(other, counts, "0,0,0,0")
	must(other, "rollback", "")
	if _, err := tx("SELECT 1/0"); err == nil {
		t.Fatal("missing injected fault")
	}
	must(tx, "rollback", "")
	must(tx, counts, "0,0,0,0")
	must(tx, "rollback", "")
	type result struct {
		box     string
		ceiling int64
		err     error
	}
	done := make(chan result, 2)
	for i, run := range []control.Scalar{tx, other} {
		go func() {
			box := fmt.Sprintf("winner%d", i)
			ceiling := int64(200 + 40*i)
			err := create(run, box, "demo-task", ceiling)
			end := "commit"
			if err != nil {
				end = "rollback"
			}
			if _, e := run(end); e != nil {
				err = e
			}
			done <- result{box, ceiling, err}
		}()
	}
	win, lose := <-done, <-done
	if win.err != nil {
		win, lose = lose, win
	}
	if win.err != nil || !errors.Is(lose.err, ledger.ErrBudget) {
		t.Fatalf("winner=%v loser=%v", win.err, lose.err)
	}
	must(tx, counts, "1,1,1,1120")
	if err := create(tx, win.box, "demo-task", win.ceiling); err != nil {
		t.Fatal(err)
	}
	if err := ledger.Reserve(tx, "demo-task", 1, 140, win.box); err != nil {
		t.Fatal("hold replay", err)
	}
	if err := ledger.Reserve(tx, "demo-task", 1, 141, win.box); err == nil {
		t.Fatal("changed hold")
	}
	if err := ledger.Reserve(tx, "demo-task", 2, 140, win.box); err == nil {
		t.Fatal("epoch")
	}
	if err := create(tx, win.box, "demo-task", 210); err == nil {
		t.Fatal("changed ceiling")
	}
	must(tx, "rollback", "")
	if err := create(tx, "peerbox", "peer", 200); !errors.Is(err, ledger.ErrBudget) {
		t.Fatal("shared ancestor", err)
	}
	must(tx, "rollback", "")
	must(tx, counts, "1,1,1,1120")
	must(tx, "SELECT held FROM budgets WHERE id='task/demo-task'", "140")
	must(tx, "SELECT sum(amount) FROM postings", "0")
	t.Log("task held=140 charged=0 one movement, eight held scopes, no partial commit")
	must(tx, "rollback", "")
	if got, err := tx("settle-close-refund", win.box); err != nil || got != "closed" {
		t.Fatal("settlement", got, err)
	}
	if err := create(tx, win.box, "demo-task", win.ceiling); err != nil {
		t.Fatal("closed replay", err)
	}
	must(tx, counts, "1,2,3,0")
	must(tx, "SELECT spent FROM budgets WHERE id='task/demo-task'", "12")
	must(tx, "SELECT spent FROM budgets WHERE id='wallet/demo-org'", "7")
	must(tx, "SELECT sum(amount) FROM postings", "0")
	must(tx, "SELECT count(*) FROM credits", "1")
	must(tx, "SELECT count(*) FROM movements WHERE seq NOT IN (1,2)", "0")
	t.Log("closed held=0 charged=12 refunded=5 net=7 sequence gaps=0")
}
