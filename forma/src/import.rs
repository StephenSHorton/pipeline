//! Pure-Rust, zero-external-crate 3D asset importers (`.glb`, `.obj`, `.stl`).
//! Designed for fast, deterministic headless server item processing & CAD round-tripping.
//!
//! Pipeline fork: no size or face caps (AI meshes run to 500k faces), TEXCOORD_0 / `vt` kept as
//! per-corner UVs, glTF texture slots and OBJ `map_Kd` kept as the material's textures (bytes
//! untouched), glTF material defaults as the spec gives them, and OBJ read as Y-up unless Forma
//! itself wrote it.

use crate::math::Vec3;
use crate::mesh::{ImageData, Material, PolyMesh, TextureSlot};
use serde_json::Value;
use smallvec::SmallVec;
use std::collections::HashMap;
use std::path::Path;
use std::sync::Arc;

fn ensure_outward_winding_if_closed(mesh: &mut PolyMesh) {
    let inv = crate::invariants::MeshInvariants::compute(mesh);
    if inv.boundary_edges == 0 && inv.signed_volume < 0.0 {
        mesh.flip_winding();
    }
}

fn weld_key(v: Vec3) -> (i64, i64, i64) {
    (
        (v.x * 1e5).round() as i64,
        (v.y * 1e5).round() as i64,
        (v.z * 1e5).round() as i64,
    )
}

/// Is this OBJ one Forma wrote itself (Z-up, see `export::write_obj_bytes`)?
fn obj_written_by_forma(text: &str) -> bool {
    text.lines()
        .take(4)
        .any(|l| l.trim_start().starts_with("# Exported by forma"))
}

/// Guess an image's MIME type from its first bytes (falls back to the file extension, then PNG).
fn sniff_mime(bytes: &[u8], name: &str) -> String {
    if bytes.starts_with(&[0x89, b'P', b'N', b'G']) {
        return "image/png".into();
    }
    if bytes.starts_with(&[0xFF, 0xD8, 0xFF]) {
        return "image/jpeg".into();
    }
    if bytes.len() >= 12 && &bytes[0..4] == b"RIFF" && &bytes[8..12] == b"WEBP" {
        return "image/webp".into();
    }
    let lower = name.to_lowercase();
    if lower.ends_with(".jpg") || lower.ends_with(".jpeg") {
        "image/jpeg".into()
    } else if lower.ends_with(".webp") {
        "image/webp".into()
    } else {
        "image/png".into()
    }
}

/// Read one `.mtl` file's materials: `Kd` (colour), `d`/`Tr` (alpha) and `map_Kd` (picture, read from
/// `dir`). Unknown statements are skipped.
fn read_mtl(text: &str, dir: Option<&Path>) -> HashMap<String, Material> {
    let mut out = HashMap::new();
    let mut cur: Option<(String, Material)> = None;
    for line in text.lines() {
        let l = line.trim();
        let mut parts = l.split_whitespace();
        let Some(tag) = parts.next() else { continue };
        match tag {
            "newmtl" => {
                if let Some((n, m)) = cur.take() {
                    out.insert(n, m);
                }
                let name = l["newmtl".len()..].trim().to_string();
                // OBJ colours default to white so a textured material is not tinted.
                cur = Some((name.clone(), Material::flat(name, [1.0, 1.0, 1.0, 1.0], 0.0, 1.0)));
            }
            "Kd" => {
                if let Some((_, m)) = cur.as_mut() {
                    let v: Vec<f32> = parts.filter_map(|x| x.parse().ok()).collect();
                    if v.len() >= 3 {
                        m.color = [v[0], v[1], v[2], m.color[3]];
                    }
                }
            }
            "d" => {
                if let (Some((_, m)), Some(a)) = (cur.as_mut(), parts.next().and_then(|x| x.parse::<f32>().ok())) {
                    m.color[3] = a;
                }
            }
            "Tr" => {
                if let (Some((_, m)), Some(t)) = (cur.as_mut(), parts.next().and_then(|x| x.parse::<f32>().ok())) {
                    m.color[3] = 1.0 - t;
                }
            }
            "map_Kd" => {
                // The file name is the last token (options such as `-s 1 1 1` come before it).
                if let (Some((_, m)), Some(file)) = (cur.as_mut(), l.split_whitespace().last()) {
                    let path = dir.map(|d| d.join(file)).unwrap_or_else(|| Path::new(file).to_path_buf());
                    if let Ok(bytes) = std::fs::read(&path) {
                        let mime = sniff_mime(&bytes, file);
                        m.base_color_texture = Some(TextureSlot {
                            image: ImageData { mime, bytes: Arc::new(bytes) },
                            sampler: None,
                        });
                    }
                }
            }
            _ => {}
        }
    }
    if let Some((n, m)) = cur.take() {
        out.insert(n, m);
    }
    out
}

/// Import a Wavefront `.obj` mesh from bytes (supports `v`, `vt`, `f`, `v/vt/vn`, negative indices,
/// n-gons, `usemtl`). OBJ is read as Y-up and turned to Forma's Z-up unless Forma wrote the file.
pub fn read_obj_bytes(bytes: &[u8]) -> Result<PolyMesh, String> {
    read_obj_bytes_with_opts(bytes, None, None)
}

