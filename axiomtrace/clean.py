"""FR-30 / spec 7.5: turn a Metamath description comment into plain search text.

Metamath comment markup handled here:
  ` ... `            math symbol strings (backtick-delimited)  -> removed
  ``                 literal backtick inside math               -> removed with the math
  ~ label            cross-reference                            -> label kept
  ~ http://...       link                                       -> removed
  ~~                 literal tilde                              -> "~"
  [Author] p. 12     bibliography reference                     -> "Author"
  [[                 literal "["                                -> "["
  _word_             italics                                    -> word
  <HTML>, <i>, &eacute;  HTML markup and entities               -> text only
  (Contributed by X, 1-Jan-2000.), (Revised by ...), (Proof shortened by ...),
  (Proof modification is discouraged.), (New usage is discouraged.)  -> removed
The result is whitespace-collapsed. `clean_comment` also returns how many math
strings were removed (spec 7.5: keep a count).
"""
import html
import re

_BACKTICK2 = "\x00"
_TILDE2 = "\x01"

_DATE = r"\d{1,2}-[A-Z][a-z]{2}-\d{4}"
_ADMIN_WORDS = (r"Contributed|Revised|Resised|Proof|Proposed|Suggested|Moved|Added|Originally|"
                r"Changed label|New usage|Modified|Shortened|Recovered|Generalized")
# a parenthetical (one nesting level allowed) that starts with an admin word ...
_ADMIN = re.compile(r"\(\s*(?:" + _ADMIN_WORDS + r")\b(?:[^()]|\([^()]*\))*\)")
_URL = re.compile(r"~?\s*https?://\S+")
_XREF = re.compile(r"~\s+(\S+)")
_BIB = re.compile(r"\[([A-Za-z][^\[\]\s]*)\](?:\s*,?\s*pp?\.\s*\d+(?:\s*[-–]\s*\d+)?)?")
_ITALIC = re.compile(r"(?<![\w])_([^_\s](?:[^_]*?[^_\s])?)_(?![\w])")
_TAG = re.compile(r"</?[A-Za-z][^>]*>")
_WS = re.compile(r"\s+")


def _is_admin(paren):
    """Only drop admin parentheticals that carry a date or 'discouraged'."""
    return bool(re.search(_DATE, paren) or "discouraged" in paren)


def strip_math(text):
    """Remove backtick-delimited math strings. Returns (text, count)."""
    text = text.replace("``", _BACKTICK2)
    parts = text.split("`")
    kept = parts[0::2]
    count = len(parts[1::2])
    out = " ".join(kept).replace(_BACKTICK2, "`")
    return out, count


def clean_comment(comment):
    """Return (clean_text, math_strings_removed)."""
    if not comment:
        return "", 0
    text = comment
    # HTML first (math strings never contain HTML tags in set.mm, but HTML may
    # surround math strings, e.g. ` C ` <HTML><sup>op</sup></HTML>)
    text = _TAG.sub(" ", text)
    text, nmath = strip_math(text)
    text = html.unescape(text)
    text = text.replace("~~", _TILDE2)
    text = _ADMIN.sub(lambda m: " " if _is_admin(m.group(0)) else m.group(0), text)
    text = _URL.sub(" ", text)
    text = _XREF.sub(r"\1", text)
    text = text.replace("[[", "[")
    text = _BIB.sub(r"\1", text)
    text = _ITALIC.sub(r"\1", text)
    text = text.replace(_TILDE2, "~")
    text = _WS.sub(" ", text).strip()
    # punctuation left dangling by removed math, e.g. "if  is true" or " ,"
    text = re.sub(r"\s+([,.;:)])", r"\1", text)
    text = re.sub(r"\(\s*\)", "", text)
    text = _WS.sub(" ", text).strip()
    return text, nmath


def clean(comment):
    return clean_comment(comment)[0]
