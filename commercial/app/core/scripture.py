"""French speech for Bible references. Offsets always refer to the original EPUB."""
import re
import unicodedata
from typing import NamedTuple


class Reference(NamedTuple):
    start: int
    end: int
    spoken: str


# Expand only in a citation. In particular, do not globally replace short words
# such as "Ac", "Est", "Job", author names, numbers, times or punctuation.
_BOOKS = (
    "Genèse|Genese|Gn|Gen", "Exode|Ex", "Lévitique|Levitique|Lv|Lév",
    "Nombres|Nb", "Deutéronome|Deuteronome|Dt|Deut", "Josué|Josue|Jos",
    "Juges|Jg", "Ruth|Rt", "Esdras|Esd", "Néhémie|Nehemie|Né|Ne",
    "Tobie|Tb", "Judith|Jdt", "Esther|Est", "Job|Jb",
    "Psaume|Psaumes|Ps|Psa|Paumes", "Proverbes|Pr|Prov",
    "Ecclésiaste|Ecclesiaste|Ecclésiastes|Qohelet|Qohélet|Qo|Ec|Eccl",
    "Cantique des cantiques|Cantique|Cantiques|Ct", "Sagesse|Sg", "Siracide|Si",
    "Ésaïe|Esaïe|Esaie|És|Es", "Isaïe|Isaie|Is", "Jérémie|Jeremie|Jr|Jér",
    "Lamentations|Lm|Lam", "Baruch|Ba", "Ézéchiel|Ezéchiel|Ezechiel|Éz|Ez",
    "Daniel|Dn|Dan", "Osée|Osee|Os", "Joël|Joel|Jl", "Amos|Am", "Abdias|Ab",
    "Jonas|Jon", "Michée|Michee|Mi", "Nahum|Na", "Habacuc|Ha|Hab",
    "Sophonie|So", "Aggée|Aggee|Ag", "Zacharie|Za|Zach", "Malachie|Ml|Mal",
    # Some sources omit the number of the epistle. Never supply a missing one.
    "Timothée|Timothee", "Corinthiens", "Thessaloniciens", "Pierre", "Samuel", "Rois", "Chroniques",
    "Matthieu|Mathieu|Mt|Matt", "Marc|Mc|Mr", "Luc|Lc",
    "Jean|Jn", "Actes des Apôtres|Actes des Apotres", "Actes|Acte|Ac|Act",
    "Romains|Romans|Rm|Rom", "Galates|Ga|Gal", "Éphésiens|Ephésiens|Ephesiens|Ép|Ep|Eph|Éph",
    "Philippiens|Ph|Phil", "Colossiens|Col", "Tite|Tt", "Philémon|Philemon|Phm",
    "Hébreux|Hebreux|He|Hé|Héb|Heb", "Jacques|Jc|Jac", "Jude|Jd",
    "Apocalypse|Ap|Apoc",
)
_NUMBERED = (
    ("livre de Samuel", "Samuel|Sam|S"),
    ("livre des Rois", "Rois|Roi|R"),
    ("livre des Chroniques", "Chroniques|Ch|Chr"),
    ("livre des Maccabées", "Maccabées|Maccabees|M"),
    ("épître aux Corinthiens", "Corinthiens|Co|Cor"),
    ("épître aux Thessaloniciens", "Thessaloniciens|Th|Thess"),
    ("épître à Timothée", "Timothée|Timothee|Tm|Ti|Tim"),
    ("épître de Pierre", "Pierre|P|Pi"),
    ("épître de Jean", "Jean|Jn"),
)


def _names():
    result = {}
    for group in _BOOKS:
        canonical, *aliases = group.split("|")
        for name in (canonical, *aliases):
            result[name.casefold()] = canonical
    for title, group in _NUMBERED:
        for i, roman in enumerate(("I", "II", "III"), 1):
            if i == 3 and title != "épître de Jean":
                continue
            ordinal = ("Premier" if title.startswith("livre") else "Première",
                       "Deuxième", "Troisième")[i - 1]
            for alias in group.split("|"):
                for prefix in (str(i), roman):
                    result[(prefix + " " + alias).casefold()] = ordinal + " " + title
    return result


_NAMES = _names()
_SPACE = r"[ \t\u00a0\u202f]"
_GAP = _SPACE + "*"
_VERSE = r"[0-9]{1,3}[abc]?(?!\w)"


def _pattern(name):
    words = name.split()
    sep = _GAP if words[0].isdigit() else _SPACE + "+"
    return sep.join(map(re.escape, words))


_NAMES.update({unicodedata.normalize("NFD", name): title for name, title in _NAMES.items()})
_TITLES = "|".join(_pattern(k) for k in sorted(_NAMES, key=len, reverse=True))
_LOOKUP = {re.sub(r"^([123]) ", r"\1", k): v for k, v in _NAMES.items()}
_START = re.compile(
    rf"(?<![\w/])(?P<title>{_TITLES})\.?{_GAP}(?P<chapter>[0-9]{{1,3}})"
    rf"(?:{_GAP}(?:[:：,./]|vv?\.?|versets?){_GAP}|{_SPACE}+)"
    rf"(?P<verse>{_VERSE})", re.I)
