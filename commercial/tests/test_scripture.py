"""Pronunciation is a speech concern, not a rewrite of the EPUB."""
import io
import unicodedata
import wave
from unittest.mock import Mock

import pytest

from app import media
from app.core.scripture import for_speech, preview_text, references
from app.core.timing import by_pause

GOOGLE = "fr-FR-Wavenet-G"


@pytest.mark.parametrize("source", [
    "Actes 1:4", "ACTES 1 : 4", "Acte 1/4", "Ac. 1.4", "Ac 1, 4", "Actes 1 4",
    "Actes 1 v. 4", "actes 1 verset 4", "Actes\u00a01\u202f：\u202f4",
])
def test_separators(source):
    assert for_speech(f"Lisons {source}.", GOOGLE) == "Lisons Actes un, verset quatre."


@pytest.mark.parametrize("source, expected", [
    ("Actes 1:4-7", "Actes un, versets quatre à sept"),
    ("Actes 1 : 4 – 7", "Actes un, versets quatre à sept"),
    ("Luc 4,18‑19", "Luc quatre, versets dix-huit à dix-neuf"),
    ("Actes 8:5.8", "Actes huit, versets cinq et huit"),
    ("Marc 1,28.33", "Marc un, versets vingt-huit et trente-trois"),
    ("Luc 1:20. 64-66", "Luc un, versets vingt et soixante-quatre à soixante-six"),
    ("Genèse 1 : 12,21,25", "Genèse un, versets douze, vingt et un et vingt-cinq"),
    ("Actes 4:24,30-31", "Actes quatre, versets vingt-quatre et trente à trente et un"),
    ("I Jean 1:4", "Première épître de Jean un, verset quatre"),
    ("II Tim. 3:1–5", "Deuxième épître à Timothée trois, versets un à cinq"),
    ("1Co 13:4-7", "Première épître aux Corinthiens treize, versets quatre à sept"),
    ("1 Samuel 3:3-4.6.8", "Premier livre de Samuel trois, versets trois à quatre, six et huit"),
    ("Is. 2:4", "Isaïe deux, verset quatre"),
    ("I S 2:4", "Premier livre de Samuel deux, verset quatre"),
    ("Ésaïe 53:5", "Ésaïe cinquante-trois, verset cinq"),
    ("Mt 5:3–12; 6:9", "Matthieu cinq, versets trois à douze, chapitre six, verset neuf"),
    ("Jean 3:36–4:2", "Jean trois, verset trente-six, jusqu’au chapitre quatre, verset deux"),
    ("Ps 119:176", "Psaume cent dix-neuf, verset cent soixante-seize"),
    ("Psaume 89:19b", "Psaume quatre-vingt-neuf, verset dix-neuf, partie B"),
    ("Proverbes 7:4-5a", "Proverbes sept, versets quatre à cinq, partie A"),
    ("Philippiens 2 : 13, 1 Timothée 2 : 1",
     "Philippiens deux, verset treize, Première épître à Timothée deux, verset un"),
])
def test_real_citations(source, expected):
    for form in (source, unicodedata.normalize("NFD", source)):
        assert for_speech(f"({form})", GOOGLE) == f"({expected})"
    assert for_speech(expected, GOOGLE) == expected


@pytest.mark.parametrize("source", [
    "Il est 10:30. Page 1/4, total 3,16 €. Chapitre 2.4.", "Rendez-vous à 14:30.",
    "Une fraction 1/4 et un intervalle 4-7.", "Jean 12/04/2025", "Jean 12.04.2025",
    "Marc 12,50 €", "Actes 1\n4", "Actes 1:0", "Luc 1:2020", "Jean 1:45kg",
    "Le texte du paragraphe 3 : 16", "https://exemple.org/Jean3:16", "Les actes 2024.",
])
def test_do_not_guess(source):
    assert for_speech(source, GOOGLE) == source


def test_language_and_excerpt_cut():
    text = "Lisons Actes 1:4-7. Ensuite, Jean 3:16."
    assert preview_text(text, GOOGLE, text.index("-")) == "Lisons"
    assert preview_text(text, GOOGLE, len(text)) == text
    for voice in ["en-US-Wavenet-C", "local-en", "edge-en-US-GuyNeural"]:
        assert for_speech(text, voice) == text
    for voice in ["local-fr", "edge-fr-FR-HenriNeural", "fr-FR-DeniseNeural", GOOGLE]:
        assert "Actes un, versets quatre à sept" in for_speech(text, voice)
    assert [text[r.start:r.end] for r in references(text)] == ["Actes 1:4-7", "Jean 3:16"]


def test_sentence_offsets_remain_in_original_text():
    source = "📖 Voir Jn. 3:16. Relisons ce passage.\n\nLuc 1:20. 64-66"
    spoken = for_speech(source, GOOGLE)
    actual = by_pause(source, 15, [], voice=GOOGLE)["sentences"]
    assert [s["offset"] for s in actual] == [0, source.index("Relisons"), source.index("Luc")]
    assert [s["ms"] for s in actual] == [s["ms"] for s in by_pause(spoken, 15, [])["sentences"]]


def test_french_tts_receives_safe_expansion_before_chunking(monkeypatch):
    monkeypatch.setenv("MODE", "local")
    monkeypatch.setenv("LISEO_WAVENET_PROJECT", "test-reader")
    raw = io.BytesIO()
    with wave.open(raw, "wb") as w:
        w.setparams((1, 2, 24000, 0, "NONE", ""))
        w.writeframes(bytes(4800))
    provider = Mock(return_value=raw.getvalue())
    monkeypatch.setattr(media.google_speech, "synthesize", provider)
    source = "Actes 1:4-7 & <br/>\n" * 150
    assert media.synthesize(source, GOOGLE)
    chunks = [c.args[1] for c in provider.call_args_list]
    assert len(chunks) > 1 and all(len(c.encode()) < 4400 for c in chunks)
    assert "".join(chunks).count("Actes un, versets quatre à sept &amp; &lt;br/&gt;") == 150
    assert "<br/>" not in "".join(chunks)
    monkeypatch.delenv("LISEO_WAVENET_PROJECT")
    monkeypatch.setenv("PERSONAL_EDGE", "1")
    edge = Mock(return_value=b"edge")
    monkeypatch.setattr(media.personal, "synthesize", edge)
    assert media.synthesize("Ac 1:4", "edge-fr-FR-HenriNeural") == b"edge"
    edge.assert_called_once_with("Actes un, verset quatre", "fr-FR-HenriNeural", None)
