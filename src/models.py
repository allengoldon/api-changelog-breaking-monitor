"""Typed data models, input validation, and URL safety guards."""

from __future__ import annotations

import ipaddress
import socket
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urlparse

VALID_SOURCE_TYPES = frozenset(
    {"auto", "openapi", "rss_atom", "github_releases", "html_changelog"}
)
VALID_COMPARE_MODES = frozenset(
    {"stateful_kv_store", "baseline_diff", "latest_entries"}
)
VALID_SEVERITIES = ("BREAKING", "SECURITY", "DEPRECATION", "CHANGED", "ADDED")
SEVERITY_ORDER = {sev: idx for idx, sev in enumerate(VALID_SEVERITIES)}

BLOCKED_HOSTNAMES = frozenset(
    {
        "localhost",
        "localhost.localdomain",
        "metadata.google.internal",
        "metadata",
    }
)


class InputValidationError(ValueError):
    """Raised when Actor input fails schema or safety validation."""


class UnsafeUrlError(ValueError):
    """Raised when a target URL violates SSRF or scheme restrictions."""


_PROXY_FAKE_IP_NET = ipaddress.ip_network("198.18.0.0/15")


def _is_blocked_ip(ip_obj: ipaddress.IPv4Address | ipaddress.IPv6Address, *, allow_proxy_fake_ip: bool) -> bool:
    if allow_proxy_fake_ip and isinstance(ip_obj, ipaddress.IPv4Address) and ip_obj in _PROXY_FAKE_IP_NET:
        return False
    return bool(
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_public_url(url: str, *, allow_private_urls: bool = False) -> str:
    """Validate that a target URL is HTTP(S) and not targeting private/internal hosts."""
    if not isinstance(url, str) or not url.strip():
        raise UnsafeUrlError("Target URL must be a non-empty string.")
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme not in ("http", "https"):
        raise UnsafeUrlError(f"Unsupported URL scheme: {parsed.scheme!r}. Only http/https allowed.")
    host = (parsed.hostname or "").strip().lower()
    if not host:
        raise UnsafeUrlError("Target URL is missing a hostname.")
    if allow_private_urls:
        return cleaned

    if host in BLOCKED_HOSTNAMES or host.endswith(".local") or host.endswith(".internal"):
        raise UnsafeUrlError(f"Blocked non-public hostname: {host!r}")

    # Direct IP literal check (strict: block all non-global IPs including RFC 2544)
    try:
        ip_obj = ipaddress.ip_address(host)
        if _is_blocked_ip(ip_obj, allow_proxy_fake_ip=False):
            raise UnsafeUrlError(f"Blocked non-public IP address: {host!r}")
        return cleaned
    except ValueError:
        pass

    # Best-effort DNS resolution guard (permits RFC 2544 198.18.0.0/15 transparent-proxy synthetic DNS for public domains)
    try:
        infos = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80))
        for info in infos:
            addr = info[4][0]
            ip_obj = ipaddress.ip_address(addr)
            if _is_blocked_ip(ip_obj, allow_proxy_fake_ip=True):
                raise UnsafeUrlError(f"Hostname {host!r} resolved to blocked non-public IP {addr!r}")
    except socket.gaierror:
        # Leave unreachable host handling to the HTTP fetcher
        pass

    return cleaned


@dataclass
class MonitorTarget:
    name: str
    source_type: str = "auto"
    url: str | None = None
    baseline_url: str | None = None
    baseline_document: dict[str, Any] | None = None
    current_document: dict[str, Any] | None = None
    keywords: list[str] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any], *, allow_private_urls: bool = False) -> MonitorTarget:
        if not isinstance(raw, dict):
            raise InputValidationError("Each target entry must be a JSON object.")
        name = str(raw.get("name") or "").strip()
        if not name:
            raise InputValidationError("Each target requires a non-empty 'name'.")
        source_type = str(raw.get("sourceType") or raw.get("source_type") or "auto").strip().lower()
        if source_type not in VALID_SOURCE_TYPES:
            raise InputValidationError(
                f"Invalid sourceType {source_type!r} for target {name!r}. "
                f"Expected one of {sorted(VALID_SOURCE_TYPES)}."
            )

        url = raw.get("url")
        baseline_url = raw.get("baselineUrl") or raw.get("baseline_url")
        baseline_doc = raw.get("baselineDocument") or raw.get("baseline_document")
        current_doc = raw.get("currentDocument") or raw.get("current_document")

        if url is not None:
            url = validate_public_url(str(url), allow_private_urls=allow_private_urls)
        if baseline_url is not None:
            baseline_url = validate_public_url(str(baseline_url), allow_private_urls=allow_private_urls)

        if not url and current_doc is None:
            raise InputValidationError(
                f"Target {name!r} must provide either 'url' or inline 'currentDocument'."
            )
        if baseline_doc is not None and not isinstance(baseline_doc, dict):
            raise InputValidationError(f"Target {name!r} 'baselineDocument' must be an object.")
        if current_doc is not None and not isinstance(current_doc, dict):
            raise InputValidationError(f"Target {name!r} 'currentDocument' must be an object.")

        raw_kw = raw.get("keywords") or []
        if not isinstance(raw_kw, list):
            raise InputValidationError(f"Target {name!r} 'keywords' must be a list of strings.")
        keywords = [str(k).strip() for k in raw_kw if str(k).strip()]

        return cls(
            name=name,
            source_type=source_type,
            url=url,
            baseline_url=baseline_url,
            baseline_document=baseline_doc,
            current_document=current_doc,
            keywords=keywords,
        )


