"""Zero-dependency MCP (Model Context Protocol) JSON-RPC 2.0 stdio server."""

from __future__ import annotations

import asyncio
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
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


def make_mcp_http_server(
    host: str = "127.0.0.1",
    port: int = 8080,
) -> ThreadingHTTPServer:
    """Create a Hosted/Streamable JSON-RPC 2.0 HTTP server wrapping handle_mcp_request."""

    class _McpHttpHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_json(self, status: int, payload: Any) -> None:
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:  # noqa: N802
            if self.path in ("/", "/health", "/healthz"):
                self._send_json(
                    200,
                    {
                        "status": "ok",
                        "server": SERVER_INFO["name"],
                        "version": SERVER_INFO["version"],
                        "mcp_endpoint": "/mcp",
                    },
                )
                return
            self._send_json(404, {"error": "Not found"})

        def do_POST(self) -> None:  # noqa: N802
            if self.path not in ("/mcp", "/"):
                self._send_json(404, {"error": "Not found"})
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                self._send_json(400, {"error": "Invalid Content-Length"})
                return
            if length <= 0 or length > 1_048_576:
                self._send_json(400, {"error": "Invalid request body size"})
                return
            raw = self.rfile.read(length)
            try:
                req_obj = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                self._send_json(
                    400,
                    {
                        "jsonrpc": "2.0",
                        "id": None,
                        "error": {"code": -32700, "message": f"Parse error: {exc}"},
                    },
                )
                return
            resp = asyncio.run(handle_mcp_request(req_obj))
            if resp is None:
                self.send_response(204)
                self.end_headers()
                return
            self._send_json(200, resp)

    return ThreadingHTTPServer((host, port), _McpHttpHandler)


def run_mcp_http(host: str = "127.0.0.1", port: int = 8080) -> int:
    httpd = make_mcp_http_server(host=host, port=port)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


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
