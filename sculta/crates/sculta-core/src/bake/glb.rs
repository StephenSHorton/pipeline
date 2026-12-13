//! The bake's own GLB reader and writer.
//!
//! Sculta's normal importer welds, may turn the winding round and moves to Z-up, and its exporter
//! builds new normals and tangents. A bake is only right for the exact corners it was made on, so the
//! low cut is read here as raw bytes in the file's own Y-up frame and written back unchanged.

use super::mikktspace;
use super::png::Image;
use crate::import::{mat4_det3, mat4_identity, mat4_mul, node_local_matrix};
use serde_json::{json, Map, Value};
use std::collections::{BTreeMap, HashMap};

const NEAREST: u32 = 9728;
const CLAMP: u32 = 33071;

/// Node number, mesh number and world matrix.
type Instance = (usize, usize, [[f64; 4]; 4]);

pub(super) struct Glb {
    json: Value,
    bin: Vec<u8>,
}

/// One vertex attribute, its elements packed back to back.
struct Attribute {
    name: String,
    component: u32,
    kind: String,
    normalized: bool,
    stride: usize,
    data: Vec<u8>,
}

struct Primitive {
    attributes: Vec<Attribute>,
    vertices: usize,
    indices: Vec<u32>,
    index_component: u32,
    material: Option<usize>,
}

/// One corner of the low cut, as the file states it.
#[derive(Clone, Copy, Debug)]
pub(super) struct Corner {
    pub p: [f32; 3],
    pub n: [f32; 3],
    pub uv: [f32; 2],
    /// glTF tangent: `w * cross(n, xyz)` points up the image.
    pub t: [f32; 4],
}

/// The cut that ships: its bytes as read, plus the corners the bake works on.
pub(super) struct LowCut {
    node: Value,
    mesh: Value,
    material: Value,
    primitives: Vec<Primitive>,
    /// The cut's own base colour image, as stored.
    pub base_color_png: Option<Vec<u8>>,
    /// Corner list in file order, three per triangle, all primitives one after another.
    pub corners: Vec<Corner>,
    /// Corners whose tangent could not be built from their UVs and was given any direction across the normal.
    pub tangents_invented: usize,
    /// Vertices added because corners that share a vertex need different tangents.
    pub vertices_split: usize,
    pub warnings: Vec<String>,
}

/// Roughness and metallic as a material states them.
#[derive(Clone, Copy, Debug, Default, PartialEq)]
pub struct StatedPbr {
    pub roughness: Option<f64>,
    pub metallic: Option<f64>,
}

pub(super) struct DenseMaterial {
    pub base_color: [f64; 3],
    pub color_image: Option<usize>,
    pub mr_image: Option<usize>,
    pub stated: StatedPbr,
}

/// The dense mesh, welded by position, in the low cut's frame.
pub(super) struct Dense {
    pub positions: Vec<[f64; 3]>,
    pub tris: Vec<[u32; 3]>,
    /// Per corner, so a weld across a UV seam keeps both sides.
    pub uvs: Vec<[[f64; 2]; 3]>,
    /// Linear vertex colours per corner, when the file has any.
    pub colors: Option<Vec<[[f64; 3]; 3]>>,
    pub tri_material: Vec<u32>,
    pub materials: Vec<DenseMaterial>,
    pub images: Vec<Image>,
    pub vertices_read: usize,
    pub warnings: Vec<String>,
}

fn component_size(c: u32) -> Option<usize> {
    match c {
        5120 | 5121 => Some(1),
        5122 | 5123 => Some(2),
        5125 | 5126 => Some(4),
        _ => None,
    }
}

fn get<'a>(v: &'a Value, list: &str, i: usize) -> Result<&'a Value, String> {
    v[list].get(i).ok_or_else(|| format!("GLB has no {list}[{i}]"))
}

fn index(v: &Value) -> Option<usize> {
    v.as_u64().and_then(|x| usize::try_from(x).ok())
}