@dataclass
class MonitorConfig:
    targets: list[MonitorTarget]
    compare_mode: str = "stateful_kv_store"
    state_store_name: str = "api-changelog-monitor-state"
    severity_filter: tuple[str, ...] = VALID_SEVERITIES
    max_entries_per_target: int = 25
    request_timeout_sec: int = 20
    fail_on_breaking: bool = False

    @classmethod
    def from_input(cls, raw: dict[str, Any], *, allow_private_urls: bool = False) -> MonitorConfig:
        if not isinstance(raw, dict):
            raise InputValidationError("Actor input must be a JSON object.")
        raw_targets = raw.get("targets")
        if not isinstance(raw_targets, list) or not raw_targets:
            raise InputValidationError("Input must include a non-empty 'targets' array.")
        targets = [
            MonitorTarget.from_dict(item, allow_private_urls=allow_private_urls)
            for item in raw_targets
        ]

        compare_mode = str(raw.get("compareMode") or "stateful_kv_store").strip()
        if compare_mode not in VALID_COMPARE_MODES:
            raise InputValidationError(
                f"Invalid compareMode {compare_mode!r}. Expected one of {sorted(VALID_COMPARE_MODES)}."
            )

        state_store_name = str(raw.get("stateStoreName") or "api-changelog-monitor-state").strip()
        if not state_store_name:
            state_store_name = "api-changelog-monitor-state"

        raw_sev = raw.get("severityFilter")
        if raw_sev is None:
            severity_filter = VALID_SEVERITIES
        else:
            if not isinstance(raw_sev, list) or not raw_sev:
                raise InputValidationError("'severityFilter' must be a non-empty list.")
            normalized = []
            for s in raw_sev:
                upper = str(s).strip().upper()
                if upper not in SEVERITY_ORDER:
                    raise InputValidationError(f"Unsupported severity {s!r}.")
                if upper not in normalized:
                    normalized.append(upper)
            severity_filter = tuple(normalized)

        max_entries = int(raw.get("maxEntriesPerTarget", 25))
        if max_entries < 1 or max_entries > 200:
            raise InputValidationError("'maxEntriesPerTarget' must be between 1 and 200.")

        timeout_sec = int(raw.get("requestTimeoutSec", 20))
        if timeout_sec < 3 or timeout_sec > 60:
            raise InputValidationError("'requestTimeoutSec' must be between 3 and 60.")

        fail_on_breaking = bool(raw.get("failOnBreaking", False))
        return cls(
            targets=targets,
            compare_mode=compare_mode,
            state_store_name=state_store_name,
            severity_filter=severity_filter,
            max_entries_per_target=max_entries,
            request_timeout_sec=timeout_sec,
            fail_on_breaking=fail_on_breaking,
        )


@dataclass
class ChangeFinding:
    target_name: str
    source_type: str
    source_url: str
    severity: str
    change_code: str
    path_or_id: str
    title: str
    summary: str
    matched_signals: list[str] = field(default_factory=list)
    published_at: str = ""
    link: str = ""
    is_new: bool = True
    detected_at: str = ""

    def to_dataset_item(self) -> dict[str, Any]:
        return {
            "targetName": self.target_name,
            "sourceType": self.source_type,
            "sourceUrl": self.source_url,
            "severity": self.severity,
            "changeCode": self.change_code,
            "pathOrId": self.path_or_id,
            "title": self.title,
            "summary": self.summary,
            "matchedSignals": list(self.matched_signals),
            "publishedAt": self.published_at,
            "link": self.link,
            "isNew": self.is_new,
            "detectedAt": self.detected_at,
        }
