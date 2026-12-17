# Six chantiers de fiabilisation — état des travaux

État des quatre premiers lots, 25 novembre 2026. **Pas une nouvelle release ni
une OTA indépendante prête à installer.** Les premiers lots étaient préparés
localement ; le premier essai matériel et sa récupération sont décrits ci-dessous.

**État actuel : service de relais indépendant installé.** Après récupération du
premier essai uClibc incompatible (`ENOSYS`), les deux candidats musl ont passé
leurs diagnostics sur le noyau réel. Un doublon inactif a été retiré après
vérification de deux copies PC. Une nouvelle confirmation sur place/UART a permis
une transaction fraîche puis un seul reboot Linux. Le service répond `Ready`,
ESPHome est sain et son API expose les 33 entités ; le YAML de Builder est aligné
sur le backend service. Environ 20,5 Mio restent libres après installation.
Les essais d'appuis sont demandés à l'utilisateur ; la perte du réseau et l'arrêt
de l'interface ne sont pas encore qualifiés. Voir le
[compte rendu courant](25-migration-relais-linux.md#état-courant--service-indépendant-installé-essais-physiques-à-terminer).

Historique avant cet essai, 25 novembre : une **OTA en pilote direct**, distincte de la
migration Linux ci-dessous, a été compilée sur Mint et sa configuration préparée
dans Builder, sans envoi au panneau. Les trois corrections d'interface proposées
et les diagnostics relais y sont intégrés. La migration indépendante n'est pas
terminée : le contrôle réel a notamment révélé l'absence de `stat` et `sha256sum`
dans le shell du panneau, utilisés par les scripts candidats. Voir le
[point de contrôle et les limites](25-migration-relais-linux.md#contrôle-complémentaire-du-25-novembre--ota-directe-distincte).

Suite du même jour : l'OTA d'interface est maintenant installée et vérifiée,
toujours en mode direct. Une couche de contrôle compatible Linux minimal et son
prérequis BusyBox privé sont préparés dans les sources ; le vrai client ESPHome
et le service ARMv5 sont compilés, non envoyés. La transaction candidate réutilise
maintenant les copies vérifiées et conserve la réserve de 8 Mio. Ses interruptions
sont testées sur fichiers temporaires ; le parcours guidé est maintenant raccordé
dans un onglet dédié, avec bascule, contrôle et reboot distincts. Sa qualification
sur place reste à faire. Voir le
[complément outils et compilation](25-migration-relais-linux.md#suite-du-25-novembre--outils-minimaux-et-vrais-binaires-candidats).

| Chantier | Préparé dans ce lot | Reste avant utilisation sur le panneau |
| --- | --- | --- |
| 1. Boutons indépendants | Moteur partagé ; supervision séparée ; correction musl ; nouvelle transaction et reboot réalisés ; service `Ready`, client/API vérifiés et YAML Builder aligné | Confirmer l'interface et les appuis physiques, puis qualifier les pertes HA/Wi-Fi et l'arrêt/blocage de l'interface |
| 2. Diagnostics/reprise | Causes de refus et disponibilité exposables par capteurs ; reprise locale des erreurs transitoires conservée ; reconnexion du client sans répétition de commande | Présentation dans l'interface, procédure de reprise du service après défaut matériel |
| 3. Compatibilité | Contrat GPIO/touches/ABI, plus de comparaison à un numéro exact de noyau pour les relais | Extension aux autres composants et qualification des variantes ; pas de certification générale |
| 4. OTA | Plan sur le fichier sélectionné : structure ELF, taille, SHA-256, espace temporaire + éventuelle copie précédente | Contrôle dans le récepteur, transaction durable, validation du nouveau processus et retour ESPHome précédent |
| 5. USB maintenance | Inventaire gadget distinct des pilotes USB hôte ; aucune activation | Vérifier modules/configuration noyau, câblage et coexistence ADB, puis essai physique autorisé |
| 6. Infrarouge | Sonde de capacités LIRC, requête de lecture uniquement | Interroger sur place, valider l'émission optique puis un code connu avant exposition HA |

## 1. Un seul propriétaire des relais

Le nouveau `RelayEngine` contient les opérations déjà utilisées par le composant :
lecture evdev 32 bits, anti-rebond, commutation locale, relecture GPIO, voyants,
impulsions, détection de concurrence et récupération des lectures `/proc` transitoires.
Les tests rejouent les mêmes scénarios avec et sans adaptateur ESPHome.

Le prototype [`device/relay-service`](../../device/relay-service/main.cpp) est un
processus de premier plan. Il ne lance pas ESPHome, Tuya, un shell, un réseau ou
un redémarrage. Sans argument il affiche seulement son aide. Son mode explicite
`--serve-switch` est limité à F1/F2/F3 → relais 1/2/3, voyants suivant les relais,
mode marche/arrêt, **pas encore de configuration d'impulsion par IPC**. Le nouveau
mode `--supervise-switch` ajoute une supervision indépendante, décrite dans la
[préparation de migration](25-migration-relais-linux.md). `--status` interroge
seulement le socket existant et ne lance aucun moteur.

Les niveaux des relais sont lus au démarrage et préservés à l'arrêt ; les voyants
peuvent être synchronisés au démarrage autorisé. Le verrou historique
`/var/run/tpp06-local-relays.lock` est partagé avec le mode direct : deux instances
coopérantes ne doivent jamais écrire simultanément. Tuya ne respecte pas ce verrou :
sa détection reste bloquante, sans le tuer ni le relancer automatiquement.

L'IPC candidat est `AF_UNIX/SOCK_SEQPACKET`, accessible à root seulement : répertoire
0700, socket 0600, vérification `SO_PEERCRED`. Pas de port TCP. Messages bornés :

```text
V2 STATUS
V2 SET 1 0 <echeance_monotone_ms>
V2 SET 3 1 <echeance_monotone_ms>
```

Les chevrons désignent un entier décimal, pas une chaîne littérale. Le client fixe
l'échéance à l'heure Linux `CLOCK_MONOTONIC` + 500 ms ; le service refuse une
commande déjà expirée ou dont l'échéance dépasse cette fenêtre. Ainsi, un `SET`
resté en attente avant `accept()` n'est pas exécuté tardivement au réveil du service.
Cette vérification a lieu avant l'appel au pilote ; ce n'est pas une garantie
temps réel si le noyau se bloque ensuite pendant une opération matérielle.

Réponse : `V2 accepted available fault relay1 relay2 relay3 mute errno diagnostic`.
`mute` vaut `0`, `1` ou `-1` (inconnu). Le client vérifie longueur, version, bornes,
booléens et diagnostic ASCII. Le prototype V1 n'est pas accepté par ce client.
Les états sont les derniers niveaux GPIO lus, pas une mesure des contacts ; si
`available=0`, ils ne sont pas une preuve de commande possible. Pas de `TOGGLE`
réseau, commande shell, modification de GPIO arbitraire ni répétition automatique
après déconnexion. Quatre clients maximum, attente de paquet bornée à 250 ms ; la
boucle des touches continue pendant cette attente. Un défaut reste consultable.

### Client ESPHome candidat

`backend: direct` reste la valeur par défaut : aucun YAML existant ne bascule
automatiquement. Le nouveau `backend: linux_service` conserve les trois switches
et leurs identifiants, mais n'ouvre aucun GPIO, evdev ni verrou matériel. Il ne
lance pas le service et ne se rabat **jamais** sur le pilote direct.

Le [package candidat](../../esphome/packages/relay-service-client-experimental.yaml)
regroupe les canaux et les diagnostics. Il est destiné à **remplacer**, après
préparation de la migration, l'inclusion du package direct. Il n'est ajouté à
aucune configuration personnelle ou de production par ce lot.

- Les lectures `STATUS` sont non bloquantes, à intervalle cible de 500 ms. Une
  requête expire après 500 ms ; un état vieux d'au moins 1,5 s n'autorise plus de
  commande, même si la boucle ESPHome n'a pas encore repris.
- Chaque connexion vérifie le chemin privé et l'UID du serveur. Après changement
  de PID, une nouvelle lecture est imposée avant toute commande.
- Un seul `SET` est en vol. Aucun second ordre n'est mis en file et aucun `SET`
  n'est répété après erreur. Si l'écriture réussit mais que la réponse est perdue,
  le client relit ensuite l'état par `STATUS`, sans nouvelle écriture.
- Les switches publient les niveaux renvoyés par le service, jamais un succès
  supposé à l'envoi. En panne, leurs dernières valeurs restent mémorisées ; le
  capteur **Commande relais disponible** passe à faux. Ce capteur est distinct de
  la disponibilité de l'appareil ESPHome dans HA. L'interface doit s'appuyer sur
  `control_available()` ou ce capteur pour griser les commandes.
- `control_enabled: false` signifie **observation côté client**. Cela ne désactive
  pas les touches physiques d'un service lancé explicitement avec `--serve-switch`.
  En mode direct, le même réglage conserve son sens historique : aucune commande
  de relais ni de voyant par le pilote.
- Le candidat service est limité au mode switch, à F1/F2/F3 → 1/2/3 et aux voyants
  suivant les relais. Les permutations, impulsions, autres entrées ou voyants
  désactivés sont refusés à la validation, pas ignorés silencieusement.

**Ne pas installer ce service avec l'actuel pilote direct actif.** L'OTA ESPHome
seule ne réalise pas la migration Linux. La supervision séparée et le hook de
démarrage sont préparés, **désactivés sans mise en service explicite**. Il reste
à qualifier sur le panneau le parcours de l'assistant : ensemble vérifié et
marqueur final, reboot séparé confirmé, vérification des appuis et de la
publication HA. Les pertes de réponse sont simulées, pas les coupures électriques
sur YAFFS2. Le reboot Linux peut modifier les sorties. Arrêter le client ne
ferme que son socket, sans arrêter le service ni modifier les sorties.

L'assistant sait maintenant préparer les sauvegardes et candidats séparément,
avec contrôle ELF/SHA-256 et journal privé, puis vérifier une préparation
interrompue en lecture seule. Ce parcours n'active rien et n'a pas été exécuté
sur le panneau. Il ne valide pas le backend compilé ou la cohérence d'une copie
à chaud ; voir ses [limites détaillées](25-migration-relais-linux.md).

Les essais matériels à planifier : arrêt de HA ; perte Wi-Fi ; arrêt et blocage
de l'interface ; reprise OTA ; démarrage à froid hors réseau. La séparation de
processus ne protège pas d'un noyau bloqué ni d'une coupure d'alimentation.

## 2–3. Diagnostics et compatibilité vérifiable

Le [package de diagnostic](../../esphome/packages/relay-diagnostics.yaml) est
optionnel et ne commande rien. Il expose une disponibilité de commande séparée
des derniers états connus, ainsi que les causes de refus : machine incompatible,
contrôleur GPIO différent, touches mal associées, sorties/polarités incompatibles,
verrou indisponible, concurrence Tuya, lecture de processus temporairement impossible,
événement incomplet et échec d'écriture/relecture.

Le contrôle des relais compare le contrat établi par le
[relevé DTB/NAND/Linux](23-cartographie-gpio.md), pas la version ESPHome ou un hash
global du DTB. Le phandle est résolu contre le contrôleur, pas supposé constant.
Un sous-système optionnel absent, par exemple l'IR, ne doit pas bloquer les relais.
Les inconnues physiques du relevé ne deviennent pas des GPIO utilisables.

## 4. OTA : premier précontrôle, pas encore de retour automatique

[`tools/tpp06_ota_preflight.py`](../../tools/tpp06_ota_preflight.py) s'exécute dans
l'environnement Python ESPHome et ne contacte aucun appareil. Il utilise le même
vérificateur ELF que les hooks de compilation/envoi. L'espace fourni doit provenir
du système de fichiers **du panneau**, pas du PC :

```text
python tools/tpp06_ota_preflight.py IMAGE --available-bytes OCTETS_LIBRES
```

L'option `--previous-copy-bytes` ajoute le coût d'une copie du programme précédent.
L'ancien programme en cours n'est jamais compté comme espace récupérable. La réserve
du plan est de 2 Mio. Le rapport donne l'empreinte du fichier inspecté et refuse une
variation observée pendant son calcul. Il ne signe pas le firmware et ne garantit
ni son jeu d'instructions complet ni son fonctionnement à l'exécution.

**Ce plan n'est pas encore intégré au récepteur OTA** : il faudra remesurer l'espace
à l'envoi, vérifier l'empreinte sur le fichier reçu, refuser les erreurs de
`fsync`/fermeture, préserver une version ESPHome réellement validée, puis confirmer
la santé locale du nouveau programme sans dépendre de HA. Le retour devra être
borné, journalisé et limité à ESPHome précédent, jamais à Tuya. Ne pas considérer
le champ `space_sufficient` comme une autorisation de redémarrer.

## 5. Console USB : qualification, pas activation

L'inventaire de capacités passe au format 2 et conserve la lecture des anciens
rapports format 1 ; leurs nouveaux champs apparaissent `not_observed`, jamais
« absent » par déduction. Il examine UDC, configfs, `ttyGS0`, FunctionFS/ADB et les
modules **gadget** ACM/série, sans lire les secrets ni charger de module.

Dans les systèmes de fichiers A/B extraits de la NAND, `usb_f_fs.ko` et `cdc-acm.ko`
ont été retrouvés, mais pas `usb_f_acm.ko`, `u_serial.ko` ni `g_serial.ko` sous ces
noms. Cela n'exclut pas un support intégré au noyau. `cdc-acm` côté hôte ne suffit
pas à créer un port série gadget côté panneau. Le modèle gadget et ses prérequis
sont décrits dans la [documentation Linux USB série](https://docs.kernel.org/usb/gadget_serial.html).

Il faut encore confirmer le support du noyau installé, la liaison physique au
connecteur et la coexistence avec l'ADB USB. Aucun `getty`, compte sans mot de passe,
modification de gadget ou remplacement du noyau n'est préparé pour activation.
Une console gadget nécessite un Linux fonctionnel : ce n'est pas un UART de secours
du bootloader lorsque Linux ne démarre plus.

## 6. IR : distinguer capacités annoncées et émission réelle

[`device/tpp06-ir-probe.c`](../../device/tpp06-ir-probe.c) ouvre uniquement
`/dev/lirc0` en lecture seule, exige un périphérique caractère et utilise seulement
`LIRC_GET_FEATURES`. L'argument explicite est `--query-features`. Pas d'écriture,
de réglage de porteuse, d'ouverture de GPIO ou de chargement de module.

La sonde distingue émission par impulsions, réglage de porteuse et réception MODE2
annoncés, conformément à [l'API LIRC](https://docs.kernel.org/userspace-api/media/rc/lirc-get-features.html).
Elle indique toujours `IR_OPTICAL_TEST=not_performed`. Le DT et le lien pilote
identifient GPIO16 comme émission ; ce n'est pas une preuve d'émission optique ni
d'un récepteur. Aucun bouton d'émission HA n'est ajouté avant l'essai physique.

## Vérifications locales

Les suites ciblées couvrent le moteur direct et autonome, les contrats matériels,
les formats IPC, l'inventaire, le précontrôle ELF/espace et la sonde LIRC simulée.
Les tests d'intégration utilisent le vrai client, le traitement serveur et le
moteur sur des `socketpair` locaux, avec tous les accès matériels simulés :
absence de service, arrêt du client pendant les appuis, recréation du client,
changement de PID, réponses invalides ou perdues, expiration, commande non
répétée, observation seule et débordement du compteur de temps. Ils incluent
AddressSanitizer/UndefinedBehaviorSanitizer. Aucun test ne lance `--serve-switch`,
n'ouvre le socket de production ni n'accède au panneau.
La suite complète sous ESPHome 2026.11.0 compte **445 tests : 444 réussis,
1 ignoré, aucun échec**. Les 10 tests graphiques Tk ont été exécutés sur Mint,
avec les accès au panneau simulés ; seul l'import GitHub opt-in reste ignoré.
Les tests ciblés relais/client/supervision couvrent également les
relances bornées, le verrou de maintenance, le refus d'un ancien PID réutilisé,
le démarrage avant une panne réseau et les marqueurs invalides. Ils incluent
les contrôles mémoire et les cas d'expiration de commande.
Les messages d'installation/redémarrage des tests de l'assistant
proviennent de transports simulés, pas d'opérations sur le panneau.
Les exécutables candidats du service et de la sonde ont aussi été compilés en
ARMv5 EABI5 statique. Une configuration minimale avec le package client et les
diagnostics a également été générée et compilée par ESPHome en ARMv5 statique ;
le contrôle ELF final est passé. Ce programme de validation sans interface
personnelle n'a été ni exécuté ni transféré.
**Compilation et tests simulés ne valent pas validation sur le panneau.** Les
binaires restent dans `build/` et ne sont pas des mises à jour à installer.
