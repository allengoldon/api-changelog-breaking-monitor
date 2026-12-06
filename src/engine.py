"""End-to-end monitoring orchestrator, state persistence, and Markdown digest generator."""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import json
from dataclasses import dataclass, field
from typing import Any, Protocol

from .billing import BillingMeter
from .changelog_parser import (
    entries_to_findings,
    parse_github_releases_json,
    parse_html_changelog,
    parse_rss_or_atom,
)
from .fetcher import FetchResult, fetch_url
from .models import ChangeFinding, MonitorConfig, MonitorTarget, SEVERITY_ORDER
from .openapi_diff import diff_openapi_documents, fingerprint_spec, is_openapi_document


class AsyncStateStore(Protocol):
    async def get_value(self, key: str) -> Any: ...
    async def set_value(self, key: str, value: Any) -> None: ...


class MemoryStateStore:
    """In-memory Key-Value Store used for stateless runs and automated tests."""

    def __init__(self, initial: dict[str, Any] | None = None) -> None:
        self._data: dict[str, Any] = dict(initial or {})

    async def get_value(self, key: str) -> Any:
        return self._data.get(key)

    async def set_value(self, key: str, value: Any) -> None:
        self._data[key] = value


@dataclass
class TargetStatus:
    name: str
    resolved_source_type: str
    url: str
    status: str  # OK | NOT_MODIFIED | BASELINE_INITIALIZED | ERROR
    findings_count: int = 0
    breaking_count: int = 0
    security_count: int = 0
    deprecation_count: int = 0
    error: str | None = None


@dataclass
class MonitorRunResult:
    detected_at: str
    targets_checked: int
    total_findings: int
    breaking_findings: int
    security_findings: int
    deprecation_findings: int
    should_fail_ci: bool
    findings: list[ChangeFinding] = field(default_factory=list)
    target_statuses: list[TargetStatus] = field(default_factory=list)
    billing: dict[str, Any] = field(default_factory=dict)

    def to_summary_dict(self) -> dict[str, Any]:
        return {
            "detectedAt": self.detected_at,
            "targetsChecked": self.targets_checked,
            "totalFindings": self.total_findings,
            "breakingFindings": self.breaking_findings,
            "securityFindings": self.security_findings,
            "deprecationFindings": self.deprecation_findings,
            "shouldFailCi": self.should_fail_ci,
            "billing": self.billing,
            "targets": [
                {
                    "name": t.name,
                    "sourceType": t.resolved_source_type,
                    "url": t.url,
                    "status": t.status,
                    "findingsCount": t.findings_count,
                    "breakingCount": t.breaking_count,
                    "securityCount": t.security_count,
                    "deprecationCount": t.deprecation_count,
                    "error": t.error,
                }
                for t in self.target_statuses
            ],
        }


def _state_key(target: MonitorTarget) -> str:
    seed = f"{target.name}|{target.url or 'inline'}".encode("utf-8")
    digest = hashlib.sha256(seed).hexdigest()[:16]
    return f"snapshot-{digest}"


def detect_source_type(target: MonitorTarget, body: str, content_type: str) -> str:
    """Infer concrete source type from explicit setting, URL, headers, and payload."""
    if target.source_type != "auto":
        return target.source_type
    if target.current_document is not None:
        return "openapi"

    url_lower = (target.url or "").lower()
    ctype_lower = content_type.lower()
    stripped = body.lstrip()

    if stripped.startswith("{") or stripped.startswith("["):
        try:
            parsed = json.loads(stripped)
            if is_openapi_document(parsed):
                return "openapi"
            if isinstance(parsed, list) and parsed and isinstance(parsed[0], dict) and "tag_name" in parsed[0]:
                return "github_releases"
            if isinstance(parsed, dict) and "tag_name" in parsed:
                return "github_releases"
        except json.JSONDecodeError:
            pass

    if "api.github.com/repos/" in url_lower and "/releases" in url_lower:
        return "github_releases"
    if (
        "xml" in ctype_lower
        or "rss" in ctype_lower
        or "atom" in ctype_lower
        or url_lower.endswith((".rss", ".atom", ".xml"))
        or stripped.startswith(("<?xml", "<rss", "<feed"))
    ):
        return "rss_atom"
    return "html_changelog"


