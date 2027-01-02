# AI Agent Installation Guide (`llms-install.md`) — `api-changelog-breaking-monitor`

> **Machine-readable setup specification for Cline, Claude Code, Cursor, Windsurf, VS Code, and autonomous MCP clients.**

## Server Identity
- **Name:** `API Changelog & Breaking-Change Monitor (OpenAPI + Releases + MCP)`
- **Official MCP Registry ID:** `io.github.allengoldon/api-changelog-breaking-monitor`
- **Repository:** `https://github.com/allengoldon/api-changelog-breaking-monitor`
- **Hosted Streamable HTTP MCP Endpoint (Apify Standby):** `https://mcp.apify.com/?actors=devpulse_labs/api-changelog-breaking-monitor`
- **Icon (400x400 PNG):** `./assets/icon-400.png`
- **License:** MIT
- **Runtime Requirements:** Python `>=3.9` (zero third-party runtime dependencies for local CLI / stdio / HTTP MCP)
- **Required API Keys / Secrets:** **None** for local `uvx` mode. For Hosted Apify Cloud MCP mode, pass `Authorization: Bearer <APIFY_TOKEN>`.
- **Exposed MCP Tools:** `diff_openapi_specs, check_api_changelogs`

---

## Option A — Recommended Zero-Clone Local Stdio (`uvx`, No API Key Required)

### 1. Cline (`cline_mcp_settings.json`) / Claude Desktop (`claude_desktop_config.json`) / Cursor (`.cursor/mcp.json`) / Windsurf (`~/.codeium/windsurf/mcp_config.json`)
Add the following entry under `"mcpServers"`:

```json
{
  "mcpServers": {
    "api-changelog-breaking-monitor": {
      "command": "uvx",
      "args": ["--from", "git+https://github.com/allengoldon/api-changelog-breaking-monitor", "api-changelog-breaking-monitor", "--mcp"],
      "disabled": false,
      "autoApprove": []
    }
  }
}
```

### 2. Claude Code CLI (One-Line Install)
```bash
claude mcp add api-changelog-breaking-monitor -- uvx --from git+https://github.com/allengoldon/api-changelog-breaking-monitor api-changelog-breaking-monitor --mcp
```

### 3. VS Code (`.vscode/mcp.json`)
```json
{
  "servers": {
    "api-changelog-breaking-monitor": {
      "type": "stdio",
      "command": "uvx",
      "args": ["--from", "git+https://github.com/allengoldon/api-changelog-breaking-monitor", "api-changelog-breaking-monitor", "--mcp"]
    }
  }
}
```

---

## Option B — Hosted Streamable HTTP MCP (Apify Cloud Standby, Zero Local Python)

- **Endpoint:** `https://mcp.apify.com/?actors=devpulse_labs/api-changelog-breaking-monitor`
- **Transport:** `streamable-http`
- **Header:** `Authorization: Bearer <APIFY_TOKEN>` (obtain a free Apify token at `https://console.apify.com/settings/integrations`)

```bash
claude mcp add --transport http api-changelog-breaking-monitor "https://mcp.apify.com/?actors=devpulse_labs/api-changelog-breaking-monitor"
```

### Local Self-Hosted Streamable HTTP Server (`/mcp` & `/healthz`)
```bash
uvx --from git+https://github.com/allengoldon/api-changelog-breaking-monitor api-changelog-breaking-monitor --mcp-http --http-host 127.0.0.1 --http-port 8080
```

---

## Verification Command (Read-Only Smoke Check)
```bash
uvx --from git+https://github.com/allengoldon/api-changelog-breaking-monitor api-changelog-breaking-monitor --help
```

## Commercial White-Label Reports & Production Kits
- **Vertical Kit:** [Workspace Guardian Pro ($29/$59)](https://havsoul.gumroad.com/l/devpulse-mcp-openapi-guardian-pro)
- **All-Access Bundle ($99 Solo / $149 Team):** https://havsoul.gumroad.com/l/devpulse-all-access-bundle
