"""Image retrieval, local caching, and multimodal vision description extraction."""

from __future__ import annotations

import base64
import mimetypes
import re
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import anthropic
import httpx

from app.config import settings
from ingestion.parser import ExtractedImage


SUPPORTED_CLAUDE_MEDIA_TYPES = {
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
}


def _guess_extension(content_type: str, url: str) -> str:
    ct = content_type.split(";")[0].strip().lower()
    mapping = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/jpg": ".jpg",
        "image/webp": ".webp",
        "image/gif": ".gif",
        "image/svg+xml": ".svg",
    }
    if ct in mapping:
        return mapping[ct]
    guessed, _ = mimetypes.guess_type(url)
    if guessed and guessed in mapping:
        return mapping[guessed]
    return ".png"


def _extract_svg_labels(svg_bytes: bytes) -> str:
    """Extract visible <text> labels from an SVG screenshot fixture."""
    try:
        root = ET.fromstring(svg_bytes.decode("utf-8", errors="ignore"))
        texts = []
        for elem in root.iter():
            tag = elem.tag.split("}", 1)[-1].lower()
            if tag in {"text", "tspan", "title"} and elem.text:
                cleaned = " ".join(elem.text.split()).strip()
                if cleaned and cleaned not in texts:
                    texts.append(cleaned)
        return " | ".join(texts)
    except Exception:
        return ""


async def fetch_or_load_image(
    image: ExtractedImage,
    images_dir: Path,
    local_override_bytes: bytes | None = None,
    local_override_ext: str = ".svg",
) -> tuple[Path | None, str, bytes | None]:
    """Ensure image is cached locally for inspection/serving.
    Returns (local_path, media_type, image_bytes)."""
    images_dir.mkdir(parents=True, exist_ok=True)

    if local_override_bytes is not None:
        ext = local_override_ext
        out_path = images_dir / f"{image.image_id}{ext}"
        out_path.write_bytes(local_override_bytes)
        media_type = "image/svg+xml" if ext == ".svg" else f"image/{ext.lstrip('.')}"
        return out_path, media_type, local_override_bytes

    # Check existing cached file first
    for ext in (".png", ".jpg", ".webp", ".gif", ".svg"):
        candidate = images_dir / f"{image.image_id}{ext}"
        if candidate.exists():
            mt = "image/svg+xml" if ext == ".svg" else f"image/{'jpeg' if ext == '.jpg' else ext.lstrip('.')}"
            return candidate, mt, candidate.read_bytes()

    if not image.image_url.startswith(("http://", "https://")):
        return None, "", None

    try:
        async with httpx.AsyncClient(timeout=settings.request_timeout_sec, follow_redirects=True) as client:
            resp = await client.get(
                image.image_url,
                headers={"User-Agent": "AI-Tech-Consultant-KnowledgeBrain/1.0"},
            )
            resp.raise_for_status()
            ct = resp.headers.get("content-type", "image/png").split(";")[0].strip().lower()
            ext = _guess_extension(ct, image.image_url)
            out_path = images_dir / f"{image.image_id}{ext}"
            out_path.write_bytes(resp.content)
            return out_path, ct, resp.content
    except Exception:
        return None, "", None


async def describe_image(
    image: ExtractedImage,
    article_title: str,
    local_path: Path | None,
    media_type: str,
    image_bytes: bytes | None,
    model: str | None = None,
) -> tuple[str, str, bool]:
    """Generate a concise, grounded description of visible screenshot content.
    Returns (description, vision_mode, uncertain)."""
    if image_bytes and (media_type == "image/svg+xml" or (local_path and local_path.suffix == ".svg")):
        svg_labels = _extract_svg_labels(image_bytes)
        if svg_labels:
            desc = (
                f"Screenshot in '{article_title}' (section: {image.section_heading}). "
                f"Visible UI labels/text: {svg_labels}."
            )
            return desc, "svg_text_extract", False

    # Use Claude Vision when API key is configured and format is supported
    if settings.anthropic_api_key and image_bytes and media_type in SUPPORTED_CLAUDE_MEDIA_TYPES:
        chosen_model = model or settings.fast_model
        b64 = base64.standard_b64encode(image_bytes).decode("utf-8")
        prompt = (
            "You are analyzing a help-center screenshot so support agents and RAG search can locate UI settings.\n"
            f"Article: {article_title}\n"
            f"Section: {image.section_heading}\n"
            f"Surrounding text: {image.nearby_text}\n"
            f"Alt text: {image.alt_text or '(none)'}\n\n"
            "Describe ONLY what is clearly visible in the screenshot: menu paths, tab names, field labels, "
            "toggle states, button text, and exact values. Do NOT invent or guess obscured text. "
            "If any label is blurry or cut off, start a final line with 'UNCERTAIN:'."
        )
        try:
            client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
            msg = await client.messages.create(
                model=chosen_model,
                max_tokens=300,
                messages=[
                    {
                        "role": "user",
                        "content": [
                            {
                                "type": "image",
                                "source": {
                                    "type": "base64",
                                    "media_type": media_type,
                                    "data": b64,
                                },
                            },
                            {"type": "text", "text": prompt},
                        ],
                    }
                ],
            )
            text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()
            uncertain = "UNCERTAIN:" in text.upper()
            return text, "claude_vision", uncertain
        except Exception as exc:
            fallback = (
                f"Image '{image.alt_text or image.image_id}' in section '{image.section_heading}'. "
                f"Context: {image.nearby_text[:200]}. (Claude vision unavailable: {type(exc).__name__})"
            )
            return fallback, "fallback_metadata", True

    # Honest fallback when image could not be inspected with vision
    alt_part = f"Alt text: '{image.alt_text}'. " if image.alt_text else ""
    desc = (
        f"Screenshot in '{article_title}' ({image.section_heading}). "
        f"{alt_part}Surrounding context: {re.sub(r'\\s+', ' ', image.nearby_text)[:220]}. "
        "Note: visual pixels not analyzed (configure ANTHROPIC_API_KEY for Claude Vision)."
    )
    return desc, "fallback_metadata", True


def format_image_record(
    image: ExtractedImage,
    local_path: Path | None,
    description: str,
    vision_mode: str,
    uncertain: bool,
    embedding: list[float] | None = None,
) -> dict[str, Any]:
    return {
        "image_id": image.image_id,
        "image_url": image.image_url,
        "local_path": str(local_path) if local_path else "",
        "alt_text": image.alt_text,
        "section_heading": image.section_heading,
        "nearby_text": image.nearby_text,
        "vision_description": description,
        "vision_mode": vision_mode,
        "uncertain": uncertain,
        "embedding": embedding,
    }
