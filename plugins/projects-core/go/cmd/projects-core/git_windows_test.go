package main

import (
	"os"
	"os/exec"
	"path/filepath"
	"testing"
)

func TestMain(m *testing.M) {
	exe, err := os.Executable()
	if err != nil || filepath.Base(exe) != "git.exe" {
		os.Exit(m.Run())
	}
	args := os.Args[1:]
	if len(args) > 0 && (args[0] == "fetch" || args[0] == "clone") {
		if args[0] == "fetch" && os.Getenv("FAIL_FETCH_AFTER_INIT") == "1" && exists(filepath.Join(os.Getenv("PROJECTS_CORE_DIR"), "project-dir")) {
			os.Exit(1)
		}
		rewrite := "url.file:///" + filepath.ToSlash(os.Getenv("BARE")) + ".insteadOf="
		args = append([]string{
			"-c", rewrite + "https://github.com/" + repoName + ".git",
			"-c", rewrite + "git@github.com:U-ICHI/Claude-Projects-Config",
			"-c", rewrite + "ssh://git@GitHub.com/U-Ichi/CLAUDE-PROJECTS-CONFIG.git",
			"-c", rewrite + "https://github.com/U-ICHI/CLAUDE-PROJECTS-CONFIG",
		}, args...)
	}
	cmd := exec.Command(os.Getenv("REAL_GIT"), args...)
	cmd.Stdin, cmd.Stdout, cmd.Stderr = os.Stdin, os.Stdout, os.Stderr
	if err := cmd.Run(); err != nil {
		os.Exit(1)
	}
}