fn floats(data: &[u8]) -> Vec<f32> {
    data.chunks_exact(4).map(|b| f32::from_le_bytes([b[0], b[1], b[2], b[3]])).collect()
}

impl Glb {
    pub fn parse(bytes: &[u8]) -> Result<Self, String> {
        let u32_at = |o: usize| -> Result<usize, String> {
            let b = bytes.get(o..o + 4).ok_or("truncated GLB")?;
            Ok(u32::from_le_bytes([b[0], b[1], b[2], b[3]]) as usize)
        };
        if bytes.get(..4) != Some(b"glTF") || u32_at(4)? != 2 {
            return Err("not a glTF 2.0 binary (.glb) file".into());
        }
        let (mut pos, mut json, mut bin) = (12usize, None, Vec::new());
        while pos + 8 <= bytes.len() {
            let (len, tag) = (u32_at(pos)?, u32_at(pos + 4)?);
            let end = (pos + 8).checked_add(len).filter(|&e| e <= bytes.len()).ok_or("truncated GLB chunk")?;
            let chunk = &bytes[pos + 8..end];
            match tag {
                0x4E4F_534A if json.is_none() => {
                    json = Some(serde_json::from_slice(chunk).map_err(|e| format!("bad GLB JSON: {e}"))?);
                }
                0x004E_4942 if bin.is_empty() => bin = chunk.to_vec(),
                _ => {}
            }
            pos = end;
        }
        let json: Value = json.ok_or("GLB has no JSON chunk")?;
        for ext in json["extensionsRequired"].as_array().into_iter().flatten().filter_map(Value::as_str) {
            // Anything else changes where the geometry or the texture coordinates are.
            if !matches!(ext, "KHR_materials_unlit" | "KHR_materials_specular" | "KHR_materials_ior") {
                return Err(format!("the bake cannot read a GLB that requires {ext}"));
            }
        }
        Ok(Self { json, bin })
    }

    #[cfg(test)]
    pub fn json_for_tests(&self) -> Value {
        self.json.clone()
    }

    fn view(&self, i: usize) -> Result<&[u8], String> {
        let v = get(&self.json, "bufferViews", i)?;
        if index(&v["buffer"]) != Some(0) {
            return Err("the bake only reads data inside the GLB itself".into());
        }
        let off = index(&v["byteOffset"]).unwrap_or(0);
        let len = index(&v["byteLength"]).ok_or("bufferView has no byteLength")?;
        off.checked_add(len).and_then(|e| self.bin.get(off..e)).ok_or_else(|| "bufferView runs past the file".into())
    }

    fn accessor(&self, name: &str, i: usize) -> Result<(Attribute, usize), String> {
        let a = get(&self.json, "accessors", i)?;
        if a.get("sparse").is_some() {
            return Err(format!("{name} is a sparse accessor, which the bake does not read"));
        }
        let component = a["componentType"].as_u64().unwrap_or(0) as u32;
        let kind = a["type"].as_str().unwrap_or("").to_string();
        let width = match kind.as_str() {
            "SCALAR" => 1,
            "VEC2" => 2,
            "VEC3" => 3,
            "VEC4" => 4,
            other => return Err(format!("{name} has unsupported type {other}")),
        };
        let stride = width * component_size(component).ok_or_else(|| format!("{name} has a bad componentType"))?;
        let count = index(&a["count"]).ok_or_else(|| format!("{name} has no count"))?;
        let vi = index(&a["bufferView"]).ok_or_else(|| format!("{name} has no bufferView"))?;
        let view = self.view(vi)?;
        let step = index(&self.json["bufferViews"][vi]["byteStride"]).unwrap_or(stride);
        let start = index(&a["byteOffset"]).unwrap_or(0);
        let mut data = Vec::with_capacity(count.min(view.len()) * stride);
        for k in 0..count {
            let o = k.checked_mul(step).and_then(|x| x.checked_add(start)).ok_or("accessor overflow")?;
            let e = o.checked_add(stride).and_then(|e| view.get(o..e));
            data.extend_from_slice(e.ok_or_else(|| format!("{name} runs past its bufferView"))?);
        }
        let normalized = a["normalized"].as_bool().unwrap_or(false);
        Ok((Attribute { name: name.into(), component, kind, normalized, stride, data }, count))
    }

