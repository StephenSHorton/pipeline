"""The drawers: Qwen-Image-2512 (words) and Qwen-Image-Edit-2511 (a picture), each with lightx2v's 8-step Lightning
LoRA at CFG 1 through mflux; and a stub for tests (CONCEPT_DRAWER=stub). One drawer per process.

Ported by reading and re-writing pipeline-legacy:scripts/flat2d/optional.py (build_qwen2512, build_qwen_edit,
_qwen_cfg1, _qwen_edit_cfg1, _cap_mlx_cache, _release, _stub_sheet).

The two sampling loops (_txt2img_cfg1, _edit_cfg1) are adapted from mflux's QwenImage.generate_image and
QwenImageEdit.generate_image (mflux 0.23.0, https://github.com/filipstrand/mflux), under this notice:

    MIT License

    Copyright (c) 2026 Filip Strand

    Permission is hereby granted, free of charge, to any person obtaining a copy
    of this software and associated documentation files (the "Software"), to deal
    in the Software without restriction, including without limitation the rights
    to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
    copies of the Software, and to permit persons to whom the Software is
    furnished to do so, subject to the following conditions:

    The above copyright notice and this permission notice shall be included in all
    copies or substantial portions of the Software.

    THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
    IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
    FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
    AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
    LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
    OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
    SOFTWARE.

At guidance 1 mflux's guided noise equals the positive pass exactly, so its negative pass is left out: one
transformer pass a step, same latents, same decode.

Weights come only from local folders (generator.md 7.2): QWEN_IMAGE + QWEN_IMAGE_LORA for words, QWEN_EDIT +
QWEN_EDIT_LORA for a picture. Nothing is downloaded (HF_HUB_OFFLINE=1). The first run quantizes the bf16 weights to
8 bits and saves them once into $PIPELINE_Q8/<folder>-q8/; later runs load that copy (seconds, not minutes).
Without PIPELINE_Q8 the weights are quantized in memory every run.
"""
from __future__ import annotations

import os
import shutil
import time
import traceback
from pathlib import Path
from typing import Callable

STEPS = 8
SCHEDULER = "concept_schedule.Lightning"
MLX_CACHE_GB = 4.0  # MLX keeps freed buffers up to the memory limit by default (legacy saw ~44 GiB beside 22 GiB)

# model id (stages/models.json) -> (env for the base folder, env for the LoRA file, q8 folder name, saved subdirs)
MODELS = {
    "qwen-image-2512": ("QWEN_IMAGE", "QWEN_IMAGE_LORA", "qwen-image-2512", ("transformer", "text_encoder", "vae")),
    "qwen-image-edit-2511": ("QWEN_EDIT", "QWEN_EDIT_LORA", "qwen-image-edit-2511",
                             ("transformer", "text_encoder", "vae", "tokenizer")),
}

Progress = Callable[[float, str], None]


class DrawerError(RuntimeError):
    """A drawer that cannot run (no weights, no mflux). run.py exits non-zero with the message."""


def model_for(picture: bool) -> str:
    return "qwen-image-edit-2511" if picture else "qwen-image-2512"


def lora_name(model: str) -> str:
    env = os.environ.get(MODELS[model][1]) or ""
    return Path(env).name if env else ""


# ---------------------------------------------------------------- the stub (tests)

def _stub_colour(seed: int) -> tuple[int, int, int]:
    return (60 + seed * 37 % 140, 40 + seed * 53 % 120, 30 + seed * 71 % 100)


