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

## Verification

Exercise article boundaries and suppressed historical wording, calendar transitions and missing years, malformed or mismatched cases, partial results, cancellations, distinct judicial opinions and blocked searches. Test both MCP transports, standalone scripts, a clean archive, official public examples and plugin validation. Verify final archive contents and links. Review release artifacts locally before publishing.
