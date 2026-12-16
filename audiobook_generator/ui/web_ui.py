from __future__ import annotations

import atexit
import html
import json
import os
from pathlib import Path

import gradio as gr

from audiobook_generator.config.ui_config import UiConfig
from audiobook_generator.preparation.local_translate import OllamaTranslator
from audiobook_generator.preparation.service import PreparationService
from audiobook_generator.queue.models import JobStatus
from audiobook_generator.queue.service import QueueService
from audiobook_generator.ui.icons import BOOK_ICON
from audiobook_generator.ui.preparation_view import (
    preparation_choices,
    render_preparations,
)
from audiobook_generator.ui.queue_view import render_queue, selector_choices
from audiobook_generator.ui.voice_preview import MissingProviderKey, VoicePreview

OPENAI_VOICES = [
    ("Alloy — chaleureuse et équilibrée", "alloy"),
    ("Marin — naturelle et posée", "marin"),
    ("Cedar — grave et calme", "cedar"),
    ("Coral — claire et expressive", "coral"),
    ("Onyx — profonde", "onyx"),
    ("Fable — narrative", "fable"),
    ("Nova — dynamique", "nova"),
    ("Shimmer — douce", "shimmer"),
    ("Ash", "ash"), ("Ballad", "ballad"), ("Echo", "echo"),
    ("Sage", "sage"), ("Verse", "verse"),
]
EDGE_VOICES = [
    ("Henri — français France", "fr-FR-HenriNeural"),
    ("Denise — français France", "fr-FR-DeniseNeural"),
    ("Sylvie — français Canada", "fr-CA-SylvieNeural"),
    ("Antoine — français Canada", "fr-CA-AntoineNeural"),
    ("Guy — anglais US, agréable", "en-US-GuyNeural"),
    ("Jenny — anglais US", "en-US-JennyNeural"),
    ("Aria — anglais US", "en-US-AriaNeural"),
]
OPENAI_KEY_HINT = (
    "OpenAI est payant et nécessite une clé API. "
    "Choisissez Edge (gratuit) pour convertir sans clé."
)


def _refresh(service: QueueService, selected_id=None):
    jobs = service.list_jobs()
    ids = {job.id for job in jobs}
    selection = selected_id if selected_id in ids else (jobs[0].id if jobs else None)
    selected = next((job for job in jobs if job.id == selection), None)
    download = selected.final_path if selected and Path(selected.final_path).is_file() else None
    return (
        render_queue(jobs),
        gr.update(choices=selector_choices(jobs), value=selection),
        gr.update(value=download, visible=bool(download)),
    )


def _provider_options(provider: str):
    paid = provider == "openai"
    voices = OPENAI_VOICES if paid else EDGE_VOICES
    return (
        gr.update(choices=voices, value=voices[0][1]),
        gr.update(visible=paid), gr.update(visible=paid), gr.update(visible=paid),
    )


def _voice_id(provider: str, voice: str) -> str:
    # Gradio can submit the displayed label as a custom value after a selection.
    voices = OPENAI_VOICES if provider == "openai" else EDGE_VOICES
    return dict(voices).get(voice, voice or voices[0][1])


