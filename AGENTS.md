# Agents

Follow [CLAUDE.md](CLAUDE.md). It is the rulebook for every agent in this repo, Claude or not, and
[docs/decisions.md](docs/decisions.md) wins over any other doc where they disagree.

The five rules that matter most:

1. **Mac-first, local-first:** everything runs on the M5 Max (128 GB); no CUDA-only dependency.
2. **GPL-3.0-or-later:** only GPL-compatible code, nothing non-commercial in the build, restrictive model weights (Tencent Hunyuan, Meta DINOv3) only as a documented opt-in in NOTICE.
3. **UI parts:** bencho MCP first (`search_blocks` + `get_block`), everything converted to `@ui-sdk/react`; no shadcn, Base UI or Astryx.
4. **PSX look:** judge in the PSX look under several lights with nearest filtering; faceting, dither and colour depth are tunable settings.
5. **Prove on one asset:** each piece of work shows before/after renders on the hen; no calendar-time estimates, name the work instead.
