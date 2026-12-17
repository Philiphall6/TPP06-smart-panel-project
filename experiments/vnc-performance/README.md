# Rendu VNC et gestes — essai du 24 novembre 2026

But : réduire le travail inutile de LVGL sans remplacer le vrai tableau de
bord Home Assistant. Le client conserve une zone distante de 320 × 424 pixels
et un retour local indépendant. Le serveur, les cartes HA et les relais ne
sont pas modifiés par cet essai.

## Protocole de rendu

`tests/web_view_render_benchmark.cpp` utilise le vrai moteur LVGL, un écran
RGB565 en mémoire et le tampon `Surface` du composant. Il compare l'ancien
tampon/redessin intégral avec le nouveau suivi des différences. Chaque image
est comparée pixel par pixel au tampon attendu, y compris les zones que le
nouveau chemin décide de ne pas redessiner.

Quatre séquences déterministes sont répétées : bloc 32 × 32, un seul pixel
dans une image complète, image complète identique, image entièrement changée.
Le compteur mesure les pixels effectivement transmis à la fonction de flush
LVGL ; ce n'est pas une estimation basée seulement sur les rectangles demandés.

Le binaire ARMv5 statique est exécuté séparément, à priorité réduite, avec une
limite de 20 secondes de CPU et 32 Mio d'espace d'adressage. Aucun accès à
`/dev/fb0`, au tactile, aux relais ou au réseau. ESPHome est resté actif pendant
la mesure ; il n'a pas reçu d'OTA. Les résultats sont dans
[`results-20261124.json`](results-20261124.json).

Le temps inclut la copie de contrôle et les comparaisons mémoire. Il n'inclut
ni le transport VNC, ni le serveur Chromium, ni le pilote du véritable écran.
**Ne pas convertir ces chiffres en FPS garantis ou en latence tactile.**

Pour reproduire, conserver le `surface.h` d'avant modification, un dossier
LVGL, son `lv_conf.h` et les artefacts correspondants d'une compilation de la
fixture. Tous les chemins sont des paramètres explicites :

```sh
python3 tests/web_view_render_benchmark.py ANCIEN_SURFACE LVGL LV_CONF LIBLVGL
python3 tests/build_web_view_arm_benchmark.py COMPILE_COMMANDS LVGL LV_CONF ANCIEN_SURFACE TOOLCHAIN SORTIE
```

Le second script ne contacte aucun appareil. Copier/exécuter son résultat
sur un panneau est une étape séparée, à surveiller. Le compilateur ARM utilisé
pour cet essai isolé est Bootlin ARMv5/uClibc stable 2018.02-2 ; il ne remplace
pas la chaîne de compilation du firmware ESPHome.

## Validation des gestes

`tests/web_view_damage_pointer.cpp` vérifie sous ASan/UBSan les limites du
tampon, les zones modifiées, leur regroupement, 1 000 cas fragmentés, les clics,
le défilement vertical dans les deux sens, le déplacement horizontal,
l'annulation, l'appui maintenu et un échec temporaire de transmission.

La fixture ESPHome/LVGL `tests/fixtures/web_view_runtime.yaml` se connecte à un
faux serveur RFB local. Elle passe par le vrai client VNC et le vrai chemin
d'événements LVGL. Le serveur exige exactement 17 événements de pointeur :
clic, trois crans vers le bas, trois vers le haut, geste horizontal. Aucun
clic de défilement ni événement du bouton Retour ne doit arriver au serveur.
Les deux variantes, première image colorée et première image entièrement
noire, passent. Déconnexion, serveur silencieux et 100 ouvertures/fermetures
sont également contrôlés.

```sh
python3 -m unittest discover -s tests -p test_web_view.py -v
python3 tests/web_view_rfb_fixture.py PROGRAMME_FIXTURE
python3 tests/web_view_rfb_fixture.py PROGRAMME_FIXTURE --black-first
```

Ces tests n'utilisent pas le tableau de bord ni les appareils de l'utilisateur.
La gestuelle physique et la fluidité de bout en bout nécessitent encore un
essai après installation, notamment sur les cartes qui interceptent la molette.

## Latence de présentation — 26 novembre 2026

Le client VNC officiel n'est pas remplacé. Le composant présente les changements
à la demande du client, avec un secours après 16 ms sans nouveaux pixels.
L'ancien espacement de présentation de 50 ms passe à 16 ms ; la boucle ESPHome
utilise au plus 8 ms d'intervalle tant que la vue est ouverte, puis restaure son
réglage précédent. `update_delay: 0ms` évite le regroupement des animations dans
le client. Il s'agit toujours d'un tampon unique, pas d'un double tampon atomique.

`tests/web_view_latency_fixture.py` sert des images numérotées au vrai client
VNC dans une instance ESPHome/LVGL native isolée. Le callback de flush LVGL,
remplacé uniquement dans cette fixture, observe le dernier pixel de la zone
distante et compare son horodatage monotone à celui de l'envoi du serveur local.
Aucune connexion à HA, aucun geste et aucun accès à un appareil physique.

Les fixtures `web_view_host.yaml` + `web_view_latency.yaml` sous `tests/fixtures/`
s'assemblent dans un profil ESPHome host de test, avec les sources locales,
le header `web_view_latency.h` et un secret VNC fictif. Le runner reçoit ensuite
le chemin du programme compilé. Pour le contrôle des gestes, remplacer le
package de latence par `web_view_runtime.yaml` et utiliser le runner RFB existant.

Deux passages de la référence et un passage final, tous avec la barre Retour
historique de 56 pixels, donnent les résultats de
[`latency-20261126.json`](latency-20261126.json). Les petites mises à jour passent
d'une médiane de 32–49 ms à 24,7 ms ; les images entières fragmentées passent
de 54–57 ms à 48,2 ms. La phase des timers explique une partie de la variation.
Les 60 marqueurs arrivent dans l'ordre, sans image finale perdue.

Ce résultat mesure **le chemin logiciel sur PC**, pas la latence ressentie sur
le TPP06. Le plafond de demandes du client officiel reste de 20/s et les cartes
lourdes, le Wi-Fi, Chromium et l'écran réel ne sont pas inclus dans la mesure.
Les tests de gestes vérifient également le retour à l'intervalle de boucle
initial après Retour, perte de connexion, expiration et ouvertures répétées.
