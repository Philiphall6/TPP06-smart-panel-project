# Vue web Home Assistant — ouverture depuis le logo

Fonction expérimentale, à compiler et valider avant installation. Aucun
changement automatique du panneau, du serveur Home Assistant ou du démarrage.

## Utilisation prévue

- Toucher le logo Home Assistant existant en haut à gauche pour ouvrir la vue.
- La commande ESPHome **Ouvrir Home Assistant** permet aussi de l'ouvrir à
  distance depuis Home Assistant ; elle utilise exactement la même vue.
- La couleur et l'animation du logo restent celles de l'interface locale.
- Le tableau de bord occupe **320 × 424 pixels**.
- Une ligne locale **Retour ESPHome**, haute de 32 pixels, reste en bas.
- Retour ferme la connexion VNC et révèle la page locale précédente.
- Un serveur absent ou une connexion sans image revient au local après
  20 secondes. Une déconnexion détectée ou la veille ferme également la vue.
- Un tableau de bord statique n'est pas considéré comme une panne.

Le retour local ne ferme pas la session HA du navigateur serveur. Il ne
déconnecte pas l'utilisateur HA et n'arrête pas l'add-on.

## Pourquoi cette intégration ne partage pas le framebuffer

Le client VNC officiel écrit dans un **écran mémoire distinct**. Le composant
`tpp06_vnc_view` présente ce tampon comme une image LVGL. LVGL reste l'unique
propriétaire du framebuffer et du tactile physiques. La validation officielle
interdisant VNC et LVGL sur le même écran n'est pas contournée.

La vue VNC n'arrête ni les commandes locales ni ESPHome. Avec le backend
`linux_service`, les boutons physiques et les relais restent dans leur service
Linux indépendant ; le backend historique `direct` reste dans ESPHome.
Aucune suspension Linux et aucun basculement de Tuya.
Le tampon supplémentaire mesure 271 360 octets ; ce n'est pas la consommation
totale de VNC/LVGL. Les clics de la barre Retour ne sont jamais transmis à HA.
Le package utilise une barre de 32 pixels ; la substitution
`tpp06_vnc_return_bar_height: "56"` permet de conserver une ancienne barre de
56 pixels. La hauteur autorisée reste comprise entre 32 et 56 pixels, toujours
sous la zone distante de 320 × 424 pixels.

La commande distante n'ouvre pas la vue au démarrage et ne commande aucun
relais. Une fois la vue ouverte, la barre **Retour ESPHome** reste entièrement
locale et ferme seulement la session VNC du panneau.

## Configuration côté ESPHome

Ajouter `tpp06_vnc_view` à la liste `external_components`, depuis la même
révision que le package expérimental `esphome/packages/web-browser.yaml`.
Inclure ce package en complément de `tpp06-lvgl-modern.yaml` ; ne jamais
installer le package seul, ni remplacer la configuration personnelle complète.

Configurer les substitutions `tpp06_vnc_host` et `tpp06_vnc_port` avec le serveur
VNC réel. L'adresse par défaut est une adresse de documentation, pas un serveur.
Placer `tpp06_vnc_password` dans le fichier local `secrets.yaml`.

Ne pas ajouter `touchscreen_id` dans `vnc` : les événements sont filtrés par
la zone distante LVGL. Ne pas donner `tpp06_display` comme écran VNC ; le
package utilise `tpp06_web_view`, qui ne touche aucun périphérique Linux.

Le secret VNC est incorporé au programme compilé : `!secret` évite de publier
le secret dans le YAML, mais ne chiffre pas le firmware.

## Connexion automatique et tableau de bord dédié

Utiliser l'add-on [VNC Web Browser](https://github.com/MindFreeze/ha-vnc-web-browser).
Le navigateur tourne sur le serveur ; le panneau est son client VNC, pas un
navigateur HTML autonome. Il ne lui faut donc pas le mot de passe HA.

1. Créer un utilisateur Home Assistant dédié au panneau, non administrateur.
2. Dans le tableau de bord dédié « TPP06 », ajouter la vue `TPP06`
   fournie dans l'exemple (`/dashboard-tpp06/tpp06`). Les vues personnelles
   déjà présentes sont conservées.
