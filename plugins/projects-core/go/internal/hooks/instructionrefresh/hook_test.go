package instructionrefresh

import (
	"bytes"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"sync"
	"testing"
)

func TestUnchangedReadKeepsExistingFileOrder(t *testing.T) {
	home := realPath(t.TempDir(), "")
	if home == "" {
		t.Fatal("could not resolve the fixture directory")
	}
	t.Setenv("HOME", home)
	t.Setenv("INSTRUCTION_REFRESH_STATE_DIR", home)
	t.Setenv("CLAUDE_CODE_PROJECTS_SESSION", "")

	first := filepath.Join(home, ".claude", "plugins", "first.md")
	second := filepath.Join(home, ".claude", "plugins", "second.md")
	// SHA-256 of "first", in the state format written by the Python hook.
	const version = "a7937b64b8caa58f03721bb6bacf5c78cb235febe0e70b1b84cd99541461a08e"
	snapshot := fmt.Sprintf(`{"files": {%q: %q, %q: true}, "before": {}, "after": {}, "skill_bases": []}`,
		first, version, second)
	path := filepath.Join(home, "session.json")
	if err := os.WriteFile(path, []byte(snapshot), 0600); err != nil {
		t.Fatal(err)
	}
	event, err := json.Marshal(map[string]any{
		"session_id": "session", "hook_event_name": "PostToolUse", "tool_name": "Read",
		"tool_input":    map[string]string{"file_path": first},
		"tool_response": map[string]any{"file": map[string]string{"content": "first"}},
	})
	if err != nil {
		t.Fatal(err)
	}
	var output bytes.Buffer
	if code := Run(nil, bytes.NewReader(event), &output); code != 0 || output.Len() != 0 {
		t.Fatalf("Run returned %d and output %q", code, &output)
	}
	got, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	if string(got) != snapshot {
		t.Fatalf("unchanged read rewrote existing state: %s", got)
	}
}

func TestConcurrentStateEdits(t *testing.T) {
	path := filepath.Join(t.TempDir(), "session.json")
	const writers = 8
	var group sync.WaitGroup
	start := make(chan struct{})
	for i := range writers {
		group.Add(1)
		go func() {
			defer group.Done()
			<-start
			_, ok := editState(path, func(s *state) struct{} {
				s.After.set(fmt.Sprint(i), nil)
				return struct{}{}
			})
			if !ok {
				t.Errorf("state edit %d failed", i)
			}
		}()
	}
	close(start)
	group.Wait()

	data, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	var s state
	if err := decode(data, &s); err != nil {
		t.Fatal(err)
	}
	if s.After == nil || len(s.After.keys) != writers {
		t.Fatalf("lost concurrent state edits: %s", data)
	}
}
