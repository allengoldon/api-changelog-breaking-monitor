"""Semantic OpenAPI 3.x & Swagger 2.0 breaking-change diff engine (0-LLM, pure stdlib)."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from .models import ChangeFinding

HTTP_METHODS = ("get", "post", "put", "patch", "delete", "head", "options", "trace")


def is_openapi_document(doc: Any) -> bool:
    """Return True if a parsed JSON object looks like OpenAPI 3.x or Swagger 2.0."""
    if not isinstance(doc, dict):
        return False
    return ("openapi" in doc or "swagger" in doc) and isinstance(doc.get("paths"), dict)


def fingerprint_spec(doc: dict[str, Any]) -> str:
    """Return a deterministic SHA-256 hash of a normalized OpenAPI document."""
    canonical = json.dumps(doc, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def resolve_ref(
    obj: Any,
    root: dict[str, Any],
    _seen: frozenset[str] = frozenset(),
) -> Any:
    """Resolve local JSON Pointer $ref ('#/components/schemas/...') with cycle guard."""
    if not isinstance(obj, dict):
        return obj
    ref = obj.get("$ref")
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return obj
    if ref in _seen:
        return {}
    parts = ref[2:].split("/")
    cur: Any = root
    for raw_part in parts:
        part = raw_part.replace("~1", "/").replace("~0", "~")
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return {}
    resolved = resolve_ref(cur, root, _seen | {ref})
    if isinstance(resolved, dict):
        # Preserve sibling fields such as description/deprecated where present
        merged = dict(resolved)
        for k, v in obj.items():
            if k != "$ref" and k not in merged:
                merged[k] = v
        return merged
    return resolved


def _schema_type(schema: dict[str, Any], root: dict[str, Any]) -> str:
    s = resolve_ref(schema, root)
    if not isinstance(s, dict):
        return "unknown"
    t = s.get("type")
    if isinstance(t, list):
        return "|".join(sorted(str(x) for x in t))
    if isinstance(t, str):
        fmt = s.get("format")
        return f"{t}({fmt})" if fmt else t
    if "properties" in s:
        return "object"
    if "items" in s:
        return "array"
    if "oneOf" in s:
        return "oneOf"
    if "anyOf" in s:
        return "anyOf"
    if "allOf" in s:
        return "allOf"
    return "any"


def _flatten_schema_properties(
    schema: Any,
    root: dict[str, Any],
    prefix: str = "",
    depth: int = 0,
    max_depth: int = 4,
) -> dict[str, dict[str, Any]]:
    """Flatten object schema properties into dotted paths with type/required/enum metadata."""
    out: dict[str, dict[str, Any]] = {}
    if depth > max_depth or not isinstance(schema, dict):
        return out
    resolved = resolve_ref(schema, root)
    if not isinstance(resolved, dict):
        return out

    # Merge allOf branches when present
    if isinstance(resolved.get("allOf"), list):
        for branch in resolved["allOf"]:
            out.update(_flatten_schema_properties(branch, root, prefix=prefix, depth=depth + 1, max_depth=max_depth))

    props = resolved.get("properties")
    required_set = set(resolved.get("required") or []) if isinstance(resolved.get("required"), list) else set()
    if isinstance(props, dict):
        for prop_name, raw_prop in props.items():
            prop = resolve_ref(raw_prop, root)
            dotted = f"{prefix}.{prop_name}" if prefix else str(prop_name)
            enum_vals = prop.get("enum") if isinstance(prop, dict) and isinstance(prop.get("enum"), list) else None
            out[dotted] = {
                "type": _schema_type(prop, root) if isinstance(prop, dict) else "unknown",
                "required": prop_name in required_set,
                "deprecated": bool(prop.get("deprecated")) if isinstance(prop, dict) else False,
                "enum": [json.dumps(v, sort_keys=True) for v in enum_vals] if enum_vals is not None else None,
            }
            if isinstance(prop, dict):
                if isinstance(prop.get("properties"), dict) or isinstance(prop.get("allOf"), list):
                    out.update(
                        _flatten_schema_properties(prop, root, prefix=dotted, depth=depth + 1, max_depth=max_depth)
                    )
                elif prop.get("type") == "array" and isinstance(prop.get("items"), dict):
                    out.update(
                        _flatten_schema_properties(
                            prop["items"], root, prefix=f"{dotted}[]", depth=depth + 1, max_depth=max_depth
                        )
                    )
    elif resolved.get("type") == "array" and isinstance(resolved.get("items"), dict):
        out.update(
            _flatten_schema_properties(
                resolved["items"], root, prefix=f"{prefix}[]" if prefix else "[]", depth=depth + 1, max_depth=max_depth
            )
        )
    return out


def _extract_parameters(
    path_item: dict[str, Any],
    operation: dict[str, Any],
    root: dict[str, Any],
) -> dict[tuple[str, str], dict[str, Any]]:
    """Collect effective parameters (path-level overridden by operation-level)."""
    params: dict[tuple[str, str], dict[str, Any]] = {}
    for container in (path_item, operation):
        raw_params = container.get("parameters")
        if not isinstance(raw_params, list):
            continue
        for item in raw_params:
            p = resolve_ref(item, root)
            if not isinstance(p, dict):
                continue
            name = str(p.get("name") or "")
            loc = str(p.get("in") or "")
            if not name or not loc or loc == "body":
                continue
            schema = p.get("schema") if isinstance(p.get("schema"), dict) else p
            resolved_schema = resolve_ref(schema, root)
            enum_vals = (
                resolved_schema.get("enum")
                if isinstance(resolved_schema, dict) and isinstance(resolved_schema.get("enum"), list)
                else None
            )
            params[(name, loc)] = {
                "name": name,
                "in": loc,
                "required": bool(p.get("required") or loc == "path"),
                "deprecated": bool(p.get("deprecated")),
                "type": _schema_type(resolved_schema, root) if isinstance(resolved_schema, dict) else "any",
                "enum": [json.dumps(v, sort_keys=True) for v in enum_vals] if enum_vals is not None else None,
            }
    return params


def _extract_request_body(
    operation: dict[str, Any],
    root: dict[str, Any],
) -> tuple[bool, dict[str, dict[str, Any]]]:
    """Return (body_required, flattened_properties) for OpenAPI 3.x or Swagger 2.0."""
    # OpenAPI 3.x
    if "requestBody" in operation:
        rb = resolve_ref(operation.get("requestBody"), root)
        if not isinstance(rb, dict):
            return False, {}
        required = bool(rb.get("required"))
        content = rb.get("content")
        if isinstance(content, dict):
            for media_type in ("application/json", "application/merge-patch+json", "*/*"):
                if media_type in content and isinstance(content[media_type], dict):
                    schema = content[media_type].get("schema")
                    return required, _flatten_schema_properties(schema, root)
            # Fallback to first media type with schema
            for media_obj in content.values():
                if isinstance(media_obj, dict) and "schema" in media_obj:
                    return required, _flatten_schema_properties(media_obj.get("schema"), root)
        return required, {}

    # Swagger 2.0 body parameter
    for item in operation.get("parameters") or []:
        p = resolve_ref(item, root)
        if isinstance(p, dict) and p.get("in") == "body":
            return bool(p.get("required")), _flatten_schema_properties(p.get("schema"), root)
    return False, {}


def _extract_success_response_props(
    operation: dict[str, Any],
    root: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """Extract flattened properties from primary 2xx response schema."""
    responses = operation.get("responses")
    if not isinstance(responses, dict):
        return {}
    for code in ("200", "201", "202", "203"):
        if code not in responses:
            continue
        resp = resolve_ref(responses[code], root)
        if not isinstance(resp, dict):
            continue
        # OpenAPI 3.x
        content = resp.get("content")
        if isinstance(content, dict):
            for media_type in ("application/json", "application/problem+json", "*/*"):
                if media_type in content and isinstance(content[media_type], dict):
                    return _flatten_schema_properties(content[media_type].get("schema"), root)
            for media_obj in content.values():
                if isinstance(media_obj, dict) and "schema" in media_obj:
                    return _flatten_schema_properties(media_obj.get("schema"), root)
        # Swagger 2.0
        if isinstance(resp.get("schema"), dict):
            return _flatten_schema_properties(resp.get("schema"), root)
    return {}


def _extract_security_schemes(doc: dict[str, Any]) -> set[str]:
    comps = doc.get("components")
    if isinstance(comps, dict) and isinstance(comps.get("securitySchemes"), dict):
        return set(comps["securitySchemes"].keys())
    if isinstance(doc.get("securityDefinitions"), dict):
        return set(doc["securityDefinitions"].keys())
    return set()


def _normalize_security_reqs(reqs: Any) -> set[str]:
    if not isinstance(reqs, list):
        return set()
    normalized = set()
    for item in reqs:
        if isinstance(item, dict):
            normalized.add(",".join(sorted(item.keys())))
    return normalized


def diff_openapi_documents(
    baseline: dict[str, Any],
    current: dict[str, Any],
    *,
    target_name: str,
    source_url: str,
    detected_at: str,
) -> list[ChangeFinding]:
    """Semantically diff two OpenAPI/Swagger documents and classify breaking changes."""
    findings: list[ChangeFinding] = []

    def add(
        severity: str,
        change_code: str,
        path_or_id: str,
        title: str,
        summary: str,
        signals: list[str],
    ) -> None:
        findings.append(
            ChangeFinding(
                target_name=target_name,
                source_type="openapi",
                source_url=source_url,
                severity=severity,
                change_code=change_code,
                path_or_id=path_or_id,
                title=title,
                summary=summary,
                matched_signals=signals,
                published_at=str((current.get("info") or {}).get("version") or ""),
                link=source_url,
                is_new=True,
                detected_at=detected_at,
            )
        )

    old_ver = str((baseline.get("info") or {}).get("version") or "unknown")
    new_ver = str((current.get("info") or {}).get("version") or "unknown")
    if old_ver != new_ver:
        add(
            "CHANGED",
            "API_VERSION_CHANGED",
            "info.version",
            f"API version updated: {old_ver} -> {new_ver}",
            f"Specification info.version changed from {old_ver} to {new_ver}.",
            ["version_bump"],
        )

    # Global security schemes removed
    old_schemes = _extract_security_schemes(baseline)
    new_schemes = _extract_security_schemes(current)
    for removed_scheme in sorted(old_schemes - new_schemes):
        add(
            "BREAKING",
            "AUTH_SCHEME_REMOVED",
            f"securitySchemes.{removed_scheme}",
            f"Authentication scheme removed: {removed_scheme}",
            f"Security scheme '{removed_scheme}' was removed from the OpenAPI specification.",
            ["auth_removed"],
        )

    old_paths = baseline.get("paths") if isinstance(baseline.get("paths"), dict) else {}
    new_paths = current.get("paths") if isinstance(current.get("paths"), dict) else {}

    # Removed paths
    for path in sorted(set(old_paths.keys()) - set(new_paths.keys())):
        old_item = old_paths.get(path) or {}
        methods = [m.upper() for m in HTTP_METHODS if m in old_item]
        method_label = ", ".join(methods) if methods else "ALL"
        add(
            "BREAKING",
            "ENDPOINT_PATH_REMOVED",
            path,
            f"Endpoint path removed: {path} ({method_label})",
            f"Path '{path}' (methods: {method_label}) no longer exists in the current spec.",
            ["path_removed"],
        )

    # Added paths
    for path in sorted(set(new_paths.keys()) - set(old_paths.keys())):
        new_item = new_paths.get(path) or {}
        methods = [m.upper() for m in HTTP_METHODS if m in new_item]
        method_label = ", ".join(methods) if methods else "ALL"
        add(
            "ADDED",
            "ENDPOINT_PATH_ADDED",
            path,
            f"New endpoint path added: {path} ({method_label})",
            f"Path '{path}' (methods: {method_label}) was added.",
            ["path_added"],
        )

    # Shared paths -> inspect operations
    for path in sorted(set(old_paths.keys()) & set(new_paths.keys())):
        old_item = old_paths.get(path) if isinstance(old_paths.get(path), dict) else {}
        new_item = new_paths.get(path) if isinstance(new_paths.get(path), dict) else {}

        for method in HTTP_METHODS:
            old_op = old_item.get(method)
            new_op = new_item.get(method)
            op_id = f"{method.upper()} {path}"

            if isinstance(old_op, dict) and not isinstance(new_op, dict):
                add(
                    "BREAKING",
                    "ENDPOINT_METHOD_REMOVED",
                    op_id,
                    f"Operation removed: {op_id}",
                    f"HTTP operation '{op_id}' was removed.",
                    ["method_removed"],
                )
                continue

            if not isinstance(old_op, dict) and isinstance(new_op, dict):
                add(
                    "ADDED",
                    "ENDPOINT_METHOD_ADDED",
                    op_id,
                    f"Operation added: {op_id}",
                    f"HTTP operation '{op_id}' was added.",
                    ["method_added"],
                )
                continue

            if not isinstance(old_op, dict) or not isinstance(new_op, dict):
                continue

            # Operation deprecation
            if not bool(old_op.get("deprecated")) and bool(new_op.get("deprecated")):
                add(
                    "DEPRECATION",
                    "ENDPOINT_DEPRECATED",
                    op_id,
                    f"Operation marked deprecated: {op_id}",
                    f"HTTP operation '{op_id}' is now flagged as deprecated.",
                    ["deprecated"],
                )

            # Operation security tightened
            old_sec = _normalize_security_reqs(old_op.get("security", baseline.get("security")))
            new_sec = _normalize_security_reqs(new_op.get("security", current.get("security")))
            if not old_sec and new_sec:
                add(
                    "BREAKING",
                    "ENDPOINT_AUTH_ADDED",
                    op_id,
                    f"Authentication now required on {op_id}",
                    f"Operation '{op_id}' previously allowed anonymous access and now requires {sorted(new_sec)}.",
                    ["auth_tightened"],
                )
            elif old_sec and new_sec and not (old_sec & new_sec):
                add(
                    "BREAKING",
                    "ENDPOINT_AUTH_CHANGED",
                    op_id,
                    f"Incompatible authentication change on {op_id}",
                    f"Accepted auth schemes changed from {sorted(old_sec)} to {sorted(new_sec)}.",
                    ["auth_changed"],
                )

            # Parameters diff
            old_params = _extract_parameters(old_item, old_op, baseline)
            new_params = _extract_parameters(new_item, new_op, current)

            for key, np in sorted(new_params.items()):
                if key not in old_params:
                    if np["required"]:
                        add(
                            "BREAKING",
                            "REQUIRED_PARAM_ADDED",
                            f"{op_id} [{np['in']}:{np['name']}]",
                            f"New required {np['in']} parameter '{np['name']}' on {op_id}",
                            f"Existing callers omitting '{np['name']}' ({np['type']}) will fail validation.",
                            ["required_param_added"],
                        )
                    else:
                        add(
                            "ADDED",
                            "OPTIONAL_PARAM_ADDED",
                            f"{op_id} [{np['in']}:{np['name']}]",
                            f"Optional {np['in']} parameter '{np['name']}' added on {op_id}",
                            f"New optional parameter '{np['name']}' ({np['type']}).",
                            ["optional_param_added"],
                        )
                else:
                    op = old_params[key]
                    if not op["required"] and np["required"]:
                        add(
                            "BREAKING",
                            "PARAM_BECAME_REQUIRED",
                            f"{op_id} [{np['in']}:{np['name']}]",
                            f"Parameter '{np['name']}' became required on {op_id}",
                            f"Previously optional {np['in']} parameter '{np['name']}' is now required.",
                            ["param_became_required"],
                        )
                    if op["type"] != np["type"]:
                        add(
                            "BREAKING",
                            "PARAM_TYPE_CHANGED",
                            f"{op_id} [{np['in']}:{np['name']}]",
                            f"Parameter '{np['name']}' type changed ({op['type']} -> {np['type']})",
                            f"Parameter type change on {op_id} may break typed clients.",
                            ["param_type_changed"],
                        )
                    if op["enum"] is not None and np["enum"] is not None:
                        removed_enums = sorted(set(op["enum"]) - set(np["enum"]))
                        if removed_enums:
                            add(
                                "BREAKING",
                                "PARAM_ENUM_REMOVED",
                                f"{op_id} [{np['in']}:{np['name']}]",
                                f"Allowed enum value(s) removed for '{np['name']}' on {op_id}",
                                f"Removed enum values: {', '.join(removed_enums)}.",
                                ["enum_narrowed"],
                            )
                    if not op["deprecated"] and np["deprecated"]:
                        add(
                            "DEPRECATION",
                            "PARAM_DEPRECATED",
                            f"{op_id} [{np['in']}:{np['name']}]",
                            f"Parameter '{np['name']}' deprecated on {op_id}",
                            f"Parameter '{np['name']}' is now marked deprecated.",
                            ["param_deprecated"],
                        )

            for key, op in sorted(old_params.items()):
                if key not in new_params:
                    add(
                        "BREAKING",
                        "PARAM_REMOVED",
                        f"{op_id} [{op['in']}:{op['name']}]",
                        f"Parameter '{op['name']}' removed from {op_id}",
                        f"Previously accepted {op['in']} parameter '{op['name']}' was removed.",
                        ["param_removed"],
                    )

            # Request body diff
            old_rb_req, old_rb_props = _extract_request_body(old_op, baseline)
            new_rb_req, new_rb_props = _extract_request_body(new_op, current)

            if not old_rb_req and new_rb_req:
                add(
                    "BREAKING",
                    "REQUEST_BODY_BECAME_REQUIRED",
                    f"{op_id} [requestBody]",
                    f"Request body became required on {op_id}",
                    f"Operation '{op_id}' now requires a request payload.",
                    ["request_body_required"],
                )

            for prop_path, np in sorted(new_rb_props.items()):
                if prop_path not in old_rb_props:
                    if np["required"]:
                        add(
                            "BREAKING",
                            "REQUIRED_BODY_FIELD_ADDED",
                            f"{op_id} [body.{prop_path}]",
                            f"Required request field '{prop_path}' added on {op_id}",
                            f"Callers must now send '{prop_path}' ({np['type']}) in request body.",
                            ["required_body_field_added"],
                        )
                else:
                    op = old_rb_props[prop_path]
                    if not op["required"] and np["required"]:
                        add(
                            "BREAKING",
                            "BODY_FIELD_BECAME_REQUIRED",
                            f"{op_id} [body.{prop_path}]",
                            f"Request field '{prop_path}' became required on {op_id}",
                            f"Request field '{prop_path}' changed from optional to required.",
                            ["body_field_required"],
                        )
                    if op["type"] != np["type"]:
                        add(
                            "BREAKING",
                            "BODY_FIELD_TYPE_CHANGED",
                            f"{op_id} [body.{prop_path}]",
                            f"Request field '{prop_path}' type changed ({op['type']} -> {np['type']})",
                            f"Request payload schema type mismatch on {op_id}.",
                            ["body_field_type_changed"],
                        )
                    if op["enum"] is not None and np["enum"] is not None:
                        removed_enums = sorted(set(op["enum"]) - set(np["enum"]))
                        if removed_enums:
                            add(
                                "BREAKING",
                                "BODY_ENUM_REMOVED",
                                f"{op_id} [body.{prop_path}]",
                                f"Request field '{prop_path}' enum values removed on {op_id}",
                                f"Removed enum values: {', '.join(removed_enums)}.",
                                ["enum_narrowed"],
                            )

            # 2xx Response schema diff (removing response field or changing type breaks consumers!)
            old_resp = _extract_success_response_props(old_op, baseline)
            new_resp = _extract_success_response_props(new_op, current)

            for prop_path, op in sorted(old_resp.items()):
                if prop_path not in new_resp:
                    add(
                        "BREAKING",
                        "RESPONSE_FIELD_REMOVED",
                        f"{op_id} [response.{prop_path}]",
                        f"Response field '{prop_path}' removed on {op_id}",
                        f"Consumers reading '{prop_path}' ({op['type']}) from 2xx response will break.",
                        ["response_field_removed"],
                    )
                else:
                    np = new_resp[prop_path]
                    if op["type"] != np["type"]:
                        add(
                            "BREAKING",
                            "RESPONSE_FIELD_TYPE_CHANGED",
                            f"{op_id} [response.{prop_path}]",
                            f"Response field '{prop_path}' type changed ({op['type']} -> {np['type']})",
                            f"Response field type mismatch on {op_id}.",
                            ["response_field_type_changed"],
                        )
                    if not op["deprecated"] and np["deprecated"]:
                        add(
                            "DEPRECATION",
                            "RESPONSE_FIELD_DEPRECATED",
                            f"{op_id} [response.{prop_path}]",
                            f"Response field '{prop_path}' deprecated on {op_id}",
                            f"Response field '{prop_path}' is now marked deprecated.",
                            ["response_field_deprecated"],
                        )

    return findings
