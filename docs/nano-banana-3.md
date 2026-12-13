# Nano Banana 3

Google's image model released December 2026 (`gemini-nano-banana-3` on the Gemini API,
`google/nano-banana-3` on Replicate). Researched 2026-12-08 for comics and comic-style
videos. Steps 1 to 3 of the [Plan for imgen](#plan-for-imgen) are done (Replicate alias, Gemini backend, operations); cache and batch are not.

## Outcome

- **Replicate has it, but only the basics:** prompt, reference images, aspect ratio,
  resolution up to 8K, transparent background (also for cutting a subject out of an
  input), thinking level. That covers generating panels, keeping characters, rendering
  text, prompt edits and transparent cutouts.
- **The new comic-relevant tools are Gemini API only:** layer decomposition (one panel
  becomes background + figure layers), hard mask edits, layered SVG with editable text,
  upscale-only, depth / normal / segmentation maps, multi-turn editing, Google Search
  grounding, video as input, and the Batch API at half price. Replicate returns one image
  URL per run, so multi-layer output cannot come through it.
- **Price on Gemini:** 1K $0.0336, 2K $0.0504, 4K $0.113, 8K $0.34 per image; batch is
  half (1K $0.0168). No free tier. The $10/month Google Cloud credit from Google AI Pro
  pays for about 300 standard or 600 batch 1K images. Replicate bills per image by
  resolution; its price was not published on the model page on 2026-12-08.
- **Verdict:** add a Gemini backend to imgen for Nano Banana 3, keep Replicate for the
  other models. The Replicate alias is a one-line quick win for plain generation.

## What it does, and what it gives comics

| Capability | Gemini API | Replicate | Use for comics and comic videos |
| --- | --- | --- | --- |
| Text-to-image, 1K / 2K / 4K / 8K | yes | yes (`resolution`) | Panels; 4K/8K for print. |
| Up to 14 reference images: **4 characters** + 10 objects | yes | `image_input` (limit not stated) | Character model sheets as refs keep faces, outfits and props across panels. |
| Prompt editing of an input image | yes | yes | Fix a pose, change an expression, recolour by hex code. |
| Text rendering, font by name, translating text in an image | yes | yes | Signs and titles. Czech is not on the best-supported language list: letter Czech dialogue in code/SVG, not in the image. |
| Native transparent PNG (`background: transparent`) | yes | `transparent_background` | Generate a figure or prop already cut out; soft edges (hair, smoke) stay partly transparent. Could replace a separate background-removal step. |
| Object segmentation (cut one or more subjects out of a scene) | yes, several objects per call | yes, one prompt-described subject | Pull the moving figure out of a finished panel. |
| **Layer decomposition** into 3 to 6 full-canvas PNG layers | yes | no | Layer 0 is the background with figures removed and inpainted; layers 1 to N are each figure at its exact position. This is the "inpainted background + one figure animated on top" setup in one call, and gives parallax layers for pans. |
| **Hard mask editing** (binary PNG mask, only white area changes) | yes | no | Redo a face or hand inside a panel without the rest drifting. |
| **Layered SVG** (`task: svg_layering`), editable `<text>` and `<g>` groups, plus PNG preview | yes | no | Speech bubbles and captions as live text; vector groups as a starting point for SVG figure animation. Quality for painted styles untested. |
| **Upscale only** (`task: upscale`) to 2K / 4K / 8K, 1 to 14 images | yes | no (only via `resolution` at generation) | Draft at 1K, upscale the keepers for print or 4K video. 8K needs a 2K input. |
| Depth, surface-normal and instance-segmentation maps | yes | no | Depth map of a panel for 2.5D camera moves. |
| Multi-turn editing (`previous_interaction_id`) | yes | no | Iterate on a panel while the composition stays. |
| Video as input | yes | no | Thumbnails and posters from a finished video. |
| Google Search grounding | yes | no | Real buildings and places (no real people from search). |
| Thinking level | minimal / medium (default) / high | minimal / high | `minimal` for drafts, `high` for dense layouts and layer splits. |
| Aspect ratios | 1:1, 2:3, 3:2, 3:4, 4:3, 4:5, 5:4, 9:16, 16:9, 21:9, 1:4, 4:1, 1:8, 8:1 | the first ten + `match_input_image` | 21:9 for cinematic frames, 1:4 / 1:8 for tall strips. |
| Batch API (half price, async, results within 24 h) | yes | no | Bulk panels nobody waits for. |

All outputs carry a SynthID watermark and C2PA Content Credentials.

## Gemini API notes

- Endpoint: `POST https://generativelanguage.googleapis.com/v1beta/interactions`,
  header `x-goog-api-key: $GEMINI_API_KEY`. Python SDK: `google-genai`,
  `genai.Client(http_options={"api_version": "v1beta"})`, then
  `client.interactions.create(...)`. Layers, segmentation, masks, upscale and SVG need
  `v1beta`. Google recommends the Interactions API over `generateContent` for this model.
- Request: `model`, `input` (a string, or a list of `{"type": "text"}` /
  `{"type": "image", "mime_type", "data": <base64>}` parts), `generation_config`
  (`thinking_level`, `image_config.task`), `response_format` (`type: "image"`,
  `aspect_ratio`, `image_size`, `mime_type`, `background`).
- Every REST example sends the header `Api-Revision: 2026-05-20`. There is no seed.
- Response: images are in `steps[]` where `type == "model_output"`, each `content` item
  with `type == "image"` and base64 `data`. Layer decomposition returns several images
  in order (layer 0 first); SVG returns an `image/svg+xml` item plus a PNG preview.
- Masks: tag the base image with
  `annotations: [{"type": "image_metadata", "reference_type": "base_image"}]` and the
  same-size binary PNG with `reference_type: "mask"`.
- `background: "transparent"` with `mime_type: "image/jpeg"` is a 400. For layers, leave
  `background` unset and set `mime_type: "image/png"` so layer 0 is PNG too.
- Upscale takes images only (any text is a 400) and no `aspect_ratio`.
- Layer splits and 4K/8K at `high` thinking can take minutes: client timeout 300 s+.
- Do not send `max_output_tokens`; `temperature` / `top_p` do nothing for images.
- Layers have no `task`: the prompt asks for them. Output is 3 to 6 full-canvas RGBA
  PNGs, same size as the input, element at its original position, nothing cropped;
  layer 0 the inpainted background, then the elements in z-order. No names, boxes or
  other metadata. Lettering comes back as pixels; use `svg_layering` for live text.
- Layer tips from the docs: pass the source aspect ratio, name each element to separate
  ("background, main character, prop, title lettering"), and say not to re-center or
  crop. Layer 0 is regenerated over the whole frame, so blend it only inside a dilated
  mask of the foreground if untouched pixels must stay exact.
- Paid tier only. Paid-tier prompts are not used to improve Google's models.

## Plan for imgen

1. **Replicate alias** (done) `nano-banana-3` -> `google/nano-banana-3`: refs as
   `image_input`, `output_format: png` by default (Replicate defaults to jpg, and on 2026-12-12 sent
   JPEG bytes at a `.png` URL even for `png`; imgen converts any non-PNG output).
   `resolution`, `transparent_background` and `thinking_level` go through `options`.
   `price` is Gemini's 1K list price ($0.0336) until Replicate publishes its own.
2. **Gemini backend** (done) next to the Replicate one, chosen per model
   (`gemini:nano-banana-3`, `Model.backend == "gemini"`), key from `GEMINI_API_KEY`.
   httpx against the REST endpoint keeps the dependency list as it is.
3. **Operations beyond one image** (done, `imgen.gemini`), each returning PNGs:
   `layers(image, elements=[...])`, `segment(image, subjects=[...])`,
   `edit_masked(image, mask, prompt)`, `upscale(images, size)`, `svg(prompt)`.
4. **Cache key** gains resolution, background, task and thinking level; entries hold
   several outputs for layers.
5. **Batch mode** for bulk generation later.

Open questions:

- Replicate's price per resolution for `google/nano-banana-3`.
- How well layer decomposition holds a painted comic style and hand-drawn outlines.
- Whether layered SVG output is clean enough to animate a figure, or only good for text.

## Sources

- [Google blog announcement](https://blog.google/innovation-and-ai/models-and-research/gemini-models/nano-banana-3/)
- [DeepMind model page](https://deepmind.google/models/nano-banana/nano-banana-3/)
- [Gemini API model page and pricing](https://aistudio.google.com/docs/models/gemini-nano-banana-3)
- [Gemini API image generation guide](https://aistudio.google.com/docs/image-generation)
- [Replicate model](https://replicate.com/google/nano-banana-3) (inputs from its `llms.txt`)
