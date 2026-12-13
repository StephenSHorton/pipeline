#!/usr/bin/env python3
"""Make deliberately broken masters from a good one, each with ONE thing wrong, and say which check must catch it.

    make_broken.py GOOD_MASTER.glb GOOD_ASSET.json OUTDIR

Writes OUTDIR/<case>/master.glb and, unless the case is about a missing manifest, OUTDIR/<case>/asset.json (the good
one with sha256 and size updated to the broken file, so the manifest itself does not fail). Also OUTDIR/cases.json:
case -> {"why", "expect" (the check ids that must fail, and no others), "args" (extra check_master.py options)}.
Nothing here is asset-specific: every case is made from whatever master it is given.
"""
from __future__ import annotations

import copy
import hashlib
import io
import json
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from glb import GLB, TYPES, COMPONENTS, material_maps  # noqa: E402

LINEAR, LINEAR_MIPMAP_LINEAR = 9729, 9987


class Doc:
    """An editable GLB: JSON plus one bytes object per bufferView, packed again on save."""

    def __init__(self, g: GLB):
        self.J = copy.deepcopy(g.J)
        self.views = [g.view_bytes(i) for i in range(len(g.J["bufferViews"]))]

    def save(self) -> bytes:
        binary = b""
        for i, v in enumerate(self.views):
            binary += b"\0" * (-len(binary) % 4)
            self.J["bufferViews"][i]["byteOffset"] = len(binary)
            self.J["bufferViews"][i]["byteLength"] = len(v)
            binary += v
        binary += b"\0" * (-len(binary) % 4)
        return GLB.from_json(self.J, binary).to_bytes()

    def prim(self) -> dict:
        return self.J["meshes"][0]["primitives"][0]

    def array(self, i: int) -> np.ndarray:
        x = self.J["accessors"][i]
        v = self.J["bufferViews"][x["bufferView"]]
        k, dt = TYPES[x["type"]], np.dtype(COMPONENTS[x["componentType"]])
        stride = v.get("byteStride", dt.itemsize * k)
        return np.ndarray((x["count"], k), dt, self.views[x["bufferView"]], x.get("byteOffset", 0), (stride, dt.itemsize)).copy()

    def set_array(self, i: int, a: np.ndarray) -> None:
        x = self.J["accessors"][i]
        assert x.get("byteOffset", 0) == 0 and "byteStride" not in self.J["bufferViews"][x["bufferView"]]
        self.views[x["bufferView"]] = np.ascontiguousarray(a, COMPONENTS[x["componentType"]]).tobytes()
        if "min" in x:
            x["min"], x["max"] = a.min(0).tolist(), a.max(0).tolist()

    def add_array(self, a: np.ndarray, kind: str, comp: int, target: int | None = None) -> int:
        self.views.append(np.ascontiguousarray(a, COMPONENTS[comp]).tobytes())
        view = {"buffer": 0, "byteLength": 0}
        if target:
            view["target"] = target
        self.J["bufferViews"].append(view)
        acc = {"bufferView": len(self.views) - 1, "componentType": comp, "count": len(a), "type": kind}
        if kind == "VEC3":
            acc["min"], acc["max"] = a.min(0).tolist(), a.max(0).tolist()
        self.J["accessors"].append(acc)
        return len(self.J["accessors"]) - 1

    def drop_accessor(self, i: int) -> None:
        """Remove an accessor and its bufferView (when nothing else uses it), renumbering the rest."""
        view = self.J["accessors"][i]["bufferView"]
        del self.J["accessors"][i]
        for m in self.J["meshes"]:
            for p in m["primitives"]:
                p["attributes"] = {k: v - (v > i) for k, v in p["attributes"].items() if v != i}
                if "indices" in p:
                    p["indices"] -= p["indices"] > i
        users = [a for a in self.J["accessors"] if a["bufferView"] == view] + [im for im in self.J.get("images", []) if im.get("bufferView") == view]
        if not users:
            del self.J["bufferViews"][view], self.views[view]
            for a in self.J["accessors"]:
                a["bufferView"] -= a["bufferView"] > view
            for im in self.J.get("images", []):
                if "bufferView" in im:
                    im["bufferView"] -= im["bufferView"] > view

    def map_pixels(self, name: str) -> tuple[int, np.ndarray]:
        slot = material_maps(self.J["materials"][0])[name]
        img = self.J["images"][self.J["textures"][slot["index"]]["source"]]
        return img["bufferView"], np.asarray(Image.open(io.BytesIO(self.views[img["bufferView"]])).convert("RGBA")).copy()

    def set_map(self, name: str, px: np.ndarray) -> None:
        view, old = self.map_pixels(name)
        mode = Image.open(io.BytesIO(self.views[view])).mode
        b = io.BytesIO()
        Image.fromarray(px, "RGBA").convert(mode).save(b, "PNG")
        self.views[view] = b.getvalue()


