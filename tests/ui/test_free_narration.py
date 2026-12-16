"""Regression coverage for the personal converter. Never submit text to a speech provider."""
from pathlib import Path
from types import SimpleNamespace

import pytest

from audiobook_generator.queue.models import JobStatus
from audiobook_generator.queue.service import QueueService
from audiobook_generator.ui.queue_view import render_queue
from audiobook_generator.ui.web_ui import _provider_options, _voice_id, create_ui


def test_engine_change_uses_french_edge_and_canonical_ids():
    for provider, voice, paid in (("openai", "alloy", True), ("edge", "fr-FR-HenriNeural", False)):
        choice, *controls = _provider_options(provider)
        assert choice["value"] == voice
        assert [control["visible"] for control in controls] == [paid] * 3
        assert _voice_id(provider, choice["choices"][0][0]) == voice
        assert _voice_id(provider, "") == voice
    assert _voice_id("edge", "en-US-GuyNeural") == "en-US-GuyNeural"


@pytest.fixture
def converter(tmp_path, monkeypatch):
    monkeypatch.setenv("AUDIOBOOK_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AUDIOBOOK_OUTPUT_DIR", str(tmp_path / "exports"))
    monkeypatch.setenv("GRADIO_ANALYTICS_ENABLED", "False")
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    service = QueueService(tmp_path / "data")
    monkeypatch.setattr(service.runner, "start", lambda: None)
    ui = create_ui(SimpleNamespace(host="127.0.0.1", port=0), service)
    try:
        yield ui, service
    finally:
        ui.close()
        ui.preparation_service.close()
        service.close()


def test_default_does_not_depend_on_credentials(converter):
    ui, service = converter
    assert not service.has_openai_api_key()
    service.set_openai_api_key("test-only")
    assert service.has_openai_api_key()
    fields = {c["props"].get("label"): c["props"] for c in ui.config["components"]}
    assert fields["Moteur vocal"]["value"] == "edge"
    assert fields["Voix"]["value"] == "fr-FR-HenriNeural"
    for label in ("Modèle", "Clé API OpenAI", "Plafond par livre (€)"):
        assert not fields[label]["visible"]


def test_free_upload_and_paid_validation_in_browser(converter):
    playwright = pytest.importorskip("playwright.sync_api")
    chrome = Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")
    if not chrome.exists():
        pytest.skip("This smoke test uses desktop Chrome")
    ui, service = converter
    _, url, _ = ui.launch(server_name="127.0.0.1", prevent_thread_lock=True, quiet=True)
    with playwright.sync_playwright() as driver:
        browser = driver.chromium.launch(executable_path=str(chrome), headless=True)
        page = browser.new_page(viewport={"width": 320, "height": 640})
        page.set_default_timeout(12000)
        page.goto(url, wait_until="domcontentloaded")
        page.get_by_text("Options de narration et de destination", exact=True).click()
        provider = page.get_by_label("Moteur vocal", exact=True)
        voice = page.get_by_label("Voix", exact=True)
        add = page.get_by_role("button", name="Ajouter à la file et convertir")
        key = page.locator("input[type=password]").first
        expect = playwright.expect
        expect(provider).to_have_value("Edge (gratuit)")
        expect(voice).to_have_value("Henri — français France")
        expect(key).not_to_be_visible()

        def verify_layout():
            for width, height in [(320, 640), (390, 844), (600, 900), (1024, 1366),
                                  (844, 390), (1366, 1024)]:
                page.set_viewport_size({"width": width, "height": height})
                for scale in (1, 1.3):
                    page.evaluate("""s => {
                      document.documentElement.style.fontSize = (16*s)+'px';
                      document.body.style.paddingBottom = '26px';
                      document.body.style.paddingTop = '18px';
                    }""", scale)
                    assert page.evaluate("document.body.scrollWidth <= innerWidth")
                    for control in (provider, voice, add):
                        control.evaluate("el => el.scrollIntoView({block:'center'})")
                        expect(control).to_be_in_viewport()
                        box = control.bounding_box()
                        assert box["height"] >= 48 and box["x"] >= 0
                        assert box["x"] + box["width"] <= width + 1
                    assert add.evaluate("el => el.scrollHeight <= el.clientHeight + 1")

        verify_layout()
        provider.click()
        page.get_by_role("option", name="OpenAI (payant)").click()
        expect(voice).to_have_value("Alloy — chaleureuse et équilibrée")
        expect(key).to_be_visible()
        page.set_viewport_size({"width": 320, "height": 400})
        key.focus()
        expect(key).to_be_in_viewport()
        sample = Path("examples/The_Life_and_Adventures_of_Robinson_Crusoe.epub")
        page.locator("input[type=file]").first.set_input_files(sample)
        page.get_by_text(sample.name, exact=False).first.wait_for()
        add.click()
        hint = page.get_by_text("OpenAI est payant et nécessite une clé API.", exact=False)
        expect(hint).to_be_visible()
        assert service.list_jobs() == []
        verify_layout()
        provider.click()
        page.get_by_role("option", name="Edge (gratuit)").click()
        expect(voice).to_have_value("Henri — français France")
        expect(key).not_to_be_visible()
        add.click()
        expect(page.get_by_text("Edge gratuit · 0 €", exact=True)).to_be_visible(timeout=16000)
        job, = service.list_jobs()
        assert job.status is JobStatus.PENDING
        assert (job.provider, job.voice, job.model) == ("edge", "fr-FR-HenriNeural", "")
        assert job.analysis.estimated_cost == 0
        assert "Edge gratuit · 0 €" in render_queue([job])
        browser.close()
