"""FR-05/06/71: write the Relate directory store.

The store is built in build/staging/axiomtrace/ and only moved to
data/axiomtrace/ after the build and the count check succeed, so a failed
build never leaves a half-written published store.

Graph model (spec 7.1/7.2):
  (:Assertion:Theorem|:Axiom|:Definition|:OtherAxiom {label, ...})
  (:Section {sid, title, level, path, mathbox})
  (:Build {...})
  (Theorem)-[:USES]->(Assertion)       only `|-` statements, deduplicated
  (Assertion)-[:IN_SECTION]->(Section)
  (Section)-[:CHILD_OF]->(Section)
Syntax statements ($a/$p of type wff/class/setvar) get no nodes.

Search (Phase B, spec 7.3): `text` is the cleaned description (clean.py);
full-text index `theorem_text` on Theorem [text, label] (english analyzer);
optional INT8 384-d `embedding` on Theorem + vector index `theorem_vec`
(cosine, filter properties usesChoice and mathbox).
"""
import datetime as dt
import json
import os
import shutil
import subprocess
import time

import relate

from .clean import clean_comment
from .closure import CHOICE_AXIOMS, STRONG_AXIOMS

NODE_CLASSES = ("Theorem", "Axiom", "Definition", "OtherAxiom")
URL = "https://us.metamath.org/mpeuni/{}.html"
BATCH = 5000

PART_GROUPS = [   # part title prefix -> axiom group
    ("CLASSICAL FIRST-ORDER LOGIC", "logic"),
    ("ZF (", "ZF"),
    ("ZFC (", "choice"),
    ("TG (", "TG"),
    ("REAL AND COMPLEX NUMBERS", "real"),
    ("SUPPLEMENTARY MATERIAL", "mathbox"),
]


FULLTEXT_INDEX = "theorem_text"
VECTOR_INDEX = "theorem_vec"
FULLTEXT_DDL = ("CREATE FULLTEXT INDEX theorem_text IF NOT EXISTS FOR (t:Theorem) "
                "ON EACH [t.text, t.label] OPTIONS {indexConfig: {`fulltext.analyzer`: 'english'}}")
VECTOR_DDL = ("CREATE VECTOR INDEX theorem_vec IF NOT EXISTS FOR (t:Theorem) ON (t.embedding) "
              "WITH [t.usesChoice, t.mathbox] OPTIONS {indexConfig: "
              "{`vector.dimensions`: 384, `vector.similarity_function`: 'cosine'}}")


def part_title(sections, sid):
    while sid is not None and sections[sid]["parent"] is not None:
        sid = sections[sid]["parent"]
    return sections[sid]["title"] if sid is not None else ""


def axiom_group(label, part):
    if label in CHOICE_AXIOMS:
        return "choice"
    if label in STRONG_AXIOMS:
        return "TG"
    for prefix, group in PART_GROUPS:
        if part.startswith(prefix):
            return group
    return "other"


def node_rows(records, closure, sections):
    """Group node property maps by class label."""
    rows = {c: [] for c in NODE_CLASSES}
    for r in records:
        if r["cls"] not in rows:
            continue                      # Syntax / SyntaxTheorem: counted, no node
        sid = r["section"]
        text, nmath = clean_comment(r["comment"])
        props = {
            "label": r["label"], "text": text, "mathStrings": nmath,
            "seq": r["seq"], "sid": sid,
            "section": sections[sid]["title"] if sid is not None else None,
            "mathbox": r["mathbox"], "url": URL.format(r["label"]),
        }
        if r["mathboxOwner"]:
            props["mathboxOwner"] = r["mathboxOwner"]
        if r["cls"] == "Theorem":
            c = closure[r["label"]]
            props.update({k: c[k] for k in ("axioms", "axiomCount", "defCount", "usesChoice",
                                            "choiceAxioms", "depth")})
            props["usesGroth"] = c["usesGroth"]
            props["usesCount"] = len(r["uses"])
        elif r["cls"] == "Axiom":
            props["group"] = axiom_group(r["label"], part_title(sections, sid))
            props["isChoice"] = r["label"] in CHOICE_AXIOMS
        rows[r["cls"]].append(props)
    return rows