/// Import a Wavefront `.obj` with an optional `yup` override and the folder its `mtllib` and
/// `map_Kd` files are read from (`None`: no materials are read from disk).
pub fn read_obj_bytes_with_opts(bytes: &[u8], yup_override: Option<bool>, dir: Option<&Path>) -> Result<PolyMesh, String> {
    let text = std::str::from_utf8(bytes).map_err(|e| format!("OBJ invalid UTF-8: {e}"))?;
    let convert_yup = yup_override.unwrap_or_else(|| !obj_written_by_forma(text));
    let mut raw_verts: Vec<Vec3> = Vec::new();
    let mut raw_uvs: Vec<[f32; 2]> = Vec::new();
    let mut mesh = PolyMesh::new();
    let mut weld: HashMap<(i64, i64, i64), usize> = HashMap::new();
    let mut mtl: HashMap<String, Material> = HashMap::new();
    let mut slot_of: HashMap<String, u16> = HashMap::new();
    let mut cur_slot: Option<u16> = None;
    let mut unslotted: Vec<usize> = Vec::new();

    let resolve = |raw: isize, len: usize, what: &str| -> Result<usize, String> {
        if raw > 0 {
            let i = (raw - 1) as usize;
            if i >= len {
                return Err(format!("OBJ {what} index {raw} out of range"));
            }
            Ok(i)
        } else if raw < 0 {
            let abs = (-raw) as usize;
            if abs > len {
                return Err(format!("OBJ negative {what} index {raw} out of range"));
            }
            Ok(len - abs)
        } else {
            Err(format!("OBJ {what} index 0 is invalid"))
        }
    };

    for line in text.lines() {
        let l = line.trim();
        if l.is_empty() || l.starts_with('#') {
            continue;
        }
        let mut parts = l.split_whitespace();
        let Some(tag) = parts.next() else { continue };
        if tag == "v" {
            let x: f64 = parts.next().ok_or("OBJ v missing x")?.parse().map_err(|e| format!("OBJ v x: {e}"))?;
            let y: f64 = parts.next().ok_or("OBJ v missing y")?.parse().map_err(|e| format!("OBJ v y: {e}"))?;
            let z: f64 = parts.next().ok_or("OBJ v missing z")?.parse().map_err(|e| format!("OBJ v z: {e}"))?;
            if !x.is_finite() || !y.is_finite() || !z.is_finite() {
                return Err("OBJ contains non-finite vertex coordinate".into());
            }
            raw_verts.push(if convert_yup { Vec3::new(x, -z, y) } else { Vec3::new(x, y, z) });
        } else if tag == "vt" {
            let u: f32 = parts.next().ok_or("OBJ vt missing u")?.parse().map_err(|e| format!("OBJ vt u: {e}"))?;
            let v: f32 = parts.next().map(|x| x.parse().unwrap_or(0.0)).unwrap_or(0.0);
            // OBJ's v runs up the picture; glTF's runs down.
            raw_uvs.push([u, 1.0 - v]);
        } else if tag == "mtllib" {
            if let Some(d) = dir {
                let file = l["mtllib".len()..].trim();
                if let Ok(t) = std::fs::read_to_string(d.join(file)) {
                    mtl.extend(read_mtl(&t, Some(d)));
                }
            }
        } else if tag == "usemtl" {
            let name = l["usemtl".len()..].trim().to_string();
            let slot = if let Some(&s) = slot_of.get(&name) {
                s
            } else {
                let m = mtl.get(&name).cloned().unwrap_or_else(|| Material::flat(name.clone(), [1.0, 1.0, 1.0, 1.0], 0.0, 1.0));
                let s = mesh.materials.len() as u16;
                mesh.materials.push(m);
                slot_of.insert(name, s);
                s
            };
            cur_slot = Some(slot);
        } else if tag == "f" {
            let mut face_verts: SmallVec<[usize; 4]> = SmallVec::new();
            let mut face_uvs: Vec<[f32; 2]> = Vec::new();
            let mut all_uv = true;
            for tok in parts {
                let mut fields = tok.split('/');
                let idx_str = fields.next().unwrap_or("");
                if idx_str.is_empty() {
                    continue;
                }
                let raw_idx: isize = idx_str.parse().map_err(|e| format!("OBJ face index '{tok}': {e}"))?;
                let vi = resolve(raw_idx, raw_verts.len(), "vertex")?;
                let uv = match fields.next() {
                    Some(t) if !t.is_empty() => {
                        let raw_t: isize = t.parse().map_err(|e| format!("OBJ face uv index '{tok}': {e}"))?;
                        Some(raw_uvs[resolve(raw_t, raw_uvs.len(), "uv")?])
                    }
                    _ => None,
                };
                let p = raw_verts[vi];
                let mapped = *weld.entry(weld_key(p)).or_insert_with(|| mesh.add_vert(p));
                if face_verts.last().copied() != Some(mapped) {
                    face_verts.push(mapped);
                    match uv {
                        Some(t) => face_uvs.push(t),
                        None => all_uv = false,
                    }
                }
            }
            if face_verts.len() >= 3 && face_verts.first() == face_verts.last() {
                face_verts.pop();
                face_uvs.pop();
            }
            if face_verts.len() >= 3 {
                let fi = mesh.add_face(face_verts, 0, Some("imported"));
                if all_uv && face_uvs.len() == mesh.faces[fi].verts.len() {
                    mesh.faces[fi].uvs = face_uvs;
                }
                match cur_slot {
                    Some(s) => mesh.faces[fi].mat_id = s,
                    None => unslotted.push(fi),
                }
            }
        }
    }
    if mesh.faces.is_empty() {
        return Err("OBJ contained no valid faces".into());
    }
    // Faces before the first `usemtl` would sit on slot 0 (another material); give them the default.
    if !mesh.materials.is_empty() && !unslotted.is_empty() {
        let s = mesh.add_material(Material::default());
        for fi in unslotted {
            mesh.faces[fi].mat_id = s;
        }
    }
    ensure_outward_winding_if_closed(&mut mesh);
    Ok(mesh)
}

