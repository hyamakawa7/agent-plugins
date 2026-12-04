//go:build !windows

package filelock

import (
	"os"
	"syscall"
)

// Lock takes an exclusive lock on a synchronously opened file until it is closed.
func Lock(file *os.File) error {
	return syscall.Flock(int(file.Fd()), syscall.LOCK_EX)
}
