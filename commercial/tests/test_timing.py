import pytest

from app.core.timing import by_pause, by_word, estimate, starts


def test_sentences_preserve_titles_quoted_punctuation_and_unicode_offsets():
    text = "Chapitre 1\n\nLa mer 🌊\n\n1. M. Paul dit « Bien ! ». Nous partons à 9.30.\n\nFin"
    expected = ["Chapitre 1", "La mer", "1. M.", "Nous", "Fin"]
    assert list(starts(text)) == [text.index(s) for s in expected]
    data = estimate(text, 14)
    assert data["method"] == "estimated"
    assert data["sentences"][0] == {"offset": 0, "ms": 0}
    assert data["sentences"][-1]["ms"] < 14000


def test_pause_matching_skips_breaths_and_recovers_missing_gap():
    text = "La mer est calme. Les flots bleus. Le vent se lève. Tout est calme."
    result = by_pause(text, 8, [(625, 170), (2100, 390), (6070, 420)])
    a, b, c, d = [p["ms"] for p in result["sentences"]]
    assert (a, b, d) == (0, 2100, 6070)
    assert b < c < d
    assert result["method"] == "pauses"
    assert by_pause(text, 8, []) == estimate(text, 8)


def test_alignment_uses_spoken_words_but_returns_only_positions():
    text = "Île déserte. Une lueur apparaît au loin."
    heard = [dict(word=w, start=ms/1000) for w, ms in zip(
        "Ile déserte Une lumière apparaît au loin".split(), (0, 900, 1600, 2050, 2350, 2900, 3000))]
    result = by_word(text, 4, [(1850, 370)], heard)
    assert result["method"] == "words"
    assert result["sentences"][1] == dict(ms=1850, offset=text.index("Une"))
    assert result["words"][-1] == dict(ms=3000, offset=text.index("loin"))
    assert "déserte" not in str(result) and "lumière" not in str(result)
    with pytest.raises(ValueError):
        by_word(text, 4, [], [dict(word="différent", start=0)])
