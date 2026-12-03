package paths

import (
	"os"
	"path/filepath"
	"testing"
)

func TestDataDirHonorsPipelineData(t *testing.T) {
	dir := t.TempDir()
	t.Setenv("PIPELINE_DATA", dir)
	if got := DataDir(); got != dir {
		t.Fatalf("DataDir()=%s want %s", got, dir)
	}
}

func TestPlatformDataDirShape(t *testing.T) {
	t.Setenv("PIPELINE_DATA", "")
	got := DataDir()
	if filepath.Base(got) != AppName {
		t.Fatalf("DataDir base=%s want %s (%s)", filepath.Base(got), AppName, got)
	}
	if filepath.Base(filepath.Dir(got)) != "Application Support" {
		t.Fatalf("DataDir should be under Application Support, got %s", got)
	}
}

func TestBundledFormaIsBesideTheHost(t *testing.T) {
	// The test binary's own folder stands in for Pipeline.app/Contents/MacOS.
	p := filepath.Join(ExeDir(), "forma")
	if _, err := os.Stat(p); err == nil {
		t.Skipf("%s already exists", p)
	}
	if got := BundledForma(); got != "" {
		t.Fatalf("BundledForma()=%q with no forma beside the host", got)
	}
	if err := os.WriteFile(p, []byte("#!/bin/sh\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = os.Remove(p) })
	if got := BundledForma(); got != "" {
		t.Fatalf("BundledForma()=%q for a file that cannot run", got)
	}
	if err := os.Chmod(p, 0o755); err != nil {
		t.Fatal(err)
	}
	if got := BundledForma(); got != p {
		t.Fatalf("BundledForma()=%q want %q", got, p)
	}
}
