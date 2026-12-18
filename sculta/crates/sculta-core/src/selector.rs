//! Persistent semantic & geometric selectors for faces and edges.
//!
//! Solves the Topological Naming Problem for LLM modeling: agents address geometry by
//! semantic tags, creation lineage, surface normals, dihedral angles, or spatial predicates
//! instead of ephemeral integer indices.

use crate::math::Vec3;
use crate::mesh::PolyMesh;
use serde::{Deserialize, Serialize};

#[derive(Debug, Clone, Serialize, Deserialize)]
pub enum FaceSelector {
    All,
    Top,
    Bottom,
    Front,
    Back,
    Left,
    Right,
    Sides,
    Normal { dir: Vec3, tol_deg: f64 },
    Tag(String),
    Op(u32),
    MaxZ,
    MinZ,
    MaxX,
    MinX,
    MaxY,
    MinY,
    CoordGt { axis: char, val: f64 },
    CoordLt { axis: char, val: f64 },
    And(Box<FaceSelector>, Box<FaceSelector>),
    Or(Box<FaceSelector>, Box<FaceSelector>),
    Not(Box<FaceSelector>),
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub enum EdgeSelector {
    All,
    Vertical,
    Horizontal,
    TopRim,
    BottomRim,
    OuterRim,
    Sharp {
        min_deg: f64,
    },
    /// Edges along the intersection seam introduced by the most recent modeling/boolean operation.
    Seam,
    Boundary,
    OnFaces(FaceSelector),
    Between(FaceSelector, FaceSelector),
    And(Box<EdgeSelector>, Box<EdgeSelector>),
    Or(Box<EdgeSelector>, Box<EdgeSelector>),
    Not(Box<EdgeSelector>),
}

/// The face selector words and forms `FaceSelector::parse_simple` takes, for error messages.
pub const FACE_SELECTOR_FORMS: &str = "all, top, bottom, front, back, left, right, sides, max_z, min_z, max_x, \
min_x, max_y, min_y, x<v, x>v, x<=v, x>=v (and y, z), tag:<name> or a bare tag name; joined with & (and), | (or), \
! (not) and parentheses, e.g. \"z<0.51 & y<-0.37\"";

/// One token of a compound face selector.
#[derive(Debug, Clone, PartialEq)]
enum SelTok {
    And,
    Or,
    Not,
    Open,
    Close,
    Term(String),
}

fn sel_tokens(s: &str) -> Vec<SelTok> {
    // A comparison may be written with spaces ("z < 0.51"): join it into one term first.
    let mut joined = String::with_capacity(s.len());
    let chars: Vec<char> = s.chars().collect();
    let mut i = 0;
    while i < chars.len() {
        let c = chars[i];
        if c == '<' || c == '>' {
            while joined.ends_with(char::is_whitespace) {
                joined.pop();
            }
            joined.push(c);
            i += 1;
            if i < chars.len() && chars[i] == '=' {
                joined.push('=');
                i += 1;
            }
            while i < chars.len() && chars[i].is_whitespace() {
                i += 1;
            }
            continue;
        }
        joined.push(c);
        i += 1;
    }
    let mut out = Vec::new();
    let mut word = String::new();
    let flush = |word: &mut String, out: &mut Vec<SelTok>| {
        if word.is_empty() {
            return;
        }
        let w = std::mem::take(word);
        out.push(match w.to_ascii_lowercase().as_str() {
            "and" => SelTok::And,
            "or" => SelTok::Or,
            "not" => SelTok::Not,
            _ => SelTok::Term(w),
        });
    };
    let mut it = joined.chars().peekable();
    while let Some(c) = it.next() {
        let tok = match c {
            '&' => {
                if it.peek() == Some(&'&') {
                    it.next();
                }
                Some(SelTok::And)
            }
            '|' => {
                if it.peek() == Some(&'|') {
                    it.next();
                }
                Some(SelTok::Or)
            }
            '!' => Some(SelTok::Not),
            '(' => Some(SelTok::Open),
            ')' => Some(SelTok::Close),
            c if c.is_whitespace() => {
                flush(&mut word, &mut out);
                None
            }
            c => {
                word.push(c);
                None
            }
        };
        if let Some(t) = tok {
            flush(&mut word, &mut out);
            out.push(t);
        }
    }
    flush(&mut word, &mut out);
    out
}

struct SelParser<'a> {
    toks: &'a [SelTok],
    at: usize,
    src: &'a str,
}

