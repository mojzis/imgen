"""Gemini API backend: Nano Banana 3 through Google's Interactions API.

Replicate exposes only the basics of Nano Banana 3. Layer decomposition, mask edits,
layered SVG, upscale-only and multi-object cutouts need this API. Plain REST through
httpx, no SDK. See ``docs/nano-banana-3.md``.
"""

from __future__ import annotations

import base64
import io
import os
import pathlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import httpx
from dotenv import find_dotenv, load_dotenv
from PIL import Image

from imgen.errors import GenerationError

KEY_VAR = "GEMINI_API_KEY"
API = "https://generativelanguage.googleapis.com/v1beta/interactions"
# The docs pin this revision in every REST example.
API_REVISION = "2026-05-20"
MODEL_ID = "gemini-nano-banana-3"
# Layer splits and 4K/8K at high thinking take minutes; the docs ask for 300 s+.
TIMEOUT = 360
SVG_MIME = "image/svg+xml"

ImageIn = pathlib.Path | bytes
"""An input image: a file, or image bytes already in memory."""


def have_key() -> bool:
    """True when a Gemini API key is set, loading ``.env`` from the cwd first."""
    if not os.getenv(KEY_VAR):
        load_dotenv(find_dotenv(usecwd=True))
    return bool(os.getenv(KEY_VAR))


@dataclass(frozen=True)
class Part:
    """One output block: its MIME type and raw bytes."""

    mime: str
    data: bytes


def _mime_of(blob: bytes) -> str:
    try:
        with Image.open(io.BytesIO(blob)) as img:
            fmt = img.format
    except OSError as e:
        raise GenerationError(f"input is not an image: {e}") from e
    return Image.MIME.get(fmt or "", "image/png")


def image_part(image: ImageIn, reference_type: str | None = None) -> dict[str, Any]:
    """An ``input`` block for an image; ``reference_type`` tags base image / mask."""
    blob = image.read_bytes() if isinstance(image, pathlib.Path) else image
    part: dict[str, Any] = {
        "type": "image",
        "mime_type": _mime_of(blob),
        "data": base64.b64encode(blob).decode(),
    }
    if reference_type:
        part["annotations"] = [
            {"type": "image_metadata", "reference_type": reference_type}
        ]
    return part


def text_part(text: str) -> dict[str, Any]:
    return {"type": "text", "text": text}


def _post(body: dict[str, Any]) -> dict[str, Any]:
    if not have_key():
        raise GenerationError(f"{KEY_VAR} is not set (put it in .env)")
    headers = {"x-goog-api-key": os.environ[KEY_VAR], "Api-Revision": API_REVISION}
    try:
        resp = httpx.post(API, json=body, headers=headers, timeout=TIMEOUT)
    except httpx.HTTPError as e:
        raise GenerationError(f"Gemini request failed: {e}") from e
    if resp.is_error:
        raise GenerationError(f"Gemini answered {resp.status_code}: {resp.text}")
    return resp.json()


_post_json = _post  # indirection so tests can swap the network call


def parts(reply: dict[str, Any]) -> list[Part]:
    """Image blocks of every ``model_output`` step, in the order the model sent them."""
    found = [
        Part(c.get("mime_type", "image/png"), base64.b64decode(c["data"]))
        for step in reply.get("steps", [])
        if step.get("type") == "model_output"
        for c in step.get("content", [])
        if c.get("type") == "image" and c.get("data")
    ]
    if not found:
        raise GenerationError(f"Gemini returned no image: {reply}")
    return found


def interact(model_id: str, *, input: dict[str, Any]) -> list[Part]:
    """Run one interaction (``input`` is the body without ``model``)."""
    return parts(_post_json({"model": model_id, **input}))


def _response_format(
    *,
    aspect: str | None = None,
    size: str | None = None,
    background: str | None = None,
) -> dict[str, Any]:
    fmt: dict[str, Any] = {"type": "image", "mime_type": "image/png"}
    if aspect:
        fmt["aspect_ratio"] = aspect
    if size:
        fmt["image_size"] = size
    if background:
        fmt["background"] = background
    return fmt


def shape_gemini(
    prompt: str, aspect: str, refs: Sequence[pathlib.Path], seed: int | None
) -> dict[str, Any]:
    """Interactions body for plain generation: refs first, then the prompt, png out.

    The API has no seed, so one is refused rather than silently dropped.
    """
    if seed is not None:
        raise GenerationError("the Gemini API takes no seed; leave seed=None")
    return {
        "input": [*(image_part(p) for p in refs), text_part(prompt)],
        "response_format": _response_format(aspect=aspect),
    }


def pngs(got: list[Part]) -> list[bytes]:
    """The raster images of a reply (drops an SVG block)."""
    return [p.data for p in got if p.mime != SVG_MIME]


