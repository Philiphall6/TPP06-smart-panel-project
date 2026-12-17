# Home Assistant natif sur TPP06 : étude exécutable

Statut au 24 novembre 2026 : **le moteur JavaScript moderne fonctionne sur le
panneau ; aucun tableau de bord Home Assistant n'est rendu nativement**.
Ce dossier n'est ni un navigateur prêt à installer ni une OTA.

## Objectif et périmètre

Afficher le véritable frontend Home Assistant, avec ses cartes et vues, sur le
TPP06 sans déporter le rendu par VNC. Une interface simplifiée qui ne lit que
les entités HA ne remplirait pas cet objectif.

Les essais ne remplacent pas ESPHome, ne prennent pas possession de l'écran,
ne lisent pas le tactile, ne commandent pas les relais et n'utilisent aucun
identifiant Home Assistant. Le processus ESPHome est resté en place pendant
l'essai ARM. Aucun service, démarrage Linux ou firmware n'a été modifié.

## Résultats mesurés

| Essai | Résultat | Limite de ce résultat |
| --- | --- | --- |
| NetSurf 3.11, paquet Ubuntu `3.11-1build5`, rendu RAM sur PC | JSON et horloge fonctionnels ; échec de classes, fonctions fléchées, Promise, Map, Set et autres tests JS modernes | Ce n'est pas un essai de NetSurf compilé pour le panneau |
| Fonctions navigateur dans ce NetSurf | Échec de Custom Elements, Shadow DOM, fetch, stockage local, inscription MutationObserver et exécution du module | `typeof WebSocket` et `typeof requestAnimationFrame` sont vrais, sans preuve de fonctionnement |
| QuickJS 2026-06-04, compilation ARMv5/uClibc adaptée | Les 11 tests JavaScript passent sur le TPP06 ; module avec `await` de premier niveau exécuté | Aucun DOM, rendu HTML/CSS, accès réseau ou stockage navigateur fourni |
| Petit essai JavaScript sur le panneau | Voir `results.json` : durée, allocation moteur et pic RSS | Ces mesures ne prédisent **pas** la mémoire ou la fluidité du frontend HA |

Matériel observé : ARM926EJ-S, ARMv5TEJ, noyau Linux 4.4.192V2.4,
`MemTotal: 97872 kB`, écran 320 × 480. Le BogoMIPS n'est pas une mesure
de fréquence du processeur.