    fn primitive(&self, p: &Value) -> Result<Primitive, String> {
        if p["mode"].as_u64().unwrap_or(4) != 4 {
            return Err("the bake only reads plain triangle lists".into());
        }
        let map = p["attributes"].as_object().ok_or("primitive has no attributes")?;
        let mut attributes = Vec::new();
        let mut vertices = None;
        for (name, i) in map {
            let (a, n) = self.accessor(name, index(i).ok_or("bad attribute")?)?;
            if *vertices.get_or_insert(n) != n {
                return Err("vertex attributes have different counts".into());
            }
            attributes.push(a);
        }
        let vertices = vertices.ok_or("primitive has no attributes")?;
        let (indices, index_component) = match index(&p["indices"]) {
            Some(i) => {
                let (a, _) = self.accessor("indices", i)?;
                let list = match a.component {
                    5121 => a.data.iter().map(|&b| u32::from(b)).collect(),
                    5123 => a.data.chunks_exact(2).map(|b| u32::from(u16::from_le_bytes([b[0], b[1]]))).collect(),
                    5125 => a.data.chunks_exact(4).map(|b| u32::from_le_bytes([b[0], b[1], b[2], b[3]])).collect(),
                    _ => return Err("bad index type".into()),
                };
                (list, a.component)
            }
            None => ((0..vertices as u32).collect::<Vec<u32>>(), if vertices > 65535 { 5125 } else { 5123 }),
        };
        if indices.is_empty() || indices.len() % 3 != 0 || indices.iter().any(|&i| i as usize >= vertices) {
            return Err("primitive has a bad index list".into());
        }
        Ok(Primitive { attributes, vertices, indices, index_component, material: index(&p["material"]) })
    }

    /// Every mesh the default scene shows, with its world matrix.
    fn instances(&self) -> Result<Vec<Instance>, String> {
        let nodes = self.json["nodes"].as_array().ok_or("GLB has no nodes")?;
        let scene = index(&self.json["scene"]).unwrap_or(0);
        let mut stack: Vec<(usize, [[f64; 4]; 4], usize)> = self.json["scenes"][scene]["nodes"]
            .as_array()
            .ok_or("GLB has no scene")?
            .iter()
            .filter_map(index)
            .map(|n| (n, mat4_identity(), 0))
            .collect();
        stack.reverse();
        let mut out = Vec::new();
        while let Some((i, parent, depth)) = stack.pop() {
            let node = nodes.get(i).ok_or("scene names a missing node")?;
            if depth > 256 || out.len() > 65536 {
                return Err("node tree is too deep or loops".into());
            }
            let world = mat4_mul(&parent, &node_local_matrix(node));
            if let Some(m) = index(&node["mesh"]) {
                if node["extensions"].get("EXT_mesh_gpu_instancing").is_some() {
                    return Err("the bake does not read GPU-instanced nodes".into());
                }
                out.push((i, m, world));
            }
            stack.extend(node["children"].as_array().into_iter().flatten().rev().filter_map(index).map(|c| (c, world, depth + 1)));
        }
        Ok(out)
    }

    fn image(&self, texture: usize) -> Result<Image, String> {
        let src = index(&get(&self.json, "textures", texture)?["source"]).ok_or("texture has no PNG source")?;
        let vi = index(&get(&self.json, "images", src)?["bufferView"]).ok_or("image is not inside the GLB")?;
        super::png::decode(self.view(vi)?)
    }
}

fn f32_attribute<'a>(p: &'a Primitive, name: &str, kind: &str) -> Result<Option<&'a Attribute>, String> {
    let Some(a) = p.attributes.iter().find(|a| a.name == name) else { return Ok(None) };
    if a.component != 5126 || a.kind != kind {
        return Err(format!("{name} must be float {kind}"));
    }
    Ok(Some(a))
}

