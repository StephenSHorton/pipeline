//! Which way the paint's lines run on each chart of a cut.
//!
//! The paint is looked up the way [`super::bake`] looks it up, on a grid laid over each flattened chart, so
//! the directions are the ones the lines will have in the finished texture before the chart is turned.

use super::glb::Dense;
use super::surface::{unit, Surface};
use super::{find, in_blocks, Layer};
use crate::math::Vec3;

/// Grid cells per texel side. The bake keeps nothing finer than a texel, so finer detail must not be heard.
const CELLS: f64 = 2.0;
/// Paint samples per cell side.
const SAMPLES: usize = 2;
/// Cells around each one whose gradients are pooled before they vote: noise cancels out there, a line does not.
const POOL: i64 = 2;
/// Directions are kept in bins of one degree. Two lines a quarter turn apart both follow the pixel grid, so
/// they count as the same direction.
const BINS: usize = 90;
/// Lines this near to the pixel grid, in degrees, count as following it: a step every 11 texels or more.
const NEAR: i64 = 5;

/// A painted mesh to read line directions from: the same file a bake takes as its dense mesh.
pub struct PaintedMesh {
    dense: Dense,
    surface: Surface,
    ray: f64,
}

impl PaintedMesh {
    /// `ray` is the bake's: how far in front of and behind the cut to look for the painted surface.
    pub fn read(glb: &[u8], ray: f64) -> Result<Self, String> {
        if !ray.is_finite() || ray <= 0.0 {
            return Err("--ray must be above 0".into());
        }
        let dense = Dense::read(glb)?;
        let surface = Surface::build(&dense);
        Ok(Self { dense, surface, ray })
    }

    fn color(&self, p: Vec3, n: Vec3) -> [f64; 3] {
        let m = find(&self.surface, p, n, self.ray, self.ray * 0.5, Layer::Closest);
        self.dense.color(m.spot, 8).map(f64::from)
    }
}

/// One triangle of a chart: its corners in the painted mesh's frame, and flattened, in texels.
pub(crate) struct Tile {
    pub p: [Vec3; 3],
    pub t: [[f64; 2]; 3],
}

/// The painted edges of one chart, by direction. Edges weigh as the square of their contrast.
#[derive(Clone, Debug)]
pub(crate) struct Lines {
    /// Weight of the edges in each bin, and the sum of their directions (degrees from the bin's middle).
    bins: Vec<[f64; 2]>,
    /// Weight of every change of colour, also where it has no direction.
    all: f64,
    cells: usize,
}

impl Lines {
    fn within(&self, at: i64) -> impl Iterator<Item = (i64, [f64; 2])> + '_ {
        (-NEAR..=NEAR).map(move |d| (d, self.bins[(at + d).rem_euclid(BINS as i64) as usize]))
    }

    /// Direction that most painted edges follow, in degrees from the chart's U axis (0 to 90), and the share
    /// of all change of colour that runs along it or across it. Even noise scores 0.12.
    pub fn main(&self) -> Option<(f64, f64)> {
        if self.all <= 0.0 {
            return None;
        }
        let weight = |at: i64| self.within(at).map(|(_, b)| b[0]).sum::<f64>();
        let mut best = (0.0, 0);
        for at in 0..BINS as i64 {
            let w = weight(at);
            if w > best.0 {
                best = (w, at);
            }
        }
        if best.0 <= 0.0 {
            return None;
        }
        let lean = self.within(best.1).map(|(d, b)| d as f64 * b[0] + b[1]).sum::<f64>() / best.0;
        Some((best.1 as f64 + 0.5 + lean, best.0 / self.all))
    }

    /// Weight of the edges that follow the pixel grid once the chart is turned by `turn` degrees.
    pub fn on_grid(&self, turn: f64) -> f64 {
        let at = (-turn).rem_euclid(BINS as f64).floor() as i64;
        self.within(at).map(|(_, b)| b[0]).sum()
    }

    pub fn weight(&self) -> f64 {
        self.all
    }

    /// Typical change of colour from one texel to the next along the main direction's edges, of 255.
    pub fn contrast(&self) -> f64 {
        self.main().map_or(0.0, |(_, share)| (share * self.all / self.cells as f64).sqrt() * CELLS)
    }

    /// Texels that had enough paint around them to be measured.
    pub fn texels(&self) -> f64 {
        self.cells as f64 / (CELLS * CELLS)
    }
}

#[cfg(test)]
impl Lines {
    pub fn one_way(deg: usize, weight: f64, cells: usize) -> Self {
        let mut bins = vec![[0.0; 2]; BINS];
        bins[deg] = [weight, 0.0];
        Self { bins, all: weight, cells }
    }
}

/// Measure every chart. The result depends only on the input, not on the number of threads.
pub(crate) fn measure(paint: &PaintedMesh, charts: &[Vec<Tile>]) -> Vec<Lines> {
    let boxes: Vec<[i64; 4]> = charts.iter().map(|c| grid_box(c)).collect();
    let tiles: Vec<(usize, &Tile)> = charts.iter().enumerate().flat_map(|(i, c)| c.iter().map(move |t| (i, t))).collect();
    let seen = in_blocks(tiles.len(), 4, |k| Some(look(paint, tiles[k].1, boxes[tiles[k].0])));
    let mut seen = tiles.iter().map(|t| t.0).zip(seen).peekable();
    boxes
        .iter()
        .enumerate()
        .map(|(i, b)| {
            let mut cells = vec![[0.0; 4]; (b[2] * b[3]) as usize];
            while let Some((_, found)) = seen.next_if(|s| s.0 == i) {
                for (at, c) in found {
                    (0..4).for_each(|k| cells[at][k] += c[k]);
                }
            }
            directions(&cells, b[2] as usize, b[3] as usize)
        })
        .collect()
}

