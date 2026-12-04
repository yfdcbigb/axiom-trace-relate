"""FR-31..34: full-text, vector and hybrid SEARCH over theorem descriptions.

Relate 1.5.0 syntax used here (checked empirically, see docs/phaseB-notes.md):
  full-text: MATCH (t:Theorem) SEARCH t IN (FULLTEXT INDEX theorem_text FOR $q LIMIT n)
             SCORE AS s ...                                   (BM25, english analyzer)
  vector:    ... SEARCH t IN (VECTOR INDEX theorem_vec FOR $v [WHERE t.usesChoice = false
             AND t.mathbox = false] LIMIT n) SCORE AS s ...   (cosine; WHERE only on the
             index's WITH properties)
  hybrid:    ... SEARCH t IN (COMBINE (VECTOR INDEX theorem_vec FOR $v LIMIT 40,
             FULLTEXT INDEX theorem_text FOR $q LIMIT 40) USING WRRF LIMIT n) SCORE AS s
             (preview `hybrid-search`; reciprocal-rank fusion with k = 60)
Client-side fallback for hybrid: two SEARCHes (LIMIT 40 each) fused here with
RRF k = 60, ties broken by label (spec 9.3 / Q6b).

Graph filters (FR-34) run on the written-back closure properties:
  --without choice      t.usesChoice = false (no ax-ac, ax-ac2, ax-cc, ax-dc)
  --without <ax-label>  NOT <ax-label> IN t.axioms
  --section <text>      the theorem's section path contains <text> (case-insensitive)
  --no-mathbox          t.mathbox = false
"""
import re
import time

import relate

from . import STORE_PATH

URL = "https://us.metamath.org/mpeuni/{}.html"
FT_INDEX = "theorem_text"
VEC_INDEX = "theorem_vec"
RRF_K = 60
FUSE_DEPTH = 40          # candidates per source for hybrid search (spec Q6)
OVERSAMPLE = 400         # candidates fetched before a post-filter is applied
PREVIEW = "hybrid-search"
# Chosen per spec 9.3 from the measured eval (docs/phaseB-notes.md, eval/results.md).
HYBRID_DEFAULT = "native"
MODES = ("fulltext", "vector", "hybrid")

_TERM = re.compile(r"[A-Za-z0-9]+")
RETURN_COLS = ("RETURN t.label AS label, t.text AS text, s AS score, t.usesChoice AS usesChoice, "
               "t.mathbox AS mathbox, t.section AS section, t.axiomCount AS axiomCount")


def sanitize(query):
    """User text -> a safe full-text query, or None if nothing searchable is left.

    Relate's full-text parser rejects or reinterprets ^ ~ " * ? : ( ) [ ] { } \\ / + - !
    && || and the capitalised operators AND/OR/NOT (phrases are not supported
    at all). We keep only alphanumeric runs, lower-cased, joined by spaces, so
    every query is an any-term BM25 match and never a syntax error.
    """
    terms = [t.lower() for t in _TERM.findall(query or "")]
    return " ".join(terms) if terms else None


def open_search(path=STORE_PATH):
    if not path.exists():
        raise SystemExit(f"store not found: {path} (run `axiomtrace load` first)")
    return relate.connect(str(path), read_only=True, preview=PREVIEW)


def has_vectors(conn):
    rows = conn.execute("SHOW INDEXES").fetchall()
    return any(r["name"] == VEC_INDEX for r in rows)


class Filters:
    def __init__(self, without=None, section=None, no_mathbox=False):
        self.without = without
        self.section = section
        self.no_mathbox = no_mathbox

    def active(self):
        return bool(self.without or self.section or self.no_mathbox)

    def cypher(self):
        """(WHERE clause or '', params) for a post-filter on t."""
        conds, params = [], {}
        if self.without:
            if self.without.lower() == "choice":
                conds.append("t.usesChoice = false")
            else:
                conds.append("NOT $fax IN t.axioms")
                params["fax"] = self.without
        if self.no_mathbox:
            conds.append("t.mathbox = false")
        if self.section:
            conds.append("EXISTS { MATCH (t)-[:IN_SECTION]->(sec:Section) "
                         "WHERE toLower(sec.path) CONTAINS toLower($fsec) }")
            params["fsec"] = self.section
        return ("WHERE " + " AND ".join(conds)) if conds else "", params

    def vector_prefilter(self):
        """In-index WHERE for the vector index (only its WITH properties), or None."""
        if self.section or (self.without and self.without.lower() != "choice"):
            return None
        conds = []
        if self.without:
            conds.append("t.usesChoice = false")
        if self.no_mathbox:
            conds.append("t.mathbox = false")
        return " AND ".join(conds) if conds else ""


def _rows(conn, cypher, params):
    return [dict(r) for r in conn.execute(cypher, params).fetchall()]


