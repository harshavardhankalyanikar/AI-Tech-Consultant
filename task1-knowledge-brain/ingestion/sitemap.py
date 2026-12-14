"""Sitemap XML parser and manifest diffing for Task 1 Knowledge Brain."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse
import xml.etree.ElementTree as ET

import httpx


@dataclass(frozen=True)
class SitemapEntry:
    url: str
    last_modified: str = ""
    article_id: str = ""

    @staticmethod
    def make_article_id(url: str) -> str:
        normalized = url.strip().rstrip("/")
        return "art-" + hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:12]


@dataclass
class SitemapDiff:
    added: list[SitemapEntry]
    updated: list[SitemapEntry]
    unchanged: list[SitemapEntry]
    removed_urls: list[str]


def is_valid_http_url(url: str) -> bool:
    try:
        parsed = urlparse(url.strip())
        return parsed.scheme in {"http", "https"} and bool(parsed.netloc)
    except Exception:
        return False


def parse_sitemap_xml(xml_text: str) -> tuple[list[SitemapEntry], list[str]]:
    """Parse standard sitemap XML.
    Returns (article_entries, nested_sitemap_urls)."""
    root = ET.fromstring(xml_text.strip())
    entries: list[SitemapEntry] = []
    nested_sitemaps: list[str] = []
    seen_urls: set[str] = set()

    def _strip_ns(tag: str) -> str:
        return tag.split("}", 1)[-1] if "}" in tag else tag

    root_tag = _strip_ns(root.tag).lower()
    if root_tag == "sitemapindex":
        for child in root:
            if _strip_ns(child.tag).lower() != "sitemap":
                continue
            for sub in child:
                if _strip_ns(sub.tag).lower() == "loc" and sub.text:
                    loc = sub.text.strip()
                    if is_valid_http_url(loc) and loc not in seen_urls:
                        seen_urls.add(loc)
                        nested_sitemaps.append(loc)
        return entries, nested_sitemaps

    for child in root:
        if _strip_ns(child.tag).lower() != "url":
            continue
        loc = ""
        lastmod = ""
        for sub in child:
            name = _strip_ns(sub.tag).lower()
            if name == "loc" and sub.text:
                loc = sub.text.strip()
            elif name == "lastmod" and sub.text:
                lastmod = sub.text.strip()
        if loc and is_valid_http_url(loc) and loc not in seen_urls:
            seen_urls.add(loc)
            entries.append(
                SitemapEntry(
                    url=loc,
                    last_modified=lastmod,
                    article_id=SitemapEntry.make_article_id(loc),
                )
            )
    return entries, nested_sitemaps


async def fetch_sitemap_entries(
    sitemap_url: str,
    timeout_sec: float = 15.0,
    max_pages: int = 250,
) -> list[SitemapEntry]:
    """Download and recursively resolve sitemap XML entries politely."""
    all_entries: list[SitemapEntry] = []
    seen_urls: set[str] = set()
    queue: list[str] = [sitemap_url]
    visited_sitemaps: set[str] = set()

    headers = {
        "User-Agent": "AI-Tech-Consultant-KnowledgeBrain/1.0 (+polite-capstone-crawler)"
    }
    async with httpx.AsyncClient(timeout=timeout_sec, headers=headers, follow_redirects=True) as client:
        while queue and len(all_entries) < max_pages:
            current = queue.pop(0)
            if current in visited_sitemaps:
                continue
            visited_sitemaps.add(current)
            resp = await client.get(current)
            resp.raise_for_status()
            entries, nested = parse_sitemap_xml(resp.text)
            for n in nested:
                if n not in visited_sitemaps:
                    queue.append(n)
            for entry in entries:
                if entry.url not in seen_urls:
                    seen_urls.add(entry.url)
                    all_entries.append(entry)
                    if len(all_entries) >= max_pages:
                        break
    return all_entries


def diff_sitemap_against_manifest(
    entries: list[SitemapEntry],
    manifest: dict[str, dict[str, Any]],
) -> SitemapDiff:
    """Compare discovered sitemap entries against persisted manifest."""
    added: list[SitemapEntry] = []
    updated: list[SitemapEntry] = []
    unchanged: list[SitemapEntry] = []

    current_urls = {e.url for e in entries}

    for entry in entries:
        prev = manifest.get(entry.url)
        if not prev or prev.get("active", 1) == 0:
            added.append(entry)
        elif prev.get("status") in {"pending", "failed"}:
            updated.append(entry)
        elif entry.last_modified and prev.get("last_modified") and entry.last_modified != prev.get("last_modified"):
            updated.append(entry)
        else:
            unchanged.append(entry)

    removed_urls = [
        url
        for url, row in manifest.items()
        if url not in current_urls and row.get("active", 1) == 1
    ]
    return SitemapDiff(
        added=added,
        updated=updated,
        unchanged=unchanged,
        removed_urls=removed_urls,
    )
