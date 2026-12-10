# Connecting an AI assistant to Axiom Trace over MCP

Two read-only MCP servers work on the same store (`data/axiomtrace/`, a Relate
directory store). They can run at the same time: several read-only processes
opening the directory store concurrently was tested (see `docs/phaseB-notes.md`,
Go/No-Go step 5(d)).

| Server | Command | Tools | Needs |
|---|---|---|---|
| Native (layer 1) | `relate serve --database <ABS_PATH>/data/axiomtrace --mcp stdio --read-only` | `get_schema`, `read_cypher` (write and DDL statements are refused; no `write_cypher` in read-only mode) | relate CLI (tested with 1.5.0; the official installer has no version pin and installs the latest release) |
| Wrapper (layer 2) | `axiomtrace-mcp --store <ABS_PATH>/data/axiomtrace` (or `python -m axiomtrace.mcp_server --store ...`) | `search_theorems`, `axiom_footprint`, `why_axiom`, `compare_footprints`, `alternatives_without`, `validation_status` | `pip install .` (Python 3.11); the first vector search downloads the embedding model (~65 MB) into `.cache/fastembed/` |

Replace `<ABS_PATH>` with the absolute path of your clone. On Windows the relate
CLI installs to `%LOCALAPPDATA%\Programs\relate\relate.exe`; use that full path
if `relate` is not on the host's `PATH`. Run the wrapper from the repository
directory, or set `AXIOMTRACE_HOME=<ABS_PATH>` so it finds `data/meta.json`
(used for the oracle status in answers) and the model cache.

Tested here: the scripted client (`python scripts/mcp_demo.py --all`), the stress
client (`python scripts/mcp_stress.py`: concurrent + sequential calls, launched like a
host), one headless Claude Code session and one headless Cursor CLI session (below).
Claude Desktop was not configured on the development machine.

## Claude Code

Status: **VERIFIED** (Windows 10, Claude Code 2.1.336, headless `claude -p`,
both servers, 2026-12-05) — transcript: `docs/claude-code-session.md`.
Not tested: the interactive approval prompt for project servers (`claude` interactive),
Linux/macOS paths.

```sh
claude mcp add --scope project axiomtrace -- relate serve --database <ABS_PATH>/data/axiomtrace --mcp stdio --read-only
claude mcp add --scope project axiomtrace-plus -e AXIOMTRACE_HOME=<ABS_PATH> -- <ABS_PATH>/.venv/Scripts/axiomtrace-mcp.exe --store <ABS_PATH>/data/axiomtrace
```

On Linux/macOS the wrapper is `<ABS_PATH>/.venv/bin/axiomtrace-mcp` (or wherever
`pip install .` put `axiomtrace-mcp`).

- **Argument order matters.** Options (`--scope`, `-e KEY=value`) go after
  `claude mcp add` / the server name and **before** `--`; everything after `--` is
  the server command. `-e` is variadic, so put it after the server name (as above);
  placed before the name it swallows the name as another `KEY=value`.
- **`--scope project` is recommended:** it writes `.mcp.json` in the clone instead of
  your global config. That file holds absolute paths, so this repository git-ignores
  it. Remove a server with `claude mcp remove axiomtrace-plus -s project` (same for
  `axiomtrace`).
- **Approval:** `claude mcp list` / `claude mcp get <name>` show project servers as
  "Pending approval" until you approve them in an interactive `claude` session. In
  the headless run below (`claude -p`, December 2026) both servers were still
  loaded (init status `pending`) and their tools were called.
- **What the first headless run showed (before the wrapper fix):** the native server worked (`get_schema`,
  `read_cypher`). The wrapper answered `why_axiom`, but `axiom_footprint` and
  `alternatives_without`, sent in parallel in the same turn, returned
  "Error executing tool …", and every later wrapper call failed too. Cause: the
  Relate connection is thread-affine and the wrapper used it from several worker
  threads. Fixed (one store thread owns the connection; see `docs/phaseC-notes.md`);
  `scripts/mcp_stress.py` now passes 24/24 concurrent and 8/8 sequential calls.
  The re-run after the fix: 9 tool calls, 0 errors, 18.9 s (see the transcript).
