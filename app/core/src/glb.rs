//! Just enough of a GLB reader for the Workbench's numbers: triangles, vertices, and each texture's size from its
//! PNG header. Nothing is decoded beyond that; the viewport loads the file itself.
use serde::Serialize;
use serde_json::Value;
use std::path::Path;

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct GlbSummary {
    pub bytes: u64,
    pub triangles: u64,
    pub vertices: u64,
    pub meshes: usize,
    pub materials: usize,
    /// (map name, width, height) for each material texture slot that points at a PNG or JPEG.
    pub textures: Vec<Texture>,
}

#[derive(Debug, Clone, PartialEq, Serialize)]
pub struct Texture {
    pub map: String,
    pub width: u32,
    pub height: u32,
    /// The sampler says nearest for both mag and min (9728).
    pub nearest: bool,
}

pub fn read(path: &Path) -> crate::Result<GlbSummary> {
    let b = std::fs::read(path).map_err(|e| format!("{}: {e}", path.display()))?;
    parse(&b).map_err(|e| format!("{}: {e}", path.display()))
}

fn u32le(b: &[u8], at: usize) -> Option<u32> {
    b.get(at..at + 4)
        .map(|s| u32::from_le_bytes([s[0], s[1], s[2], s[3]]))
}

/// A GLB's JSON chunk.
pub fn json(b: &[u8]) -> crate::Result<Value> {
    if b.get(0..4) != Some(b"glTF") {
        return Err("not a GLB file".into());
    }
    let jlen = u32le(b, 12).ok_or("short GLB")? as usize;
    if b.get(16..20) != Some(b"JSON") {
        return Err("GLB has no JSON chunk first".into());
    }
    let json = b
        .get(20..20 + jlen)
        .ok_or("GLB JSON chunk runs past the end")?;
    serde_json::from_slice(json).map_err(|e| format!("GLB JSON: {e}"))
}

/// Is everything the file points at in it? Each accessor's bytes lie in their bufferView, each view's in its buffer, and
/// every mesh, skin and clip names accessors there are. Buffers kept as data: URIs are taken at their word.
pub fn whole(j: &Value, b: &[u8]) -> bool {
    fn list<'a>(v: &'a Value, k: &str) -> &'a [Value] {
        v[k].as_array().map_or(&[], Vec::as_slice)
    }
    let num = |v: &Value, or: u64| v.as_u64().unwrap_or(or);
    let bin = u32le(b, 12).map_or(0, |n| b.len().saturating_sub(28 + n as usize)) as u64;
    let views = list(j, "bufferViews");
    let views_ok = views.iter().all(|v| {
        let buffer = &j["buffers"][num(&v["buffer"], u64::MAX) as usize];
        let has = match (buffer.is_object(), buffer["uri"].is_string()) {
            (true, true) => num(&buffer["byteLength"], 0),
            (true, false) => bin,
            _ => return false,
        };
        num(&v["byteOffset"], 0).saturating_add(num(&v["byteLength"], u64::MAX)) <= has
    });
    let accessors = list(j, "accessors");
    let accessors_ok = accessors.iter().all(|a| {
        if a["bufferView"].is_null() {
            return true;
        }
        let Some(v) = views.get(num(&a["bufferView"], u64::MAX) as usize) else {
            return false;
        };
        let size = match a["componentType"].as_u64() {
            Some(5120 | 5121) => 1,
            Some(5122 | 5123) => 2,
            Some(5125 | 5126) => 4,
            _ => return false,
        };
        let parts = match a["type"].as_str() {
            Some("SCALAR") => 1,
            Some("VEC2") => 2,
            Some("VEC3") => 3,
            Some("VEC4" | "MAT2") => 4,
            Some("MAT3") => 9,
            Some("MAT4") => 16,
            _ => return false,
        };
        let count = num(&a["count"], 0);
        let stride = num(&v["byteStride"], size * parts);
        let bytes = count
            .saturating_sub(1)
            .saturating_mul(stride)
            .saturating_add(if count > 0 { size * parts } else { 0 });
        num(&a["byteOffset"], 0).saturating_add(bytes) <= num(&v["byteLength"], 0)
    });
    let there = |v: &Value| v.is_null() || num(v, u64::MAX) < accessors.len() as u64;
    views_ok
        && accessors_ok
        && list(j, "meshes")
            .iter()
            .flat_map(|m| list(m, "primitives"))
            .all(|p| {
                there(&p["indices"])
                    && p["attributes"]
                        .as_object()
                        .is_none_or(|a| a.values().all(there))
            })
        && list(j, "skins")
            .iter()
            .all(|s| there(&s["inverseBindMatrices"]))
        && list(j, "animations")
            .iter()
            .flat_map(|a| list(a, "samplers"))
            .all(|s| there(&s["input"]) && there(&s["output"]))
}

