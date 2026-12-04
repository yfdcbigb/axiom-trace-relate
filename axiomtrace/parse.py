"""FR-02/03/04: a pure-Python Metamath parser for set.mm.

It reads the database once, in file order, and produces one record per
assertion ($a / $p) with:
  * label, keyword, typecode, class (Axiom / Definition / OtherAxiom /
    Syntax / Theorem / SyntaxTheorem)
  * the description comment that immediately precedes the statement
  * section path and mathbox owner (from the decorated header comments)
  * `uses`: deduplicated labels of the `|-` assertions referenced in the proof
  * `syntaxRefs`: number of distinct syntax assertions referenced

Proofs (normal and compressed) are checked structurally: every label must be
an earlier assertion or an in-scope hypothesis, compressed letter strings must
decode, and a stack simulation using each assertion's number of mandatory
hypotheses must end with exactly one entry.  It does not unify formulas
(it is not a proof verifier); it only extracts and sanity-checks references.
"""
import json
import re
import time

PROVABLE = "|-"
# Header decoration lines, from the set.mm conventions (outermost first).
HEADER_STYLES = [
    (1, re.compile(r"^#{40,}$")),          # part        ######
    (2, re.compile(r"^(#\*){20,}#?$")),     # chapter     #*#*#*
    (3, re.compile(r"^(=-){20,}=?$")),      # section     =-=-=-
    (4, re.compile(r"^(-\.){20,}-?$")),     # subsection  -.-.-.
]
MATHBOX_PART = "SUPPLEMENTARY MATERIAL (USERS' MATHBOXES)"
MATHBOX_PREFIX = "Mathbox for "

# A comment is "$(" ... "$)" delimited by whitespace; comments do not nest.
COMMENT_RE = re.compile(r"(?:(?<=\s)|^)\$\((?=\s)(.*?)(?<=\s)\$\)(?=\s|$)", re.S)


class ParseError(Exception):
    pass


def classify(keyword, typecode, label):
    """Spec FR-04 classification."""
    if keyword == "$a":
        if typecode != PROVABLE:
            return "Syntax"
        if label.startswith("ax-"):
            return "Axiom"
        if label.startswith("df-"):
            return "Definition"
        return "OtherAxiom"
    return "Theorem" if typecode == PROVABLE else "SyntaxTheorem"


def header_of(comment):
    """Return [(level, title)] for each decorated header in a comment."""
    lines = [ln.strip() for ln in comment.splitlines()]
    found, i = [], 0
    while i < len(lines):
        level = next((lv for lv, rx in HEADER_STYLES if rx.match(lines[i])), None)
        if level is None:
            i += 1
            continue
        j = i + 1
        while j < len(lines) and not HEADER_STYLES[level - 1][1].match(lines[j]):
            j += 1
        if j < len(lines):  # properly closed header
            title = " ".join(x for x in lines[i + 1:j] if x)
            found.append((level, title))
            i = j + 1
        else:
            i += 1
    return found


class SectionTracker:
    """Keeps the current part/chapter/section/subsection and mathbox owner."""

    def __init__(self):
        self.sections = []          # list of dicts (id, level, title, parent, path, mathbox)
        self.stack = []             # section ids, index = level - 1
        self.in_mathbox_part = False
        self.mathbox_owner = None

    def enter(self, level, title):
        while len(self.stack) >= level:
            self.stack.pop()
        if level == 1:
            self.in_mathbox_part = title == MATHBOX_PART
            self.mathbox_owner = None
        if level == 2 and self.in_mathbox_part:
            self.mathbox_owner = title[len(MATHBOX_PREFIX):] if title.startswith(MATHBOX_PREFIX) else None
        parent = self.stack[-1] if self.stack else None
        path = (self.sections[parent]["path"] + " > " if parent is not None else "") + title
        sid = len(self.sections)
        self.sections.append({
            "id": sid, "level": level, "title": title, "parent": parent,
            "path": path, "mathbox": self.in_mathbox_part,
        })
        # Pad missing intermediate levels so the stack index equals level - 1.
        while len(self.stack) < level - 1:
            self.stack.append(parent)
        self.stack.append(sid)

    @property
    def current(self):
        return self.stack[-1] if self.stack else None


def decode_compressed(letters):
    """Yield proof step numbers (1-based) and 0 for each 'Z' marker."""
    n = 0
    for ch in letters:
        o = ord(ch)
        if 65 <= o <= 84:            # A..T: last digit
            yield n * 20 + (o - 64)
            n = 0
        elif 85 <= o <= 89:          # U..Y: leading base-5 digits
            n = n * 5 + (o - 84)
        elif ch == "Z":
            if n:
                raise ParseError("Z inside a number")
            yield 0
        else:
            raise ParseError(f"bad proof letter {ch!r}")
    if n:
        raise ParseError("unterminated compressed number")


