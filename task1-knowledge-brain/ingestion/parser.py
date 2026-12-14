"""HTML article parser extracting clean structure, tables, and image context."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin

from bs4 import BeautifulSoup, Tag


@dataclass
class ExtractedImage:
    image_id: str
    image_url: str
    alt_text: str
    section_heading: str
    nearby_text: str


@dataclass
class ParsedSection:
    heading: str
    level: int
    content: str
    image_ids: list[str] = field(default_factory=list)


@dataclass
class ParsedArticle:
    article_id: str
    url: str
    title: str
    category: str
    folder: str
    last_modified: str
    content_hash: str
    normalized_markdown: str
    sections: list[dict[str, Any]]
    images: list[ExtractedImage]


def _clean_text(text: str) -> str:
    return " ".join(text.split()).strip()


def _table_to_markdown(table: Tag) -> str:
    rows: list[list[str]] = []
    for tr in table.find_all("tr"):
        cells = [_clean_text(cell.get_text(" ", strip=True)) for cell in tr.find_all(["th", "td"])]
        if any(cells):
            rows.append(cells)
    if not rows:
        return ""
    header = rows[0]
    lines = [
        "| " + " | ".join(header) + " |",
        "| " + " | ".join(["---"] * len(header)) + " |",
    ]
    for r in rows[1:]:
        padded = r + [""] * max(0, len(header) - len(r))
        lines.append("| " + " | ".join(padded[: len(header)]) + " |")
    return "\n".join(lines)


def parse_article_html(
    article_id: str,
    url: str,
    html: str,
    last_modified: str = "",
    default_category: str = "",
    default_folder: str = "",
) -> ParsedArticle:
    """Parse an HTML help article into normalized markdown, sections, and contextualized images."""
    soup = BeautifulSoup(html, "lxml")

    # Strip non-content boilerplate
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "aside"]):
        tag.decompose()

    # Extract breadcrumbs if present (Freshdesk / Solution Center pattern)
    category = default_category
    folder = default_folder
    crumbs = [
        _clean_text(a.get_text(" ", strip=True))
        for a in soup.select(".breadcrumb a, nav[aria-label='breadcrumb'] a, .breadcrumbs a")
    ]
    crumbs = [c for c in crumbs if c and c.lower() not in {"home", "solutions", "support"}]
    if not category and len(crumbs) >= 1:
        category = crumbs[0]
    if not folder and len(crumbs) >= 2:
        folder = crumbs[1]

    # Pick main article container
    main = (
        soup.select_one("article")
        or soup.select_one(".article-body")
        or soup.select_one("#article-body")
        or soup.select_one("main")
        or soup.body
        or soup
    )

    h1 = main.find("h1") or soup.find("h1")
    title_tag = soup.find("title")
    title = (
        _clean_text(h1.get_text(" ", strip=True))
        if h1
        else (_clean_text(title_tag.get_text(" ", strip=True)) if title_tag else url)
    )

    sections: list[ParsedSection] = [ParsedSection(heading=title, level=1, content="")]
    images: list[ExtractedImage] = []
    seen_img_urls: set[str] = set()

    def _current_section() -> ParsedSection:
        return sections[-1]

    # Walk direct semantic elements in document order
    target_tags = ["h1", "h2", "h3", "h4", "p", "ul", "ol", "table", "pre", "blockquote", "img"]
    for el in main.find_all(target_tags):
        # Skip elements inside already-handled table/list parents
        if el.name == "img" or (el.name in {"p", "ul", "ol"} and el.find_parent(["table"])):
            if el.name != "img":
                continue

        if el.name in {"h1", "h2", "h3", "h4"}:
            heading_text = _clean_text(el.get_text(" ", strip=True))
            if not heading_text or (el.name == "h1" and heading_text == title):
                continue
            level = int(el.name[1])
            sections.append(ParsedSection(heading=heading_text, level=level, content=""))
        elif el.name == "p":
            txt = _clean_text(el.get_text(" ", strip=True))
            if txt:
                _current_section().content += f"\n\n{txt}"
        elif el.name in {"ul", "ol"}:
            items = []
            for idx, li in enumerate(el.find_all("li", recursive=False), start=1):
                item_txt = _clean_text(li.get_text(" ", strip=True))
                if item_txt:
                    prefix = f"{idx}." if el.name == "ol" else "-"
                    items.append(f"{prefix} {item_txt}")
            if items:
                _current_section().content += "\n\n" + "\n".join(items)
        elif el.name == "table":
            md_table = _table_to_markdown(el)
            if md_table:
                _current_section().content += f"\n\n{md_table}"
        elif el.name in {"pre", "blockquote"}:
            txt = el.get_text("\n", strip=True)
            if txt:
                fence = "```" if el.name == "pre" else ">"
                if el.name == "pre":
                    _current_section().content += f"\n\n```\n{txt}\n```"
                else:
                    _current_section().content += f"\n\n> {_clean_text(txt)}"
        elif el.name == "img":
            src = (el.get("src") or el.get("data-src") or "").strip()
            if not src or src.startswith("data:image/gif"):
                continue
            abs_img_url = urljoin(url, src)
            if abs_img_url in seen_img_urls:
                continue
            seen_img_urls.add(abs_img_url)
            alt_text = _clean_text(str(el.get("alt") or el.get("title") or ""))
            img_id = "img-" + hashlib.sha256(f"{article_id}:{abs_img_url}".encode("utf-8")).hexdigest()[:12]
            sec = _current_section()
            nearby = sec.content.strip()[-350:] if sec.content.strip() else title
            images.append(
                ExtractedImage(
                    image_id=img_id,
                    image_url=abs_img_url,
                    alt_text=alt_text,
                    section_heading=sec.heading,
                    nearby_text=nearby,
                )
            )
            sec.image_ids.append(img_id)
            _current_section().content += f"\n\n[Screenshot: {alt_text or img_id} ({img_id})]"

    non_empty_sections = [s for s in sections if s.content.strip() or s.image_ids]
    if not non_empty_sections:
        fallback_txt = _clean_text(main.get_text(" ", strip=True))
        non_empty_sections = [ParsedSection(heading=title, level=1, content=fallback_txt)]

    md_parts = [f"# {title}"]
    if category or folder:
        md_parts.append(f"_Category: {category or 'General'} | Folder: {folder or 'General'}_")
    for s in non_empty_sections:
        if s.heading != title:
            md_parts.append(f"{'#' * min(s.level, 4)} {s.heading}")
        if s.content.strip():
            md_parts.append(s.content.strip())

    normalized_md = "\n\n".join(md_parts).strip()
    img_sig = "|".join(f"{i.image_url}:{i.alt_text}" for i in images)
    content_hash = hashlib.sha256(f"{normalized_md}\n{img_sig}".encode("utf-8")).hexdigest()

    return ParsedArticle(
        article_id=article_id,
        url=url,
        title=title,
        category=category or "General",
        folder=folder or "General",
        last_modified=last_modified,
        content_hash=content_hash,
        normalized_markdown=normalized_md,
        sections=[
            {
                "heading": s.heading,
                "level": s.level,
                "content": s.content.strip(),
                "image_ids": s.image_ids,
            }
            for s in non_empty_sections
        ],
        images=images,
    )