pub fn parse(b: &[u8]) -> crate::Result<GlbSummary> {
    let j = json(b)?;
    let jlen = u32le(b, 12).ok_or("short GLB")? as usize;
    let bin_at = 20 + jlen;
    let bin = match (u32le(b, bin_at), b.get(bin_at + 4..bin_at + 8)) {
        (Some(n), Some(t)) if t == b"BIN\0" => b.get(bin_at + 8..bin_at + 8 + n as usize),
        _ => None,
    };

    let acc = |i: &Value| {
        i.as_u64()
            .and_then(|i| j["accessors"].get(i as usize))
            .and_then(|a| a["count"].as_u64())
    };
    let (mut triangles, mut vertices) = (0, 0);
    let meshes = j["meshes"].as_array().map(Vec::as_slice).unwrap_or(&[]);
    for m in meshes {
        for p in m["primitives"].as_array().map(Vec::as_slice).unwrap_or(&[]) {
            let mode = p["mode"].as_u64().unwrap_or(4);
            let verts = acc(&p["attributes"]["POSITION"]).unwrap_or(0);
            vertices += verts;
            if mode == 4 {
                triangles += acc(&p["indices"]).unwrap_or(verts) / 3;
            }
        }
    }

    let mut textures = vec![];
    let materials = j["materials"].as_array().map(Vec::as_slice).unwrap_or(&[]);
    for m in materials {
        let slots = [
            ("baseColor", &m["pbrMetallicRoughness"]["baseColorTexture"]),
            (
                "metallicRoughness",
                &m["pbrMetallicRoughness"]["metallicRoughnessTexture"],
            ),
            ("normal", &m["normalTexture"]),
            ("occlusion", &m["occlusionTexture"]),
            ("emissive", &m["emissiveTexture"]),
        ];
        for (name, slot) in slots {
            let Some(ti) = slot["index"].as_u64() else {
                continue;
            };
            let tex = &j["textures"][ti as usize];
            let sampler = tex["sampler"].as_u64().map(|s| &j["samplers"][s as usize]);
            let nearest = sampler.is_some_and(|s| s["magFilter"] == 9728 && s["minFilter"] == 9728);
            let img = tex["source"].as_u64().map(|s| &j["images"][s as usize]);
            let bytes = img.and_then(|i| i["bufferView"].as_u64()).and_then(|v| {
                let v = &j["bufferViews"][v as usize];
                let off = v["byteOffset"].as_u64().unwrap_or(0) as usize;
                let len = v["byteLength"].as_u64()? as usize;
                bin?.get(off..off + len)
            });
            if let Some((w, h)) = bytes.and_then(image_size) {
                textures.push(Texture {
                    map: name.into(),
                    width: w,
                    height: h,
                    nearest,
                });
            }
        }
    }
    Ok(GlbSummary {
        bytes: b.len() as u64,
        triangles,
        vertices,
        meshes: meshes.len(),
        materials: materials.len(),
        textures,
    })
}

/// How many directions `outline` looks along.
const OUTLINE: usize = 64;

