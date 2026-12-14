# br-legal

A read-only Brazilian legal research plugin and MCP server. Both interfaces share one implementation. The skill answers in the reader's language and cites official sources.

## Use

Install Python 3.11 or later and uv. From the repository root run the following commands. Chromium is required only for browser-based court searches.

```sh
uv sync --frozen
uv run playwright install chromium --only-shell
uv run python skills/br-legal/scripts/run.py list
printf '%s' '{"document":"cpc","article":"219"}' | uv run python skills/br-legal/scripts/run.py read_article
```

**Claude Code.** Run `/plugin marketplace add illlefr4u/br-legal`, then `/plugin install br-legal@br-legal`. The plugin launches the stdio server through uv, so uv must be installed. Browser-based court searches also need Chromium: `uvx --from playwright==1.66.0 playwright install chromium --only-shell`. For a local checkout use `claude --plugin-dir /absolute/path/to/br-legal`.

**Claude.ai.** Build the archives with `uv run python package.py` and upload `dist/br-legal-skill.zip` as a skill. It contains the instructions, references and scripts. In a Python environment with package installation enabled, use `python -m pip install -r scripts/requirements.txt` from the skill directory. Browser automation also needs `python -m playwright install chromium --only-shell`. A restricted client may support only the research instructions and direct links. Uploading a skill does not install a remote MCP endpoint.

**Other MCP clients.** Use command `uv` with arguments `run --frozen --no-dev --project /absolute/path/to/br-legal python /absolute/path/to/br-legal/skills/br-legal/scripts/server.py`. For a local HTTP client run `uv run python skills/br-legal/scripts/server.py --transport http`. The loopback endpoint is `http://127.0.0.1:8787/mcp`. Behind an HTTPS reverse proxy on the same host, add `--public-host NAME` for each public host name and `--trust-forwarded` to limit requests by the rightmost `X-Forwarded-For` entry; `--rate-per-minute` sets the per-client limit (default 20). List the sources a host cannot reach in `BRLEGAL_UNAVAILABLE_SOURCES`, comma-separated from `planalto`, `djen`, `datajud`, `cjf`, `trf3`, `trf4`, `tjsp` and `tjdft`; calls that need them then return an unavailable status at once.

## Hosted server

A public instance runs at `https://brlegal.duckdns.org/mcp` (Streamable HTTP, no sign-in). In Claude Code run `claude mcp add --transport http br-legal https://brlegal.duckdns.org/mcp`; in Claude.ai add the same URL as a custom connector. The server runs outside Brazil, so DJEN, the CJF index (STF, STJ, TNU, TRF1–3, TRF5–6), TJDFT and TJSP search are unavailable there and answer at once; use a local installation for them. It keeps no request log, allows 20 requests per minute per client and runs one browser search at a time. Queries pass through the server, so use public identifiers only.

## Scope

| Tool | Output |
| --- | --- |
| read_article | Federal Planalto text, alias or direct document URL |
| procedure | Provisions to verify for a procedural question |
| court_calendar | TRF4 appellate holidays by year |
| calculate | CPC business-day trace from an explicit event and a supplied court calendar |
| djen | Public notices with cancellation indicators and coverage |
| datajud | Public movements by degree and last index update |
| find_cases | Candidates in the CJF index, TRF4, TJSP or TJDFT |
| read_decision | Paginated text for supported TRF3 and TRF4 decisions |

See [coverage](skills/br-legal/references/sources.md) and [counting assumptions](skills/br-legal/references/deadlines.md). A court challenge or incomplete index cannot establish that a decision does not exist. A supplied calendar is an input, not independent verification. Check the original before relying on a result.

## Privacy and testing

Official sites receive the requested document, case number or search terms. Use public identifiers only. The server has no history database, telemetry, automatic filings or credential store. Clients may have their own logging. Keep sensitive material out of queries. Use your own authorized court session separately for restricted documents.

Run `uv run pytest` for offline and loopback tests. Use `uv run python package.py` to build local ZIPs from an allowlist. No publishing step is included.

## License

MIT. See [LICENSE](LICENSE).
