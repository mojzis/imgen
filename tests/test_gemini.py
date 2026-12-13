import base64
import io
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
from PIL import Image

import imgen.gemini as gem
from imgen import GenerationError, generate, resolve_model


def _png(color: tuple[int, int, int, int] = (255, 0, 0, 255)) -> bytes:
    buf = io.BytesIO()
    Image.new("RGBA", (4, 4), color).save(buf, "PNG")
    return buf.getvalue()


def _jpeg() -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (4, 4), (0, 0, 255)).save(buf, "JPEG")
    return buf.getvalue()


def _block(blob: bytes, mime: str = "image/png") -> dict[str, Any]:
    return {"type": "image", "mime_type": mime, "data": base64.b64encode(blob).decode()}


def _reply(*blocks: dict[str, Any]) -> dict[str, Any]:
    return {"steps": [{"type": "model_output", "content": list(blocks)}]}


@dataclass
class FakePost:
    """Stand-in for the Gemini HTTP call: records bodies, returns a canned reply."""

    reply: dict[str, Any] = field(default_factory=lambda: _reply(_block(_png())))
    bodies: list[dict[str, Any]] = field(default_factory=list)

    def __call__(self, body: dict[str, Any]) -> dict[str, Any]:
        self.bodies.append(body)
        return self.reply

    @property
    def body(self) -> dict[str, Any]:
        return self.bodies[-1]


@pytest.fixture
def post(monkeypatch: pytest.MonkeyPatch) -> FakePost:
    fake = FakePost()
    monkeypatch.setattr(gem, "_post_json", fake)
    monkeypatch.setenv("GEMINI_API_KEY", "g_test")
    return fake


def test_alias_resolves_to_gemini_backend():
    m = resolve_model("gemini:nano-banana-3")
    assert (m.id, m.backend) == ("gemini-nano-banana-3", "gemini")


def test_replicate_alias_stays_on_replicate():
    assert resolve_model("nano-banana-3").backend == "replicate"


def test_generate_sends_interactions_body(post):
    out = generate("a fox", model="gemini:nano-banana-3", aspect="3:2")
    assert out == _png()
    assert post.body == {
        "model": "gemini-nano-banana-3",
        "input": [{"type": "text", "text": "a fox"}],
        "response_format": {
            "type": "image",
            "mime_type": "image/png",
            "aspect_ratio": "3:2",
        },
    }


def test_generate_puts_refs_before_prompt(post, tmp_path):
    ref = tmp_path / "ref.jpg"
    ref.write_bytes(_jpeg())
    generate("same fox", model="gemini:nano-banana-3", refs=[ref])
    first, last = post.body["input"]
    assert first["mime_type"] == "image/jpeg"
    assert base64.b64decode(first["data"]) == _jpeg()
    assert last == {"type": "text", "text": "same fox"}


def test_generate_options_merge_into_nested_blocks(post):
    generate(
        "p",
        model="gemini:nano-banana-3",
        aspect="16:9",
        options={
            "response_format": {"image_size": "4K"},
            "generation_config": {"thinking_level": "high"},
        },
    )
    assert post.body["response_format"]["aspect_ratio"] == "16:9"
    assert post.body["response_format"]["image_size"] == "4K"
    assert post.body["generation_config"] == {"thinking_level": "high"}


def test_generate_takes_last_image_and_converts_to_png(post):
    post.reply = _reply(_block(_png()), _block(_jpeg(), "image/jpeg"))
    out = generate("p", model="gemini:nano-banana-3")
    with Image.open(io.BytesIO(out)) as img, Image.open(io.BytesIO(_jpeg())) as src:
        assert img.format == "PNG"
        assert img.convert("RGB").tobytes() == src.convert("RGB").tobytes()


def test_generate_refuses_seed(post):
    with pytest.raises(GenerationError, match="seed"):
        generate("p", model="gemini:nano-banana-3", seed=1)
    assert post.bodies == []


def test_generate_without_key_raises(monkeypatch, tmp_path):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.chdir(tmp_path)
    with pytest.raises(GenerationError, match="GEMINI_API_KEY"):
        generate("p", model="gemini:nano-banana-3")


def test_reply_without_image_raises(post):
    post.reply = {"steps": [{"type": "model_output", "content": [{"type": "text"}]}]}
    with pytest.raises(GenerationError, match="no image"):
        generate("p", model="gemini:nano-banana-3")


def test_parts_skip_non_output_steps():
    reply = {
        "steps": [
            {"type": "user_input", "content": [_block(_jpeg())]},
            {"type": "model_output", "content": [_block(_png())]},
        ]
    }
    assert [p.data for p in gem.parts(reply)] == [_png()]