/// The outermost points of a model: for each of 64 directions spread evenly over a ball, the vertex furthest that way.
/// Enough to frame the model from any side. Only the GLB's JSON and its positions are read, not its textures. Empty
/// when the file does not say plainly where its points are (moved nodes, packed positions).
pub fn outline(path: &Path) -> crate::Result<Vec<[f32; 3]>> {
    use std::io::{Read, Seek, SeekFrom};
    let err = |e: &dyn std::fmt::Display| format!("{}: {e}", path.display());
    let mut f = std::fs::File::open(path).map_err(|e| err(&e))?;
    let mut head = [0; 20];
    f.read_exact(&mut head).map_err(|e| err(&e))?;
    if &head[0..4] != b"glTF" || &head[16..20] != b"JSON" {
        return Err(err(&"not a GLB file"));
    }
    let len = u64::from(u32le(&head, 12).unwrap_or(0));
    let mut json = vec![];
    f.by_ref()
        .take(len)
        .read_to_end(&mut json)
        .map_err(|e| err(&e))?;
    let j: Value = serde_json::from_slice(&json).map_err(|e| err(&e))?;
    let items = |v: &Value| v.as_array().cloned().unwrap_or_default();
    let moved = ["matrix", "translation", "rotation", "scale"];
    if items(&j["nodes"])
        .iter()
        .any(|n| moved.iter().any(|k| !n[*k].is_null()))
    {
        return Ok(vec![]);
    }
    // evenly spread directions: a spiral from pole to pole
    let turn = std::f32::consts::PI * (3.0 - 5f32.sqrt());
    let dirs: Vec<[f32; 3]> = (0..OUTLINE)
        .map(|i| {
            let y = 1.0 - 2.0 * (i as f32 + 0.5) / OUTLINE as f32;
            let r = (1.0 - y * y).sqrt();
            [r * (turn * i as f32).cos(), y, r * (turn * i as f32).sin()]
        })
        .collect();
    let mut far = vec![(f32::MIN, [0f32; 3]); OUTLINE];
    for p in items(&j["meshes"])
        .iter()
        .flat_map(|m| items(&m["primitives"]))
    {
        let Some(a) = p["attributes"]["POSITION"]
            .as_u64()
            .and_then(|i| j["accessors"].get(i as usize))
        else {
            return Ok(vec![]);
        };
        let view = a["bufferView"]
            .as_u64()
            .and_then(|i| j["bufferViews"].get(i as usize));
        let (Some(view), Some(5126), true) =
            (view, a["componentType"].as_u64(), a["sparse"].is_null())
        else {
            return Ok(vec![]);
        };
        let at = |v: &Value| v["byteOffset"].as_u64().unwrap_or(0);
        let count = a["count"].as_u64().unwrap_or(0);
        let stride = view["byteStride"].as_u64().unwrap_or(12).max(12);
        // past the header, the JSON chunk and the BIN chunk's own head
        f.seek(SeekFrom::Start(20 + len + 8 + at(view) + at(a)))
            .map_err(|e| err(&e))?;
        let mut bytes = vec![];
        f.by_ref()
            .take(count * stride)
            .read_to_end(&mut bytes)
            .map_err(|e| err(&e))?;
        for v in bytes.chunks(stride as usize).filter(|c| c.len() >= 12) {
            let v = [0, 4, 8].map(|k| f32::from_le_bytes([v[k], v[k + 1], v[k + 2], v[k + 3]]));
            for (d, best) in dirs.iter().zip(&mut far) {
                let s = d[0] * v[0] + d[1] * v[1] + d[2] * v[2];
                if s > best.0 {
                    *best = (s, v);
                }
            }
        }
    }
    let mut out: Vec<[f32; 3]> = vec![];
    for (s, v) in far {
        if s > f32::MIN && !out.contains(&v) {
            out.push(v);
        }
    }
    Ok(out)
}

/// Width and height from a PNG's IHDR or a JPEG's SOF marker.
pub fn image_size(b: &[u8]) -> Option<(u32, u32)> {
    if b.starts_with(b"\x89PNG\r\n\x1a\n") && b.get(12..16) == Some(b"IHDR") {
        let be = |at: usize| {
            b.get(at..at + 4)
                .map(|s| u32::from_be_bytes([s[0], s[1], s[2], s[3]]))
        };
        return Some((be(16)?, be(20)?));
    }
    if b.starts_with(&[0xff, 0xd8]) {
        let mut i = 2;
        while i + 9 < b.len() {
            if b[i] != 0xff {
                return None;
            }
            let marker = b[i + 1];
            let len = u16::from_be_bytes([b[i + 2], b[i + 3]]) as usize;
            if (0xc0..=0xcf).contains(&marker) && ![0xc4, 0xc8, 0xcc].contains(&marker) {
                let h = u16::from_be_bytes([b[i + 5], b[i + 6]]) as u32;
                let w = u16::from_be_bytes([b[i + 7], b[i + 8]]) as u32;
                return Some((w, h));
            }
            i += 2 + len;
        }
    }
    None
}

