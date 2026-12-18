# API Changelog & Breaking-Change Monitor (OpenAPI + Releases + MCP)

Stop finding out about third-party API breaking changes in production.

> **Run 24×7 Hosted or Upgrade Your Workflow:**
> - **Run Hosted on Apify Store / Cloud MCP:** [Apify Store (`devpulse_labs/api-changelog-breaking-monitor`)](https://apify.com/devpulse_labs/api-changelog-breaking-monitor) · [One-Click Hosted MCP (`mcp.apify.com`)](https://mcp.apify.com/?actors=devpulse_labs/api-changelog-breaking-monitor) · [GitHub Source](https://github.com/allengoldon/api-changelog-breaking-monitor)
> - **Need White-Label OpenAPI Diff, Slack/Webhook Ops Alerts & VS Code/Cursor Diagnostics?** → [**OpsGuard Automation Pack ($29–$79)**](https://havsoul.gumroad.com/l/opsguard-automation-pack) · [**Workspace Guardian Pro ($29/$59)**](https://havsoul.gumroad.com/l/devpulse-mcp-openapi-guardian-pro) · [**Live White-Label Dossier Preview**](https://allengoldon.github.io/previews/devsecops-compliance-dossier.html)
> - **Get All 10+ Engineering, GEO, DevSecOps & MCP Kits (Save 60%+):** → [**DevPulse All-Access Bundle ($99 Solo / $149 Team)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle)
> - **Enforce Automated GitHub CI/CD PR Blocking Gates:** → [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate) · [Free OpenAPI Diff Studio](https://allengoldon.github.io/openapi-diff-studio/)

This lightweight, pure-HTTP Apify Actor & MCP tool monitors **public OpenAPI 3.x / Swagger 2.0 specifications**, **GitHub Releases**, **RSS/Atom changelog feeds**, and **public HTML API changelog pages**, emitting deterministic, structured JSON diffs and severity alerts ready for **CI/CD gates**, **n8n / Make / Zapier workflows**, and **AI coding agents via MCP**.

---

## Why This Actor?

- **Semantic OpenAPI & Swagger AST Diffing**: Resolves local `$ref` schemas and catches real consumer-breaking changes — removed endpoints/methods, newly required query/path/header/body fields, parameter type changes, narrowed enums, tightened auth requirements, removed 2xx response fields, and deprecations.
- **Multi-Source Changelog Coverage**: Not every API publishes a clean OpenAPI spec. Track official RSS/Atom feeds (Stripe, Cloudflare, AWS, OpenAI), GitHub Releases JSON/Atom, and HTML changelog pages in one unified schema.
- **Stateful Incremental Monitoring + Conditional GET (`ETag` / `304`)**: Stores compact snapshots in a named Apify Key-Value Store so scheduled hourly/daily runs only alert you on *new* changes while minimizing compute and bandwidth.
- **Zero Headless Browser / High Speed**: Pure Python standard-library engine runs comfortably in **256 MB RAM** in seconds — no Playwright overhead, no brittle DOM scraping.
- **CI/CD & AI Agent Ready**: Optional `failOnBreaking: true` CI gate, Markdown digest (`REPORT.md`), structured dataset items, and native MCP compatibility (both via Apify MCP Server `mcp.apify.com` and standalone local stdio MCP server).

---

## Input Example

```json
{
  "compareMode": "stateful_kv_store",
  "severityFilter": ["BREAKING", "SECURITY", "DEPRECATION", "CHANGED", "ADDED"],
  "maxEntriesPerTarget": 25,
  "failOnBreaking": false,
  "targets": [
    {
      "name": "Payment API OpenAPI",
      "sourceType": "openapi",
      "url": "https://api.example.com/v2/openapi.json",
      "baselineUrl": "https://api.example.com/v1/openapi.json"
    },
    {
      "name": "Upstream SDK Releases",
      "sourceType": "github_releases",
      "url": "https://api.github.com/repos/owner/repo/releases",
      "keywords": ["auth", "webhook", "tls"]
    },
    {
      "name": "Cloud Provider Changelog",
      "sourceType": "rss_atom",
      "url": "https://status.example.com/changelog.atom"
    }
  ]
}
```

---

## Output Example (Dataset Item)

```json
{
  "targetName": "Payment API OpenAPI",
  "sourceType": "openapi",
  "sourceUrl": "https://api.example.com/v2/openapi.json",
  "severity": "BREAKING",
  "changeCode": "RESPONSE_FIELD_REMOVED",
  "pathOrId": "GET /v1/charges [response.data.legacy_fee]",
  "title": "Response field 'data.legacy_fee' removed on GET /v1/charges",
  "summary": "Consumers reading 'data.legacy_fee' (integer) from 2xx response will break.",
  "matchedSignals": ["response_field_removed"],
  "publishedAt": "2.0.0",
  "link": "https://api.example.com/v2/openapi.json",
  "isNew": true,
  "detectedAt": "2026-12-06T07:00:00Z"
}
```

---

## Pay-Per-Event (PPE) Pricing

| Event | Trigger | Recommended Price |
|---|---|---:|
| `apify-actor-start` | Once per Actor run | `$0.005` |
| `openapi-spec-diff` | Per OpenAPI/Swagger spec checked | `$0.010` |
| `changelog-target-checked` | Per RSS/Atom, GitHub Release, or HTML changelog checked | `$0.005` |
| `breaking-change-alert` | Per newly detected `BREAKING` or `SECURITY` finding | `$0.002` |

---

## MCP Integration

### Option A: Hosted on Apify MCP Server
Once published to Apify Store, connect any MCP client (Claude Desktop, Cursor, Windsurf, Antigravity) to `https://mcp.apify.com` with this Actor enabled.

### Option B: Local Zero-Dependency MCP Server (stdio)
```bash
python3 -m src.mcp_server
```
Exposes two tools:
- `diff_openapi_specs`
- `check_api_changelogs`

---

## Compliance & Data Ethics

- Accesses **only user-configured public HTTP(S) documentation, OpenAPI specs, and official public feeds**.
- Built-in SSRF protection blocks loopback, link-local, metadata, and RFC1918 private network addresses.
- Performs **zero authentication bypass, zero CAPTCHA bypass, and zero personal data (PII) harvesting**.