def batches(items, size=BATCH):
    for i in range(0, len(items), size):
        yield items[i:i + size]


def run_batched(conn, cypher, items, what):
    t0 = time.perf_counter()
    for i, chunk in enumerate(batches(items)):
        conn.execute(cypher, {"rows": chunk})
        conn.commit()
        if i % 20 == 0:
            print(f"  {what}: {min((i + 1) * BATCH, len(items))}/{len(items)} "
                  f"({time.perf_counter() - t0:.1f}s)", flush=True)
    return round(time.perf_counter() - t0, 1)


def dir_size(path):
    total, largest = 0, ("", 0)
    for root, _dirs, files in os.walk(path):
        for name in files:
            p = os.path.join(root, name)
            s = os.path.getsize(p)
            total += s
            if s > largest[1]:
                largest = (os.path.relpath(p, path).replace(os.sep, "/"), s)
    return total, largest


def build_store(path, records, closure, sections, build_props, vectors=None):
    """Create a fresh directory store at `path`. Returns timing dict.
    `vectors`: optional {label: int8 array(384)} written as Theorem.embedding."""
    if path.exists():
        shutil.rmtree(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    timings = {}
    t0 = time.perf_counter()
    conn = relate.connect(str(path), read_only=False)
    try:
        conn.execute("CREATE CONSTRAINT assertion_label IF NOT EXISTS "
                     "FOR (a:Assertion) REQUIRE a.label IS UNIQUE")
        conn.execute("CREATE CONSTRAINT section_sid IF NOT EXISTS "
                     "FOR (s:Section) REQUIRE s.sid IS UNIQUE")
        conn.execute("CREATE INDEX theorem_choice IF NOT EXISTS FOR (t:Theorem) ON (t.usesChoice)")
        conn.commit()

        sec_rows = [{k: s[k] for k in ("sid", "title", "level", "path", "mathbox")}
                    for s in ({**s, "sid": s["id"]} for s in sections)]
        timings["sections"] = run_batched(
            conn, "UNWIND $rows AS r CREATE (s:Section) SET s = r", sec_rows, "sections")
        child = [{"c": s["id"], "p": s["parent"]} for s in sections if s["parent"] is not None]
        timings["childOf"] = run_batched(
            conn, "UNWIND $rows AS r MATCH (c:Section {sid: r.c}), (p:Section {sid: r.p}) "
                  "CREATE (c)-[:CHILD_OF]->(p)", child, "CHILD_OF")

        for cls, items in node_rows(records, closure, sections).items():
            timings[f"nodes{cls}"] = run_batched(
                conn, f"UNWIND $rows AS r CREATE (n:Assertion:{cls}) SET n = r", items, cls)

        in_sec = [{"l": r["label"], "s": r["section"]} for r in records
                  if r["cls"] in NODE_CLASSES and r["section"] is not None]
        timings["inSection"] = run_batched(
            conn, "UNWIND $rows AS r MATCH (a:Assertion {label: r.l}), (s:Section {sid: r.s}) "
                  "CREATE (a)-[:IN_SECTION]->(s)", in_sec, "IN_SECTION")

        uses = [{"s": r["label"], "t": u} for r in records if r["cls"] == "Theorem" for u in r["uses"]]
        timings["uses"] = run_batched(
            conn, "UNWIND $rows AS r MATCH (a:Assertion {label: r.s}), (b:Assertion {label: r.t}) "
                  "CREATE (a)-[:USES]->(b)", uses, "USES")

        t1 = time.perf_counter()
        conn.execute(FULLTEXT_DDL)
        conn.commit()
        timings["fulltextIndex"] = round(time.perf_counter() - t1, 1)
        if vectors:
            vrows = [{"l": lab, "v": [int(x) for x in vec]} for lab, vec in vectors.items()]
            timings["embeddings"] = run_batched(
                conn, "UNWIND $rows AS r MATCH (t:Theorem {label: r.l}) "
                      "SET t.embedding = vector(r.v, 384, INT8)", vrows, "embedding")
            t1 = time.perf_counter()
            conn.execute(VECTOR_DDL)
            conn.commit()
            timings["vectorIndex"] = round(time.perf_counter() - t1, 1)

        conn.execute("CREATE (b:Build) SET b = $p", {"p": build_props})
        conn.commit()
    finally:
        conn.close()
    timings["total"] = round(time.perf_counter() - t0, 1)
    return timings


def expected_counts(records, sections):
    by_cls = {c: sum(1 for r in records if r["cls"] == c) for c in NODE_CLASSES}
    return {
        **by_cls,
        "Assertion": sum(by_cls.values()),
        "Section": len(sections),
        "Build": 1,
        "USES": sum(len(r["uses"]) for r in records if r["cls"] == "Theorem"),
        "IN_SECTION": sum(1 for r in records if r["cls"] in NODE_CLASSES and r["section"] is not None),
        "CHILD_OF": sum(1 for s in sections if s["parent"] is not None),
    }


def store_counts(path):
    """Open read-only and count nodes per label and relationships per type."""
    t0 = time.perf_counter()
    conn = relate.connect(str(path), read_only=True)
    open_s = time.perf_counter() - t0
    try:
        first = conn.execute("MATCH (n:Build) RETURN count(n) AS n").fetchall()
        first_query_s = time.perf_counter() - t0
        got = {"Build": first[0]["n"]}
        for lab in NODE_CLASSES + ("Assertion", "Section"):
            got[lab] = conn.execute(f"MATCH (n:{lab}) RETURN count(n) AS n").fetchall()[0]["n"]
        for rel in ("USES", "IN_SECTION", "CHILD_OF"):
            got[rel] = conn.execute(f"MATCH ()-[r:{rel}]->() RETURN count(r) AS n").fetchall()[0]["n"]
        got["withEmbedding"] = conn.execute(
            "MATCH (t:Theorem) WHERE t.embedding IS NOT NULL RETURN count(t) AS n").fetchall()[0]["n"]
        got["indexes"] = sorted(r["name"] for r in conn.execute("SHOW INDEXES").fetchall()
                                if r["type"] in ("FULLTEXT", "VECTOR"))
    finally:
        conn.close()
    return got, round(open_s, 2), round(first_query_s, 2)


def publish(staging, target):
    """Replace `target` by `staging` (rename on the same volume)."""
    old = target.with_name(target.name + ".old")
    if old.exists():
        shutil.rmtree(old)
    if target.exists():
        os.rename(target, old)
    os.rename(staging, target)
    if old.exists():
        shutil.rmtree(old)


def relate_exe():
    exe = shutil.which("relate")
    default = os.path.expanduser("~/AppData/Local/Programs/relate/relate.exe")
    return exe or (default if os.path.exists(default) else None)


def compact(path):
    """Rewrite a directory store with `relate clone` (drops superseded snapshot
    files left behind by later writes) and swap it in place. Returns seconds,
    or None if the relate CLI is not installed."""
    exe = relate_exe()
    if exe is None:
        print("warning: relate CLI not found; store not compacted")
        return None
    t0 = time.perf_counter()
    tmp = path.with_name(path.name + ".compact")
    if tmp.exists():
        shutil.rmtree(tmp)
    subprocess.run([exe, "clone", str(path), str(tmp)], check=True,
                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    publish(tmp, path)
    return round(time.perf_counter() - t0, 1)


def build_props(meta, counts, model="none (no embeddings in this store)"):
    return {
        "setmmSha": meta.get("setmmSha"), "setmmSha256": meta.get("setmmSha256"),
        "builtAt": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "relateVersion": relate.__version__, "model": model,
        "counts": json.dumps(counts, sort_keys=True),
    }