Le frontend HA repose sur des Web Components/Lit et le Shadow DOM :
[documentation de ses composants](https://contributors.home-assistant.io/frontend/architecture/components/).
Se limiter à un seul site ou masquer les menus ne supprime pas ces besoins.

### Ce qui reste à construire pour un vrai navigateur HA

1. Relier QuickJS au DOM et à la boucle d'événements de NetSurf. Les liaisons
   actuelles sont spécifiques à Duktape : ce n'est pas une option de compilation
   permettant de remplacer simplement une bibliothèque.
2. Fournir les fonctions navigateur manquantes : cycle de vie des Custom Elements,
   Shadow DOM et styles associés, modules, stockage et échanges réseau compatibles.
3. Vérifier le rendu CSS réel des cartes HA, la connexion, les interactions et
   les reconnexions ; puis mesurer CPU et mémoire sur une vraie vue HA.
4. Seulement si ces étapes passent, intégrer écran/tactile et retour ESPHome
   avec un propriétaire unique de l'affichage. Les commandes locales doivent
   rester indépendantes du navigateur et du réseau.

Le moteur moderne lève l'obstacle du langage JavaScript, pas celui de la
plateforme navigateur. Cette piste exige un portage important ; les mesures
actuelles ne justifient pas de remplacer le VNC fonctionnel.

## Contenu

- `capabilities.js` : tests de prérequis partagés, wrapper ES5 lisible par NetSurf.
- `netsurf_probe.py` : page de test sur `127.0.0.1`, navigateur en framebuffer
  mémoire (`ram`), rapport JSON, arrêt automatique. Aucun framebuffer physique.
- `quickjs_probe.c` : intégration minimale du moteur, sans API native exposée au JS.
- `bounded_allocator.h` / `allocator_test.c` : allocateur compatible uClibc,
  limites et vérifications d'alignement/comptabilité/realloc.
- `quickjs-2026-06-04-uclibc.patch` : adaptation ciblée des sources amont.
- `build_quickjs_probe.sh` : compilation locale seulement, version épinglée.
- `verify_probe.py` : prérequis, erreur de syntaxe, interruption de boucle,
  épuisement mémoire et taille maximale du script ; à lancer sur PC.
- `results.json` : relevé expurgé de données personnelles.

## Reproduire le moteur sur PC puis ARM

Télécharger les [sources officielles QuickJS](https://bellard.org/quickjs/),
archive `quickjs-2026-06-04.tar.xz`. SHA-256 observé :
`b376e839b322978313d929fd20663b11ba58b75df5a46c126dd19ea2fa70ad2a`.
QuickJS est sous licence MIT ; les sources tierces ne sont pas recopiées ici.

Depuis la racine du dépôt, après extraction dans un répertoire de travail :

```sh
QJS_SRC=/chemin/quickjs-2026-06-04
git -C "$QJS_SRC" apply --check "$PWD/experiments/ha-native/quickjs-2026-06-04-uclibc.patch"
git -C "$QJS_SRC" apply "$PWD/experiments/ha-native/quickjs-2026-06-04-uclibc.patch"
sh experiments/ha-native/build_quickjs_probe.sh "$QJS_SRC" /usr/bin/gcc /tmp/quickjs-probe-host
python3 experiments/ha-native/verify_probe.py /tmp/quickjs-probe-host

gcc -std=c11 -Wall -Wextra -Werror -fsanitize=address,undefined \
  -isystem "$QJS_SRC" experiments/ha-native/allocator_test.c -o /tmp/tpp06-allocator-test
/tmp/tpp06-allocator-test
```

Compilation ARM validée avec la chaîne Bootlin
`armv5-eabi--uclibc--stable-2018.02-2`, GCC 6.4.0, soft-float :

```sh
QJS_CC=/chemin/toolchain/bin/arm-linux-gcc
sh experiments/ha-native/build_quickjs_probe.sh "$QJS_SRC" "$QJS_CC" /tmp/quickjs-probe-armv5
```

Vérifier le fichier ELF : ARMv5TEJ EABI5 soft-float, statique, sans interpréteur
dynamique. Le lanceur ne transfère et n'exécute rien sur un appareil. L'essai
manuel validé consiste à copier le binaire et `capabilities.js` dans un dossier
temporaire du panneau, comparer les empreintes puis exécuter à basse priorité :

```sh
nice -n 10 /tmp/REPERTOIRE_ESSAI/quickjs-probe-armv5 /tmp/REPERTOIRE_ESSAI/capabilities.js
```

Ne pas lancer `verify_probe.py` sur le panneau : ses cas d'épuisement sont
destinés au PC. Ne pas installer ce binaire au démarrage.

Le processus borne le temps CPU à 6 s, interrompt le JS après environ 5 s,
limite l'espace d'adressage à 32 Mio et les allocations du moteur à 12 Mio.
Ces plafonds sont ceux du **test**, pas des recommandations pour HA. L'allocateur
compte les tailles demandées et ses en-têtes, pas le surcoût interne de libc.
Ces précautions ne constituent pas une sandbox de sécurité pour du JS non fiable.

### Deux incompatibilités rencontrées et corrigées

- La chaîne uClibc 2026 testée produit un appel `clock_gettime` non pris en
  charge par ce noyau 4.4 (`Function not implemented`). L'essai utilise donc
  la chaîne compatible 2018, sans remplacement du noyau.
- Cette ancienne uClibc ne fournit pas `malloc_usable_size` ; l'allocateur
  fourni compte ses propres allocations. Le patch désactive les fonctions
  d'allocation par défaut uniquement avec `TPP06_CUSTOM_ALLOCATOR_ONLY` et
  retire un `fenv.h` inutilisé et absent de cette cible soft-float.

## Reproduire le test NetSurf sur PC

Utiliser un binaire NetSurf framebuffer et ses ressources correspondantes :

```sh
python3 experiments/ha-native/netsurf_probe.py /chemin/netsurf-fb /chemin/share/netsurf \
  --library-path /chemin/libs
```

Les paquets Ubuntu ont été extraits dans un répertoire de travail, sans
installation système. Le test utilise une page locale sans authentification,
redirige les cookies et URL dans un répertoire temporaire, désactive le cache
disque et termine NetSurf après le rapport (délai maximal de 15 s).

Source NetSurf également inspectée, commit
[`170d89462442c286f80c0604f30e4c7f2a801265`](https://github.com/netsurf-browser/netsurf/tree/170d89462442c286f80c0604f30e4c7f2a801265)
: `NETSURF_USE_DUKTAPE` et liaisons `content/handlers/javascript/duktape/`.
Cette inspection est distincte du binaire Ubuntu effectivement testé.
