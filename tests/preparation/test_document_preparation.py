import shutil
from pathlib import Path

import ebooklib
import pymupdf
import pytest
from ebooklib import epub
from lxml import etree

from audiobook_generator.preparation.pdf_to_epub import (
    PdfConversionError,
    convert_pdf,
    inspect_pdf,
)
from audiobook_generator.preparation.service import PreparationService
from audiobook_generator.preparation.local_translate import OllamaTranslator
from audiobook_generator.preparation.translate_epub import inspect_epub, translate_epub
from audiobook_generator.ui.preparation_view import render_preparations


def make_pdf(path: Path):
    pdf = pymupdf.open()
    for number in range(2):
        page = pdf.new_page()
        page.insert_text((50, 70), f"Chapter {number + 1}\nThis is a real paragraph of English text that should be present in the converted EPUB.")
    pdf.set_metadata({"title": "A sample book", "author": "Example Writer"})
    pdf.save(path)


def make_epub(path: Path):
    book = epub.EpubBook()
    book.set_identifier("test-english-book")
    book.set_title("A Sample Book")
    book.set_language("en")
    chapter = epub.EpubHtml(title="First Chapter", file_name="first.xhtml", lang="en")
    chapter.content = "<html xmlns='http://www.w3.org/1999/xhtml'><head><title>First Chapter</title></head><body><h1 id='start'>First Chapter</h1><p>Hello <em>dear</em> reader. This sentence has enough words to translate.</p><a href='#start'>Go back</a></body></html>"
    book.add_item(chapter)
    book.toc = [epub.Link("first.xhtml#start", "First Chapter", "first")]
    book.spine = ["nav", chapter]
    book.add_item(epub.EpubNav())
    book.add_item(epub.EpubNcx())
    epub.write_epub(path, book)


class FakeTranslator:
    def __init__(self):
        self.calls = 0

    def translate(self, texts):
        self.calls += 1
        return [f"FR {text}" for text in texts]


def test_pdf_to_epub_has_text_and_navigation(tmp_path):
    source = tmp_path / "source.pdf"
    target = tmp_path / "A sample book.epub"
    make_pdf(source)
    assert inspect_pdf(source)["pages"] == 2
    convert_pdf(source, target)
    book = epub.read_epub(target)
    assert len(book.toc) == 1
    assert book.get_metadata("DC", "title")[0][0] == "A sample book"
    documents = list(book.get_items_of_type(ebooklib.ITEM_DOCUMENT))
    assert any(b"real paragraph" in item.get_content() for item in documents)
    assert target.is_file() and target.stat().st_size > 0


def test_pdf_without_outline_uses_printed_chapter_titles_for_navigation(tmp_path):
    source = tmp_path / "printed-titles.pdf"
    target = tmp_path / "printed-titles.epub"
    pdf = pymupdf.open()
    for marker, title in [("PREFACE", ""), ("CODE 1", "THE CODE OF MUSIC")]:
        page = pdf.new_page()
        page.insert_text((50, 70), marker)
        if title:
            page.insert_text((50, 95), title)
        page.insert_text((50, 125), "A full paragraph of readable content belongs to this chapter and should remain in the book.")
    pdf.save(source)
    convert_pdf(source, target)
    book = epub.read_epub(target)
    assert [entry.title for entry in book.toc] == ["PREFACE", "CODE 1 — THE CODE OF MUSIC"]
    chapter = book.get_item_with_href("section_0001.xhtml")
    root = etree.fromstring(chapter.get_content())
    assert root.xpath("//*[local-name()='h2' and @id='printed-section-2']")
    assert b"full paragraph of readable content" in chapter.get_content()


def test_scanned_pdf_reports_ocr_requirement(tmp_path, monkeypatch):
    source = tmp_path / "scan.pdf"
    pdf = pymupdf.open()
    page = pdf.new_page()
    picture = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 100, 100), 0)
    picture.clear_with(255)
    page.insert_image(pymupdf.Rect(40, 40, 140, 140), stream=picture.tobytes("png"))
    pdf.save(source)
    monkeypatch.setattr("audiobook_generator.preparation.pdf_to_epub.shutil.which", lambda _: None)
    with pytest.raises(PdfConversionError, match="Tesseract"):
        convert_pdf(source, tmp_path / "result.epub")