def test_layers_returns_images_in_order_and_names_elements(post):
    bg, boy, dog = _png((0, 0, 0, 255)), _png((1, 0, 0, 255)), _png((2, 0, 0, 255))
    post.reply = _reply(_block(bg), _block(boy), _block(dog))
    assert gem.layers(_png(), ["the boy", "the dog"], aspect="4:3") == [bg, boy, dog]


def test_layers_prompt_numbers_background_then_elements(post):
    gem.layers(_png(), ["the boy", "the dog"], aspect="4:3")
    text = post.body["input"][1]["text"]
    wanted = ["3 separate full-canvas", "Layer 2: the boy.", "Layer 3: the dog."]
    assert [w for w in wanted if w not in text] == []


def test_layers_asks_for_png_at_source_aspect_with_high_thinking(post):
    gem.layers(_png(), ["the boy", "the dog"], aspect="4:3")
    assert post.body["generation_config"] == {"thinking_level": "high"}
    assert post.body["response_format"] == {
        "type": "image",
        "mime_type": "image/png",
        "aspect_ratio": "4:3",
        "image_size": "2K",
    }


@pytest.mark.parametrize("n", [1, 6])
def test_layers_refuses_element_counts_the_model_cannot_return(post, n):
    with pytest.raises(GenerationError, match="2 to 5"):
        gem.layers(_png(), [f"e{i}" for i in range(n)], aspect="1:1")
    assert post.bodies == []


def test_segment_asks_for_transparent_cutouts(post, tmp_path):
    src = tmp_path / "panel.png"
    src.write_bytes(_png())
    gem.segment(src, ["the cat", "the lantern"])
    assert post.body["response_format"]["background"] == "transparent"
    assert "the cat; the lantern" in post.body["input"][1]["text"]
    assert "generation_config" in post.body


def test_edit_masked_tags_base_and_mask(post):
    gem.edit_masked(_png(), _png((255, 255, 255, 255)), "make him smile")
    base, mask, text = post.body["input"]
    assert base["annotations"][0]["reference_type"] == "base_image"
    assert mask["annotations"][0]["reference_type"] == "mask"
    assert text == {"type": "text", "text": "make him smile"}


def test_upscale_sends_images_only_with_task(post):
    post.reply = _reply(_block(_png()), _block(_png()))
    assert len(gem.upscale([_png(), _jpeg()], size="8K")) == 2
    assert [p["type"] for p in post.body["input"]] == ["image", "image"]
    assert post.body["generation_config"] == {"image_config": {"task": "upscale"}}
    assert post.body["response_format"] == {
        "type": "image",
        "mime_type": "image/png",
        "image_size": "8K",
    }


def test_svg_splits_vector_and_preview(post):
    vector = b"<svg><text>Hi</text></svg>"
    post.reply = _reply(_block(vector, "image/svg+xml"), _block(_png()))
    got = gem.svg("a speech bubble saying Hi", aspect="3:4")
    assert got == gem.Svg(vector.decode(), _png())
    assert post.body["generation_config"]["image_config"] == {"task": "svg_layering"}


def test_svg_without_vector_raises(post):
    with pytest.raises(GenerationError, match="no SVG"):
        gem.svg("p")


def test_image_part_rejects_non_image():
    with pytest.raises(GenerationError, match="not an image"):
        gem.image_part(b"plain text")


def test_post_sends_key_and_revision(monkeypatch):
    seen: dict[str, Any] = {}

    def fake_post(url, json, headers, timeout):
        seen.update(url=url, headers=headers, timeout=timeout)
        return httpx.Response(
            200, json=_reply(_block(_png())), request=httpx.Request("POST", url)
        )

    monkeypatch.setenv("GEMINI_API_KEY", "g_secret")
    monkeypatch.setattr(gem.httpx, "post", fake_post)
    assert gem._post({"model": "m"})["steps"]
    assert seen["url"] == gem.API
    assert seen["headers"] == {
        "x-goog-api-key": "g_secret",
        "Api-Revision": "2026-05-20",
    }
    assert seen["timeout"] >= 300


def test_post_error_status_raises_with_body(monkeypatch):
    def fake_post(url, json, headers, timeout):
        return httpx.Response(
            400, text="INVALID_ARGUMENT", request=httpx.Request("POST", url)
        )

    monkeypatch.setenv("GEMINI_API_KEY", "g_secret")
    monkeypatch.setattr(gem.httpx, "post", fake_post)
    with pytest.raises(GenerationError, match="400: INVALID_ARGUMENT"):
        gem._post({})


def test_post_network_error_raises(monkeypatch):
    def fake_post(url, json, headers, timeout):
        raise httpx.ConnectError("down")

    monkeypatch.setenv("GEMINI_API_KEY", "g_secret")
    monkeypatch.setattr(gem.httpx, "post", fake_post)
    with pytest.raises(GenerationError, match="down"):
        gem._post({})
