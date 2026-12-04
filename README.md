# axiom-trace-relate
Trace which axioms every Metamath theorem really depends on, with a Relate graph, hybrid search and MCP for AI assistants.

(The full README comes in a later phase; see `docs/phaseA-notes.md` and `docs/phaseB-notes.md`.)

## MCP (no API key needed for the scripted demo)

- Native, read-only: `relate serve --database data/axiomtrace --mcp stdio --read-only`
- Wrapper with verifiable answers: `axiomtrace-mcp --store data/axiomtrace` (after `pip install .`)
- Scripted client: `python scripts/mcp_demo.py --all` → transcript in `docs/mcp-session.md`
- Host configuration (Claude Code, Claude Desktop, Cursor): `docs/mcp-hosts.md`
