"""Read EPUBs entirely in memory. Never unpack files or fetch remote resources."""
import io
import posixpath
import re
from collections import defaultdict
from urllib.parse import unquote, urlsplit
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from bs4 import BeautifulSoup, Comment, NavigableString
from defusedxml import ElementTree as XML
from PIL import Image, ImageOps

class _InvalidBook(ValueError):
    pass


_MIB = 1024 ** 2
_BLOCKS = set("p div section article li dt dd tr blockquote br hr figcaption pre".split())
_HIDDEN = set("nav script style noscript iframe object svg audio video canvas head footer".split())
_IGNORE_TYPES = {"pagebreak", "doc-pagebreak", "toc", "doc-toc", "landmarks",
                 "page-list", "pagenum", "pagenumber", "page-number", "navigation", "pageno"}
_TRIANGLES = re.compile(r"[\u25b2-\u25c5\u25e2-\u25e5\u25ec-\u25ef\u23f5🔺🔻\ufe0f]")


def _clean(text):
    return " ".join(_TRIANGLES.sub(" ", text).replace("\xad", "").split())


def _target(base, href):
    url = urlsplit(href)
    path = unquote(url.path)
    if url.scheme or url.netloc or path.startswith("/") or "\\" in path:
        return "", ""
    name = posixpath.normpath(posixpath.join(posixpath.dirname(base), path)) if path else base
    return name, unquote(url.fragment)


def _html(raw):
    text = raw.decode("utf-16" if raw.startswith((b"\xff\xfe", b"\xfe\xff")) else "utf-8-sig")
    if text.count("<") > 80000 or "\x00" in text:
        raise _InvalidBook("Document EPUB trop complexe ou invalide.")
    return BeautifulSoup(re.sub(r"^\s*<\?xml[^>]+>", "", text), "html.parser")


def _toc(doc, ncx):
    if ncx:
        for point in XML.fromstring(doc).iterfind(".//{*}navPoint"):
            label = point.findtext("{*}navLabel/{*}text")
            link = point.find("{*}content")
            if link is not None and label:
                yield link.get("src", ""), _clean(label)
    else:
        html = _html(doc)
        nav = html.find("nav", attrs={"epub:type": "toc"}) or next(
            (n for n in html.find_all("nav") if not n.get("epub:type") and
             n.get("role") != "doc-pagelist"), None)
        if nav:
            for a in nav.find_all("a", href=True):
                yield a["href"], _clean(a.get_text(" "))


def _page_label(value):
    # Only use labels supplied at semantic targets, never their ordinal or ID.
    value = re.sub(r"^(?:page|p\.)\s*", "", _clean(value or ""), flags=re.I)
    return value if re.fullmatch(r"[\w.\-–]{1,24}", value) else ""


def _page_targets(doc, ncx):
    if ncx:
        for point in XML.fromstring(doc).iterfind(".//{*}pageTarget"):
            link = point.find("{*}content")
            label = point.findtext("{*}navLabel/{*}text") or point.get("value")
            if link is not None:
                yield link.get("src", ""), _page_label(label)
    else:
        for nav in _html(doc).find_all("nav"):
            if ("page-list" in nav.get("epub:type", "").split()
                    or "doc-pagelist" in nav.get("role", "").split()):
                for a in nav.find_all("a", href=True):
                    yield a["href"], _page_label(a.get_text(" ", strip=True))


def _cover(raw):
    try:
        with Image.open(io.BytesIO(raw), formats=("JPEG", "PNG", "WEBP")) as img:
            if img.width * img.height > 16_000_000 or max(img.size) > 12000:
                return None
            img.thumbnail((720, 1080))
            image = ImageOps.exif_transpose(img).convert("RGB")
            image.info.clear()
            result = io.BytesIO()
            image.save(result, "JPEG", quality=85)
            return result.getvalue()
    except (OSError, ValueError, Image.DecompressionBombError):
        return None