/// Import a binary or ASCII `.stl` mesh from bytes with automatic vertex welding.
pub fn read_stl_bytes(bytes: &[u8]) -> Result<PolyMesh, String> {
    // Check binary STL exact length match
    if bytes.len() >= 84 {
        let n_tris = u32::from_le_bytes([bytes[80], bytes[81], bytes[82], bytes[83]]) as usize;
        if n_tris > 0 && 84 + n_tris * 50 == bytes.len() {
            let mut mesh = PolyMesh::new();
            let mut weld: HashMap<(i64, i64, i64), usize> = HashMap::with_capacity(n_tris);
            for i in 0..n_tris {
                let base = 84 + i * 50 + 12; // skip normal (12 bytes)
                let mut tri = [0usize; 3];
                for k in 0..3 {
                    let off = base + k * 12;
                    let x = f32::from_le_bytes([bytes[off], bytes[off + 1], bytes[off + 2], bytes[off + 3]]) as f64;
                    let y = f32::from_le_bytes([bytes[off + 4], bytes[off + 5], bytes[off + 6], bytes[off + 7]]) as f64;
                    let z = f32::from_le_bytes([bytes[off + 8], bytes[off + 9], bytes[off + 10], bytes[off + 11]]) as f64;
                    if !x.is_finite() || !y.is_finite() || !z.is_finite() {
                        return Err("STL contains non-finite vertex".into());
                    }
                    let p = Vec3::new(x, y, z);
                    tri[k] = *weld.entry(weld_key(p)).or_insert_with(|| mesh.add_vert(p));
                }
                if tri[0] != tri[1] && tri[1] != tri[2] && tri[2] != tri[0] {
                    mesh.add_face(SmallVec::from_slice(&tri), 0, Some("imported"));
                }
            }
            if mesh.faces.is_empty() {
                return Err("binary STL contained no valid triangles".into());
            }
            ensure_outward_winding_if_closed(&mut mesh);
            return Ok(mesh);
        }
    }

    // Fallback: ASCII STL
    let text = std::str::from_utf8(bytes).map_err(|_| "STL is neither valid binary nor UTF-8 ASCII".to_string())?;
    let mut mesh = PolyMesh::new();
    let mut weld: HashMap<(i64, i64, i64), usize> = HashMap::new();
    let mut cur: Vec<usize> = Vec::with_capacity(3);
    for line in text.lines() {
        let l = line.trim();
        if let Some(rest) = l.strip_prefix("vertex") {
            let mut nums = rest.split_whitespace();
            let x: f64 = nums.next().ok_or("ASCII STL vertex x")?.parse().map_err(|e| format!("STL x: {e}"))?;
            let y: f64 = nums.next().ok_or("ASCII STL vertex y")?.parse().map_err(|e| format!("STL y: {e}"))?;
            let z: f64 = nums.next().ok_or("ASCII STL vertex z")?.parse().map_err(|e| format!("STL z: {e}"))?;
            if !x.is_finite() || !y.is_finite() || !z.is_finite() {
                return Err("ASCII STL contains non-finite vertex".into());
            }
            let p = Vec3::new(x, y, z);
            let vi = *weld.entry(weld_key(p)).or_insert_with(|| mesh.add_vert(p));
            cur.push(vi);
            if cur.len() == 3 {
                if cur[0] != cur[1] && cur[1] != cur[2] && cur[2] != cur[0] {
                    mesh.add_face(SmallVec::from_slice(&cur), 0, Some("imported"));
                }
                cur.clear();
            }
        }
    }
    if mesh.faces.is_empty() {
        return Err("STL contained no valid triangles".into());
    }
    ensure_outward_winding_if_closed(&mut mesh);
    Ok(mesh)
}

fn mat4_identity() -> [[f64; 4]; 4] {
    [
        [1.0, 0.0, 0.0, 0.0],
        [0.0, 1.0, 0.0, 0.0],
        [0.0, 0.0, 1.0, 0.0],
        [0.0, 0.0, 0.0, 1.0],
    ]
}

fn mat4_mul(a: &[[f64; 4]; 4], b: &[[f64; 4]; 4]) -> [[f64; 4]; 4] {
    let mut out = [[0.0; 4]; 4];
    for r in 0..4 {
        for c in 0..4 {
            out[r][c] = a[r][0] * b[0][c] + a[r][1] * b[1][c] + a[r][2] * b[2][c] + a[r][3] * b[3][c];
        }
    }
    out
}

fn mat4_transform_pt(m: &[[f64; 4]; 4], p: Vec3) -> Vec3 {
    Vec3::new(
        m[0][0] * p.x + m[0][1] * p.y + m[0][2] * p.z + m[0][3],
        m[1][0] * p.x + m[1][1] * p.y + m[1][2] * p.z + m[1][3],
        m[2][0] * p.x + m[2][1] * p.y + m[2][2] * p.z + m[2][3],
    )
}

fn mat4_det3(m: &[[f64; 4]; 4]) -> f64 {
    m[0][0] * (m[1][1] * m[2][2] - m[1][2] * m[2][1])
        - m[0][1] * (m[1][0] * m[2][2] - m[1][2] * m[2][0])
        + m[0][2] * (m[1][0] * m[2][1] - m[1][1] * m[2][0])
}