_DASH = r"[-‐‑‒–—−à]"
_RANGE = re.compile(rf"{_GAP}{_DASH}{_GAP}({_VERSE})", re.I)
_MORE = re.compile(rf"{_GAP}([.,;]|et\b){_GAP}({_VERSE})", re.I)
_NEXT_CHAPTER = re.compile(
    rf"{_GAP}(;|{_DASH}){_GAP}([0-9]{{1,3}}){_GAP}[:：]{_GAP}({_VERSE})", re.I)
_UNIT = re.compile(rf"{_GAP}(?:[%€$]|(?:h|kg|km|cm|min|ans|pages?)\b)", re.I)
_DATE = re.compile(r"/|[.]\d{3,}")
_SMALL = ("zéro un deux trois quatre cinq six sept huit neuf dix onze douze treize "
          "quatorze quinze seize").split()


def _number(n):
    if n < 17:
        return _SMALL[n]
    if n < 20:
        return "dix-" + _SMALL[n - 10]
    if n >= 100:
        return "cent" if n == 100 else "cent " + _number(n - 100)
    if n >= 80:
        return "quatre-vingts" if n == 80 else "quatre-vingt-" + _number(n - 80)
    tens = min(n // 10, 6)
    head = ("", "", "vingt", "trente", "quarante", "cinquante", "soixante")[tens]
    rest = n - tens * 10
    if not rest:
        return head
    return head + (" et " if rest in (1, 11) else "-") + _number(rest)


def _verse(value):
    digits = value.rstrip("abcABC")
    return int(digits), value[len(digits):].upper()


def _spoken_verse(verse):
    number, part = verse
    return _number(number) + (", partie " + part if part else "")


def _verses(text, first, end):
    items = []
    plural = False
    while True:
        item = _spoken_verse(first)
        span = _RANGE.match(text, end)
        if (span and not _NEXT_CHAPTER.match(text, end)
                and first < (last := _verse(span[1])) and last[0] <= 176
                and not _UNIT.match(text, span.end())):
            plural = True
            item += " à " + _spoken_verse(last)
            end = span.end()
        items.append(item)
        extra = _MORE.match(text, end)
        if not extra or not 1 <= (next_verse := _verse(extra[2]))[0] <= 176:
            break
        # A following numbered book starts a new citation, not a verse list.
        if _START.match(text, extra.start(2)) or _NEXT_CHAPTER.match(text, end):
            break
        if _UNIT.match(text, extra.end()) or text.startswith((":", "/"), extra.end()):
            break
        if extra[1] == "." and text[extra.start(2)-1].isspace() and not _RANGE.match(text, extra.end()):
            break
        first, end = next_verse, extra.end()
    if len(items) == 1:
        return ("versets " if plural else "verset ") + item, end
    return "versets " + ", ".join(items[:-1]) + " et " + items[-1], end


def references(text):
    """Recognize book-qualified citations without crossing a paragraph boundary."""
    pos = 0
    while match := _START.search(text, pos):
        pos = match.end()
        raw = match["title"]
        key = re.sub(r"^([123]) ", r"\1", " ".join(raw.casefold().split()))
        title = _LOOKUP.get(key)
        chapter, first = int(match["chapter"]), _verse(match["verse"])
        if not title or not 1 <= chapter <= 150 or not 1 <= first[0] <= 176:
            continue
        if len(raw) <= 3 and raw.islower() and raw not in ("luc", "job", "act", "jn", "ac", "ps"):
            continue
        if _UNIT.match(text, pos) or _DATE.match(text, pos):
            continue
        words, pos = _verses(text, first, pos)
        spoken = [f"{title} {_number(chapter)}, {words}"]
        while following := _NEXT_CHAPTER.match(text, pos):
            chapter, first = int(following[2]), _verse(following[3])
            if not 1 <= chapter <= 150 or not 1 <= first[0] <= 176:
                break
            words, pos = _verses(text, first, following.end())
            join = "chapitre" if following[1] == ";" else "jusqu’au chapitre"
            spoken.append(f"{join} {_number(chapter)}, {words}")
        yield Reference(match.start(), pos, ", ".join(spoken))


def french(voice):
    return voice == "local-fr" or (voice or "").startswith(("fr-", "edge-fr-"))


def for_speech(text, voice):
    if not french(voice):
        return text
    parts, last = [], 0
    for ref in references(text):
        parts.extend((text[last:ref.start], ref.spoken))
        last = ref.end
    parts.append(text[last:])
    return "".join(parts)


def preview_text(text, voice, limit=430):
    """Stop an excerpt before a split reference, even halfway through a range."""
    if len(text) > limit and french(voice):
        for ref in references(text):
            if ref.start >= limit:
                break
            if ref.start < limit < ref.end and text[:ref.start].strip():
                return text[:ref.start].rstrip()
    return text[:limit]