def test_epub_translation_preserves_anchor_and_resumes_from_checkpoint(tmp_path):
    source = tmp_path / "source.epub"
    target = tmp_path / "french.epub"
    make_epub(source)
    info = inspect_epub(source)
    assert info["characters"] > 30
    fake = FakeTranslator()
    translate_epub(source, target, translator=fake, checkpoint_dir=tmp_path / "checkpoints")
    first_calls = fake.calls
    book = epub.read_epub(target)
    assert book.get_metadata("DC", "language")[0][0] == "fr"
    assert book.get_metadata("DC", "title")[0][0] == "FR A Sample Book"
    assert book.toc[0].title == "FR First Chapter"
    chapter = book.get_item_with_href("first.xhtml")
    root = etree.fromstring(chapter.get_content())
    assert root.xpath("//*[@id='start']")
    assert root.xpath("//*[@href='#start']")
    assert b"FR Hello" in chapter.get_content()
    translate_epub(source, target, translator=fake, checkpoint_dir=tmp_path / "checkpoints")
    assert fake.calls == first_calls + 2  # title and TOC still need translation


def test_translation_preview_prefers_reading_text_over_front_matter(tmp_path):
    source = tmp_path / "front-matter.epub"
    book = epub.EpubBook()
    book.set_identifier("preview-book")
    book.set_title("Preview Book")
    book.set_language("en")
    chapter = epub.EpubHtml(title="Preface", file_name="preface.xhtml", lang="en")
    chapter.content = (
        "<html xmlns='http://www.w3.org/1999/xhtml'><body>"
        "<p>This book may not be reproduced in any form without written permission from the author or publisher.</p>"
        "<h1>PREFACE</h1><p>As a young child, I listened to stories about people who travelled far "
        "from home, and I wondered what they learned along the way.</p></body></html>"
    )
    book.add_item(chapter)
    book.spine = ["nav", chapter]
    book.add_item(epub.EpubNav())
    epub.write_epub(source, book)
    assert inspect_epub(source)["preview"].startswith("As a young child")


def test_pdf_derived_epub_translation_rejoins_sentence_across_pages(tmp_path):
    source = tmp_path / "pdf-derived.epub"
    target = tmp_path / "translated.epub"
    book = epub.EpubBook()
    book.set_identifier("pdf-to-epub:sample:123")
    book.set_title("Sample")
    book.set_language("en")
    chapter = epub.EpubHtml(title="Chapter", file_name="chapter.xhtml", lang="en")
    chapter.content = (
        "<html xmlns='http://www.w3.org/1999/xhtml'><body><h1>Chapter</h1>"
        "<p>He described the disease as a living</p><p>v</p>"
        "<p>evil spirit. The story continued with more detail on the next page.</p>"
        "</body></html>"
    )
    book.add_item(chapter)
    book.toc = [chapter]
    book.spine = ["nav", chapter]
    book.add_item(epub.EpubNav())
    epub.write_epub(source, book)
    translate_epub(source, target, translator=FakeTranslator())
    translated = epub.read_epub(target, {"ignore_ncx": True}).get_item_with_href("chapter.xhtml")
    root = etree.fromstring(translated.get_content())
    paragraphs = root.xpath("//*[local-name()='body']/*[local-name()='p']")
    assert len(paragraphs) == 1
    assert paragraphs[0].text.startswith("FR He described the disease as a living evil spirit.")
    assert " v " not in paragraphs[0].text


def test_translation_keeps_short_printed_section_markers(tmp_path):
    source = tmp_path / "markers.epub"
    target = tmp_path / "french.epub"
    book = epub.EpubBook()
    book.set_identifier("markers")
    book.set_title("Markers")
    book.set_language("en")
    chapter = epub.EpubHtml(title="Markers", file_name="markers.xhtml", lang="en")
    chapter.content = (
        "<html xmlns='http://www.w3.org/1999/xhtml'><body>"
        "<p>PROLOGUE</p><p>CODE 6</p>"
        "<p>This real paragraph contains enough English words to be translated.</p>"
        "</body></html>"
    )
    book.add_item(chapter)
    book.spine = ["nav", chapter]
    book.add_item(epub.EpubNav())
    epub.write_epub(source, book)
    translate_epub(source, target, translator=FakeTranslator())
    result = epub.read_epub(target, {"ignore_ncx": True}).get_item_with_href("markers.xhtml")
    root = etree.fromstring(result.get_content())
    assert [node.text for node in root.xpath("//*[local-name()='p']")] == [
        "PROLOGUE", "CODE 6", "FR This real paragraph contains enough English words to be translated."
    ]


