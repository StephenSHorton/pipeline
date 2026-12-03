//! Tests for what Pipeline's fork changes in Forma (see README.md). Fixtures are built here, in
//! memory or in a temp folder: the repo ignores `*.glb`, so none can be committed.

use forma::lang::{eval_script, Dialect};
use forma::{MeshInvariants, Scene};
use serde_json::{json, Value};
use std::collections::{BTreeMap, BTreeSet};
use std::path::PathBuf;

// ---------------------------------------------------------------- GLB helpers

fn pad4(v: &mut Vec<u8>, fill: u8) {
    while v.len() % 4 != 0 {
        v.push(fill);
    }
}

fn glb(json: &Value, bin: &[u8]) -> Vec<u8> {
    let mut j = json.to_string().into_bytes();
    pad4(&mut j, b' ');
    let mut b = bin.to_vec();
    pad4(&mut b, 0);
    let total = 12 + 8 + j.len() + 8 + b.len();
    let mut out = Vec::with_capacity(total);
    out.extend_from_slice(&0x4654_6C67u32.to_le_bytes());
    out.extend_from_slice(&2u32.to_le_bytes());
    out.extend_from_slice(&(total as u32).to_le_bytes());
    out.extend_from_slice(&(j.len() as u32).to_le_bytes());
    out.extend_from_slice(&0x4E4F_534Au32.to_le_bytes());
    out.extend_from_slice(&j);
    out.extend_from_slice(&(b.len() as u32).to_le_bytes());
    out.extend_from_slice(&0x004E_4942u32.to_le_bytes());
    out.extend_from_slice(&b);
    out
}

fn parse_glb(bytes: &[u8]) -> (Value, Vec<u8>) {
    let jlen = u32::from_le_bytes(bytes[12..16].try_into().unwrap()) as usize;
    let json: Value = serde_json::from_slice(&bytes[20..20 + jlen]).unwrap();
    let boff = 20 + jlen;
    let blen = u32::from_le_bytes(bytes[boff..boff + 4].try_into().unwrap()) as usize;
    (json, bytes[boff + 8..boff + 8 + blen].to_vec())
}

fn view<'a>(json: &Value, bin: &'a [u8], bv: usize) -> &'a [u8] {
    let v = &json["bufferViews"][bv];
    let off = v["byteOffset"].as_u64().unwrap_or(0) as usize;
    let len = v["byteLength"].as_u64().unwrap() as usize;
    &bin[off..off + len]
}

fn floats(json: &Value, bin: &[u8], acc: usize, width: usize) -> Vec<Vec<f32>> {
    let a = &json["accessors"][acc];
    let raw = view(json, bin, a["bufferView"].as_u64().unwrap() as usize);
    let count = a["count"].as_u64().unwrap() as usize;
    (0..count)
        .map(|i| (0..width).map(|k| f32::from_le_bytes(raw[(i * width + k) * 4..(i * width + k) * 4 + 4].try_into().unwrap())).collect())
        .collect()
}

fn indices(json: &Value, bin: &[u8], acc: usize) -> Vec<usize> {
    let a = &json["accessors"][acc];
    let raw = view(json, bin, a["bufferView"].as_u64().unwrap() as usize);
    let count = a["count"].as_u64().unwrap() as usize;
    match a["componentType"].as_u64().unwrap() {
        5125 => (0..count).map(|i| u32::from_le_bytes(raw[i * 4..i * 4 + 4].try_into().unwrap()) as usize).collect(),
        5123 => (0..count).map(|i| u16::from_le_bytes(raw[i * 2..i * 2 + 2].try_into().unwrap()) as usize).collect(),
        t => panic!("index type {t}"),
    }
}

/// Every (position, uv) corner of every triangle in a GLB, rounded, as a set.
fn corner_set(bytes: &[u8]) -> BTreeSet<[i64; 5]> {
    let (j, bin) = parse_glb(bytes);
    let mut out = BTreeSet::new();
    for m in j["meshes"].as_array().unwrap() {
        for p in m["primitives"].as_array().unwrap() {
            let pos = floats(&j, &bin, p["attributes"]["POSITION"].as_u64().unwrap() as usize, 3);
            let uv = floats(&j, &bin, p["attributes"]["TEXCOORD_0"].as_u64().unwrap() as usize, 2);
            for i in indices(&j, &bin, p["indices"].as_u64().unwrap() as usize) {
                let r = |x: f32| (x as f64 * 1e4).round() as i64;
                out.insert([r(pos[i][0]), r(pos[i][1]), r(pos[i][2]), r(uv[i][0]), r(uv[i][1])]);
            }
        }
    }
    out
}

