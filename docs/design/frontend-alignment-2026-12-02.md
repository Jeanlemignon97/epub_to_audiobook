# Alignement de l’interface avec les concepts retenus

Les trois images audio sont dans [`concepts/`](concepts/) et leur comparaison
figure dans [`concept-selection.md`](concept-selection.md). Le concept 3,
« File d’attente », reste le choix validé. Pour la préparation, les trois
images et le choix du concept 1, « deux parcours », figurent dans
[`../ui-concepts/2026-11-25-document-preparation/`](../ui-concepts/2026-11-25-document-preparation/).

## Écart constaté

L’interface Gradio précédente présentait tous les réglages vocaux avant la file
audio et les trois modes de préparation comme des contrôles bruts. La
composition, la hiérarchie et la navigation mobile ne correspondaient donc pas
aux images sélectionnées. À 320 px, Gradio cachait même le deuxième onglet sous
un menu de débordement.

## Mise en œuvre

- Audio : zone d’import en premier, file et progression immédiatement après,
  réglages de narration repliables, actions de gestion sous la file.
- Préparation : zone d’import, deux parcours principaux, puis choix local ou
  OpenAI seulement pour la traduction ; analyse et suivi en dessous.
- Style : bleu nuit et ambre du produit, titres et cartes plus lisibles,
  onglets segmentés, cibles tactiles de 48 px minimum, largeur limitée sur grand
  écran et repli explicite sur téléphone.

Les commandes de pause et de téléchargement restent dans le panneau « Gérer un
livre » : Gradio ne permet pas de relier simplement des boutons répétés dans
chaque ligne HTML de la file aux actions serveur existantes. La file conserve
les états, estimations, erreurs et liens de récupération réels.