class Parser:
    def __init__(self):
        self.labels = {}            # label -> ("$a"|"$p"|"$e"|"$f", typecode)
        self.arity = {}             # assertion label -> number of mandatory hypotheses
        self.frames = [[]]          # scope stack: hypothesis labels per ${ $} block
        self.active = {}            # label -> (keyword, typecode, symbols) for in-scope hyps
        self.records = []
        self.sections = SectionTracker()
        self.pending_comment = None
        self.stats = {"statements": 0, "decodeErrors": 0, "unresolvedRefs": 0,
                      "incompleteProofs": 0, "zMarkers": 0, "compressedProofs": 0,
                      "normalProofs": 0, "proofSteps": 0, "emptyDescriptions": 0}
        self.errors = []

    # ---- tokenizer -------------------------------------------------------
    def tokens(self, text):
        pos = 0
        for m in COMMENT_RE.finditer(text):
            yield from text[pos:m.start()].split()
            pos = m.end()
            self.on_comment(m.group(1))
        yield from text[pos:].split()

    def on_comment(self, body):
        stripped = body.strip()
        if stripped.startswith("$t") or stripped.startswith("$j"):
            return
        headers = header_of(body)
        if headers:
            for level, title in headers:
                self.sections.enter(level, title)
            self.pending_comment = None
            return
        self.pending_comment = stripped

    # ---- statements -------------------------------------------------------
    def parse(self, text):
        toks = self.tokens(text)
        for tok in toks:
            if tok == "${":
                self.frames.append([])
                self.pending_comment = None
            elif tok == "$}":
                if len(self.frames) == 1:
                    raise ParseError("unmatched $}")
                for lab in self.frames.pop():
                    del self.active[lab]
                self.pending_comment = None
            elif tok in ("$c", "$v", "$d"):
                self.read_until(toks, "$.")
                self.stats["statements"] += 1
                self.pending_comment = None
            elif tok in ("$[", "$]"):
                raise ParseError("file inclusion $[ $] is not supported")
            elif tok.startswith("$"):
                raise ParseError(f"unexpected keyword {tok}")
            else:
                self.labeled(tok, toks)
        if len(self.frames) != 1:
            raise ParseError("unclosed ${")
        return self.records

    @staticmethod
    def read_until(toks, end):
        out = []
        for t in toks:
            if t == end:
                return out
            out.append(t)
        raise ParseError(f"missing {end}")

    def labeled(self, label, toks):
        kw = next(toks)
        if label in self.labels:
            raise ParseError(f"duplicate label {label}")
        self.stats["statements"] += 1
        comment, self.pending_comment = self.pending_comment, None
        if kw in ("$f", "$e"):
            syms = self.read_until(toks, "$.")
            self.labels[label] = (kw, syms[0])
            self.active[label] = (kw, syms[0], syms[1:])
            self.frames[-1].append(label)
        elif kw == "$a":
            syms = self.read_until(toks, "$.")
            self.assertion(label, "$a", syms, None, comment)
        elif kw == "$p":
            syms = self.read_until(toks, "$=")
            proof = self.read_until(toks, "$.")
            self.assertion(label, "$p", syms, proof, comment)
        else:
            raise ParseError(f"{label}: unexpected keyword {kw}")

    def mandatory_hyps(self, syms):
        """Mandatory hypotheses in database order: all $e plus $f for used variables."""
        used = set(syms)
        for kw, _tc, s in self.active.values():
            if kw == "$e":
                used.update(s)
        # dicts keep insertion order = declaration order
        return [lab for lab, (kw, _tc, s) in self.active.items()
                if kw == "$e" or s[0] in used]

    def assertion(self, label, kw, syms, proof, comment):
        typecode = syms[0]
        mand = self.mandatory_hyps(syms[1:])
        rec = {
            "label": label, "keyword": kw, "typecode": typecode,
            "cls": classify(kw, typecode, label),
            "seq": len(self.records),
            "section": self.sections.current,
            "mathbox": self.sections.in_mathbox_part,
            "mathboxOwner": self.sections.mathbox_owner,
            "comment": comment or "",
            "nHyps": len(mand),
        }
        if not comment:
            self.stats["emptyDescriptions"] += 1
        if proof is not None:
            refs = self.proof_refs(label, proof, mand)
            rec["uses"] = sorted({r for r in refs if self.labels[r][1] == PROVABLE})
            rec["syntaxRefs"] = sum(1 for r in refs if self.labels[r][1] != PROVABLE)
        self.labels[label] = (kw, typecode)
        self.arity[label] = len(mand)
        self.records.append(rec)

    # ---- proofs -------------------------------------------------------------
    def check_ref(self, thm, ref):
        """True if `ref` is an assertion (returns True) or an in-scope hyp (False)."""
        info = self.labels.get(ref)
        if info is None or (info[0] in ("$e", "$f") and ref not in self.active):
            self.stats["unresolvedRefs"] += 1
            self.errors.append(f"{thm}: unresolved reference {ref}")
            return None
        return info[0] in ("$a", "$p")

    def proof_refs(self, thm, proof, mand):
        """Return the set of assertion labels referenced by a proof (validated)."""
        try:
            if proof and proof[0] == "(":
                self.stats["compressedProofs"] += 1
                return self.compressed_refs(thm, proof, mand)
            self.stats["normalProofs"] += 1
            return self.normal_refs(thm, proof)
        except ParseError as exc:
            self.stats["decodeErrors"] += 1
            self.errors.append(f"{thm}: {exc}")
            return set()

    def normal_refs(self, thm, proof):
        refs, depth = set(), 0
        for step in proof:
            if step == "?":
                self.stats["incompleteProofs"] += 1
                depth += 1
                continue
            is_assertion = self.check_ref(thm, step)
            if is_assertion:
                refs.add(step)
                depth -= self.arity[step]
            if depth < 0:
                raise ParseError("stack underflow")
            depth += 1
        self.stats["proofSteps"] += len(proof)
        if depth != 1:
            raise ParseError(f"normal proof leaves {depth} stack entries")
        return refs

    def compressed_refs(self, thm, proof, mand):
        close = proof.index(")")
        plist = proof[1:close]
        letters = "".join(proof[close + 1:])
        refs = set()
        arities = [0] * len(mand)
        for lab in plist:
            if lab in mand:
                raise ParseError(f"mandatory hypothesis {lab} in label list")
            is_assertion = self.check_ref(thm, lab)
            if is_assertion:
                refs.add(lab)
            arities.append(self.arity[lab] if is_assertion else 0)
        if "?" in letters:
            self.stats["incompleteProofs"] += 1
            letters = letters.replace("?", "")
        n_lab, saved, depth, steps = len(arities), 0, 0, 0
        for num in decode_compressed(letters):
            if num == 0:                  # Z: save the top of the stack
                if depth < 1:
                    raise ParseError("Z on empty stack")
                saved += 1
                self.stats["zMarkers"] += 1
                continue
            steps += 1
            if num <= n_lab:
                depth -= arities[num - 1]
            elif num - n_lab > saved:
                raise ParseError(f"reference to unsaved step {num}")
            if depth < 0:
                raise ParseError("stack underflow")
            depth += 1
        self.stats["proofSteps"] += steps
        if depth != 1:
            raise ParseError(f"compressed proof leaves {depth} stack entries")
        return refs