impl SelParser<'_> {
    fn err(&self, what: &str) -> String {
        format!("face selector '{}': {what} (valid: {FACE_SELECTOR_FORMS})", self.src)
    }

    fn or(&mut self) -> Result<FaceSelector, String> {
        let mut a = self.and()?;
        while self.toks.get(self.at) == Some(&SelTok::Or) {
            self.at += 1;
            a = FaceSelector::Or(Box::new(a), Box::new(self.and()?));
        }
        Ok(a)
    }

    fn and(&mut self) -> Result<FaceSelector, String> {
        let mut a = self.unary()?;
        while self.toks.get(self.at) == Some(&SelTok::And) {
            self.at += 1;
            a = FaceSelector::And(Box::new(a), Box::new(self.unary()?));
        }
        Ok(a)
    }

    fn unary(&mut self) -> Result<FaceSelector, String> {
        match self.toks.get(self.at) {
            Some(SelTok::Not) => {
                self.at += 1;
                Ok(FaceSelector::Not(Box::new(self.unary()?)))
            }
            Some(SelTok::Open) => {
                self.at += 1;
                let inner = self.or()?;
                if self.toks.get(self.at) != Some(&SelTok::Close) {
                    return Err(self.err("a '(' is not closed"));
                }
                self.at += 1;
                Ok(inner)
            }
            Some(SelTok::Term(w)) => {
                self.at += 1;
                FaceSelector::parse_term(w).map_err(|e| self.err(&e))
            }
            Some(SelTok::Close) => Err(self.err("a ')' with no '(' before it")),
            Some(SelTok::And | SelTok::Or) => Err(self.err("an operator with nothing before it")),
            None => Err(self.err("an operator with nothing after it")),
        }
    }
}

impl FaceSelector {
    /// Parse a face selector: one term (`top`, `z<0.5`, `tag:jaw`, a bare tag name), or terms
    /// joined with `&`/`and`, `|`/`or`, `!`/`not` and parentheses (`!` binds tightest, then `&`,
    /// then `|`). Anything else is an error naming the forms it takes; a bare word is a tag name
    /// only when it could be one (letters, digits, `_`, `-`, `.`). `tag:<name>` alone takes any name.
    pub fn parse_simple(s: &str) -> Result<Self, String> {
        let src = s.trim();
        // `tag:` with no operator after it takes the rest as the name, spaces included (as before).
        if let Some(t) = src.strip_prefix("tag:") {
            if !t.is_empty() && !t.contains(['&', '|', '!', '(', ')']) {
                return Ok(Self::Tag(t.to_string()));
            }
        }
        let toks = sel_tokens(src);
        if toks.is_empty() {
            return Err(format!("face selector is empty (valid: {FACE_SELECTOR_FORMS})"));
        }
        let mut p = SelParser { toks: &toks, at: 0, src };
        let sel = p.or()?;
        if p.at != toks.len() {
            return Err(p.err("two terms with no & or | between them"));
        }
        Ok(sel)
    }

    /// One term of a selector, with no operators.
    fn parse_term(s: &str) -> Result<Self, String> {
        match s.to_lowercase().as_str() {
            "all" | "*" => return Ok(Self::All),
            "top" | "+z" => return Ok(Self::Top),
            "bottom" | "bot" | "-z" => return Ok(Self::Bottom),
            "front" | "-y" => return Ok(Self::Front),
            "back" | "+y" => return Ok(Self::Back),
            "left" | "-x" => return Ok(Self::Left),
            "right" | "+x" => return Ok(Self::Right),
            "sides" | "side" => return Ok(Self::Sides),
            "max_z" => return Ok(Self::MaxZ),
            "min_z" => return Ok(Self::MinZ),
            "max_x" => return Ok(Self::MaxX),
            "min_x" => return Ok(Self::MinX),
            "max_y" => return Ok(Self::MaxY),
            "min_y" => return Ok(Self::MinY),
            _ => {}
        }
        if let Some(t) = s.strip_prefix("tag:") {
            if t.is_empty() {
                return Err("'tag:' needs a name".into());
            }
            return Ok(Self::Tag(t.to_string()));
        }
        let lower = s.to_ascii_lowercase();
        let mut cs = lower.chars();
        if let (Some(axis @ ('x' | 'y' | 'z')), Some(op @ ('<' | '>'))) = (cs.next(), cs.next()) {
            let rest = &lower[2..];
            // `<=` and `>=` select the same faces as `<` and `>`: a face centroid is never exactly on v.
            let num = rest.strip_prefix('=').unwrap_or(rest);
            let val = num
                .trim()
                .parse::<f64>()
                .ok()
                .filter(|v| v.is_finite())
                .ok_or_else(|| format!("'{s}' compares {axis} with '{num}', which is not a number"))?;
            return Ok(if op == '<' { Self::CoordLt { axis, val } } else { Self::CoordGt { axis, val } });
        }
        if !s.is_empty()
            && s.chars().all(|c| c.is_alphanumeric() || matches!(c, '_' | '-' | '.'))
            && s.chars().next().is_some_and(|c| c.is_alphabetic() || c == '_')
        {
            return Ok(Self::Tag(s.to_string()));
        }
        Err(format!("'{s}' is not a selector or a tag name"))
    }