def create_ui(config: UiConfig, service: QueueService | None = None):
    data_dir = Path(os.environ.get("AUDIOBOOK_DATA_DIR", "audiobook_data"))
    service = service or QueueService(data_dir)
    preparation = PreparationService(data_dir)
    previewer = VoicePreview(service.data_dir / "previews")
    css_path = Path(__file__).with_name("styles.css")
    default_destination = os.environ.get(
        "AUDIOBOOK_OUTPUT_DIR", str(Path.home() / "Documents" / "Livres audio")
    )
    destination_label = os.environ.get("AUDIOBOOK_OUTPUT_LABEL", default_destination)
    prepared_destination = str(Path(default_destination) / "Livres EPUB")
    destination_root = Path(default_destination).expanduser().resolve()
    destination_root.mkdir(parents=True, exist_ok=True)
    Path(prepared_destination).mkdir(parents=True, exist_ok=True)

    def destination_display(path: str, label: str) -> str:
        relative = Path(path).resolve().relative_to(destination_root)
        visible_path = Path(destination_label) / relative
        return (
            '<div class="destination-display">'
            f'<span>{html.escape(label)}</span>'
            f'<strong>📁 {html.escape(str(visible_path))}</strong>'
            '</div>'
        )

    def select_destination(choice: str | None, label: str):
        try:
            if not choice:
                raise ValueError("Sélectionnez un dossier dans la liste.")
            folder = Path(choice).resolve()
            if not folder.is_relative_to(destination_root) or not folder.is_dir():
                raise ValueError("Choisissez un dossier dans le répertoire partagé.")
            return str(folder), destination_display(str(folder), label), gr.update(visible=False), ""
        except ValueError as exc:
            return gr.update(), gr.update(), gr.update(visible=True), f"❌ {exc}"

    def folder_choices(current: str):
        return [
            (f"📁 {folder.name}", str(folder.resolve()))
            for folder in sorted(Path(current).iterdir(), key=lambda item: item.name.casefold())
            if folder.is_dir() and folder.resolve().is_relative_to(destination_root)
        ]

    def folder_location(current: str):
        relative = Path(current).resolve().relative_to(destination_root)
        return f"<p class='folder-location'>Dossier affiché : <strong>{html.escape(str(Path(destination_label) / relative))}</strong></p>"

    def folder_navigation(current: str, choice: str | None, direction: str):
        try:
            folder = Path(current).resolve()
            if direction == "up":
                target = folder.parent if folder != destination_root else folder
            else:
                if not choice:
                    raise ValueError("Choisissez un sous-dossier à ouvrir.")
                target = Path(choice).resolve()
                if target.parent != folder:
                    raise ValueError("Ce sous-dossier n’appartient pas au dossier affiché.")
            if not target.is_relative_to(destination_root) or not target.is_dir():
                raise ValueError("Ce dossier n’est pas accessible.")
            return str(target), folder_location(str(target)), gr.update(
                choices=folder_choices(str(target)), value=None
            ), ""
        except (ValueError, OSError) as exc:
            return gr.update(), gr.update(), gr.update(), f"❌ {exc}"

    def folder_picker(label: str, initial_path: str):
        selected = gr.State(initial_path)
        display = gr.HTML(destination_display(initial_path, label))
        browse = gr.Button("Parcourir les dossiers…", elem_classes="folder-browse")
        with gr.Group(visible=False, elem_classes="folder-picker") as panel:
            current = gr.State(initial_path)
            location = gr.HTML(folder_location(initial_path))
            folders = gr.Dropdown(
                choices=folder_choices(initial_path), label="Sous-dossiers",
                info="Choisissez un sous-dossier, puis ouvrez-le.",
                allow_custom_value=False,
            )
            error = gr.Markdown("")
            with gr.Row(elem_classes="action-row"):
                up = gr.Button("Remonter")
                open_folder = gr.Button("Ouvrir le sous-dossier")
            with gr.Row(elem_classes="action-row"):
                confirm = gr.Button("Utiliser le dossier affiché", variant="primary")
                cancel = gr.Button("Annuler")
        browse.click(
            lambda path: (
                gr.update(visible=True), path, folder_location(path),
                gr.update(choices=folder_choices(path), value=None), "",
            ),
            inputs=selected, outputs=[panel, current, location, folders, error],
        )
        up.click(
            lambda path: folder_navigation(path, None, "up"),
            inputs=current, outputs=[current, location, folders, error],
        )
        open_folder.click(
            lambda path, choice: folder_navigation(path, choice, "open"),
            inputs=[current, folders], outputs=[current, location, folders, error],
        )
        confirm.click(
            lambda path: select_destination(path, label),
            inputs=current, outputs=[selected, display, panel, error],
        )
        cancel.click(lambda: gr.update(visible=False), outputs=panel)
        return selected

    def add_books(files, provider, model, voice, max_cost, destination, api_key):
        selection = None
        try:
            if not files:
                raise ValueError("Sélectionnez au moins un fichier EPUB.")
            ceiling = None
            if provider == "openai":
                service.set_openai_api_key(api_key)
                if not service.has_openai_api_key():
                    return OPENAI_KEY_HINT, gr.skip(), *_refresh(service)
                preparation.set_api_key(api_key)
                ceiling = float(max_cost) if max_cost and float(max_cost) > 0 else None
            reused = []
            jobs = service.add_books(
                files, provider=provider, model=model if provider == "openai" else "",
                voice=_voice_id(provider, voice), max_cost=ceiling, destination_dir=destination,
                reused=reused,
            )
            selection = jobs[-1].id
            if any(job.status is JobStatus.PENDING for job in jobs):
                service.start()
            added = len(files) - len(reused)
            message = f"{added} livre(s) ajouté(s)." if added else ""
            if reused:
                message += " Livre déjà dans la file. Aucune conversion en double."
        except Exception as exc:
            message = f"❌ {exc}"
        queue, selector, download = _refresh(service, selection)
        return message, None, queue, selector, download

    def preview_voice(provider, model, voice, api_key):
        try:
            if provider == "openai":
                service.set_openai_api_key(api_key)
                preparation.set_api_key(api_key)
            path = previewer.generate(
                provider, model if provider == "openai" else "", _voice_id(provider, voice),
                api_key=api_key,
            )
            return str(path), "✅ Extrait prêt. Écoutez-le avant de lancer vos livres."
        except MissingProviderKey:
            return None, OPENAI_KEY_HINT
        except Exception as exc:
            return None, f"❌ {exc}"

    def act(command):
        selected_id = None
        try:
            action, selected_id, _ = json.loads(command)
            if not isinstance(selected_id, str) or not selected_id:
                raise ValueError("Sélectionnez un livre dans la file.")
            if action == "pause":
                service.pause(selected_id)
                message = "Arrêt demandé. Les chapitres terminés sont conservés."
            elif action == "resume":
                service.resume(selected_id)
                message = "▶️ Conversion remise dans la file."
            elif action == "retry":
                service.retry(selected_id)
                message = "↻ Nouvel essai lancé avec les chapitres déjà terminés."
            elif action == "delete":
                service.delete(selected_id)
                message = "Livre retiré de la file. Les fichiers exportés sont conservés."
            else:
                raise ValueError("Action inconnue.")
        except KeyError:
            message = "Ce livre a déjà été retiré de la file."
        except Exception as exc:
            message = f"❌ {exc}"
        return message, *_refresh(service, selected_id if isinstance(selected_id, str) else None)

    def remove_duplicates(selected_id):
        if not selected_id:
            return (gr.skip(),) * 4
        try:
            count = service.remove_duplicates()
            message = (
                f"✅ {count} doublon(s) retiré(s) de la file."
                if count else "Aucun doublon en attente ou en pause."
            )
        except Exception as exc:
            message = f"❌ {exc}"
        return message, *_refresh(service, selected_id)

    def refresh_preparations(selected_id=None):
        jobs = preparation.list_jobs()
        ids = {job["id"] for job in jobs}
        selection = selected_id if selected_id in ids else (jobs[0]["id"] if jobs else None)
        selected = next((job for job in jobs if job["id"] == selection), None)
        download = (
            preparation.data_dir / "preparations" / selection / Path(selected["result_path"]).name
            if selected and selected["status"] == "completed" else None
        )
        if download and not download.is_file():
            legacy = preparation.data_dir / "preparations" / selection / "result.epub"
            download = legacy if legacy.is_file() else None
        return (
            render_preparations(jobs, default_destination, destination_label),
            gr.update(choices=preparation_choices(jobs), value=selection),
            gr.update(value=str(download) if download and download.is_file() else None,
                      visible=bool(download and download.is_file())),
        )

    def inspect_preparation(file, kind):
        try:
            if not file:
                raise ValueError("Choisissez d’abord un PDF ou un EPUB.")
            info = preparation.inspect(file, kind)
            if kind == "pdf_to_epub":
                ocr = " Reconnaissance de texte nécessaire sur certaines pages." if info["needs_ocr"] else ""
                message = f"<strong>{html.escape(info['title'])}</strong> · {info['pages']} pages.{ocr}"
            else:
                language_note = (
                    " ⚠ L’EPUB est déclaré en français ; vérifiez son contenu."
                    if info.get("language", "").lower().startswith("fr") else ""
                )
                message = f"<strong>{html.escape(info['title'])}</strong> · {info['characters']:,} caractères. "
                if kind == "translate_en_fr_local":
                    message += (
                        "Traduction sur ce Mac avec Ollama : aucun coût d’API. "
                        "La création audio se règle séparément dans l’onglet Livre audio."
                        + language_note
                    )
                else:
                    message += (
                        f"Coût estimé : environ {info['estimated_usd']:.3f} $ US. "
                        "La facturation réelle peut varier. L’API est facturée séparément de ChatGPT."
                        + language_note
                    )
            preview = html.escape(info.get("preview", "")) or "Aucun extrait disponible."
            return (
                f'<div class="analysis-result"><p>{message}</p><blockquote>{preview}</blockquote></div>',
                {"file": str(file), "kind": kind},
            )
        except Exception as exc:
            return f'<p class="job-error">{html.escape(str(exc))}</p>', None

    def preview_local_translation(file):
        try:
            if not file:
                raise ValueError("Choisissez d’abord un EPUB anglais.")
            info = preparation.inspect(file, "translate_en_fr_local")
            translator = OllamaTranslator()
            translator.check_available()
            source = info["preview"]
            translated = translator.translate([source])[0]
            return (
                '<div class="analysis-result"><p><strong>Extrait original</strong></p>'
                f'<blockquote>{html.escape(source)}</blockquote>'
                '<p><strong>Traduction locale</strong></p>'
                f'<blockquote>{html.escape(translated)}</blockquote></div>'
            )
        except Exception as exc:
            return f'<p class="job-error">{html.escape(str(exc))}</p>'

    def change_preparation_kind(action, engine, file):
        kind = "pdf_to_epub" if action == "pdf_to_epub" else engine
        expected = ".pdf" if kind == "pdf_to_epub" else ".epub"
        file_update = gr.update(value=None) if file and Path(file).suffix.lower() != expected else gr.update()
        return (
            kind,
            gr.update(visible=action != "pdf_to_epub"),
            gr.update(value=False, visible=kind == "translate_en_fr"),
            "<p>Analysez le livre avant de lancer la préparation.</p>",
            None,
            gr.update(visible=kind == "translate_en_fr"),
            file_update,
            gr.update(visible=kind == "translate_en_fr_local"),
            "",
        )

    def add_preparation(file, kind, dest, confirmed, key, analyzed):
        try:
            if not file:
                raise ValueError("Choisissez d’abord un PDF ou un EPUB.")
            if not analyzed or analyzed.get("file") != str(file) or analyzed.get("kind") != kind:
                raise ValueError("Analysez ce livre avant de lancer sa préparation.")
            service.set_openai_api_key(key)
            job = preparation.add(file, kind, dest, confirmed=confirmed, api_key=key)
            notice = f"✅ {job['title']} ajouté à la préparation."
        except Exception as exc:
            notice = f"❌ {exc}"
        return notice, *refresh_preparations()

    def retry_preparation(job_id, key):
        try:
            if not job_id:
                raise ValueError("Choisissez une préparation dans la liste.")
            service.set_openai_api_key(key)
            preparation.retry(job_id, api_key=key)
            notice = "✅ Préparation relancée."
        except Exception as exc:
            notice = f"❌ {exc}"
        return notice, *refresh_preparations(job_id)

    with gr.Blocks(
        analytics_enabled=False,
        title="Mes livres audio",
        css_paths=css_path,
        js=Path(__file__).with_name("queue_actions.js").read_text(encoding="utf-8"),
        fill_width=True,
    ) as ui:
        with gr.Column(elem_classes="app-shell", min_width=0):
            gr.HTML(f"""
            <header class="hero-copy">
              <span class="brand-mark" aria-hidden="true">{BOOK_ICON}</span>
              <div><h1>Mes livres audio</h1>
              <p>Préparez vos livres, choisissez une voix et retrouvez chaque conversion.</p></div>
            </header>
            """)
            with gr.Tabs(elem_classes="book-tabs"):
                with gr.Tab("Livre audio", id="audio"):
                    gr.HTML("""
                    <div class="section-heading"><div><h2>Convertir mes EPUB</h2>
                    <p>Chaque livre devient un M4B avec des repères pour retrouver les chapitres.</p></div></div>
                    """)
                    with gr.Group(elem_classes="panel upload-panel"):
                        gr.HTML("<h3>Déposer mes livres</h3><p>Ajoutez jusqu’à trois EPUB à la fois.</p>")
                        files = gr.File(
                            label="Choisir des fichiers EPUB",
                            file_types=[".epub"], file_count="multiple", type="filepath",
                            elem_classes="upload-field",
                        )
                        add_button = gr.Button("Ajouter à la file et convertir", variant="primary", min_width=210)
                    notice = gr.Markdown("Vos conversions continuent même si vous fermez cette page.", elem_classes="inline-notice")
                    gr.HTML("<div class='section-heading'><div><h2>File d’attente audio</h2><p>Arrêter conserve les chapitres terminés et laisse démarrer le livre suivant. Utilisez Reprendre pour continuer.</p></div></div>")
                    queue_html = gr.HTML(render_queue(service.list_jobs()), elem_id="audio-queue")
                    queue_command = gr.Textbox(elem_id="queue-command", interactive=True, container=False)
                    with gr.Accordion("Options de narration et de destination", open=False, elem_classes="options-panel"):
                        with gr.Row(elem_classes="settings-row"):
                            provider = gr.Dropdown(
                                [("Edge (gratuit)", "edge"), ("OpenAI (payant)", "openai")],
                                value="edge", label="Moteur vocal",
                            )
                            voice = gr.Dropdown(
                                EDGE_VOICES, value=EDGE_VOICES[0][1], label="Voix",
                                allow_custom_value=True,
                            )
                            model = gr.Dropdown(
                                ["gpt-4o-mini-tts", "tts-1-hd", "tts-1"],
                                value="gpt-4o-mini-tts", label="Modèle", visible=False,
                            )
                            max_cost = gr.Number(
                                value=0, minimum=0, label="Plafond par livre (€)", visible=False,
                                info="0 désactive le plafond. Le montant affiché reste une estimation.",
                            )
                        with gr.Row(elem_classes="settings-row"):
                            with gr.Column(min_width=260):
                                destination = folder_picker("Destination du M4B", default_destination)
                            api_key = gr.Textbox(
                                value="", type="password", label="Clé API OpenAI", visible=False,
                                info="Gardée seulement en mémoire jusqu’au redémarrage.",
                            )
                        with gr.Row(elem_classes="action-row"):
                            preview_button = gr.Button("▶ Écouter un extrait", min_width=180)
                        preview_audio = gr.Audio(label="Aperçu de la voix", interactive=False)
                    with gr.Group(elem_classes="panel manage-panel"):
                        gr.HTML("<h3>Télécharger un livre</h3><p>Choisissez une conversion terminée pour télécharger son M4B.</p>")
                        selected_job = gr.Dropdown(
                            choices=selector_choices(service.list_jobs()), label="Livre sélectionné"
                        )
                        duplicates_button = gr.Button(
                            "Retirer les doublons sans progression", elem_classes="dedupe-action"
                        )
                        download = gr.File(label="Télécharger le M4B", interactive=False, visible=False)

                with gr.Tab("Préparer", id="prepare"):
                    gr.HTML("<div class='section-heading'><div><h2>Préparer un livre</h2><p>Transformez un PDF en EPUB ou traduisez un EPUB anglais en français. Le résultat s’ouvre dans Books.</p></div></div>")
                    with gr.Group(elem_classes="panel preparation-panel"):
                        gr.HTML("<h3>Importer un document</h3><p>Glissez un PDF ou un EPUB ici, ou choisissez un fichier.</p>")
                        preparation_file = gr.File(
                            label="Choisir un fichier PDF ou EPUB",
                            file_types=[".pdf", ".epub"], type="filepath",
                            elem_classes="upload-field",
                        )
                        preparation_action = gr.Radio(
                            [("Traduire en français", "translate"),
                             ("Convertir PDF en EPUB", "pdf_to_epub")],
                            value="translate", label="Que voulez-vous faire avec ce livre ?",
                            elem_classes="preparation-choice",
                        )
                        translation_engine = gr.Radio(
                            [("Sur ce Mac · gratuit", "translate_en_fr_local"),
                             ("Avec OpenAI · payant", "translate_en_fr")],
                            value="translate_en_fr_local", label="Comment traduire ?",
                            elem_classes="engine-choice",
                        )
                        preparation_kind = gr.State("translate_en_fr_local")
                        inspect_button = gr.Button("Analyser le livre", variant="primary", elem_classes="inspect-action")
                        analysis_html = gr.HTML("<p>Analysez le livre avant de lancer la préparation.</p>")
                        translation_preview_button = gr.Button(
                            "Tester un extrait en français", visible=True,
                        )
                        translation_preview_html = gr.HTML("")
                        analysis_state = gr.State(None)
                        with gr.Row(elem_classes="settings-row"):
                            with gr.Column(min_width=260):
                                preparation_destination = folder_picker(
                                    "Destination de l’EPUB", prepared_destination
                                )
                            preparation_key = gr.Textbox(
                                value="", type="password", label="Clé API OpenAI pour la traduction",
                                info="Nécessaire ici ou dans .env. Gardée en mémoire seulement.",
                                visible=False,
                            )
                        confirm_translation = gr.Checkbox(
                            value=False,
                            label="J’ai lu l’estimation et j’accepte la facturation API de la traduction.",
                            elem_classes="translation-confirmation",
                            visible=False,
                        )
                        prepare_button = gr.Button("Lancer la préparation", variant="primary", elem_classes="prepare-action")
                    preparation_notice = gr.Markdown("Un livre est préparé à la fois. Actualiser la page ne l’arrête pas.", elem_classes="inline-notice")
                    gr.HTML("<div class='section-heading'><div><h2>File de traitement</h2><p>Retrouvez les préparations en cours et les EPUB prêts à ouvrir.</p></div></div>")
                    preparation_queue = gr.HTML(render_preparations(
                        preparation.list_jobs(), default_destination, destination_label
                    ))
                    with gr.Group(elem_classes="panel"):
                        preparation_selected = gr.Dropdown(
                            choices=preparation_choices(preparation.list_jobs()),
                            label="Livre sélectionné",
                        )
                        preparation_retry = gr.Button("Réessayer")
                        preparation_download = gr.File(
                            label="Télécharger l’EPUB", interactive=False, visible=False,
                        )
                    gr.Markdown("Les PDF complexes peuvent perdre leur mise en page et leurs images. Les pages scannées nécessitent Tesseract. Vérifiez quelques pages dans Books avant de lancer l’audio.")

            gr.HTML("""
            <footer class="app-footer">
              <p>Un livre est traité à la fois dans chaque file. Les résultats restent dans la destination choisie.</p>
            </footer>
            """)

        provider.change(_provider_options, provider, [voice, model, max_cost, api_key])
        preview_button.click(
            preview_voice, [provider, model, voice, api_key], [preview_audio, notice]
        )
        add_button.click(
            add_books,
            [files, provider, model, voice, max_cost, destination, api_key],
            [notice, files, queue_html, selected_job, download],
        )
        queue_command.input(
            act, queue_command,
            [notice, queue_html, selected_job, download],
            trigger_mode="multiple", concurrency_limit=1, show_progress="hidden",
        )
        selected_job.input(lambda job_id: _refresh(service, job_id)[2], selected_job, download)
        duplicates_button.click(
            remove_duplicates, selected_job,
            [notice, queue_html, selected_job, download],
            js="""id => [window.confirm("Retirer tous les doublons en attente ou en pause sans chapitre terminé ? Les M4B exportés seront conservés.") ? id : null]""",
        )
        for choice in (preparation_action, translation_engine):
            choice.input(
                change_preparation_kind,
                [preparation_action, translation_engine, preparation_file],
                [preparation_kind, translation_engine, confirm_translation,
                 analysis_html, analysis_state, preparation_key, preparation_file,
                 translation_preview_button, translation_preview_html],
            )
        preparation_file.change(
            lambda: ("<p>Analysez le livre avant de lancer la préparation.</p>",
                     gr.update(value=False), None, ""),
            outputs=[analysis_html, confirm_translation, analysis_state,
                     translation_preview_html],
        )
        inspect_button.click(
            inspect_preparation, [preparation_file, preparation_kind],
            [analysis_html, analysis_state],
        )
        translation_preview_button.click(
            preview_local_translation, preparation_file, translation_preview_html,
        )
        prepare_button.click(
            add_preparation,
            [preparation_file, preparation_kind, preparation_destination,
             confirm_translation, preparation_key, analysis_state],
            [preparation_notice, preparation_queue, preparation_selected,
             preparation_download],
        )
        preparation_retry.click(
            retry_preparation, [preparation_selected, preparation_key],
            [preparation_notice, preparation_queue, preparation_selected,
             preparation_download],
        )
        preparation_selected.change(
            lambda job_id: refresh_preparations(job_id)[2],
            preparation_selected, preparation_download,
        )
        timer = gr.Timer(2.0)
        timer.tick(lambda job_id: _refresh(service, job_id), selected_job,
                   [queue_html, selected_job, download], show_progress="hidden")
        timer.tick(
            lambda job_id: refresh_preparations(job_id), preparation_selected,
            [preparation_queue, preparation_selected, preparation_download],
        )

    ui.queue(default_concurrency_limit=4)
    ui.queue_service = service
    ui.preparation_service = preparation
    atexit.register(service.close)
    atexit.register(preparation.close)
    return ui


def host_ui(config: UiConfig):
    ui = create_ui(config)
    output_dir = Path(
        os.environ.get(
            "AUDIOBOOK_OUTPUT_DIR", str(Path.home() / "Documents" / "Livres audio")
        )
    )
    ui.launch(
        server_name=config.host,
        server_port=config.port,
        allowed_paths=[str(ui.queue_service.data_dir.resolve()), str(output_dir.resolve())],
    )