def parse_text(text):
    p = Parser()
    p.parse(text)
    return p


def summarize(p):
    counts = {}
    for r in p.records:
        counts[r["cls"]] = counts.get(r["cls"], 0) + 1
    n_a = sum(1 for r in p.records if r["keyword"] == "$a")
    n_p = len(p.records) - n_a
    typecodes = {}
    for r in p.records:
        typecodes[r["typecode"]] = typecodes.get(r["typecode"], 0) + 1
    uses_edges = sum(len(r.get("uses", ())) for r in p.records if r["cls"] == "Theorem")
    thm = [r for r in p.records if r["cls"] == "Theorem"]
    return {
        "statements": p.stats["statements"],
        "assertions": len(p.records), "dollarA": n_a, "dollarP": n_p,
        "byClass": dict(sorted(counts.items())),
        "byTypecode": dict(sorted(typecodes.items())),
        "usesEdges": uses_edges,
        "syntaxRefsTotal": sum(r.get("syntaxRefs", 0) for r in p.records),
        "sections": len(p.sections.sections),
        "mathboxTheorems": sum(1 for r in thm if r["mathbox"]),
        "mathboxes": len({r["mathboxOwner"] for r in p.records if r["mathboxOwner"]}),
        "emptyDescriptionTheorems": sum(1 for r in thm if not r["comment"]),
        "emptyDescriptionAssertions": p.stats["emptyDescriptions"],
        "decodeErrors": p.stats["decodeErrors"],
        "unresolvedRefs": p.stats["unresolvedRefs"],
        "incompleteProofs": p.stats["incompleteProofs"],
        "compressedProofs": p.stats["compressedProofs"],
        "normalProofs": p.stats["normalProofs"],
        "zMarkers": p.stats["zMarkers"],
        "proofSteps": p.stats["proofSteps"],
    }


def run(setmm_path, out_dir, reference_path=None):
    """Parse set.mm, write build/parsed.jsonl + build/sections.json, return summary."""
    t0 = time.perf_counter()
    text = setmm_path.read_text(encoding="utf-8")
    p = parse_text(text)
    summary = summarize(p)
    summary["parseSeconds"] = round(time.perf_counter() - t0, 1)
    out_dir.mkdir(parents=True, exist_ok=True)
    with open(out_dir / "parsed.jsonl", "w", encoding="utf-8") as f:
        for r in p.records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    (out_dir / "sections.json").write_text(json.dumps(p.sections.sections, indent=0), encoding="utf-8")
    (out_dir / "parse_errors.txt").write_text("\n".join(p.errors) + "\n", encoding="utf-8")
    if reference_path and reference_path.exists():
        ref = json.loads(reference_path.read_text(encoding="utf-8"))
        summary["referenceDiff"] = {
            "dollarA": summary["dollarA"] - ref["dollarA"],
            "dollarP": summary["dollarP"] - ref["dollarP"],
        }
    return summary, p
