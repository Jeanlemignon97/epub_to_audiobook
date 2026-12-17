import base64
import io
import json
import shutil
import sys
import wave
import zipfile
from unittest.mock import Mock
from xml.etree import ElementTree

import httpx
import pytest
from PIL import Image

from app import media, storage, voice_trial
from app.core.errors import Failure


@pytest.fixture(autouse=True)
def local(monkeypatch, tmp_path):
    monkeypatch.setenv("MODE", "local")
    monkeypatch.setenv("DATA_DIR", str(tmp_path))


def epub(extra=None):
    raw, cover = io.BytesIO(), io.BytesIO()
    Image.new("RGB", (800, 900)).save(cover, "PNG")
    files = {
        "mimetype": "application/epub+zip",
        "META-INF/container.xml": '<container><rootfile full-path="e/content.opf"/></container>',
        "e/content.opf": """<package><metadata><title>Le livre</title><creator>Auteur</creator></metadata>
        <manifest><item id="c" href="c.png" properties="cover-image"/>
        <item id="n" href="toc.xhtml" properties="nav"/>
        <item id="b" href="b.xhtml" media-type="application/xhtml+xml"/></manifest>
        <spine><itemref idref="n"/><itemref idref="b"/></spine></package>""",
        "e/c.png": cover.getvalue(),
        "e/toc.xhtml": '<nav><a href="b.xhtml#intro">Préface</a><a href="b.xhtml#end">Fin</a></nav>',
        "e/b.xhtml": """<body><nav>Accueil</nav><h1 id="intro">▲ Début</h1>
          <p>Un <em>mot</em> sans point<br/>Suite</p><p>42</p>
          <span epub:type="pagebreak">3</span><script>ne pas lire</script>
          <h2>Sous-titre</h2><p>Bien.</p><div id="end">Conclusion</div></body>""",
    }
    with zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as z:
        for name, value in (files | (extra or {})).items():
            z.writestr(name, value)
    return raw.getvalue()


def test_import():
    book = media.parse_epub(epub())
    assert book["title"] == "Le livre"
    assert book["author"] == "Auteur"
    assert book["cover"].startswith(b"\xff\xd8")
    assert book["chapters"] == [
        dict(title="Préface", text="Début\n\nUn mot sans point\n\nSuite"),
        dict(title="Sous-titre", text="Sous-titre\n\nBien.", print_pages=[{"offset": 0, "label": "3"}]),
        dict(title="Fin", text="Conclusion"),
    ]


def test_split_chapter_title_is_one_track_but_subsections_are_preserved():
    book = media.parse_epub(epub({
        "e/toc.xhtml": """<nav><a href="b.xhtml#intro">Chapitre 1 : Au large</a>
          <a href="b.xhtml#end">Le retour</a></nav>""",
        "e/b.xhtml": """<body><h2 id="intro"><a>Chapitre 1</a><br/></h2>
          <h3 class="sigil_not_in_toc">Au large</h3><p>Le vent se lève.</p>
          <h3>La côte</h3><p>Enfin !</p><h3 id="end">Le retour</h3><p>Fin.</p></body>""",
    }))
    assert book["chapters"] == [
        dict(title="Chapitre 1 : Au large", text="Chapitre 1\n\nAu large\n\nLe vent se lève."),
        dict(title="La côte", text="La côte\n\nEnfin !"),
        dict(title="Le retour", text="Le retour\n\nFin."),
    ]


def test_epub2_navigation_and_standalone_publisher_page_do_not_become_tracks():
    book = media.parse_epub(epub({
        "e/content.opf": """<package><metadata><title>Le livre</title></metadata>
          <manifest><item id="legal" href="copyright.xhtml" media-type="application/xhtml+xml"/>
          <item id="toc" href="sommaire.xhtml" media-type="application/xhtml+xml"/>
          <item id="c" href="b.xhtml" media-type="application/xhtml+xml"/>
          <item id="n" href="book.ncx" media-type="application/x-dtbncx+xml"/></manifest>
          <spine toc="n"><itemref idref="legal"/><itemref idref="toc"/><itemref idref="c"/></spine>
          <guide><reference type="toc" href="sommaire.xhtml"/></guide></package>""",
        "e/book.ncx": """<ncx><navMap><navPoint><navLabel><text>Au large</text></navLabel>
          <content src="b.xhtml"/></navPoint></navMap></ncx>""",
        "e/copyright.xhtml": "<body><p>Copyright © 2026</p><p>ISBN 123456</p></body>",
        "e/sommaire.xhtml": """<body><p>Table des matières</p><a href="b.xhtml">Au large</a></body>""",
        "e/b.xhtml": "<body><h1>Au large</h1><p>Le récit continue.</p></body>",
    }))
    assert book["chapters"] == [dict(title="Au large", text="Au large\n\nLe récit continue.")]


