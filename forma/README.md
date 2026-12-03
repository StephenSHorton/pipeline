# forma: Pipeline's fork of Forma

Forma (https://github.com/wrong-nebula/forma, by wrong-nebula) is a scripted solid modeler in
pure Rust: a script of boxes, cylinders, booleans, bevels and lofts becomes a watertight mesh in
milliseconds. Pipeline uses it to craft parts beside AI meshes (Hunyuan takes) in one asset.

This crate is Forma's `forma-core` and `forma-lang` crates and its CLI as one crate, taken at
**v0.4.1, commit 53bfeb4**, the last release under the MIT License (see `LICENSE` and the repo's
`NOTICE`). Upstream moved to GPL-3.0-or-later at v0.4.2: **merge nothing from v0.4.2 or later.**

- `src/*.rs`: the kernel (was forma-core).
- `src/lang/`: the scripting language (was forma-lang). Only the pipe dialect is changed; the
  compact dialect is upstream's as it was.
- `src/main.rs`: the `forma` binary (was forma-cli).
- Not taken: forma-mcp, forma-server, forma-wasm, the npm wrappers and the docs.

## Build

```bash
scripts/build_forma.sh          # cargo build --release, then copies it to bin/forma
cargo test --release --manifest-path forma/Cargo.toml
```

`scripts/bootstrap.sh` runs `build_forma.sh` when cargo is installed and the sources are newer
than `bin/forma`.

## What the fork changes

| | Upstream 0.4.1 | Here |
|---|---|---|
| `load()` size | 32 MiB and 200k faces at most (and a 200k-face cap per part) | no cap |
| `load()` UVs | dropped | TEXCOORD_0 and OBJ `vt` kept as per-corner UVs |
| `load()` textures | dropped; material colour defaulted to grey | every glTF texture slot (base colour, metallic-roughness, normal, emissive), its sampler, `doubleSided` and alpha kept, picture bytes untouched; OBJ `mtllib`/`usemtl`/`map_Kd` read; glTF's own defaults (white, metallic 1, roughness 1) |
| `load()` Y-up | GLB converted; OBJ not | OBJ read as Y-up too, unless Forma wrote it (`yup=` overrides either) |
| `load()` in strict mode | an AI mesh that is not a closed solid is refused | kept as it is, with a note; ops that rebuild it are checked as usual |
| `load("../x.glb")` | relative to the working folder | beside the script first |
| `--render` | the last assigned part only | every part, each in its own material |
| no `mat()` | primitive with no material (trimesh's concatenate then turns a whole sprite stack white) | the default material `forma_default` |
| loops | none | `for i in range(4) { post_{i} = box(...) \| move(i * 2, 0, 0) }` |
| triangle budget | none | `budget(N)` in a script or `--budget N` |
| objects | `--scene`: one node per part | `object NAME { ... }`; `--objects DIR` writes DIR/NAME.glb per object; `--scene` nests each object's parts under one node |

Also: `flip_winding` reorders UVs with their corners, merging a part with no materials into one
with materials keeps it on the default look, and `forma spec` documents all of the above (and no
longer points at `inspect(...)`, which only the MCP server had).

### UVs and textures: what keeps them

Loading, moving, rotating, scaling, `mat()` on other parts and export keep a take's UVs and
textures. Ops that rebuild the mesh (booleans, `decimate`, `remesh`, `subsurf`, ...) drop the UVs,
and the observation warns when that happens. Paint (Hunyuan Paint) after Build is the way to
texture crafted geometry.

### The triangle budget

The output must not exceed N triangles. Parts Forma built are decimated in proportion to their
share; parts from `load()`, or with UVs or textures, are never touched (decimate drops UVs, and
Pipeline's own reduce pass is the tool for AI meshes). The count is then taken again: still over
is exit code 4 with each part's count, and nothing is written.

### Objects

```
object pallet {
    for i in range(5) { slat_{i} = box(1.2, 0.14, 0.03) | move(0, -0.4 + i * 0.2, 0.12) }
}
object barrel { body = cyl(0.3, 0.9) | mat("steel", color=(0.2, 0.35, 0.6)) }
```

`forma eval kit.forma --objects out/` writes `out/pallet.glb` and `out/barrel.glb`, each with only
its own parts (one node per part). A part assigned outside every object block is an object of its
own, named after the part.

## Gotchas (from the trial on 2026-12-02)

- `| rot()` and `| scale()` pivot on the world origin; a primitive's `rot=` pivots on the part.
- Comments are `#` (`//` is an error).
- `del("name")` drops a helper part so it is not exported.
- Booleans on subsurf output and on some low-segment cylinders can fail strict mode.
- `unwrap()` on 14k faces takes 60-90 s.
- Forma's `decimate` only ties Pipeline's `reduce_mesh.py`, and its `remesh` is worse than
  AutoRemesher: Pipeline keeps its own passes for those.