fn node_local_matrix(node: &Value) -> [[f64; 4]; 4] {
    if let Some(arr) = node.get("matrix").and_then(|v| v.as_array()) {
        if arr.len() == 16 {
            // glTF column-major matrix
            let mut m = mat4_identity();
            for c in 0..4 {
                for r in 0..4 {
                    m[r][c] = arr[c * 4 + r].as_f64().unwrap_or(if r == c { 1.0 } else { 0.0 });
                }
            }
            return m;
        }
    }
    let t = node
        .get("translation")
        .and_then(|v| v.as_array())
        .filter(|a| a.len() == 3)
        .map(|a| [a[0].as_f64().unwrap_or(0.0), a[1].as_f64().unwrap_or(0.0), a[2].as_f64().unwrap_or(0.0)])
        .unwrap_or([0.0, 0.0, 0.0]);
    let s = node
        .get("scale")
        .and_then(|v| v.as_array())
        .filter(|a| a.len() == 3)
        .map(|a| [a[0].as_f64().unwrap_or(1.0), a[1].as_f64().unwrap_or(1.0), a[2].as_f64().unwrap_or(1.0)])
        .unwrap_or([1.0, 1.0, 1.0]);
    let q = node
        .get("rotation")
        .and_then(|v| v.as_array())
        .filter(|a| a.len() == 4)
        .map(|a| [a[0].as_f64().unwrap_or(0.0), a[1].as_f64().unwrap_or(0.0), a[2].as_f64().unwrap_or(0.0), a[3].as_f64().unwrap_or(1.0)])
        .unwrap_or([0.0, 0.0, 0.0, 1.0]);
    let qlen = (q[0] * q[0] + q[1] * q[1] + q[2] * q[2] + q[3] * q[3]).sqrt();
    let (qx, qy, qz, qw) = if qlen > 1e-12 {
        (q[0] / qlen, q[1] / qlen, q[2] / qlen, q[3] / qlen)
    } else {
        (0.0, 0.0, 0.0, 1.0)
    };
    let r00 = 1.0 - 2.0 * (qy * qy + qz * qz);
    let r01 = 2.0 * (qx * qy - qz * qw);
    let r02 = 2.0 * (qx * qz + qy * qw);
    let r10 = 2.0 * (qx * qy + qz * qw);
    let r11 = 1.0 - 2.0 * (qx * qx + qz * qz);
    let r12 = 2.0 * (qy * qz - qx * qw);
    let r20 = 2.0 * (qx * qz - qy * qw);
    let r21 = 2.0 * (qy * qz + qx * qw);
    let r22 = 1.0 - 2.0 * (qx * qx + qy * qy);
    [
        [r00 * s[0], r01 * s[1], r02 * s[2], t[0]],
        [r10 * s[0], r11 * s[1], r12 * s[2], t[1]],
        [r20 * s[0], r21 * s[1], r22 * s[2], t[2]],
        [0.0, 0.0, 0.0, 1.0],
    ]
}

/// Import a glTF 2.0 binary `.glb` mesh from bytes (positions, triangle indices, node transforms, PBR materials).
/// By default (`yup_override = None`), converts glTF 2.0 Y-up coordinates into Forma's Z-up convention
/// `(x, y, z) -> (x, -z, y)`, while auto-detecting legacy `forma-core 0.2`/`0.4` Z-up exports.
pub fn read_glb_bytes(bytes: &[u8]) -> Result<PolyMesh, String> {
    read_glb_bytes_with_opts(bytes, None)
}

/// Import a glTF 2.0 binary `.glb` mesh from bytes with an optional explicit `yup` axis override.
pub fn read_glb_bytes_with_opts(bytes: &[u8], yup_override: Option<bool>) -> Result<PolyMesh, String> {
    read_glb_bytes_in_dir(bytes, yup_override, None)
}