fn image_bytes(bytes: &[u8]) -> Vec<Vec<u8>> {
    let (j, bin) = parse_glb(bytes);
    j["images"]
        .as_array()
        .map(|imgs| imgs.iter().map(|im| view(&j, &bin, im["bufferView"].as_u64().unwrap() as usize).to_vec()).collect())
        .unwrap_or_default()
}

fn total_tris(bytes: &[u8]) -> usize {
    let (j, _) = parse_glb(bytes);
    j["meshes"]
        .as_array()
        .unwrap()
        .iter()
        .flat_map(|m| m["primitives"].as_array().unwrap().iter())
        .map(|p| j["accessors"][p["indices"].as_u64().unwrap() as usize]["count"].as_u64().unwrap() as usize / 3)
        .sum()
}

fn tmp_dir(name: &str) -> PathBuf {
    let d = std::env::temp_dir().join(format!("forma-fork-{}-{name}", std::process::id()));
    let _ = std::fs::remove_dir_all(&d);
    std::fs::create_dir_all(&d).unwrap();
    d
}

/// A take shaped like a Hunyuan paint take (trimesh/HunyuanPaintMLX GLB: POSITION + TEXCOORD_0,
/// no normals, one material with a base-colour and a metallic-roughness picture, a sampler,
/// doubleSided), Y-up: a wavy sheet `w` wide and 2 m tall along +Y, `n x n` quads.
/// Returns the GLB and its two picture payloads.
fn hunyuan_like_take(n: usize) -> (Vec<u8>, Vec<u8>, Vec<u8>) {
    let mut pos: Vec<[f32; 3]> = Vec::new();
    let mut uv: Vec<[f32; 2]> = Vec::new();
    for j in 0..=n {
        for i in 0..=n {
            let (u, v) = (i as f32 / n as f32, j as f32 / n as f32);
            pos.push([u - 0.5, 2.0 * v, 0.05 * (6.0 * u).sin()]);
            uv.push([u, 1.0 - v]);
        }
    }
    let mut idx: Vec<u32> = Vec::new();
    let w = (n + 1) as u32;
    for j in 0..n as u32 {
        for i in 0..n as u32 {
            let a = j * w + i;
            idx.extend_from_slice(&[a, a + 1, a + w + 1, a, a + w + 1, a + w]);
        }
    }
    // Picture payloads: a PNG signature then a recognisable body. They must come back byte for byte.
    let mut png_a = vec![0x89, b'P', b'N', b'G', 0x0D, 0x0A, 0x1A, 0x0A];
    png_a.extend((0..5003u32).map(|k| (k * 7 % 251) as u8));
    let mut png_b = vec![0x89, b'P', b'N', b'G', 0x0D, 0x0A, 0x1A, 0x0A];
    png_b.extend((0..1201u32).map(|k| (k * 13 % 241) as u8));

    let mut bin = Vec::new();
    let mut views = Vec::new();
    let mut push = |bin: &mut Vec<u8>, bytes: &[u8]| {
        pad4(bin, 0);
        let off = bin.len();
        bin.extend_from_slice(bytes);
        views.push(json!({"buffer": 0, "byteOffset": off, "byteLength": bytes.len()}));
        views.len() - 1
    };
    let ib: Vec<u8> = idx.iter().flat_map(|x| x.to_le_bytes()).collect();
    let pb: Vec<u8> = pos.iter().flat_map(|p| p.iter().flat_map(|c| c.to_le_bytes())).collect();
    let ub: Vec<u8> = uv.iter().flat_map(|p| p.iter().flat_map(|c| c.to_le_bytes())).collect();
    let v_idx = push(&mut bin, &ib);
    let v_pos = push(&mut bin, &pb);
    let v_uv = push(&mut bin, &ub);
    let v_a = push(&mut bin, &png_a);
    let v_b = push(&mut bin, &png_b);
    let (mn, mx) = pos.iter().fold(([f32::MAX; 3], [f32::MIN; 3]), |(mut mn, mut mx), p| {
        for k in 0..3 {
            mn[k] = mn[k].min(p[k]);
            mx[k] = mx[k].max(p[k]);
        }
        (mn, mx)
    });
    let j = json!({
        "asset": {"version": "2.0", "generator": "HunyuanPaintMLX.GLB"},
        "scene": 0, "scenes": [{"nodes": [0]}], "nodes": [{"mesh": 0}],
        "meshes": [{"primitives": [{"attributes": {"POSITION": 1, "TEXCOORD_0": 2}, "indices": 0, "material": 0}]}],
        "materials": [{"doubleSided": true, "pbrMetallicRoughness": {
            "baseColorTexture": {"index": 0, "texCoord": 0}, "metallicRoughnessTexture": {"index": 1},
            "metallicFactor": 1, "roughnessFactor": 1}}],
        "textures": [{"sampler": 0, "source": 0}, {"source": 1}],
        "samplers": [{"magFilter": 9729, "minFilter": 9987, "wrapS": 10497, "wrapT": 10497}],
        "images": [{"bufferView": v_a, "mimeType": "image/png"}, {"bufferView": v_b, "mimeType": "image/png"}],
        "accessors": [
            {"bufferView": v_idx, "componentType": 5125, "count": idx.len(), "type": "SCALAR"},
            {"bufferView": v_pos, "componentType": 5126, "count": pos.len(), "type": "VEC3", "min": mn, "max": mx},
            {"bufferView": v_uv, "componentType": 5126, "count": uv.len(), "type": "VEC2"}
        ],
        "bufferViews": views,
        "buffers": [{"byteLength": (bin.len() + 3) / 4 * 4}]
    });
    (glb(&j, &bin), png_a, png_b)
}

