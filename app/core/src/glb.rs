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

pub fn parse(b: &[u8]) -> crate::Result<GlbSummary> {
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
    let j: Value = serde_json::from_slice(json).map_err(|e| format!("GLB JSON: {e}"))?;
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
    fn not_a_glb() {
        assert!(parse(b"hello world, not a glb").is_err());
    }
}