impl LowCut {
    pub fn read(bytes: &[u8]) -> Result<Self, String> {
        let glb = Glb::parse(bytes)?;
        let found = glb.instances()?;
        let [(node, mesh, world)] = found[..] else {
            return Err(format!("the low cut must be one mesh node; this file shows {}", found.len()));
        };
        if world.iter().flatten().zip(mat4_identity().iter().flatten()).any(|(a, b)| (a - b).abs() > 1e-9) {
            return Err("the low cut's node is moved, turned or scaled; apply the transform to its vertices first".into());
        }
        let node = get(&glb.json, "nodes", node)?;
        if node.get("skin").is_some() {
            return Err("the low cut is rigged; bake before rigging".into());
        }
        let mesh = get(&glb.json, "meshes", mesh)?;
        let (mut primitives, mut corners, mut warnings) = (Vec::new(), Vec::new(), Vec::new());
        for p in mesh["primitives"].as_array().ok_or("mesh has no primitives")? {
            if p.get("targets").is_some() {
                return Err("the low cut has morph targets, which the bake would lose".into());
            }
            let mut p = glb.primitive(p)?;
            let floats_of = |name: &str, kind: &str| -> Result<Vec<f32>, String> {
                let a = f32_attribute(&p, name, kind)?;
                let a = a.ok_or_else(|| format!("the low cut has no {name}; the bake uses the cut's own and never makes one"))?;
                let v = floats(&a.data);
                if v.iter().any(|x| !x.is_finite()) {
                    return Err(format!("the low cut's {name} has a value that is not a number"));
                }
                Ok(v)
            };
            let pos = floats_of("POSITION", "VEC3")?;
            let nrm = floats_of("NORMAL", "VEC3")?;
            let uv = floats_of("TEXCOORD_0", "VEC2")?;
            if uv.iter().any(|&c| !(-1e-4..=1.0001).contains(&c)) {
                return Err("the low cut has UVs outside the 0..1 square".into());
            }
            for &i in &p.indices {
                let i = i as usize;
                let n = [nrm[i * 3], nrm[i * 3 + 1], nrm[i * 3 + 2]];
                if n.iter().map(|c| c * c).sum::<f32>() < 1e-12 {
                    return Err("the low cut has a zero-length normal".into());
                }
                corners.push(Corner {
                    p: [pos[i * 3], pos[i * 3 + 1], pos[i * 3 + 2]],
                    n,
                    uv: [uv[i * 2], uv[i * 2 + 1]],
                    t: [0.0; 4],
                });
            }
            let before = p.attributes.len();
            p.attributes.retain(|a| !a.name.starts_with("COLOR_"));
            if p.attributes.len() != before {
                warnings.push("dropped the cut's vertex colours: they would multiply the baked base colour".into());
            }
            p.attributes.retain(|a| a.name != "TANGENT");
            primitives.push(p);
        }
        let material = primitives.first().and_then(|p| p.material).map_or(Value::Null, |m| glb.json["materials"][m].clone());
        let base_color_png = index(&material["pbrMetallicRoughness"]["baseColorTexture"]["index"])
            .and_then(|t| index(&glb.json["textures"][t]["source"]))
            .and_then(|i| index(&glb.json["images"][i]["bufferView"]))
            .and_then(|v| glb.view(v).ok())
            .filter(|b| b.starts_with(b"\x89PNG"))
            .map(<[u8]>::to_vec);
        let mut low = Self {
            base_color_png,
            node: node.clone(),
            mesh: mesh.clone(),
            material,
            primitives,
            corners,
            tangents_invented: 0,
            vertices_split: 0,
            warnings,
        };
        low.make_tangents()?;
        low.store_tangents();
        Ok(low)
    }

    pub fn stated_pbr(&self) -> StatedPbr {
        stated_pbr(&self.material)
    }

