"""Audit the axiom claims written in set.mm's own comments against the graph.

set.mm descriptions say things like "Avoid ~ ax-13 .", "Usage of this theorem is
discouraged because it depends on ~ ax-13 .", "Version of ~ nfabd with a disjoint
variable condition, which does not require ~ ax-13 ." or "This theorem does not
depend on the Axiom of Choice."  The store keeps every theorem's cleaned
description (t.text: math strings removed, "~ label" -> "label", dated admin
parentheticals removed; clean.py) and its exact ax-* closure (t.axioms), so each
claim can be checked from the committed store alone, without set.mm.

The extractor is rule based and deliberately conservative:
  * an axiom list is a run of ax-* / df-* labels or "Axiom of Choice"/"AC",
    joined by commas, "and", "or", "nor";
  * its polarity comes from the nearest cue before it in the same clause
    ("requires", "depends on", "uses", "using", "use of" -> requires; "avoid",
    "without", "remove", "free of", "but not", "nor", or a negated cue such as
    "does not require" -> does not require), or from a following "is/are not
    used"; only filler words ("the", "use of", "dependency on", "axiom",
    "full", ...) may stand between the cue and the list;
  * sentences with hedged or hypothetical wording before the list ("can",
    "could", "would", "if", "seems", "TODO", "is not known", ...) are counted
    as HYPOTHETICAL and not audited; "direct use of" is not a closure claim
    and is skipped;
  * the subject is this theorem unless the claim follows "See X", the sentence
    is "For ..., see X" or starts "Use X", or the claim is a relative clause of
    a named theorem ("X (that avoids ...)", "X, which uses ...").  When the
    sentence names another theorem (or "the version ...", "a proof ...") and
    nothing marks the claim as being about this theorem ("this theorem", "the
    proof", "Version of X", "Alternate proof of X", "X without ...", or a
    revision note such as "Avoid ...", "Remove dependency on ..."), the claim
    is AMBIGUOUS and not audited.
Only ax-* labels and the choice group (closure.CHOICE_AXIOMS, the axioms behind
t.usesChoice) are audited; df-* labels in a list are skipped (the store keeps
t.defCount, not the df-* labels).
"""
import re

from .closure import CHOICE_AXIOMS

CHOICE = "choice"

_AX = r"ax-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*"
_DF = r"df-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*"
_CHOICE = (r"(?:[Tt]he\s+)?[Aa]xiom\s+of\s+[Cc]hoice(?:\s*\(\s*AC\s*\))?(?:\s*\(?\s*ax-ac2?\b\s*\)?)?"
           r"|\bAC\b")
_ITEM = rf"(?:{_AX}|{_DF}|{_CHOICE})"
_JOIN = r"(?:\s*,\s*(?:and\s+|or\s+|nor\s+)?|\s+(?:and|or|nor)\s+|\s+(?=ax-))"
LIST_RE = re.compile(rf"{_ITEM}(?:{_JOIN}{_ITEM})*")
ITEM_RE = re.compile(rf"(?P<ax>{_AX})|(?P<df>{_DF})|(?P<ch>{_CHOICE})")

# Positive cues (the subject uses the axiom), unless negated.
_POS = re.compile(r"\b(?:depend(?:s|ing|ent|ence|ency|encies)?\s+(?:up)?on"
                  r"|requir(?:e|es|ed|ing)|needs?|uses|using|use\s+of|invok(?:e|es|ed|ing))\b", re.I)
# Negative cues on their own.
_NEG = re.compile(r"\b(?:avoid(?:s|ing|ed)?|without|remov(?:e|es|ed|ing|al)|free\s+of"
                  r"|nor|neither|not|no)\b|n't\b", re.I)
# A negation shortly before a positive cue flips it ("does not require", "not using").
_NEGATOR = re.compile(r"(?:\b(?:not|no|nor|neither|without|never|avoid(?:s|ing|ed)?|remov(?:e|es|ed|ing|al))"
                      r"|n't)\s+(?:\w+\s+){0,2}$", re.I)
