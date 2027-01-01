"""The text of the dashboard's "share as image" picture: an alert's full text with the parts meant
for machines taken out (product headers, VTEC and zone codes, lat/lon lists, $$ and && markers) and
the hard 69-column line breaks joined back into paragraphs.

It comes back as blocks: {"text": ..., "pre": False} for a paragraph (or one bulleted line), and
{"text": ..., "pre": True} for a table or list whose columns matter, which the picture draws in a
fixed-width font with its line breaks kept. A section heading also carries "head": True.
"""

from __future__ import annotations

import re

from .models import Alert

# Whole lines that are only for machines.
_DROP = [
    re.compile(r"^0{3}$"),                                   # "000" product start
    re.compile(r"^[A-Z]{4}\d{2} [A-Z]{4} \d{6}( [A-Z]{3})?$"),  # WMO header: FXUS63 KOAX 231200
    re.compile(r"^[A-Z0-9]{4,6}$"),                           # AWIPS id: AFDOAX (only before the text starts)
    re.compile(r"^[A-Z]{2}[CZ]\d{3}[->].*-$"),               # UGC line: NEZ031-033-231800-
    re.compile(r"^[A-Z]{2}[CZ]\d{3}.*\d{6}-$"),
    re.compile(r"^/[OTEX]\.[A-Z]{3}\.[A-Z]{4}\..*/$"),        # P-VTEC
    re.compile(r"^/[0-9A-Z]{5}\.[0-9N]\..*/$"),               # H-VTEC
    re.compile(r"^(\$\$|&&)\s*$"),
    re.compile(r"^ATTN\.\.\."),                               # SPC: ATTN...WFO...OAX...
    re.compile(r"^(LAT\.\.\.LON|TIME\.\.\.MOT\.\.\.LOC)\b"),
    re.compile(r"^\d{4,8}( +\d{4,8})+$"),                     # lat/lon continuation rows
]
# Rules that only apply in a product's first few lines (an AWIPS id looks like any short word).
_HEADER_ONLY = {2}
# "* WHAT...Snow expected." / "HAZARD...60 mph wind gusts." -> "What: Snow expected."
_LABEL = re.compile(r"^\*?\s*([A-Z][A-Z/ ]{1,40}[A-Z])\.\.\.\s*(?=\S)")
# A paragraph that's only "PRECAUTIONARY/PREPAREDNESS ACTIONS..."
_HEADING = re.compile(r"^\*?\s*([A-Z][A-Z/ ]{1,60}[A-Z])\.\.\.$")
# "...WINTER WEATHER ADVISORY IN EFFECT UNTIL 11 PM..." -> without the dots; a dotted headline
# followed by more text ends with a period instead.
_DOTTED = re.compile(r"^\.\.\.(.+?)\.\.\.\s*(.*)$", re.S)
# Lines that start a new line of their own even inside a paragraph: bullets, a product's
# "National Weather Service Omaha NE" / "512 AM CST Mon Nov 23 2026" header lines, "Issued at ...".
_STARTS = re.compile(r"^(\*|-|•|\d+\.)\s|^(National Weather Service|NWS |Issued at )"
                     r"|^\d{3,4} (AM|PM) [A-Z]{3,4} [A-Z][a-z]{2} [A-Z][a-z]{2} \d{1,2} \d{4}$|^\.[A-Z]", re.I)
# Two or more runs of 3+ spaces: columns that would break if reflowed.
_TABLE = re.compile(r"\S {3,}\S.* {3,}\S|^\s{2,}\S")


def _label(word: str) -> str:
    return word.strip().capitalize()


def _drop(line: str, i: int) -> bool:
    s = line.strip()
    for n, rx in enumerate(_DROP):
        if rx.search(s):
            return n not in _HEADER_ONLY or i < 6
    return False


def _paragraphs(text: str) -> list[list[str]]:
    lines = [ln.rstrip() for ln in text.replace("\r", "").split("\n")]
    kept = [ln for i, ln in enumerate(lines) if not _drop(ln, i)]
    out, cur = [], []
    for ln in kept + [""]:
        if ln.strip():
            cur.append(ln)
        elif cur:
            out.append(cur)
            cur = []
    return out


def _clean(text: str) -> tuple[str, bool]:
    """(cleaned text, whether it's a heading)."""
    if re.match(r"^\.[A-Z]", text):  # AFD sections: ".KEY MESSAGES...", ".SHORT TERM /Through Tuesday/..."
        text = text[1:]
    if m := _HEADING.match(text):
        return _label(m.group(1)), True
    if m := re.match(r"^([A-Z][A-Z ]{2,40}[A-Z]) (/[^/]+/)\.\.\.\s*$", text):
        return f"{_label(m.group(1))} ({m.group(2).strip('/')})", True
    if m := _DOTTED.match(text):
        text = m.group(1).strip() + (". " + m.group(2) if m.group(2) else "")
    text = _LABEL.sub(lambda m: _label(m.group(1)) + ": ", text)
    return re.sub(r"\.\.\.(?=\S)", "... ", text).strip(), False


def _blocks(lines: list[str]) -> list[dict]:
    if any(_TABLE.search(ln) for ln in lines):
        return [{"text": "\n".join(lines), "pre": True}]
    # Bulleted lines ("* WHAT...", "- 2 to 4 inches") each start a block of their own; the rest are
    # the hard line breaks of a 69-column product, joined back up.
    rows: list[str] = []
    for ln in lines:
        s = ln.strip()
        if rows and not _STARTS.match(s) and not _LABEL.match(s):
            rows[-1] += " " + s
        else:
            rows.append(s)
    out = []
    for r in rows:
        text, head = _clean(r)
        if text:
            out.append({"text": text, "pre": False, **({"head": True} if head else {})})
    return out


def share_blocks(a: Alert) -> list[dict]:
    """The alert's text, cleaned up for people, as blocks (see the module docstring)."""
    out: list[dict] = []
    for part in (a.nws_headline, a.description, a.instruction):
        for para in _paragraphs(part or ""):
            for b in _blocks(para):
                if b not in out:
                    out.append(b)
    if not out and a.headline:
        out = [{"text": a.headline, "pre": False}]
    return out
