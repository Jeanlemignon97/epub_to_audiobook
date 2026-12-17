# Liséo · Test de viabilité de l’offre Essentiel

## À qui proposer le premier essai

Je commencerais avec des lecteurs francophones qui étudient des livres sur la durée, par exemple dans un groupe de lecture ou une formation. Chacun apporte son propre EPUB. Le test porte sur un usage concret. Après une écoute dans les transports, la personne doit pouvoir retrouver un passage pour en discuter et le citer quand l’édition fournit ses pages.

[ElevenReader](https://elevenreader.io/pricing) affiche 10 heures gratuites chaque mois et une offre Ultra à 11 $ par mois. Son [lecteur](https://elevenreader.io/text-reader-app) accepte les EPUB et suit la voix dans le texte. [Voice Dream Reader](https://www.voicedream.com/features) propose notamment la lecture de PDF et d’EPUB sans DRM, le surlignage synchronisé et la reprise sur plusieurs appareils Apple. Ces offres confirment l’existence de la catégorie. Leurs tarifs publics ne renseignent pas sur leur bénéfice.

À 14,99 € pour 400 000 caractères, soit environ 7 h 24 à 900 caractères par minute, demander aux participants pourquoi ils choisiraient Liséo face à l’option gratuite. Vérifier la diction des noms propres, les pauses, les signets, la navigation et la reprise dans un autre format d’écran. Le suivi dans les enregistrements existants est approximatif. La pagination papier nécessite des repères fournis par l’éditeur.

## Combien reste-t-il par abonné actif ?

Simulation hors TVA collectée et avant impôt sur le revenu, selon [le calcul du tableau de bord](app/core/reporting.py) et [le budget vocal](app/narration/domain.py). Aucun revenu de recharge et aucune économie liée aux quotas gratuits. Les montants restent des hypothèses tant que les factures et encaissements réels manquent.

| Poste mensuel | Base retenue |
|---|---:|
| Offre web | 14,99 € |
| [Stripe, carte standard EEE et Billing](https://stripe.com/fr/pricing) | 2,2 % + 0,25 € |
| Provision sociale à vérifier selon le régime de l’EI | 26 % |
| Voix avec réserve pour les nouvelles tentatives et le change | 2,20 € |
| Technique et incidents | 0,50 € + 0,30 € |
| Charges fixes pour l’ensemble, dont 23 € de ChatGPT | 33 € |

[Google Cloud](https://cloud.google.com/text-to-speech/pricing) affiche 4 millions de caractères WaveNet gratuits par mois, puis 4 $ par million. Au tarif marginal, 400 000 caractères facturables coûtent donc 1,60 $ avant suppléments. La gratuité est à partager sur le service. Le coût budgété de 2,20 € est une provision interne. Rapprocher les volumes facturés des quotas, des extraits et des nouvelles tentatives chaque mois.

Pour N abonnés actifs, le reste mensuel en euros est estimé à `7,51282 × N − 33`. Avec des frais de support, d’acquisition et d’exploitation supplémentaires de C euros par abonné et par mois, remplacer 7,51282 par `7,51282 − C`. Inclure le temps de travail dans la décision.

| Abonnés | Ventes | Reste estimé | Par abonné | Budget mensuel supplémentaire total pour conserver 6 € chacun |
|---:|---:|---:|---:|---:|
| 10 | 149,90 € | 42,13 € | 4,21 € | Objectif manqué de 17,87 € |
| 22 | 329,78 € | 132,28 € | 6,01 € | 0,28 € |
| 25 | 374,75 € | 154,82 € | 6,19 € | 4,82 € |
| 50 | 749,50 € | 342,64 € | 6,85 € | 42,64 € |
| 100 | 1 499,00 € | 718,28 € | 7,18 € | 118,28 € |

Les charges modélisées sont couvertes dès cinq abonnés. Le seuil de 6 € par abonné est atteint à 22 abonnés sans charges supplémentaires et à 65 avec 1 € de frais supplémentaires par mois et par personne. Si gagner un client coûte 12 € et qu’il reste six mois, l’acquisition seule absorbe 2 € par mois. Même à volume élevé, la contribution plafonne alors à 5,51 € avant les frais fixes.

Si le prix reste à 14,99 € TTC et qu’une TVA de 20 % s’applique, le calcul sur le chiffre d’affaires HT avec Stripe sur le TTC donne 4,34 € par personne à 25 abonnés, toutes les autres hypothèses inchangées. Le taux de TVA et les cotisations sont à confirmer pour l’activité et les autres revenus de l’entreprise. Voir les [taux de TVA](https://www.economie.gouv.fr/particuliers/impots-et-fiscalite/gerer-mes-autres-impots-et-taxes/tva-quels-sont-les-taux-de-votre-quotidien), la [franchise en base](https://entreprendre.service-public.gouv.fr/vosdroits/F21746) et le [régime micro-social](https://entreprendre.service-public.gouv.fr/vosdroits/F37353).

## Décision proposée

1. Recruter dix lecteurs par recommandation, dont quelques personnes hors du cercle proche. Comparer les mêmes passages dans Liséo et dans une solution concurrente. Utiliser des livres ou extraits que chacun est autorisé à traiter.
2. Mesurer le retour la deuxième semaine et le temps de support par utilisateur. Demander à chaque lecteur de retrouver une phrase écoutée la veille et noter les difficultés.
3. Une fois les prérequis commerciaux vérifiés, tester 14,99 € sur un mois. Comme premier signal, chercher trois acheteurs qui renouvellent réellement le deuxième mois sur les dix participants. Une simulation Stripe ou une déclaration d’intention ne compte pas comme un achat.
4. Si cette première cohorte renouvelle, répéter sur un groupe plus large et rapprocher les coûts des factures. Sinon, étudier les abandons et un achat ponctuel par volume avant de financer la publicité ou une application native.
