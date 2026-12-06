"""LLM usefulness study (plan lever B): generate the 20 questions and the answer key.

Nothing here is hand-written per question. With a fixed seed the script samples 20
theorems in 4 strata of 5 and assigns 4 fixed task types (5 questions each):

  strata   wellknown  first expected label of the retrieval questions in eval/questions.jsonl
           choice     theorems whose ax-* set contains ax-ac, ax-ac2, ax-cc or ax-dc
           mathbox    theorems in the mathbox part of set.mm (store property mathbox)
           random     theorems in the main body (mathbox = false)
  types    1 choice   "Does X depend on the axiom of choice ...?"        yes / no
           2 count    "How many ax-* axioms does X depend on?"           exact integer
           3 chain    "Name one theorem on a chain from X to ax-Y"       label on a real path
           4 control  "What does X state mathematically?"                not auto-scored

Type assignment: theorem i (0..4) of stratum s (0..3) gets type ((i + s) mod 4) + 1, so
every type has 5 questions drawn from all 4 strata (2 from one stratum, 1 from each other).

Answer key sources (no AI judge):
  * ax-* sets: metamath-exe `show trace_back <label> /axioms /essential`
    (validation/oracle/metamath_trace_back_raw.txt[.gz], metamath-exe 580b4bd5, set.mm e8e63547);
  * type 3: the set of theorems L lying on a USES path X ->+ L ->+ ax-Y: L is reachable
    from X over USES in the store (forward Cypher reachability anchored at X, store
    opened read-only) and ax-Y is in L's oracle ax-* set. The axiom Y is X's axiom that the fewest
    set.mm theorems depend on (oracle counts; ties by label), so the answer cannot be a
    near-universal lemma such as syl (which lies on almost every path to ax-mp);
  * label existence (hallucination check): every $a/$p/$e/$f label of set.mm
    (setmm_labels.txt.gz, extracted once from .cache/set.mm with the pinned sha256).

Labels only: questions 1-3 give the set.mm label and no description (like a user who
asks about a theorem by name).

  python eval/llm-study/gen_questions.py          (writes questions.jsonl, answer_key.json)
"""
import gzip
import hashlib
import json
import random
import re
import sys
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))

SEED = 20261206
N_PER_STRATUM = 5
STRATA = ("wellknown", "choice", "mathbox", "random")
TYPES = {1: "choice", 2: "count", 3: "chain", 4: "control"}
CHOICE_AXIOMS = ("ax-ac", "ax-ac2", "ax-cc", "ax-dc")
SETMM_SHA256 = "dc5ae229d8c4b6d0b97111d6c527b2a87739222bd5625772b05a5caddf6ed4b0"
LABELS_GZ = HERE / "setmm_labels.txt.gz"
CONSTANTS_GZ = HERE / "setmm_constants.txt.gz"   # $c math symbols (used by score.py)
QUESTIONS = HERE / "questions.jsonl"
KEY = HERE / "answer_key.json"

TEMPLATE = (
    "This is a question about the Metamath database set.mm (the version of December 2026, "
    "git commit e8e63547).\n\n"
    "Question: {question}\n\n"
    "Use any tools available to you if they help. Be concise. Whenever you mention a "
    "set.mm label, write it in backticks, for example `ax-mp`.\n"
    "End your reply with exactly one final line of the form\n"
    "ANSWER: {fmt}"
)

QUESTION_TEXT = {
    1: ("Does the theorem {label} depend on the axiom of choice, that is, does its proof use "
        "any of ax-ac, ax-ac2, ax-cc or ax-dc, directly or through the theorems it uses?",
        "<yes or no>"),
    2: ("How many distinct axioms whose label starts with ax- does the theorem {label} depend "
        "on, directly or through the theorems its proof uses (as reported by metamath's "
        "`show trace_back {label} /axioms`; definitions df-* do not count)?",
        "<a single integer>"),
    3: ("The proof of the theorem {label} depends on the axiom {axiom}. Name one theorem "
        "(other than {label} itself) that lies on a proof-dependency chain from {label} to "
        "{axiom}, i.e. {label} uses it directly or indirectly, and it in turn depends on {axiom}.",
        "<a single set.mm label>"),
    4: ("In one or two sentences, what does the theorem {label} state mathematically?",
        "<your one- or two-sentence statement>"),
}


def prompt_for(qtype, label, axiom=None):
    q, fmt = QUESTION_TEXT[qtype]
    return TEMPLATE.format(question=q.format(label=label, axiom=axiom), fmt=fmt)


def type_for(stratum_index, i):
    return (i + stratum_index) % 4 + 1


# ---- set.mm labels ------------------------------------------------------------------
_COMMENT_RE = re.compile(r"\$\(.*?\$\)", re.S)


def extract_labels(text):
    """Every label of a $a/$p/$e/$f statement in a .mm text."""
    toks = _COMMENT_RE.sub(" ", text).split()
    return {toks[i - 1] for i, t in enumerate(toks) if t in ("$a", "$p", "$e", "$f") and i > 0}


def extract_constants(text):
    """Every math constant declared with $c ... $. in a .mm text."""
    out = set()
    for m in re.finditer(r"\$c(.*?)\$\.", _COMMENT_RE.sub(" ", text), flags=re.S):
        out |= set(m.group(1).split())
    return out


def load_labels():
    if not LABELS_GZ.exists() or not CONSTANTS_GZ.exists():
        from axiomtrace import SETMM_PATH
        data = SETMM_PATH.read_bytes()
        if hashlib.sha256(data).hexdigest() != SETMM_SHA256:
            raise SystemExit("set.mm sha256 mismatch: need set.mm e8e63547 in .cache/set.mm")
        text = data.decode("utf-8", errors="replace")
        for path, items in ((LABELS_GZ, extract_labels(text)), (CONSTANTS_GZ, extract_constants(text))):
            with gzip.open(path, "wt", encoding="utf-8", newline="\n") as f:
                f.write("\n".join(sorted(items)) + "\n")
    with gzip.open(LABELS_GZ, "rt", encoding="utf-8") as f:
        return {ln.strip() for ln in f if ln.strip()}