    fn make_tangents(&mut self) -> Result<(), String> {
        let p: Vec<_> = self.corners.iter().map(|c| c.p).collect();
        let n: Vec<_> = self.corners.iter().map(|c| c.n).collect();
        let t: Vec<_> = self.corners.iter().map(|c| c.uv).collect();
        let tangents = mikktspace::corner_tangents(&p, &n, &t).ok_or("the low cut has no triangles")?;
        for (c, t) in self.corners.iter_mut().zip(tangents) {
            // The library's sign follows +v, which in glTF runs down the image. Green is up.
            c.t = [t[0], t[1], t[2], -t[3]];
            let n = c.n.map(f64::from);
            let l = n.iter().map(|x| x * x).sum::<f64>().sqrt();
            let along = (0..3).map(|k| n[k] * f64::from(t[k])).sum::<f64>() / l;
            let len2 = (0..3).map(|k| f64::from(t[k]).powi(2)).sum::<f64>();
            if (len2 - 1.0).abs() > 1e-3 || along.abs() > 0.999 {
                let axis = if n[0].abs() < 0.9 * l { [1.0, 0.0, 0.0] } else { [0.0, 1.0, 0.0] };
                let d = (0..3).map(|k| n[k] * axis[k]).sum::<f64>() / (l * l);
                let v = [axis[0] - n[0] * d, axis[1] - n[1] * d, axis[2] - n[2] * d];
                let s = v.iter().map(|x| x * x).sum::<f64>().sqrt();
                c.t = [(v[0] / s) as f32, (v[1] / s) as f32, (v[2] / s) as f32, 1.0];
                self.tangents_invented += 1;
            }
        }
        Ok(())
    }

    /// Give every vertex its corners' tangent. A vertex whose corners disagree is repeated, bytes and
    /// all, so triangle order and every corner's position, normal and UV stay as they were.
    fn store_tangents(&mut self) {
        let mut first_corner = 0;
        for p in &mut self.primitives {
            let mut own: Vec<Option<[u32; 4]>> = vec![None; p.vertices];
            let mut extra: HashMap<(u32, [u32; 4]), u32> = HashMap::new();
            let mut tangents = vec![[0.0f32, 0.0, 0.0, 1.0]; p.vertices];
            for (k, slot) in p.indices.iter_mut().enumerate() {
                let t = self.corners[first_corner + k].t;
                let (bits, v) = (t.map(f32::to_bits), *slot as usize);
                match own[v] {
                    None => {
                        own[v] = Some(bits);
                        tangents[v] = t;
                    }
                    Some(b) if b == bits => {}
                    Some(_) => {
                        *slot = *extra.entry((*slot, bits)).or_insert_with(|| {
                            for a in &mut p.attributes {
                                let copy = a.data[v * a.stride..(v + 1) * a.stride].to_vec();
                                a.data.extend(copy);
                            }
                            tangents.push(t);
                            (tangents.len() - 1) as u32
                        });
                    }
                }
            }
            // A vertex no triangle uses still needs a valid tangent.
            for (v, o) in own.iter().enumerate() {
                if o.is_none() {
                    tangents[v] = [1.0, 0.0, 0.0, 1.0];
                }
            }
            first_corner += p.indices.len();
            self.vertices_split += extra.len();
            p.vertices = tangents.len();
            let limit = if p.index_component == 5121 { 255 } else { 65535 };
            if p.index_component != 5125 && p.vertices > limit {
                p.index_component = 5125;
            }
            p.attributes.push(Attribute {
                name: "TANGENT".into(),
                component: 5126,
                kind: "VEC4".into(),
                normalized: false,
                stride: 16,
                data: tangents.iter().flatten().flat_map(|x| x.to_le_bytes()).collect(),
            });
        }
    }

