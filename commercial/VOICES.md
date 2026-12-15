# Essai de narration en français

Depuis `commercial/`, lancez `.venv/bin/python -m app.voice_trial data/ecoute` pour afficher le texte original de l’essai, sans appel réseau. Les extraits de la bibliothèque utilisent quant à eux le début du chapitre sélectionné.

Le lanceur personnel active Henri, Denise et Guy avec `edge-tts` et une connexion Internet. L’extrait ou le texte sélectionné quitte l’ordinateur. Le texte et les pistes restent disponibles dans la bibliothèque locale. Le service peut refuser une demande. L’application signale alors l’échec sans changer la voix de son propre chef. Le déploiement commercial ne charge jamais cette dépendance et refuse les identifiants Edge, même avec la variable personnelle activée.

En mode hors ligne, le serveur utilise les voix installées de macOS (`say`, Thomas et Samantha) ou `espeak-ng` ou `espeak` sous Linux. Il encode les chapitres en MP3 mono à 24 kHz et 64 kbit/s avec le binaire de `imageio-ffmpeg`. Les fichiers restent dans `DATA_DIR/objects`, par défaut `data/objects`. Ces voix servent aux essais techniques. Avant la diffusion commerciale, vérifiez les droits sur les voix et les obligations de redistribution des binaires.

## Comparer quatre voix à l’aveugle

1. Configurez les secrets côté serveur. `MODE=cloud` utilise les identifiants Google par défaut, par exemple via `GOOGLE_APPLICATION_CREDENTIALS`, et l’API Text-to-Speech activée. La sélection comporte [WaveNet F et G en français et C et D en anglais](https://docs.cloud.google.com/text-to-speech/docs/list-voices-and-types) sur le [point de terminaison européen](https://docs.cloud.google.com/text-to-speech/docs/endpoints).
2. Ajoutez `AZURE_SPEECH_KEY` pour [Henri et Denise](https://learn.microsoft.com/fr-fr/azure/ai-services/speech-service/language-support). La [région Speech](https://learn.microsoft.com/fr-fr/azure/ai-services/speech-service/rest-text-to-speech) par défaut est `francecentral`. La variable `AZURE_SPEECH_REGION` accepte aussi `westeurope`, `northeurope` et `germanywestcentral`.
3. La commande `.venv/bin/python -m app.voice_trial --paid data/ecoute` **effectue quatre synthèses potentiellement facturées** du même passage français et exige un dossier cible inexistant. Elle n’utilise aucun livre importé. Conservez `resultats.json` à part.
4. Faites écouter seulement A, B, C et D dans un ordre différent à chaque personne, au même volume. Notez sur cinq la diction, le naturel, les dialogues, les pauses et le confort. Demandez ensuite quelle voix la personne garderait pendant une heure. Ouvrez la correspondance après le recueil des notes.

Le moteur envoie le texte échappé par blocs avec des pauses SSML. Il reconstitue un seul MP3 par chapitre. Le test automatisé simule les services distants et ne mesure aucune préférence réelle. Les livres chiffrés sont refusés, y compris les EPUB signalant seulement une obfuscation de polices. Les sections dépassant 60 000 caractères sont réparties sur plusieurs pistes.

Pour le stockage distant, utilisez un compartiment R2 privé en [juridiction UE](https://developers.cloudflare.com/r2/reference/data-location/) avec `R2_ACCOUNT_ID`, `R2_BUCKET`, `R2_ACCESS_KEY_ID` et `R2_SECRET_ACCESS_KEY`. Restreignez les droits au compartiment concerné et désactivez tout accès public. La suppression retire les objets actifs du préfixe du livre. Elle ne garantit pas l’effacement physique de sauvegardes éventuelles.
