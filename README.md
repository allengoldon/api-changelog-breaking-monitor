# API Changelog & Breaking-Change Monitor (OpenAPI + Releases + MCP)

[![Indexed on TensorBlock MCP Index](https://mcp-index.tensorblock.co/v1/servers/github-allengoldon-api-changelog-breaking-monitor-b75dd2bf/badge.svg)](https://www.tensorblock.co/mcp/servers/github-allengoldon-api-changelog-breaking-monitor-b75dd2bf)

**Quick Try (Zero-Clone):** `uvx --from git+https://github.com/allengoldon/api-changelog-breaking-monitor api-changelog-breaking-monitor --mcp` *(or `pip install git+https://github.com/allengoldon/api-changelog-breaking-monitor`)*

Stop finding out about third-party API breaking changes in production.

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

---

## Hosted Cloud MCP & Companion DevPulse Labs Tools

- **Run Hosted on Apify Store:** [Apify Actor (`devpulse_labs/api-changelog-breaking-monitor`)](https://apify.com/devpulse_labs/api-changelog-breaking-monitor) — Pay-Per-Event pricing with a free tier.
- **One-Click Hosted MCP Endpoint:** [`https://mcp.apify.com/?actors=devpulse_labs/api-changelog-breaking-monitor`](https://mcp.apify.com/?actors=devpulse_labs/api-changelog-breaking-monitor) *(connect Claude Desktop, Cursor, or Windsurf using your Apify API token via `@apify/actors-mcp-server`).*
- **Build Your Own Hardened MCP Servers:** [**MCP Server & AI Agent Guardrail Production Starter Kit (`$29` Starter / `$49` Pro)**](https://havsoul.gumroad.com/l/mcp-production-starter-kit) — 5 Python stdlib & TypeScript ESM `stdio` + Streamable HTTP templates with SSRF DNS-pinning, token-bucket rate limiting, prompt-injection quarantine, and micro-USD budget circuit breakers.
- **Clip Web Tables & Technical Docs Offline:** [**Web Table & Docs Clipper Pro (`$19` Personal / `$49` Team)**](https://havsoul.gumroad.com/l/web-table-docs-clipper-pro) — 100% client-side Chrome extension (`connect-src 'none'`) exporting HTML tables (`colspan`/`rowspan`) & docs to GFM Markdown, deduplicated JSON, and Excel-safe UTF-8 CSV.
- **Audit Websites for AI Search (GEO/SEO):** [**AI Search GEO/SEO Agency Delivery Kit (`$29` Solo / `$59` Agency)**](https://havsoul.gumroad.com/l/ai-geo-audit-agency-kit) + free browser [**DevPulse GEO Tools (`llms.txt`, 14 AI Bots `robots.txt` & JSON-LD)**](https://allengoldon.github.io/llms-txt-geo-tools/).
- **Save 60%+ With the Flagship Bundle:** [**DevPulse All-Access Bundle (`$99` Solo / `$149` Agency Unlimited)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle) **(`LIVE!`)** — flagship B2B engineering kits + Unified Audit Runner + All-18 Live Apify MCP Enterprise Bridge.
- **Full Ecosystem Hub:** Explore all 24 MCP servers (18 live on Apify), 13 live Gumroad packs, 16 zero-upload browser suites, 2 live Chrome Web Store extensions, and 1 GitHub Action at [github.com/allengoldon](https://github.com/allengoldon).
