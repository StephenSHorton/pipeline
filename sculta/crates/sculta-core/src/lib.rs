//! sculta-core: Headless, transactional, agent-native 3D polyhedral modeling kernel.
//!
//! Designed around:
//! - Double-precision polyhedral meshes with persistent topological lineage/tags
//! - Semantic & geometric selectors (zero reliance on fragile integer indices)
//! - Tolerance-guided BVH-localized CSG booleans with coplanar tie-breaking, repair, and perturbation retry
//! - Catmull-Clark subdivision, polyhedral bevel, extrude, inset, revolve, sweep, shell, solidify, deformers
//! - Copy-on-write (Arc) transactional snapshots/rollback and automatic topological invariants
//! - Compact (~100-token) spatial/topological observation & delta channel
//! - Native binary GLB (glTF 2.0 Y-up), analytic B-Rep STEP AP214, 3MF, OBJ, and binary STL export
//! - A scene-level model length unit (default metre) that unit-aware exporters (3MF, STEP, GLB) honour

pub mod analytic;
pub mod bake;
pub mod cap_paint;
pub mod boolean;
#[doc(hidden)]
pub mod bvh4;
mod cdt;
#[cfg(test)]
mod fork_tests;
pub mod curves;
pub mod deform;
pub mod export;
pub mod export_opts;
pub mod features;
pub mod fs_roots;
pub mod import;
pub mod instancing;
pub mod invariants;
pub mod math;
pub mod mesh;
pub mod ops;
pub mod primitives;
pub mod reduce;
pub mod remesh;
pub mod render;
pub mod scene;
pub mod selector;
pub(crate) mod simd;
pub mod spatial;
pub mod step_brep;
pub mod units;
pub mod texel_uv;
pub mod uv;
pub mod uv_policy;

/// How many threads a long pass may use: the processor's, or `SCULTA_THREADS` when that is set to fewer. No result depends on it.
pub(crate) fn threads() -> usize {
    if cfg!(target_arch = "wasm32") {
        return 1;
    }
    let all = std::thread::available_parallelism().map_or(1, usize::from);
    let most = std::env::var("SCULTA_THREADS").ok().and_then(|v| v.parse().ok()).unwrap_or(all);
    most.clamp(1, all)
}

pub use analytic::{AnalyticSurface, SurfaceRef, MIN_ANALYTIC_CURVED_SEGS};
pub use export_opts::{ExportSettings, GlbOptions};
pub use features::{CylindricalFeature, MeshFeatures, PlanarRegion, WallThicknessReport};
pub use invariants::{LintFinding, LintOptions, LintProfile, LintReport, LintSeverity, MeshInvariants};
pub use mesh::{DecalAnchor, Face, LineageId, Material, Pivot, PolyMesh, Tag, TangentMode, Texture};
pub use scene::{Observation, Scene, SceneError};
pub use selector::{EdgeSelector, FaceSelector};
pub use spatial::{ClearanceReport, ContactKind, PartContact, SectionReport};
pub use units::Unit;