    /// The tag names this selector reads.
    pub fn tags(&self) -> Vec<&str> {
        let mut out = Vec::new();
        self.collect_tags(&mut out);
        out
    }

    fn collect_tags<'a>(&'a self, out: &mut Vec<&'a str>) {
        match self {
            Self::Tag(t) => out.push(t),
            Self::And(a, b) | Self::Or(a, b) => {
                a.collect_tags(out);
                b.collect_tags(out);
            }
            Self::Not(a) => a.collect_tags(out),
            _ => {}
        }
    }

    /// An error naming each tag this selector reads that no face of `mesh` has, with the tags
    /// the mesh does have: a misspelt tag would otherwise select nothing and change nothing.
    pub fn check_tags(&self, mesh: &PolyMesh) -> Result<(), String> {
        let missing: Vec<&str> = self
            .tags()
            .into_iter()
            .filter(|t| !mesh.faces.iter().any(|f| f.has_tag(t)))
            .collect();
        if missing.is_empty() {
            return Ok(());
        }
        let mut have: Vec<&str> = mesh.faces.iter().flat_map(|f| f.tags.iter().map(|t| t.as_str())).collect();
        have.sort_unstable();
        have.dedup();
        let have = if have.is_empty() { "none".to_string() } else { have.join(", ") };
        Err(format!(
            "no face has the tag{} '{}' (tags here: {have}; selectors: {FACE_SELECTOR_FORMS})",
            if missing.len() == 1 { "" } else { "s" },
            missing.join("', '")
        ))
    }

    /// [`Self::select`] after [`Self::check_tags`].
    pub fn select_checked(&self, mesh: &PolyMesh) -> Result<Vec<usize>, String> {
        self.check_tags(mesh)?;
        Ok(self.select(mesh))
    }

    pub fn select(&self, mesh: &PolyMesh) -> Vec<usize> {
        let bb = mesh.aabb();
        let eps = 1e-4;
        (0..mesh.faces.len())
            .filter(|&fi| self.matches(mesh, fi, bb.min, bb.max, eps))
            .collect()
    }

    fn matches(&self, mesh: &PolyMesh, fi: usize, bmin: Vec3, bmax: Vec3, eps: f64) -> bool {
        match self {
            Self::All => true,
            Self::Top => mesh.face_normal(fi).z > 0.7,
            Self::Bottom => mesh.face_normal(fi).z < -0.7,
            Self::Front => mesh.face_normal(fi).y < -0.7,
            Self::Back => mesh.face_normal(fi).y > 0.7,
            Self::Left => mesh.face_normal(fi).x < -0.7,
            Self::Right => mesh.face_normal(fi).x > 0.7,
            Self::Sides => mesh.face_normal(fi).z.abs() < 0.3,
            Self::Normal { dir, tol_deg } => {
                let n = mesh.face_normal(fi);
                let d = dir.normalized();
                n.dot(d) >= tol_deg.to_radians().cos()
            }
            Self::Tag(t) => mesh.faces[fi].has_tag(t),
            Self::Op(id) => mesh.faces[fi].op_id == *id,
            Self::MaxZ => (mesh.face_centroid(fi).z - bmax.z).abs() < eps + 1e-3,
            Self::MinZ => (mesh.face_centroid(fi).z - bmin.z).abs() < eps + 1e-3,
            Self::MaxX => (mesh.face_centroid(fi).x - bmax.x).abs() < eps + 1e-3,
            Self::MinX => (mesh.face_centroid(fi).x - bmin.x).abs() < eps + 1e-3,
            Self::MaxY => (mesh.face_centroid(fi).y - bmax.y).abs() < eps + 1e-3,
            Self::MinY => (mesh.face_centroid(fi).y - bmin.y).abs() < eps + 1e-3,
            Self::CoordGt { axis, val } => {
                let c = mesh.face_centroid(fi);
                match axis {
                    'x' => c.x > *val,
                    'y' => c.y > *val,
                    _ => c.z > *val,
                }
            }
            Self::CoordLt { axis, val } => {
                let c = mesh.face_centroid(fi);
                match axis {
                    'x' => c.x < *val,
                    'y' => c.y < *val,
                    _ => c.z < *val,
                }
            }
            Self::And(a, b) => {
                a.matches(mesh, fi, bmin, bmax, eps) && b.matches(mesh, fi, bmin, bmax, eps)
            }
            Self::Or(a, b) => {
                a.matches(mesh, fi, bmin, bmax, eps) || b.matches(mesh, fi, bmin, bmax, eps)
            }
            Self::Not(a) => !a.matches(mesh, fi, bmin, bmax, eps),
        }
    }
}

