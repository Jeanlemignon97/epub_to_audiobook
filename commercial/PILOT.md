# Décision de lancement

## Avant d’ouvrir aux lecteurs

- Valider les mentions légales et les CGV avec la personne responsable, le régime de TVA et l’activité de l’EI. Vérifier la médiation, le parcours de résiliation et de rétractation, les droits sur les contenus convertis et les licences des voix.
- Documenter les sous-traitants, lieux de traitement, durées de conservation, effacement à la demande et sauvegardes. Les livres restent privés. Aucune invitation n’est envoyée par ces scripts.
- Tester deux comptes indépendants sur le service hébergé. Contrôler l’accès direct aux fichiers, le retour OAuth et OTP, les erreurs réseau et la reprise de conversion, les rappels, l’expiration, la résiliation et la réactivation. Tester les échecs de paiement et les événements Stripe en double. Vérifier le traitement manuel des remboursements et litiges.
- Installer le site sur un vrai iPhone et un vrai Android. Tester le passage ordinateur vers téléphone, le verrouillage de l’écran, les écouteurs, les interruptions, la minuterie et la qualité sur réseau mobile. Contrôler qu’une session fermée ne redonne pas accès aux livres dans l’interface.

## Essai à dix lecteurs invités

Chaque lecteur choisit un texte dont il détient les droits. Faire écouter les mêmes passages français avec les voix anonymisées du [protocole](VOICES.md), dans un ordre aléatoire. Noter la préférence sans dévoiler le fournisseur. Demander ensuite une écoute de quinze minutes et un exercice de reprise sur un autre appareil. Recueillir les résultats sans le livre ni son titre.

| Mesure | Réponse à recueillir |
|---|---|
| Première conversion | Réussite sans assistance, temps et incident rencontré |
| Compréhension | Note sur 5, pauses, noms propres et prononciations gênantes |
| Confort | Note après quinze minutes, fatigue ou arrêt anticipé |
| Navigation | Temps pour retrouver un court passage, écart de reprise en secondes |
| Intention d’achat | Évaluer le prix de 14,99 € avec WaveNet G, puis l’intérêt pour 200 000 caractères Azure supplémentaires à 7,99 € |
| Fidélisation | Retour volontaire après une semaine et après un mois |

## Suivi de la marge

Avec 25 abonnés à 14,99 €, les [hypothèses de gestion](BILLING.md#estimation-de-gestion) donnent environ 6,19 € par abonné avant impôt et sans TVA. Cette projection suppose 33 € de frais fixes, 2,20 € de provision WaveNet par abonné, aucune vente supplémentaire et aucune économie liée aux quotas gratuits. À 22 abonnés, l’estimation atteint 6,01 €. À 25 abonnés, le coût vocal moyen doit rester sous 2,39 € pour garder la cible de 6 €. Recalculer avec les factures d’infrastructure, le support, les cotisations, la CFE et le régime fiscal réels.

Pour remplacer la provision vocale par des montants mensuels attribués aux comptes, préparez un CSV privé avec l’en-tête `month,id,voice_eur`. Utilisez le mois UTC au format AAAA-MM, l’identifiant pseudonymisé du tableau de bord et un montant en euros avec point décimal. Exécutez `python -m app.voice_costs fichier.csv` dans l’environnement de la base concernée. L’import remplace le montant fourni pour le mois, sans ajouter deux fois la dépense. N’envoyez aucun CSV au dépôt. Rapprochez le total des factures des fournisseurs.

**Décision à prendre après les essais**. Ne pas ouvrir les ventes si la qualité de lecture fatigue les testeurs, si les contrôles de confidentialité ou de facturation échouent ou si la marge de 6 € ne tient pas avec les frais observés. L’estimation ne constitue pas un revenu garanti.
