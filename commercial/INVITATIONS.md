# Liséo en ligne sur invitation

L’interface et l’API résident sur le même service HTTPS Cloud Run à Paris. Le site de connexion est public. La bibliothèque, la lecture, les extraits et la conversion exigent une identité Supabase confirmée et inscrite sur la liste privée. Un cookie signé et limité aux médias permet au lecteur de demander une plage de la piste audio.

## Essayer sur téléphone

1. Ouvrez l’adresse HTTPS de la bêta dans votre navigateur. Demandez un lien avec l’adresse invitée.
2. Ouvrez le dernier lien reçu dans ce même navigateur, sur cet appareil. Si la messagerie ouvre son navigateur intégré, copiez le lien dans le navigateur qui a émis la demande.
3. Vérifiez le solde dans **Compte**. Importez un EPUB dont vous détenez les droits ou utilisez le livre de démonstration. Sélectionnez un seul chapitre pour le premier essai.
4. Écoutez un extrait avec Google WaveNet G puis lancez la conversion. Le texte sélectionné est envoyé au service vocal Google en Europe. Les appels au service vocal, y compris les extraits, peuvent coûter de l’argent à l’exploitant.
5. Fermez la page, rouvrez la bibliothèque puis vérifiez la lecture et la reprise sur un second appareil connecté.

La bêta utilise les données du pilote PostgreSQL et R2. Elle ne copie pas les fichiers des versions personnelles du Mac. Évitez de faire tourner simultanément le pilote local connecté à la même file. La version personnelle indépendante reste utilisable.

## Comptes et facturation

- Le build sur invitation demande uniquement un lien pour un compte existant. Un compte Supabase seul ne donne aucun droit dans Liséo. Le serveur compare l’identifiant vérifié à `BETA_USER_IDS`.
- Chaque nouveau lecteur invité reçoit une période unique de 30 jours et 400 000 caractères. Un lecteur déjà présent conserve ses droits et son échéance. Une nouvelle connexion ne crée aucun crédit.
- Les paiements, recharges, webhooks Stripe, courriels métier et accès administrateur sont désactivés dans ce profil. Les e-mails de connexion sont gérés par Supabase Auth. Avant d’accueillir des lecteurs externes, configurez [un SMTP personnalisé](https://supabase.com/docs/guides/auth/auth-smtp), testez la délivrabilité et activez une protection anti-abus adaptée. Ne donnez aucun accès au tableau de bord Supabase à un lecteur.
- Avant une invitation, provisionnez le compte Auth, vérifiez l’UUID et ajoutez-le à la liste privée dans une nouvelle version du secret. Redéployez avec la version correspondante. Le profil accepte au maximum le propriétaire et dix lecteurs. Les URL de retour doivent correspondre exactement à l’origine du site suivie de `/`. Gardez l’adresse de retour locale si elle est encore utilisée.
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