@pytest.mark.parametrize("extra", [
    {"META-INF/encryption.xml": "<enc/>"}, {"../escape": "x"},
    {"bad": "x" * 100000}, {"e/b.xhtml": "<body/>"},
    {"META-INF/container.xml": '<!DOCTYPE test [<!ENTITY x "x">]><test>&x;</test>'},
])
def test_bad_import(extra):
    with pytest.raises(ValueError):
        media.parse_epub(epub(extra))


def test_storage(tmp_path):
    for book in ["abc", "abcd"]:
        key = f"u/{book}/x"
        storage.put(key, b"private", "text/plain")
        assert storage.read(key) == b"private"
    storage.delete_prefix("u/abc/")
    assert storage.read("u/abcd/x") == b"private"
    with pytest.raises(FileNotFoundError):
        storage.read("u/abc/x")
    for bad in ["", "/", "../other", "u//", "u/../../x"]:
        with pytest.raises(ValueError):
            storage.delete_prefix(bad)
    (tmp_path / "objects" / "link").symlink_to(tmp_path)
    with pytest.raises(ValueError):
        storage.delete_prefix("link")


def test_r2(monkeypatch):
    client = Mock()
    monkeypatch.setenv("MODE", "cloud")
    monkeypatch.setenv("R2_BUCKET", "private")
    monkeypatch.setattr(storage, "_client", lambda: client)
    client.list_objects_v2.side_effect = [{"Contents": [{"Key": "a/b/c"}]}, {}, {"Contents": [{"Key": "a/b/d"}]}]
    client.delete_objects.side_effect = [{}, {"Errors": ["failed"]}]
    storage.delete_prefix("a/b")
    assert client.list_objects_v2.call_args.kwargs["Prefix"] == "a/b/"
    with pytest.raises(RuntimeError):
        storage.delete_prefix("a/b")


def test_local():
    if not any(shutil.which(x) for x in ("say", "espeak", "espeak-ng")):
        pytest.skip("No system TTS")
    audio = media.synthesize("Bonjour\n\nIl est midi.", "local-fr")
    assert audio.startswith(b"ID3")
    assert 1 < media.duration(audio) < 10


def test_wavenet_progress_only_advances_for_valid_audio(monkeypatch):
    monkeypatch.setenv("LISEO_WAVENET_PROJECT", "test-progress")
    wav = io.BytesIO()
    with wave.open(wav, "wb") as w:
        w.setparams((1, 2, 24000, 0, "NONE", ""))
        w.writeframes(bytes(48000))
    text = "L'océan est calme. " * 1200
    expected = list(media._chunks(text))
    assert len(expected) > 2 and len(expected[-1]) < len(expected[0])
    total = sum(map(len, expected))
    events = []
    def speech(client, chunk, voice):
        events.append(chunk)
        return wav.getvalue()
    monkeypatch.setattr(media.google_speech, "synthesize", speech)
    def progress(done, size):
        events.append((done, size))
    result = media.synthesize(text, "fr-FR-Wavenet-G", on_progress=progress)
    assert media.duration(result) == pytest.approx(len(expected), abs=0.01)
    assert events[1::2] == expected
    assert events[::2] == [(sum(map(len, expected[:i])), total) for i in range(len(expected)+1)]
    events.clear()
    monkeypatch.setattr(media.google_speech, "synthesize", Mock(return_value=b""))
    with pytest.raises(EOFError):
        media.synthesize(text, "fr-FR-Wavenet-G", on_progress=progress)
    assert events == [(0, total)]