fn run(scene: &mut Scene, src: &str) -> forma::Observation {
    eval_script(scene, Dialect::Pipe, src).unwrap_or_else(|e| panic!("script failed: {e}\n{src}"))
}

fn strict_scene() -> Scene {
    let mut s = Scene::new();
    s.strict_manifold = true; // the CLI's default
    s
}

// ---------------------------------------------------------------- done-when 2: load()

#[test]
fn load_keeps_uvs_and_textures_takes_over_200k_faces_and_reads_y_up() {
    let dir = tmp_dir("load");
    let n = 330; // 330 * 330 * 2 = 217,800 triangles: over upstream's 200k cap
    let (take, png_a, png_b) = hunyuan_like_take(n);
    assert!(take.len() > 4 << 20);
    let path = dir.join("textured.glb");
    std::fs::write(&path, &take).unwrap();

    let mut s = strict_scene();
    let obs = run(&mut s, &format!("radio = load(\"{}\")", path.display()));
    let m = s.get_part("radio").unwrap();
    assert_eq!(m.faces.len(), n * n * 2, "every face of a >200k-face take is loaded");
    assert!(obs.ok, "an open AI mesh is taken as it is in strict mode: {}", obs.text);
    assert!(m.loaded_as_is);

    // Y-up: the sheet is 2 m tall along glTF +Y, which is Forma's +Z.
    let bb = m.aabb();
    assert!((bb.size().z - 2.0).abs() < 1e-5 && bb.min.z.abs() < 1e-5, "Y-up read as Z-up: {bb:?}");
    assert!(bb.size().y < 0.11, "glTF Z (the 0.05 wave) is Forma's -Y: {bb:?}");

    // UVs on every corner; the material and both pictures, sampler and doubleSided kept.
    assert!(m.faces.iter().all(|f| f.uvs.len() == f.verts.len()));
    assert_eq!(m.materials.len(), 1);
    let mat = &m.materials[0];
    assert_eq!(mat.color, [1.0, 1.0, 1.0, 1.0], "glTF default factor, so the texture is not tinted");
    assert_eq!(**mat.base_color_texture.as_ref().unwrap().image.bytes, png_a);
    assert_eq!(**mat.metallic_roughness_texture.as_ref().unwrap().image.bytes, png_b);
    assert_eq!(mat.base_color_texture.as_ref().unwrap().sampler.as_ref().unwrap()["minFilter"], 9987);
    assert!(mat.double_sided);

    // Out again (glTF Y-up): same corners (position + UV pairs) and byte-identical pictures.
    let out = s.export_scene_glb_bytes(true).unwrap();
    assert_eq!(corner_set(&out), corner_set(&take), "every exported corner is a source corner and back");
    assert_eq!(image_bytes(&out), vec![png_a.clone(), png_b.clone()]);
    let (j, _) = parse_glb(&out);
    assert_eq!(j["materials"][0]["doubleSided"], true);
    assert_eq!(j["samplers"][0]["minFilter"], 9987);
    assert_eq!(total_tris(&out), n * n * 2);

    // The single-mesh writer (`--out` without --scene) carries them too.
    let single = forma::export::write_glb_bytes(m, true).unwrap();
    assert_eq!(corner_set(&single), corner_set(&take));
    assert_eq!(image_bytes(&single), vec![png_a, png_b]);

    // A moved take keeps its UVs and pictures (transforms keep the flag and the corners).
    let mut s2 = strict_scene();
    run(&mut s2, &format!("radio = load(\"{}\") | move(1, 0, 0) | rot(0, 0, 90)", path.display()));
    let moved = s2.get_part("radio").unwrap();
    assert!(moved.faces.iter().all(|f| f.uvs.len() == 3));
    assert!(moved.materials[0].base_color_texture.is_some());
}

