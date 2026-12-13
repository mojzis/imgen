# imgen

Small shared library for generating images through Replicate and Google's Gemini API.

## Install

Not on PyPI — install a tagged release from GitHub:

```
uv add git+https://github.com/mojzis/imgen --tag vX.Y.Z
```

PEP 723 script: `"imgen @ git+https://github.com/mojzis/imgen@vX.Y.Z"`.

Set `REPLICATE_API_TOKEN` (Replicate models) and/or `GEMINI_API_KEY` (Gemini models) in
the environment or a `.env` in the working directory.

## Usage

### One image

```python
from pathlib import Path

from imgen import generate, generate_to

png = generate("a cat on a mat", model="nano-banana", aspect="3:2")

# writes cat.png + cat.prompt.txt (model, aspect, refs, seed, prompt); skips if it exists
generate_to(
    Path("out/cat.png"), "a cat on a mat", refs=[Path("refs/cat.png")], force=False
)
```

Models: `nano-banana` (default), `nano-banana-3`, `seedream`, `flux`, `imagen-3`,
`sdxl-lineart`, or any Replicate ref. Aliases resolve to full ids; unknown refs get the
`image_input` shape. Output is always PNG: other formats are converted (nano-banana-3
sends JPEG even when asked for png). `nano-banana-3`'s `resolution`,
`transparent_background` and `thinking_level` go through `options`.
`price(model)` gives the USD list price per image. `options={...}` merges model-specific
knobs into the shaped input.

### Gemini API (Nano Banana 3)

`model="gemini:nano-banana-3"` runs Nano Banana 3 through Google's Interactions API
instead of Replicate (needs `GEMINI_API_KEY`, paid tier). `generate`, `generate_to` and
`Cache` work as for other models; refs go in as image parts and there is no `seed`.
`options` merge into the nested request blocks, for example
`{"response_format": {"image_size": "4K"}, "generation_config": {"thinking_level": "high"}}`.

The operations Replicate does not offer live in `imgen.gemini` and return PNG bytes:

```python
from imgen import gemini

# 3 to 6 full-canvas RGBA PNGs, same size as the input, in order:
# [0] background with the elements removed and inpainted, then one per element
bg, boy, dog = gemini.layers(Path("panel.png"), ["the boy", "the dog"], aspect="4:3")

cutouts = gemini.segment(Path("panel.png"), ["the cat", "the lantern"])  # transparent
fixed = gemini.edit_masked(Path("panel.png"), Path("mask.png"), "make him smile")
big = gemini.upscale([Path("panel.png")], size="4K")  # 2K / 4K / 8K, one per input
art = gemini.svg("speech bubble saying Hello", aspect="3:4")  # art.svg, art.preview
```

Layers carry no names or boxes: which is which comes from the order you asked for.
Calls can take minutes (timeout 360 s). Images can be paths or bytes.

### Styles and templates

```python
from imgen import load_styles, compose, render_file

styles = load_styles(Path("styles.yaml"))  # id -> Style
prompt = compose(styles["storybook"], "St. Wenceslas feeding the poor", ["No halo."])
prompt = render_file(Path("prompts/word.txt"), word="apple")
```

`styles.yaml` entries: `style`, `palette`, `mood`, `negative`, `aspect_ratio`, optional
`coloring` and `model`. A single-style `theme.yaml` loads with `load_style`.

### Cache

```python
from imgen import Cache

cache = Cache(Path("cache"))
entry = cache.generate(
    prompt,
    aspect=style.aspect_ratio,
    tags=["vaclav"],
    template="saint",
    vars={"name": "Vaclav"},
)
entry.png  # cache/<key>.png, raw model output
entry.meta_path  # cache/<key>.json: model, prompt, aspect, refs, seed, ts, price, tags, template, vars
cache.latest("vaclav")  # newest entry with that tag
cache.lookup(prompt, aspect="1:1")  # exact-input hit without generating
```

Key = sha of (model, prompt, aspect, refs contents, seed). `force=True` regenerates.
Post-processing (coloring, background cleanup, composition) stays in the consumer.

## Docs

- [Nano Banana 3](docs/nano-banana-3.md): capabilities for comics, Gemini API vs Replicate, plan, how layers come back.
