//! Run the MikkTSpace port on raw little-endian `f32` corners, to compare it with the C library.
//!
//! `mikk_dump in.f32 out.f32`: input is 8 floats per corner (position, normal, uv), output is 4.
use std::{env, fs};

fn main() {
    let a: Vec<String> = env::args().collect();
    let raw = fs::read(&a[1]).expect("read input");
    let f: Vec<f32> = raw.chunks_exact(4).map(|b| f32::from_le_bytes([b[0], b[1], b[2], b[3]])).collect();
    let p: Vec<_> = f.chunks_exact(8).map(|c| [c[0], c[1], c[2]]).collect();
    let n: Vec<_> = f.chunks_exact(8).map(|c| [c[3], c[4], c[5]]).collect();
    let t: Vec<_> = f.chunks_exact(8).map(|c| [c[6], c[7]]).collect();
    let out = sculta_core::bake::mikktspace::corner_tangents(&p, &n, &t).expect("whole triangles");
    fs::write(&a[2], out.iter().flatten().flat_map(|x| x.to_le_bytes()).collect::<Vec<u8>>()).expect("write output");
}