def _lines(body, anchors, targets):
    markers = {0: targets[""]} if "" in targets else {}
    pending = None
    parts = []
    heading = False
    label = anchors.get("")

    def flush():
        nonlocal label, heading, pending
        raw = "".join(parts)
        text = _clean(raw)
        marks = {}
        if pending:
            marks[0] = pending
            pending = None
        if markers:
            # Offsets follow the exact whitespace and soft-hyphen cleanup of
            # narration. A print boundary never inserts a pause into the audio.
            count = 0
            space = False
            for index, part in enumerate(parts):
                if index in markers:
                    marks[count] = markers[index]
                for char in _TRIANGLES.sub(" ", part).replace("\xad", ""):
                    if char.isspace():
                        space = count > 0
                    else:
                        count += 1 + space
                        space = False
            if len(parts) in markers:
                marks[count] = markers[len(parts)]
            markers.clear()
        parts.clear()
        if text and not re.fullmatch(r"(?:[Pp]age\s*)?[-–—]?\s*\d{1,4}\s*[-–—]?", text):
            visible = {}
            for at, name in marks.items():
                if at < len(text) and text[at].isspace():
                    at += 1
                if at >= len(text):
                    pending = name
                else:
                    visible[at] = name
            yield text, heading, label, visible
            label = None
        elif marks:
            pending = list(marks.values())[-1]
        heading = False

    def walk(node, depth):
        nonlocal label, heading
        if depth > 100:
            raise _InvalidBook("Structure du livre trop complexe.")
        if isinstance(node, NavigableString):
            if not isinstance(node, Comment):
                parts.append(str(node))
            return
        flags = set(node.get("class", []))
        flags.update(node.get("epub:type", "").split())
        flags.update(node.get("role", "").split())
        ident = node.get("id") or node.get("name")
        printed = targets.get(ident)
        if not printed and ({"pagebreak", "doc-pagebreak"} &
                            set((node.get("epub:type", "") + " " + node.get("role", "")).split())):
            printed = _page_label(node.get("aria-label") or node.get("title")
                                  or node.get_text(" ", strip=True))
        if printed:
            markers[len(parts)] = printed
        if (node.name in _HIDDEN or flags & _IGNORE_TYPES or node.has_attr("hidden")
                or node.get("aria-hidden") == "true"
                or re.search(r"display\s*:\s*none|visibility\s*:\s*hidden", node.get("style", ""), re.I)):
            return
        title = node.name in ("h1", "h2", "h3", "h4", "h5", "h6") or bool(
            flags & {"title", "subtitle", "chapter-title", "heading", "subheading"}
        )
        block = node.name in _BLOCKS or title
        anchor = anchors.get(node.get("id") or node.get("name"))
        if block or anchor:
            yield from flush()
        if anchor:
            label = anchor
        if title:
            heading = True
        for child in node.children:
            yield from walk(child, depth + 1)
        if block:
            yield from flush()

    yield from walk(body, 0)
    yield from flush()


def _sections(html, anchors, fallback, targets):
    printed = []

    def section():
        result = {"title": title, "text": "\n\n".join(lines)}
        if printed:
            result["print_pages"] = printed
        return result

    lines, title, size = [], "", 0
    skip_contents = False
    named_heading = False
    for line, heading, label, marks in _lines(html.body or html, anchors, targets):
        if heading or label:
            skip_contents = line.casefold() in {
                "contents", "table of contents", "sommaire", "table des matières"
            }
        if skip_contents:
            continue
        # A single TOC label can span two adjacent headings, e.g.
        # "Chapitre 1" and "Au large". Keep the paragraph pause between them.
        if named_heading and heading and not label and len(lines) == 1:
            if re.findall(r"\w+", title.casefold()) == re.findall(r"\w+", (lines[0] + " " + line).casefold()):
                heading = False
        named_heading = bool(label and heading)
        for start in range(0, len(line), 60_000):
            piece = line[start:start + 60_000]
            if lines and (heading or label or size + len(piece) > 60_000):
                yield section()
                lines, title, size, printed = [], "", 0, []
            if not lines:
                # An untitled section may start with a single complete sentence.
                # Preserve it instead of splitting the last word at character 80.
                title = label or (piece if heading else fallback) or piece
                if len(title) > 300:
                    title = (title[:300].rpartition(" ")[0] or title[:299]).rstrip() + "…"
            printed.extend({"offset": size + at - start, "label": name}
                           for at, name in marks.items() if start <= at < start + len(piece))
            lines.append(piece)
            size += len(piece) + 2
    if lines:
        yield section()