def stub_sheet(seed: int, size: int, background: tuple[int, int, int], flaw: str = "") -> "Image.Image":
    """A known synthetic sheet on the asked-for ground: front | right | back | left, row by row, one creature-ish
    shape per panel (head toward the RIGHT edge in the right panel, the LEFT in the left one). flaw breaks one
    check on purpose: 'empty:<view>', 'small:<view>', 'pieces:<view>', 'colour:<view>', 'side' (left drawn
    head-on), 'same' (left drawn facing right, like the right view), 'touch' (the views run into each other across the grid lines)."""
    from PIL import Image, ImageDraw

    from sheet_prompt import PANELS

    im = Image.new("RGB", (size, size), background)
    d = ImageDraw.Draw(im)
    cw = ch = size // 2
    colour = _stub_colour(seed)
    kind, _, target = flaw.partition(":")
    for i, pid in enumerate(PANELS):
        ox, oy = (i % 2) * cw, (i // 2) * ch
        cx, cy = ox + cw // 2, oy + ch // 2
        if kind == "empty" and target == pid:
            continue
        scale = 0.4 if kind == "small" and target == pid else 1.0
        bh = int(ch * 0.55 * scale)
        fill = (230, 40, 40) if kind == "colour" and target == pid else colour
        side = pid in ("right", "left") and not (kind == "side" and pid == "left")
        bw = int(cw * (0.3 if side else 0.18) * scale)
        if kind == "touch":
            bw = cw // 2 + 4
        r = int(bh * 0.3)
        d.ellipse((cx - bw, cy - bh // 2, cx + bw, cy + bh // 2), fill=fill)
        head_right = pid == "right" or (kind == "same" and pid == "left")
        hx = cx + bw - r if (side and head_right) else cx - bw + r if side else cx
        d.ellipse((hx - r, cy - bh // 2 - r, hx + r, cy - bh // 2 + r), fill=fill)
        d.rectangle((cx - 6, cy + bh // 2 - 2, cx + 6, cy + bh // 2 + int(bh * 0.2)), fill=fill)
        if kind == "pieces" and target == pid:
            d.ellipse((ox + 4, cy - 34, ox + 72, cy + 34), fill=fill)  # a second subject beside the first
    return im


def stub_draw(prompt: str, seed: int, size: int, background: tuple[int, int, int], reference: Path | None,
              attempt: int, progress: Progress) -> "Image.Image":
    """CONCEPT_DRAWER=stub. CONCEPT_STUB_FLAW names a flaw (see stub_sheet); CONCEPT_STUB_FLAW_TRIES (default: all)
    is how many attempts carry it, so a redraw can come back clean."""
    flaw = os.environ.get("CONCEPT_STUB_FLAW") or ""
    tries = os.environ.get("CONCEPT_STUB_FLAW_TRIES")
    if tries is not None and attempt >= int(tries):
        flaw = ""
    for t in range(STEPS):
        progress((t + 1) / STEPS, "Drawing four views")
    return stub_sheet(seed, size, background, flaw)


# ---------------------------------------------------------------- the Qwen drawers (mflux)

def _paths(model: str) -> tuple[Path, Path]:
    base_env, lora_env, _, _ = MODELS[model]
    base, lora = os.environ.get(base_env), os.environ.get(lora_env)
    if not base or not Path(base).is_dir():
        raise DrawerError(f"{base_env} is not set to the {model} folder (Settings: Models)")
    if not lora or not Path(lora).is_file():
        raise DrawerError(f"{lora_env} is not set to the Lightning LoRA file for {model}")
    return Path(base), Path(lora)


def _saved(model: str) -> Path | None:
    root = os.environ.get("PIPELINE_Q8")
    if not root:
        return None
    return Path(root) / f"{MODELS[model][2]}-q8"


def _complete(path: Path | None, model: str) -> bool:
    return bool(path) and all((path / d).is_dir() for d in MODELS[model][3])


def _cap_mlx_cache() -> None:
    import mlx.core as mx

    try:
        gb = float(os.environ.get("CONCEPT_MLX_CACHE_GB") or MLX_CACHE_GB)
    except ValueError:
        gb = MLX_CACHE_GB
    mx.set_cache_limit(int(gb * 2**30))


def _free() -> None:
    import gc

    import mlx.core as mx

    gc.collect()
    mx.clear_cache()


def build(model: str, progress: Progress):
    """The mflux model with the Lightning LoRA, 8-bit. Saves the 8-bit base once (to a temporary folder renamed
    into place, so a crash never leaves a copy that looks complete)."""
    os.environ["HF_HUB_OFFLINE"] = "1"  # never download: weights come from the install record's folders
    try:
        if model == "qwen-image-edit-2511":
            from mflux.models.qwen.variants.edit.qwen_image_edit import QwenImageEdit as Cls
        else:
            from mflux.models.qwen.variants.txt2img.qwen_image import QwenImage as Cls
    except ImportError as e:
        raise DrawerError(f"mflux is not installed in this Python (bin/setup-concept): {e}") from None
    base, lora = _paths(model)
    _cap_mlx_cache()
    saved = _saved(model)
    if saved is not None and not _complete(saved, model):
        progress(0.0, "Saving an 8-bit copy of the drawing model (first run only)")
        tmp = saved.with_name(saved.name + ".part")
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.parent.mkdir(parents=True, exist_ok=True)
        m = Cls(quantize=8, model_path=str(base))
        m.save_model(str(tmp))
        del m
        _free()
        shutil.rmtree(saved, ignore_errors=True)
        tmp.rename(saved)
    # The LoRA is applied at run time, not baked: baked into the 8-bit weights only 64% of the Lightning update
    # survived the rounding (mflux's own warning on the first hen draw). That draw came back pink and washed out;
    # the reference's magenta key was cleaned in the same change, so which of the two fixed it is not separated.
    progress(0.0, "Loading the drawing model")
    if _complete(saved, model):
        return Cls(quantize=None, model_path=str(saved), lora_paths=[str(lora)], lora_scales=[1.0],
                   bake_lora=False)
    return Cls(quantize=8, model_path=str(base), lora_paths=[str(lora)], lora_scales=[1.0],
                   bake_lora=False)


def _txt2img_cfg1(model, seed: int, prompt: str, size: int, on_step: Callable[[int, int], None]):
    import mlx.core as mx
    from mflux.models.common.config.config import Config
    from mflux.models.common.latent_creator.latent_creator import Img2Img, LatentCreator
    from mflux.models.common.vae.vae_util import VAEUtil
    from mflux.models.qwen.latent_creator.qwen_latent_creator import QwenLatentCreator
    from mflux.models.qwen.model.qwen_text_encoder.qwen_prompt_encoder import QwenPromptEncoder
    from mflux.utils.image_util import ImageUtil

    config = Config(width=size, height=size, guidance=1.0, scheduler=SCHEDULER, model_config=model.model_config,
                    num_inference_steps=STEPS)
    latents = LatentCreator.create_for_txt2img_or_img2img(
        seed=seed, width=config.width, height=config.height,
        img2img=Img2Img(vae=model.vae, latent_creator=QwenLatentCreator, sigmas=config.scheduler.sigmas,
                        init_time_step=config.init_time_step, image_path=None, tiling_config=model.tiling_config))
    embeds, mask, _neg, _neg_mask = QwenPromptEncoder.encode_prompt(
        prompt=prompt, negative_prompt=None, prompt_cache=model.prompt_cache,
        qwen_tokenizer=model.tokenizers["qwen"], qwen_text_encoder=model.text_encoder)
    ctx = model.callbacks.start(seed=seed, prompt=prompt, config=config)
    ctx.before_loop(latents)
    for i, t in enumerate(config.time_steps):
        latents = config.scheduler.scale_model_input(latents, t)
        noise = model.transformer(t=t, config=config, hidden_states=latents, encoder_hidden_states=embeds,
                                  encoder_hidden_states_mask=mask)
        latents = config.scheduler.step(noise=noise, timestep=t, latents=latents)
        ctx.in_loop(t, latents)
        mx.eval(latents)
        on_step(i + 1, STEPS)
    ctx.after_loop(latents)
    latents = QwenLatentCreator.unpack_latents(latents=latents, height=config.height, width=config.width)
    decoded = VAEUtil.decode(vae=model.vae, latent=latents, tiling_config=model.tiling_config)
    return ImageUtil.to_image(decoded_latents=decoded, config=config, seed=seed, prompt=prompt,
                              quantization=model.bits, lora_paths=model.lora_paths, lora_scales=model.lora_scales,
                              image_path=None, image_strength=None,
                              generation_time=config.time_steps.format_dict["elapsed"])


def _edit_cfg1(model, seed: int, prompt: str, reference: str, size: int, on_step: Callable[[int, int], None]):
    import mlx.core as mx
    from mflux.models.common.vae.vae_util import VAEUtil
    from mflux.models.qwen.latent_creator.qwen_latent_creator import QwenLatentCreator
    from mflux.models.qwen.variants.edit.qwen_edit_util import QwenEditUtil
    from mflux.utils.image_util import ImageUtil

    paths = [str(reference)]
    config, vl_w, vl_h, vae_w, vae_h = model._compute_dimensions(
        width=size, height=size, guidance=1.0, scheduler=SCHEDULER, image_path=None, image_paths=paths,
        num_inference_steps=STEPS)
    latents = QwenLatentCreator.create_noise(seed=seed, width=config.width, height=config.height)
    ids, mask, pixels, grid = model.tokenizers["qwen_vl"].tokenize_with_image(prompt, paths, vl_width=vl_w,
                                                                             vl_height=vl_h)
    hidden = model.qwen_vl_encoder(input_ids=ids, attention_mask=mask, pixel_values=pixels, image_grid_thw=grid)
    embeds, embeds_mask = hidden[0].astype(mx.float16), hidden[1].astype(mx.float16)
    static, image_ids, cond_h, cond_w, _n = QwenEditUtil.create_image_conditioning_latents(
        vae=model.vae, width=vae_w, height=vae_h, image_paths=paths, tiling_config=model.tiling_config)
    ctx = model.callbacks.start(seed=seed, prompt=prompt, config=config)
    ctx.before_loop(latents)
    for i, t in enumerate(config.time_steps):
        noise = model.transformer(t=t, config=config, hidden_states=mx.concatenate([latents, static], axis=1),
                                  encoder_hidden_states=embeds, encoder_hidden_states_mask=embeds_mask,
                                  qwen_image_ids=image_ids, cond_image_grid=(1, cond_h, cond_w))[:, : latents.shape[1]]
        latents = config.scheduler.step(noise=noise, timestep=t, latents=latents)
        ctx.in_loop(t, latents)
        mx.eval(latents)
        on_step(i + 1, STEPS)
    ctx.after_loop(latents)
    latents = QwenLatentCreator.unpack_latents(latents=latents, height=config.height, width=config.width)
    decoded = VAEUtil.decode(vae=model.vae, latent=latents, tiling_config=model.tiling_config)
    return ImageUtil.to_image(decoded_latents=decoded, config=config, seed=seed, prompt=prompt,
                              quantization=model.bits, lora_paths=model.lora_paths, lora_scales=model.lora_scales,
                              image_path=None, image_strength=None, image_paths=paths,
                              generation_time=config.time_steps.format_dict["elapsed"])


class QwenDrawer:
    """Loads once, draws as many sheets as the redraws need, frees MLX's buffers after each."""

    def __init__(self, picture: bool, progress: Progress):
        self.id = model_for(picture)
        self.picture = picture
        self.progress = progress
        t0 = time.monotonic()
        self.model = build(self.id, progress)
        self.load_seconds = round(time.monotonic() - t0, 1)

    def draw(self, prompt: str, seed: int, size: int, background, reference: Path | None, attempt: int,
             progress: Progress):
        def on_step(i: int, n: int) -> None:
            progress(i / n, "Drawing four views")

        try:
            if self.picture:
                out = _edit_cfg1(self.model, seed, prompt, str(reference), size, on_step)
            else:
                out = _txt2img_cfg1(self.model, seed, prompt, size, on_step)
            return getattr(out, "image", out).convert("RGB")
        except BaseException as e:
            traceback.clear_frames(e.__traceback__)
            raise
        finally:
            cache = getattr(self.model, "prompt_cache", None)
            if isinstance(cache, dict):
                cache.clear()
            _free()


class StubDrawer:
    def __init__(self, picture: bool, progress: Progress):
        self.id = model_for(picture)
        self.picture = picture
        self.load_seconds = 0.0

    def draw(self, prompt, seed, size, background, reference, attempt, progress):
        return stub_draw(prompt, seed, size, background, reference, attempt, progress)


def drawer(picture: bool, progress: Progress):
    """CONCEPT_DRAWER=stub for tests; otherwise the Qwen drawer for the route."""
    if (os.environ.get("CONCEPT_DRAWER") or "").strip().lower() == "stub":
        return StubDrawer(picture, progress)
    return QwenDrawer(picture, progress)
