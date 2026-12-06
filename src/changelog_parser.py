"""Multi-format public changelog parser & deterministic severity classifier (0-LLM)."""

from __future__ import annotations

import hashlib
import html
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from html.parser import HTMLParser
from typing import Any

from .models import ChangeFinding

SECURITY_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("cve_id", re.compile(r"\bCVE-\d{4}-\d{4,7}\b", re.IGNORECASE)),
    ("security_advisory", re.compile(r"\b(?:security advisory|vulnerability|critical security|zero-day|xss|csrf|ssrf|rce|auth bypass)\b", re.IGNORECASE)),
    ("security_patch", re.compile(r"\b(?:security fix|security patch|privilege escalation|token leak)\b", re.IGNORECASE)),
)

BREAKING_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("breaking_keyword", re.compile(r"\bbreaking(?:\s+change(?:s)?)?\b", re.IGNORECASE)),
    ("removed_api", re.compile(r"(?<!\bwill be\s)(?<!\bto be\s)\b(?:removed|dropped support|no longer supported|discontinued|incompatible|backward[- ]incompatible)\b", re.IGNORECASE)),
    ("migration_required", re.compile(r"\b(?:action required|migration required|must migrate|upgrade required|end of life|eol)\b", re.IGNORECASE)),
    ("auth_change", re.compile(r"\b(?:oauth scope changed|api key format changed|rate limit reduced|tls 1\.[01] removed)\b", re.IGNORECASE)),
)

DEPRECATION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("deprecated_keyword", re.compile(r"\b(?:deprecat(?:e|ed|es|ing|ion)|sunset|will be removed|scheduled for removal|legacy endpoint)\b", re.IGNORECASE)),
)

ADDED_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("added_keyword", re.compile(r"\b(?:new endpoint|introduced|added support|now available|launch(?:ed)?|beta release)\b", re.IGNORECASE)),
)

TAG_STRIP_RE = re.compile(r"<[^>]+>")
WHITESPACE_RE = re.compile(r"\s+")
VERSION_RE = re.compile(r"\bv?\d+\.\d+(?:\.\d+)?(?:-[A-Za-z0-9.]+)?\b")
DATE_RE = re.compile(r"\b20\d{2}-\d{2}-\d{2}\b")


@dataclass
class ChangelogEntry:
    entry_id: str
    title: str
    summary: str
    published_at: str
    link: str
    raw_text: str

    def content_hash(self) -> str:
        payload = f"{self.entry_id}|{self.title}|{self.summary}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()[:20]


def clean_html_text(raw: str, max_len: int = 1200) -> str:
    """Strip HTML tags cleanly and collapse whitespace."""
    if not raw:
        return ""
    unescaped = html.unescape(raw)
    stripped = TAG_STRIP_RE.sub(" ", unescaped)
    collapsed = WHITESPACE_RE.sub(" ", stripped).strip()
    if len(collapsed) > max_len:
        return collapsed[: max_len - 1].rstrip() + "…"
    return collapsed


def classify_changelog_text(title: str, body: str) -> tuple[str, str, list[str]]:
    """Deterministically classify changelog text into (severity, change_code, signals)."""
    combined = f"{title}\n{body}"
    sec_hits = [name for name, pat in SECURITY_PATTERNS if pat.search(combined)]
    brk_hits = [name for name, pat in BREAKING_PATTERNS if pat.search(combined)]
    dep_hits = [name for name, pat in DEPRECATION_PATTERNS if pat.search(combined)]
    add_hits = [name for name, pat in ADDED_PATTERNS if pat.search(combined)]

    if brk_hits and sec_hits:
        return "BREAKING", "BREAKING_AND_SECURITY_NOTICE", brk_hits + sec_hits
    if sec_hits:
        return "SECURITY", "SECURITY_ADVISORY", sec_hits
    if brk_hits:
        return "BREAKING", "CHANGELOG_BREAKING_NOTICE", brk_hits
    if dep_hits:
        return "DEPRECATION", "CHANGELOG_DEPRECATION_NOTICE", dep_hits
    if add_hits:
        return "ADDED", "CHANGELOG_FEATURE_ADDED", add_hits
    return "CHANGED", "CHANGELOG_UPDATE", ["general_update"]


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if "}" in tag else tag.lower()


