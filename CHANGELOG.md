# Changelog

## Unreleased

- Gemini API backend for Nano Banana 3 (`model="gemini:nano-banana-3"`, `GEMINI_API_KEY`), plain httpx against the Interactions API. `imgen.gemini` adds `layers`, `segment`, `edit_masked`, `upscale` and `svg`. `Model` gains a `backend` field.
- Predictions go through Replicate's HTTP API with httpx; the `replicate` dependency is gone. replicate 1.0.7 rejected the API's `"version": null` for official models (nano-banana etc.), so every `generate` failed with `none is not an allowed value`.