    /// Write the cut with its maps. `pbr` is `[roughness, metallic]`.
    pub fn write(&self, maps: &OutputMaps<'_>, pbr: [f64; 2], note: &Value) -> Result<Vec<u8>, String> {
        let mut bin: Vec<u8> = Vec::new();
        let (mut views, mut accessors, mut prims) = (Vec::new(), Vec::new(), Vec::new());
        let mut push = |data: &[u8], target: Option<u32>| {
            while bin.len() % 4 != 0 {
                bin.push(0);
            }
            let mut v = json!({"buffer": 0, "byteOffset": bin.len(), "byteLength": data.len()});
            if let Some(t) = target {
                v["target"] = json!(t);
            }
            bin.extend_from_slice(data);
            views.push(v);
            views.len() - 1
        };
        for p in &self.primitives {
            let mut attrs = Map::new();
            for a in &p.attributes {
                // glTF wants every vertex element on a 4-byte boundary.
                let step = a.stride.div_ceil(4) * 4;
                let view = if step == a.stride {
                    push(&a.data, Some(34962))
                } else {
                    let mut padded = Vec::with_capacity(p.vertices * step);
                    for e in a.data.chunks_exact(a.stride) {
                        padded.extend_from_slice(e);
                        padded.resize(padded.len() + step - a.stride, 0);
                    }
                    push(&padded, Some(34962))
                };
                let mut acc = json!({"bufferView": view, "componentType": a.component, "count": p.vertices, "type": a.kind});
                if a.normalized {
                    acc["normalized"] = json!(true);
                }
                if a.name == "POSITION" {
                    let (mut lo, mut hi) = ([f32::INFINITY; 3], [f32::NEG_INFINITY; 3]);
                    for v in floats(&a.data).chunks_exact(3) {
                        for k in 0..3 {
                            lo[k] = lo[k].min(v[k]);
                            hi[k] = hi[k].max(v[k]);
                        }
                    }
                    acc["min"] = json!(lo.map(f64::from));
                    acc["max"] = json!(hi.map(f64::from));
                }
                accessors.push(acc);
                attrs.insert(a.name.clone(), json!(accessors.len() - 1));
            }
            let data: Vec<u8> = match p.index_component {
                5121 => p.indices.iter().map(|&i| i as u8).collect(),
                5123 => p.indices.iter().flat_map(|&i| (i as u16).to_le_bytes()).collect(),
                _ => p.indices.iter().flat_map(|&i| i.to_le_bytes()).collect(),
            };
            let view = push(&data, Some(34963));
            accessors.push(json!({"bufferView": view, "componentType": p.index_component, "count": p.indices.len(), "type": "SCALAR"}));
            prims.push(json!({"attributes": attrs, "indices": accessors.len() - 1, "material": 0}));
        }
        let (mut images, mut textures) = (Vec::new(), Vec::new());
        let mut texture = |name: &str, png: &[u8]| {
            images.push(json!({"name": name, "mimeType": "image/png", "bufferView": push(png, None)}));
            textures.push(json!({"sampler": 0, "source": images.len() - 1}));
            json!({"index": textures.len() - 1})
        };
        let mut mr = json!({"metallicFactor": pbr[1], "roughnessFactor": pbr[0]});
        if let Some(png) = maps.base_color {
            mr["baseColorTexture"] = texture("base_color", png);
        }
        let mut material = json!({
            "name": self.material["name"].as_str().unwrap_or("baked"),
            "normalTexture": texture("normal", maps.normal),
            "occlusionTexture": texture("occlusion", maps.ao),
        });
        if let Some(png) = maps.metallic_roughness {
            mr["metallicRoughnessTexture"] = texture("metallic_roughness", png);
        }
        material["pbrMetallicRoughness"] = mr;
        if self.material["doubleSided"].as_bool() == Some(true) {
            material["doubleSided"] = json!(true);
        }
        let keep = |from: &Value| -> Map<String, Value> {
            let names = ["name", "extras"];
            names.iter().filter_map(|&k| Some((k.to_string(), from.get(k)?.clone()))).collect()
        };
        let (mut node, mut mesh) = (keep(&self.node), keep(&self.mesh));
        node.insert("mesh".into(), json!(0));
        mesh.insert("primitives".into(), json!(prims));
        while bin.len() % 4 != 0 {
            bin.push(0);
        }
        let doc = json!({
            "asset": {"version": "2.0", "generator": concat!("sculta bake ", env!("CARGO_PKG_VERSION")), "extras": {"sculta_bake": note}},
            "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [node], "meshes": [mesh],
            "materials": [material], "textures": textures, "images": images,
            "samplers": [{"magFilter": NEAREST, "minFilter": NEAREST, "wrapS": CLAMP, "wrapT": CLAMP}],
            "accessors": accessors, "bufferViews": views, "buffers": [{"byteLength": bin.len()}],
        });
        let mut text = serde_json::to_vec(&doc).map_err(|e| e.to_string())?;
        text.resize(text.len().div_ceil(4) * 4, b' ');
        let total = u32::try_from(28 + text.len() + bin.len()).map_err(|_| "GLB over 4 GB")?;
        let mut out = Vec::with_capacity(total as usize);
        out.extend_from_slice(b"glTF");
        for (word, data) in [(0x4E4F_534Au32, &text), (0x004E_4942, &bin)] {
            if out.len() == 4 {
                out.extend_from_slice(&2u32.to_le_bytes());
                out.extend_from_slice(&total.to_le_bytes());
            }
            out.extend_from_slice(&(data.len() as u32).to_le_bytes());
            out.extend_from_slice(&word.to_le_bytes());
            out.extend_from_slice(data);
        }
        Ok(out)
    }
}