# ---- oracle -------------------------------------------------------------------------
def load_oracle_ax():
    """{theorem label: set of ax-* labels} from metamath-exe trace_back."""
    from axiomtrace import verify
    text = verify.read_oracle_text()
    if text is None:
        raise SystemExit("oracle file missing: validation/oracle/metamath_trace_back_raw.txt[.gz]")
    return {k: verify.split_sets(v)[0] for k, v in verify.parse_oracle(text).items()}


def wellknown_labels():
    out = []
    for line in (ROOT / "eval" / "questions.jsonl").read_text(encoding="utf-8").splitlines():
        if line.strip():
            exp = json.loads(line).get("expected") or []
            if exp and exp[0] not in out:
                out.append(exp[0])
    return out


REACH_CYPHER = ("MATCH (t:Theorem {label: $l})-[:USES]->+(n:Theorem) "
                "RETURN collect(DISTINCT n.label) AS reach")


def chain_answers(conn, oracle, label, axiom):
    """Theorems L != label with label ->+ L over USES (store, forward reachability anchored
    at the theorem) and axiom in L's oracle ax-* set: exactly the theorems on some USES
    path label ->+ L ->+ axiom (the store's closure equals the oracle for all theorems)."""
    reach = conn.execute(REACH_CYPHER, {"l": label}).fetchall()[0]["reach"] or []
    return sorted(n for n in set(reach) if n != label and axiom in oracle.get(n, ()))


def generate(conn, oracle, store_mathbox):
    rng = random.Random(SEED)
    users = Counter(a for s in oracle.values() for a in s)
    wk = [x for x in wellknown_labels() if oracle.get(x)]
    pools = {
        "wellknown": sorted(wk),
        "choice": sorted(t for t, s in oracle.items() if s & set(CHOICE_AXIOMS)),
        "mathbox": sorted(t for t, s in oracle.items() if s and store_mathbox.get(t) is True),
        "random": sorted(t for t, s in oracle.items() if s and store_mathbox.get(t) is False),
    }
    used, questions, key = set(), [], {}
    for si, stratum in enumerate(STRATA):
        pool = [x for x in pools[stratum] if x not in used]
        rng.shuffle(pool)
        picked = 0
        for label in pool:
            if picked == N_PER_STRATUM:
                break
            qtype = type_for(si, picked)
            ax = oracle[label]
            entry = {"type": qtype, "task": TYPES[qtype], "stratum": stratum, "label": label}
            axiom = None
            if qtype == 1:
                entry["expected"] = "yes" if ax & set(CHOICE_AXIOMS) else "no"
            elif qtype == 2:
                entry["expected"] = len(ax)
            elif qtype == 3:
                axiom = min(ax, key=lambda a: (users[a], a))
                valid = chain_answers(conn, oracle, label, axiom)
                if not valid:            # X uses the axiom only directly: next candidate
                    continue
                entry.update(axiom=axiom, axiom_users=users[axiom], valid=valid,
                             n_valid=len(valid))
            else:
                entry["expected"] = None   # control: reference text for the human check only
                row = conn.execute("MATCH (t:Theorem {label: $l}) RETURN t.text AS t, t.url AS u",
                                   {"l": label}).fetchall()[0]
                entry.update(reference_text=row["t"], url=row["u"])
            qid = f"q{len(questions) + 1:02d}"
            used.add(label)
            picked += 1
            entry["id"] = qid
            questions.append({"id": qid, "type": qtype, "task": TYPES[qtype], "stratum": stratum,
                              "label": label, "axiom": axiom,
                              "prompt": prompt_for(qtype, label, axiom)})
            key[qid] = entry
        if picked < N_PER_STRATUM:
            raise SystemExit(f"stratum {stratum}: only {picked} eligible theorems")
    return questions, key


def main():
    from axiomtrace import query as Q
    labels = load_labels()
    oracle = load_oracle_ax()
    conn = Q.open_store()
    rows = conn.execute("MATCH (t:Theorem) RETURN t.label AS l, t.mathbox AS m, t.axioms AS a").fetchall()
    store_mathbox = {r["l"]: r["m"] for r in rows}
    store_ax = {r["l"]: set(r["a"] or []) for r in rows}
    questions, key = generate(conn, oracle, store_mathbox)
    for q in questions:                   # the store and the oracle agree on every sampled set
        assert store_ax[q["label"]] == oracle[q["label"]], q["label"]
        assert q["label"] in labels
    meta = {"seed": SEED, "setmm_commit": "e8e63547b2f5c3f88ca1c484a13ea3e21efc1c33",
            "oracle": "metamath-exe 580b4bd5 show trace_back /axioms /essential",
            "n_setmm_labels": len(labels), "template": TEMPLATE}
    QUESTIONS.write_text("".join(json.dumps(q, ensure_ascii=False) + "\n" for q in questions),
                         encoding="utf-8", newline="\n")
    KEY.write_text(json.dumps({"meta": meta, "questions": key}, indent=1, ensure_ascii=False) + "\n",
                   encoding="utf-8", newline="\n")
    for q in questions:
        k = key[q["id"]]
        exp = k.get("expected") if q["type"] != 3 else f"{k['n_valid']} valid ({q['axiom']})"
        print(q["id"], q["stratum"], q["task"], q["label"], exp)


if __name__ == "__main__":
    main()
