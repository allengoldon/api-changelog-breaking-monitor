"""Zero-dependency MCP (Model Context Protocol) JSON-RPC 2.0 stdio server."""

from __future__ import annotations

import asyncio
import json
import sys
from typing import Any

from .engine import render_markdown_report, run_monitor
from .models import MonitorConfig

SERVER_INFO = {
    "name": "api-changelog-breaking-monitor",
    "version": "1.0.0",
}

MCP_TOOLS = [
    {
        "name": "diff_openapi_specs",
        "description": (
            "Semantically diff two OpenAPI 3.x or Swagger 2.0 JSON specifications "
            "(by public HTTPS URL or inline JSON) and classify breaking changes, "
            "deprecations, and additions."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "API label."},
                "baselineUrl": {"type": "string", "description": "Public HTTPS URL of baseline OpenAPI JSON."},
                "currentUrl": {"type": "string", "description": "Public HTTPS URL of current OpenAPI JSON."},
                "baselineDocument": {"type": "object", "description": "Inline baseline OpenAPI JSON object."},
                "currentDocument": {"type": "object", "description": "Inline current OpenAPI JSON object."},
            },
            "required": ["name"],
        },
    },
    {
        "name": "check_api_changelogs",
        "description": (
            "Inspect public RSS/Atom feeds, GitHub Releases, or HTML API changelog pages "
            "and classify entries into BREAKING, SECURITY, DEPRECATION, CHANGED, or ADDED."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "targets": {
                    "type": "array",
                    "description": "List of target objects with 'name', 'url', and optional 'sourceType' & 'keywords'.",
                    "items": {"type": "object"},
                },
                "maxEntriesPerTarget": {"type": "integer", "default": 15},
            },
            "required": ["targets"],
        },
    },
]


async def handle_mcp_request(
    req: dict[str, Any],
    *,
    allow_private_urls: bool = False,
) -> dict[str, Any] | None:
    """Process a single JSON-RPC 2.0 MCP message."""
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}

    # JSON-RPC notifications have no id and require no response
    if method == "notifications/initialized":
        return None

    if method == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": SERVER_INFO,
            },
        }

    if method == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {"tools": MCP_TOOLS},
        }

    if method == "tools/call":
        tool_name = params.get("name")
        arguments = params.get("arguments") or {}
        try:
            if tool_name == "diff_openapi_specs":
                target_dict: dict[str, Any] = {
                    "name": arguments.get("name") or "OpenAPI Spec",
                    "sourceType": "openapi",
                }
                if arguments.get("currentUrl"):
                    target_dict["url"] = arguments["currentUrl"]
                if arguments.get("baselineUrl"):
                    target_dict["baselineUrl"] = arguments["baselineUrl"]
                if arguments.get("baselineDocument") is not None:
                    target_dict["baselineDocument"] = arguments["baselineDocument"]
                if arguments.get("currentDocument") is not None:
                    target_dict["currentDocument"] = arguments["currentDocument"]
                cfg = MonitorConfig.from_input(
                    {"targets": [target_dict], "compareMode": "baseline_diff"},
                    allow_private_urls=allow_private_urls,
                )
            elif tool_name == "check_api_changelogs":
                cfg = MonitorConfig.from_input(
                    {
                        "targets": arguments.get("targets") or [],
                        "compareMode": "latest_entries",
                        "maxEntriesPerTarget": int(arguments.get("maxEntriesPerTarget", 15)),
                    },
                    allow_private_urls=allow_private_urls,
                )
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"},
                }

            result = await run_monitor(cfg, allow_private_urls=allow_private_urls)
            structured = {
                "summary": result.to_summary_dict(),
                "findings": [f.to_dataset_item() for f in result.findings],
                "markdown": render_markdown_report(result),
            }
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(structured, ensure_ascii=False, indent=2),
                        }
                    ],
                    "isError": False,
                },
            }
        except Exception as exc:
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {
                    "content": [{"type": "text", "text": f"Error: {exc}"}],
                    "isError": True,
                },
            }

    return {
        "jsonrpc": "2.0",
        "id": req_id,
        "error": {"code": -32601, "message": f"Method not found: {method}"},
    }


def serve_stdio() -> int:
    """Serve newline-delimited JSON-RPC 2.0 MCP requests over stdin/stdout."""
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError as exc:
            resp = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {exc}"},
            }
            sys.stdout.write(json.dumps(resp) + "\n")
            sys.stdout.flush()
            continue

        resp = asyncio.run(handle_mcp_request(req))
        if resp is not None:
            sys.stdout.write(json.dumps(resp, ensure_ascii=False) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    sys.exit(serve_stdio())