#[test]
fn load_real_hunyuan_takes_named_in_env() {
    // For proof on real takes (outside the repo): FORMA_REAL_TAKES=a.glb:b.glb cargo test ...
    let Ok(list) = std::env::var("FORMA_REAL_TAKES") else { return };
    for p in list.split(':').filter(|p| !p.is_empty()) {
        let src = std::fs::read(p).unwrap();
        let mut s = strict_scene();
        let obs = run(&mut s, &format!("take = load(\"{p}\")"));
        let m = s.get_part("take").unwrap();
        let out = s.export_scene_glb_bytes(true).unwrap();
        let (sj, _) = parse_glb(&src);
        let has_uv = sj["meshes"][0]["primitives"][0]["attributes"].get("TEXCOORD_0").is_some();
        if has_uv {
            assert_eq!(corner_set(&out), corner_set(&src), "{p}: corners");
        }
        assert_eq!(image_bytes(&out), image_bytes(&src), "{p}: pictures");
        let bb_src = (sj["accessors"][sj["meshes"][0]["primitives"][0]["attributes"]["POSITION"].as_u64().unwrap() as usize]["min"].clone(),);
        let (oj, _) = parse_glb(&out);
        let pacc = &oj["accessors"][oj["meshes"][0]["primitives"][0]["attributes"]["POSITION"].as_u64().unwrap() as usize];
        for k in 0..3 {
            let a = bb_src.0[k].as_f64().unwrap();
            let b = pacc["min"][k].as_f64().unwrap();
            assert!((a - b).abs() < 1e-4, "{p}: bounds min[{k}] {a} vs {b}");
        }
        println!(
            "{p}: {} faces loaded, uv={has_uv}, {} pictures byte-identical, strict ok={}, bounds kept",
            m.faces.len(),
            image_bytes(&out).len(),
            obs.ok
        );
    }
}