# Words the failure message must contain, so it says what is wrong.
SAYS = {
    "linear_sampler": "NEAREST",
    "no_sampler": "unset",
    "missing_tangents": "TANGENT",
    "missing_normal_map": "no normal texture",
    "directx_normal_map": "DirectX",
    "metal_factor": "metallicFactor is",
    "metal_map": "no part is declared metal",
    "metal_switched_off": "switches it off",
    "centimetres": "centimetres",
    "centimetres_node_scale": "rotated or scaled",
    "z_up_node": "rotated or scaled",
    "dense_mesh_embedded": "dense mesh must never ship",
    "two_meshes": "ONE mesh",
    "missing_occlusion": "no occlusion texture",
    "missing_metallic_roughness": "no metallicRoughness texture",
    "extension_required": "extensionsRequired",
    "bad_position_bounds": "min/max",
    "no_manifest": "delit",
    "over_triangle_limit": "too many triangles",
    "texture_size_setting": "texture_size"
}


def cases(g: GLB) -> dict:
    """case -> (why, expected failing ids, extra args, edit function, keep asset.json)."""
    out = {}

    def case(name, why, expect, args=(), asset=True):
        def deco(fn):
            out[name] = {"why": why, "expect": sorted(expect), "args": list(args), "edit": fn, "asset": asset, "says": SAYS[name]}
            return fn
        return deco

    @case("linear_sampler", "textures filter LINEAR with mipmaps", {"nearest"})
    def _(d):
        for s in d.J["samplers"]:
            s["magFilter"], s["minFilter"] = LINEAR, LINEAR_MIPMAP_LINEAR

    @case("no_sampler", "textures name no sampler, so the engine picks (usually linear); inspect.py also stops on it (KeyError), reported as [inspect]", {"nearest", "inspect"})
    def _(d):
        for t in d.J["textures"]:
            t.pop("sampler", None)
        d.J.pop("samplers", None)

    @case("missing_tangents", "TANGENT attribute and its data removed", {"attributes"})
    def _(d):
        d.drop_accessor(d.prim()["attributes"]["TANGENT"])

    @case("missing_normal_map", "normalTexture removed from the material", {"normal"})
    def _(d):
        d.J["materials"][0].pop("normalTexture")

    @case("directx_normal_map", "normal map green channel flipped (DirectX convention)", {"normal_green"})
    def _(d):
        _, px = d.map_pixels("normal")
        px[..., 1] = 255 - px[..., 1]
        d.set_map("normal", px)

    @case("metal_factor", "metallicFactor 1 while the map has no metal (a game that ignores the map shows a metal hen)", {"metallic_factor"})
    def _(d):
        d.J["materials"][0]["pbrMetallicRoughness"]["metallicFactor"] = 1.0

    @case("metal_map", "the map says metal everywhere (blue 255, factor 1) and no part is declared metal", {"metal"})
    def _(d):
        d.J["materials"][0]["pbrMetallicRoughness"]["metallicFactor"] = 1.0
        _, px = d.map_pixels("metallicRoughness")
        px[..., 2] = 255
        d.set_map("metallicRoughness", px)

    @case("metal_switched_off", "the map has metal but metallicFactor 0 hides it", {"metallic_factor"})
    def _(d):
        _, px = d.map_pixels("metallicRoughness")
        px[..., 2] = 255
        d.set_map("metallicRoughness", px)

    @case("centimetres", "vertex positions in centimetres (x100), min/max updated", {"units"})
    def _(d):
        i = d.prim()["attributes"]["POSITION"]
        d.set_array(i, d.array(i) * 100)

    @case("centimetres_node_scale", "positions left alone, node scaled x100", {"transforms", "units"})
    def _(d):
        d.J["nodes"][0]["scale"] = [100, 100, 100]

    @case("z_up_node", "node rotated -90 degrees about X (a Z-up file wrapped for glTF)", {"transforms"})
    def _(d):
        d.J["nodes"][0]["rotation"] = [-0.7071068, 0, 0, 0.7071068]

    @case("dense_mesh_embedded", "a dense copy of the mesh (16x the vertices) stored in the file, used by nothing", {"no_dense", "no_extra_bytes"})
    def _(d):
        P = d.array(d.prim()["attributes"]["POSITION"])
        dense = np.concatenate([P + np.float32(1e-4) * k for k in range(16)]).astype(np.float32)
        d.add_array(dense, "VEC3", 5126, 34962)
        d.add_array(np.arange(len(dense), dtype=np.uint32).reshape(-1, 1), "SCALAR", 5125, 34963)

    @case("two_meshes", "a second mesh and node: the mesh twice", {"one_mesh", "triangles"})
    def _(d):
        d.J["meshes"].append(copy.deepcopy(d.J["meshes"][0]))
        d.J["nodes"].append({"mesh": 1, "name": "copy"})
        d.J["scenes"][0]["nodes"].append(len(d.J["nodes"]) - 1)

    @case("missing_occlusion", "occlusionTexture removed from the material", {"occlusion"})
    def _(d):
        d.J["materials"][0].pop("occlusionTexture")

    @case("missing_metallic_roughness", "metallicRoughnessTexture removed from the material", {"metallicRoughness"})
    def _(d):
        d.J["materials"][0]["pbrMetallicRoughness"].pop("metallicRoughnessTexture")

    @case("extension_required", "an extension the engines may not have is required", {"extensions"})
    def _(d):
        d.J["extensionsUsed"] = d.J["extensionsRequired"] = ["KHR_draco_mesh_compression"]

    @case("bad_position_bounds", "POSITION min/max say the model is 10x bigger than it is", {"position_bounds"})
    def _(d):
        x = d.J["accessors"][d.prim()["attributes"]["POSITION"]]
        x["min"], x["max"] = [v * 10 for v in x["min"]], [v * 10 for v in x["max"]]

    @case("no_manifest", "no asset.json beside the master, so nothing says the colour is delit", {"delit"}, asset=False)
    def _(d):
        pass

    @case("over_triangle_limit", "the good master checked with a lower triangle limit (a setting)", {"triangles"}, args=("--max-tris", "1000"))
    def _(d):
        pass

    @case("texture_size_setting", "the good master checked against 128 px textures (a setting)", {"texture_size"}, args=("--size", "128"))
    def _(d):
        pass

    return out


def write(good: Path, good_asset: Path, outdir: Path) -> dict:
    g = GLB.load(good)
    asset = json.loads(good_asset.read_text())
    listing = {}
    for name, c in cases(g).items():
        d = Doc(g)
        c["edit"](d)
        data = d.save()
        folder = outdir / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "master.glb").write_bytes(data)
        man = folder / "asset.json"
        if c["asset"]:
            a = copy.deepcopy(asset)
            a["master"]["sha256"] = hashlib.sha256(data).hexdigest()
            a["master"]["bytes"] = len(data)
            from glb import mesh_positions

            P = mesh_positions(GLB.read(data))
            a["size_m"] = dict(zip("xyz", [round(float(v), 4) for v in P.max(0) - P.min(0)]))
            man.write_text(json.dumps(a, indent=2) + "\n")
        elif man.exists():
            man.unlink()
        listing[name] = {k: c[k] for k in ("why", "expect", "args", "says")}
    (outdir / "cases.json").write_text(json.dumps(listing, indent=2) + "\n")
    return listing


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    print(json.dumps(write(Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])), indent=2))
