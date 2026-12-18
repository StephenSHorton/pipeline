//! Paint for the faces a cut adds (Pipeline fork). A boolean or bisect closes its opening with
//! cap faces that have no texture points (UVs); in a textured material they would sample the
//! texture wherever a projection lands. These functions give such faces one texel of the
//! paint the model already has instead: each face gets a small UV triangle inside that texel.

use crate::mesh::PolyMesh;

/// Which texel a cap takes.
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum CapPaint {
    /// A texture point in sculta's UV space (V up, as `Face::uvs` holds it).
    Uv([f64; 2]),
    /// A texel of the base colour image, in pixels from its top-left corner.
    Texel([u32; 2]),
    /// The texel nearest this display-sRGB colour (`0.0..=1.0`) among those the model's own
    /// faces cover.
    Color([f64; 3]),
}

/// What [`paint_faces`] did, in words for the caller.
#[derive(Debug, Clone, PartialEq)]
pub struct CapPaintNote {
    pub faces: usize,
    /// The texel taken, in pixels from the image's top-left corner.
    pub texel: [u32; 2],
    /// Its colour, 8-bit sRGB.
    pub rgb: [u8; 3],
    /// For [`CapPaint::Color`]: the sum of the R, G, B differences (0..765) from the colour asked.
    pub distance: Option<u32>,
    /// The material slot the faces now use.
    pub material: u16,
}

impl CapPaintNote {
    pub fn line(&self) -> String {
        let d = self.distance.map(|d| format!(", {d} from the colour asked (sum of R, G, B differences)")).unwrap_or_default();
        format!(
            "{} cap face(s) painted with texel ({}, {}) #{:02x}{:02x}{:02x}{d}",
            self.faces, self.texel[0], self.texel[1], self.rgb[0], self.rgb[1], self.rgb[2]
        )
    }
}

/// The material slot the textured faces use most, with its decoded base colour image.
fn textured_material(mesh: &PolyMesh) -> Result<(u16, crate::bake::png::Image), String> {
    let mut counts = vec![0usize; mesh.materials.len()];
    for f in &mesh.faces {
        if !f.uvs.is_empty() {
            if let Some(c) = counts.get_mut(f.mat_id as usize) {
                *c += 1;
            }
        }
    }
    let slot = (0..mesh.materials.len())
        .filter(|&i| mesh.materials[i].base_color_tex.is_some() && counts[i] > 0)
        .max_by_key(|&i| counts[i])
        .ok_or("cap paint: no face has a base colour texture to take a texel from")?;
    let tex = mesh.materials[slot].base_color_tex.as_ref().ok_or("cap paint: no texture")?;
    if tex.mime != "image/png" {
        return Err(format!("cap paint: the base colour image is {}, and only PNG is read", tex.mime));
    }
    let img = crate::bake::png::decode(&tex.data).map_err(|e| format!("cap paint: base colour image: {e}"))?;
    Ok((slot as u16, img))
}

/// The texels under the mesh's own textured faces (each UV triangle sampled on a small grid).
fn covered_texels(mesh: &PolyMesh, slot: u16, w: usize, h: usize) -> Vec<bool> {
    let mut covered = vec![false; w * h];
    for fi in 0..mesh.faces.len() {
        let f = &mesh.faces[fi];
        if f.mat_id != slot || f.uvs.len() != f.verts.len() {
            continue;
        }
        for t in mesh.triangulate_face_corners(fi) {
            let uv = t.map(|c| f.uvs[c]);
            const N: usize = 8;
            for i in 0..=N {
                for j in 0..=N - i {
                    let (a, b) = (i as f64 / N as f64, j as f64 / N as f64);
                    let c = 1.0 - a - b;
                    let u = a * uv[0][0] as f64 + b * uv[1][0] as f64 + c * uv[2][0] as f64;
                    let v = a * uv[0][1] as f64 + b * uv[1][1] as f64 + c * uv[2][1] as f64;
                    if let Some(k) = texel_of([u, v], w, h) {
                        covered[k[1] as usize * w + k[0] as usize] = true;
                    }
                }
            }
        }
    }
    covered
}

/// The texel (x, y from the top-left) under a sculta UV (V up), if inside the image.
fn texel_of(uv: [f64; 2], w: usize, h: usize) -> Option<[u32; 2]> {
    let x = uv[0] * w as f64;
    let y = (1.0 - uv[1]) * h as f64;
    if !(x.is_finite() && y.is_finite()) || x < 0.0 || y < 0.0 {
        return None;
    }
    let (x, y) = ((x as usize).min(w - 1), (y as usize).min(h - 1));
    Some([x as u32, y as u32])
}

/// Give faces `faces` of `mesh` the texel `paint` names: the textured material and, at each
/// corner, a point of a small triangle inside that texel (so tangents stay defined).
pub fn paint_faces(mesh: &mut PolyMesh, faces: &[usize], paint: CapPaint) -> Result<CapPaintNote, String> {
    let (slot, img) = textured_material(mesh)?;
    let (w, h) = (img.width, img.height);
    let rgb_at = |t: [u32; 2]| {
        let o = (t[1] as usize * w + t[0] as usize) * 4;
        [img.rgba[o], img.rgba[o + 1], img.rgba[o + 2]]
    };
    let (texel, distance) = match paint {
        CapPaint::Uv(uv) => (texel_of(uv, w, h).ok_or(format!("cap paint: uv {uv:?} is outside the image"))?, None),
        CapPaint::Texel(t) => {
            if t[0] as usize >= w || t[1] as usize >= h {
                return Err(format!("cap paint: texel ({}, {}) is outside the {w} x {h} image", t[0], t[1]));
            }
            (t, None)
        }
        CapPaint::Color(c) => {
            let want = c.map(|x| (x.clamp(0.0, 1.0) * 255.0).round() as i32);
            let covered = covered_texels(mesh, slot, w, h);
            let mut best: Option<(u32, [u32; 2])> = None;
            for y in 0..h {
                for x in 0..w {
                    if !covered[y * w + x] {
                        continue;
                    }
                    let t = [x as u32, y as u32];
                    let have = rgb_at(t);
                    let d = (0..3).map(|k| (have[k] as i32 - want[k]).unsigned_abs()).sum::<u32>();
                    if best.is_none_or(|(bd, _)| d < bd) {
                        best = Some((d, t));
                    }
                }
            }
            let (d, t) = best.ok_or("cap paint: the model's faces cover no texel")?;
            (t, Some(d))
        }
    };
    // A small triangle inside the texel, in sculta UV space (V up).
    let cx = (texel[0] as f64 + 0.5) / w as f64;
    let cy = 1.0 - (texel[1] as f64 + 0.5) / h as f64;
    let (dx, dy) = (0.25 / w as f64, 0.25 / h as f64);
    let pts = [[cx - dx, cy - dy], [cx + dx, cy - dy], [cx, cy + dy]].map(|p| [p[0] as f32, p[1] as f32]);
    for &fi in faces {
        let f = &mut mesh.faces[fi];
        f.mat_id = slot;
        f.uvs = (0..f.verts.len()).map(|k| pts[k % 3]).collect();
    }
    Ok(CapPaintNote { faces: faces.len(), texel, rgb: rgb_at(texel), distance, material: slot })
}
