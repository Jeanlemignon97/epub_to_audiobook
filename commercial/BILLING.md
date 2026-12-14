# Paiements et suivi de la V0 privée

## Simulation locale

En mode local, le premier accès simule un abonnement payé pour 30 jours. Le portail bascule entre résiliation en fin de période et maintien de l’accès. Après échéance, une nouvelle souscription simule le renouvellement. Aucun débit, renouvellement automatique ou envoi de courriel réel. Les chiffres locaux incluent ces simulations.

## Configuration de test hébergée

Utiliser un environnement Stripe de test dédié. Définir `MODE=cloud`, `APP_URL` (adresse publique HTTPS du lecteur), `STRIPE_SECRET_KEY` (préfixe `sk_test_`) et quatre tarifs distincts. Aucune remise ni taxe supplémentaire dans cette simulation.

| Variable du tarif | Paiement | Volume |
|---|---|---|
| STRIPE_PRICE_ESSENTIAL | 14,99 € par mois | 400 000 caractères |
| STRIPE_PRICE_200 | 4,99 € unique | 200 000 caractères |
| STRIPE_PRICE_400 | 8,99 € unique | 400 000 caractères |
| STRIPE_PRICE_800 | 16,99 € unique | 800 000 caractères |

Configurer le portail pour gérer le moyen de paiement et résilier en fin de période, sans changement de formule. Déclarer `POST /api/v1/webhooks/stripe` avec le format d’événement complet Clover (2026-02-25.clover). Renseigner `STRIPE_WEBHOOK_SECRET` avec le secret de signature de cette destination. Événements à activer selon le [guide des abonnements Stripe](https://docs.stripe.com/billing/subscriptions/webhooks) et le [guide Checkout](https://docs.stripe.com/checkout/fulfillment).

- `invoice.paid` ouvre la période payée. `invoice.payment_failed` signale un échec de renouvellement.
- `customer.subscription.updated` et `customer.subscription.deleted` indiquent la résiliation. L’échéance payée reste acquise.
- `checkout.session.completed` crédite une recharge réglée par carte pour une commande reconnue.

Réutiliser le même UUID de requête lors des tentatives d’un même achat. Deux requêtes concurrentes pour la même offre partagent la session encore ouverte. Un nouvel achat après confirmation demande un nouvel UUID. Avant une nouvelle souscription, le serveur vérifie aussi les [abonnements en cours chez Stripe](https://docs.stripe.com/api/subscriptions/list). À chaque renouvellement il relit [l’état de résiliation](https://docs.stripe.com/api/subscriptions/object) pour tolérer la réception des événements dans le désordre. Seul un événement signé de test valide le paiement côté serveur. Les remboursements bancaires, litiges et changements de prix demandent une réconciliation manuelle dans cette V0.

La conversion réserve d’abord le quota du mois, puis les recharges les plus anciennes. La part inutilisée revient à son crédit d’origine sans prolongation du délai. Le solde mensuel expire à l’échéance. Les recharges restent liées au compte pendant douze mois calendaires, utilisables uniquement avec un abonnement actif. Le 29 février devient le 28 février l’année suivante.

## Courriels et conservation

Configurer `MAIL_PROVIDER` avec [brevo](https://developers.brevo.com/reference/send-transac-email) ou [resend](https://resend.com/docs/api-reference/emails/send-email), `MAIL_FROM` avec une adresse vérifiée et `MAIL_API_KEY` côté serveur. La file transactionnelle retente les envois en échec. Les courriels utilisent des libellés génériques sans le titre ni le texte du livre.

Exécuter `billing.maintenance()` régulièrement, idéalement chaque minute pour les courriels. Le traitement rattrape le rappel applicable à J+90 ou J+113 après la fin des droits. À J+120 les livres et progressions sont supprimés. Les écritures financières et les recharges encore valides subsistent. Une réactivation avant J+120 préserve la bibliothèque. Dès J+120, la réactivation déclenche elle-même la suppression si le traitement périodique a pris du retard.

## Estimation de gestion

Le tableau combine le revenu mensuel récurrent des abonnements actifs et les recharges du mois UTC en cours. Le taux de départ mesure la part des abonnés en début de mois ayant perdu leurs droits. Les données par compte sont pseudonymisées.

La simulation applique les hypothèses suivantes, à valider avant commercialisation. Elle retient une provision de 26 %, frais de paiement de 2,2 % + 0,25 € par opération, infrastructure de 0,50 € et incidents de 0,30 € par abonné, frais fixes mensuels de 33 € dont 23 € pour ChatGPT. En l’absence de coût vocal mesuré, la réserve vaut 2,20 € par tranche proportionnelle de 400 000 caractères avec un minimum de 2,20 € par abonné actif. La marge par abonné est calculée avant arrondi. Le budget disponible correspond au résultat estimé diminué de 6 € par abonné actif. Un budget négatif déclenche une alerte.