#[test]
fn load_obj_reads_y_up_uvs_and_mtl_texture() {
    let dir = tmp_dir("obj");
    let pic: Vec<u8> = [vec![0xFF, 0xD8, 0xFF, 0xE0], (0..300u32).map(|k| k as u8).collect()].concat();
    std::fs::write(dir.join("albedo.jpg"), &pic).unwrap();
    std::fs::write(dir.join("take.mtl"), "newmtl skin\nKd 1 1 1\nmap_Kd albedo.jpg\n").unwrap();
    // A quad standing 3 m tall along OBJ +Y.
    std::fs::write(
        dir.join("take.obj"),
        "mtllib take.mtl\nv 0 0 0\nv 1 0 0\nv 1 3 0\nv 0 3 0\nvt 0 0\nvt 1 0\nvt 1 1\nvt 0 1\nusemtl skin\nf 1/1 2/2 3/3 4/4\n",
    )
    .unwrap();
    let mut s = strict_scene();
    run(&mut s, &format!("q = load(\"{}\")", dir.join("take.obj").display()));
    let m = s.get_part("q").unwrap();
    assert!((m.aabb().size().z - 3.0).abs() < 1e-9, "OBJ +Y is Forma +Z");
    assert_eq!(m.faces[0].uvs.len(), 4);
    // OBJ v runs up the picture, glTF's down: vt (0,1) is glTF (0,0).
    let corner_top_left = m.faces[0].verts.iter().position(|&v| (m.verts[v].z - 3.0).abs() < 1e-9 && m.verts[v].x.abs() < 1e-9).unwrap();
    assert_eq!(m.faces[0].uvs[corner_top_left], [0.0, 0.0]);
    assert_eq!(**m.materials[0].base_color_texture.as_ref().unwrap().image.bytes, pic);
    assert_eq!(m.materials[0].base_color_texture.as_ref().unwrap().image.mime, "image/jpeg");

    // An OBJ Forma wrote itself is Z-up and is read back as it is.
    let written = forma::export::write_obj_bytes(m).unwrap();
    let back = forma::import::read_obj_bytes(&written).unwrap();
    assert!((back.aabb().size().z - 3.0).abs() < 1e-5);
}

#[test]
fn relative_load_is_read_beside_the_script() {
    let dir = tmp_dir("rel");
    let (take, _, _) = hunyuan_like_take(4);
    std::fs::create_dir_all(dir.join("forma")).unwrap();
    std::fs::write(dir.join("mesh.glb"), take).unwrap();
    let mut s = strict_scene();
    s.base_dir = Some(dir.join("forma"));
    run(&mut s, "m = load(\"../mesh.glb\")");
    assert_eq!(s.get_part("m").unwrap().faces.len(), 32);
}

// ---------------------------------------------------------------- done-when 3: render all parts

#[test]
fn render_merges_every_part_with_its_own_material() {
    let mut s = strict_scene();
    run(
        &mut s,
        "a = box(1,1,1) | mat(\"red\", color=(1,0,0))\nb = box(1,1,1) | move(3,0,0)\nc = sphere(0.5) | move(-3,0,0) | mat(\"blue\", color=(0,0,1))",
    );
    let all = s.all_parts_mesh().unwrap();
    let want: usize = ["a", "b", "c"].iter().map(|p| s.get_part(p).unwrap().faces.len()).sum();
    assert_eq!(all.faces.len(), want, "every part's faces are in the render");
    let colours: BTreeSet<String> = all.faces.iter().map(|f| format!("{:?}", all.materials[f.mat_id as usize].color)).collect();
    assert_eq!(colours.len(), 3, "red, blue and the default grey: {colours:?}");
    // Upstream rendered only the last part ("c"); the merged mesh is what render_preview draws now.
    let dir = tmp_dir("render");
    s.render_preview(&dir.join("p.png"), None, 128).unwrap();
    assert!(std::fs::metadata(dir.join("p.png")).unwrap().len() > 1000);
}

// ---------------------------------------------------------------- done-when 4: default material

#[test]
fn part_without_mat_gets_the_default_material() {
    let mut s = strict_scene();
    run(&mut s, "body = box(1,1,1) | mat(\"red\", color=(1,0,0))\nknob = cyl(0.2, 0.3) | move(0,0,1)");
    let (j, _) = parse_glb(&s.export_scene_glb_bytes(true).unwrap());
    let mut by_node: BTreeMap<String, Value> = BTreeMap::new();
    for node in j["nodes"].as_array().unwrap() {
        let prim = &j["meshes"][node["mesh"].as_u64().unwrap() as usize]["primitives"][0];
        let mat = prim.get("material").expect("every primitive has a material");
        by_node.insert(node["name"].as_str().unwrap().into(), j["materials"][mat.as_u64().unwrap() as usize].clone());
    }
    assert_eq!(by_node["knob"]["name"], forma::mesh::DEFAULT_MATERIAL_NAME);
    let c = by_node["knob"]["pbrMetallicRoughness"]["baseColorFactor"].as_array().unwrap();
    assert!((c[0].as_f64().unwrap() - 0.78).abs() < 1e-6);
    assert_eq!(by_node["body"]["name"], "red");

    // The single-mesh writer too.
    let (j1, _) = parse_glb(&forma::export::write_glb_bytes(s.get_part("knob").unwrap(), true).unwrap());
    assert_eq!(j1["meshes"][0]["primitives"][0]["material"], 0);
    assert_eq!(j1["materials"][0]["name"], forma::mesh::DEFAULT_MATERIAL_NAME);

    // Merging a part with no materials into one that has some keeps it on the default look.
    let mut merged = (**s.get_part("body").unwrap()).clone();
    merged.append_mesh(s.get_part("knob").unwrap());
    let knob_face = merged.faces.last().unwrap();
    assert_eq!(merged.materials[knob_face.mat_id as usize].color, forma::Material::default().color);
}

