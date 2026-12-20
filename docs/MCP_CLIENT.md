# MCP client support

Codey can use MCP servers that you configure. It ships with no servers configured and knows nothing about any
particular one: a fresh install uses whatever MCP server setup you point it at, whether that is a customer's own
servers or none at all. Nothing else in Codey imports or exposes this module (`tests/test_mcp_boundary.py` pins that).

## Configuration

A JSON file named by `CODEY_MCP_CONFIG` (default `~/.codey/mcp.json`). A missing file means no servers.

```json
{"servers": {
  "voice": {
    "transport": "http",
    "url": "https://mcp.example.com/mcp",
    "token_env": "CODEY_MCP_VOICE_TOKEN",
    "headers": {"X-Agent-Id": "codey"},
    "allow_tools": ["speak"],
    "timeout_seconds": 30
  },
  "local": {
    "transport": "stdio",
    "command": "/path/to/server",
    "args": ["--flag"],
    "env_from": ["SOME_ENV_NAME"],
    "allow_tools": ["*"]
  }
}}
```

- **Tokens never go in the file.** `token_env` names an environment variable; the value is sent as a Bearer token.
  A `token` key is rejected.
- **`allow_tools` is deny-by-default.** List the tool names the agent may call, or `"*"` for all of that server's tools.
  Listing a server's tools is always allowed. A call outside the list is refused before any request is made.
- **Logging.** Every call logs server, tool, argument *names* only, duration and outcome, never the values.
- **Transports.** `http` (streamable HTTP) and `stdio` (a command speaking MCP on stdin/stdout).
  `stdio` only passes the environment variables named in `env_from`, plus the SDK's safe defaults.

## Servers that do not speak the full protocol

The client expects a standard MCP server: an `initialize` handshake, `tools/list` with input schemas, and tool results
as MCP content blocks. A server that does not (for example one that only answers `tools/list` and `tools/call`) is
reached through a small stdio adapter that you run beside it and configure as an ordinary `stdio` server. The adapter
lives with that deployment, not in Codey.

## Trying it

```bash
python -m cody.mcp_client servers
python -m cody.mcp_client tools <server>
python -m cody.mcp_client call <server> <tool> '{"arg": "value"}'
```
