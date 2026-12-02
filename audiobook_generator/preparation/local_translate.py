from __future__ import annotations

import os
import time

import requests

from audiobook_generator.preparation.translate_epub import TranslationError

DEFAULT_MODEL = "aya-expanse:8b"


class OllamaTranslator:
    """English to French translation through Ollama on the user's computer."""

    batch_size = 1  # Report progress after each local inference.

    def __init__(self, base_url: str | None = None, model: str | None = None):
        self.base_url = (base_url or os.environ.get("OLLAMA_BASE_URL", "http://127.0.0.1:11434")).rstrip("/")
        self.model = model or os.environ.get("OLLAMA_MODEL", DEFAULT_MODEL)
        self.session = requests.Session()

    def check_available(self):
        try:
            response = self.session.get(f"{self.base_url}/api/tags", timeout=5)
            response.raise_for_status()
            models = {item.get("name") for item in response.json().get("models", [])}
        except (requests.RequestException, ValueError) as exc:
            raise TranslationError(
                "Ollama est inaccessible. Démarrez-le sur ce Mac avec « brew services start ollama »."
            ) from exc
        if self.model not in models:
            raise TranslationError(
                f"Le modèle {self.model} est absent. Installez-le avec « ollama pull {self.model} »."
            )

    def translate(self, texts: list[str]) -> list[str]:
        results = []
        for original in texts:
            if not original.strip():
                results.append(original)
                continue
            for attempt in range(3):
                try:
                    response = self.session.post(
                        f"{self.base_url}/api/chat",
                        json={
                            "model": self.model,
                            "stream": False,
                            "think": False,
                            "messages": [
                                {"role": "system", "content": (
                                    "Traduis l'anglais en français naturel contemporain. "
                                    "Pour les habitudes du passé, utilise l'imparfait ; pour les actions terminées, "
                                    "le passé composé. Évite les calques et le passé simple. "
                                    "Respecte les élisions françaises comme m'attirait. "
                                    "Préserve intégralement le sens, les noms propres, les chiffres et les citations. "
                                    "Ne résume pas. Réponds uniquement par la traduction."
                                )},
                                {"role": "user", "content": original},
                            ],
                            "options": {"temperature": 0},
                        },
                        timeout=(10, 300),
                    )
                    response.raise_for_status()
                    translated = response.json().get("message", {}).get("content", "").strip()
                    if not translated:
                        raise TranslationError("Ollama a renvoyé une traduction vide.")
                    results.append(translated)
                    break
                except (requests.RequestException, ValueError, TranslationError) as exc:
                    if attempt == 2:
                        raise TranslationError(f"Erreur de traduction locale avec Ollama : {exc}") from exc
                    time.sleep(2 ** attempt)
        return results