// ---------------------------------------------------------------- done-when 5: loops

#[test]
fn loop_makes_repeated_parts() {
    let mut s = strict_scene();
    let obs = run(
        &mut s,
        "# a fence\nfor i in range(4) {\n    post_{i} = box(0.1, 0.1, 1) | move(i * 2, 0, 0.5)\n}\n",
    );
    assert!(obs.ok, "{}", obs.text);
    assert_eq!(s.part_names(), vec!["post_0", "post_1", "post_2", "post_3"]);
    for i in 0..4 {
        let c = s.get_part(&format!("post_{i}")).unwrap().aabb().center();
        assert!((c.x - 2.0 * i as f64).abs() < 1e-9, "post_{i} at x={}", c.x);
    }

    // Nested loops, a list to loop over, range(a, b, step), del() of a templated name.
    let mut s = strict_scene();
    run(
        &mut s,
        "for r in range(0, 3) {\n  for c in [1, 3] {\n    cell_{r}_{c} = box(0.5,0.5,0.5) | move(c, r, 0)\n  }\n}\nfor k in range(10, 4, -3) { tmp_{k} = sphere(0.1) }\ndel(\"tmp_7\")\n",
    );
    let names = s.part_names();
    assert_eq!(names.iter().filter(|n| n.starts_with("cell_")).count(), 6);
    assert!(names.contains(&"cell_2_3".to_string()));
    assert!(names.contains(&"tmp_10".to_string()) && !names.contains(&"tmp_7".to_string()));

    // The loop variable is gone after the loop; an unknown name in a template is an error.
    let mut s = strict_scene();
    let err = eval_script(&mut s, Dialect::Pipe, "for i in range(2) { a_{i} = box(1,1,1) }\nb = box(i, 1, 1)").unwrap_err();
    assert!(err.contains("unknown identifier 'i'"), "{err}");
    let err = eval_script(&mut s, Dialect::Pipe, "x_{nope} = box(1,1,1)").unwrap_err();
    assert!(err.contains("nope"), "{err}");

    // Loops count against the statement limit.
    let mut s = strict_scene();
    s.max_statements = 50;
    let err = eval_script(&mut s, Dialect::Pipe, "for i in range(40) { a = box(1,1,1)\n b = box(1,1,1) }").unwrap_err();
    assert!(err.contains("statement limit"), "{err}");
}

// ---------------------------------------------------------------- done-when 6: triangle budget

#[test]
fn triangle_budget_caps_the_output() {
    let mut s = strict_scene();
    run(&mut s, "ball = sphere(1, segs=64) | mat(\"red\", color=(1,0,0))\nbase = cyl(1, 0.2, segs=64) | move(0,0,-1.2)");
    let before = s.total_triangles();
    assert!(before > 4000, "{before}");
    let notes = s.enforce_budget(1500).unwrap();
    assert!(!notes.is_empty());
    let ball = s.get_part("ball").unwrap();
    assert!(ball.materials.iter().any(|m| m.name == "red"), "the reduced part keeps its material");
    assert!(MeshInvariants::compute(ball).watertight, "strict: a reduced part is still a closed solid");
    let out = s.export_scene_glb_bytes(true).unwrap();
    assert!(total_tris(&out) <= 1500, "exported {} > 1500", total_tris(&out));
    assert_eq!(total_tris(&out), s.total_triangles());

    // Within budget: untouched.
    let mut s = strict_scene();
    run(&mut s, "a = box(1,1,1)");
    assert!(s.enforce_budget(100).unwrap().is_empty());

    // budget(N) in the script sets it.
    let mut s = strict_scene();
    run(&mut s, "budget(800)\na = sphere(1, segs=48)");
    assert_eq!(s.tri_budget, Some(800));

    // A loaded take is never decimated (it would lose its UVs): over budget is an error, and the
    // take is left as it was.
    let dir = tmp_dir("budget");
    let (take, _, _) = hunyuan_like_take(40);
    std::fs::write(dir.join("t.glb"), take).unwrap();
    let mut s = strict_scene();
    run(&mut s, &format!("t = load(\"{}\")\nk = box(0.1,0.1,0.1)", dir.join("t.glb").display()));
    let err = s.enforce_budget(1000).unwrap_err().to_string();
    assert!(err.contains("over the triangle budget") && err.contains("t=3200"), "{err}");
    assert_eq!(s.get_part("t").unwrap().faces.len(), 3200);
}