def _child_text(elem: ET.Element, *names: str) -> str:
    wanted = set(names)
    for child in elem:
        if _local_tag(child.tag) in wanted:
            txt = "".join(child.itertext()).strip()
            if txt:
                return txt
    return ""


def parse_rss_or_atom(xml_text: str, default_url: str, max_entries: int = 25) -> list[ChangelogEntry]:
    """Parse RSS 2.0 or Atom 1.0 XML feeds cleanly using stdlib ElementTree."""
    cleaned_xml = xml_text.lstrip("\ufeff").strip()
    root = ET.fromstring(cleaned_xml)
    root_name = _local_tag(root.tag)
    entries: list[ChangelogEntry] = []

    if root_name == "feed":
        # Atom 1.0
        for elem in root:
            if _local_tag(elem.tag) != "entry":
                continue
            title = clean_html_text(_child_text(elem, "title"), max_len=240)
            entry_id = _child_text(elem, "id")
            published = _child_text(elem, "updated", "published")
            summary_raw = _child_text(elem, "summary", "content")
            link = ""
            for child in elem:
                if _local_tag(child.tag) == "link":
                    href = child.attrib.get("href", "").strip()
                    rel = child.attrib.get("rel", "alternate")
                    if href and (not link or rel == "alternate"):
                        link = href
            summary = clean_html_text(summary_raw)
            if not entry_id:
                entry_id = link or hashlib.sha256(f"{title}|{published}".encode("utf-8")).hexdigest()[:16]
            entries.append(
                ChangelogEntry(
                    entry_id=entry_id,
                    title=title or "(Untitled Atom Entry)",
                    summary=summary,
                    published_at=published,
                    link=link or default_url,
                    raw_text=f"{title} {summary}",
                )
            )
            if len(entries) >= max_entries:
                break
    else:
        # RSS 2.0 (rss -> channel -> item) or RDF
        items = [e for e in root.iter() if _local_tag(e.tag) == "item"]
        for elem in items[:max_entries]:
            title = clean_html_text(_child_text(elem, "title"), max_len=240)
            link = _child_text(elem, "link") or default_url
            entry_id = _child_text(elem, "guid") or link
            published = _child_text(elem, "pubdate", "date", "updated")
            desc = clean_html_text(_child_text(elem, "description", "encoded", "summary"))
            if not entry_id:
                entry_id = hashlib.sha256(f"{title}|{published}".encode("utf-8")).hexdigest()[:16]
            entries.append(
                ChangelogEntry(
                    entry_id=entry_id,
                    title=title or "(Untitled RSS Item)",
                    summary=desc,
                    published_at=published,
                    link=link,
                    raw_text=f"{title} {desc}",
                )
            )
    return entries


def parse_github_releases_json(json_text: str, default_url: str, max_entries: int = 25) -> list[ChangelogEntry]:
    """Parse GitHub REST API /repos/{owner}/{repo}/releases JSON response."""
    data = json.loads(json_text)
    if isinstance(data, dict):
        # Handle single release endpoint (/releases/latest)
        data = [data]
    if not isinstance(data, list):
        raise ValueError("Expected JSON array or release object from GitHub Releases API.")

    entries: list[ChangelogEntry] = []
    for rel in data[:max_entries]:
        if not isinstance(rel, dict):
            continue
        tag = str(rel.get("tag_name") or "").strip()
        name = str(rel.get("name") or tag or "Release").strip()
        title = f"{tag} — {name}" if tag and tag not in name else name
        body = clean_html_text(str(rel.get("body") or ""))
        published = str(rel.get("published_at") or rel.get("created_at") or "")
        link = str(rel.get("html_url") or default_url)
        entry_id = str(rel.get("id") or tag or link)
        entries.append(
            ChangelogEntry(
                entry_id=f"gh:{entry_id}",
                title=title,
                summary=body,
                published_at=published,
                link=link,
                raw_text=f"{title} {body}",
            )
        )
    return entries