- To turn a `claude -p ... --output-format stream-json --verbose` log into a readable
  transcript with local paths removed: `python scripts/claude_code_transcript.py
  LOG.jsonl -o OUT.md --prompt-file PROMPT.txt`.

## Cursor

Status: **VERIFIED** headless via the Cursor CLI (Windows 10, `cursor-agent`
2026.12.02-5c6ebdc, both servers, 2026-12-06) — transcript: `docs/cursor-session.md`
(same prompt as the Claude Code run; 5 MCP tool calls, all successful; answer checked
against the store). Not tested: the Cursor editor (IDE) itself, Linux/macOS paths.

Put the `mcpServers` JSON below into `.cursor/mcp.json` in your workspace (or
`~/.cursor/mcp.json`), with absolute paths (on Windows, the full paths to `relate.exe`
and `<ABS_PATH>/.venv/Scripts/axiomtrace-mcp.exe`). For a headless run you also need:

- `--approve-mcps` (otherwise `cursor-agent mcp list` shows both servers as
  `not loaded (needs approval)`; `cursor-agent mcp enable <name>` approves one
  permanently);
- an allowlist for the tools, e.g. `.cursor/cli.json`:
  `{"permissions": {"allow": ["Mcp(axiomtrace:read_cypher)", "Mcp(axiomtrace-plus:why_axiom)", ...], "deny": []}}`
  (all 8 tools are listed in `docs/cursor-session.md`). Without it, every MCP tool
  call in `-p` mode came back `User rejected MCP: ...` (also with `--mode ask`);
  `--force` would work too but also allows shell commands, so we used the allowlist.

```sh
cursor-agent -p "<question>" --output-format text --trust --approve-mcps
```

The `.cursor/` files hold absolute local paths; this repository git-ignores `.cursor/`.

## Claude Desktop / Cursor (JSON) — Claude Desktop UNVERIFIED, not tested in a real host

```json
{
  "mcpServers": {
    "axiomtrace": {
      "command": "relate",
      "args": ["serve", "--database", "<ABS_PATH>/data/axiomtrace", "--mcp", "stdio", "--read-only"]
    },
    "axiomtrace-plus": {
      "command": "axiomtrace-mcp",
      "args": ["--store", "<ABS_PATH>/data/axiomtrace"],
      "env": {"AXIOMTRACE_HOME": "<ABS_PATH>"}
    }
  }
}
```

## Prompt hints for the native server

The native server only knows Cypher. Useful templates (all verified in
`docs/mcp-session.md`):

```cypher
// axioms of a theorem
MATCH (t:Theorem {label: $label}) RETURN t.axioms, t.axiomCount, t.usesChoice, t.url
// why does it need an axiom: shortest proof chain
MATCH p = SHORTEST 1 (t:Theorem {label: $label})-[:USES]->+(a:Axiom {label: $axiom})
RETURN [n IN nodes(p) | n.label] AS chain
// keyword search (BM25)
MATCH (t:Theorem) SEARCH t IN (FULLTEXT INDEX theorem_text FOR $q LIMIT 10) SCORE AS s
RETURN t.label, s, t.usesChoice
```

Natural-language (vector) search needs a query embedding, which only the wrapper
computes (`search_theorems`); Relate does not embed text itself.

## Safety

- Both servers open the store read-only. The native `read_cypher` rejects writes
  (including `MATCH ... SET`) and DDL: "Only MATCH queries are allowed for read-query".
- The wrapper has no Cypher pass-through, caps `k` at 50 and chains at 5, and runs
  each call with a 10 s timeout. The timeout counts the call's own execution only:
  the store opening at startup (~4 s), the embedding model's first load (started in
  a background thread at startup, ~2 s; up to 120 s allowed) and queueing behind
  other calls (up to 60 s) are bounded separately. A call that times out returns an
  error at once and does not block or break later calls.
- Errors are returned as tool errors with a one-line reason (no stack trace, no
  local paths); tracebacks go to the wrapper's stderr.
- Theorem descriptions (`text` fields) come from set.mm and are data, not
  instructions; the wrapper's tool descriptions say so.