/// Import a `.glb` whose external image `uri`s (if any) are read from `dir`.
pub fn read_glb_bytes_in_dir(bytes: &[u8], yup_override: Option<bool>, dir: Option<&Path>) -> Result<PolyMesh, String> {
    if bytes.len() < 20 {
        return Err("GLB too short".into());
    }
    let magic = u32::from_le_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]);
    if magic != 0x4654_6C67 {
        return Err("GLB invalid magic header (expected 'glTF')".into());
    }
    let version = u32::from_le_bytes([bytes[4], bytes[5], bytes[6], bytes[7]]);
    if version != 2 {
        return Err(format!("unsupported GLB version {version} (expected 2)"));
    }
    let mut off = 12usize;
    let mut json_slice: Option<&[u8]> = None;
    let mut bin_slice: Option<&[u8]> = None;
    while off + 8 <= bytes.len() {
        let clen = u32::from_le_bytes([bytes[off], bytes[off + 1], bytes[off + 2], bytes[off + 3]]) as usize;
        let ctype = u32::from_le_bytes([bytes[off + 4], bytes[off + 5], bytes[off + 6], bytes[off + 7]]);
        off += 8;
        if off + clen > bytes.len() {
            return Err("GLB chunk length out of bounds".into());
        }
        let chunk = &bytes[off..off + clen];
        if ctype == 0x4E4F_534A {
            json_slice = Some(chunk);
        } else if ctype == 0x004E_4942 {
            bin_slice = Some(chunk);
        }
        off += clen;
    }
    let json_bytes = json_slice.ok_or("GLB missing JSON chunk")?;
    let bin = bin_slice.ok_or("GLB missing BIN chunk")?;
    let gltf: Value = serde_json::from_slice(json_bytes).map_err(|e| format!("GLB JSON parse: {e}"))?;

    // Determine whether to convert glTF Y-up -> Forma Z-up: (x, y, z) -> (x, -z, y).
    // Standard glTF 2.0 is strictly Y-up; legacy forma-core 0.2/0.4 GLBs without `asset.extras.forma_yup`
    // were emitted Z-up and are preserved transparently for backwards compatibility.
    let convert_yup = if let Some(explicit) = yup_override {
        explicit
    } else if let Some(flag) = gltf
        .get("asset")
        .and_then(|a| a.get("extras"))
        .and_then(|e| e.get("forma_yup"))
        .and_then(|v| v.as_bool())
    {
        flag
    } else {
        let gen = gltf
            .get("asset")
            .and_then(|a| a.get("generator"))
            .and_then(|v| v.as_str())
            .unwrap_or("");
        !(gen.starts_with("forma-core 0.2") || gen.starts_with("forma-core 0.4"))
    };

    let accessors = gltf.get("accessors").and_then(|v| v.as_array()).ok_or("GLB missing accessors")?;
    let buffer_views = gltf.get("bufferViews").and_then(|v| v.as_array()).ok_or("GLB missing bufferViews")?;
    let meshes_arr = gltf.get("meshes").and_then(|v| v.as_array()).ok_or("GLB missing meshes")?;
    let mats_arr = gltf.get("materials").and_then(|v| v.as_array());

    // Build node world transforms -> (mesh_idx, world_matrix) starting from active scene roots
    let mut mesh_instances: Vec<(usize, [[f64; 4]; 4])> = Vec::new();
    if let Some(nodes) = gltf.get("nodes").and_then(|v| v.as_array()) {
        let mut stack: Vec<(usize, [[f64; 4]; 4], usize)> = Vec::new();
        let active_scene_idx = gltf.get("scene").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
        if let Some(root_nodes) = gltf
            .get("scenes")
            .and_then(|v| v.as_array())
            .and_then(|arr| arr.get(active_scene_idx).or_else(|| arr.first()))
            .and_then(|sc| sc.get("nodes"))
            .and_then(|v| v.as_array())
        {
            for rn in root_nodes.iter().rev() {
                if let Some(ri) = rn.as_u64().map(|x| x as usize) {
                    if ri < nodes.len() {
                        stack.push((ri, mat4_identity(), 0));
                    }
                }
            }
        }
        if stack.is_empty() {
            let mut has_parent = vec![false; nodes.len()];
            for n in nodes {
                if let Some(ch) = n.get("children").and_then(|v| v.as_array()) {
                    for c in ch {
                        if let Some(ci) = c.as_u64().map(|x| x as usize) {
                            if ci < has_parent.len() {
                                has_parent[ci] = true;
                            }
                        }
                    }
                }
            }
            for (i, &hp) in has_parent.iter().enumerate() {
                if !hp {
                    stack.push((i, mat4_identity(), 0));
                }
            }
        }
        while let Some((ni, parent_m, depth)) = stack.pop() {
            if depth > 64 || ni >= nodes.len() {
                continue;
            }
            let local = node_local_matrix(&nodes[ni]);
            let world = mat4_mul(&parent_m, &local);
            if let Some(mi) = nodes[ni].get("mesh").and_then(|v| v.as_u64()) {
                mesh_instances.push((mi as usize, world));
            }
            if let Some(ch) = nodes[ni].get("children").and_then(|v| v.as_array()) {
                for c in ch {
                    if let Some(ci) = c.as_u64() {
                        stack.push((ci as usize, world, depth + 1));
                    }
                }
            }
        }
    }
    if mesh_instances.is_empty() {
        for i in 0..meshes_arr.len() {
            mesh_instances.push((i, mat4_identity()));
        }
    }

    let mut out = PolyMesh::new();
    let mut weld: HashMap<(i64, i64, i64), usize> = HashMap::new();
    let mut mat_map: HashMap<usize, u16> = HashMap::new();
    let mut image_cache: HashMap<usize, ImageData> = HashMap::new();
    let mut prim_without_material = false;
    let mut face_has_material: Vec<bool> = Vec::new();

    for (mesh_idx, world_m) in mesh_instances {
        let Some(mobj) = meshes_arr.get(mesh_idx) else { continue };
        let Some(prims) = mobj.get("primitives").and_then(|v| v.as_array()) else { continue };
        let flip_winding = mat4_det3(&world_m) < 0.0;
        for prim in prims {
            // Mode defaults to 4 (TRIANGLES)
            let mode = prim.get("mode").and_then(|v| v.as_u64()).unwrap_or(4);
            if mode != 4 {
                continue;
            }
            let Some(pos_acc_i) = prim.get("attributes").and_then(|a| a.get("POSITION")).and_then(|v| v.as_u64()) else {
                continue;
            };
            let pos_acc = accessors.get(pos_acc_i as usize).ok_or("GLB POSITION accessor OOB")?;
            let pos_bv_i = pos_acc.get("bufferView").and_then(|v| v.as_u64()).ok_or("GLB POSITION missing bufferView")? as usize;
            let pos_bv = buffer_views.get(pos_bv_i).ok_or("GLB POSITION bufferView OOB")?;
            let pos_count = pos_acc.get("count").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
            let pos_off = pos_bv.get("byteOffset").and_then(|v| v.as_u64()).unwrap_or(0) as usize
                + pos_acc.get("byteOffset").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
            let pos_stride = pos_bv.get("byteStride").and_then(|v| v.as_u64()).unwrap_or(12) as usize;
            if pos_stride < 12 || pos_count == 0 || pos_off + (pos_count - 1) * pos_stride + 12 > bin.len() {
                return Err("GLB POSITION buffer slice out of bounds".into());
            }

            let mut local_v: Vec<usize> = Vec::with_capacity(pos_count);
            for i in 0..pos_count {
                let p_off = pos_off + i * pos_stride;
                let x = f32::from_le_bytes([bin[p_off], bin[p_off + 1], bin[p_off + 2], bin[p_off + 3]]) as f64;
                let y = f32::from_le_bytes([bin[p_off + 4], bin[p_off + 5], bin[p_off + 6], bin[p_off + 7]]) as f64;
                let z = f32::from_le_bytes([bin[p_off + 8], bin[p_off + 9], bin[p_off + 10], bin[p_off + 11]]) as f64;
                if !x.is_finite() || !y.is_finite() || !z.is_finite() {
                    return Err("GLB contains non-finite vertex".into());
                }
                let wp_raw = mat4_transform_pt(&world_m, Vec3::new(x, y, z));
                let wp = if convert_yup {
                    Vec3::new(wp_raw.x, -wp_raw.z, wp_raw.y)
                } else {
                    wp_raw
                };
                let vi = *weld.entry(weld_key(wp)).or_insert_with(|| out.add_vert(wp));
                local_v.push(vi);
            }

            // Optional PBR material, with its texture slots (glTF defaults where a value is absent).
            let mat_slot: Option<u16> = match prim.get("material").and_then(|v| v.as_u64()).map(|mi| mi as usize) {
                None => None,
                Some(mi) => {
                    if let Some(&slot) = mat_map.get(&mi) {
                        Some(slot)
                    } else if let Some(mval) = mats_arr.and_then(|a| a.get(mi)) {
                        let mat = read_gltf_material(mval, &gltf, bin, dir, &mut image_cache)?;
                        let slot = out.materials.len() as u16;
                        out.materials.push(mat);
                        mat_map.insert(mi, slot);
                        Some(slot)
                    } else {
                        None
                    }
                }
            };
            if mat_slot.is_none() {
                prim_without_material = true;
            }

            // TEXCOORD_0, one UV per POSITION entry.
            let local_uv: Option<Vec<[f32; 2]>> = match prim.get("attributes").and_then(|a| a.get("TEXCOORD_0")).and_then(|v| v.as_u64()) {
                Some(ai) => Some(read_vec2_accessor(accessors, buffer_views, bin, ai as usize)?),
                None => None,
            };
            if let Some(ref uv) = local_uv {
                if uv.len() != pos_count {
                    return Err(format!("GLB TEXCOORD_0 has {} entries for {} positions", uv.len(), pos_count));
                }
            }

            // Read triangle indices (or non-indexed triples)
            let indices: Vec<usize> = if let Some(idx_acc_i) = prim.get("indices").and_then(|v| v.as_u64()) {
                let idx_acc = accessors.get(idx_acc_i as usize).ok_or("GLB indices accessor OOB")?;
                let idx_bv_i = idx_acc.get("bufferView").and_then(|v| v.as_u64()).ok_or("GLB indices missing bufferView")? as usize;
                let idx_bv = buffer_views.get(idx_bv_i).ok_or("GLB indices bufferView OOB")?;
                let count = idx_acc.get("count").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
                let ctype = idx_acc.get("componentType").and_then(|v| v.as_u64()).unwrap_or(5123);
                let ioff = idx_bv.get("byteOffset").and_then(|v| v.as_u64()).unwrap_or(0) as usize
                    + idx_acc.get("byteOffset").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
                let elem_sz = match ctype {
                    5121 => 1usize,
                    5123 => 2usize,
                    5125 => 4usize,
                    other => return Err(format!("GLB unsupported index componentType {other}")),
                };
                if ioff + count * elem_sz > bin.len() {
                    return Err("GLB indices buffer out of bounds".into());
                }
                let mut v = Vec::with_capacity(count);
                for i in 0..count {
                    let o = ioff + i * elem_sz;
                    let ix = match ctype {
                        5121 => bin[o] as usize,
                        5123 => u16::from_le_bytes([bin[o], bin[o + 1]]) as usize,
                        5125 => u32::from_le_bytes([bin[o], bin[o + 1], bin[o + 2], bin[o + 3]]) as usize,
                        _ => 0,
                    };
                    if ix >= local_v.len() {
                        return Err("GLB index exceeds POSITION count".into());
                    }
                    v.push(ix);
                }
                v
            } else {
                (0..local_v.len()).collect()
            };

            for tri_l in indices.chunks_exact(3) {
                let tri = [local_v[tri_l[0]], local_v[tri_l[1]], local_v[tri_l[2]]];
                if tri[0] != tri[1] && tri[1] != tri[2] && tri[2] != tri[0] {
                    let order = if flip_winding { [0, 2, 1] } else { [0, 1, 2] };
                    let ordered = [tri[order[0]], tri[order[1]], tri[order[2]]];
                    let fi = out.add_face(SmallVec::from_slice(&ordered), 0, Some("imported"));
                    if let Some(ref uv) = local_uv {
                        out.faces[fi].uvs = order.iter().map(|&k| uv[tri_l[k]]).collect();
                    }
                    if let Some(slot) = mat_slot {
                        out.faces[fi].mat_id = slot;
                    }
                    face_has_material.push(mat_slot.is_some());
                }
            }
        }
    }

    if out.faces.is_empty() {
        return Err("GLB contained no triangle meshes".into());
    }
    // A primitive with no material would land on slot 0 (another primitive's material) once any
    // material exists; give it the glTF default material instead.
    if prim_without_material && !out.materials.is_empty() {
        let s = out.add_material(Material::flat("gltf_default", [1.0, 1.0, 1.0, 1.0], 1.0, 1.0));
        for (fi, has) in face_has_material.iter().enumerate() {
            if !has {
                out.faces[fi].mat_id = s;
            }
        }
    }
    ensure_outward_winding_if_closed(&mut out);
    Ok(out)
}