class _ChangelogHTMLParser(HTMLParser):
    """Lightweight structural HTML parser extracting heading-delimited changelog sections."""

    SKIP_TAGS = frozenset({"script", "style", "noscript", "nav", "footer", "svg"})
    HEADING_TAGS = frozenset({"h1", "h2", "h3", "h4"})
    BLOCK_TAGS = frozenset({"p", "li", "dd", "div", "article", "section"})

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._in_heading = False
        self._heading_buf: list[str] = []
        self._body_buf: list[str] = []
        self._current_heading = ""
        self.sections: list[tuple[str, str]] = []

    def _flush_section(self) -> None:
        heading = WHITESPACE_RE.sub(" ", self._current_heading).strip()
        body = WHITESPACE_RE.sub(" ", " ".join(self._body_buf)).strip()
        if heading and (body or VERSION_RE.search(heading) or DATE_RE.search(heading)):
            self.sections.append((heading, body[:1200]))
        self._body_buf = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth > 0:
            return
        if t in self.HEADING_TAGS:
            self._flush_section()
            self._in_heading = True
            self._heading_buf = []
        elif t in self.BLOCK_TAGS and self._body_buf:
            self._body_buf.append(" ")

    def handle_endtag(self, tag: str) -> None:
        t = tag.lower()
        if t in self.SKIP_TAGS and self._skip_depth > 0:
            self._skip_depth -= 1
            return
        if self._skip_depth > 0:
            return
        if t in self.HEADING_TAGS and self._in_heading:
            self._in_heading = False
            self._current_heading = "".join(self._heading_buf).strip()
            self._heading_buf = []

    def handle_data(self, data: str) -> None:
        if self._skip_depth > 0:
            return
        if self._in_heading:
            self._heading_buf.append(data)
        elif self._current_heading:
            self._body_buf.append(data)

    def close(self) -> None:
        super().close()
        self._flush_section()


def parse_html_changelog(html_text: str, default_url: str, max_entries: int = 25) -> list[ChangelogEntry]:
    """Extract changelog sections from a public HTML documentation page."""
    parser = _ChangelogHTMLParser()
    parser.feed(html_text)
    parser.close()

    entries: list[ChangelogEntry] = []
    for idx, (heading, body) in enumerate(parser.sections):
        # Skip trivial navigation headings lacking body and version/date indicators
        if len(heading) < 3:
            continue
        if not body and not VERSION_RE.search(heading) and not DATE_RE.search(heading):
            continue
        date_match = DATE_RE.search(heading) or DATE_RE.search(body[:120])
        published = date_match.group(0) if date_match else ""
        eid = hashlib.sha256(f"{heading}|{published}".encode("utf-8")).hexdigest()[:16]
        entries.append(
            ChangelogEntry(
                entry_id=f"html:{eid}",
                title=heading[:240],
                summary=body,
                published_at=published,
                link=default_url,
                raw_text=f"{heading} {body}",
            )
        )
        if len(entries) >= max_entries:
            break
    return entries


def entries_to_findings(
    entries: list[ChangelogEntry],
    *,
    target_name: str,
    source_type: str,
    source_url: str,
    detected_at: str,
    keywords: list[str],
    seen_hashes: dict[str, str] | None = None,
    only_new: bool = False,
) -> list[ChangeFinding]:
    """Convert parsed changelog entries into classified ChangeFindings."""
    findings: list[ChangeFinding] = []
    kw_lower = [k.lower() for k in keywords]
    prior = seen_hashes or {}

    for entry in entries:
        h = entry.content_hash()
        is_new = entry.entry_id not in prior or prior.get(entry.entry_id) != h
        if only_new and not is_new:
            continue

        severity, change_code, signals = classify_changelog_text(entry.title, entry.summary)
        matched_kw = [k for k in kw_lower if k in entry.raw_text.lower()]
        if kw_lower and not matched_kw and severity not in ("BREAKING", "SECURITY"):
            continue
        if matched_kw:
            signals = signals + [f"keyword:{k}" for k in matched_kw]

        findings.append(
            ChangeFinding(
                target_name=target_name,
                source_type=source_type,
                source_url=source_url,
                severity=severity,
                change_code=change_code,
                path_or_id=entry.entry_id,
                title=entry.title,
                summary=entry.summary or entry.title,
                matched_signals=signals,
                published_at=entry.published_at,
                link=entry.link,
                is_new=is_new,
                detected_at=detected_at,
            )
        )
    return findings
