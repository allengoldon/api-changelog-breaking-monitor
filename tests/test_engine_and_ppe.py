"""End-to-end integration tests with local HTTP server, stateful KV diffing, PPE billing, SSRF guard & memory check."""

from __future__ import annotations

import asyncio
import http.server
import json
import socketserver
import sys
import threading
import tracemalloc
import unittest
from pathlib import Path
from typing import Any

ACTOR_ROOT = Path(__file__).resolve().parents[1]
if str(ACTOR_ROOT) not in sys.path:
    sys.path.insert(0, str(ACTOR_ROOT))

from src.billing import BillingMeter  # noqa: E402
from src.engine import MemoryStateStore, render_markdown_report, run_monitor  # noqa: E402
from src.models import MonitorConfig, UnsafeUrlError, validate_public_url  # noqa: E402


class _MockFixtureState:
    def __init__(self) -> None:
        self.etag = '"v1-etag"'
        self.openapi_doc: dict[str, Any] = {
            "openapi": "3.0.3",
            "info": {"title": "Fixture API", "version": "1.0.0"},
            "paths": {
                "/items": {
                    "get": {
                        "responses": {
                            "200": {
                                "description": "ok",
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "properties": {"id": {"type": "string"}, "price": {"type": "number"}},
                                        }
                                    }
                                },
                            }
                        }
                    }
                }
            },
        }
        self.rss_body = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>Fixture Feed</title>
          <item>
            <guid>rel-1</guid>
            <title>Initial Release v1.0</title>
            <link>https://example.com/1</link>
            <description>Added support for webhooks.</description>
          </item>
        </channel></rss>"""


class TestEngineAndPPE(unittest.TestCase):
    def setUp(self) -> None:
        self.fixture = _MockFixtureState()
        fixture = self.fixture

        class Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_GET(self) -> None:
                if self.headers.get("If-None-Match") == fixture.etag:
                    self.send_response(304)
                    self.send_header("ETag", fixture.etag)
                    self.end_headers()
                    return

                if self.path == "/openapi.json":
                    payload = json.dumps(fixture.openapi_doc).encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("ETag", fixture.etag)
                    self.end_headers()
                    self.wfile.write(payload)
                elif self.path == "/changelog.rss":
                    payload = fixture.rss_body.encode("utf-8")
                    self.send_response(200)
                    self.send_header("Content-Type", "application/rss+xml")
                    self.send_header("ETag", fixture.etag)
                    self.end_headers()
                    self.wfile.write(payload)
                else:
                    self.send_response(404)
                    self.end_headers()

        self.server = socketserver.TCPServer(("127.0.0.1", 0), Handler)
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def test_ssrf_guard_blocks_private_and_metadata_urls(self) -> None:
        for bad in (
            "http://127.0.0.1:8080/openapi.json",
            "http://localhost/admin",
            "http://169.254.169.254/latest/meta-data/",
            "http://10.0.0.1/internal",
            "http://metadata.google.internal/computeMetadata/v1/",
            "file:///etc/passwd",
        ):
            with self.assertRaises(UnsafeUrlError, msg=f"Should block unsafe URL: {bad}"):
                validate_public_url(bad, allow_private_urls=False)

    def test_stateful_lifecycle_304_breaking_diff_and_ppe_billing(self) -> None:
        base_url = f"http://127.0.0.1:{self.port}"
        cfg = MonitorConfig.from_input(
            {
                "compareMode": "stateful_kv_store",
                "failOnBreaking": True,
                "targets": [
                    {"name": "Fixture OpenAPI", "sourceType": "auto", "url": f"{base_url}/openapi.json"},
                    {"name": "Fixture RSS", "sourceType": "auto", "url": f"{base_url}/changelog.rss"},
                ],
            },
            allow_private_urls=True,
        )
        store = MemoryStateStore()

        # Run 1: initializes baseline for OpenAPI, reads initial RSS entry
        meter1 = BillingMeter()
        res1 = asyncio.run(run_monitor(cfg, state_store=store, billing=meter1, allow_private_urls=True))
        self.assertEqual(res1.targets_checked, 2)
        self.assertEqual(res1.breaking_findings, 0)
        self.assertFalse(res1.should_fail_ci)
        self.assertEqual(res1.target_statuses[0].status, "BASELINE_INITIALIZED")
        self.assertEqual(res1.billing["countsByEvent"]["apify-actor-start"], 1)
        self.assertEqual(res1.billing["countsByEvent"]["openapi-spec-diff"], 1)
        self.assertEqual(res1.billing["countsByEvent"]["changelog-target-checked"], 1)

        # Run 2: same ETag -> HTTP 304 Not Modified, zero findings
        meter2 = BillingMeter()
        res2 = asyncio.run(run_monitor(cfg, state_store=store, billing=meter2, allow_private_urls=True))
        self.assertEqual(res2.total_findings, 0)
        self.assertEqual(res2.target_statuses[0].status, "NOT_MODIFIED")
        self.assertEqual(res2.target_statuses[1].status, "NOT_MODIFIED")

        # Mutate upstream spec (remove response field `price`) & add breaking RSS item
        self.fixture.etag = '"v2-etag"'
        self.fixture.openapi_doc = {
            "openapi": "3.0.3",
            "info": {"title": "Fixture API", "version": "2.0.0"},
            "paths": {
                "/items": {
                    "get": {
                        "responses": {
                            "200": {
                                "description": "ok",
                                "content": {
                                    "application/json": {
                                        "schema": {
                                            "type": "object",
                                            "properties": {"id": {"type": "string"}},
                                        }
                                    }
                                },
                            }
                        }
                    }
                }
            },
        }
        self.fixture.rss_body = """<?xml version="1.0" encoding="UTF-8"?>
        <rss version="2.0"><channel><title>Fixture Feed</title>
          <item>
            <guid>rel-2</guid>
            <title>Breaking Change v2.0: Removed price field</title>
            <link>https://example.com/2</link>
            <description>Action required: update clients before Monday.</description>
          </item>
          <item>
            <guid>rel-1</guid>
            <title>Initial Release v1.0</title>
            <link>https://example.com/1</link>
            <description>Added support for webhooks.</description>
          </item>
        </channel></rss>"""

        # Run 3: catches ONLY new breaking changes + charges breaking-change-alert PPE events + trips CI gate
        tracemalloc.start()
        meter3 = BillingMeter()
        res3 = asyncio.run(run_monitor(cfg, state_store=store, billing=meter3, allow_private_urls=True))
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        self.assertTrue(res3.should_fail_ci)
        self.assertEqual(res3.breaking_findings, 2)
        self.assertEqual(res3.billing["countsByEvent"]["breaking-change-alert"], 2)
        self.assertLess(peak_bytes, 15 * 1024 * 1024, msg="Peak traced memory should stay well below 15 MiB")
        md = render_markdown_report(res3)
        self.assertIn("RESPONSE_FIELD_REMOVED", md)
        self.assertIn("**CI Breaking Gate**: `FAIL`", md)

    def test_ppe_budget_cap_stops_gracefully(self) -> None:
        base_url = f"http://127.0.0.1:{self.port}"
        cfg = MonitorConfig.from_input(
            {
                "compareMode": "latest_entries",
                "targets": [
                    {"name": "T1", "sourceType": "openapi", "url": f"{base_url}/openapi.json"},
                    {"name": "T2", "sourceType": "rss_atom", "url": f"{base_url}/changelog.rss"},
                ],
            },
            allow_private_urls=True,
        )
        # Allow start ($0.005) + first target ($0.010) = $0.015, block second target ($0.005)
        meter = BillingMeter(max_charge_usd=0.015)
        res = asyncio.run(run_monitor(cfg, billing=meter, allow_private_urls=True))
        self.assertLessEqual(res.billing["estimatedGrossUsd"], 0.015)
        self.assertTrue(res.billing["limitReached"] or res.target_statuses[1].status in ("SKIPPED_BUDGET_LIMIT", "OK"))


if __name__ == "__main__":
    unittest.main()
