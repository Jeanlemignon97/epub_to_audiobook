# Essai de narration en français

Depuis `commercial/`, lancez `.venv/bin/python -m app.voice_trial data/ecoute` pour afficher le texte original de l’essai, sans appel réseau. Les extraits de la bibliothèque utilisent quant à eux le début du chapitre sélectionné.

Le lanceur personnel active Henri, Denise et Guy avec `edge-tts` et une connexion Internet. L’extrait ou le texte sélectionné quitte l’ordinateur. Le texte et les pistes restent disponibles dans la bibliothèque locale. Le service peut refuser une demande. L’application signale alors l’échec sans changer la voix de son propre chef. Le déploiement commercial ne charge jamais cette dépendance et refuse les identifiants Edge, même avec la variable personnelle activée.

En mode hors ligne, le serveur utilise les voix installées de macOS (`say`, Thomas et Samantha) ou `espeak-ng` ou `espeak` sous Linux. Il encode les chapitres en MP3 mono à 24 kHz et 64 kbit/s avec le binaire de `imageio-ffmpeg`. Les fichiers restent dans `DATA_DIR/objects`, par défaut `data/objects`. Ces voix servent aux essais techniques. Avant la diffusion commerciale, vérifiez les droits sur les voix et les obligations de redistribution des binaires.

## Choix pour la bêta commerciale

**Google WaveNet G est la voix française d’Essentiel.** Les voix C et D sont incluses en anglais. La bêta hébergée fonctionne avec les identifiants Google du serveur. WaveNet F reste écartée. Chirp 3 HD Charon reste réservée aux comparaisons internes. Les textes des extraits sont limités à 430 caractères. Un compte peut demander 10 nouveaux extraits par heure et 30 sur 30 jours glissants. Les répétitions avec la même clé dans les 24 heures ne consomment aucun extrait supplémentaire.

**Le [pack Azure](BILLING.md#pack-azure) est facultatif.** Il comprend Henri et Denise en français, Guy et Jenny en anglais. Vérifier l’offre payante de la ressource avant tout usage commercial. Microsoft [réserve l’autorisation commerciale des sorties des voix neuronales prédéfinies aux clients du niveau payant](https://www.microsoft.com/licensing/terms/product/MicrosoftAzure/all). La réécoute des pistes existantes nécessite seulement un abonnement actif.

Pour 400 000 caractères effectivement facturés après épuisement des volumes gratuits, le [tarif Google](https://cloud.google.com/text-to-speech/pricing?hl=fr) donne 1,60 $ pour WaveNet et 12 $ pour Chirp 3 HD. Les balises de pause et les nouvelles requêtes peuvent augmenter le nombre de caractères facturés.

## Comparer deux ou quatre voix à l’aveugle

1. Configurez les secrets côté serveur. `MODE=cloud` utilise les identifiants Google par défaut, par exemple via `GOOGLE_APPLICATION_CREDENTIALS`, et l’API Text-to-Speech activée. La sélection comporte [WaveNet G en français, C et D en anglais et Charon pour la comparaison](https://docs.cloud.google.com/text-to-speech/docs/list-voices-and-types) sur le [point de terminaison européen](https://docs.cloud.google.com/text-to-speech/docs/endpoints).
2. Pour une comparaison à quatre voix, ajoutez `AZURE_SPEECH_KEY` pour [Henri et Denise](https://learn.microsoft.com/fr-fr/azure/ai-services/speech-service/language-support). La [région Speech](https://learn.microsoft.com/fr-fr/azure/ai-services/speech-service/rest-text-to-speech) par défaut est `francecentral`. La variable `AZURE_SPEECH_REGION` accepte aussi `westeurope`, `northeurope` et `germanywestcentral`.
3. La commande `.venv/bin/python -m app.voice_trial --paid data/ecoute` génère le même passage français avec les deux voix Google, puis les deux voix Azure si la clé est définie. **Ces appels peuvent être facturés.** Le dossier cible ne doit pas déjà exister. Aucun livre importé n’est utilisé. Conservez `resultats.json` à part.
4. Faites écouter A et B, puis C et D si Azure est configuré, dans un ordre différent à chaque personne, au même volume. Notez sur cinq la diction, le naturel, les dialogues, les pauses et le confort. Demandez ensuite quelle voix la personne garderait pendant une heure. Ouvrez la correspondance après le recueil des notes.

Le moteur envoie le texte échappé par blocs avec des pauses SSML. Il reconstitue un seul MP3 par chapitre. Le test automatisé simule les services distants et ne mesure aucune préférence réelle. Les livres chiffrés sont refusés, y compris les EPUB signalant seulement une obfuscation de polices. Les sections dépassant 60 000 caractères sont réparties sur plusieurs pistes.

Pour le stockage distant, utilisez un compartiment R2 privé en [juridiction UE](https://developers.cloudflare.com/r2/reference/data-location/) avec `R2_ACCOUNT_ID`, `R2_BUCKET`, `R2_ACCESS_KEY_ID` et `R2_SECRET_ACCESS_KEY`. Restreignez les droits au compartiment concerné et désactivez tout accès public. La suppression retire les objets actifs du préfixe du livre. Elle ne garantit pas l’effacement physique de sauvegardes éventuelles.
