package control

import "testing"

func TestCap(t *testing.T) {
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