# Only these may stand between a cue and the list (plus "(", "{" and capitalized
# names such as "Power Set (").
_FILLER = frozenset("""the any use usage of on upon dependency dependencies dependence axiom axioms
scheme schemes auxiliary full also both either even its using requiring assuming invoking""".split())
# "avoid direct use of ax-12" is about direct references, not the closure.
_SCOPED = re.compile(r"\b(?:direct(?:ly)?|explicit(?:ly)?|immediate(?:ly)?|redundant|unnecessary)\b", re.I)
# Hedged / hypothetical wording anywhere before the list: not a statement about the proof.
_HEDGE = re.compile(r"\b(?:can|cannot|could|would|might|may|seems?|seemingly|appears?|possible|possibly|"
                    r"if|whether|believed|known|unknown|TODO|should|open\s+problem|anticipation|instead|"
                    r"derivable|provable|hope|expected|future|ought)\b|can't|\b[Dd]o\s+not\s+use\b")
_POST_NEG = re.compile(r"^\s+(?:is|are)\s+not\s+(?:used|needed|required)\b", re.I)
_PRONOUN = re.compile(r"\b(?:does\s+not|doesn't|do\s+not|don't|not)\s+(?:require|need|use|depend\s+on)"
                      r"\s+(?:it|them)\b|\bwithout\s+(?:it|them)\b", re.I)
_CLAUSE_BREAK = re.compile(r"[;:]")
MAX_GAP_WORDS = 4

_SEE = re.compile(r"\b[Ss]ee(?:\s+also)?\s+(?:the\s+\w+\s+)?(\S+)")
_USE_START = re.compile(r"^(?:Preferably,\s+)?[Uu]se\s+(?:the\s+(?:\w+\s+)?version\s+|its\s+\w+\s+version\s+)?(\S+)")
_RELATIVE = re.compile(r"(\S+?)\s*(?:,\s*(?:which|that)\s+|\(\s*(?:(?:which|that)\s+)?|\s+(?:which|that)\s+)"
                       r"(?:(?:also|only|still|does|do|is|are|clearly|not|doesn't)\s+){0,3}$")
_SELF_PHRASE = re.compile(r"\b(?:[Tt]his\s+(?:\w+\s+)?(?:theorem|version|variation|variant|specialization|"
                          r"form|proof|lemma|inference|deduction|generalization|derivation|rederivation)"
                          r"|[Tt]he\s+(?:present\s+)?proof|[Oo]ur\s+proof)\b|\b[Ww]e\b")
_SELF_OF = re.compile(r"^(?:An?\s+|The\s+)?(?:[\w-]+\s+){0,3}(?:version|proof|form|analog(?:ue)?|"
                      r"instance|variant|generalization|special\s+case|deduction|inference|"
                      r"consequence|corollary|lemma|direction|half|case|derivation|rederivation)\s+of\s+(\S+)", re.I)
_SELF_LBL_START = re.compile(r"^(\S+)\s+(?:(?:is\s+)?(?:proven|proved)\s+)?(?:without|avoiding|not\s+requiring)\b")
_UNLIKE = re.compile(r"^(?:Unlike|Contrary\s+to|In\s+contrast\s+to)\s+\S+,\s")
# Revision notes ("Avoid ax-13.", "Remove dependency on ax-6.") describe this proof.
_REVISION = re.compile(r"^(?:Avoid|Remove|Shorten|Add|Put|Reduce|Require|Proven|Proved|Shorter|Uses)\b")
# "the version without DV", "a shorter proof": an unnamed other theorem.
_OTHER_VERSION = re.compile(r"\b(?:[Tt]he|[Aa]n?|[Aa]nother|[Oo]ther|[Oo]ne)\s+(?:\w+\s+){0,2}"
                            r"(?:version|proof|derivation|system)s?\b")
# Purely alphabetic theorem labels that also occur as ordinary English words in
# descriptions; they do not count as "another theorem named in the sentence".
ENGLISH_LABELS = frozenset("""empty line lines prime divides cases friendship birthday conventions
off find perfect cubic mathbox xor""".split())
# Documentation pseudo-theorems (their comments describe conventions, not themselves).
DOC_THEOREM = re.compile(r"^conventions")

