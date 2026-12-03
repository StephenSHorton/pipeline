package runtime

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"errors"
	"fmt"
	"io"
	"os"
	"os/exec"
	"path/filepath"
	"strings"

	"github.com/StephenSHorton/pipeline/desktop/internal/paths"
)

// FactoryPythonVersion is the CPython the installed app's factory runs on: the one the checkout's
// scripts/bootstrap.sh makes, so both run the same interpreter.
const FactoryPythonVersion = "3.14"

// stampName marks a finished install inside the venv. It holds a hash of requirements.txt and the Python
// version, written only after `uv pip install` succeeds, so a first run cut short is set up again.
const stampName = ".pipeline-requirements"

// ErrNoNetwork wraps a setup that failed because Python or its packages could not be downloaded.
var ErrNoNetwork = errors.New("no internet connection")

// VenvDir is the factory's own Python environment in the data folder.
func VenvDir(data string) string { return filepath.Join(data, ".venv") }

// VenvPython is the interpreter inside VenvDir.
func VenvPython(data string) string { return filepath.Join(VenvDir(data), "bin", "python") }

// uvPythonDir is where uv puts the CPython it downloads, so the whole runtime stays in the data folder.
func uvPythonDir(data string) string { return filepath.Join(data, "uv-python") }

func requirementsPath(data string) string { return filepath.Join(data, "requirements.txt") }

func wantStamp(data string) (string, error) {
	b, err := os.ReadFile(requirementsPath(data))
	if err != nil {
		return "", err
	}
	h := sha256.New()
	_, _ = fmt.Fprintf(h, "python %s\n", FactoryPythonVersion)
	_, _ = h.Write(b)
	return hex.EncodeToString(h.Sum(nil)), nil
}

// VenvReady is true when the data folder's .venv was set up for the requirements.txt beside it.
func VenvReady(data string) bool {
	if !fileExists(VenvPython(data)) {
		return false
	}
	want, err := wantStamp(data)
	if err != nil {
		return false
	}
	got, err := os.ReadFile(filepath.Join(VenvDir(data), stampName))
	return err == nil && strings.TrimSpace(string(got)) == want
}

// FindUV is the uv that sets up the factory's Python: PIPELINE_UV, the one shipped in Pipeline.app, then
// uv on PATH or where its installers put it.
func FindUV() string {
	if v := os.Getenv("PIPELINE_UV"); v != "" {
		return v
	}
	if p := paths.BundledUV(); p != "" {
		return p
	}
	if p, err := exec.LookPath("uv"); err == nil {
		return p
	}
	home, _ := os.UserHomeDir()
	for _, c := range []string{
		filepath.Join(home, ".local", "bin", "uv"),
		filepath.Join(home, ".cargo", "bin", "uv"),
		"/opt/homebrew/bin/uv",
		"/usr/local/bin/uv",
	} {
		if fileExists(c) {
			return c
		}
	}
	return ""
}

// SetupVenv makes the data folder's .venv with uv and installs requirements.txt into it. uv downloads its
// own CPython (never the system's python3, which on a clean Mac is the Command Line Tools stub). An
// existing .venv is kept and topped up; the stamp is written last. Progress goes to log.
func SetupVenv(ctx context.Context, data string, log io.Writer) error {
	uv := FindUV()
	if uv == "" {
		return fmt.Errorf("Could not set up the factory's Python: uv is missing from this copy of Pipeline. Reinstall Pipeline.")
	}
	want, err := wantStamp(data)
	if err != nil {
		return fmt.Errorf("Could not set up the factory's Python: %w", err)
	}
	env := append(os.Environ(),
		"UV_PYTHON_INSTALL_DIR="+uvPythonDir(data),
		"UV_NO_PROGRESS=1",
	)
	venv := VenvDir(data)
	steps := [][]string{
		{"venv", "--python", FactoryPythonVersion, "--managed-python", "--allow-existing", venv},
		{"pip", "install", "--python", VenvPython(data), "-r", requirementsPath(data)},
	}
	for _, args := range steps {
		_, _ = fmt.Fprintf(log, "pipeline: %s %s\n", uv, strings.Join(args, " "))
		var out strings.Builder
		cmd := exec.CommandContext(ctx, uv, args...)
		cmd.Dir = data
		cmd.Env = env
		cmd.Stdout = io.MultiWriter(log, &out)
		cmd.Stderr = io.MultiWriter(log, &out)
		if err := cmd.Run(); err != nil {
			if ctx.Err() != nil {
				return ctx.Err()
			}
			return setupError(out.String(), err)
		}
	}
	if err := os.WriteFile(filepath.Join(venv, stampName), []byte(want+"\n"), 0o644); err != nil {
		return fmt.Errorf("Could not set up the factory's Python: %w", err)
	}
	return nil
}

// setupError turns uv's output into one plain sentence, with uv's last line after it.
func setupError(out string, err error) error {
	// uv's first "error:" line says what failed; its last line (a "cause:") says why.
	last, first := "", ""
	for _, line := range strings.Split(strings.TrimSpace(out), "\n") {
		l := strings.TrimSpace(line)
		if l == "" {
			continue
		}
		last = l
		if first == "" && strings.HasPrefix(l, "error:") {
			first = l
		}
	}
	if first != "" && first != last {
		last = first + " … " + last
	}
	if last == "" {
		last = err.Error()
	}
	if looksOffline(out) {
		return offlineError{fmt.Sprintf("Could not set up the factory's Python: it is downloaded the first time Pipeline starts, and there is no internet connection. Connect to the internet and reopen Pipeline. (%s)", last)}
	}
	return fmt.Errorf("Could not set up the factory's Python (%s)", last)
}

type offlineError struct{ msg string }

func (e offlineError) Error() string        { return e.msg }
func (e offlineError) Is(target error) bool { return target == ErrNoNetwork }

func looksOffline(out string) bool {
	o := strings.ToLower(out)
	for _, s := range []string{
		"network connectivity is disabled",
		"set to offline mode",
		"failed to fetch",
		"error sending request",
		"dns error",
		"failed to lookup address",
		"nodename nor servname",
		"connection refused",
		"network is unreachable",
		"timed out",
		"tunnel error",
		"failed to download",
		"no download found",
	} {
		if strings.Contains(o, s) {
			return true
		}
	}
	return false
}