// ---------------------------------------------------------------- done-when 7: objects

const KIT: &str = "# warehouse kit\nobject pallet {\n  for i in range(5) {\n    slat_{i} = box(1.2, 0.14, 0.03) | move(0, -0.4 + i * 0.2, 0.12) | mat(\"wood\", color=(0.55,0.38,0.2))\n  }\n  for i in range(3) { block_{i} = box(1.2, 0.1, 0.1) | move(0, -0.4 + i * 0.4, 0.05) }\n}\nobject crate {\n  crate_box = box(0.6,0.6,0.5) | move(2,0,0.25)\n}\nobject \"barrel\" {\n  barrel_body = cyl(0.3, 0.9) | move(-2,0,0.45) | mat(\"steel\", color=(0.2,0.35,0.6))\n  hoop = torus(0.31, 0.02) | move(-2,0,0.6)\n}\nlamp = cone(0.2, 0.05, 0.3) | move(0, 2, 0)\n";

fn node_names(bytes: &[u8]) -> BTreeSet<String> {
    let (j, _) = parse_glb(bytes);
    j["nodes"].as_array().unwrap().iter().filter(|n| n.get("mesh").is_some()).map(|n| n["name"].as_str().unwrap().to_string()).collect()
}

#[test]
fn kit_exports_each_object_on_its_own() {
    let mut s = strict_scene();
    run(&mut s, KIT);
    let files: BTreeMap<String, Vec<u8>> = s.export_object_glbs(true).unwrap().into_iter().collect();
    assert_eq!(files.keys().cloned().collect::<Vec<_>>(), vec!["barrel", "crate", "lamp", "pallet"]);
    let set = |v: &[&str]| v.iter().map(|x| x.to_string()).collect::<BTreeSet<_>>();
    assert_eq!(node_names(&files["pallet"]), set(&["slat_0", "slat_1", "slat_2", "slat_3", "slat_4", "block_0", "block_1", "block_2"]));
    assert_eq!(node_names(&files["crate"]), set(&["crate_box"]));
    assert_eq!(node_names(&files["barrel"]), set(&["barrel_body", "hoop"]));
    assert_eq!(node_names(&files["lamp"]), set(&["lamp"]), "a part outside every object block is its own object");
    // Each file holds only its own geometry.
    let (j, bin) = parse_glb(&files["crate"]);
    let pos = floats(&j, &bin, j["meshes"][0]["primitives"][0]["attributes"]["POSITION"].as_u64().unwrap() as usize, 3);
    assert!(pos.iter().all(|p| (p[0] - 2.0).abs() <= 0.3 + 1e-6));

    // --scene nests each object's parts under a node named after it.
    let (j, _) = parse_glb(&s.export_scene_glb_bytes(true).unwrap());
    let roots: Vec<&Value> = j["scenes"][0]["nodes"].as_array().unwrap().iter().map(|i| &j["nodes"][i.as_u64().unwrap() as usize]).collect();
    let root_names: BTreeSet<String> = roots.iter().map(|n| n["name"].as_str().unwrap().to_string()).collect();
    assert_eq!(root_names, set(&["barrel", "crate", "lamp", "pallet"]));
    let pallet = roots.iter().find(|n| n["name"] == "pallet").unwrap();
    assert_eq!(pallet["children"].as_array().unwrap().len(), 8);
}
