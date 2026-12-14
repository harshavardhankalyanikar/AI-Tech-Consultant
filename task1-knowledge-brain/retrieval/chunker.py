"""Heading-aware and table-preserving document chunker."""

from __future__ import annotations

import hashlib
import re
from typing import Any, Literal


def _split_markdown_table_with_header(table_block: str, max_chars: int) -> list[str]:
    """Keep table headers attached if a large markdown table must be split."""
    lines = [ln for ln in table_block.strip().splitlines() if ln.strip()]
    if len(lines) <= 3 or len(table_block) <= max_chars:
        return [table_block.strip()]

    header = lines[:2]
    rows = lines[2:]
    parts: list[str] = []
    current = list(header)
    for row in rows:
        candidate = "\n".join(current + [row])
        if len(candidate) > max_chars and len(current) > 2:
            parts.append("\n".join(current))
            current = list(header) + [row]
        else:
            current.append(row)
    if len(current) > 2:
        parts.append("\n".join(current))
    return parts


def _split_paragraphs_with_overlap(text: str, max_chars: int, overlap_chars: int) -> list[str]:
    paragraphs = [p.strip() for p in re.split(r"\n{2,}", text.strip()) if p.strip()]
    if not paragraphs:
        return []

    expanded: list[str] = []
    for p in paragraphs:
        if p.startswith("|") and "\n| ---" in p:
            expanded.extend(_split_markdown_table_with_header(p, max_chars))
        else:
            expanded.append(p)

    chunks: list[str] = []
    current = ""
    for para in expanded:
        candidate = f"{current}\n\n{para}".strip() if current else para
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                chunks.append(current)
                tail = current[-overlap_chars:].strip() if overlap_chars > 0 else ""
                # Start overlap on a clean word boundary
                if tail and " " in tail:
                    tail = tail.split(" ", 1)[1]
                current = f"{tail}\n\n{para}".strip() if tail else para
            else:
                # Single oversized paragraph: slice safely
                for start in range(0, len(para), max(200, max_chars - overlap_chars)):
                    chunks.append(para[start : start + max_chars].strip())
                current = ""
    if current:
        chunks.append(current)
    return chunks


def chunk_article(
    article_id: str,
    title: str,
    url: str,
    category: str,
    folder: str,
    sections: list[dict[str, Any]],
    image_descriptions_by_id: dict[str, str],
    strategy: Literal["heading_aware", "fixed_window"] = "heading_aware",
    max_chars: int = 1100,
    overlap_chars: int = 140,
) -> list[dict[str, Any]]:
    """Convert parsed article sections into retrieval chunks with metadata & image context."""
    raw_chunks: list[dict[str, Any]] = []

    if strategy == "fixed_window":
        full_text = "\n\n".join(
            f"{s.get('heading', '')}\n{s.get('content', '')}".strip() for s in sections
        )
        all_img_ids = [img_id for s in sections for img_id in s.get("image_ids", [])]
        step = max(300, max_chars - overlap_chars)
        idx = 0
        for start in range(0, max(1, len(full_text)), step):
            piece = full_text[start : start + max_chars].strip()
            if not piece:
                continue
            raw_chunks.append(
                {
                    "section_heading": title,
                    "chunk_index": idx,
                    "content": f"Article: {title} ({category} / {folder})\n\n{piece}",
                    "image_ids": all_img_ids if idx == 0 else [],
                    "strategy": strategy,
                }
            )
            idx += 1
    else:
        idx = 0
        for sec in sections:
            sec_heading = (sec.get("heading") or title).strip()
            sec_content = (sec.get("content") or "").strip()
            sec_img_ids: list[str] = list(sec.get("image_ids") or [])

            # Append concise screenshot descriptions directly inside the section text
            # so multimodal facts are searchable alongside procedural steps.
            img_notes = [
                f"[Screenshot Detail ({iid})]: {image_descriptions_by_id[iid]}"
                for iid in sec_img_ids
                if iid in image_descriptions_by_id
            ]
            combined_body = sec_content
            if img_notes:
                combined_body = (combined_body + "\n\n" + "\n".join(img_notes)).strip()

            if not combined_body:
                continue

            sub_pieces = _split_paragraphs_with_overlap(combined_body, max_chars=max_chars, overlap_chars=overlap_chars)
            for piece in sub_pieces:
                contextualized = (
                    f"Article: {title} | Category: {category} > {folder} | Section: {sec_heading}\n"
                    f"URL: {url}\n\n{piece}"
                )
                raw_chunks.append(
                    {
                        "section_heading": sec_heading,
                        "chunk_index": idx,
                        "content": contextualized,
                        "image_ids": sec_img_ids,
                        "strategy": strategy,
                    }
                )
                idx += 1

    # Assign deterministic chunk_ids
    for ch in raw_chunks:
        sig = f"{article_id}:{ch['strategy']}:{ch['chunk_index']}:{ch['section_heading']}"
        ch["chunk_id"] = "chk-" + hashlib.sha256(sig.encode("utf-8")).hexdigest()[:12]
    return raw_chunks
