// Package control is a black-box acceptance client for the existing transaction owner.
package control

import (
	"bytes"
	"context"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"os"
	"os/exec"
	"testing"
	"time"
)

type Fixture struct {
	Port                 int
	Owner, Task, Project string
	client               *http.Client
	input                io.WriteCloser
	output               *json.Decoder
}
type Reply struct {
	ID, Resource, Token, Code, State string
	Held                             int `json:"held_u"`
	Spent                            int `json:"spent_u"`
	Net                              int `json:"net_u"`
	Version                          int `json:"receipt_version"`
	Items                            []json.RawMessage
}

func Start(t *testing.T) *Fixture {
	t.Helper()
	ctx, cancel := context.WithTimeout(context.Background(), 60*time.Second)
	t.Cleanup(cancel)
	cmd := exec.CommandContext(ctx, "python3", "-B", "-m", "control.go_fixture")
	cmd.Dir = ".."
	cmd.Stderr = os.Stderr
	input, err := cmd.StdinPipe()
	if err != nil {
		t.Fatal(err)
	}
	output, err := cmd.StdoutPipe()
	if err != nil {
		t.Fatal(err)
	}
	if err = cmd.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		input.Close()
		if err := cmd.Wait(); err != nil {
			t.Error(err)
		}
	})
	f := &Fixture{input: input, output: json.NewDecoder(output), client: &http.Client{
		Transport: &http.Transport{Proxy: nil}, Timeout: 10 * time.Second,
		CheckRedirect: func(*http.Request, []*http.Request) error { return http.ErrUseLastResponse },
	}}
	if err = f.output.Decode(f); err != nil {
		t.Fatal(err)
	}
	if len(f.Owner) < 32 || f.Port <= 0 || f.Task == "" || f.Project == "" {
		t.Fatal("incomplete fixture")
	}
	return f
}

func (f *Fixture) Signal(t *testing.T, command string) {
	t.Helper()
	if _, err := fmt.Fprintln(f.input, command); err != nil {
		t.Fatal(err)
	}
	var ack string
	if f.output.Decode(&ack) != nil || ack != "ok" {
		t.Fatal("fixture command failed")
	}
}

func (f *Fixture) Call(method, path, token, key string, data any) (int, Reply, error) {
	var result Reply
	var body bytes.Buffer
	if data != nil {
		if err := json.NewEncoder(&body).Encode(data); err != nil {
			return 0, result, err
		}
	}
	req, err := http.NewRequest(method, fmt.Sprintf("http://127.0.0.1:%d/v1/%s", f.Port, path), &body)
	if err != nil {
		return 0, result, err
	}
	req.Header.Set("Authorization", "Bearer "+token)
	req.Header.Set("Idempotency-Key", key)
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("If-Match", `"1"`)
	r, err := f.client.Do(req)
	if err != nil {
		return 0, result, err
	}
	defer r.Body.Close()
	if r.StatusCode != 204 {
		err = json.NewDecoder(io.LimitReader(r.Body, 65536)).Decode(&result)
	}
	return r.StatusCode, result, err
}
func (f *Fixture) Expect(t *testing.T, status int, method, path, token, key string, data any) Reply {
	t.Helper()
	got, result, err := f.Call(method, path, token, key, data)
	if err != nil || got != status {
		t.Fatalf("%s %s expected %d got %d %s %v", method, path, status, got, result.Code, err)
	}
	return result
}
func (f *Fixture) Issue() map[string]any {
	return map[string]any{"task": f.Task, "project": f.Project, "ttl_s": 1800, "scopes": []string{"run", "read", "stop"}}
}
func (f *Fixture) Spec(cap int) map[string]any {
	return map[string]any{"task": f.Task, "template": "python-v1", "ttl_s": 600, "budget_u": cap}
}
func (f *Fixture) Key(t *testing.T) Reply {
	key := f.Expect(t, 201, "POST", "keys", f.Owner, "issue", f.Issue())
	if key.ID == "" || len(key.Token) < 32 {
		t.Fatal("invalid key issuance")
	}
	return key
}