@pytest.mark.parametrize("with_azure", [False, True])
def test_trial(monkeypatch, tmp_path, with_azure):
    monkeypatch.setenv("MODE", "cloud")
    if with_azure:
        monkeypatch.setenv("AZURE_SPEECH_KEY", "test")
    else:
        monkeypatch.delenv("AZURE_SPEECH_KEY", raising=False)
    monkeypatch.setattr(media.google_speech, "credentials", Mock())
    wav = io.BytesIO()
    with wave.open(wav, "wb") as w:
        w.setparams((1, 2, 24000, 0, "NONE", ""))
        w.writeframes(bytes(48000))
    seen = []

    def post(client, url, **kw):
        seen.append(url)
        if "microsoft" in url:
            xml = kw["content"]
            data = wav.getvalue()
        else:
            xml = kw["json"]["input"]["ssml"].encode()
            data = json.dumps({"audioContent": base64.b64encode(wav.getvalue()).decode()}).encode()
        ElementTree.fromstring(xml)
        assert len(xml) < 5000 and b"break" in xml
        return httpx.Response(200, content=data, request=httpx.Request("POST", url))

    monkeypatch.setattr(httpx.Client, "post", post)
    folder = tmp_path / "trial"
    monkeypatch.setattr(sys, "argv", ["trial", str(folder)])
    voice_trial.main()
    assert not seen
    sys.argv.append("--paid")
    voice_trial.main()
    expected = {"fr-FR-Wavenet-G", "fr-FR-Chirp3-HD-Charon"}
    if with_azure:
        expected.update({"fr-FR-HenriNeural", "fr-FR-DeniseNeural"})
    assert set(json.loads((folder / "resultats.json").read_text()).values()) == expected
    assert len(seen) == len(expected) and len(set(seen)) == (2 if with_azure else 1)
    assert len(list(folder.glob("*.mp3"))) == len(expected)
    assert media.duration((folder / "A.mp3").read_bytes()) == pytest.approx(1, abs=0.01)
    for chunk in media._chunks('á 😊 <audio src="attacker"/>&' * 1000):
        assert len(chunk.encode()) < 4400 and "<audio" not in chunk


def test_personal_voices_never_appear_in_cloud(monkeypatch):
    monkeypatch.setenv("PERSONAL_EDGE", "1")
    assert media.voices()[0]["id"] == "edge-fr-FR-HenriNeural"
    assert {"edge-fr-FR-DeniseNeural", "edge-en-US-GuyNeural", "local-fr"} <= {
        v["id"] for v in media.voices()
    }
    monkeypatch.setenv("MODE", "cloud")
    monkeypatch.setenv("AZURE_SPEECH_KEY", "example")
    assert all(not v["id"].startswith("edge-") for v in media.voices())
    with pytest.raises(ValueError):
        media.synthesize("Bonjour", "edge-fr-FR-HenriNeural")
    monkeypatch.setenv("MODE", "local")
    monkeypatch.setenv("PERSONAL_EDGE", "0")
    assert media.voices()[0]["id"] == "local-fr"


def test_personal_paragraphs_and_failures(monkeypatch):
    monkeypatch.setenv("PERSONAL_EDGE", "1")
    from app.personal import chunks
    import app.personal as personal

    text = "Le départ\n\nLa mer et le soleil\nBonjour !\n" + "L’été est là. " * 1200
    pieces = list(chunks(text))
    assert len(pieces) > 1
    assert pieces[0].startswith("Le départ.\n\nLa mer et le soleil.\n\nBonjour !")
    assert all(len(p.encode()) <= 3000 for p in pieces)
    assert sum(p.count("L’été") for p in pieces) == 1200
    assert "<break" not in "".join(pieces)
    seen = []

    async def unavailable(text, provider_voice):
        seen.append((text, provider_voice))
        raise RuntimeError("unavailable")

    monkeypatch.setattr(personal, "_request", unavailable)
    progress = Mock()
    with pytest.raises(Failure, match="Microsoft Edge est indisponible"):
        media.synthesize("Salut", "edge-fr-FR-HenriNeural", on_progress=progress)
    assert seen == [("Salut.", "fr-FR-HenriNeural")]
    progress.assert_called_once_with(0, 6)


