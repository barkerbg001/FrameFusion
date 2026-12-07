# FrameFusion MCP server

FrameFusion includes an optional, local [Model Context Protocol](https://modelcontextprotocol.io)
server. An AI assistant such as Claude Code, Claude Desktop or an MCP-capable IDE can use
it to inspect your projects, follow jobs, validate rendered videos, and fetch captions and
credits.

- **Opt-in.** Nothing runs until you add the server to an assistant. The assistant starts
  it as a child process and talks to it over stdin/stdout. It opens no network port.
- **Read-only by default.** Two free write tools (`create_project`, `cancel_job`) are only
  available with `--allow-writes`.
- **Never spends credits.** No tool starts a chat, production, narration or render. Those
  still start only when you click in the app (see AGENTS.md: *never start paid generation
  automatically*). The assistant prepares and inspects; you press the button.
- **No keys, no paths.** No tool returns API keys. `get_status` lists which services are
  configured, not their keys. Media is addressed by ID and resolved inside FrameFusion's
  output directory, so no tool can read other files.
- **Same data as the app.** It reads `api/.env` and the same SQLite database (WAL mode,
  safe alongside the running API). The app doesn't need to be running.

## Set up

Prerequisites: `npm install && npm run setup`.

Point the client at `scripts/mcp.mjs` with **node directly**, not `npm run mcp`. npm prints
a banner on stdout, and stdout is reserved for the protocol.

### Claude Code

```powershell
claude mcp add framefusion -- node C:/path/to/FrameFusion/scripts/mcp.mjs
# with the two free write tools:
claude mcp add framefusion -- node C:/path/to/FrameFusion/scripts/mcp.mjs --allow-writes
```

Or commit a project-scoped `.mcp.json` (use your own absolute path):

```json
{
  "mcpServers": {
    "framefusion": {
      "command": "node",
      "args": ["C:/path/to/FrameFusion/scripts/mcp.mjs"]
    }
  }
}
```

The server takes a while to start, so the first call can be slow. Django and the database
load first; that took about 13 s on the Windows machine used for testing. If your client
times out, raise its start-up timeout. For Claude Code, set `MCP_TIMEOUT=60000`; for the
MCP Inspector, pass `--connect-timeout 90000`.

### Claude Desktop and other clients

Add the same `command` / `args` entry to the client's MCP configuration file. For Claude
Desktop that's `claude_desktop_config.json` under `mcpServers`.

### Disconnect

Remove the entry (`claude mcp remove framefusion`, or delete it from the JSON file). There
is nothing to uninstall and no background service to stop.

## Tools

| Tool | Writes? | What it returns |
| --- | --- | --- |
| `get_status` | – | Whether both model routes are ready, configured service names, narration readiness, project and active-job counts |
| `list_projects` | – | Projects (optional `query`, `limit`) with their latest job and app link |
| `get_project` | – | Stages with status and limitations, scenes with image licence and rights, latest job, rendered videos, whether exports exist |
| `get_job` | – | Job status, error and progress events (`after_seq` for new events only) |
| `list_media` | – | Media with provenance (optional `project_id`, `kind`) |
| `get_captions` | – | SRT or WebVTT captions of the latest verified render (`format`) |
| `get_credits` | – | Plain-text credits: each image's creator, licence and source; flags unknown rights |
| `check_video` | – | Re-opens a rendered MP4 and checks size, 1080×1920, duration and audio (`media_id`, `expect_audio`) |
| `create_project` | yes (free) | Creates an empty project with a title and returns its link |
| `cancel_job` | yes (free) | Sets the same cancel flag as the app's Cancel button |

Every tool has a JSON Schema for its input (unknown arguments are rejected) and returns its
result as both text and `structuredContent`. Expected failures (`not_found`,
`invalid_arguments`, `no_render`, `not_video`, `missing_file`) come back as tool results
with `isError: true` and a `code`. Protocol problems use JSON-RPC errors: an unknown tool
or a write tool without `--allow-writes` gives -32602, an unknown method -32601, and bad
JSON -32700. Supported protocol versions: 2025-11-25, 2025-06-18, 2025-03-26, 2024-11-05.

## Command-line fallback

Without an MCP client, run the same tools once and get JSON on stdout:

```powershell
npm run -s manage -- mcp_call get_status
npm run -s manage -- mcp_call list_projects query=bees
npm run -s manage -- mcp_call get_project project_id=<uuid>
npm run -s manage -- mcp_call check_video media_id=<uuid>
```

Arguments are `key=value` pairs, a single JSON object, or `--args-file args.json`.
PowerShell 5.1 strips the quotes inside JSON arguments, so prefer `key=value` there. The
exit code is 0 on success, 1 for a tool error, and 2 for an unknown tool or bad arguments.

## Agent skills

`.claude/skills/` has three reusable skills that use these tools, or the CLI fallback when
there is no MCP client:

- `framefusion-inspect-project`: the state of a project or job, why it failed, and what to
  click next.
- `framefusion-validate-video`: a go/no-go check before publishing (MP4 checks, rights
  review, captions and credits).
- `framefusion-verify-change`: for contributors; CI checks plus the fake-provider
  end-to-end run.

Claude Code loads them automatically in this repository. Other agents can follow the same
`SKILL.md` files as instructions.

## How it was verified

- `api/tests/test_mcp.py` covers the handshake and version negotiation, tool discovery, the
  read-only default, write gating, key redaction, invalid and unknown arguments, path
  escapes in stored media names, the guarantee that a separate MCP process never marks
  API jobs as interrupted, stdio framing, and the CLI fallback.
- The real process was driven over stdio (`node scripts/mcp.mjs`), and with the official
  MCP Inspector CLI (`npx @modelcontextprotocol/inspector@2.17.0 --cli … --method tools/list`,
  `tools/call`), against the e2e fixture database. See FRAME_FUSION_VERIFICATION.md.
