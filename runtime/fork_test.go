package runtime

import "testing"

func TestForkGC(t *testing.T) {
	guestChecks(t, "test_fork", "test_orphan_branch")
}