def test_commercial_french_preferences(monkeypatch):
    monkeypatch.setenv("MODE", "cloud")
    monkeypatch.delenv("AZURE_SPEECH_KEY", raising=False)
    monkeypatch.setenv("PERSONAL_EDGE", "1")
    monkeypatch.delenv("STRIPE_PRICE_AZURE", raising=False)
    monkeypatch.setattr(media.google_speech, "credentials", Mock())
    media.validate_config()
    assert not any(v["requires_azure"] for v in media.voices())
    assert [v["id"] for v in media.voices(trial=True) if v["lang"] == "fr-FR"] == [
        "fr-FR-Wavenet-G", "fr-FR-Chirp3-HD-Charon"
    ]
    monkeypatch.setenv("AZURE_SPEECH_KEY", "example")
    monkeypatch.setenv("STRIPE_PRICE_AZURE", "price_azure")
    media.validate_config()
    regular = [v["id"] for v in media.voices()]
    assert regular[0] == "fr-FR-Wavenet-G"
    assert {v["id"] for v in media.voices() if not v["requires_azure"]} == {
        "fr-FR-Wavenet-G", "en-US-Wavenet-C", "en-US-Wavenet-D"
    }
    assert {v["id"] for v in media.voices() if v["requires_azure"]} == {
        "fr-FR-HenriNeural", "fr-FR-DeniseNeural", "en-US-GuyNeural", "en-US-JennyNeural"
    }
    assert "fr-FR-Wavenet-F" not in regular
    assert "fr-FR-Chirp3-HD-Charon" not in regular
    client = Mock()
    media._cloud(client, "Hello.", "en-US-GuyNeural")
    assert b'xml:lang="en-US"' in client.post.call_args.kwargs["content"]
    for blocked in ("fr-FR-Wavenet-F", "fr-FR-Chirp3-HD-Charon"):
        with pytest.raises(ValueError):
            media.synthesize("Bonjour", blocked)


def test_untitled_section_uses_the_whole_first_line():
    line = "À chaque détour de son voyage, le jeune pilote regardait le ciel en rêvant de rejoindre Paris."
    book = media.parse_epub(epub({"e/b.xhtml": f"<body><p>{line}</p></body>"}))
    assert book["chapters"] == [dict(title=line, text=line)]


def test_print_labels_are_anchored_and_never_narrated():
    book = media.parse_epub(epub({
        "e/toc.xhtml": """<nav epub:type="toc"><a href="b.xhtml#intro">Titre</a></nav>
        <nav epub:type="page-list"><a href="b.xhtml#intro">xii</a>
        <a href="b.xhtml#target">41</a></nav>""",
        "e/b.xhtml": """<body><h1 id="intro">Titre</h1>
          <p>Un   îlot <span epub:type="pagebreak" title="Page 40" aria-hidden="true"/>
          éclairé <span id="target">par</span> le soleil.</p>
          <p role="doc-pagebreak" aria-label="42">42</p><p>Fin.</p></body>""",
    }))
    chapter, = book["chapters"]
    assert chapter["text"] == "Titre\n\nUn îlot éclairé par le soleil.\n\nFin."
    assert chapter["print_pages"] == [
        dict(offset=chapter["text"].index(word), label=label) for word, label in
        [("Titre", "xii"), ("éclairé", "40"), ("par", "41"), ("Fin.", "42")]]


def test_ncx_page_list_and_absent_print_numbers():
    opf = """<package><metadata/><manifest>
    <item id="n" href="book.ncx" media-type="application/x-dtbncx+xml"/>
    <item id="c" href="b.xhtml" media-type="application/xhtml+xml"/>
    </manifest><spine><itemref idref="c"/></spine></package>"""
    book = media.parse_epub(epub({"e/content.opf": opf,
        "e/book.ncx": """<ncx><pageList><pageTarget value="23">
        <navLabel><text>23</text></navLabel><content src="b.xhtml#start"/>
        </pageTarget></pageList></ncx>""",
        "e/b.xhtml": '<body><h1>Introduction</h1><p id="start">Texte.</p><h2>Autre</h2><p>9</p></body>'}))
    first, second = book["chapters"]
    assert first["print_pages"] == [dict(label="23", offset=len("Introduction\n\n"))]
    assert "print_pages" not in second