impl EdgeSelector {
    pub fn parse_simple(s: &str) -> Result<Self, String> {
        let s = s.trim();
        match s.to_lowercase().as_str() {
            "all" | "*" => Ok(Self::All),
            "vertical" | "vert" => Ok(Self::Vertical),
            "horizontal" | "horiz" => Ok(Self::Horizontal),
            "top_rim" | "top" | "top_edges" => Ok(Self::TopRim),
            "bottom_rim" | "bottom" | "bot_rim" => Ok(Self::BottomRim),
            "outer_rim" | "rim" | "rims" | "top_and_bottom" => Ok(Self::OuterRim),
            "sharp" => Ok(Self::Sharp { min_deg: 35.0 }),
            "seam" | "cut_rim" | "boolean_seam" | "last_op" => Ok(Self::Seam),
            "boundary" => Ok(Self::Boundary),
            _ => {
                if let Some(rest) = s.strip_prefix("sharp:") {
                    rest.parse::<f64>()
                        .map(|min_deg| Self::Sharp { min_deg })
                        .map_err(|e| e.to_string())
                } else if let Some(rest) = s.strip_prefix("dihedral>") {
                    rest.parse::<f64>()
                        .map(|min_deg| Self::Sharp { min_deg })
                        .map_err(|e| e.to_string())
                } else if let Some(rest) = s.strip_prefix("between:") {
                    let (a_str, b_str) = rest.split_once(',').ok_or_else(|| {
                        format!(
                            "between selector requires two face selectors 'between:a,b', got '{s}'"
                        )
                    })?;
                    Ok(Self::Between(
                        FaceSelector::parse_simple(a_str)?,
                        FaceSelector::parse_simple(b_str)?,
                    ))
                } else if let Some(inner) =
                    s.strip_prefix("between(").and_then(|r| r.strip_suffix(')'))
                {
                    let (a_str, b_str) = inner
                        .split_once(',')
                        .ok_or_else(|| format!("between selector requires two face selectors 'between(a,b)', got '{s}'"))?;
                    Ok(Self::Between(
                        FaceSelector::parse_simple(a_str)?,
                        FaceSelector::parse_simple(b_str)?,
                    ))
                } else if let Some(rest) = s.strip_prefix("on:") {
                    Ok(Self::OnFaces(FaceSelector::parse_simple(rest)?))
                } else if let Some(inner) = s.strip_prefix("on(").and_then(|r| r.strip_suffix(')'))
                {
                    Ok(Self::OnFaces(FaceSelector::parse_simple(inner)?))
                } else {
                    Err(format!(
                        "unknown edge selector '{s}' (valid: all, vertical, horizontal, top_rim, bottom_rim, outer_rim, sharp, sharp:<deg>, seam, between:<a>,<b>, on:<face>, boundary)"
                    ))
                }
            }
        }
    }

    pub fn select(&self, mesh: &PolyMesh) -> Vec<(usize, usize)> {
        let adj = mesh.build_adjacency();
        let bb = mesh.aabb();
        let eps = 1e-3;
        let seam_op = if mesh.faces.len() >= 2 {
            let mut min_op = u32::MAX;
            let mut max_op = 0u32;
            for f in &mesh.faces {
                min_op = min_op.min(f.op_id);
                max_op = max_op.max(f.op_id);
            }
            (min_op < max_op).then_some(max_op)
        } else {
            None
        };
        let mut out: Vec<(usize, usize)> = adj
            .edge_faces
            .keys()
            .copied()
            .filter(|&(u, v)| {
                let faces = &adj.edge_faces[&(u, v)];
                self.matches(mesh, u, v, faces, bb.min, bb.max, eps, seam_op)
            })
            .collect();
        out.sort_unstable();
        out
    }