/// Encoded PNGs for the output material.
pub(super) struct OutputMaps<'a> {
    pub base_color: Option<&'a [u8]>,
    pub normal: &'a [u8],
    pub ao: &'a [u8],
    pub metallic_roughness: Option<&'a [u8]>,
}

fn stated_pbr(material: &Value) -> StatedPbr {
    let m = &material["pbrMetallicRoughness"];
    StatedPbr { roughness: m["roughnessFactor"].as_f64(), metallic: m["metallicFactor"].as_f64() }
}

impl Dense {
    pub fn read(bytes: &[u8]) -> Result<Self, String> {
        let glb = Glb::parse(bytes)?;
        let mut d = Self {
            positions: Vec::new(),
            tris: Vec::new(),
            uvs: Vec::new(),
            colors: None,
            tri_material: Vec::new(),
            materials: Vec::new(),
            images: Vec::new(),
            vertices_read: 0,
            warnings: Vec::new(),
        };
        let mut welded: HashMap<[u64; 3], u32> = HashMap::new();
        let mut materials: BTreeMap<Option<usize>, u32> = BTreeMap::new();
        let mut images: HashMap<usize, usize> = HashMap::new();
        for (_, mesh, world) in glb.instances()? {
            let flip = mat4_det3(&world) < 0.0;
            for p in get(&glb.json, "meshes", mesh)?["primitives"].as_array().ok_or("mesh has no primitives")? {
                let p = glb.primitive(p)?;
                let pos = f32_attribute(&p, "POSITION", "VEC3")?.ok_or("the dense mesh has no POSITION")?;
                let ids: Vec<u32> = floats(&pos.data)
                    .chunks_exact(3)
                    .map(|v| {
                        let v = [v[0], v[1], v[2]].map(f64::from);
                        let q = [0, 1, 2].map(|r| {
                            // `+ 0.0` turns -0.0 into 0.0 so the two weld.
                            world[r][0] * v[0] + world[r][1] * v[1] + world[r][2] * v[2] + world[r][3] + 0.0
                        });
                        *welded.entry(q.map(f64::to_bits)).or_insert_with(|| {
                            d.positions.push(q);
                            (d.positions.len() - 1) as u32
                        })
                    })
                    .collect();
                d.vertices_read += p.vertices;
                let uv = f32_attribute(&p, "TEXCOORD_0", "VEC2")?.map(|a| floats(&a.data));
                let colors = match p.attributes.iter().find(|a| a.name == "COLOR_0") {
                    Some(a) => Some(linear_colors(a)?),
                    None => None,
                };
                if colors.is_some() && d.colors.is_none() {
                    d.colors = Some(vec![[[1.0; 3]; 3]; d.tris.len()]);
                }
                let mat = match materials.get(&p.material) {
                    Some(&m) => m,
                    None => {
                        let json = p.material.map_or(Value::Null, |m| glb.json["materials"][m].clone());
                        let m = d.read_material(&glb, &json, &mut images)?;
                        d.materials.push(m);
                        materials.insert(p.material, (d.materials.len() - 1) as u32);
                        (d.materials.len() - 1) as u32
                    }
                };
                if uv.is_none() && d.materials[mat as usize].color_image.is_some() {
                    return Err("the dense mesh has a texture but no TEXCOORD_0".into());
                }
                for t in p.indices.chunks_exact(3) {
                    let t = if flip { [t[0], t[2], t[1]] } else { [t[0], t[1], t[2]] };
                    let w = t.map(|i| ids[i as usize]);
                    if w[0] == w[1] || w[1] == w[2] || w[0] == w[2] {
                        continue;
                    }
                    d.tris.push(w);
                    d.tri_material.push(mat);
                    d.uvs.push(t.map(|i| {
                        uv.as_ref().map_or([0.0; 2], |u| [u[i as usize * 2], u[i as usize * 2 + 1]].map(f64::from))
                    }));
                    if let Some(all) = &mut d.colors {
                        all.push(t.map(|i| colors.as_ref().map_or([1.0; 3], |c| c[i as usize])));
                    }
                }
            }
        }
        if d.tris.is_empty() {
            return Err("the dense mesh has no triangles".into());
        }
        if d.positions.iter().flatten().any(|x| !x.is_finite()) {
            return Err("the dense mesh has a position that is not a number".into());
        }
        Ok(d)
    }