3. Créer le jeton longue durée depuis le compte dédié, pas depuis le compte
   administrateur. Le jeton représente cet utilisateur : aucun champ `user`
   supplémentaire n'est nécessaire pour cette méthode d'authentification.
4. Renseigner le jeton dans `displays[].ha_access_token` de l'add-on, **pas dans
   ESPHome**, ni dans une URL, un journal ou un dépôt GitHub.
5. Régler l’URL complète du tableau de bord, la résolution `320x424`, la
   profondeur `16`, `view_only: false` et un mot de passe VNC.

La ressource HACS `hass-swipe-navigation` permet de passer d’une vue à l’autre
avec un glissement horizontal. Pour le VNC, le pilotage arrive comme un
événement souris : le dashboard TPP06 active donc explicitement
`enable_mouse_swipe`. La configuration appliquée est équivalente à :

```yaml
swipe_nav:
  enable: true
  enable_mouse_swipe: true
  enable_on_subviews: true
  animate: swipe
  animate_duration: 180
  prevent_default: true
  swipe_amount: 20
  wrap: true
```

Un glissement vers la gauche ouvre la vue suivante et vers la droite la vue
précédente. La ligne locale « Retour ESPHome » reste en dehors de cette zone.

### Défilement vertical et commandes tactiles

Le client distingue les gestes avant d'envoyer un clic au navigateur :

- **Glisser vers le haut/bas** fait défiler le contenu de la vue, si celui-ci
  dépasse la hauteur disponible. Le geste est converti en événements de molette
  VNC, sans clic gauche parasite sur les cartes traversées.
- **Glisser horizontalement** conserve les événements de déplacement souris
  utilisés par `hass-swipe-navigation`. Cette extension doit rester activée
  côté HA ; VNC seul ne change pas les vues.
- **Toucher brièvement** produit un clic au relâchement.
- **Maintenir environ 350 ms, puis déplacer** permet de manipuler un curseur,
  notamment vertical, sans déclencher le défilement de la page.
- Quitter la zone distante ou perdre le contact annule le clic en attente.
  La barre Retour reste locale, hors de la zone du navigateur.

Il s'agit d'un défilement par molette, pas d'un écran tactile natif du navigateur :
pas de promesse d'inertie ou de défilement pixel par pixel comme un téléphone.
Une carte qui intercepte la molette peut faire défiler son propre contenu ;
glisser dans l'espace de la page permet alors de défiler la vue.

### Réduction du travail de rendu

Le tampon compare les pixels reçus et conserve les zones réellement modifiées
par blocs de 16 × 16 pixels. Les images identiques ne déclenchent plus de redessin.
Les zones voisines sont regroupées, avec au plus huit rectangles transmis à
LVGL et un rectangle englobant en secours si l'image est très fragmentée.
La présentation est demandée après décodage d'une mise à jour VNC, avec un
secours après 16 ms sans nouveaux pixels si le client retarde son rappel
(notamment juste après le démarrage). Ce tampon unique ne garantit pas une
présentation atomique de l'image entière. Le délai de 50 ms du composant est remplacé
par un espacement minimal de 16 ms, sans attente bloquante. Le package configure
`update_delay: 0ms` et `max_update_delay: 50ms` pour ne pas attendre la fin d'une
animation avant de la montrer. La première image complète, même noire, est acceptée.

Pendant l'ouverture du navigateur, l'intervalle de boucle ESPHome est plafonné
à 8 ms, puis rétabli à sa valeur précédente au retour, à la déconnexion ou à
l'expiration du délai de connexion. Une valeur utilisateur déjà plus courte
n'est pas modifiée. Ce n'est pas une boucle active sans repos.

**16 ms ne signifie pas 60 images/s** : le client VNC officiel d'ESPHome
2026.11.1 conserve notamment un espacement minimal de 50 ms entre les demandes
d'images. Le réseau, Chromium et le travail de rendu limitent encore le débit.
Le client officiel n'est pas remplacé par un fork dans cette optimisation.

Un essai comparatif avec le vrai moteur LVGL, en mémoire sur le processeur du
panneau, vérifie l'égalité des pixels après chaque image. Sur 50 images :

