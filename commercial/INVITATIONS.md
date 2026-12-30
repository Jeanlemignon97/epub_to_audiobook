# Liséo en ligne

L’interface et l’API résident sur le même service HTTPS Cloud Run à Paris. Le site propose trois accès. Le serveur vérifie les droits de conversion à chaque requête.

| Accès | Comment entrer | Contenu accessible |
| --- | --- | --- |
| Démo publique | Ouvrir le site avec `/#demo` ou choisir **Écouter la démo sans compte** | Extrait de 13 secondes du chapitre 1 d’*Amplifiez votre ministère*, de Dag Heward-Mills, préenregistré avec Google WaveNet G |
| Compte découverte | Choisir **Continuer avec Google** | Compte Supabase et même démo, avec progression locale propre au compte |
| Bêta sur invitation | Se connecter avec le compte Google approuvé par le propriétaire | Bibliothèque personnelle, progression synchronisée, extraits et conversions sous quota |

La démo reprend le même lecteur que la bibliothèque. Son texte vient de l’EPUB original de Liséo dans `web/public/traversee.epub`. Les fichiers de `web/public/demo/` et `web/src/demo/` sont publics. N’y placez jamais un livre personnel. Gardez les médias privés dans R2. Pour les comptes invités, un cookie signé limité aux médias permet de lire des portions d’une piste.

## Présenter Liséo

