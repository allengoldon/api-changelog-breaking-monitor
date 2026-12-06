"""Unit tests for RSS/Atom, GitHub Releases, HTML parsers & deterministic severity classifier."""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

ACTOR_ROOT = Path(__file__).resolve().parents[1]
if str(ACTOR_ROOT) not in sys.path:
    sys.path.insert(0, str(ACTOR_ROOT))

from src.changelog_parser import (  # noqa: E402
    classify_changelog_text,
    entries_to_findings,
    parse_github_releases_json,
    parse_html_changelog,
    parse_rss_or_atom,
)


class TestChangelogParser(unittest.TestCase):
    def test_severity_classification(self) -> None:
        sev, code, sigs = classify_changelog_text(
            "v3.0.0 Breaking Change + CVE-2026-12345",
            "Dropped support for v1 auth tokens and fixed critical vulnerability.",
        )
        self.assertEqual(sev, "BREAKING")
        self.assertEqual(code, "BREAKING_AND_SECURITY_NOTICE")
        self.assertIn("cve_id", sigs)

        sev2, code2, _ = classify_changelog_text("Security Patch 2.4.1", "Mitigates CVE-2026-99999 XSS.")
        self.assertEqual(sev2, "SECURITY")
        self.assertEqual(code2, "SECURITY_ADVISORY")

        sev3, _, _ = classify_changelog_text("Legacy webhooks sunset", "Endpoint is deprecated and will be removed.")
        self.assertEqual(sev3, "DEPRECATION")

        sev4, _, _ = classify_changelog_text("New Batch API", "Introduced new endpoint for bulk export.")
        self.assertEqual(sev4, "ADDED")

        sev5, _, _ = classify_changelog_text("Maintenance", "Adjusted documentation formatting.")
        self.assertEqual(sev5, "CHANGED")

    def test_parse_rss_and_atom(self) -> None:
        rss = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>API Updates</title>
          <item>
            <guid>item-1</guid>
            <title>Breaking Change: Removed /v1/legacy</title>
            <link>https://docs.example.com/changelog#1</link>
            <pubDate>Sat, 06 Dec 2026 06:00:00 GMT</pubDate>
            <description><![CDATA[<p>Action required: migrate to <b>/v2</b>.</p>]]></description>
          </item>
          <item>
            <guid>item-2</guid>
            <title>New Webhook Filter</title>
            <link>https://docs.example.com/changelog#2</link>
            <pubDate>Fri, 05 Dec 2026 06:00:00 GMT</pubDate>
            <description>Added support for topic filters.</description>
          </item>
        </channel></rss>"""
        entries = parse_rss_or_atom(rss, "https://docs.example.com/rss")
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].entry_id, "item-1")
        self.assertNotIn("<p>", entries[0].summary)

        atom = """<?xml version="1.0" encoding="utf-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom">
          <title>SDK Releases</title>
          <entry>
            <id>tag:github.com,2026:Release/42</id>
            <title>v4.0.0</title>
            <updated>2026-12-06T01:00:00Z</updated>
            <link rel="alternate" href="https://github.com/org/sdk/releases/tag/v4.0.0"/>
            <content type="html">&lt;p&gt;Security advisory CVE-2026-55555 patched.&lt;/p&gt;</content>
          </entry>
        </feed>"""
        atom_entries = parse_rss_or_atom(atom, "https://github.com/org/sdk/releases.atom")
        self.assertEqual(len(atom_entries), 1)
        self.assertEqual(atom_entries[0].link, "https://github.com/org/sdk/releases/tag/v4.0.0")
        findings = entries_to_findings(
            atom_entries,
            target_name="SDK",
            source_type="rss_atom",
            source_url="https://github.com/org/sdk/releases.atom",
            detected_at="2026-12-06T07:00:00Z",
            keywords=[],
        )
        self.assertEqual(findings[0].severity, "SECURITY")

    def test_parse_github_releases_json_and_only_new_delta(self) -> None:
        payload = json.dumps(
            [
                {
                    "id": 1001,
                    "tag_name": "v2.0.0",
                    "name": "Major Rewrite",
                    "body": "## Breaking Changes\nRemoved Python 3.8 support.",
                    "published_at": "2026-12-06T02:00:00Z",
                    "html_url": "https://github.com/acme/sdk/releases/tag/v2.0.0",
                },
                {
                    "id": 1000,
                    "tag_name": "v1.9.0",
                    "name": "Minor Feature",
                    "body": "Added support for retry headers.",
                    "published_at": "2026-11-20T02:00:00Z",
                    "html_url": "https://github.com/acme/sdk/releases/tag/v1.9.0",
                },
            ]
        )
        entries = parse_github_releases_json(payload, "https://api.github.com/repos/acme/sdk/releases")
        self.assertEqual(len(entries), 2)
        seen = {entries[1].entry_id: entries[1].content_hash()}
        delta = entries_to_findings(
            entries,
            target_name="Acme SDK",
            source_type="github_releases",
            source_url="https://api.github.com/repos/acme/sdk/releases",
            detected_at="2026-12-06T07:00:00Z",
            keywords=[],
            seen_hashes=seen,
            only_new=True,
        )
        self.assertEqual(len(delta), 1)
        self.assertEqual(delta[0].severity, "BREAKING")
        self.assertTrue(delta[0].is_new)

    def test_parse_html_changelog_skips_scripts_and_nav(self) -> None:
        html_doc = """<!doctype html><html><head><style>.x{color:red}</style></head><body>
          <nav><h2>Navigation</h2><p>Home Docs</p></nav>
          <main>
            <h2>2026-12-05 v3.1.0</h2>
            <p>Deprecated legacy OAuth v1 endpoint; scheduled for removal in Q2.</p>
            <script>var breaking = "ignore me";</script>
            <h2>2026-11-28 v3.0.0</h2>
            <p>Breaking change: removed XML response format.</p>
          </main>
        </body></html>"""
        entries = parse_html_changelog(html_doc, "https://docs.example.com/changelog")
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0].published_at, "2026-12-05")
        self.assertNotIn("ignore me", entries[0].summary)
        findings = entries_to_findings(
            entries,
            target_name="HTML Docs",
            source_type="html_changelog",
            source_url="https://docs.example.com/changelog",
            detected_at="2026-12-06T07:00:00Z",
            keywords=[],
        )
        self.assertEqual(findings[0].severity, "DEPRECATION")
        self.assertEqual(findings[1].severity, "BREAKING")


if __name__ == "__main__":
    unittest.main()
