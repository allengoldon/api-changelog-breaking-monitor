"""Validation tests for .actor schemas, MCP JSON-RPC 2.0 server, and local CLI."""

from __future__ import annotations

import asyncio
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ACTOR_ROOT = Path(__file__).resolve().parents[1]
if str(ACTOR_ROOT) not in sys.path:
    sys.path.insert(0, str(ACTOR_ROOT))

from src.mcp_server import handle_mcp_request  # noqa: E402


class TestMCPAndSchemas(unittest.TestCase):
    def test_actor_metadata_and_schemas_are_valid(self) -> None:
        actor_dir = ACTOR_ROOT / ".actor"
        actor_json = json.loads((actor_dir / "actor.json").read_text(encoding="utf-8"))
        self.assertEqual(actor_json["actorSpecification"], 1)
        self.assertEqual(actor_json["name"], "api-changelog-breaking-monitor")
        self.assertTrue((ACTOR_ROOT / "Dockerfile").is_file())
        self.assertTrue((ACTOR_ROOT / "README.md").is_file())
        self.assertTrue((ACTOR_ROOT / "requirements.txt").is_file())

        input_schema = json.loads((actor_dir / "input_schema.json").read_text(encoding="utf-8"))
        self.assertEqual(input_schema["type"], "object")
        self.assertIn("targets", input_schema["properties"])
        self.assertIn("targets", input_schema["required"])

        output_schema = json.loads((actor_dir / "output_schema.json").read_text(encoding="utf-8"))
        self.assertEqual(output_schema["actorOutputSchemaVersion"], 1)

        dataset_schema = json.loads((actor_dir / "dataset_schema.json").read_text(encoding="utf-8"))
        self.assertIn("overview", dataset_schema["views"])

        ppe_plan = json.loads((actor_dir / "pay_per_event_plan.json").read_text(encoding="utf-8"))
        self.assertEqual(ppe_plan["pricingModel"], "PAY_PER_EVENT")
        self.assertGreaterEqual(ppe_plan["unitEconomicsEstimate"]["estimatedNetCreatorMarginPct"], 65.0)

    def test_mcp_initialize_list_and_diff_tool_call(self) -> None:
        init_resp = asyncio.run(handle_mcp_request({"jsonrpc": "2.0", "id": 1, "method": "initialize"}))
        assert init_resp is not None
        self.assertEqual(init_resp["result"]["serverInfo"]["name"], "api-changelog-breaking-monitor")

        list_resp = asyncio.run(handle_mcp_request({"jsonrpc": "2.0", "id": 2, "method": "tools/list"}))
        assert list_resp is not None
        tool_names = {t["name"] for t in list_resp["result"]["tools"]}
        self.assertEqual(tool_names, {"diff_openapi_specs", "check_api_changelogs"})

        call_resp = asyncio.run(
            handle_mcp_request(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "diff_openapi_specs",
                        "arguments": {
                            "name": "InlineTest",
                            "baselineDocument": {
                                "openapi": "3.0.3",
                                "info": {"title": "T", "version": "1.0"},
                                "paths": {"/old": {"get": {"responses": {"200": {"description": "ok"}}}}},
                            },
                            "currentDocument": {
                                "openapi": "3.0.3",
                                "info": {"title": "T", "version": "2.0"},
                                "paths": {},
                            },
                        },
                    },
                }
            )
        )
        assert call_resp is not None
        self.assertFalse(call_resp["result"]["isError"])
        payload = json.loads(call_resp["result"]["content"][0]["text"])
        self.assertEqual(payload["summary"]["breakingFindings"], 1)
        self.assertEqual(payload["findings"][0]["changeCode"], "ENDPOINT_PATH_REMOVED")

    def test_local_cli_inline_diff_and_ci_exit_code(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            inp = Path(tmp) / "input.json"
            out = Path(tmp) / "output.json"
            inp.write_text(
                json.dumps(
                    {
                        "compareMode": "baseline_diff",
                        "failOnBreaking": True,
                        "targets": [
                            {
                                "name": "CLI Spec",
                                "sourceType": "openapi",
                                "baselineDocument": {
                                    "openapi": "3.0.3",
                                    "info": {"title": "CLI", "version": "1.0"},
                                    "paths": {"/ping": {"get": {"responses": {"200": {"description": "ok"}}}}},
                                },
                                "currentDocument": {
                                    "openapi": "3.0.3",
                                    "info": {"title": "CLI", "version": "2.0"},
                                    "paths": {},
                                },
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            proc = subprocess.run(
                [sys.executable, "-B", "-m", "src.main", "--input", str(inp), "--output", str(out)],
                cwd=str(ACTOR_ROOT),
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            self.assertEqual(proc.returncode, 1, msg=f"Expected CI fail code 1, stderr={proc.stderr}")
            saved = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(saved["summary"]["breakingFindings"], 1)


if __name__ == "__main__":
    unittest.main()