1. Sur un réseau Wi-Fi partagé, invitez d’abord les participants à ouvrir `/#demo`. Appuyez sur **Lecture**, changez la vitesse et passez au deuxième chapitre. Aucun appel de synthèse vocale n’est nécessaire.
2. Proposez la connexion Google aux personnes intéressées. Échelonnez les inscriptions sur un réseau commun. Vérifiez les [limites de connexion Supabase](https://supabase.com/docs/guides/auth/rate-limits) dans **Authentication → Rate Limits**, en particulier les échanges PKCE par IP.
3. Depuis le compte invité du présentateur, utilisez **Ajouter un livre**, vérifiez les droits puis limitez l’essai à un chapitre. Les textes envoyés au moteur vocal Google en Europe peuvent entraîner des frais, y compris les extraits.
4. Si Internet est indisponible, depuis le Mac déjà configuré, le lecteur de démonstration est également disponible via le chemin `/#demo` du serveur local. Les opérations du compte en ligne nécessitent Internet.

La bêta utilise les données du pilote PostgreSQL et R2. Elle ne copie pas les fichiers des versions personnelles du Mac. Évitez de faire tourner simultanément le pilote local connecté à la même file. La version personnelle indépendante reste utilisable.

## Ouvrir les dix places de la bêta

1. Partagez [la démo publique](https://liseo-beta-158653750284.europe-west9.run.app/#demo). Chaque personne peut écouter le livre proposé, puis se connecter avec Google et ouvrir **Mon compte → Demander à convertir mes livres**.
2. Ouvrez [l’administration Liséo](https://liseo-beta-158653750284.europe-west9.run.app/#admin) avec le compte propriétaire. Dans **Demandes**, sélectionnez **Autoriser** sur la ligne de la personne, vérifiez l’adresse puis choisissez **Confirmer**.
3. Une fois la demande approuvée, la personne choisit **Ouvrir ma bibliothèque**. **Vérifier mon accès** permet de vérifier immédiatement la décision. Le résultat apparaît dans **Mon compte**. Le lecteur y trouve aussi son offre actuelle et l’annonce de la future formule Premium.

Le tableau affiche les inscriptions confirmées, les demandes et les places disponibles. Dix lecteurs peuvent convertir en plus du propriétaire. La première admission accorde 400 000 caractères pour 30 jours. Depuis le même écran, le propriétaire peut ajuster le solde restant, prolonger un accès ou le suspendre pour libérer une place. La base conserve ces décisions. Une nouvelle connexion ou un double clic sur la même confirmation ne crédite pas de nouveau le compte.

## Comptes et facturation

- Activez [Google dans Supabase](https://supabase.com/docs/guides/auth/social-login/auth-google) avec le retour OAuth du projet et les seules permissions d’identité. Les URL de retour doivent correspondre à l’origine du site suivie de `/`. Gardez l’adresse de retour locale si elle est encore utilisée.
- `BETA_USER_IDS` contient uniquement l’UUID du propriétaire. PostgreSQL conserve les admissions. Pour mettre à niveau une base du pilote existante, appliquez [la migration des admissions](supabase/pilot/beta_access.sql) avant de déployer le code.
- Les paiements, recharges, webhooks Stripe et courriels métier sont désactivés dans ce profil. Les e-mails de connexion sont gérés par Supabase Auth. Le lien par e-mail est réservé aux comptes existants de l’équipe avec le service par défaut. Avant d’ouvrir les connexions par e-mail au public, configurez [un SMTP personnalisé](https://supabase.com/docs/guides/auth/auth-smtp) et testez la délivrabilité.
- La maintenance s’exécute après les conversions et chaque jour à 03 h 10 UTC. Elle reprend les traitements interrompus, réessaie les suppressions R2 et applique l’échéance de conservation de 120 jours. Aucun courriel de rappel n’est envoyé dans ce profil.

## Redéployer

Le script [deploy-invite](deploy-invite) utilise Docker, gcloud, Node et le projet dédié. Il suppose que les ressources existent déjà et que les dépendances du dossier web sont installées. L’image ne contient que le code, les dépendances, les ressources web publiques et le certificat public de la base. Les paramètres privés proviennent de Secret Manager à l’exécution.

- Projet Google dédié avec Cloud Run, Artifact Registry, Secret Manager, Cloud Scheduler et Text-to-Speech activés. Dépôt Docker et compte de service nommés `liseo-beta`. Le compte de service peut utiliser les services du projet, lire uniquement le secret d’exécution et invoquer la tâche `liseo-beta-queue`.
- Secret `liseo-beta-runtime` au format JSON avec les seuls champs de [app/beta.py](app/beta.py). Utilisez les paramètres du pilote, des secrets aléatoires propres au service pour `SESSION_SECRET` et `WORKER_KEY`, et l’UUID du propriétaire dans `BETA_USER_IDS`. Les clés serveur ne doivent jamais porter le préfixe `VITE_`.
- Les fichiers locaux `.env.auth` et `.env.pg.crt` servent à intégrer l’URL, la clé publique Supabase et le certificat. Le rôle `liseo_pilot_api` reste limité au schéma `liseo_pilot` et au compartiment associé.

Depuis le dossier commercial, indiquez la version du secret vérifiée avant le déploiement.

```sh
export CLOUDSDK_CONFIG="$HOME/.config/gcloud-liseo"
export CLOUDSDK_CORE_PROJECT=liseo-audio
BETA_VERSION=1 ./deploy-invite
```

Le contrôle distant vérifie la connexion SQL, les droits sur les tables, le compartiment R2 et la disponibilité de la voix Google sans synthétiser de texte. Le script préserve la politique d’accès existante. Pour une première installation, gardez le service derrière IAM jusqu’à vérification du compte propriétaire et du refus des requêtes anonymes par l’API. Seul le service web doit ensuite être accessible depuis Internet. Conservez les tâches et le stockage privés.

Les conversions démarrent à la demande. Les doubles clics sont regroupés par transaction. Si le démarrage échoue, la consultation de la bibliothèque peut redéclencher le traitement après deux minutes. Le traitement conserve un verrou en base pendant la synthèse. Une interruption en milieu de chapitre peut générer un nouvel appel vocal pour ce chapitre.

Surveillez les dépenses du projet Google, les exécutions du planificateur et les erreurs de file. Le service peut revenir à zéro instance. Les appels, les ressources de calcul, les images de conteneur et le stockage restent soumis aux tarifs des fournisseurs.
