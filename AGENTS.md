# br-legal

Start with [scope and use](README.md), the [research instructions](skills/br-legal/SKILL.md) and the [design](docs/design.md).

- Keep the distributed skill, fixtures, documentation and examples free of personal matters, workstation paths, credentials and private session data. Use public documentation examples or invented test data. Never copy a personal legal assistant configuration into this project.
- Prefer official sources. Check the applicable version of a statute, its precise part and any repealed text. Preserve separate identities for the court, the author of a quoted decision and the majority ruling.
- Keep the source interfaces read-only. Mark missing coverage, stale data and access challenges explicitly. Do not infer a verified deadline from a partial calendar or a definitive absence from a failed search.
- Keep the CLI and both MCP transports aligned. For behavior changes, test the affected official source and run the offline suite including both transports. For release changes, validate the extracted archives and check the explicit file lists in `package.py`.
- Publish releases, hosted endpoints and directory submissions only after the owner has reviewed the artifacts. A local manifest validation does not establish directory eligibility or authorize a release.
