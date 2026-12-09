"""Apify Actor async entrypoint with deterministic local CLI fallback."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any

from .billing import BillingMeter
from .engine import MemoryStateStore, render_markdown_report, run_monitor
from .models import MonitorConfig


class FileStateStore:
    """Simple JSON file Key-Value Store for local CLI scheduled runs."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._data: dict[str, Any] = {}
        if path.is_file():
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    self._data = loaded
            except (OSError, json.JSONDecodeError):
                self._data = {}

    async def get_value(self, key: str) -> Any:
        return self._data.get(key)

    async def set_value(self, key: str, value: Any) -> None:
        self._data[key] = value
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self._data, ensure_ascii=False, indent=2), encoding="utf-8")


async def run_apify_actor() -> int:
    """Run inside the official Apify Actor runtime with Pay-Per-Event charging."""
    from apify import Actor  # type: ignore[import-not-found]

    async with Actor:
        raw_input = await Actor.get_input() or {}
        config = MonitorConfig.from_input(raw_input)

        kv_store = (
            await Actor.open_key_value_store(name=config.state_store_name)
            if config.compare_mode == "stateful_kv_store"
            else MemoryStateStore()
        )

        async def _apify_charge(event_name: str, count: int) -> Any:
            return await Actor.charge(event_name=event_name, count=count)

        meter = BillingMeter(charge_fn=_apify_charge)
        result = await run_monitor(config, state_store=kv_store, billing=meter)

        if result.findings:
            await Actor.push_data([f.to_dataset_item() for f in result.findings])

        await Actor.set_value("SUMMARY", result.to_summary_dict())
        await Actor.set_value("REPORT.md", render_markdown_report(result), content_type="text/markdown")

        if result.should_fail_ci:
            await Actor.fail(
                status_message=f"CI gate failed: {result.breaking_findings} BREAKING change(s) detected."
            )
            return 1
        return 0


async def run_local_cli(args: argparse.Namespace) -> int:
    """Execute locally from an input JSON file without requiring Apify Cloud credentials."""
    raw_input = json.loads(Path(args.input).read_text(encoding="utf-8"))
    config = MonitorConfig.from_input(raw_input, allow_private_urls=args.allow_private_urls)
    store = FileStateStore(Path(args.state_file)) if args.state_file else MemoryStateStore()
    result = await run_monitor(config, state_store=store, allow_private_urls=args.allow_private_urls)

    payload = {
        "summary": result.to_summary_dict(),
        "findings": [f.to_dataset_item() for f in result.findings],
    }
    if args.output:
        Path(args.output).write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    if args.markdown:
        print(render_markdown_report(result))
    else:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 1 if result.should_fail_ci else 0


def main() -> int:
    parser = argparse.ArgumentParser(description="API Changelog & Breaking-Change Monitor")
    parser.add_argument("--input", type=str, default=None, help="Run locally using input JSON file")
    parser.add_argument("--output", type=str, default=None, help="Write JSON output to file")
    parser.add_argument("--state-file", type=str, default=None, help="Optional JSON state file for stateful diffing")
    parser.add_argument("--markdown", action="store_true", help="Print Markdown digest instead of JSON")
    parser.add_argument("--allow-private-urls", action="store_true", help="Allow localhost URLs for local testing")
    parser.add_argument("--mcp", action="store_true", help="Run as a JSON-RPC 2.0 stdio MCP server")
    args = parser.parse_args()

    if args.mcp:
        from .mcp_server import serve_stdio

        return serve_stdio()
    if args.input:
        return asyncio.run(run_local_cli(args))
    try:
        import apify  # noqa: F401  # type: ignore[import-not-found]
    except ImportError:
        parser.print_help()
        return 2
    return asyncio.run(run_apify_actor())


if __name__ == "__main__":
    sys.exit(main())