_SENT = re.compile(r"(?<=[.;!?])\s+(?=[A-Z(])")


def sentences(text):
    return [s for s in _SENT.split(text or "") if s.strip()]


def _strip(tok):
    return tok.strip(",.;:()[]{}'\"")


def _items(list_text):
    """(audited items, skipped df-* items) of an axiom list."""
    axs, dfs = [], []
    for m in ITEM_RE.finditer(list_text):
        if m.group("ax"):
            axs.append(m.group("ax"))
        elif m.group("df"):
            dfs.append(m.group("df"))
        elif CHOICE not in axs:
            axs.append(CHOICE)
    return axs, dfs


def _gap_ok(gap):
    words = gap.split()
    if len(words) > MAX_GAP_WORDS:
        return False
    for w in words:
        if w in ("(", "{") or w.lower() in _FILLER:
            continue
        if re.fullmatch(r"[A-Z][a-z]+", w):
            continue
        return False
    return True


def polarity(window):
    """Polarity from the clause text before a list: ('requires'|'not-requires'|None, cue offset)."""
    m_pos = m_neg = None
    for m in _POS.finditer(window):
        m_pos = m
    for m in _NEG.finditer(window):
        m_neg = m
    last = max((m for m in (m_pos, m_neg) if m), key=lambda m: m.end(), default=None)
    if last is None or not _gap_ok(window[last.end():]):
        return None, None
    before = window[:last.start()]
    if _SCOPED.search(" ".join(before.split()[-3:]) + " " + window[last.start():]):
        return None, None
    if last is m_neg or _NEGATOR.search(before):
        return "not-requires", last.start()
    return "requires", last.start()


def _is_label(tok, labels):
    return tok in labels and tok not in ENGLISH_LABELS


def _open_see(sentence, pos):
    """'See X' matches before pos that are not inside a parenthetical closed before pos."""
    out = []
    for m in _SEE.finditer(sentence, 0, pos):
        between = sentence[m.end():pos]
        if between.count(")") > between.count("("):
            continue
        out.append(m)
    return out


def resolve_subject(sentence, pos, self_label, labels, list_span=None):
    """Subject of a claim whose cue starts at `pos`.  Returns (label|None, rule)."""
    see = _open_see(sentence, pos)
    if see:
        return _strip(see[-1].group(1)), "see X"
    if re.match(r"^For\b", sentence):
        after = [m for m in _SEE.finditer(sentence) if m.start() > pos]
        if after:
            return _strip(after[0].group(1)), "for ..., see X"
    m = _USE_START.match(sentence)
    if m and _is_label(_strip(m.group(1)), labels):
        return _strip(m.group(1)), "use X"
    head = sentence[:pos]
    m = _RELATIVE.search(head)
    self_of = _SELF_OF.match(sentence)
    if (m and not m.group(1).endswith(")") and _is_label(_strip(m.group(1)), labels)
            and _strip(m.group(1)) != self_label):
        x = _strip(m.group(1))
        if not (self_of and _strip(self_of.group(1)) == x):
            return x, "X, which/that ..."
    if _SELF_PHRASE.search(head) or _UNLIKE.match(sentence):
        return self_label, "self: 'this theorem'/'the proof'"
    if self_of:
        return self_label, "self: 'Version/Proof of X'"
    if _SELF_LBL_START.match(sentence):
        return self_label, "self: 'X without ...'"
    if _REVISION.match(sentence):
        return self_label, "self: revision note"
    if _OTHER_VERSION.search(head):
        return None, "ambiguous: unnamed other version/proof"
    span = list_span or (pos, pos)
    rest = sentence[:span[0]] + " " + sentence[span[1]:]
    foreign = [t for t in (_strip(w) for w in rest.split())
               if t != self_label and _is_label(t, labels)]
    if foreign:
        return None, "ambiguous: names " + " ".join(dict.fromkeys(foreign))
    return self_label, "self: no other theorem named"