def _parse(z):
    names, size = set(), 0
    for entry in z.infolist():
        name = entry.filename
        size += entry.file_size
        if (name in names or "\\" in name or name.startswith("/") or ".." in name.split("/")
                or len(name) > 1024 or entry.flag_bits & 1
                or entry.compress_type not in (ZIP_STORED, ZIP_DEFLATED)
                or size > 128 * _MIB or entry.file_size > 16 * _MIB
                or entry.file_size > 200 * max(1, entry.compress_size)):
            raise _InvalidBook("Archive chiffrée, non sûre ou trop volumineuse.")
        names.add(name)
    if {"META-INF/encryption.xml", "META-INF/rights.xml", "META-INF/license.lcpl"} & names:
        raise _InvalidBook("Importez un EPUB sans chiffrement ni DRM.")
    if z.read("mimetype").strip() != b"application/epub+zip":
        raise _InvalidBook("Format EPUB attendu.")

    def document(path):
        if z.getinfo(path).file_size > 4 * _MIB:
            raise _InvalidBook("Document EPUB trop volumineux.")
        return z.read(path)

    opf = XML.fromstring(document("META-INF/container.xml")).find(".//{*}rootfile").get("full-path")
    package = XML.fromstring(document(opf))
    metadata = package.find("{*}metadata")
    title = _clean(metadata.findtext("{*}title") or "")[:300]
    author = _clean(metadata.findtext("{*}creator") or "")[:300]
    cover_id = next((e.get("content") for e in metadata.findall("{*}meta")
                     if e.get("name") == "cover"), "cover")
    items, navs, cover = {}, {}, None
    for item in package.findall("{*}manifest/{*}item"):
        path, _ = _target(opf, item.get("href", ""))
        props = item.get("properties", "").split()
        mime = item.get("media-type", "")
        items[item.get("id")] = path, mime
        if "nav" in props:
            navs["nav"] = path
        if mime == "application/x-dtbncx+xml":
            navs["ncx"] = path
        if "cover-image" in props or (item.get("id") == cover_id and mime.startswith("image/")):
            cover = path

    anchors, targets = defaultdict(dict), defaultdict(dict)
    for kind, path in navs.items():
        doc = document(path)
        for href, label in _page_targets(doc, kind == "ncx"):
            target, fragment = _target(path, href)
            if target and label:
                targets[target][fragment] = label
        for href, label in _toc(doc, kind == "ncx"):
            target, fragment = _target(path, href)
            if target and label:
                anchors[target][fragment] = label[:300]
    # EPUB 2 often declares a second, visible table of contents in its guide.
    # An anchor within a larger document must not hide that whole document.
    navigation = set(navs.values())
    for ref in package.findall("{*}guide/{*}reference"):
        if ref.get("type") == "toc":
            target, fragment = _target(opf, ref.get("href", ""))
            if not fragment and target not in anchors:
                navigation.add(target)
    chapters, seen, length = [], set(), 0
    input_size = page_count = 0
    for ref in package.findall("{*}spine/{*}itemref"):
        path, mime = items[ref.get("idref")]
        if (ref.get("linear") == "no" or path in navigation or path in seen
                or mime not in ("application/xhtml+xml", "text/html")):
            continue
        seen.add(path)
        input_size += z.getinfo(path).file_size
        if input_size > 24 * _MIB:
            raise _InvalidBook("Contenu EPUB trop volumineux.")
        html = _html(document(path))
        # Only skip a short, dedicated legal page outside the published TOC.
        # Keep notices embedded in chapters or explicitly listed by the author.
        if (anchors and path not in anchors
                and posixpath.basename(path).lower() in {"copyright.xhtml", "copyright.html"}
                and not html.find(re.compile(r"^h[1-6]$"))):
            notice = (html.body or html).get_text(" ", strip=True)
            if len(notice) < 3000 and re.search(r"©|\bcopyright\b", notice, re.I):
                continue
        fallback = _clean(html.title.get_text(" ")) if html.title else ""
        for chapter in _sections(html, anchors.get(path, {}), "" if fallback == title else fallback,
                                 targets.get(path, {})):
            page_count += len(chapter.get("print_pages", []))
            if page_count > 20_000:
                raise _InvalidBook("Trop de repères de pagination.")
            chapters.append(chapter)
            length += len(chapter["text"])
            if len(chapters) > 1500 or length > 4_000_000:
                raise _InvalidBook("Limite de 1 500 chapitres ou 4 millions de caractères dépassée.")
    if not chapters:
        raise _InvalidBook("Aucun texte lisible dans cet EPUB.")
    return {"title": title or "Sans titre", "author": author,
            "cover": _cover(z.read(cover)) if cover in names else None, "chapters": chapters}


def parse_epub(data: bytes) -> dict:
    if len(data) > 32 * _MIB or data.count(b"PK\x01\x02") > 4000:
        raise _InvalidBook("Archive EPUB trop volumineuse.")
    try:
        with ZipFile(io.BytesIO(data)) as archive:
            return _parse(archive)
    except _InvalidBook:
        raise
    except Exception:
        # Keep parser diagnostics and book excerpts out of client messages.
        raise ValueError("EPUB invalide ou non pris en charge.") from None
