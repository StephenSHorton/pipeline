"""The sampling schedule lightx2v's Lightning LoRAs were distilled with, as an mflux scheduler.

Ported by reading and re-writing pipeline-legacy:scripts/flat2d/turbo.py (the Lightning class only).

lightx2v Qwen-Image-Lightning's scheduler config is FlowMatchEuler with use_dynamic_shifting, base_shift = max_shift =
log(3) and time_shift_type exponential, so every resolution gets the same shift mu = log(3) on a linspace
(1 .. 1/N), with no terminal stretch, then a final 0. mflux imports a scheduler by its dotted path; the drawer passes
"concept_schedule.Lightning" (this folder is on sys.path when run.py runs).
"""
from __future__ import annotations

LIGHTNING_SHIFT = 3.0


def lightning_sigmas(steps: int, shift: float = LIGHTNING_SHIFT) -> list[float]:
    nodes = [1.0 - i * (1.0 - 1.0 / steps) / max(steps - 1, 1) for i in range(steps)]
    return [shift * s / (1.0 + (shift - 1.0) * s) for s in nodes] + [0.0]


try:
    import mlx.core as mx
    from mflux.models.common.schedulers.base_scheduler import BaseScheduler
except ImportError:  # no mflux (the test Python): the class is never asked for
    Lightning = None
else:

    class Lightning(BaseScheduler):
        """Lightning's own schedule for any step count (the LoRA is made for 4 or 8)."""

        def __init__(self, config):
            self.config = config
            self._sigmas = mx.array(lightning_sigmas(config.num_inference_steps), dtype=mx.float32)
            self._timesteps = mx.arange(config.num_inference_steps, dtype=mx.float32)

        @property
        def sigmas(self):
            return self._sigmas

        @property
        def timesteps(self):
            return self._timesteps

        def step(self, noise, timestep: int, latents, **kwargs):
            dt = (self._sigmas[timestep + 1] - self._sigmas[timestep]).astype(latents.dtype)
            return latents + noise.astype(latents.dtype) * dt
