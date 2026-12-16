() => {
    // Gradio replaces the list on refresh. Always use the clicked card's ID.
    if (window.queueActionsBound) return;
    window.queueActionsBound = true;
    let sequence = 0;
    document.addEventListener("click", event => {
        const button = event.target.closest("#audio-queue button[data-queue-action]");
        if (!button) return;
        const card = button.closest("[data-job-id]");
        const action = button.dataset.queueAction;
        if (action === "delete") {
            const title = card.querySelector("h3").textContent;
            const message = "Retirer « " + title + " » de la file ?\n\n" +
                "Les chapitres de travail seront supprimés. L’EPUB d’origine et le M4B exporté seront conservés.";
            if (!window.confirm(message)) return;
        }
        const field = document.querySelector("#queue-command textarea, #queue-command input");
        field.value = JSON.stringify([action, card.dataset.jobId, ++sequence]);
        field.dispatchEvent(new Event("input", { bubbles: true }));
    });
}
