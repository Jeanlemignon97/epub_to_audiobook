# Lecture et livres audio · V0 privée

Le convertisseur personnel reste indépendant. L'application commerciale accepte un EPUB sans DRM par import, ne publie rien et reste en mode test. Le site installable et les futurs clients Flutter partagent le contrat OpenAPI. Les textes, livres et progressions sont privés. Les clés des fournisseurs restent côté serveur.

## API partagée et responsabilités

Le [contrat OpenAPI](openapi.json) décrit les routes sous `/api/v1`. Il génère les types [TypeScript](web/src/contract.ts) et le [client Dart](dart/README.md). Les clients lisent le catalogue, les prix en centimes et les soldes sur `GET /account`, et la liste des voix sur `GET /voices`. Ils n’ont besoin d’aucune clé de synthèse vocale. Une même identité Supabase donne accès à la bibliothèque privée depuis les deux clients.

- [Domaine](app/narration/domain.py) • Catalogue, affectation des crédits, limites des extraits et provisions de coût. Ce code se teste sans réseau ni base de données.
- [Cas d’usage](app/narration/application.py) • Le démarrage d’une conversion ignore les chapitres déjà générés avec la bonne voix. Il choisit le solde et dépend du contrat `ConversionPort`.
- [Adaptateur SQL](app/narration/sql.py) • La réservation et la mise en file utilisent la même transaction que le reçu. Le verrou du compte protège les soldes. Les tâches ont un bail et conservent les chapitres terminés.
- [API](app/books.py) • Authentification par dépendance FastAPI, validation des données, droits, gestion des transactions et réponses HTTP. Les modules de paiement et de bibliothèque contiennent encore du code métier et d’accès aux données. La séparation en couches se poursuit progressivement.
- [Stockage](app/storage.py) et [synthèse](app/media.py) • Les objets restent privés. Les clés des fournisseurs sont côté serveur.

## Reprise après une réponse perdue

Créer un UUID par intention utilisateur et l’enregistrer avant le premier envoi. Réutiliser cet UUID et les mêmes données tant que la réponse reste incertaine. Un nouveau clic volontaire après confirmation peut constituer une nouvelle commande. Deux clés différentes ne désignent pas nécessairement la même intention.

| Action | Identifiant | Effet d’une répétition |
|---|---|---|
| `POST /books` | En-tête `Idempotency-Key` | Même livre. L’empreinte porte sur les octets de l’EPUB, indépendamment du multipart. |
| `POST /books/{id}/preview` | Même en-tête | Extrait privé déjà généré, sans nouvelle synthèse ni consommation supplémentaire. |
| `POST /books/{id}/convert` | Même en-tête | État courant du livre, sans nouvelle réservation, même si sa voix a changé depuis. |
| `POST /portal` | Même en-tête et corps `{"cancel_pending":true}` ou `false` | En local, fixe l’état désiré. En hébergement, ouvre le portail Stripe avec une clé dérivée, la résiliation s’effectue dans Stripe. |
| `POST /checkout` | UUID `request_id` dans le corps | Même commande pour le même compte et le même produit. Une commande et un reçu de paiement distincts assurent la déduplication. |
| `PUT` préférences, lecture et favoris | État cible | La dernière écriture reçue prévaut. La répétition à l’identique conserve la date de lecture. |
| `DELETE /books/{id}` | Identifiant de livre | Une seule suppression. Une demande ultérieure peut répondre 404. |

Les [reçus](app/receipts.py) d’import, d’extrait, de conversion et du portail local durent 24 heures par compte. Une clé utilisée pour une autre commande dans ce périmètre donne 409. Si une synthèse est en cours, attendre le délai `Retry-After` avant de réessayer avec la même clé. Après 15 minutes sans résultat, vérifier l’état avant de demander un nouvel extrait. Un échec définitif d’extrait porte `Idempotency-Status: failed`. Un livre supprimé ne peut être restauré par une répétition. Les extraits sont privés et inscrits pour suppression dès leur création. La maintenance purge les reçus expirés.

Le web conserve une empreinte et la clé dans l’onglet en cas de coupure. Après 24 heures, vérifier la bibliothèque ou le statut de la commande avant un nouvel envoi. Les [commandes Stripe](BILLING.md) ont leur propre registre. Si un traitement s’arrête après un appel vocal externe mais avant l’écriture du chapitre, une reprise peut provoquer un nouvel appel fournisseur. Cette limite doit rester couverte par la provision pour incidents.