def _config(thinking: str | None, task: str | None = None) -> dict[str, Any]:
    cfg: dict[str, Any] = {}
    if thinking:
        cfg["thinking_level"] = thinking
    if task:
        cfg["image_config"] = {"task": task}
    return cfg


# The model returns 3 to 6 layers: the background plus 2 to 5 elements.
MIN_ELEMENTS, MAX_ELEMENTS = 2, 5
LAYERS_PROMPT = (
    "Decompose this image into {n} separate full-canvas registered layers. Keep every "
    "element at its EXACT original pixel coordinates and scale; do not re-center, "
    "enlarge or crop any layer. Layer 1: the background, with every foreground "
    "element listed below removed and the gaps inpainted. {items} Each foreground "
    "layer is that element alone on a transparent background."
)


def layers(
    image: ImageIn,
    elements: Sequence[str],
    *,
    aspect: str,
    size: str = "2K",
    thinking: str = "high",
) -> list[bytes]:
    """Split a picture into layers: ``[background, *elements]`` as full-canvas PNGs.

    Layer 0 is the background with the elements removed and inpainted; layer *i* is
    ``elements[i-1]`` on transparency at its original position. The model returns 3
    to 6 layers in total, so pass 2 to 5 elements. Pass the source ``aspect``.
    """
    if not MIN_ELEMENTS <= len(elements) <= MAX_ELEMENTS:
        raise GenerationError(
            f"layers takes {MIN_ELEMENTS} to {MAX_ELEMENTS} elements, "
            f"got {len(elements)}"
        )
    items = " ".join(f"Layer {i}: {e}." for i, e in enumerate(elements, start=2))
    prompt = LAYERS_PROMPT.format(n=len(elements) + 1, items=items)
    body = {
        "input": [image_part(image), text_part(prompt)],
        "generation_config": _config(thinking),
        "response_format": _response_format(aspect=aspect, size=size),
    }
    return pngs(interact(MODEL_ID, input=body))


SEGMENT_PROMPT = (
    "Cut out {what} from this image, each as its own image on a transparent "
    "background. Keep the original position, scale, lighting and edge detail; "
    "remove everything else, shadows and background included."
)


def segment(
    image: ImageIn,
    subjects: Sequence[str],
    *,
    size: str = "2K",
    thinking: str | None = None,
) -> list[bytes]:
    """Transparent RGBA cutouts of the named subjects, one PNG per subject returned."""
    prompt = SEGMENT_PROMPT.format(what="; ".join(subjects))
    body = {
        "input": [image_part(image), text_part(prompt)],
        "generation_config": _config(thinking),
        "response_format": _response_format(size=size, background="transparent"),
    }
    return pngs(interact(MODEL_ID, input=body))


def edit_masked(
    image: ImageIn,
    mask: ImageIn,
    prompt: str,
    *,
    size: str = "2K",
    thinking: str = "medium",
) -> bytes:
    """Edit only the white area of ``mask`` (a same-size binary PNG); black stays."""
    body = {
        "input": [
            image_part(image, "base_image"),
            image_part(mask, "mask"),
            text_part(prompt),
        ],
        "generation_config": _config(thinking),
        "response_format": _response_format(size=size),
    }
    return pngs(interact(MODEL_ID, input=body))[-1]


def upscale(images: Sequence[ImageIn], *, size: str = "4K") -> list[bytes]:
    """Upscale 1 to 14 images to ``2K`` / ``4K`` / ``8K``; one PNG per input, in order.

    8K needs a 2K input.
    """
    body = {
        "input": [image_part(i) for i in images],
        "generation_config": _config(None, "upscale"),
        "response_format": _response_format(size=size),
    }
    return pngs(interact(MODEL_ID, input=body))


@dataclass(frozen=True)
class Svg:
    """Layered SVG with editable ``<text>`` and ``<g>`` groups, plus a PNG preview."""

    svg: str
    preview: bytes | None


def svg(
    prompt: str,
    *,
    aspect: str = "1:1",
    size: str = "2K",
    thinking: str = "medium",
) -> Svg:
    """Generate a layered SVG (``svg_layering`` task)."""
    body = {
        "input": prompt,
        "response_modalities": ["text", "image"],
        "generation_config": _config(thinking, "svg_layering"),
        "response_format": {
            "type": "image",
            "aspect_ratio": aspect,
            "image_size": size,
        },
    }
    got = interact(MODEL_ID, input=body)
    vector = next((p for p in got if "svg" in p.mime), None)
    if vector is None:
        raise GenerationError("Gemini returned no SVG")
    preview = next((p.data for p in got if "svg" not in p.mime), None)
    return Svg(vector.data.decode(), preview)