/// A small GLB for tests: `tris` triangles over `verts` vertices, one material with a `size` x `size` PNG header
/// as its base colour (nearest).
#[doc(hidden)]
pub fn test_glb(tris: u64, verts: u64, size: u32) -> Vec<u8> {
    let mut png = b"\x89PNG\r\n\x1a\n\0\0\0\x0dIHDR".to_vec();
    png.extend(size.to_be_bytes());
    png.extend(size.to_be_bytes());
    png.extend([8, 2, 0, 0, 0]);
    while !png.len().is_multiple_of(4) {
        png.push(0);
    }
    let j = serde_json::json!({
        "asset": {"version": "2.0"},
        "meshes": [{"primitives": [{"attributes": {"POSITION": 0}, "indices": 1, "material": 0}]}],
        "accessors": [{"count": verts}, {"count": tris * 3}],
        "materials": [{"pbrMetallicRoughness": {"baseColorTexture": {"index": 0}}}],
        "textures": [{"sampler": 0, "source": 0}],
        "samplers": [{"magFilter": 9728, "minFilter": 9728}],
        "images": [{"bufferView": 0, "mimeType": "image/png"}],
        "bufferViews": [{"buffer": 0, "byteOffset": 0, "byteLength": png.len()}],
        "buffers": [{"byteLength": png.len()}]
    });
    let mut js = serde_json::to_vec(&j).unwrap();
    while !js.len().is_multiple_of(4) {
        js.push(b' ');
    }
    let total = 12 + 8 + js.len() + 8 + png.len();
    let mut out = b"glTF".to_vec();
    out.extend(2u32.to_le_bytes());
    out.extend((total as u32).to_le_bytes());
    out.extend((js.len() as u32).to_le_bytes());
    out.extend(b"JSON");
    out.extend(js);
    out.extend((png.len() as u32).to_le_bytes());
    out.extend(b"BIN\0");
    out.extend(png);
    out
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn counts_and_texture_size() {
        let s = parse(&test_glb(1106, 3318, 256)).unwrap();
        assert_eq!(
            (s.triangles, s.vertices, s.meshes, s.materials),
            (1106, 3318, 1, 1)
        );
        assert_eq!(
            s.textures,
            vec![Texture {
                map: "baseColor".into(),
                width: 256,
                height: 256,
                nearest: true
            }]
        );
    }

    #[test]
    fn a_file_that_points_past_its_own_end_is_not_whole() {
        let b = test_glb(4, 12, 8);
        let j = json(&b).unwrap();
        assert!(whole(&j, &b));
        assert!(!whole(&j, &b[..b.len() - 40]), "cut short");
        let bad = |at: &str, v: Value| {
            let mut j = j.clone();
            *j.pointer_mut(at).unwrap() = v;
            assert!(!whole(&j, &b), "{at}");
        };
        bad("/meshes/0/primitives/0/attributes/POSITION", 99.into());
        let far = serde_json::json!({"bufferView": 0, "componentType": 5126, "type": "VEC3", "count": 99});
        bad("/accessors/0", far);
        bad("/bufferViews/0/byteLength", u64::MAX.into());
    }

    #[test]
    fn the_outermost_points_frame_a_model() {
        let d = tempfile::tempdir().unwrap();
        let f = d.path().join("m.glb");
        // a box's eight corners, and points inside it that must not be named
        let mut pts: Vec<[f32; 3]> = (0..8)
            .map(|i| {
                [
                    (i & 1) as f32,
                    (i >> 1 & 1) as f32 * 2.0,
                    (i >> 2) as f32 * 3.0,
                ]
            })
            .collect();
        pts.extend([[0.5, 1.0, 1.5], [0.2, 0.4, 2.0]]);
        let bin: Vec<u8> = pts.iter().flatten().flat_map(|x| x.to_le_bytes()).collect();
        let write = |j: Value| {
            let js = serde_json::to_vec(&j).unwrap();
            let mut b = b"glTF\x02\0\0\0\0\0\0\0".to_vec();
            b.extend((js.len() as u32).to_le_bytes());
            b.extend(b"JSON");
            b.extend(js);
            b.extend((bin.len() as u32).to_le_bytes());
            b.extend(b"BIN\0");
            b.extend(&bin);
            std::fs::write(&f, b).unwrap();
            outline(&f).unwrap()
        };
        let mut j = serde_json::json!({
            "nodes": [{"mesh": 0}],
            "meshes": [{"primitives": [{"attributes": {"POSITION": 0}}]}],
            "accessors": [{"bufferView": 0, "componentType": 5126, "count": pts.len()}],
            "bufferViews": [{"buffer": 0, "byteLength": bin.len()}]
        });
        let out = write(j.clone());
        assert_eq!(out.len(), 8, "{out:?}");
        assert!(out.iter().all(|p| pts[..8].contains(p)));
        // a node that moves its mesh: the file does not say plainly where it ends up
        j["nodes"][0]["scale"] = serde_json::json!([2, 2, 2]);
        assert!(write(j).is_empty());
    }

    #[test]
    fn not_a_glb() {
        assert!(parse(b"hello world, not a glb").is_err());
    }
}