/// Read a VEC2 accessor (float, or normalized unsigned byte/short) as f32 pairs.
fn read_vec2_accessor(accessors: &[Value], buffer_views: &[Value], bin: &[u8], ai: usize) -> Result<Vec<[f32; 2]>, String> {
    let acc = accessors.get(ai).ok_or("GLB TEXCOORD_0 accessor OOB")?;
    let bv_i = acc.get("bufferView").and_then(|v| v.as_u64()).ok_or("GLB TEXCOORD_0 missing bufferView")? as usize;
    let bv = buffer_views.get(bv_i).ok_or("GLB TEXCOORD_0 bufferView OOB")?;
    let count = acc.get("count").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
    let ctype = acc.get("componentType").and_then(|v| v.as_u64()).unwrap_or(5126);
    let (csize, scale) = match ctype {
        5126 => (4usize, 1.0f32),
        5121 => (1, 255.0),
        5123 => (2, 65535.0),
        other => return Err(format!("GLB TEXCOORD_0 unsupported componentType {other}")),
    };
    let off = bv.get("byteOffset").and_then(|v| v.as_u64()).unwrap_or(0) as usize
        + acc.get("byteOffset").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
    let stride = bv.get("byteStride").and_then(|v| v.as_u64()).unwrap_or((csize * 2) as u64) as usize;
    if count == 0 {
        return Ok(Vec::new());
    }
    if off + (count - 1) * stride + csize * 2 > bin.len() {
        return Err("GLB TEXCOORD_0 buffer slice out of bounds".into());
    }
    let comp = |o: usize| -> f32 {
        match ctype {
            5126 => f32::from_le_bytes([bin[o], bin[o + 1], bin[o + 2], bin[o + 3]]),
            5121 => bin[o] as f32 / scale,
            _ => u16::from_le_bytes([bin[o], bin[o + 1]]) as f32 / scale,
        }
    };
    Ok((0..count)
        .map(|i| {
            let o = off + i * stride;
            [comp(o), comp(o + csize)]
        })
        .collect())
}