def extract(label, text, labels):
    """All claims in one theorem's description.

    Returns a list of dicts: theorem, sentence, subject (or None), subjectRule,
    polarity ('requires' | 'not-requires'), axioms (ax-* labels and/or 'choice'),
    skipped (df-* labels), status ('ok' | 'ambiguous' | 'hypothetical' | 'df-only' |
    'doc')."""
    out = []
    for sent in sentences(text):
        prev_end, last_axs, last_end = 0, None, 0
        for m in LIST_RE.finditer(sent):
            axs, dfs = _items(m.group(0))
            start = prev_end
            for b in _CLAUSE_BREAK.finditer(sent, prev_end, m.start()):
                start = b.end()
            window = sent[start:m.start()]
            if _POST_NEG.match(sent[m.end():]):
                pol, cue_at = "not-requires", m.start()
            else:
                pol, rel = polarity(window)
                cue_at = None if rel is None else start + rel
            prev_end = m.end()
            if pol is None or re.search(r"--\s*$", window) or re.match(r"^\s*--", sent[m.end():]):
                continue
            if axs:
                last_axs, last_end = axs, m.end()
            subj, rule = resolve_subject(sent, cue_at, label, labels, m.span())
            hedged = bool(_HEDGE.search(sent[:m.start()]))
            out.append(_claim(label, sent, subj, rule, pol, axs, dfs, hedged))
        # "... depends on ax-13, see X for a weaker version that does not require it."
        if last_axs:
            for p in _PRONOUN.finditer(sent, last_end):
                subj, rule = resolve_subject(sent, p.start(), label, labels)
                if subj == label:
                    continue          # "it" with no new subject: nothing new to check
                hedged = bool(_HEDGE.search(sent[:p.start()]))
                out.append(_claim(label, sent, subj, rule + " (pronoun)", "not-requires",
                                  last_axs, [], hedged))
    return out


def _claim(label, sent, subj, rule, pol, axs, dfs, hedged):
    if not axs:
        status = "df-only"
    elif DOC_THEOREM.match(label):
        status = "doc"
    elif hedged:
        status = "hypothetical"
    elif subj is None:
        status = "ambiguous"
    else:
        status = "ok"
    return {"theorem": label, "sentence": sent, "subject": subj, "subjectRule": rule,
            "polarity": pol, "axioms": axs, "skipped": dfs, "status": status}


def check(claim, stored_axioms, axiom_labels):
    """Verdicts per audited axiom of one claim against the subject's stored closure.

    stored_axioms: the subject's t.axioms, or None if the subject is not a theorem
    in the store.  Returns a list of (axiom, verdict, fact), verdict 'consistent' |
    'inconsistent' | 'excluded'."""
    res = []
    for ax in claim["axioms"]:
        if stored_axioms is None:
            res.append((ax, "excluded", f"subject {claim['subject']} is not a theorem in the store"))
            continue
        have = set(stored_axioms)
        if ax == CHOICE:
            used = [x for x in CHOICE_AXIOMS if x in have]
            uses = bool(used)
            fact = f"uses {', '.join(used)}" if uses else f"uses none of {', '.join(CHOICE_AXIOMS)}"
        else:
            if ax not in axiom_labels:
                res.append((ax, "excluded", f"{ax} is not an axiom in the store"))
                continue
            uses = ax in have
            fact = f"{'uses' if uses else 'does not use'} {ax}"
        ok = uses if claim["polarity"] == "requires" else not uses
        res.append((ax, "consistent" if ok else "inconsistent", fact))
    return res


# ---- audit against the store ----------------------------------------------------------
THEOREMS_CYPHER = "MATCH (t:Theorem) RETURN t.label AS label, t.text AS text, t.axioms AS axioms"
AXIOMS_CYPHER = "MATCH (a:Axiom) RETURN a.label AS label"