def test_preparation_queue_persists_and_never_saves_api_key(tmp_path, monkeypatch):
    source = tmp_path / "source.epub"
    make_epub(source)
    service = PreparationService(tmp_path / "data")
    monkeypatch.setattr(service, "start", lambda: None)
    job = service.add(source, "translate_en_fr", tmp_path / "exports", confirmed=True, api_key="private-test-key")
    assert service.list_jobs()[0]["id"] == job["id"]
    assert "private-test-key" not in service.database.read_bytes().decode(errors="ignore")
    assert job["title"] in Path(job["result_path"]).parent.name.replace("_", " ")
    assert render_preparations(service.list_jobs()).count("source.epub") == 0
    service._update(job["id"], status="running")
    reopened = PreparationService(tmp_path / "data")
    assert reopened.list_jobs()[0]["status"] == "paused"


def test_pdf_job_finishes_in_named_folder_with_named_download(tmp_path, monkeypatch):
    source = tmp_path / "source.pdf"
    make_pdf(source)
    service = PreparationService(tmp_path / "data")
    monkeypatch.setattr(service, "start", lambda: None)
    job = service.add(source, "pdf_to_epub", tmp_path / "exports")
    assert service.run_next()
    finished = service.list_jobs()[0]
    assert finished["status"] == "completed"
    assert finished["progress"] == 1.0
    assert Path(finished["result_path"]).is_file()
    assert Path(finished["result_path"]).name == "A_sample_book.epub"
    assert (service.data_dir / "preparations" / job["id"] / "A_sample_book.epub").is_file()
    card = render_preparations([finished], str(tmp_path / "exports"), "/Users/reader/Documents")
    assert "/Users/reader/Documents/A_sample_book-" in card
    assert str(tmp_path / "exports") not in card


def test_translation_job_uses_memory_key_and_completes_without_browser(tmp_path, monkeypatch):
    source = tmp_path / "source.epub"
    make_epub(source)
    service = PreparationService(tmp_path / "data")
    monkeypatch.setattr(service, "start", lambda: None)
    used = {}

    def fake_translate(path, destination, api_key, progress, checkpoint_dir):
        used["key"] = api_key
        shutil.copy2(path, destination)
        progress(1, 1)

    monkeypatch.setattr("audiobook_generator.preparation.service.translate_epub", fake_translate)
    job = service.add(source, "translate_en_fr", tmp_path / "exports", confirmed=True, api_key="memory-only-key")
    assert service.run_next()
    assert used["key"] == "memory-only-key"
    assert service.list_jobs()[0]["status"] == "completed"
    assert Path(job["result_path"]).is_file()
    assert "memory-only-key" not in service.database.read_bytes().decode(errors="ignore")


def test_local_translation_job_needs_no_api_key(tmp_path, monkeypatch):
    source = tmp_path / "source.epub"
    make_epub(source)
    service = PreparationService(tmp_path / "data")
    monkeypatch.setattr(service, "start", lambda: None)
    monkeypatch.setattr(OllamaTranslator, "check_available", lambda self: None)
    used = {}

    def fake_translate(path, destination, api_key="", progress=None, checkpoint_dir=None, translator=None):
        used["translator"] = translator
        used["api_key"] = api_key
        shutil.copy2(path, destination)
        progress(1, 1)

    monkeypatch.setattr("audiobook_generator.preparation.service.translate_epub", fake_translate)
    job = service.add(source, "translate_en_fr_local", tmp_path / "exports")
    assert job["estimated_usd"] == 0
    assert service.run_next()
    assert isinstance(used["translator"], OllamaTranslator)
    assert used["api_key"] == ""
    assert service.list_jobs()[0]["status"] == "completed"
    assert "locale" in render_preparations(service.list_jobs())


def test_ollama_translator_keeps_segment_order_and_rejects_empty_response(monkeypatch):
    class FakeResponse:
        def __init__(self, content):
            self.content = content

        def raise_for_status(self):
            pass

        def json(self):
            return {"message": {"content": self.content}}

    translator = OllamaTranslator(base_url="http://127.0.0.1:11434")
    replies = iter(["Bonjour.", "Bon lecteur."])
    monkeypatch.setattr(translator.session, "post", lambda *a, **k: FakeResponse(next(replies)))
    assert translator.translate(["Hello.", "Dear reader."]) == ["Bonjour.", "Bon lecteur."]

    monkeypatch.setattr(translator.session, "post", lambda *a, **k: FakeResponse(""))
    monkeypatch.setattr("audiobook_generator.preparation.local_translate.time.sleep", lambda _: None)
    with pytest.raises(ValueError, match="traduction vide"):
        translator.translate(["Hello."])


def test_local_translation_explains_missing_model(monkeypatch):
    class FakeResponse:
        def raise_for_status(self):
            pass

        def json(self):
            return {"models": []}

    translator = OllamaTranslator()
    monkeypatch.setattr(translator.session, "get", lambda *a, **k: FakeResponse())
    with pytest.raises(ValueError, match="ollama pull aya-expanse:8b"):
        translator.check_available()