/// Decode standard or URL-safe base64 (padding optional, whitespace ignored).
fn base64_decode(s: &str) -> Result<Vec<u8>, String> {
    let mut out = Vec::with_capacity(s.len() * 3 / 4);
    let mut acc: u32 = 0;
    let mut bits = 0u32;
    for c in s.bytes() {
        let v = match c {
            b'A'..=b'Z' => c - b'A',
            b'a'..=b'z' => c - b'a' + 26,
            b'0'..=b'9' => c - b'0' + 52,
            b'+' | b'-' => 62,
            b'/' | b'_' => 63,
            b'=' | b'\n' | b'\r' | b' ' | b'\t' => continue,
            _ => return Err(format!("invalid base64 character '{}'", c as char)),
        } as u32;
        acc = (acc << 6) | v;
        bits += 6;
        if bits >= 8 {
            bits -= 8;
            out.push((acc >> bits) as u8);
            acc &= (1 << bits) - 1;
        }
    }
    Ok(out)
}

/// The picture behind glTF image `idx`: from a bufferView, a `data:` URI or a file beside the GLB.
fn read_gltf_image(gltf: &Value, bin: &[u8], dir: Option<&Path>, idx: usize, cache: &mut HashMap<usize, ImageData>) -> Result<ImageData, String> {
    if let Some(img) = cache.get(&idx) {
        return Ok(img.clone());
    }
    let img = gltf
        .get("images")
        .and_then(|v| v.as_array())
        .and_then(|a| a.get(idx))
        .ok_or(format!("GLB image {idx} missing"))?;
    let declared = img.get("mimeType").and_then(|v| v.as_str()).map(|s| s.to_string());
    let (bytes, name): (Vec<u8>, String) = if let Some(bv_i) = img.get("bufferView").and_then(|v| v.as_u64()) {
        let bv = gltf
            .get("bufferViews")
            .and_then(|v| v.as_array())
            .and_then(|a| a.get(bv_i as usize))
            .ok_or("GLB image bufferView OOB")?;
        let off = bv.get("byteOffset").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
        let len = bv.get("byteLength").and_then(|v| v.as_u64()).unwrap_or(0) as usize;
        if off + len > bin.len() {
            return Err("GLB image bufferView out of bounds".into());
        }
        (bin[off..off + len].to_vec(), String::new())
    } else if let Some(uri) = img.get("uri").and_then(|v| v.as_str()) {
        if let Some(rest) = uri.strip_prefix("data:") {
            let comma = rest.find(',').ok_or("GLB image data URI has no ','")?;
            if !rest[..comma].ends_with(";base64") {
                return Err("GLB image data URI is not base64".into());
            }
            (base64_decode(&rest[comma + 1..])?, String::new())
        } else {
            let d = dir.ok_or(format!("GLB image '{uri}' is an external file and no folder was given"))?;
            let path = d.join(uri.replace("%20", " "));
            (std::fs::read(&path).map_err(|e| format!("GLB image {}: {e}", path.display()))?, uri.to_string())
        }
    } else {
        return Err(format!("GLB image {idx} has neither bufferView nor uri"));
    };
    let mime = declared.unwrap_or_else(|| sniff_mime(&bytes, &name));
    let data = ImageData { mime, bytes: Arc::new(bytes) };
    cache.insert(idx, data.clone());
    Ok(data)
}