def render_markdown_report(result: MonitorRunResult) -> str:
    """Generate a concise Markdown digest suitable for Slack, GitHub Issues, or MCP agents."""
    lines = [
        "# API Changelog & Breaking-Change Digest",
        "",
        f"- **Detected At (UTC)**: `{result.detected_at}`",
        f"- **Targets Checked**: `{result.targets_checked}`",
        f"- **Total Findings**: `{result.total_findings}` (`BREAKING: {result.breaking_findings}`, `SECURITY: {result.security_findings}`, `DEPRECATION: {result.deprecation_findings}`)",
        f"- **CI Breaking Gate**: `{'FAIL' if result.should_fail_ci else 'PASS'}`",
        "",
        "## Target Status",
        "",
        "| Target | Type | Status | Findings | Breaking | Security |",
        "|---|---|---|---:|---:|---:|",
    ]
    for ts in result.target_statuses:
        lines.append(
            f"| {ts.name} | `{ts.resolved_source_type}` | `{ts.status}` | {ts.findings_count} | {ts.breaking_count} | {ts.security_count} |"
        )

    if result.findings:
        lines.extend(["", "## Findings", ""])
        for f in result.findings:
            badge = f"[{f.severity}]"
            lines.append(f"- **{badge} `{f.target_name}` · `{f.change_code}`** — {f.title}")
            if f.summary and f.summary != f.title:
                lines.append(f"  - {f.summary}")
    else:
        lines.extend(["", "_No matching changes detected._"])

    return "\n".join(lines) + "\n"