def audit(conn, live_sample=25, log=None):
    """Extract every claim from the stored descriptions and check it.

    Every audited claim is checked against the stored closure (t.axioms).  The
    subjects of every inconsistent claim, plus a deterministic sample of
    `live_sample` other subjects, are re-checked live in the graph
    (query.CLOSURE_CYPHER, a quantified path pattern); for every contradicted
    "does not require" claim the shortest USES chain that brings the axiom in is
    computed with query.WHY_CYPHER (SHORTEST 1), together with the assertions that
    lie on every USES path to it (query.on_every_path).  Read-only."""
    import time
    from . import query
    t0 = time.perf_counter()
    rows = conn.execute(THEOREMS_CYPHER).fetchall()
    stored = {r["label"]: list(r["axioms"] or []) for r in rows}
    axiom_labels = {r["label"] for r in conn.execute(AXIOMS_CYPHER).fetchall()}
    labels = set(stored)
    t1 = time.perf_counter()
    claims, mention_sentences = [], 0
    for r in sorted(rows, key=lambda r: r["label"]):
        for s in sentences(r["text"]):
            if ITEM_RE.search(s):
                mention_sentences += 1
        for c in extract(r["label"], r["text"], labels):
            c["results"] = []
            if c["status"] == "ok":
                c["results"] = [{"axiom": a, "verdict": v, "fact": f}
                                for a, v, f in check(c, stored.get(c["subject"]), axiom_labels)]
            claims.append(c)
    t2 = time.perf_counter()
    counts = {"theorems": len(rows), "sentencesMentioningAxioms": mention_sentences,
              "claimSentences": len({(c["theorem"], c["sentence"]) for c in claims}),
              "claims": 0, "consistent": 0, "inconsistent": 0, "excluded": 0,
              "ambiguous": 0, "hypothetical": 0, "doc": 0, "dfOnlyLists": 0}
    for c in claims:
        if c["status"] == "df-only":
            counts["dfOnlyLists"] += 1
            continue
        counts["claims"] += len(c["axioms"])
        if c["status"] == "ok":
            for res in c["results"]:
                counts[res["verdict"]] += 1
        else:
            counts[c["status"]] += len(c["axioms"])
    counts["audited"] = counts["consistent"] + counts["inconsistent"]

    inconsistent = []
    for c in claims:
        for res in c["results"]:
            if res["verdict"] == "inconsistent":
                inconsistent.append({"theorem": c["theorem"], "subject": c["subject"],
                                     "subjectRule": c["subjectRule"], "polarity": c["polarity"],
                                     "axiom": res["axiom"], "fact": res["fact"],
                                     "sentence": c["sentence"]})
    # live re-check: every inconsistent subject + a deterministic sample of the others
    subjects = sorted({c["subject"] for c in claims if c["status"] == "ok" and c["subject"] in stored})
    bad = sorted({x["subject"] for x in inconsistent})
    rest = [s for s in subjects if s not in bad]
    step = max(1, len(rest) // live_sample) if live_sample else 0
    sample = rest[::step][:live_sample] if step else []
    live = {"subjects": 0, "agree": 0, "disagree": [], "seconds": 0.0}
    t3 = time.perf_counter()
    for s in bad + sample:
        ax, _secs = query.closure_in_graph(conn, s)
        live["subjects"] += 1
        if sorted(ax) == sorted(stored[s]):
            live["agree"] += 1
        else:
            live["disagree"].append(s)
    live["seconds"] = round(time.perf_counter() - t3, 2)
    live["sampledConsistentSubjects"] = len(sample)
    live["inconsistentSubjects"] = len(bad)
    # shortest USES chain for each contradicted "does not require" claim
    for x in inconsistent:
        x["chain"] = x["onEveryPath"] = None
        if x["polarity"] != "not-requires":
            continue
        targets = ([a for a in CHOICE_AXIOMS if a in stored[x["subject"]]]
                   if x["axiom"] == CHOICE else [x["axiom"]])
        best = None
        for a in targets:
            ch, _secs = query.why(conn, x["subject"], a)
            if ch and (best is None or len(ch) < len(best)):
                best = ch
        x["chain"] = best
        x["onEveryPath"] = query.on_every_path(conn, x["subject"], best[-1]) if best else None
    t4 = time.perf_counter()
    return {"counts": counts, "liveCheck": live, "inconsistent": inconsistent, "claims": claims,
            "seconds": {"read": round(t1 - t0, 1), "extract": round(t2 - t1, 1),
                        "live": live["seconds"], "chains": round(t4 - t3 - live["seconds"], 2),
                        "total": round(t4 - t0, 1)}}