    #[expect(
        clippy::too_many_arguments,
        reason = "internal edge-selector predicate receiving precomputed mesh bounds and latest op id"
    )]
    fn matches(
        &self,
        mesh: &PolyMesh,
        u: usize,
        v: usize,
        faces: &[usize],
        bmin: Vec3,
        bmax: Vec3,
        eps: f64,
        seam_op: Option<u32>,
    ) -> bool {
        let pu = mesh.verts[u];
        let pv = mesh.verts[v];
        let d = pv - pu;
        let len = d.len();
        if len < 1e-12 {
            return false;
        }
        match self {
            Self::All => true,
            Self::Vertical => {
                if d.z.abs() <= 0.7 * len {
                    false
                } else if faces.len() == 2 {
                    mesh.dihedral_angle(faces[0], faces[1]).to_degrees() >= 20.0
                } else {
                    true
                }
            }
            Self::Horizontal => d.z.abs() < 0.2 * len,
            Self::TopRim => {
                (pu.z - bmax.z).abs() < eps
                    && (pv.z - bmax.z).abs() < eps
                    && (faces.len() != 2
                        || mesh.dihedral_angle(faces[0], faces[1]).to_degrees() >= 2.0)
            }
            Self::BottomRim => {
                (pu.z - bmin.z).abs() < eps
                    && (pv.z - bmin.z).abs() < eps
                    && (faces.len() != 2
                        || mesh.dihedral_angle(faces[0], faces[1]).to_degrees() >= 2.0)
            }
            Self::OuterRim => {
                (((pu.z - bmax.z).abs() < eps && (pv.z - bmax.z).abs() < eps)
                    || ((pu.z - bmin.z).abs() < eps && (pv.z - bmin.z).abs() < eps))
                    && (faces.len() != 2
                        || mesh.dihedral_angle(faces[0], faces[1]).to_degrees() >= 2.0)
            }
            Self::Sharp { min_deg } => {
                if faces.len() == 2 {
                    mesh.dihedral_angle(faces[0], faces[1]).to_degrees() >= *min_deg
                } else {
                    false
                }
            }
            Self::Seam => {
                if faces.len() == 2 {
                    let Some(mop) = seam_op else {
                        return false;
                    };
                    let f0_is_new = mesh.faces[faces[0]].op_id == mop;
                    let f1_is_new = mesh.faces[faces[1]].op_id == mop;
                    f0_is_new != f1_is_new
                        && mesh.dihedral_angle(faces[0], faces[1]).to_degrees() >= 2.0
                } else {
                    false
                }
            }
            Self::Boundary => faces.len() == 1,
            Self::OnFaces(fs) => {
                faces
                    .iter()
                    .any(|&fi| fs.matches(mesh, fi, bmin, bmax, 1e-4))
                    && (faces.len() != 2
                        || mesh.dihedral_angle(faces[0], faces[1]).to_degrees() >= 2.0)
            }
            Self::Between(a, b) => {
                if faces.len() == 2 {
                    let (f0, f1) = (faces[0], faces[1]);
                    let paired = (a.matches(mesh, f0, bmin, bmax, 1e-4)
                        && b.matches(mesh, f1, bmin, bmax, 1e-4))
                        || (a.matches(mesh, f1, bmin, bmax, 1e-4)
                            && b.matches(mesh, f0, bmin, bmax, 1e-4));
                    paired && mesh.dihedral_angle(f0, f1).to_degrees() >= 2.0
                } else {
                    false
                }
            }
            Self::And(a, b) => {
                a.matches(mesh, u, v, faces, bmin, bmax, eps, seam_op)
                    && b.matches(mesh, u, v, faces, bmin, bmax, eps, seam_op)
            }
            Self::Or(a, b) => {
                a.matches(mesh, u, v, faces, bmin, bmax, eps, seam_op)
                    || b.matches(mesh, u, v, faces, bmin, bmax, eps, seam_op)
            }
            Self::Not(a) => !a.matches(mesh, u, v, faces, bmin, bmax, eps, seam_op),
        }
    }
}

impl EdgeSelector {
    /// [`FaceSelector::check_tags`] for every face selector inside this edge selector.
    pub fn check_tags(&self, mesh: &PolyMesh) -> Result<(), String> {
        match self {
            Self::OnFaces(f) => f.check_tags(mesh),
            Self::Between(a, b) => {
                a.check_tags(mesh)?;
                b.check_tags(mesh)
            }
            Self::And(a, b) | Self::Or(a, b) => {
                a.check_tags(mesh)?;
                b.check_tags(mesh)
            }
            Self::Not(a) => a.check_tags(mesh),
            _ => Ok(()),
        }
    }
}
