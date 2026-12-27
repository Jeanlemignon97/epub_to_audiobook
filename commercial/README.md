# Liséo · Bêta privée

Le convertisseur personnel continue à fonctionner indépendamment sur le port 7860. Ce dossier contient la version web installable de lecture. Le nom Liséo est provisoire.

## Essayer en ligne

Le [guide de présentation](INVITATIONS.md) détaille les accès. Le chemin `/#demo` ouvre un livre audio de démonstration sans compte. La connexion Google crée un compte découverte. Chaque lecteur peut demander l’accès à la conversion Google WaveNet. Le propriétaire gère les dix places et les crédits depuis [l’administration](https://liseo-beta-158653750284.europe-west9.run.app/#admin). La bêta est gratuite pour les participants. Le déploiement avec Stripe en mode test reste distinct.

## Essayer sur le Mac

Depuis la racine du dépôt, lancez la commande suivante avec Python 3.11 et Node 22.23 ou ultérieur.

```sh
./commercial/dev
```

Ouvrez [la bibliothèque locale](http://127.0.0.1:5173/). L’API écoute uniquement sur la boucle locale au port 8787. Sa [documentation interactive](http://127.0.0.1:8787/docs) décrit les opérations. Utilisez Ctrl+C dans le terminal pour arrêter les deux serveurs. Sur Linux, installez aussi espeak-ng. La première installation récupère les dépendances sur Internet.

1. Si **La traversée** est déjà présente, ouvrez **Reprendre**, puis **Lecture**. Sinon choisissez **Essayer avec « La traversée »** et **Préparer l’écoute**. Ce texte original comporte trois sections.
2. Choisissez la voix française et écoutez un extrait. Pour un de vos propres livres, utilisez **Ajouter un livre**, sélectionnez un EPUB sans DRM de 32 Mio maximum et confirmez les droits d’utilisation. Un import traite un livre. Importer à nouveau le même fichier retrouve ses pistes et votre progression, même si vous avez changé son nom. Après suppression, un nouvel import crée une fiche vierge.
3. Vérifiez la sélection, la durée indicative et le coût en caractères. Vous pouvez sélectionner une seule section. Lancez la conversion. Vous pouvez fermer l’onglet et revenir plus tard si le serveur reste lancé. Pour un chapitre long, la progression et le temps restant s’actualisent à mesure que le moteur renvoie l’audio. Une piste courte peut passer directement à la finalisation. Si le serveur s’interrompt, le prochain traitement récupère le travail à l’expiration de la réservation technique de 15 minutes.
4. Dans **Lire et écouter**, passez au deuxième chapitre, essayez les six vitesses, posez un signet, ajustez la police et la minuterie. La position est enregistrée environ toutes les 5 secondes, à la pause et à la fermeture du lecteur. Sur un autre appareil déjà ouvert, actualisez la bibliothèque. La dernière sauvegarde reçue prévaut.
5. Dans [Compte](http://127.0.0.1:5173/#account), simulez un pack Azure, une recharge WaveNet ou une résiliation. Vérifiez que le pack augmente seulement le solde Azure. Pour Google WaveNet G, utilisez le mode d’essai dédié sur le port 5174. Les voix Azure nécessitent la bêta hébergée. **Pilotage** montre les volumes et les estimations de gestion. Consulter aussi la [simulation de viabilité de l’offre](VIABILITE.md). En local, tout est simulé sur un seul compte, avec 30 jours initiaux et 400 000 caractères. Aucune carte ni clé n’est demandée.

Le lancement personnel avec `./commercial/dev` propose **Henri (Microsoft Edge)** en premier, ainsi que Denise et Guy. Les extraits et chapitres choisis avec une voix Edge sont envoyés à Microsoft pour la synthèse, sans clé personnelle. Pour changer la narration d’un livre existant, ouvrez **Livres**, puis **Voix et chapitres**. Le lecteur garde les pistes déjà enregistrées jusqu’à ce que vous décidiez de les remplacer.

Les voix système restent disponibles hors ligne. Pour désactiver entièrement Edge, lancez `PERSONAL_EDGE=0 ./commercial/dev`. Le mode local fonctionne sans authentification. Ne publiez pas ces ports et ne les ouvrez pas à votre réseau. La base SQLite se trouve dans `commercial/data/library.db`, les textes, couvertures et MP3 privés dans `commercial/data/objects/`. La version commerciale lit les MP3 par chapitre. Continuez à utiliser le convertisseur personnel pour exporter un M4B vers Apple Books. La copie de l’EPUB importé n’est pas conservée. Le lecteur nécessite une connexion au serveur, même une fois installé.

## Corriger une ancienne piste en français

Dans **Livres**, choisissez **Corriger la prononciation** puis le chapitre. Liséo repère les références bibliques et recherche les pauses qui permettent de les isoler. Consultez le nombre de caractères avant de confirmer. Une référence répétée à l’identique dans les passages sélectionnés ne nécessite qu’une seule synthèse. Quand une citation fait partie d’une phrase courte, la retouche peut inclure cette phrase pour éviter de couper un mot.

Les extraits **Avant correction** et **Après correction** sont accessibles sous le livre. **Restaurer l’original** puis **Réactiver la correction** conservent les signets sans nouvelle facturation. Une nouvelle conversion complète de ce chapitre avec une autre voix remplace les deux versions. Le texte EPUB reste inchangé. Sans repères fiables ou sans la voix d’origine, les passages concernés restent intacts.

## Lire et retrouver un passage

Dans **Livres**, choisissez **Lire le livre** pour consulter le texte sans démarrer le son, ou **Lire et écouter** pour ouvrir les deux ensemble. Le texte extrait de l’EPUB s’affiche sur une feuille ou en double page selon la largeur et la taille de police. La composition et les illustrations intérieures de l’édition imprimée ne sont pas reproduites.

- **Aa** permet de réduire ou d’agrandir la police. Le lecteur garde le passage mémorisé quand il redistribue le texte. Les anciennes positions exprimées en pages restent utilisables de manière approximative.
- Avec **Suivi audio activé**, le lecteur surligne la phrase en cours et tourne les pages. Le surlignage suit les changements de vitesse et les déplacements dans la piste. La pause garde la phrase à l’écran.
- Tourner une page avec les flèches, un balayage ou le clavier après avoir sélectionné la zone de lecture suspend le suivi sans déplacer la piste. **Suivre l’audio** revient à la phrase en cours. **Écouter ce passage** cherche la position audio associée au début du passage affiché.
- **Minuterie** affiche le temps restant avant la mise en pause. Le décompte continue pendant une pause et suit le temps réel, quelle que soit la vitesse de lecture. **Désactivée** annule la minuterie. Elle reste propre à la session du lecteur.
- Le bouton de signet enregistre le passage et l’instant audio indépendamment. Les signets se trouvent sous le lecteur.
- **Pages de l’édition** apparaît si le livre fournit des repères exploitables, par exemple une liste EPUB 3, des marques de saut de page ou des cibles NCX en EPUB 2. Une page de l’éditeur peut occuper plusieurs feuilles. Vérifiez que la référence correspond bien à votre édition avant de la citer. Sans repère, le lecteur présente le chapitre et le pourcentage de progression. Si le livre a été importé avec une version antérieure, importer de nouveau le même fichier permet de récupérer ses repères lorsque le texte est identique. Aucune synthèse n’est nécessaire.

### Prononciation des références bibliques

Les voix françaises de Liséo développent les citations au moment de créer un extrait ou une piste. La voix lit « Actes 1:4-7 » comme « Actes un, versets quatre à sept » et « Actes 8:5.8 » comme « Actes huit, versets cinq et huit ». « Psaume 89:19b » précise la partie B. Le nom du livre ou son abréviation doit accompagner les chiffres. La fonctionnalité traite la notation, sans vérifier l’existence du verset dans une édition particulière.

Le lecteur conserve le texte, les repères et le décompte de caractères de l’EPUB. La durée estimée du surlignage tient compte des mots prononcés. Le fournisseur vocal reçoit le texte développé, qui peut être plus long. Une piste déjà créée reste inchangée et une demande identique réutilise la piste existante.

### Fonctionnement de la synchronisation

La route privée de texte du chapitre renvoie aussi les repères de la piste active. Chaque repère associe une position en points de code Unicode dans le chapitre à un temps en millisecondes depuis le début de la piste. L’API distingue trois méthodes.

| Méthode | Origine | Précision attendue |
|---|---|---|
| `words` | Reconnaissance locale du MP3, texte de l’EPUB et pauses | Début des phrases et mots reconnus, interpolation des passages manquants |
| `pauses` | Pauses détectées par FFmpeg lors de chaque nouvelle conversion | Début des phrases estimé à partir du signal, interpolation dans chaque phrase |
| `estimated` | Piste ancienne ou analyse indisponible | Estimation par longueur de phrase et durée du chapitre |

Ces repères restent approximatifs. Ils sont liés à la piste et remplacés en cas de changement de voix. Un échec de l’analyse n’entraîne aucune nouvelle synthèse. Les repères ne contiennent aucun extrait de transcription.

Pour affiner une piste locale déjà créée, utiliser un environnement Python séparé avec `openai-whisper` et le modèle multilingue `~/.cache/whisper/base.pt` déjà installé. Depuis `commercial/`, indiquer le dossier de données de la bibliothèque, l’identifiant du livre, puis le numéro du chapitre en commençant à 1.

```sh
DATA_DIR="$PWD/data/wavenet/ID_PROJET" .venv/bin/python -m app.align_local ID_LIVRE 1 --python /chemin/vers/whisper/bin/python
```

Cette commande pour la bibliothèque personnelle lit le MP3 existant, calcule les repères en local sans appel de synthèse et préserve le texte, la progression et les crédits. Une nouvelle exécution sur la même piste déjà alignée ne relance pas Whisper.

## Connexion Supabase sur le Mac

Lancez `./commercial/dev --auth`, ouvrez [Liséo dans votre navigateur](http://localhost:3000/) et demandez un lien avec l’adresse de votre compte Supabase. Ouvrez le dernier lien reçu **dans le même profil du même navigateur sur ce Mac**. Le premier accès crée votre bibliothèque. Utilisez **Compte → Me déconnecter** pour changer de lecteur.

Le projet de test utilise les [e-mails par défaut de Supabase](https://supabase.com/docs/guides/auth/auth-smtp), réservés aux membres du projet. Ne donnez pas de rôle Supabase aux futurs lecteurs pour contourner cette limite. Configurez un expéditeur dédié avant d’inviter le public.

Pour préparer une autre machine, créez un fichier privé `commercial/.env.auth` (permissions `600`, ignoré par Git) avec les trois variables ci-dessous. Remplacez les exemples par l’URL du projet, sa clé **publique** et une valeur aléatoire produite par `openssl rand -hex 32`. N’utilisez jamais de clé serveur dans le navigateur.

```dotenv
SUPABASE_URL=https://identifiant-du-projet.supabase.co
SUPABASE_ANON_KEY=sb_publishable_remplacer
SESSION_SECRET=remplacer
```

Dans Supabase Auth, vérifiez l’URL du site `http://localhost:3000`, la connexion par e-mail avec confirmation et les modèles d’origine par lien. Ce mode utilise le flux PKCE. L’API sur le port 8790 vérifie l’identité auprès de Supabase. Livres, audio, crédits simulés et préférences restent sous `commercial/data/auth/`, séparés par projet et par identifiant de lecteur. Ce pilote local désactive Edge, les moteurs payants et l’administration. Il ne transfère aucun livre des autres versions.

La bêta hébergée conserve les invitations par identifiant, les codes par e-mail et Turnstile. Le mode d’essai par lien est limité au serveur de développement sur la boucle locale.

## Stockage privé Cloudflare R2 sur le Mac

Au premier démarrage, l’essai R2 conserve son index sur le Mac dans `commercial/data/r2/`. Conservez ce dossier. Après migration, les livres et les positions de lecture sont indexés dans PostgreSQL sur Supabase. L’index SQLite initial reste une sauvegarde et ne reçoit plus les nouvelles positions.

1. Activez le service après avoir consulté la [tarification R2](https://developers.cloudflare.com/r2/pricing/). Créez le compartiment **liseo-pilot-eu** en classe Standard, avec la [juridiction Union européenne](https://developers.cloudflare.com/r2/reference/data-location/). Un simple choix de région ne remplace pas la juridiction.
2. Vérifiez que l’adresse publique `r2.dev` est désactivée et qu’aucun domaine personnalisé ou Worker public ne donne accès au compartiment. Aucun accès direct depuis le navigateur ni règle CORS ne sont nécessaires.
3. Créez des [identifiants S3 R2](https://developers.cloudflare.com/r2/api/tokens/) limités à **Object Read & Write** pour **ce seul compartiment**. Depuis la racine du dépôt, lancez `./commercial/dev --setup-r2`. Saisissez les trois valeurs dans le terminal. Elles sont masquées et enregistrées dans `commercial/.env.r2` avec des permissions privées après vérification. Ne les envoyez pas dans une conversation.
4. Pour refaire la vérification, lancez `./commercial/dev --check-r2`. Elle écrit 64 octets aléatoires, relit le contenu et une plage, teste le refus des requêtes anonymes sur le point d’accès S3 puis supprime cet objet de contrôle. Le contrôle distinct des domaines publics à l’étape 2 reste nécessaire.
5. Si `--auth` est en cours, arrêtez-le avant de lancer `./commercial/dev --r2` sur [la même adresse](http://localhost:3000/). Vérifiez la mention **Stockage privé R2 en Europe**. Utilisez **Essayer avec « La traversée »** pour le premier essai.

Seuls les nouveaux imports dans ce mode écrivent dans R2. Le service conserve le texte extrait, la couverture éventuelle, les extraits audio et les chapitres MP3 sous des identifiants opaques. L’EPUB original reste chez le lecteur. Les paiements sont simulés et les voix de cet essai sont locales. Pour revenir à la bibliothèque du Mac, arrêtez le pilote et relancez `./commercial/dev --auth`. Aucune copie ni suppression automatique entre les deux bibliothèques.

## Pilote synchronisé sur Supabase

Sur la machine configurée, lancez `./commercial/dev --sync` puis ouvrez [Liséo](http://localhost:3000/). Le compte, les titres, le sommaire, les références aux objets R2, les positions de lecture, les signets, les favoris et les préférences sont dans le schéma privé `liseo_pilot`. Les fichiers restent dans R2. Les clients lisent via FastAPI. Pour reprendre sur un autre client autorisé, mettez la lecture en pause et rouvrez le livre. Deux lecteurs actifs en même temps peuvent écraser leurs positions respectives. Ce serveur écoute uniquement sur le Mac. La consultation directe depuis un téléphone demandera une API et un site HTTPS déployés.

### Initialisation sur un projet de développement

1. Appliquez les migrations de la bêta, puis générez le SQL du pilote avec `python3 commercial/supabase/pilot/schema.py`. Vérifiez les noms et exécutez le résultat dans une seule transaction sur le projet Supabase attendu. Le rôle dédié n’a initialement aucun droit de connexion. Réservez ce schéma à un seul compartiment pilote.
2. Activez le login de `liseo_pilot_api` avec un secret aléatoire encodé en base64url sans remplissage de 32 à 100 caractères. Préférez un vérificateur SCRAM au mot de passe en clair dans les requêtes. Le rôle utilise les politiques du pilote. Ne lui accordez aucun accès aux tables commerciales ni le droit de contourner RLS.
3. Enregistrez `LISEO_PG_PASSWORD`, `LISEO_PG_HOST` et `LISEO_PG_PROJECT` dans `commercial/.env.pg`, une affectation par ligne, sans guillemets, permissions 600. Utilisez la référence du projet Auth et l’hôte du pooler Supabase de Paris en mode session sur le port 5432. Enregistrez le [certificat racine de Supabase](https://supabase.com/docs/guides/platform/ssl-enforcement) dans `commercial/.env.pg.crt`. Le serveur exige la vérification TLS du certificat et du nom d’hôte.
4. Testez `./commercial/dev --check-sync`. Si un index R2 local existe, attendez la fin des conversions, arrêtez l’API du pilote puis lancez `./commercial/dev --migrate-r2`. La transaction relit les lignes après copie. Elle refuse une destination différente et conserve les fichiers SQLite et R2. Le marqueur privé `.synced` permet à `--r2` de continuer à utiliser PostgreSQL. Sans index local, utilisez directement `--sync`.
5. Les versions personnelles et WaveNet gardent leurs propres bibliothèques. La synchronisation du pilote ne les importe pas.

La bêta hébergée utilise un compartiment et des identifiants distincts. Voir la configuration plus bas.

## Tester Google WaveNet G

Suivez le [guide de connexion et d’essai](VOICES.md#essayer-wavenet-g-sur-un-epub-depuis-le-mac). La commande `./commercial/dev --check-wavenet ID_PROJET` vérifie la voix sans transmettre de texte. La commande `./commercial/dev --wavenet ID_PROJET` lance une bibliothèque distincte sur [le port 5174](http://127.0.0.1:5174/). Google peut facturer les extraits et les chapitres générés.

## API commune

Le [contrat des commandes](PLAN.md) décrit les clés de reprise requises pour les clients web et Dart. Pour une installation existante, appliquer uniquement les migrations manquantes avant la mise à jour hébergée. Livrer le serveur et les clients ensemble. Les anciennes versions qui n’envoient pas de clé recevront une erreur de validation. En local, le démarrage met SQLite à jour automatiquement.

## Configuration de la bêta hébergée

Les procédures suivantes exigent des ressources dédiées et un budget validé. La vérification locale ne crée aucun compte, envoi d’invitation, domaine ou ressource facturable. Les variables de [.env.example](.env.example) constituent un inventaire. Le serveur lit l’environnement du processus.

1. **Base et identité**. Créez un projet Supabase européen dédié. Sur une base vierge, appliquez tous les fichiers de [migrations](supabase/migrations/) dans l’ordre avec le propriétaire de la base. Pour l’API privée, utilisez un rôle serveur dédié avec les droits nécessaires sur les tables, les séquences et le contournement RLS limité à cette base ou un rôle propriétaire dédié. Les clients n’accèdent jamais directement aux tables. Utilisez TLS et protégez `DATABASE_URL`. Fermez les inscriptions libres et configurez l’adresse HTTPS de retour, Google OAuth, le SMTP Brevo et un modèle de connexion qui affiche `{{ .Token }}`. Activez [Turnstile dans Supabase Auth](https://supabase.com/docs/guides/auth/auth-captcha) et ajoutez le domaine du site à la liste autorisée de Turnstile. Créez les comptes pilotes approuvés et renseignez les UUID de Supabase séparés par des virgules dans `BETA_USER_IDS` ou `ADMIN_USER_IDS`. L’accès est refusé aux autres comptes, même avec un jeton valide.
2. **Voix et stockage**. Suivez le [guide vocal](VOICES.md). Créez un compartiment R2 privé de juridiction UE nommé `liseo-private-eu` ou adaptez aussi [wrangler.jsonc](web/wrangler.jsonc). Désactivez toute exposition publique. Le Worker fait vérifier la session, l’abonnement et la propriété du livre par FastAPI à chaque requête audio. Il lit ensuite uniquement la plage demandée dans R2. Générez deux secrets aléatoires indépendants d’au moins 32 octets pour `SESSION_SECRET` et `WORKER_KEY`. Le second doit être commun à l’API et au Worker. Les URL publiques permanentes et le cache audio hors ligne ne sont pas utilisés. Un auditeur autorisé peut toujours copier un son qu’il reçoit.
3. **Paiement et courriels**. Configurez les prix et les événements du [guide Stripe test](BILLING.md), le portail client avec résiliation à la fin de période et les factures. Le webhook est sur `https://<domaine>/api/v1/webhooks/stripe`. Le traitement des courriels et de la conservation dépend du démarrage périodique du job. Les rappels arrivent au premier passage après J+90 et J+113. La suppression à J+120 concerne les objets actifs et la base applicative. Définissez séparément la durée de conservation des sauvegardes. Une carte de test ne génère aucun revenu. La synthèse distante et l’hébergement peuvent coûter de l’argent, même en mode test.
4. **Infrastructure**. Sur un projet Google Cloud dédié, activez Cloud Run, le registre Artifact Registry, Cloud Scheduler, Secret Manager et Text-to-Speech. Créez un dépôt Docker `liseo` dans `europe-west1`. Créez une identité d’exécution autorisée à générer les voix, lire les secrets du service et lancer le job. Créez une identité de déploiement via Workload Identity Federation pour ce seul dépôt et l’environnement GitHub protégé. Renseignez les secrets Google listés dans [deploy](deploy) avec le préfixe `liseo-`. Le serveur dispose d’une URL réseau publique pour Supabase, Stripe et les clients mobiles. Les données privées restent soumises aux contrôles de l’API. Limitez les requêtes à l’entrée, les quotas et les alertes de dépenses. Vérifiez notamment le coût des lancements du job chaque minute et les volumes R2. Vérifiez le filtrage Sentry en préproduction.
5. **Livraison**. Dans l’environnement GitHub `private-beta`, renseignez les variables `WIF_PROVIDER`, `GCP_DEPLOY_ACCOUNT`, `GCP_PROJECT`, `GCP_RUNTIME_ACCOUNT`, `WEB_DOMAIN` (nom DNS seul sur Cloudflare), `SUPABASE_URL`, `SUPABASE_ANON_KEY` (clé publique), `TURNSTILE_SITE_KEY`, `CLOUDFLARE_ACCOUNT_ID` et les secrets `WORKER_KEY` et `CLOUDFLARE_API_TOKEN`. Réservez le droit de déploiement aux branches approuvées. Le [workflow](../.github/workflows/commercial-v0.yml) exécute les tests à chaque modification. Seul un lancement manuel avec `deploy_beta` déploie le site, l’API, le job et sa planification. Vérifiez ensuite le DNS, le certificat, les restrictions de la base et la métrique de réussite du planificateur. Le déploiement de la base reste distinct.

## Contrôles de livraison

```sh
cd commercial
.venv/bin/python -m pytest -q
.venv/bin/python contract.py
(cd web && npm ci && npm run contract && npm run build && node --test tests/worker.test.mjs && npx playwright install chromium webkit && npm test)
(cd dart && dart pub get --enforce-lockfile && python3 generate.py && dart analyze && dart test)
```

Le [contrat](openapi.json) produit les définitions TypeScript utilisées par le site et le [client Dart](dart/README.md) destiné à Flutter. Les scénarios Playwright utilisent leur propre répertoire temporaire. Les tests de paiement, de stockage distant, de connexion et de voix distantes emploient des doubles de test.

Les [trois concepts](design/README.md), le [protocole pilote](PILOT.md) et les limites du calcul de marge font partie de la livraison. La traduction, le PDF, le surlignage phrase par phrase et les applications natives sont prévus après la V0.
