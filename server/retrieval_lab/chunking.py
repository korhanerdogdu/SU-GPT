from __future__ import annotations

"""
Chunking for PROSE sources (syllabi, uploaded documents). Structured JSONL rows never come here.

Two families, so the ablation compares like with like:

* `fixed_window(text, size, overlap)`: the classic character window, snapped back to the last
  whitespace so words are never cut. Sizes and overlaps are characters.
* `structure_aware(sections, ...)`: section-bounded packing. A chunk never spans two sections;
  inside a section, sentences (and numbered/lettered list items) are packed greedily up to
  `max_chars`, with `overlap_sentences` carried into the next chunk; every chunk is prefixed with
  the document prelude (e.g. course, term, section) and the section heading, so a fragment is
  self-describing to both BM25F and the bi-encoder ("contextual chunk headers"). Boilerplate
  headings (UI chrome such as "Public View") can be dropped, and sections shorter than
  `min_section_chars` are merged into the following section instead of becoming a fragment.

Both are pure functions of their inputs; ids are content hashes, so re-chunking is idempotent.
"""

import hashlib
import re
from dataclasses import dataclass
from typing import Iterable, Sequence

_WS = re.compile(r"\s+")
# Sentence ends, plus list-item boundaries ("1. ", "(a) ", "a) ") that syllabus outcome lists use.
_SENT_SPLIT = re.compile(
    r"(?<=[.!?;])\s+(?=[\"'(\[]?[A-ZÇĞİÖŞÜ0-9])"
    r"|\s+(?=\(?[a-h]\)\s)"
    r"|\s+(?=\d{1,2}[.)]\s)"
    r"|\n+"
)


def normalize_space(text: str) -> str:
    return _WS.sub(" ", text or "").strip()


def split_sentences(text: str) -> list[str]:
    parts = [normalize_space(p) for p in _SENT_SPLIT.split(text or "")]
    return [p for p in parts if p]


def fixed_window(text: str, size: int, overlap: int = 0) -> list[str]:
    text = normalize_space(text)
    if not text:
        return []
    if len(text) <= size:
        return [text]
    out: list[str] = []
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            cut = text.rfind(" ", start + size // 2, end)
            if cut > start:
                end = cut
        piece = text[start:end].strip()
        if piece:
            out.append(piece)
        if end >= len(text):
            break
        nxt = end - overlap if overlap else end
        if overlap:
            sp = text.find(" ", nxt)
            nxt = sp + 1 if 0 <= sp < end else nxt
        start = max(start + 1, nxt)
    return out


def pack_sentences(sentences: Sequence[str], max_chars: int, overlap_sentences: int = 0) -> list[str]:
    """Greedy sentence packing. A sentence longer than `max_chars` is window-split on its own."""
    out: list[str] = []
    cur: list[str] = []

    def flush() -> None:
        if cur:
            out.append(" ".join(cur))

    for s in sentences:
        if len(s) > max_chars:
            flush()
            cur = []
            out.extend(fixed_window(s, max_chars, overlap=0))
            continue
        if cur and len(" ".join(cur)) + 1 + len(s) > max_chars:
            flush()
            cur = cur[-overlap_sentences:] if overlap_sentences else []
            # The carried sentence(s) must leave room for the new one.
            while cur and len(" ".join(cur)) + 1 + len(s) > max_chars:
                cur = cur[1:]
        cur.append(s)
    flush()
    return out


@dataclass(frozen=True)
class ChunkSpec:
    text: str
    heading: str
    index: int


def structure_aware(
    sections: Iterable[tuple[str, str]],
    *,
    prelude: str = "",
    max_chars: int = 800,
    overlap_sentences: int = 1,
    min_section_chars: int = 40,
    drop_headings: Iterable[str] = (),
    heading_in_text: bool = True,
) -> list[ChunkSpec]:
    """Section-bounded, sentence-snapped chunks with prelude + heading prepended."""
    drop = {normalize_space(h).casefold() for h in drop_headings}
    merged: list[tuple[str, str]] = []
    carry_heading, carry_body = "", ""
    for heading, body in sections:
        heading, body = normalize_space(heading), (body or "").strip()
        if heading.casefold() in drop or not normalize_space(body):
            continue
        if carry_body:
            heading = f"{carry_heading} / {heading}" if carry_heading else heading
            body = f"{carry_body}\n{body}"
            carry_heading, carry_body = "", ""
        if len(normalize_space(body)) < min_section_chars:
            carry_heading, carry_body = heading, body
            continue
        merged.append((heading, body))
    if carry_body:
        if merged:
            h, b = merged[-1]
            merged[-1] = (f"{h} / {carry_heading}", f"{b}\n{carry_body}")
        else:
            merged.append((carry_heading, carry_body))

    out: list[ChunkSpec] = []
    for heading, body in merged:
        head = f"{prelude.strip()} " if prelude else ""
        head += f"[{heading}] " if heading_in_text and heading else ""
        budget = max(120, max_chars - len(head))
        for piece in pack_sentences(split_sentences(body), budget, overlap_sentences):
            out.append(ChunkSpec(text=(head + piece).strip(), heading=heading, index=len(out)))
    return out


def chunk_id(namespace: str, index: int, text: str) -> str:
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]
    return f"{namespace}:{index}:{digest}"
