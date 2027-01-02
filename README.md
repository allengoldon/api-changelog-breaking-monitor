# API Changelog & Breaking-Change Monitor (OpenAPI + Releases + MCP)

[![MCP Registry](https://img.shields.io/badge/MCP_Registry-io.github.allengoldon%2Fapi--changelog--breaking--monitor-0ea5e9)](https://github.com/allengoldon/api-changelog-breaking-monitor) [![Glama MCP](https://img.shields.io/badge/Glama-MCP_Ready-10b981)](https://glama.ai/mcp/servers) [![Cline Install](https://img.shields.io/badge/Cline-llms--install.md-6366f1)](./llms-install.md) [![Hosted HTTP MCP](https://img.shields.io/badge/Apify_Standby-%2Fmcp_Streamable_HTTP-f59e0b)](https://mcp.apify.com/?actors=devpulse_labs/api-changelog-breaking-monitor) [![License: MIT](https://img.shields.io/badge/License-MIT-slate)](./LICENSE)

**Catch breaking changes across public OpenAPI 3.x / Swagger 2.0 specs, GitHub Releases, and RSS/Atom changelogs with ETag/304 caching and CI/CD alerts before production breaks — zero headless browser, zero API keys.**

| ☁️ Try Hosted Cloud MCP (24×7) | ⚡ Run Zero-Install via `uvx` | 📄 White-Label Dossier & Commercial Kit |
| --- | --- | --- |
| [**Launch on Apify Cloud MCP →**](https://mcp.apify.com/?actors=devpulse_labs/api-changelog-breaking-monitor)<br>[Apify Store (`devpulse_labs`)](https://apify.com/devpulse_labs/api-changelog-breaking-monitor) | [**Copy `.vscode/mcp.json` & `uvx` →**](#quick-start-zero-install-uvx--ide-mcp-setup)<br>[GitHub Source](https://github.com/allengoldon/api-changelog-breaking-monitor) | [**Preview White-Label PDF Dossier (`Cmd/Ctrl+P`) →**](https://allengoldon.github.io/previews/devsecops-compliance-dossier.html)<br>[**Workspace Guardian Pro ($29/$59)**](https://havsoul.gumroad.com/l/devpulse-mcp-openapi-guardian-pro) · [**OpsGuard Pack ($29–$79)**](https://havsoul.gumroad.com/l/opsguard-automation-pack) |

> **All-Access Bundle, Free Studio & CI Gate:** [**DevPulse All-Access Bundle ($99 Solo / $149 Team · Save 60%+)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle) · [**Free OpenAPI Diff Studio**](https://allengoldon.github.io/openapi-diff-studio/) · [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate) · [**GitHub Actions SARIF & OpenAPI PR Gate Guide**](https://allengoldon.github.io/guides/github-actions-sarif-openapi-dockerfile-pr-gate-guide.html)

---

## Live Sample Output (Real Engine JSON + `REPORT.md`)

Running `api-changelog-breaking-monitor` resolves local OpenAPI `$ref` schemas and classifies removed endpoints, narrowed enums, auth changes, and removed 2xx response fields into structured JSON + Markdown alerts:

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
  "detectedAt": "2027-01-02T07:00:00Z"
}
```

Sample `REPORT.md` Digest Summary Table:

| Target | Type | Status | Findings | Breaking | Security |
| --- | --- | --- | ---: | ---: | ---: |
| Payment API OpenAPI | `openapi` | `OK` | 3 | 2 | 0 |
| Upstream SDK Releases | `github_releases` | `OK` | 2 | 0 | 1 |

---

## Quick Start: Zero-Install `uvx` & IDE MCP Setup

Pure Python 3.9+ standard-library engine running in **256 MB RAM** with zero Playwright or third-party CLI dependencies.

### 1. Run Immediately via `uvx` (Zero Clone)

```bash
# Start stdio MCP server directly from GitHub via uvx
uvx --from git+https://github.com/allengoldon/api-changelog-breaking-monitor \
  api-changelog-breaking-monitor-mcp

# Or run a local CLI OpenAPI/changelog check from an input JSON file
python3 -B -m src.main --input ./input.json --markdown --output ./out/diff.json
```

### 2. Claude Code CLI (One-Command Setup — Local `uvx` or Hosted HTTP)

```bash
# Option A: Zero-clone local stdio via uvx (no API key required)
claude mcp add api-changelog-breaking-monitor -- uvx --from git+https://github.com/allengoldon/api-changelog-breaking-monitor api-changelog-breaking-monitor --mcp

# Option B: Direct Apify Hosted Streamable HTTP MCP (24x7 Standby)
claude mcp add --transport http api-changelog-breaking-monitor "https://mcp.apify.com/?actors=devpulse_labs/api-changelog-breaking-monitor"
```

### 3. VS Code (`.vscode/mcp.json`)

```json
{
  "servers": {
    "api-changelog-breaking-monitor": {
      "type": "stdio",
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/allengoldon/api-changelog-breaking-monitor",
        "api-changelog-breaking-monitor",
        "--mcp"
      ]
    }
  }
}
```

### 4. Claude Desktop, Cursor, Windsurf & Cline (`mcpServers`)

Paste into **`claude_desktop_config.json`** (Claude Desktop), **`.cursor/mcp.json`** (Cursor), **`~/.codeium/windsurf/mcp_config.json`** (Windsurf), or **`cline_mcp_settings.json`** (Cline — see also AI auto-install guide [`llms-install.md`](./llms-install.md)):

```json
{
  "mcpServers": {
    "api-changelog-breaking-monitor": {
      "command": "uvx",
      "args": [
        "--from",
        "git+https://github.com/allengoldon/api-changelog-breaking-monitor",
        "api-changelog-breaking-monitor",
        "--mcp"
      ]
    }
  }
}
```

### 5. Hosted Streamable JSON-RPC 2.0 HTTP Mode (`/mcp` & `/healthz`)

- **One-Click Cloud MCP (Apify Standby / Smithery Direct-Connect):** [`https://mcp.apify.com/?actors=devpulse_labs/api-changelog-breaking-monitor`](https://mcp.apify.com/?actors=devpulse_labs/api-changelog-breaking-monitor)
- **Apify Store Actor:** [`https://apify.com/devpulse_labs/api-changelog-breaking-monitor`](https://apify.com/devpulse_labs/api-changelog-breaking-monitor)
- **Local Self-Hosted HTTP MCP:** `python3 -B -m src.main --mcp-http --http-host 127.0.0.1 --http-port 8080`
- **Cline AI Agent Auto-Install Spec & 400×400 Marketplace Icon:** [`llms-install.md`](./llms-install.md) · [`assets/icon-400.png`](./assets/icon-400.png)
---

## Free CLI/MCP vs. Commercial White-Label Kit ($29–$59 / $99 Bundle)

| Capability | Free Open-Source CLI & MCP (MIT) | [Workspace Guardian Pro ($29/$59)](https://havsoul.gumroad.com/l/devpulse-mcp-openapi-guardian-pro) / [OpsGuard Pack ($29–$79)](https://havsoul.gumroad.com/l/opsguard-automation-pack) | [DevPulse All-Access Bundle ($99 Solo / $149 Team)](https://havsoul.gumroad.com/l/devpulse-all-access-bundle) |
| --- | :---: | :---: | :---: |
| Semantic OpenAPI 3.x / Swagger 2.0 AST diff + Releases & RSS monitor | ✅ | ✅ | ✅ |
| `uvx` Stdio MCP Server + Apify Cloud MCP integration | ✅ | ✅ | ✅ |
| **VS Code / Cursor Live OpenAPI & Security Header Diagnostics + 24 MCP Presets** | — | ✅ | ✅ |
| **8 Import-Ready n8n & Make OpsGuard Alert Blueprints (Slack/Webhook/Anti-Flap)** | — | ✅ | ✅ |
| **White-Label Print/PDF Compliance Dossier Templates** ([Live Preview](https://allengoldon.github.io/previews/devsecops-compliance-dossier.html)) | — | ✅ | ✅ |
| **All 10+ OpenAPI, DevSecOps, AI FinOps, GEO/SEO & MCP Starter Kits (Save 60%+)** | — | — | ✅ |
| **Pricing Model** | Free (MIT) / Pay-Per-Event on Apify | **One-time purchase (Zero SaaS lock-in)** | **One-time purchase (All future v1.x updates)** |

---

## Why This Actor?

- **Semantic OpenAPI & Swagger AST Diffing:** Resolves local `$ref` schemas and catches real consumer-breaking changes — removed endpoints/methods, newly required query/path/header/body fields, parameter type changes, narrowed enums, tightened auth requirements, removed 2xx response fields, and deprecations.
- **Multi-Source Changelog Coverage:** Track official RSS/Atom feeds (Stripe, Cloudflare, AWS, OpenAI), GitHub Releases JSON/Atom, and public HTML changelog pages in one unified schema.
- **Stateful Incremental Monitoring + Conditional GET (`ETag` / `304`):** Stores compact snapshots in a named Apify Key-Value Store so scheduled hourly/daily runs only alert on *new* changes while minimizing compute and bandwidth.
- **CI/CD & AI Agent Ready:** Optional `failOnBreaking: true` CI gate, Markdown digest (`REPORT.md`), structured dataset items, and native MCP compatibility (`diff_openapi_specs`, `check_api_changelogs`).

---

## Input Example & Pay-Per-Event (PPE) Pricing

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

| Event | Trigger | Recommended Price |
| --- | --- | ---: |
| `apify-actor-start` | Once per Actor run | `$0.005` |
| `openapi-spec-diff` | Per OpenAPI/Swagger spec checked | `$0.010` |
| `changelog-target-checked` | Per RSS/Atom, GitHub Release, or HTML changelog checked | `$0.005` |
| `breaking-change-alert` | Per newly detected `BREAKING` or `SECURITY` finding | `$0.002` |

### Exposed MCP Tools

- `diff_openapi_specs`: Semantically diff two OpenAPI 3.x / Swagger 2.0 JSON specifications (URL or inline) and classify breaking changes, deprecations, and additions.
- `check_api_changelogs`: Inspect public RSS/Atom feeds, GitHub Releases, or HTML API changelogs and classify entries into `BREAKING`, `SECURITY`, `DEPRECATION`, `CHANGED`, or `ADDED`.

---

## Compliance & Data Ethics

- Accesses **only user-configured official public HTTP(S) documentation, OpenAPI specs, and public feeds**.
- Built-in SSRF protection blocks loopback, link-local, cloud-metadata, and RFC 1918 private network addresses.
- Performs **zero authentication bypass and zero personal data (PII) collection**.

---

## Testing

```bash
python3 -B -m unittest discover -s tests -v
```

---

## Upgrade to IDE Diagnostics, n8n/Make Alerts, CI/CD PR Gates & 24×7 Hosted MCP

- **Vertical Toolkits:** [**DevPulse MCP & OpenAPI Guardian Pro ($29 Solo / $59 Team)**](https://havsoul.gumroad.com/l/devpulse-mcp-openapi-guardian-pro) (VS Code/Cursor OpenAPI diff diagnostics + 24 MCP presets) and [**OpsGuard Automation Pack ($29–$79)**](https://havsoul.gumroad.com/l/opsguard-automation-pack) (8 import-ready n8n & Make alert blueprints) · [**Live White-Label Dossier Preview (`Cmd/Ctrl+P` → PDF)**](https://allengoldon.github.io/previews/devsecops-compliance-dossier.html).
- **Full 10-in-1 Engineering, OpenAPI, FinOps & DevSecOps Suite (Save 60%+):** Unlock the [**DevPulse All-Access Bundle ($99 Solo / $149 Team)**](https://havsoul.gumroad.com/l/devpulse-all-access-bundle).
- **Automated GitHub CI/CD PR Blocking Gate:** Install [**DevPulse AI-Ready PR Gate (GitHub Marketplace)**](https://github.com/marketplace/actions/devpulse-ai-ready-pr-gate) (`uses: allengoldon/devpulse-ai-ready-pr-gate@v1` · [Source](https://github.com/allengoldon/devpulse-ai-ready-pr-gate)) or test OpenAPI diffs in-browser at [**OpenAPI Diff Studio**](https://allengoldon.github.io/openapi-diff-studio/).
- **24×7 Hosted Cloud MCP & Apify Store:** Run stateful scheduled OpenAPI & changelog monitors on [Apify Store (`devpulse_labs/api-changelog-breaking-monitor`)](https://apify.com/devpulse_labs/api-changelog-breaking-monitor) or wire Claude Desktop, Cursor, and Windsurf directly to [`https://mcp.apify.com/?actors=devpulse_labs/api-changelog-breaking-monitor`](https://mcp.apify.com/?actors=devpulse_labs/api-changelog-breaking-monitor) · [GitHub Source](https://github.com/allengoldon/api-changelog-breaking-monitor).
