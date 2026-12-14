# Le lecteur privé

Les [écrans personnels](../../docs/design/concept-selection.md) regroupent dépôt, couvertures, progression et reprise dans la file. Le lecteur commercial reprend ces repères et place la reprise au premier plan. Fond nuit #0a1422, encre #f8fafc, ardoise #17263a, légendes #b8c3d1, ambre #f7a928 et validation #65d99a. La police du système garde les commandes familières. Georgia distingue le texte du livre. Les couvertures et une illustration de livre en ondes identifient la lecture. Les textes et les listes s’alignent à gauche.

| Planche | Organisation |
|---|---|
| A · Étagère | [couvertures en grille] [lecteur centré] |
| B · Reprise | [en-tête] [écoute en cours] [file] puis [texte et commandes] |
| C · Atelier | [sommaire à gauche] [contenu à droite] |

## Choix avant développement

Les trois planches vectorielles explorent chacune les six mêmes écrans. Les aperçus sont schématiques. Les actions et les textes s’étendent avec leur contenu dans le produit.

* [A · Étagère](A.svg) rend les couvertures faciles à reconnaître. La grille oblige à chercher le livre en cours et fragmente le texte du lecteur. Les tuiles devront passer sur une colonne lorsque les libellés grandissent.
* **[B · Reprise](B.svg) retenu**. Le lecteur retrouve en une action son dernier passage. Le premier bloc présente la décision principale, puis une liste verticale conserve les repères de la file existante. Les contrôles de lecture, l’import guidé, le solde et le pilotage restent lisibles avec du texte agrandi. Une même composition se réutilise sur les six écrans avec un second volet sur grand écran. Le coût supplémentaire est la mémorisation de la dernière lecture.
* [C · Atelier](C.svg) accélère le passage entre vues sur ordinateur et facilite le suivi financier. Le menu permanent réduit trop la largeur du texte sur téléphone et impose une navigation de remplacement.

On remplace les cartes génériques par une seule mise en avant, des lignes séparées et une vraie table des matières. La forme d’onde sert à identifier l’écoute. La progression réelle reste chiffrée. Les seuils communs sont 600, 840 et 1200 pixels CSS. Le contenu est plafonné à 70 rem et les formulaires à 36 rem.

## Vérification de la réalisation

L’écran vide donne accès à un récit d’essai. La couverture, le dernier passage, la position et la reprise précèdent ensuite les autres livres. Le lecteur juxtapose les commandes et le texte à partir de 840 px, puis les empile sur petite fenêtre. Les titres sélectionnés sont repris intégralement hors du menu natif. La courbe est illustrative et la position précise se règle avec le curseur.

Les tests [de mise en page](../web/tests/responsive.spec.ts) vérifient les sept fenêtres 320×640, 390×844, 600×900, 1024×1366, 844×390, 1366×1024 et 640×320 avec des échelles de texte de 100 et 130 %. Les simulations incluent marges système, hauteur réduite du clavier, texte français long, erreurs et chargement. Les premiers contrôles ont révélé des zones tactiles inférieures à 48 pixels et des sélecteurs trop petits dans WebKit. Les minima sont désormais explicites. Le [scénario de lecture](../web/tests/journey.spec.ts) convertit le livre d’essai et vérifie l’audio et la reprise dans un second contexte sur les deux moteurs.

L’inspection visuelle de développement a porté sur Safari dans le simulateur iPhone 16, un petit écran Android émulé avec WebView et des fenêtres de tablette en portrait et paysage. Une vérification sur téléphones physiques reste au programme du [pilote](../PILOT.md).