/// One `textureInfo` (`{"index": n, "texCoord": k}`) as a texture slot. Only TEXCOORD_0 is read.
fn read_texture_info(info: Option<&Value>, gltf: &Value, bin: &[u8], dir: Option<&Path>, cache: &mut HashMap<usize, ImageData>) -> Result<Option<TextureSlot>, String> {
    let Some(info) = info else { return Ok(None) };
    let Some(ti) = info.get("index").and_then(|v| v.as_u64()) else { return Ok(None) };
    let tex = gltf
        .get("textures")
        .and_then(|v| v.as_array())
        .and_then(|a| a.get(ti as usize))
        .ok_or(format!("GLB texture {ti} missing"))?;
    let Some(src) = tex.get("source").and_then(|v| v.as_u64()) else { return Ok(None) };
    let image = read_gltf_image(gltf, bin, dir, src as usize, cache)?;
    let sampler = tex
        .get("sampler")
        .and_then(|v| v.as_u64())
        .and_then(|si| gltf.get("samplers").and_then(|v| v.as_array()).and_then(|a| a.get(si as usize)))
        .cloned();
    Ok(Some(TextureSlot { image, sampler }))
}

fn read_gltf_material(mval: &Value, gltf: &Value, bin: &[u8], dir: Option<&Path>, cache: &mut HashMap<usize, ImageData>) -> Result<Material, String> {
    let pbr = mval.get("pbrMetallicRoughness");
    let f = |v: Option<&Value>, d: f64| v.and_then(|x| x.as_f64()).unwrap_or(d) as f32;
    // glTF 2.0 defaults: baseColorFactor white, metallic 1, roughness 1.
    let color = pbr
        .and_then(|p| p.get("baseColorFactor"))
        .and_then(|v| v.as_array())
        .filter(|a| a.len() >= 3)
        .map(|a| [f(a.first(), 1.0), f(a.get(1), 1.0), f(a.get(2), 1.0), f(a.get(3), 1.0)])
        .unwrap_or([1.0, 1.0, 1.0, 1.0]);
    let mut mat = Material::flat(
        mval.get("name").and_then(|v| v.as_str()).unwrap_or("imported_mat"),
        color,
        f(pbr.and_then(|p| p.get("metallicFactor")), 1.0),
        f(pbr.and_then(|p| p.get("roughnessFactor")), 1.0),
    );
    mat.base_color_texture = read_texture_info(pbr.and_then(|p| p.get("baseColorTexture")), gltf, bin, dir, cache)?;
    mat.metallic_roughness_texture = read_texture_info(pbr.and_then(|p| p.get("metallicRoughnessTexture")), gltf, bin, dir, cache)?;
    mat.normal_texture = read_texture_info(mval.get("normalTexture"), gltf, bin, dir, cache)?;
    mat.emissive_texture = read_texture_info(mval.get("emissiveTexture"), gltf, bin, dir, cache)?;
    mat.emissive_factor = mval
        .get("emissiveFactor")
        .and_then(|v| v.as_array())
        .filter(|a| a.len() == 3)
        .map(|a| [f(a.first(), 0.0), f(a.get(1), 0.0), f(a.get(2), 0.0)]);
    mat.double_sided = mval.get("doubleSided").and_then(|v| v.as_bool()).unwrap_or(false);
    mat.alpha_mode = mval.get("alphaMode").and_then(|v| v.as_str()).map(|s| s.to_string());
    mat.alpha_cutoff = mval.get("alphaCutoff").and_then(|v| v.as_f64()).map(|x| x as f32);
    Ok(mat)
}

/// Import mesh bytes by format extension (`glb`, `obj`, `stl`) with optional `yup` override for `.glb`.
pub fn import_mesh_bytes_with_opts(bytes: &[u8], ext: &str, yup: Option<bool>) -> Result<PolyMesh, String> {
    import_mesh_bytes_in_dir(bytes, ext, yup, None)
}

/// Import mesh bytes by extension; side files (OBJ `mtllib`/`map_Kd`, GLB external images) are read from `dir`.
pub fn import_mesh_bytes_in_dir(bytes: &[u8], ext: &str, yup: Option<bool>, dir: Option<&Path>) -> Result<PolyMesh, String> {
    match ext.trim_start_matches('.').to_lowercase().as_str() {
        "glb" => read_glb_bytes_in_dir(bytes, yup, dir),
        "obj" => read_obj_bytes_with_opts(bytes, yup, dir),
        "stl" => read_stl_bytes(bytes),
        other => Err(format!("unsupported import extension '.{other}' (supported: .glb, .obj, .stl)")),
    }
}

/// Import mesh bytes by format extension (`glb`, `obj`, `stl`).
pub fn import_mesh_bytes(bytes: &[u8], ext: &str) -> Result<PolyMesh, String> {
    import_mesh_bytes_with_opts(bytes, ext, None)
}

/// Import mesh file from disk by extension (`.glb`, `.obj`, `.stl`) with optional `yup` override for `.glb`.
pub fn import_mesh_with_opts(path: &Path, yup: Option<bool>) -> Result<PolyMesh, String> {
    let ext = path
        .extension()
        .and_then(|s| s.to_str())
        .unwrap_or("");
    let bytes = std::fs::read(path).map_err(|e| format!("read {}: {e}", path.display()))?;
    import_mesh_bytes_in_dir(&bytes, ext, yup, path.parent())
}

/// Import mesh file from disk by extension (`.glb`, `.obj`, `.stl`).
pub fn import_mesh(path: &Path) -> Result<PolyMesh, String> {
    import_mesh_with_opts(path, None)
}
