package ledger

import (
	"fmt"
	"testing"
	"vander.local/acceptance/control"
)

func TestCap(t *testing.T) {
	f := control.Start(t)
	token := f.Key(t).Token
	f.Expect(t, 400, "POST", "sandboxes", token, "small", f.Spec(139))
	type result struct {
		index, status int
		body          control.Reply
		err           error
	}
	results := make(chan result, 16)
	for i := 0; i < 16; i++ {
		go func(i int) {
			s, b, e := f.Call("POST", "sandboxes", token, fmt.Sprint(i), f.Spec(200+40*(i%2)))
			results <- result{i, s, b, e}
		}(i)
	}
	var winner result
	count := 0
	for range 16 {
		r := <-results
		if r.err != nil {
			t.Error(r.err)
			continue
		}
		if r.status == 202 {
			winner = r
			count++
		} else if r.status != 422 || r.body.Code != "BUDGET" {
			t.Errorf("unexpected %d %s", r.status, r.body.Code)
		}
	}
	if count != 1 || winner.body.Resource == "" {
		t.Fatalf("got %d wins", count)
	}
	balance := func(held, spent int) {
		b := f.Expect(t, 200, "GET", "balance", token, "", nil)
		if b.Held != held || b.Spent != spent {
			t.Fatalf("held=%d spent=%d", b.Held, b.Spent)
		}
	}
	balance(140, 0)
	path := "sandboxes/" + winner.body.Resource
	key := fmt.Sprint(winner.index)
	f.Expect(t, 409, "POST", "sandboxes", token, key, f.Spec(220))
	f.Expect(t, 202, "POST", path+"/commands", token, "echo", map[string]any{"argv": []string{"echo", "test"}, "timeout_s": 1})
	balance(140, 12)
	f.Signal(t, "midnight")
	balance(0, 12)
	if f.Expect(t, 200, "GET", path, token, "", nil).State != "PAUSED" {
		t.Fatal("rollover")
	}
	f.Expect(t, 202, "DELETE", path, token, "close", nil)
	replay := f.Expect(t, 202, "POST", "sandboxes", token, key, f.Spec(200+40*(winner.index%2)))
	if replay.ID != winner.body.ID {
		t.Fatal("closed replay")
	}
	receipt := func() control.Reply { return f.Expect(t, 200, "GET", "tasks/"+f.Task+"/receipt", token, "", nil) }
	first := receipt()
	f.Signal(t, "refund")
	f.Signal(t, "refund")
	last := receipt()
	if first.Net != 12 || last.Net != 7 || last.Version != first.Version+1 {
		t.Fatal("refund mismatch")
	}
	balance(0, 12)
}
