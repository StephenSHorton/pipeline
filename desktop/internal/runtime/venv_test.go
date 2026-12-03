package runtime

import (
	"context"
	"errors"
	"io"
	"os"
	"path/filepath"
	"strings"
	"testing"
)

// fakeUV writes a uv stand-in that logs its calls; on "venv" it makes .venv/bin/python, and with
// fail set it prints that line and exits 2 instead.
func fakeUV(t *testing.T, fail string) (uv, calls string) {
	t.Helper()
	dir := t.TempDir()
	calls = filepath.Join(dir, "calls")
	uv = filepath.Join(dir, "uv")
	script := `#!/bin/sh
echo "$@" >> "` + calls + `"
if [ -n "` + fail + `" ]; then echo "` + fail + `" >&2; exit 2; fi
if [ "$1" = venv ]; then
  for last; do :; done
  mkdir -p "$last/bin" && printf '#!/bin/sh\n' > "$last/bin/python" && chmod +x "$last/bin/python"
fi
`
	if err := os.WriteFile(uv, []byte(script), 0o755); err != nil {
		t.Fatal(err)
	}
	t.Setenv("PIPELINE_UV", uv)
	return uv, calls
}

func installedData(t *testing.T) string {
	t.Helper()
	data := t.TempDir()
	t.Setenv("PIPELINE_DATA", data)
	t.Setenv("PIPELINE_ROOT", data) // no checkout: the installed app's path
	return data
}

func TestEnsureInstalledNeedsSetupThenReuses(t *testing.T) {
	data := installedData(t)
	_, calls := fakeUV(t, "")

	res, err := Ensure("1.2.3")
	if err != nil {
		t.Fatal(err)
	}
	if !res.NeedsSetup || res.Python != VenvPython(data) {
		t.Fatalf("first run: %+v", res)
	}
	if _, err := os.Stat(filepath.Join(data, "requirements.txt")); err != nil {
		t.Fatalf("requirements.txt not extracted: %v", err)
	}
	if err := SetupVenv(context.Background(), data, io.Discard); err != nil {
		t.Fatal(err)
	}
	b, _ := os.ReadFile(calls)
	if got := string(b); !strings.Contains(got, "venv --python "+FactoryPythonVersion+" --managed-python") || !strings.Contains(got, "pip install --python "+VenvPython(data)+" -r "+filepath.Join(data, "requirements.txt")) {
		t.Fatalf("uv calls:\n%s", got)
	}

	res, err = Ensure("1.2.3")
	if err != nil || res.NeedsSetup || res.Python != VenvPython(data) {
		t.Fatalf("second run: %+v %v", res, err)
	}

	// A changed requirements.txt (an update) sets the venv up again.
	if err := os.WriteFile(filepath.Join(data, "requirements.txt"), []byte("numpy\nnew-thing\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if VenvReady(data) {
		t.Fatal("a new requirements.txt must not count as set up")
	}
}

func TestEnsureInstalledIgnoresPathPython(t *testing.T) {
	data := installedData(t)
	// A venv left by a cut-short first run (no stamp) is not ready either.
	py := VenvPython(data)
	if err := os.MkdirAll(filepath.Dir(py), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(py, []byte("#!/bin/sh\n"), 0o755); err != nil {
		t.Fatal(err)
	}
	res, err := Ensure("1.2.3")
	if err != nil {
		t.Fatal(err)
	}
	if !res.NeedsSetup || res.Python != py {
		t.Fatalf("got %+v", res)
	}
}

func TestSetupVenvOfflineSaysSoPlainly(t *testing.T) {
	data := installedData(t)
	fakeUV(t, "error: Failed to fetch: `https://pypi.org/simple/numpy/` Caused by: dns error")
	if _, err := Ensure("1.2.3"); err != nil {
		t.Fatal(err)
	}
	err := SetupVenv(context.Background(), data, io.Discard)
	if err == nil {
		t.Fatal("expected an error")
	}
	if !errors.Is(err, ErrNoNetwork) {
		t.Fatalf("not an offline error: %v", err)
	}
	if !strings.HasPrefix(err.Error(), "Could not set up the factory's Python") || !strings.Contains(err.Error(), "no internet connection") {
		t.Fatalf("message: %v", err)
	}
	if VenvReady(data) {
		t.Fatal("a failed setup must not be ready")
	}
}
