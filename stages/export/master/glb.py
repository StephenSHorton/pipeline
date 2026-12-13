"""Small GLB reader and writer shared by master.py, check_master.py and the tests. Nothing asset-specific.

A GLB is a 12-byte header, a JSON chunk and (usually) one BIN chunk. Read keeps the JSON text exactly as it was
so a writer can patch it without re-serialising.
"""
from __future__ import annotations

import io
import json
import struct
from dataclasses import dataclass, field

import numpy as np

JSON_CHUNK = 0x4E4F534A
BIN_CHUNK = 0x004E4942
NEAREST = 9728
TYPES = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
COMPONENTS = {5126: "<f4", 5125: "<u4", 5123: "<u2", 5121: "u1", 5122: "<i2", 5120: "i1"}


class GLBError(ValueError):
    pass


@dataclass
class GLB:
    json_text: bytes  # the JSON chunk's bytes, padding included
    bin: bytes  # the BIN chunk's bytes ('' when there is none)
    J: dict = field(default_factory=dict)

    @classmethod
    def read(cls, data: bytes) -> "GLB":
        if len(data) < 20:
            raise GLBError(f"file is {len(data)} bytes, too short for a GLB")
        magic, ver, total = struct.unpack_from("<4sII", data)
        if magic != b"glTF" or ver != 2:
            raise GLBError(f"not a GLB 2.0 file (magic {magic!r}, version {ver})")
        if total != len(data):
            raise GLBError(f"length field says {total} bytes, file has {len(data)}")
        n, kind = struct.unpack_from("<II", data, 12)
        if kind != JSON_CHUNK:
            raise GLBError("first chunk is not JSON")
        text = data[20:20 + n]
        binary = b""
        at = 20 + n
        if at + 8 <= len(data):
            m, kind = struct.unpack_from("<II", data, at)
            if kind != BIN_CHUNK:
                raise GLBError("second chunk is not BIN")
            binary = data[at + 8:at + 8 + m]
        try:
            doc = json.loads(text)
        except ValueError as e:
            raise GLBError(f"JSON chunk does not parse: {e}") from e
        return cls(text, binary, doc)

    @classmethod
    def load(cls, path) -> "GLB":
        with open(path, "rb") as f:
            return cls.read(f.read())

    def to_bytes(self) -> bytes:
        text = self.json_text + b" " * (-len(self.json_text) % 4)
        binary = self.bin + b"\0" * (-len(self.bin) % 4)
        out = struct.pack("<II", len(text), JSON_CHUNK) + text
        if self.bin:
            out += struct.pack("<II", len(binary), BIN_CHUNK) + binary
        return struct.pack("<4sII", b"glTF", 2, 12 + len(out)) + out

    @classmethod
    def from_json(cls, doc: dict, binary: bytes) -> "GLB":
        """A new GLB from an edited document (the tests' broken files)."""
        doc = json.loads(json.dumps(doc))
        if binary:
            doc.setdefault("buffers", [{}])[0]["byteLength"] = len(binary)
        return cls(json.dumps(doc, separators=(",", ":")).encode(), binary, doc)

    # reading data ---------------------------------------------------------------------------------------------------
    def accessor(self, i: int) -> np.ndarray:
        x = self.J["accessors"][i]
        v = self.J["bufferViews"][x["bufferView"]]
        k = TYPES[x["type"]]
        dt = np.dtype(COMPONENTS[x["componentType"]])
        stride = v.get("byteStride", dt.itemsize * k)
        off = v.get("byteOffset", 0) + x.get("byteOffset", 0)
        return np.ndarray((x["count"], k), dt, self.bin, off, (stride, dt.itemsize)).copy()

    def view_bytes(self, i: int) -> bytes:
        v = self.J["bufferViews"][i]
        o = v.get("byteOffset", 0)
        return self.bin[o:o + v["byteLength"]]

    def texture_pixels(self, tex_index: int) -> np.ndarray:
        """RGBA uint8 pixels of a texture's image."""
        from PIL import Image

        img = self.J["images"][self.J["textures"][tex_index]["source"]]
        if "bufferView" not in img:
            raise GLBError(f"image {img.get('name') or ''} is not embedded")
        return np.asarray(Image.open(io.BytesIO(self.view_bytes(img["bufferView"]))).convert("RGBA"))

    def sampler_of(self, tex_index: int) -> dict:
        t = self.J["textures"][tex_index]
        return self.J.get("samplers", [])[t["sampler"]] if "sampler" in t else {}


def material_maps(m: dict) -> dict:
    """name -> textureInfo for the four maps a master carries (absent ones left out)."""
    pbr = m.get("pbrMetallicRoughness", {})
    slots = {
        "baseColor": pbr.get("baseColorTexture"),
        "metallicRoughness": pbr.get("metallicRoughnessTexture"),
        "normal": m.get("normalTexture"),
        "occlusion": m.get("occlusionTexture"),
    }
    return {k: v for k, v in slots.items() if v is not None}


def node_matrix(node: dict) -> np.ndarray:
    if "matrix" in node:
        return np.array(node["matrix"], float).reshape(4, 4).T
    t = np.array(node.get("translation", [0, 0, 0]), float)
    x, y, z, w = node.get("rotation", [0, 0, 0, 1])
    s = np.array(node.get("scale", [1, 1, 1]), float)
    r = np.array([
        [1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
        [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
        [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)],
    ])
    m = np.eye(4)
    m[:3, :3] = r * s
    m[:3, 3] = t
    return m


def world_matrices(J: dict) -> dict[int, np.ndarray]:
    """node index -> world matrix, walking every scene from its roots."""
    out: dict[int, np.ndarray] = {}

    def walk(i: int, parent: np.ndarray) -> None:
        if i in out:
            return
        out[i] = parent @ node_matrix(J["nodes"][i])
        for c in J["nodes"][i].get("children", []):
            walk(c, out[i])

    roots = [r for s in J.get("scenes", []) for r in s.get("nodes", [])]
    for r in roots:
        walk(r, np.eye(4))
    for i in range(len(J.get("nodes", []))):  # nodes in no scene: still placed, from identity
        walk(i, np.eye(4))
    return out


def mesh_positions(g: GLB) -> np.ndarray:
    """Every mesh node's positions in world space (metres if the file is right)."""
    W = world_matrices(g.J)
    pts = []
    for i, n in enumerate(g.J.get("nodes", [])):
        if "mesh" not in n:
            continue
        for p in g.J["meshes"][n["mesh"]]["primitives"]:
            P = g.accessor(p["attributes"]["POSITION"]).astype(float)
            pts.append(P @ W[i][:3, :3].T + W[i][:3, 3])
    return np.concatenate(pts) if pts else np.zeros((0, 3))
