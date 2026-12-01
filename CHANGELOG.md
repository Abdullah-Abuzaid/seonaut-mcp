# Changelog

## 0.2.0

- `seonaut-mcp bridge <url> --token <token>`: a local stdio bridge to a remote seonaut-mcp server, for MCP
  clients and registries that can only start a command. It forwards tool listing and tool calls with the bearer
  token, needs no database, and stops at start with a one-line message when the token or address is wrong.

## 0.1.0

First release.

- Streamable HTTP MCP server with read-only tools: `list_projects`, `list_crawls`, `crawl_summary`, `list_issues`,
  `pages_with_issue`, `page_report`, `search_pages`, `broken_links`, `list_issue_types`, `whoami`.
- Bearer tokens tied to SEOnaut users: `seonaut-mcp token create` on the server or `POST /auth/token` with the
  SEOnaut email and password. Tokens stop working when the user is deleted or changes password, or when revoked.
- Database sessions in `READ ONLY` mode; queries limited to the token user's projects.
- Docker image for `linux/amd64` and `linux/arm64`; tested against SEOnaut database version 75.
