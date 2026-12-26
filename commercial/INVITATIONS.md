# Liséo en ligne

L’interface et l’API résident sur le même service HTTPS Cloud Run à Paris. Le site propose trois accès. La liste privée des convertisseurs reste contrôlée par le serveur à chaque requête.

| Accès | Comment entrer | Contenu accessible |
| --- | --- | --- |
| Démo publique | Ouvrir le site avec `/#demo` ou choisir **Écouter la démo sans compte** | Trois chapitres de *La traversée* préenregistrés avec Google WaveNet G |
| Compte découverte | Choisir **Continuer avec Google** | Compte Supabase et même démo, avec progression locale propre au compte |
| Bêta sur invitation | Utiliser le compte Google dont l’identifiant figure dans la liste privée | Bibliothèque personnelle, progression synchronisée, extraits et conversions sous quota |

La démo reprend le même lecteur que la bibliothèque. Son texte vient de l’EPUB original de Liséo dans `web/public/traversee.epub`. Les fichiers de `web/public/demo/` et `web/src/demo/` sont publics. N’y placez jamais un livre personnel. Gardez les médias privés dans R2. Pour les comptes invités, un cookie signé limité aux médias permet de lire des portions d’une piste.

## Présenter Liséo

1. Sur un réseau Wi-Fi partagé, invitez d’abord les participants à ouvrir `/#demo`. Appuyez sur **Lecture**, changez la vitesse et passez au deuxième chapitre. Aucun appel de synthèse vocale n’est nécessaire.
2. Proposez la connexion Google aux personnes intéressées. Échelonnez les inscriptions sur un réseau commun. Vérifiez les [limites de connexion Supabase](https://supabase.com/docs/guides/auth/rate-limits) dans **Authentication → Rate Limits**, en particulier les échanges PKCE par IP.
3. Depuis le compte invité du présentateur, utilisez **Ajouter un livre**, vérifiez les droits puis limitez l’essai à un chapitre. Les textes envoyés au moteur vocal Google en Europe peuvent entraîner des frais, y compris les extraits.
4. Si Internet est indisponible, depuis le Mac déjà configuré, le lecteur de démonstration est également disponible via le chemin `/#demo` du serveur local. Les opérations du compte en ligne nécessitent Internet.

La bêta utilise les données du pilote PostgreSQL et R2. Elle ne copie pas les fichiers des versions personnelles du Mac. Évitez de faire tourner simultanément le pilote local connecté à la même file. La version personnelle indépendante reste utilisable.

## Comptes et facturation

- Activez [Google dans Supabase](https://supabase.com/docs/guides/auth/social-login/auth-google) avec le retour OAuth du projet et les seules permissions d’identité. Le serveur compare l’identifiant vérifié à `BETA_USER_IDS`. Pour un compte découverte, la session privée répond 403 avec `X-Liseo-Access: discovery`. Le lecteur public prend alors le relais. Aucune allocation de caractères ni aucun cookie de lecture privée ne sont émis.
- Chaque nouveau lecteur invité reçoit une période unique de 30 jours et 400 000 caractères. Un lecteur déjà présent conserve ses droits et son échéance. Une nouvelle connexion ne crée aucun crédit.
- Les paiements, recharges, webhooks Stripe, courriels métier et accès administrateur sont désactivés dans ce profil. Les e-mails de connexion sont gérés par Supabase Auth. Le lien par e-mail est réservé aux comptes existants de l’équipe avec le service par défaut. Avant d’ouvrir les connexions par e-mail au public, configurez [un SMTP personnalisé](https://supabase.com/docs/guides/auth/auth-smtp), testez la délivrabilité et activez une protection anti-abus adaptée. Ne donnez aucun accès au tableau de bord Supabase à un lecteur.
- Avant une invitation, provisionnez le compte Auth, vérifiez l’UUID et ajoutez-le à la liste privée dans une nouvelle version du secret. Redéployez avec la version correspondante. Le profil autorise les conversions pour le propriétaire et dix lecteurs au maximum. Ce plafond ne concerne pas les comptes découverte. Les URL de retour doivent correspondre exactement à l’origine du site suivie de `/`. Gardez l’adresse de retour locale si elle est encore utilisée.
- La maintenance s’exécute après les conversions et chaque jour à 03 h 10 UTC. Elle reprend les traitements interrompus, réessaie les suppressions R2 et applique l’échéance de conservation de 120 jours. Aucun courriel de rappel n’est envoyé dans ce profil.

## Redéployer

Le script [deploy-invite](deploy-invite) utilise Docker, gcloud, Node et le projet dédié. Il suppose que les ressources existent déjà et que les dépendances du dossier web sont installées. L’image ne contient que le code, les dépendances, les ressources web publiques et le certificat public de la base. Les paramètres privés proviennent de Secret Manager à l’exécution.

- Projet Google dédié avec Cloud Run, Artifact Registry, Secret Manager, Cloud Scheduler et Text-to-Speech activés. Dépôt Docker et compte de service nommés `liseo-beta`. Le compte de service peut utiliser les services du projet, lire uniquement le secret d’exécution et invoquer la tâche `liseo-beta-queue`.
- Secret `liseo-beta-runtime` au format JSON avec les seuls champs de [app/beta.py](app/beta.py). Utilisez les paramètres du pilote, des secrets aléatoires propres au service pour `SESSION_SECRET` et `WORKER_KEY`, et les UUID autorisés séparés par des virgules. Les clés serveur ne doivent jamais porter le préfixe `VITE_`.
- Les fichiers locaux `.env.auth` et `.env.pg.crt` servent à intégrer l’URL, la clé publique Supabase et le certificat. Le rôle `liseo_pilot_api` reste limité au schéma `liseo_pilot` et au compartiment associé.

Depuis le dossier commercial, indiquez la version du secret vérifiée avant le déploiement.

```sh
export CLOUDSDK_CONFIG="$HOME/.config/gcloud-liseo"
export CLOUDSDK_CORE_PROJECT=liseo-audio
BETA_VERSION=1 ./deploy-invite
```

Le contrôle distant vérifie la connexion SQL, les droits sur les tables, le compartiment R2 et la disponibilité de la voix Google sans synthétiser de texte. Le script préserve la politique d’accès existante. Pour une première installation, gardez le service derrière IAM jusqu’à vérification de la liste des invités et du refus des requêtes anonymes par l’API. Seul le service web doit ensuite être accessible depuis Internet. Conservez les tâches et le stockage privés.

Les conversions démarrent à la demande. Les doubles clics sont regroupés par transaction. Si le démarrage échoue, la consultation de la bibliothèque peut redéclencher le traitement après deux minutes. Le traitement conserve un verrou en base pendant la synthèse. Une interruption en milieu de chapitre peut générer un nouvel appel vocal pour ce chapitre.

Surveillez les dépenses du projet Google, les exécutions du planificateur et les erreurs de file. Le service peut revenir à zéro instance. Les appels, les ressources de calcul, les images de conteneur et le stockage restent soumis aux tarifs des fournisseurs.
