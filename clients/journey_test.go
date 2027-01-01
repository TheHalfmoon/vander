package clients

import (
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"reflect"
	"testing"
	"time"
)

func TestJourney(t *testing.T) {
	python := os.Getenv("VANDER_TEST_PYTHON")
	if python == "" {
		python = "python3"
	}
	ctx, cancel := context.WithTimeout(context.Background(), 90*time.Second)
	defer cancel()
	cmd := exec.CommandContext(ctx, python, "-B", "clients/journey.py")
	cmd.Dir = ".."
	output, err := cmd.Output()
	if err != nil {
		if exit, ok := err.(*exec.ExitError); ok {
			t.Log(string(exit.Stderr))
		}
		t.Fatal(err)
	}
	var report struct {
		Rows []struct {
			Language, Outcome string
			Elapsed           float64
		}
		Checks []string
	}
	if err = json.Unmarshal(output, &report); err != nil {
		t.Fatal(err)
	}
	if len(report.Rows) != 6 || !reflect.DeepEqual(report.Checks, []string{"cli-replay", "mcp-progress", "mcp-deny"}) {
		t.Fatalf("missing journey coverage: %+v", report)
	}
	for i, mode := range []string{"exit", "timeout", "expired"} {
		for j, language := range []string{"python", "typescript"} {
			row := report.Rows[2*i+j]
			if row.Language != language || row.Outcome != mode {
				t.Fatalf("unexpected journey: %+v", row)
			}
			if mode == "exit" {
				if row.Elapsed <= 0 {
					t.Fatal("missing output time")
				}
				t.Logf("%s first stdout %.2f ms", language, row.Elapsed)
			}
			t.Logf("%s %s: final receipt, zero held", language, mode)
		}
	}
}
