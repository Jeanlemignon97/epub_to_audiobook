"""Chapter-local positions in Unicode code points and media milliseconds."""
import re
import unicodedata
from bisect import bisect_left, bisect_right
from difflib import SequenceMatcher
from itertools import accumulate

from .scripture import french, references

_BREAK = re.compile(r"""[.!?…]+(?:[ \t]*[»”’"')\]]+[.!?…]*)?(?=\s|$)|[。！？]+""")
_ABBR = re.compile(r"(?:\b(?:M|Mme|Mlle|Pr|Dr|St|Ste|Mr|Mrs|Ms|Prof|p|pp|ex|cf|vol|chap)|\b[A-Z])\.$")
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)


def starts(text):
    """Keep title lines, numbered lists and punctuation with their own text."""
    for line in re.finditer(r"[^\s\n][^\n]*", text):
        s = line.group()
        yield line.start()
        pos = 0
        for match in _BREAK.finditer(s):
            end = match.end()
            if end == len(s):
                break
            if (match.group() == "." and
                    (_ABBR.search(s, max(pos, end - 8), end) or
                     (end - pos <= 5 and s[pos:end - 1].isdigit()))):
                continue
            while end < len(s) and s[end].isspace():
                end += 1
            if end < len(s):
                pos = end
                yield line.start() + end


def _weight(s):
    return max(3, len(s.strip()) + 3 * s.count(",") + 5 * s.count(":") + 4 * s.count(";"))


def _plan(text, duration, voice=None):
    # Keep EPUB positions. The spoken form can be longer, and periods inside a
    # citation (e.g. "Jn. 3:16") must not start a new highlighted sentence.
    refs = list(references(text)) if french(voice) else []
    positions = [r.start for r in refs]
    offsets = []
    for offset in starts(text):
        i = bisect_left(positions, offset)
        if i == 0 or offset >= refs[i-1].end:
            offsets.append(offset)
    spans = list(zip(offsets, offsets[1:] + [len(text)]))
    # Approximate the length of a pause in characters when no waveform exists.
    weights = [_weight(text[a:b]) + (14 if "\n" in text[b-2:b] else 8) for a, b in spans]
    for ref in refs:
        i = bisect_right(offsets, ref.start) - 1
        weights[i] += _weight(ref.spoken) - _weight(text[ref.start:ref.end])
    elapsed = list(accumulate(weights, initial=0))
    return offsets, [round(x * duration / max(1, elapsed[-1])) for x in elapsed]


def _timeline(method, offsets, times, words=()):
    return dict(method=method,
                sentences=[dict(offset=i, ms=t) for i, t in zip(offsets, times)],
                words=[dict(offset=i, ms=t) for i, t in words])


def estimate(text, seconds):
    offsets, times = _plan(text, round(seconds * 1000))
    return _timeline("estimated", offsets, times)


def by_pause(text, seconds, gaps, *, voice=None):
    """Match expected speech lengths to the ends of measured pauses.

    A bounded beam handles extra breaths and missing silences without forcing
    every subsequent sentence one pause ahead or behind. Scores are additive.
    """
    duration = round(seconds * 1000)
    offsets, plan = _plan(text, duration, voice)
    cuts = [(t, width) for t, width in gaps if width >= 140 and 0 < t < duration - 100]
    if not cuts or len(offsets) < 2 or len(offsets) > 4000:
        return _timeline("estimated", offsets, plan)
    ends = [t for t, _ in cuts]
    costs = list(accumulate((min(2, max(0, (w - 245) / 110)) for _, w in cuts), initial=0))
    # Each candidate stores its parent, instead of copying a full path per step.
    beam = [(0.0, 0, None)]
    for i in range(1, len(plan)):
        want = plan[i] - plan[i - 1]
        following = {}
        for score, prev, path in beam:
            j = bisect_right(ends, prev)
            k = bisect_left(ends, prev + want)
            if i == len(offsets):
                options = [(duration, 400, len(ends))]
            else:
                options = [(ends[n], cuts[n][1], n)
                           for n in range(max(j, k - 4), min(k + 4, len(cuts)))]
                options.append((prev + want, 0, k))
            for t, width, n in options:
                if t <= prev or (i < len(offsets) and t >= duration):
                    continue
                deviation = (t - prev - want) / (250 + want * .14)
                loss = (score + min(12, deviation ** 2) + costs[n] - costs[j]
                        + max(0, 340 - width) / 100 + abs(t - plan[i]) / 45000)
                if t not in following or following[t][0] > loss:
                    following[t] = loss, t, (prev, path)
        beam = sorted(following.values())[:16]
        if not beam:
            return _timeline("estimated", offsets, plan)
    path, times = beam[0][2], []
    while path:
        t, path = path
        times.append(t)
    return _timeline("pauses", offsets, reversed(times))


def _normalize(word):
    return "".join(c for c in unicodedata.normalize("NFD", word.casefold())
                   if not unicodedata.combining(c))


def by_word(text, seconds, gaps, transcript):
    """Use matched words as anchors. Never replace the publisher's text."""
    original = list(_TOKEN.finditer(text))
    tokens, clocks = [], []
    for w in transcript:
        for token in _TOKEN.findall(w["word"]):
            tokens.append(_normalize(token))
            clocks.append(round(w["start"] * 1000))
    matcher = SequenceMatcher(None, [_normalize(t.group()) for t in original], tokens,
                              autojunk=False)
    points = []
    for block in matcher.get_matching_blocks():
        for i in range(block.size):
            start = original[block.a + i].start()
            ms = clocks[block.b + i]
            if 0 <= ms < seconds * 1000 and (not points or ms > points[-1][1]):
                points.append((start, ms))
    if not original or len(points) < .55 * len(original):
        raise ValueError("Trop peu de mots reconnus pour synchroniser la piste.")
    offsets = list(starts(text))
    positions = [p for p, _ in points]
    ends = [t for t, width in gaps if width >= 260]
    baseline = by_pause(text, seconds, gaps)["sentences"]
    strengths = dict(gaps)
    times = [0]
    for offset in offsets[1:]:
        right = bisect_left(positions, offset)
        a, t = points[right-1] if right else (0, 0)
        b, u = points[right] if right < len(points) else (len(text), round(seconds * 1000))
        expected = round(t + (u - t) * (offset - a) / max(1, b - a))
        # Word timestamps frequently include the preceding silence.
        candidates = ends[bisect_left(ends, max(t, expected - 240)):bisect_right(ends, min(u + 720, expected + 760))]
        value = min(candidates, key=lambda e: abs(e - expected - 220)) if candidates else expected
        # A list number often goes unrecognized or has a pause on each side.
        # Prefer the start of the item when the acoustic alignment agrees.
        onset = baseline[len(times)]["ms"]
        if (re.match(r"\d+[.)]\s", text[offset:offset+9])
                and 0 < value - onset < 1400 and strengths.get(onset, 0) >= 300):
            value = onset
        times.append(max(times[-1] + 1, value))
    if times[-1] >= seconds * 1000:
        raise ValueError("Horodatage hors piste.")
    # Only use a word to turn a page inside its own sentence.
    words = []
    for pos, ms in points:
        sentence = bisect_right(offsets, pos) - 1
        if sentence >= 0 and times[sentence] <= ms and (sentence+1 == len(times) or ms < times[sentence+1]):
            words.append((pos, ms))
    return _timeline("words", offsets, times, words)