async def run_monitor(
    config: MonitorConfig,
    *,
    state_store: AsyncStateStore | None = None,
    billing: BillingMeter | None = None,
    allow_private_urls: bool = False,
    charge_start_event: bool = True,
) -> MonitorRunResult:
    """Execute full monitoring pipeline across all configured targets."""
    detected_at = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    store = state_store if state_store is not None else MemoryStateStore()
    meter = billing if billing is not None else BillingMeter()

    if charge_start_event:
        await meter.charge("apify-actor-start", 1)

    all_findings: list[ChangeFinding] = []
    target_statuses: list[TargetStatus] = []
    allowed_severities = set(config.severity_filter)

    for target in config.targets:
        if meter.limit_reached:
            target_statuses.append(
                TargetStatus(
                    name=target.name,
                    resolved_source_type=target.source_type,
                    url=target.url or "inline://document",
                    status="SKIPPED_BUDGET_LIMIT",
                    error="PPE charge limit reached before inspecting this target.",
                )
            )
            continue

        skey = _state_key(target)
        prior_state = (
            await store.get_value(skey)
            if config.compare_mode == "stateful_kv_store"
            else None
        )
        if not isinstance(prior_state, dict):
            prior_state = {}

        try:
            fetched: FetchResult | None = None
            raw_body = ""
            content_type = ""

            if target.current_document is not None:
                raw_body = json.dumps(target.current_document)
                content_type = "application/json"
            elif target.url:
                fetched = await asyncio.to_thread(
                    fetch_url,
                    target.url,
                    timeout_sec=config.request_timeout_sec,
                    etag=prior_state.get("etag") if config.compare_mode == "stateful_kv_store" else None,
                    last_modified=prior_state.get("last_modified") if config.compare_mode == "stateful_kv_store" else None,
                    allow_private_urls=allow_private_urls,
                )
                if fetched.not_modified:
                    resolved = str(prior_state.get("source_type") or target.source_type)
                    await meter.charge(
                        "openapi-spec-diff" if resolved == "openapi" else "changelog-target-checked",
                        1,
                    )
                    target_statuses.append(
                        TargetStatus(
                            name=target.name,
                            resolved_source_type=resolved,
                            url=target.url,
                            status="NOT_MODIFIED",
                        )
                    )
                    continue
                raw_body = fetched.body
                content_type = fetched.content_type

            resolved_type = detect_source_type(target, raw_body, content_type)
            target_findings: list[ChangeFinding] = []
            status_label = "OK"

            if resolved_type == "openapi":
                await meter.charge("openapi-spec-diff", 1)
                current_doc = (
                    target.current_document
                    if target.current_document is not None
                    else json.loads(raw_body)
                )
                if not is_openapi_document(current_doc):
                    raise ValueError(
                        f"Target {target.name!r} payload is not a valid OpenAPI 3.x / Swagger 2.0 JSON document."
                    )

                baseline_doc: dict[str, Any] | None = None
                if target.baseline_document is not None:
                    baseline_doc = target.baseline_document
                elif target.baseline_url:
                    base_fetch = await asyncio.to_thread(
                        fetch_url,
                        target.baseline_url,
                        timeout_sec=config.request_timeout_sec,
                        allow_private_urls=allow_private_urls,
                    )
                    baseline_doc = json.loads(base_fetch.body)
                elif config.compare_mode == "stateful_kv_store" and isinstance(prior_state.get("spec_doc"), dict):
                    baseline_doc = prior_state["spec_doc"]

                current_fp = fingerprint_spec(current_doc)
                if baseline_doc is None:
                    status_label = "BASELINE_INITIALIZED"
                    # Emit one informative baseline record when in latest_entries or first stateful run
                    if config.compare_mode == "latest_entries":
                        path_count = len(current_doc.get("paths") or {})
                        version = str((current_doc.get("info") or {}).get("version") or "unknown")
                        target_findings.append(
                            ChangeFinding(
                                target_name=target.name,
                                source_type="openapi",
                                source_url=target.url or "inline://currentDocument",
                                severity="ADDED",
                                change_code="OPENAPI_BASELINE_INDEXED",
                                path_or_id="info.version",
                                title=f"Indexed OpenAPI spec v{version} ({path_count} paths)",
                                summary=f"Snapshot fingerprint {current_fp[:12]} stored with {path_count} paths.",
                                matched_signals=["baseline_indexed"],
                                published_at=version,
                                link=target.url or "",
                                is_new=True,
                                detected_at=detected_at,
                            )
                        )
                else:
                    if fingerprint_spec(baseline_doc) != current_fp:
                        target_findings = diff_openapi_documents(
                            baseline_doc,
                            current_doc,
                            target_name=target.name,
                            source_url=target.url or "inline://currentDocument",
                            detected_at=detected_at,
                        )

                if config.compare_mode == "stateful_kv_store":
                    await store.set_value(
                        skey,
                        {
                            "source_type": "openapi",
                            "fingerprint": current_fp,
                            "etag": fetched.etag if fetched else None,
                            "last_modified": fetched.last_modified if fetched else None,
                            "spec_doc": current_doc,
                            "updated_at": detected_at,
                        },
                    )
            else:
                await meter.charge("changelog-target-checked", 1)
                if resolved_type == "rss_atom":
                    entries = parse_rss_or_atom(
                        raw_body, target.url or "", max_entries=config.max_entries_per_target
                    )
                elif resolved_type == "github_releases":
                    entries = parse_github_releases_json(
                        raw_body, target.url or "", max_entries=config.max_entries_per_target
                    )
                else:
                    entries = parse_html_changelog(
                        raw_body, target.url or "", max_entries=config.max_entries_per_target
                    )

                prior_hashes = prior_state.get("entry_hashes") if isinstance(prior_state.get("entry_hashes"), dict) else {}
                has_prior = bool(prior_hashes)
                only_new = config.compare_mode == "stateful_kv_store" and has_prior

                target_findings = entries_to_findings(
                    entries,
                    target_name=target.name,
                    source_type=resolved_type,
                    source_url=target.url or "",
                    detected_at=detected_at,
                    keywords=target.keywords,
                    seen_hashes=prior_hashes,
                    only_new=only_new,
                )

                if config.compare_mode == "stateful_kv_store":
                    new_hashes = dict(prior_hashes)
                    for e in entries:
                        new_hashes[e.entry_id] = e.content_hash()
                    # Keep snapshot map compact (latest 500 IDs)
                    if len(new_hashes) > 500:
                        for old_k in list(new_hashes.keys())[:-500]:
                            del new_hashes[old_k]
                    await store.set_value(
                        skey,
                        {
                            "source_type": resolved_type,
                            "etag": fetched.etag if fetched else None,
                            "last_modified": fetched.last_modified if fetched else None,
                            "entry_hashes": new_hashes,
                            "updated_at": detected_at,
                        },
                    )

            # Filter, sort by severity, and cap
            filtered = [f for f in target_findings if f.severity in allowed_severities]
            filtered.sort(key=lambda x: SEVERITY_ORDER.get(x.severity, 99))
            filtered = filtered[: config.max_entries_per_target]

            # Per-unit PPE charging for high-severity breaking/security alerts
            emitted: list[ChangeFinding] = []
            for finding in filtered:
                if finding.severity in ("BREAKING", "SECURITY") and finding.is_new:
                    ok = await meter.charge("breaking-change-alert", 1)
                    if not ok:
                        break
                emitted.append(finding)

            all_findings.extend(emitted)
            target_statuses.append(
                TargetStatus(
                    name=target.name,
                    resolved_source_type=resolved_type,
                    url=target.url or "inline://currentDocument",
                    status=status_label,
                    findings_count=len(emitted),
                    breaking_count=sum(1 for f in emitted if f.severity == "BREAKING"),
                    security_count=sum(1 for f in emitted if f.severity == "SECURITY"),
                    deprecation_count=sum(1 for f in emitted if f.severity == "DEPRECATION"),
                )
            )
        except Exception as exc:
            target_statuses.append(
                TargetStatus(
                    name=target.name,
                    resolved_source_type=target.source_type,
                    url=target.url or "inline://currentDocument",
                    status="ERROR",
                    error=f"{type(exc).__name__}: {exc}",
                )
            )

    breaking_total = sum(1 for f in all_findings if f.severity == "BREAKING")
    security_total = sum(1 for f in all_findings if f.severity == "SECURITY")
    deprecation_total = sum(1 for f in all_findings if f.severity == "DEPRECATION")
    charge_summary = meter.summary()

    return MonitorRunResult(
        detected_at=detected_at,
        targets_checked=len(config.targets),
        total_findings=len(all_findings),
        breaking_findings=breaking_total,
        security_findings=security_total,
        deprecation_findings=deprecation_total,
        should_fail_ci=bool(config.fail_on_breaking and breaking_total > 0),
        findings=all_findings,
        target_statuses=target_statuses,
        billing={
            "totalEvents": charge_summary.total_events,
            "estimatedGrossUsd": charge_summary.estimated_gross_usd,
            "countsByEvent": charge_summary.counts_by_event,
            "limitReached": charge_summary.limit_reached,
        },
    )
