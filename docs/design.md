# Brazilian legal research tools

## Purpose and scope

A single Python implementation serves a Claude Code plugin, a portable skill archive and an MCP server. The default language for answers follows the reader. Keep official terms and short excerpts in Portuguese. The local review precedes any decision about distribution, repository ownership or hosting.

## Data flow

- Resolve a federal instrument by alias or validated Planalto URL. Select an article from its official text. Return its text, link and retrieval date. Treat versions, amendment notes, vetoes and uncertainty explicitly.
- Consult DJEN and DataJud separately by public CNJ number and court. Report availability, cancellation, update times and incomplete enumeration. The client may compare IDs across calls. Private documents, certificates, sign-in and notifications remain with the user. Provide court portal links for manual checks.
- Search public decisions through the federal courts' CJF index, the TRF4 portal or a state court portal in a fresh, short-lived browser. Distinguish the index from full decisions. Check who spoke, which court decided and which opinion prevailed.
- Compute a civil procedural period in business days from an explicit event, period and court calendar. Automatic calendar import is scoped to the appellate TRF4 calendar. Other courts and venues accept verified dated calendars. Distinguish availability, publication, count start, suspension, closure and endpoint-only exceptions.
- A short guide ties procedural questions to source articles. Source text and legal interpretation remain separate.

## Failure and privacy

No evidence of absence from an unavailable site or incomplete page. No automated filings. No remote browser sessions, case database, credential files, case-number logs or user-supplied network destinations outside validated official sources. Use stdio by default and loopback-only Streamable HTTP on demand. Package allowlists keep drafts, local data, examples from individual matters and test output out of release assets.

## Hosted mode

The HTTP transport can serve clients through an HTTPS reverse proxy on the same host. Stdio remains the default, and `--transport http` still binds `127.0.0.1:8787` unless `--host` or `--port` say otherwise.

- Each `--public-host NAME` adds `NAME` and `NAME:443` to the allowed Host values and `https://NAME` to the allowed origins, next to the loopback entries. NAME must be a DNS host name without scheme, port or path.
- With `--trust-forwarded`, a request from a loopback peer is attributed to the rightmost `X-Forwarded-For` entry. Otherwise the TCP peer address identifies the client.
- Tool calls run in the SDK's worker threads; browser searches run one at a time per process; a search that finds another one running gets a busy reply at once; there is no separate call cap.
- Each client address has a token bucket that holds 20 requests and refills 20 per minute, both set by `--rate-per-minute` (at least 1). An empty bucket yields HTTP 429 with `Retry-After` in whole seconds. The table drops the least recently seen clients beyond 10,000 entries. `/health` is exempt.
- `BRLEGAL_UNAVAILABLE_SOURCES` lists the source keys `planalto`, `djen`, `datajud`, `cjf`, `trf3`, `trf4`, `tjsp` and `tjdft` that the host cannot reach. A call that needs a listed source returns an unavailable status before any request, and the server instructions name the listed sources. An unknown key stops the CLI and the server at startup.
- `GET /health` reports the status, the version and the unavailable sources without outbound calls. The MCP endpoint stays at `/mcp`.
- Logs never contain tool arguments, client addresses or rate-limit events. A failed tool logs only its name and the exception class.

## Verification

Exercise article boundaries and suppressed historical wording, calendar transitions and missing years, malformed or mismatched cases, partial results, cancellations, distinct judicial opinions and blocked searches. Test both MCP transports, standalone scripts, a clean archive, official public examples and plugin validation. Verify final archive contents and links. Review release artifacts locally before publishing.
