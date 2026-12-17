# Une vraie page pendant l’écoute

![Trois propositions pour Liséo](comparaison.png)

Cette planche compare des propositions. Elle ne modifie pas le lecteur. Les trois vues emploient un passage illustratif de « La traversée » et des valeurs fictives.

La question centrale est celle du repère. Une feuille imprimée possède un numéro permanent. Un écran de téléphone contient beaucoup moins de mots qu’une tablette, surtout avec du texte agrandi. Donner au même numéro ces deux rôles ferait perdre au lecteur soit le confort, soit le passage qu’il a noté.

## Ce que contient le livre étudié

Le fichier « Amplifiez votre ministère » est un EPUB 2. Le premier chapitre de la version déjà importée compte 22 832 caractères et 87 paragraphes ou titres. Il dure environ 18 minutes. Le fichier contient 15 références à des images. L’inspection n’a trouvé ni fichier PDF, ni liste de pages ou cibles de page NCX, ni synchronisation audio dans le livre. Un numéro ajouté par Liséo ne serait donc pas une référence fiable à une édition papier. Pour les fichiers qui les fournissent, les [repères de page EPUB](https://www.w3.org/TR/epub-33/#sec-nav-pagelist) sont à privilégier.

Le prototype actuel divise le texte en passages de longueur voisine. Il donne 32 repères dans ce chapitre. Il ne garantit pas qu’un passage entier tienne dans la fenêtre. La copie de travail de Liséo conserve le texte et la couverture. Pour retrouver les illustrations et les styles de l’éditeur, il faudrait repartir de l’EPUB original, en filtrant les scripts et ressources externes. Le texte préparé pour la voix peut différer de l’original, notamment quand on retire des éléments de navigation.

## Comparaison

| Option | Point fort | Limite | Effort et usage |
|---|---|---|---|
| [A · Feuille fixe](A.svg) | La pagination du PDF est identique sur chaque écran. | Sur cette planche, le corps du texte est de 10,5 unités, contre 18 pour B. Une personne qui agrandit devra déplacer la feuille. | Utile pour un vrai PDF. Convertir les EPUB créerait une seconde mise en page à maintenir. |
| [B · Page adaptable](B.svg) | Une feuille visible à la fois, sans long défilement. Les marges et la police suivent les préférences. | Le nombre de pages affichées varie. Il faut un repère indépendant du découpage de l’écran. | Meilleur premier choix pour lire et écouter sur téléphone. Prévoir un recalcul après rotation et changement de police. |
| [C · Livre ouvert](C.svg) | La double page reproduit la sensation du livre et garde l’audio discret. | Deux colonnes trop étroites fatiguent les yeux et compliquent la lecture agrandie. | Variante de B sur grand écran, si les deux pages restent lisibles. Revenir à une feuille en largeur réduite. |

## Recommandation à discuter avant de développer

Commencer avec B, un fond papier ou sombre, le titre courant, des marges et le son dans une barre compacte. Tourner la page au geste, au bouton ou au clavier. Proposer C sur les grandes fenêtres. Réserver A aux documents déjà en PDF.

Un repère stable désigne le même début de passage pour une même édition, quel que soit l’écran. L’utilisateur note par exemple « chapitre 1, repère 19 ». Un signet interne mémorise aussi l’endroit exact du texte et la seconde d’écoute. Si un livre possède des pages d’éditeur, utiliser leur numérotation en précisant l’édition.

Un changement manuel de page suspend le suivi sans déplacer la piste. L’action « Revenir à la voix » ramène au passage lu. La reprise audio reste indépendante de la page parcourue. Les pistes existantes donnent seulement une estimation. Avant de promettre le changement automatique de page, mesurer les écarts sur plusieurs extraits, puis étudier des repères temporels générés avec l’audio.

### Test décisif avant de choisir

Sur téléphone, ouvrir le passage en cours, lire deux pages sans déplacer le texte horizontalement ni verticalement, puis noter son repère. Agrandir la police, passer sur ordinateur et retrouver la même phrase. Revenir à la voix sans couper le son. Vérifier également l’accès aux illustrations, les accents et les paragraphes très longs. La préférence visuelle seule ne valide pas cette expérience.

## Décision pour le lecteur

Après comparaison, le choix validé est B et C pour les livres sans pagination imprimée. Aucun numéro de référence ne sera inventé. Le lecteur compose une feuille ou une double page selon la largeur disponible, la police et la hauteur. Il conserve la position dans le texte quand le découpage change. Si l’éditeur donne des repères de pagination, ceux-ci priment pour les citations, même lorsque plusieurs feuilles à l’écran sont nécessaires pour une page imprimée. Les exemples de numéros présents sur les maquettes sont purement illustratifs.
