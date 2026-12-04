//go:build windows

package filelock

import (
	"os"
	"runtime"
	"syscall"
	"unsafe"
)

const lockfileExclusiveLock = 0x00000002

var lockFileEx = syscall.NewLazyDLL("kernel32.dll").NewProc("LockFileEx")

// Lock takes an exclusive lock on a synchronously opened file until it is closed.
func Lock(file *os.File) error {
	// Lock the first byte even when the file is empty.
	var overlapped syscall.Overlapped
	ok, _, err := lockFileEx.Call(file.Fd(), lockfileExclusiveLock, 0, 1, 0, uintptr(unsafe.Pointer(&overlapped)))
	runtime.KeepAlive(file)
	if ok == 0 {
		return err
	}
	return nil
}
