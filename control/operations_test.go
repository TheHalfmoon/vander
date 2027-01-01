package control

import "testing"

func TestOperation(t *testing.T) {
	f := Start(t)
	key := f.Key(t)
	lost := f.Expect(t, 409, "POST", "keys", f.Owner, "issue", f.Issue())
	if lost.Token != "" || lost.Code != "KEY_ALREADY_ISSUED" {
		t.Fatal("unsafe key replay")
	}
	f.Expect(t, 403, "POST", "keys", key.Token, "another", f.Issue())
	foreign := f.Spec(200)
	foreign["task"] = "demo-task"
	f.Expect(t, 404, "POST", "sandboxes", key.Token, "foreign", foreign)
	create := func(status, cap int) Reply {
		return f.Expect(t, status, "POST", "sandboxes", key.Token, "once", f.Spec(cap))
	}
	a, b := create(202, 200), create(202, 200)
	if a.ID == "" || a.Resource == "" || a.ID != b.ID || a.Resource != b.Resource {
		t.Fatal("replay diverged")
	}
	create(409, 240)
	if len(f.Expect(t, 200, "GET", "sandboxes", key.Token, "", nil).Items) != 1 {
		t.Fatal("duplicate")
	}
	f.Expect(t, 204, "DELETE", "keys/"+key.ID, f.Owner, "revoke", nil)
	create(401, 200)
}

func TestCapRollback(t *testing.T) {
	f := Start(t)
	token := f.Key(t).Token
	f.Signal(t, "fault")
	f.Expect(t, 503, "POST", "sandboxes", token, "once", f.Spec(200))
	f.Signal(t, "recover")
	if f.Expect(t, 200, "GET", "balance", token, "", nil).Held != 0 ||
		len(f.Expect(t, 200, "GET", "sandboxes", token, "", nil).Items) != 0 {
		t.Fatal("partial commit")
	}
	f.Expect(t, 202, "POST", "sandboxes", token, "once", f.Spec(200))
	if f.Expect(t, 200, "GET", "balance", token, "", nil).Held != 140 {
		t.Fatal("missing hold")
	}
}
