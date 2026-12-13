#!/usr/bin/env python3
"""Print the `files` list of one stages/models.json entry, pinned (docs/generator.md 3.4).

    python3 tools/models/pin.py REPO REVISION --folder F [--dest-prefix P] [--include GLOB ...] [--exclude GLOB ...]

Reads the Hugging Face tree API at that revision (/api/models/{repo}/tree/{revision}?recursive=1): `size` and
`lfs.oid` (the sha256) for LFS files; a small non-LFS file is downloaded and hashed. A file is kept when it matches
an --include glob (default: every file) and no --exclude glob; globs match the path inside the repo and its last
part. `dest` is P + the repo path.

Standard library only. No token is ever sent, and none is read: pins are for public files.
"""
import argparse
import fnmatch
import hashlib
import json
import re
import sys
import urllib.parse
import urllib.request

BASE = "https://huggingface.co"
UA = {"User-Agent": "pipeline-pin/1"}


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read(), r.headers


def tree(repo, rev):
    url = f"{BASE}/api/models/{repo}/tree/{urllib.parse.quote(rev)}?recursive=1"
    out = []
    while url:
        body, headers = get(url)
        out += json.loads(body)
        # the API pages long listings with a Link: <...>; rel="next" header
        m = re.search(r'<([^>]+)>;\s*rel="next"', headers.get("Link") or "")
        url = m.group(1) if m else None
    return [e for e in out if e.get("type") == "file"]


def matches(path, globs):
    name = path.rsplit("/", 1)[-1]
    return any(fnmatch.fnmatchcase(path, g) or fnmatch.fnmatchcase(name, g) for g in globs)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("repo")
    ap.add_argument("revision")
    ap.add_argument("--folder", required=True)
    ap.add_argument("--dest-prefix", default="")
    ap.add_argument("--include", nargs="*", default=[])
    ap.add_argument("--exclude", nargs="*", default=[])
    a = ap.parse_args()
    if not re.fullmatch(r"[0-9a-f]{40}", a.revision):
        sys.exit("pin.py: give the full 40-character commit, not a branch")
    files = []
    for e in sorted(tree(a.repo, a.revision), key=lambda e: e["path"]):
        p = e["path"]
        if a.include and not matches(p, a.include):
            continue
        if matches(p, a.exclude):
            continue
        lfs = e.get("lfs")
        if lfs:
            size, sha = lfs["size"], lfs["oid"]
        else:
            body, _ = get(f"{BASE}/{a.repo}/resolve/{a.revision}/{urllib.parse.quote(p)}")
            size, sha = len(body), hashlib.sha256(body).hexdigest()
            if size != e["size"]:
                sys.exit(f"pin.py: {p}: the tree says {e['size']} bytes, the file has {size}")
        files.append({"folder": a.folder, "dest": a.dest_prefix + p, "repo": a.repo, "revision": a.revision,
                      "path": p, "size": size, "sha256": sha})
    if not files:
        sys.exit("pin.py: no file matched")
    print(json.dumps(files, indent=1))


if __name__ == "__main__":
    main()