| Modification | Pixels redessinés avant | Après |
| --- | ---: | ---: |
| Bloc de 32 × 32 | 6 784 000 | 51 200 |
| Un pixel dans une image complète | 6 784 000 | 12 800 |
| Image complète identique | 6 784 000 | 0 |
| Image entièrement différente | 6 784 000 | 6 784 000 |

Cet essai isolé ne touche pas le framebuffer physique et ne mesure **ni le réseau,
ni la latence tactile de bout en bout**. Les pages animées, les caméras et un
changement complet de vue restent coûteux. Les résultats bruts et le protocole
se trouvent dans [`../../experiments/vnc-performance/`](../../experiments/vnc-performance/).

Exemple à adapter dans les options de l'add-on (valeurs fictives, aucun accès réel) :

```yaml
displays:
  - url: "http://homeassistant:8123/dashboard-tpp06/tpp06?kiosk"
    resolution: "320x424"
    port: 5901
    depth: 16
    view_only: false
    pull_to_refresh: false
    browser_args: "--force-dark-mode --force-device-scale-factor=0.70 --window-size=457,606 --start-maximized"
    ha_access_token: "REMPLACER_LOCALEMENT_PAR_LE_JETON_DU_COMPTE_PANNEAU"
vnc_password: "REMPLACER_LOCALEMENT"
```

L'origine/port de HA doivent correspondre à votre installation. Les options
de l'add-on ne sont pas le YAML ESPHome : ne pas supposer qu'elles acceptent
les mêmes balises `!secret`. VNC classique ne retient que les 8 premiers
octets du mot de passe et ne chiffre pas l'affichage : réserver au LAN de
confiance ou utiliser un tunnel sécurisé. Ne pas publier VNC sur Internet.
Ne pas activer/exposer `cdp_port` : il donne accès au navigateur sans
authentification supplémentaire.

## Mode kiosque : deux couches différentes

Chrome est déjà lancé en kiosque par l'add-on, ce qui masque sa propre barre.
Pour masquer **l'en-tête et le menu HA**, une solution est l'extension
[kiosk-mode](https://github.com/NemesisRE/kiosk-mode), à installer séparément
dans HA. L'option `?kiosk` nécessite cette extension ; elle n'est pas une
fonction native de l'URL Home Assistant. Ne pas masquer les menus des autres
utilisateurs/tableaux de bord par une configuration globale.

Un exemple de tableau de bord portable est fourni dans
[`../../examples/home-assistant/tpp06-dashboard.yaml`](../../examples/home-assistant/tpp06-dashboard.yaml).
Il ne contient ni jeton, ni identifiant personnel ; remplacer les entités.
Masquer les menus n'est **pas** une restriction des droits : les autorisations
restent celles du compte associé au jeton, pas celles des cartes visibles.

## Validation et limites

Les tests hôtes couvrent le tampon RGB565 et les limites de coordonnées, les
timeouts, le retour local et l'absence d'accès aux périphériques matériels.
Le fixture RFB local permet de vérifier l'ouverture via le logo, une image
reçue du client VNC officiel (y compris une première image noire), le bouton
Retour, les clics, les deux sens de défilement vertical et le geste horizontal.
Il vérifie les 17 événements de pointeur attendus, la perte de connexion,
l'attente d'un serveur muet et 100 cycles d'ouverture/fermeture, sans HA ni
commande de relais. Les tests C++ du tampon et des gestes passent également
sous AddressSanitizer et UndefinedBehaviorSanitizer.

Ces tests ne certifient pas encore la fluidité ni le tactile du panneau réel.
La navigation web et les commandes HA demandent le serveur et le réseau ;
les boutons physiques locaux doivent être validés pendant un essai sur place.
Le prototype n'est pas ajouté aux imports de la release stable. Une préparation
dans un Builder personnel est distincte de ces tests et ne doit pas être
confondue avec une OTA installée.

## Exemple de tableau de bord TPP06

Le [modèle public](../../examples/home-assistant/tpp06-dashboard.yaml) est un
exemple à adapter à vos propres entités : relais 1 à 3, météo, diagnostics,
bip, luminosité et BLE. Il ne modifie pas automatiquement « Aperçu » ni les
autres tableaux de bord. Créer une sauvegarde privée avant toute adaptation.
Les scripts et captures d'une installation personnelle ne sont pas distribués.