/// First cell and size of the grid over a chart.
fn grid_box(tiles: &[Tile]) -> [i64; 4] {
    let (mut lo, mut hi) = ([f64::INFINITY; 2], [f64::NEG_INFINITY; 2]);
    for p in tiles.iter().flat_map(|t| &t.t) {
        for k in 0..2 {
            lo[k] = lo[k].min(p[k] * CELLS);
            hi[k] = hi[k].max(p[k] * CELLS);
        }
    }
    if lo[0] > hi[0] {
        return [0; 4];
    }
    let first = lo.map(|v| v.floor() as i64);
    [first[0], first[1], hi[0].floor() as i64 - first[0] + 1, hi[1].floor() as i64 - first[1] + 1]
}

/// The paint under one triangle: for each cell, the sum of its samples' colours and their number.
fn look(paint: &PaintedMesh, tile: &Tile, b: [i64; 4]) -> Vec<(usize, [f64; 4])> {
    let [a, c, d] = tile.t.map(|p| p.map(|v| v * CELLS));
    let det = (c[0] - a[0]) * (d[1] - a[1]) - (c[1] - a[1]) * (d[0] - a[0]);
    let p = tile.p;
    let Some(n) = unit((p[1] - p[0]).cross(p[2] - p[0])).filter(|_| det > 1e-12) else { return Vec::new() };
    let range = |k: usize| a[k].min(c[k]).min(d[k]).floor() as i64..=a[k].max(c[k]).max(d[k]).floor() as i64;
    let mut out = Vec::new();
    for y in range(1) {
        for x in range(0) {
            let mut sum = [0.0; 4];
            for s in 0..SAMPLES * SAMPLES {
                let part = |i: usize| (i as f64 + 0.5) / SAMPLES as f64;
                let q = [x as f64 + part(s % SAMPLES) - a[0], y as f64 + part(s / SAMPLES) - a[1]];
                let u = (q[0] * (d[1] - a[1]) - q[1] * (d[0] - a[0])) / det;
                let v = (q[1] * (c[0] - a[0]) - q[0] * (c[1] - a[1])) / det;
                if u >= 0.0 && v >= 0.0 && u + v <= 1.0 {
                    let col = paint.color(p[0] + (p[1] - p[0]) * u + (p[2] - p[0]) * v, n);
                    (0..3).for_each(|k| sum[k] += col[k]);
                    sum[3] += 1.0;
                }
            }
            if sum[3] > 0.0 {
                out.push((((y - b[1]) * b[2] + x - b[0]) as usize, sum));
            }
        }
    }
    out
}

fn directions(cells: &[[f64; 4]], w: usize, h: usize) -> Lines {
    let known = |i: usize| cells[i][3] * 2.0 >= (SAMPLES * SAMPLES) as f64;
    let mut out = Lines { bins: vec![[0.0; 2]; BINS], all: 0.0, cells: 0 };
    if w < 3 || h < 3 {
        return out;
    }
    // Gradients summed over the colour channels, so two colours equally bright still make an edge.
    let mut grad: Vec<Option<[f64; 3]>> = vec![None; w * h];
    for y in 1..h - 1 {
        for x in 1..w - 1 {
            if !(0..9).all(|k| known((y + k / 3 - 1) * w + x + k % 3 - 1)) {
                continue;
            }
            let mut j = [0.0; 3];
            for c in 0..3 {
                let v = |dx: i64, dy: i64| {
                    let s = cells[(y as i64 + dy) as usize * w + (x as i64 + dx) as usize];
                    s[c] / s[3]
                };
                // Scharr's weights: the 3 x 3 filter least biased towards any direction.
                let gx = (3.0 * (v(1, -1) - v(-1, -1)) + 10.0 * (v(1, 0) - v(-1, 0)) + 3.0 * (v(1, 1) - v(-1, 1))) / 32.0;
                let gy = (3.0 * (v(-1, 1) - v(-1, -1)) + 10.0 * (v(0, 1) - v(0, -1)) + 3.0 * (v(1, 1) - v(1, -1))) / 32.0;
                j = [j[0] + gx * gx, j[1] + gy * gy, j[2] + gx * gy];
            }
            grad[y * w + x] = Some(j);
        }
    }
    for y in 0..h as i64 {
        for x in 0..w as i64 {
            if grad[y as usize * w + x as usize].is_none() {
                continue;
            }
            let (mut j, mut n) = ([0.0; 3], 0.0);
            for yy in (y - POOL).max(0)..=(y + POOL).min(h as i64 - 1) {
                for xx in (x - POOL).max(0)..=(x + POOL).min(w as i64 - 1) {
                    if let Some(g) = grad[yy as usize * w + xx as usize] {
                        (0..3).for_each(|k| j[k] += g[k]);
                        n += 1.0;
                    }
                }
            }
            let weight = (j[0] - j[1]).hypot(2.0 * j[2]) / n;
            out.cells += 1;
            out.all += (j[0] + j[1]) / n;
            if weight > 0.0 {
                let deg = (0.5 * (2.0 * j[2]).atan2(j[0] - j[1])).to_degrees().rem_euclid(BINS as f64);
                let bin = (deg as usize).min(BINS - 1);
                out.bins[bin][0] += weight;
                out.bins[bin][1] += weight * (deg - bin as f64 - 0.5);
            }
        }
    }
    out
}