    fn read_material(&mut self, glb: &Glb, m: &Value, seen: &mut HashMap<usize, usize>) -> Result<DenseMaterial, String> {
        let pbr = &m["pbrMetallicRoughness"];
        let factor = |k: usize| pbr["baseColorFactor"][k].as_f64().unwrap_or(1.0);
        let mut load = |slot: &str| -> Result<Option<usize>, String> {
            let Some(t) = index(&pbr[slot]["index"]) else { return Ok(None) };
            if pbr[slot]["texCoord"].as_u64().unwrap_or(0) != 0 || pbr[slot]["extensions"].get("KHR_texture_transform").is_some() {
                return Err(format!("the dense mesh's {slot} uses a second UV set or a texture transform"));
            }
            if let Some(&i) = seen.get(&t) {
                return Ok(Some(i));
            }
            self.images.push(glb.image(t).map_err(|e| format!("the dense mesh's {slot}: {e}"))?);
            seen.insert(t, self.images.len() - 1);
            Ok(Some(self.images.len() - 1))
        };
        let (color_image, mr_image) = (load("baseColorTexture")?, load("metallicRoughnessTexture")?);
        for slot in ["normalTexture", "emissiveTexture", "occlusionTexture"] {
            if m.get(slot).is_some() {
                self.warnings.push(format!("the dense mesh's {slot} was not transferred"));
            }
        }
        Ok(DenseMaterial { base_color: [factor(0), factor(1), factor(2)], color_image, mr_image, stated: stated_pbr(m) })
    }
}

fn linear_colors(a: &Attribute) -> Result<Vec<[f64; 3]>, String> {
    let v: Vec<f64> = match a.component {
        5126 => floats(&a.data).into_iter().map(f64::from).collect(),
        5121 => a.data.iter().map(|&b| f64::from(b) / 255.0).collect(),
        5123 => a.data.chunks_exact(2).map(|b| f64::from(u16::from_le_bytes([b[0], b[1]])) / 65535.0).collect(),
        _ => return Err("COLOR_0 has a bad componentType".into()),
    };
    let width = if a.kind == "VEC4" { 4 } else { 3 };
    Ok(v.chunks_exact(width).map(|c| [c[0], c[1], c[2]]).collect())
}