def fulltext(conn, query, k=10, filters=None):
    q = sanitize(query)
    if q is None:
        return []
    filters = filters or Filters()
    where, params = filters.cypher()
    limit = OVERSAMPLE if filters.active() else k
    cypher = (f"MATCH (t:Theorem) SEARCH t IN (FULLTEXT INDEX {FT_INDEX} FOR $q LIMIT {limit}) "
              f"SCORE AS s {where} {RETURN_COLS} ORDER BY score DESC, label LIMIT $k")
    return _rows(conn, cypher, {"q": q, "k": k, **params})


def query_vector(query):
    from .embed import embed_query
    return [float(x) for x in embed_query(query)]


def vector(conn, query, k=10, filters=None, qvec=None):
    filters = filters or Filters()
    v = qvec if qvec is not None else query_vector(query)
    pre = filters.vector_prefilter()
    if pre is not None:
        inner = f"WHERE {pre} " if pre else ""
        cypher = (f"MATCH (t:Theorem) SEARCH t IN (VECTOR INDEX {VEC_INDEX} FOR $v {inner}"
                  f"LIMIT {k}) SCORE AS s {RETURN_COLS} ORDER BY score DESC, label")
        return _rows(conn, cypher, {"v": v})
    where, params = filters.cypher()
    cypher = (f"MATCH (t:Theorem) SEARCH t IN (VECTOR INDEX {VEC_INDEX} FOR $v LIMIT {OVERSAMPLE}) "
              f"SCORE AS s {where} {RETURN_COLS} ORDER BY score DESC, label LIMIT $k")
    return _rows(conn, cypher, {"v": v, "k": k, **params})


def hybrid_native(conn, query, k=10, filters=None, qvec=None):
    """COMBINE ... USING WRRF (preview hybrid-search)."""
    q = sanitize(query)
    v = qvec if qvec is not None else query_vector(query)
    if q is None:
        return vector(conn, query, k, filters, qvec=v)
    filters = filters or Filters()
    where, params = filters.cypher()
    limit = OVERSAMPLE if filters.active() else k
    depth = max(FUSE_DEPTH, limit)
    cypher = (f"MATCH (t:Theorem) SEARCH t IN (COMBINE (VECTOR INDEX {VEC_INDEX} FOR $v LIMIT {depth}, "
              f"FULLTEXT INDEX {FT_INDEX} FOR $q LIMIT {depth}) USING WRRF LIMIT {limit}) "
              f"SCORE AS s {where} {RETURN_COLS} ORDER BY score DESC, label LIMIT $k")
    return _rows(conn, cypher, {"q": q, "v": v, "k": k, **params})


def rrf_fuse(rankings, k=10, rrf_k=RRF_K):
    """Reciprocal-rank fusion. rankings: lists of row dicts (best first, key 'label').
    score = sum over lists of 1 / (rrf_k + rank), rank starting at 1; ties by label."""
    scores, rows = {}, {}
    for ranking in rankings:
        for rank, row in enumerate(ranking, start=1):
            lab = row["label"]
            scores[lab] = scores.get(lab, 0.0) + 1.0 / (rrf_k + rank)
            rows.setdefault(lab, row)
    order = sorted(scores, key=lambda lab: (-scores[lab], lab))[:k]
    return [{**rows[lab], "score": scores[lab]} for lab in order]


def hybrid_client(conn, query, k=10, filters=None, qvec=None):
    """Client-side RRF over a full-text and a vector SEARCH (spec Q6b)."""
    v = qvec if qvec is not None else query_vector(query)
    filters = filters or Filters()
    depth = OVERSAMPLE if filters.active() else FUSE_DEPTH
    ft = fulltext(conn, query, depth, filters)
    vec = vector(conn, query, depth, filters, qvec=v)
    if filters.active():
        # fuse the top FUSE_DEPTH of each filtered list, like the unfiltered case
        ft, vec = ft[:FUSE_DEPTH], vec[:FUSE_DEPTH]
    return rrf_fuse([vec, ft], k)


def search(conn, query, mode="hybrid", k=10, filters=None, hybrid=None, qvec=None):
    """Returns (rows, seconds). Each row gets 'rank' and 'url'."""
    t0 = time.perf_counter()
    if mode == "fulltext":
        rows = fulltext(conn, query, k, filters)
    elif mode == "vector":
        rows = vector(conn, query, k, filters, qvec=qvec)
    elif mode == "hybrid":
        how = hybrid or HYBRID_DEFAULT
        fn = hybrid_native if how == "native" else hybrid_client
        rows = fn(conn, query, k, filters, qvec=qvec)
    else:
        raise ValueError(f"unknown mode {mode!r}")
    secs = time.perf_counter() - t0
    for i, r in enumerate(rows, start=1):
        r["rank"] = i
        r["url"] = URL.format(r["label"])
    return rows, secs
