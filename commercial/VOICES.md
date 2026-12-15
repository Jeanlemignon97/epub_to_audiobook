# Essai de narration en français

Depuis `commercial/`, lancez `.venv/bin/python -m app.voice_trial data/ecoute` pour afficher le texte original de l’essai, sans appel réseau. Les extraits de la bibliothèque utilisent quant à eux le début du chapitre sélectionné.

Le lanceur personnel active Henri, Denise et Guy avec `edge-tts` et une connexion Internet. L’extrait ou le texte sélectionné quitte l’ordinateur. Le texte et les pistes restent disponibles dans la bibliothèque locale. Le service peut refuser une demande. L’application signale alors l’échec sans changer la voix de son propre chef. Le déploiement commercial ne charge jamais cette dépendance et refuse les identifiants Edge, même avec la variable personnelle activée.

En mode hors ligne, le serveur utilise les voix installées de macOS (`say`, Thomas et Samantha) ou `espeak-ng` ou `espeak` sous Linux. Il encode les chapitres en MP3 mono à 24 kHz et 64 kbit/s avec le binaire de `imageio-ffmpeg`. Les fichiers restent dans `DATA_DIR/objects`, par défaut `data/objects`. Ces voix servent aux essais techniques. Avant la diffusion commerciale, vérifiez les droits sur les voix et les obligations de redistribution des binaires.

## Essayer WaveNet G sur un EPUB depuis le Mac

Le mode d’essai utilise le compte de démonstration et un projet Google Cloud explicite. Les paiements de la plateforme sont simulés. **Chaque synthèse, y compris un extrait, peut être facturée par Google.** Aucun abonnement Stripe, service Supabase ou compte Azure n’est nécessaire.

1. Choisissez un [projet Google Cloud](https://console.cloud.google.com/projectcreate) dédié. Rattachez un compte de facturation et [activez Cloud Text-to-Speech](https://console.cloud.google.com/apis/library/texttospeech.googleapis.com) pour ce projet. Google [requiert la facturation](https://docs.cloud.google.com/text-to-speech/docs/before-you-begin) même pour le volume gratuit.
2. Sur le Mac, ouvrez le Terminal à la racine du dépôt. Remplacez `ID_PROJET` par l’identifiant du projet. Si vous disposez déjà d’identifiants applicatifs compatibles, sautez la première commande. La [connexion Google](https://docs.cloud.google.com/sdk/gcloud/reference/auth/login) ouvre le navigateur et enregistre les identifiants applicatifs sur ce Mac. Gardez les jetons et fichiers d’accès sur votre machine.

   ```sh
   CLOUDSDK_CONFIG="$HOME/.config/gcloud-liseo" gcloud auth login --update-adc
   ./commercial/dev --check-wavenet ID_PROJET
   ./commercial/dev --wavenet ID_PROJET
   ```

   Le lanceur WaveNet reconnaît automatiquement la connexion dédiée dans `~/.config/gcloud-liseo`. Si vous définissez déjà `CLOUDSDK_CONFIG` ou `GOOGLE_APPLICATION_CREDENTIALS`, ces réglages ont priorité. Le compte actif de vos autres projets reste inchangé.

3. La vérification demande uniquement la liste des voix au [service européen](https://docs.cloud.google.com/text-to-speech/docs/endpoints). Le serveur vérifie la présence de `fr-FR-Wavenet-G` et rattache chaque requête au projet indiqué, sans changer le projet actif de gcloud. En cas de refus, vérifiez l’API, la facturation et le droit `serviceusage.services.use` pour ce compte sur ce projet. La vérification ne garantit ni le quota restant ni le succès de la synthèse.
4. Ouvrez [la bibliothèque d’essai](http://127.0.0.1:5174/), choisissez **Ajouter un EPUB**, sélectionnez un ouvrage sans DRM que vous êtes autorisé à traiter et confirmez vos droits. Cliquez sur **Préparer l’écoute**. Par défaut, un seul chapitre est sélectionné. Choisissez un passage narratif dans **Du chapitre**, vérifiez la fin de la sélection, puis cliquez sur **Écouter un extrait**. Seuls les 430 premiers caractères de cette section et le balisage vocal sont envoyés à Google pour cet extrait.
5. Pour poursuivre, vérifiez le nombre de chapitres puis cliquez sur **Lancer la conversion**. Le lecteur ouvre la première piste disponible. Les MP3, textes et progressions restent dans `commercial/data/wavenet/ID_PROJET/`. Le port de l’API est 8788. Un redémarrage avec le même projet peut reprendre les travaux en attente. Arrêtez le serveur avec Ctrl+C. Le lancement habituel `./commercial/dev` conserve sa propre bibliothèque sur le port 5173.

Le solde de démonstration mesure le texte sélectionné. Le [coût Google](https://cloud.google.com/text-to-speech/pricing) dépend également du balisage des pauses, des extraits, des nouvelles tentatives et du quota mensuel disponible. Un nouvel extrait volontaire constitue une nouvelle demande. En cas de réponse perdue, conservez la même clé de requête comme indiqué dans le [contrat des commandes](PLAN.md).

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
