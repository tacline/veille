# Ma veille : guide

## Comment ça marche
- Toutes les heures, GitHub lance `veille.py`. Le script lit les flux listés dans `feeds.json` et publie la page.
- La page est en ligne à l'adresse `https://TON-PSEUDO.github.io/veille/`.

## Ajouter ou retirer une source
1. Sur github.com, ouvre ton dépôt **veille**, puis le fichier `feeds.json`.
2. Clique sur le crayon ✏️ pour le modifier, puis sur **Commit changes**.
3. Attends environ 1 minute que la page se mette à jour.

Une source s'écrit sur une ligne de ce type :
`{"name": "Nom affiché", "url": "https://adresse-du-flux-rss"},`

Pour suivre une chaîne YouTube :
`https://www.youtube.com/feeds/videos.xml?channel_id=ID_DE_LA_CHAINE`

## Forcer une mise à jour
Dans le dépôt, va dans **Actions**, puis **Mise à jour de la veille**, puis **Run workflow**.

## Installer la page sur ton téléphone
- **Android (Chrome)** : ouvre la page, menu ⋮, puis **Ajouter à l'écran d'accueil**.
- **iPhone (Safari)** : ouvre la page, bouton Partager, puis **Sur l'écran d'accueil**.

## En local, sans Internet côté GitHub
Double-clique sur `Ma veille.bat`.
