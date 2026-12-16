# Lecture et livres audio · V0 privée

Le convertisseur personnel reste indépendant. L'application commerciale accepte un EPUB sans DRM par import, ne publie rien et reste en mode test. Le site installable et les futurs clients Flutter partagent le contrat OpenAPI. Les textes, livres et progressions sont privés. Les clés des fournisseurs restent côté serveur.

## API partagée et responsabilités

Le [contrat OpenAPI](openapi.json) décrit les routes sous `/api/v1`. Il génère les types [TypeScript](web/src/contract.ts) et le [client Dart](dart/README.md). Les clients lisent le catalogue, les prix en centimes et les soldes sur `GET /account`, et la liste des voix sur `GET /voices`. Ils n’ont besoin d’aucune clé de synthèse vocale. Une même identité Supabase donne accès à la bibliothèque privée depuis les deux clients.

Les deux points d’entrée, [FastAPI](app/main.py) et [Cloud Run Jobs](app/jobs.py), utilisent la [même composition](app/composition.py). Un futur client Flutter accède aux fonctions de lecture et de conversion via HTTP. Il n’a besoin d’aucun secret Google, Stripe ou R2.

| Couche | Responsabilité |
|---|---|
| [Règles de narration](app/narration/domain.py) et [sélection](app/narration/application.py) | Catalogue, allocation des caractères, limites des extraits et exclusion des chapitres déjà produits avec la bonne voix. |
| [Bibliothèque](app/core/library.py) et [traitement](app/core/worker.py) | Droits, import, lecture, extraits, file, renouvellement du bail et reprise après interruption. Les appels vocaux sont exécutés hors de la transaction de réservation. |
| [Compte](app/core/identity.py), [paiements](app/core/commerce.py), [soldes](app/core/ledger.py) et [pilotage](app/core/reporting.py) | Accès, abonnements, réservations, remboursements et marge estimée. La [maintenance](app/core/maintenance.py) gère les rappels et la conservation. |
| [Contrats internes](app/core/ports.py) | Décrivent le stockage, la synthèse, le paiement et les transactions indépendamment des fournisseurs. |
| [Adaptateurs](app/adapters/) | SQLAlchemy, Supabase, Stripe, Brevo ou Resend et Google Cloud. Le [stockage](app/storage.py) et le [moteur audio](app/media.py) implémentent les mêmes contrats en local et en hébergement. |
| [Routes livres](app/books.py), [compte](app/billing.py) et [session](app/auth.py) | Validation HTTP, identité vérifiée, cookies, plages audio et traduction des [erreurs](app/http_errors.py) en réponses HTTP. |

Le [stockage SQL](app/adapters/sql.py) verrouille le compte avant de modifier ses soldes. Le reçu, la réservation et la mise en file sont validés ensemble. Le traitement publie chaque chapitre sous un identifiant unique. Une tâche qui a perdu son bail ne peut pas écraser le résultat d’une autre.

Les [tests d’architecture](tests/test_architecture.py) vérifient les dépendances, la réutilisation d’un extrait sans nouvelle synthèse et le démarrage du traitement sans FastAPI. Les tests d’intégration couvrent les accès simultanés et les clients HTTP.

## Suivi de la conversion

Les clients web et mobile utilisent les mêmes champs de `GET /api/v1/books`. La progression couvre la sélection à produire, en excluant les chapitres déjà prêts avec cette voix. Chaque réponse audio validée fait avancer la part du chapitre en cours selon la taille de la portion traitée. Le serveur estime le temps restant d’après les caractères traités depuis la prise en charge du travail.

| État | Affichage |
|---|---|
| `queued` | En attente |
| `running`, `eta: null` | Calcul du temps restant |
| `running`, `eta > 0` | Pourcentage et estimation en secondes |
| `running`, `eta: 0` | Finalisation de la dernière piste, 99 % au maximum |
| `ready` | Sélection enregistrée, 100 % |

Les réponses intermédiaires ne créent aucune piste et ne modifient pas le quota réservé. Lors d’une reprise ou d’un échec, la progression revient au dernier chapitre enregistré. Seuls les chapitres publiés sont décomptés du solde final du lecteur. Un fournisseur vocal peut facturer les requêtes déjà effectuées, y compris si l’enregistrement de la piste échoue.

## Reprise après une réponse perdue

Créer un UUID par intention utilisateur et l’enregistrer avant le premier envoi. Réutiliser cet UUID et les mêmes données tant que la réponse reste incertaine. Un nouveau clic volontaire après confirmation peut constituer une nouvelle commande. Deux clés différentes ne désignent pas nécessairement la même intention.

| Action | Identifiant | Effet d’une répétition |
|---|---|---|
| `POST /books` | En-tête `Idempotency-Key` | Un même EPUB retrouve sa fiche sur le compte, même avec deux clés différentes ou après expiration du reçu. |
| `POST /books/{id}/preview` | Même en-tête | Extrait privé déjà généré, sans nouvelle synthèse ni consommation supplémentaire. |
| `POST /books/{id}/convert` | Même en-tête | État courant du livre, sans nouvelle réservation, même si sa voix a changé depuis. |
| `POST /portal` | Même en-tête et corps `{"cancel_pending":true}` ou `false` | En local, fixe l’état désiré. En hébergement, ouvre le portail Stripe avec une clé dérivée, la résiliation s’effectue dans Stripe. |
| `POST /checkout` | UUID `request_id` dans le corps | Même commande pour le même compte et le même produit. Une commande et un reçu de paiement distincts assurent la déduplication. |
| `PUT` préférences, lecture et favoris | État cible | La dernière écriture reçue prévaut. La répétition à l’identique conserve la date de lecture. |
| `DELETE /books/{id}` | Identifiant de livre | Une seule suppression. Une demande ultérieure peut répondre 404. |

L’empreinte SHA-256 du fichier reste associée à la fiche du lecteur jusqu’à sa suppression. Le nom du fichier et le conteneur multipart ne changent pas cette empreinte. Pour les anciennes fiches sans empreinte, Liséo compare le titre, l’auteur, les titres et textes des chapitres et la couverture lors du prochain import. Un ancien découpage différent peut donc donner une nouvelle fiche. Aucune fusion automatique des fiches historiques n’est effectuée. L’empreinte reste privée sur le serveur.

Les [reçus](app/core/receipts.py) d’import, d’extrait, de conversion et du portail local durent 24 heures par compte. Une clé utilisée pour une autre commande dans ce périmètre donne 409. Si une synthèse est en cours, attendre le délai `Retry-After` avant de réessayer avec la même clé. Après 15 minutes sans résultat, vérifier l’état avant de demander un nouvel extrait. Un échec définitif d’extrait porte `Idempotency-Status: failed`. Un livre supprimé ne peut être restauré par une répétition. Les extraits sont privés et inscrits pour suppression dès leur création. La maintenance purge les reçus expirés.

Le web conserve une empreinte et la clé dans l’onglet en cas de coupure. Après 24 heures, vérifier la bibliothèque ou le statut de la commande avant un nouvel envoi. Les [commandes Stripe](BILLING.md) ont leur propre registre. Si un traitement s’arrête après un appel vocal externe mais avant l’écriture du chapitre, une reprise peut provoquer un nouvel appel fournisseur. Cette limite doit rester couverte par la provision pour incidents.
