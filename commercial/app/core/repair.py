"""Plan non-destructive speech edits. All text positions are EPUB offsets."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from hashlib import sha256
import json
import re
from typing import NamedTuple

from .scripture import references


class Cut(NamedTuple):
    start: int
    end: int
    left: int
    right: int
    lead: int
    tail: int
    count: int


def _boundary(gaps, ends, ms, duration):
    if ms in (0, duration):
        return ms, 0
    i = bisect_left(ends, ms)
    choices = [(end, width) for end, width in gaps[max(0, i-2):i+2]
               if width >= 280 and abs(end - ms) <= 350]
    if not choices:
        return None
    end, width = min(choices, key=lambda gap: abs(gap[0] - ms))
    return end - width // 2, width // 2


def _parenthetical(text, start, ref, words, gaps, ends):
    # A trailing parenthesis can have a shorter pause than a sentence.
    # Require a timed word on both sides and punctuation before refining the cut.
    if not text[start:ref.start].rstrip().endswith("("):
        return None
    before = next((w for w in reversed(words) if w["offset"] < ref.start), None)
    inside = next((w for w in words if ref.start <= w["offset"] < ref.end), None)
    if not before or not inside or before["offset"] < start:
        return None
    if len(re.findall(r"\w+", text[before["offset"]:ref.start])) != 1:
        return None
    for end, width in gaps[bisect_right(ends, before["ms"]):bisect_right(ends, inside["ms"])]:
        if width >= 150 and end - width >= before["ms"] + 100 and inside["ms"] - end < 850:
            return end - width // 2, width // 2
    return None


def plan(text, part, gaps):
    """Prefer isolated citations, otherwise replace one short, bounded sentence."""
    timeline = part.get("timeline") or {}
    cues = timeline.get("sentences") or []
    if not cues or timeline.get("method") not in {"words", "pauses"}:
        return []
    offsets = [c["offset"] for c in cues] + [len(text)]
    duration = round(part["duration"] * 1000)
    times = [c["ms"] for c in cues] + [duration]
    if any(x >= y for seq in (times, offsets) for x, y in zip(seq, seq[1:])):
        return []
    groups = defaultdict(list)
    for ref in references(text):
        i = bisect_right(offsets, ref.start) - 1
        if i >= 0:
            groups[i].append(ref)
    ends = [g[0] for g in gaps]
    cuts = []
    for i, refs in groups.items():
        first, last = refs[0], refs[-1]
        j = bisect_left(offsets, last.end)
        a, b = offsets[i], offsets[j]
        left = _boundary(gaps, ends, times[i], duration)
        right = _boundary(gaps, ends, times[j], duration)
        if not re.search(r"\w", text[last.end:b]):
            b = last.end
            if not re.search(r"\w", text[a:first.start]):
                a = first.start
            elif len(refs) == 1 and timeline["method"] == "words":
                tight = _parenthetical(text, a, first, timeline["words"], gaps, ends)
                if tight:
                    left, a = tight, first.start
        while b > a and text[b-1].isspace():
            b -= 1
        if not left or not right or b - a > 360:
            continue
        lo, lead = left
        hi, tail = right
        active = hi - lo - lead - tail
        if (lo < 0 or hi > duration or not 300 <= active <= 24000 or
                (cuts and (lo < cuts[-1].right or a < cuts[-1].end))):
            continue
        # Reject implausibly short/long alignments and unrelated timed words.
        if not max(300, (b-a)*12) <= active <= max(3500, (b-a)*160):
            continue
        if any((a <= w["offset"] < b and not lo-100 <= w["ms"] < hi+100) or
               (lo+100 < w["ms"] < hi-100 and not a <= w["offset"] < b)
               for w in timeline.get("words", [])):
            continue
        cuts.append(Cut(a, b, lo, hi, lead, tail, len(refs)))
    return cuts


def signature(part, cuts):
    payload = [part["file"], part["voice"], cuts]
    return sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def snippets(text, cuts):
    # Identical readings (e.g. Luc 10:17 twice) need only one provider call.
    return list(dict.fromkeys(text[c.start:c.end] for c in cuts))


def shift(ms, spans, reverse=False):
    """Map old to new milliseconds. Interpolate only inside replaced spans."""
    delta = 0
    for a, b, c, d in spans:
        if reverse:
            a, b, c, d = c, d, a, b
        if ms < a:
            break
        if ms < b:
            return c + round((ms - a) * (d - c) / (b - a))
        delta = d - b
    return ms + delta


def retime(timeline, spans, cuts):
    # Recognition of the old, mispronounced numbers is no longer valid.
    # Keep word anchors for the surrounding narration and all sentence offsets.
    return {**timeline, **{
        kind: [dict(cue, ms=shift(cue["ms"], spans)) for cue in timeline.get(kind, [])
               if kind != "words" or not any(c.start <= cue["offset"] < c.end for c in cuts)]
        for kind in ("sentences", "words")
    }}


def update_positions(book, index, spans, reverse=False):
    def adjust(point):
        if point["chapter"] != index:
            return point
        return dict(point, position=shift(round(point["position"] * 1000), spans, reverse)/1000)
    book.state = dict(adjust(book.state), bookmarks=[adjust(p) for p in book.state["bookmarks"]])


def swap(book, index):
    parts = list(book.chapters)
    current = dict(parts[index])
    info = current.pop("repair")
    update_positions(book, index, info["spans"], reverse=info["corrected"])
    parts[index] = dict(info["other"], repair=dict(
        info, corrected=not info["corrected"], other=current))
    book.chapters = parts
