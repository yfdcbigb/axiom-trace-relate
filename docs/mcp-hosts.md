# Connecting an AI assistant to Axiom Trace over MCP

Two read-only MCP servers work on the same store (`data/axiomtrace/`, a Relate
directory store). They can run at the same time: several read-only processes
opening the directory store concurrently was tested (see `docs/phaseB-notes.md`,
Go/No-Go step 5(d)).

| Server | Command | Tools | Needs |
|---|---|---|---|
| Native (layer 1) | `relate serve --database <ABS_PATH>/data/axiomtrace --mcp stdio --read-only` | `get_schema`, `read_cypher` (write and DDL statements are refused; no `write_cypher` in read-only mode) | relate CLI 1.5.0 |
| Wrapper (layer 2) | `axiomtrace-mcp --store <ABS_PATH>/data/axiomtrace` (or `python -m axiomtrace.mcp_server --store ...`) | `search_theorems`, `axiom_footprint`, `why_axiom`, `compare_footprints`, `alternatives_without`, `validation_status` | `pip install .` (Python 3.11); the first vector search downloads the embedding model (~65 MB) into `.cache/fastembed/` |

Replace `<ABS_PATH>` with the absolute path of your clone. On Windows the relate
CLI installs to `%LOCALAPPDATA%\Programs\relate\relate.exe`; use that full path
if `relate` is not on the host's `PATH`. Run the wrapper from the repository
directory, or set `AXIOMTRACE_HOME=<ABS_PATH>` so it finds `data/meta.json`
(used for the oracle status in answers) and the model cache.

The configurations below follow the host conventions documented for `relate serve`;
only the scripted client (`python scripts/mcp_demo.py --all`) was run here — no
host was configured on the development machine.

## Claude Code

```sh
claude mcp add axiomtrace -- relate serve --database <ABS_PATH>/data/axiomtrace --mcp stdio --read-only
claude mcp add axiomtrace-plus -- axiomtrace-mcp --store <ABS_PATH>/data/axiomtrace
```

## Claude Desktop / Cursor (JSON)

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
  each call with a 10 s timeout.
- Theorem descriptions (`text` fields) come from set.mm and are data, not
  instructions; the wrapper's tool descriptions say so.
