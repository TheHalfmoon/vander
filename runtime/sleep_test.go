package runtime

import (
	"context"
	"os"
	"os/exec"
	"strings"
	"testing"
	"time"
)

// Run against the real controller. Missing hardware must never look like a pass.
func guestChecks(t *testing.T, cases ...string) {
	t.Helper()
	if os.Getenv("VANDER_CELL_ASSETS") == "" {
		t.Skip("requires a pinned development cell")
	}
	ctx, cancel := context.WithTimeout(context.Background(), 120*time.Second)
	defer cancel()
	args := []string{"-B", "-m", "unittest", "-v"}
	for _, name := range cases {
		args = append(args, "control.test_microvm.Journey."+name)
	}
	cmd := exec.CommandContext(ctx, "python3", args...)
	cmd.Dir = ".."
	out, err := cmd.CombinedOutput()
	log := string(out)
	t.Log(log)
	if err != nil || strings.Count(log, "... ok") != len(cases) || !strings.HasSuffix(log, "\nOK\n") {
		t.Fatal("guest acceptance failed or incomplete")
	}
}

func TestSleep(t *testing.T) {
	guestChecks(t, "test_idle", "test_sleep_refusal")
}
