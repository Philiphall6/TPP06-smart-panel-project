# Migration vers les relais indépendants — préparation et essais

## État courant : service indépendant installé, essais physiques à terminer

Après une nouvelle confirmation de présence sur place avec récupération UART,
la variante musl optimisée a été installée par une **nouvelle transaction** :
11 sauvegardes fraîches, 4 candidats vérifiés, diagnostic sans matériel des deux
binaires depuis leurs copies préparées, puis un seul redémarrage Linux demandé.
Les anciennes transactions n'ont pas été rejouées.

Le contrôle après redémarrage constate :

- service de relais indépendant disponible, réponse IPC `Ready`, sans défaut ;
- superviseur distinct avec son worker, sans reprise après crash observée ;
- ESPHome `0.2.0-dev.relay-musl.20261125` en état `esphome-healthy` ;
- API chiffrée accessible, les 33 entités conservées et la commande relais disponible ;
- fichiers installés, marqueurs, politiques, préférences et sauvegardes conformes ;
- environ **20,5 Mio libres** après installation, sans lancement du contrôleur Tuya.

Le YAML personnel de Builder a ensuite été sauvegardé et aligné sur le programme
installé : `backend: linux_service`, version de projet et options de compilation
compacte. Les 88 fichiers de composants existants restent inchangés ; les 17
fichiers du composant `host` corrigé sont placés dans un nouveau dossier local,
référencé uniquement pour `host`. Les entités, réglages personnels et références
de secrets sont conservés. La configuration proposée est équivalente au candidat
compilé, hors chemins locaux de compilation, et sa validation ESPHome passe.
**Aucune OTA Builder n'a été envoyée.**

Le service séparé est donc réellement en fonctionnement, pas seulement compilé.
Cela ne prouve pas encore les appuis physiques, l'affichage visible, le démarrage
à froid hors réseau ou le maintien des commandes pendant l'arrêt/blocage de
l'interface. Les essais d'appuis ont été demandés à l'utilisateur ; aucune coupure
Wi-Fi/HA ni arrêt de l'interface n'a été effectué pour les simuler. Aucun ordre
de commutation distant n'a été envoyé pendant cette qualification.

Une observation de 90 secondes a relevé des changements de niveau sur les trois
sorties, sans changement de worker ni de processus d'interface. Aucune commande
n'a été envoyée par l'observateur. Les niveaux GPIO seuls ne permettent pas
d'attribuer une commutation à une touche plutôt qu'à HA ou à l'écran : la
confirmation de l'utilisateur et la qualification hors réseau restent distinctes.

Les 25 tests de transaction et 3 tests de diagnostic ont été relancés avec succès
avant l'activation, en complément de la suite complète précédente. Les copies
privées de récupération restent conservées. **Ce n'est pas une certification de
la restauration NAND, du parcours ADB public ou des autres variantes de panneau.**

## Historique : premier essai interrompu, retour au pilote direct

L'essai sur le panneau du 25 novembre 2026 a rencontré une incompatibilité
d'exécution, malgré les contrôles ELF et les tests sous émulation : avec la
toolchain Bootlin uClibc 2026.08-1 utilisée pour les candidats, `lstat()` et
`fstat()` renvoient `ENOSYS` (38) sur ce noyau 4.4. Une sonde de lecture compilée
avec la même toolchain le reproduit ; `open()` fonctionne sur les mêmes chemins.
Le désassemblage confirme maintenant l'appel ARM `statx` (numéro 397), sans
repli dans ces fonctions après `ENOSYS`. **Ces anciens candidats
ne doivent pas être proposés en OTA ni réinstallés en l'état.**

Les outils privés de vérification ont été installés et vérifiés, les 11 fichiers
d'origine sauvegardés et les 4 candidats contrôlés. La bascule a été effectuée,
puis un seul reboot Linux demandé. Le service n'a pas atteint l'état prêt ; le
superviseur a conservé l'interface en maintenance, sans démarrer Tuya. Les trois
sorties sont restées à zéro lors des relevés.

Une récupération manuelle distincte a restauré le programme et le lanceur
ESPHome précédents depuis leurs sauvegardes contrôlées, après vérification de
l'absence de service et de pilote actifs. Les fichiers de migration défaillants
ont été déplacés vers des noms inactifs, pas supprimés. Les sauvegardes restent
conservées. Le démarrage de l'ancien ESPHome a été demandé sans nouveau reboot
Linux ; l'API expose à nouveau les 33 entités et le pilote indique `Ready`.
Le YAML personnel de Builder n'a pas été modifié. L'utilisateur a confirmé le
retour de l'interface et des boutons physiques. Cela ne constitue pas un nouvel
essai hors réseau, qui reste à qualifier séparément.

Le transfert ADB de cet appareil n'a pas fourni de copie vérifiable. Après
inspection de la tentative vide et clôture manuelle de son seul verrou, les
opérations ont utilisé le SSH existant avec contrôle de clé hôte et relecture
des empreintes. Ce transport de maintenance privé ne constitue pas une
validation du parcours ADB de l'assistant public.

### Correction préparée après récupération — sans nouvelle activation

Les sources de développement utilisent maintenant Zig/musl pour la compilation
ARMv5 par défaut sur PC x86-64 **comme sur Builder ARM64**. Les archives Zig
0.17.1 sont épinglées en SHA-256 d'après leur
[index officiel](https://ziglang.org/download/index.json). Le choix de la libc
ne dépend donc plus de l'architecture de l'ordinateur. L'ancienne archive
uClibc connue incompatible n'est plus sélectionnée par défaut ; les compilateurs
personnalisés restent à qualifier, sans certification par leur seul numéro.

Le service corrigé et un programme ESPHome complet candidat ont été compilés.
Le **service uniquement**, copié en fichier temporaire puis relu intégralement
et vérifié, a exécuté son diagnostic sans GPIO sur le vrai panneau : métadonnées
`lstat`/`fstat`, lecture `pread`, horloge monotone, `poll` et échange entre deux
sockets locaux anonymes passent. Même démarrage Linux, même processus ESPHome,
pilote direct `Ready` après le test. Aucun fichier actif remplacé, relais commandé,
service démarré ou redémarrage demandé. Le client complet n'a pas été exécuté
sur le panneau à cette étape et le YAML de Builder reste inchangé. Le diagnostic
du client complet a ensuite été effectué séparément, comme décrit ci-dessous.

Le contrôle `--tpp06-runtime-preflight DOSSIER FICHIER` est désormais partagé par
le service et le programme ESPHome. Il est traité **avant** les préférences et
`setup()`, sans ouverture GPIO/evdev, connexion réseau, verrou de pilote ni
création de socket nommé. Les sockets de test restent anonymes et sont fermés.
Les permissions et propriétaires sont toujours exigés, jamais contournés.

Avant de remplacer le lanceur ou le programme actif, la transaction candidate :

- exige une section ELF `.tpp06.preflight` déclarant cette option, pour ne jamais
  l'envoyer à un ancien programme qui pourrait l'ignorer et démarrer son interface ;
- vérifie de nouveau les empreintes sous verrou, journalise l'intention, puis
  exécute séparément **les deux** candidats en mode diagnostic seulement ;
- remet chaque candidat en mode non exécutable après le test et refuse tout
  code d'erreur, réponse absente/ambiguë ou changement de démarrage ;
- conserve les traces après interruption, sans répétition ni réparation automatique.

La section est une déclaration de code de confiance, **pas une signature**.
Ce diagnostic ne couvre pas tous les appels possibles ni le fonctionnement
matériel. Il reste à qualifier la nouvelle transaction sur place, puis les
boutons pendant l'arrêt de l'interface et la perte du réseau. **Aucune nouvelle
bascule autorisée ou effectuée par ce lot. Ne pas installer le client par OTA seule.**

Pour compiler le service avec Zig, inclure aussi
`esphome-components/tpp06_compat/armv5_atomics.cpp` avec `-DUSE_HOST`
et `-DTPP06_ZIG_TOOLCHAIN`, comme le fait déjà ESPHome : ARMv5 ne fournit pas
les instructions atomiques attendues par cette bibliothèque C++.

Les 455 tests de la suite locale donnent **454 réussites et 1 test optionnel
ignoré**. Les scénarios couvrent notamment `ENOSYS`, fermeture des descripteurs,
conservation du contrat après édition des liens/stripping, anciens programmes
sans option, réponse ambiguë et interruptions à chaque écriture de la transaction.
Les formulaires Tk utilisent de vrais widgets mais des accès matériel simulés ;
la capture du pointeur est simulée avec leur fenêtre parente masquée. Cela ne
qualifie pas une installation matérielle ni l'interface Windows réelle.

**Budget à recalculer avant toute préparation :** le candidat musl complet sans
optimisation de taille fait 10 680 228 octets, contre 3 295 248 pour l'ancien
candidat uClibc incompatible. Le relevé après récupération donne 12 619 776
octets libres ; une nouvelle préparation complète avec sauvegardes, marges et
réserve de 8 Mio demanderait 30 552 064 octets. Elle doit donc être refusée en
l'état. Aucune sauvegarde n'a été supprimée pour la faire passer ; ne pas
réutiliser les anciennes estimations de la section historique ci-dessous.

Une variante privée optimisée (`-Os`, sections séparées, `--gc-sections`) a
ensuite été compilée : **1 400 836 octets**, sans changement de configuration
fonctionnelle par rapport au candidat musl. Contrats ARMv5/relais/diagnostic,
lecture du contrat client par le service et sortie anticipée sous QEMU vérifiés.
Le contrat de diagnostic est conservé après stripping et dédupliqué lorsqu'il
est inclus dans plusieurs unités de compilation. Cette variante n'avait alors
pas été exécutée sur le panneau ni envoyée dans Builder. Son interface et ses
commandes restent à qualifier après une activation explicitement autorisée ;
le diagnostic seul réalisé ensuite ne les démarre pas.

Avec cette variante, une nouvelle préparation complète demanderait **21 274 624
octets** : il manquait **8 654 848 octets, environ 8,3 Mio**, à ce relevé.
Un nettoyage contrôlé était donc nécessaire avant une nouvelle préparation.
Les optimisations ne sont pas imposées aux YAML des utilisateurs ni au YAML
personnel actif. Le service indépendant reste désactivé.

### Suite — doublon archivé et diagnostic du client complet

Les **11 sauvegardes de l'ancien essai** ont été comparées à leurs copies privées
sur le PC et à leurs empreintes d'origine. Une seconde copie du gros programme
de sauvegarde a été téléchargée puis vérifiée en SHA-256 avant nettoyage.
**Un seul fichier inactif a été supprimé du panneau** : le doublon `program.before`
de cette préparation consommée. Les deux copies PC restent disponibles pour une
récupération manuelle. Les autres sauvegardes, anciens candidats et journaux sont
conservés ; les anciens travaux de préparation/bascule ne doivent jamais être
rejoués. Le nettoyage possède son propre journal privé, distinct des originaux.

La suppression ciblée contrôle le fichier régulier, ses droits, son unique lien,
son empreinte et l'absence d'utilisation par un processus. L'intention durable et
un verrou de maintenance propre précèdent l'unique suppression, sans récursion.
Une interruption impose une inspection, jamais un rejeu. Les **9 tests privés**
de ce parcours passent, notamment copie PC manquante, changement d'état, refus
des gardes, réponse perdue et conservation du verrou après erreur.

L'espace mesuré après nettoyage est de **23 248 896 octets, environ 22,2 Mio**,
contre 12 619 776 avant. L'estimation de préparation à 21 274 624 octets rentre
donc avec environ 1,9 Mio supplémentaires, **en plus** de la réserve de 8 Mio
déjà comptée. L'espace et les préférences devront être relus au moment d'une
nouvelle préparation ; cette estimation ne vaut pas autorisation d'installation.

Le **client ESPHome complet optimisé** a ensuite été copié dans un dossier
temporaire privé, relu intégralement et contrôlé, puis exécuté une seule fois avec
`--tpp06-runtime-preflight`. Le diagnostic passe sur le noyau réel, comme celui
du service : aucun `setup()`, accès GPIO/evdev, ouverture de l'interface ou service
relais. La copie de diagnostic reste temporaire, sans installation au démarrage.

Après le nettoyage **et** ce diagnostic : même démarrage Linux, même processus
ESPHome, mêmes fichiers actifs/préférences et niveaux GPIO aux relevés ; API de
l'ancienne version disponible, pilote direct `Ready`. Le YAML personnel dans
Builder a aussi conservé son empreinte. Aucun reboot, OTA, changement de réseau
ou ordre aux relais n'a été envoyé. **La nouvelle bascule reste à autoriser sur
place avec récupération possible**, puis à qualifier avec les appuis physiques
et les essais hors réseau/interface. Ne pas installer le client par OTA seule.

## Historique des préparations avant cet essai

Les troisième et quatrième lots préparent la supervision, son raccordement au
démarrage Linux et les copies inactives dans l'assistant.
**Ce n'est pas une procédure d'installation à exécuter telle quelle** : la
transaction d'activation est raccordée aux boutons expérimentaux de l'assistant,
mais sa qualification sur le panneau et les essais physiques restent à faire.
Les préparations décrites ci-dessous n'avaient alors remplacé aucun fichier du
panneau ni YAML personnel ; l'état courant est indiqué ci-dessus.

### Contrôle complémentaire du 25 novembre — OTA directe distincte

Une configuration personnelle **distincte de cette migration** a ensuite été
préparée dans Builder, sauvegarde privée et comparaison des empreintes à l'appui.
Elle intègre la luminosité et la veille via leurs commandes locales communes à
HA, corrige l'onglet actif de la page Bluetooth et ajoute les diagnostics du pilote
relais. Elle conserve explicitement `backend: direct` : aucun helper, service ou
marqueur Linux n'est installé par cette préparation. Le programme complet a été
compilé en ARMv5 statique sur Mint, mais aucune OTA n'a été envoyée. Les secrets,
le Wi-Fi, les identifiants des trois relais et les composants VNC sont inchangés.

Les propriétés GPIO/touches du panneau actif ont été relues et correspondent au
contrat du nouveau moteur. Les 17 tests du pilote et les 2 tests des réglages
écran passent. Ce contrôle en lecture seule **ne constitue pas un essai d'appuis
ni une qualification hors réseau**. Le même processus ESPHome et le même
démarrage Linux étaient encore actifs après la préparation.

**Prérequis Linux manquant pour le service indépendant :** le panneau contrôlé
ne fournit ni `stat` ni `sha256sum`, y compris comme applets de `/bin/busybox`.
La solution candidate ci-dessous est maintenant préparée et testée hors panneau ;
elle n'est pas installée. Ne pas contourner les gardes ni créer le marqueur à la
main. Les premiers tests shell sur PC ne détectaient pas cette différence.

### Suite du 25 novembre — outils minimaux et vrais binaires candidats

La dernière OTA d'interface a depuis été installée par l'utilisateur, puis relue
par API : `0.2.0-dev.ui-controls.20261125`, toujours en **pilote direct**. Cette
confirmation ne signifie pas que le service indépendant est en fonctionnement.

Le nouveau bouton de développement **Préparer les outils de contrôle des relais**
prépare uniquement un BusyBox privé sous `/data/tpp06-relay-tools/busybox`. Il
réutilise les octets épinglés du fichier auxiliaire `nandtool` décrit dans le
guide de l'assistant. Son nom d'exécution doit être **busybox**, sinon ce binaire
interprète `nandtool` comme le nom d'une applet inexistante.

- Le journal privé et le verrou de maintenance précèdent le transfert.
- Une relecture complète vers le PC doit correspondre au SHA-256 épinglé **avant
  toute exécution**. La destination doit être absente ; aucun remplacement ni
  rejeu automatique après interruption.
- Seules les applets de lecture `stat` et `sha256sum` sont appelées. Aucun lien
  système créé, changement du `PATH`, remplacement de `/bin/busybox`, démarrage
  de service, accès GPIO ou reboot.
- Les scripts de préparation, contrôle, bascule candidate et démarrage utilisent
  les commandes natives si elles fonctionnent, sinon la copie privée contrôlée.
  Le petit contrôle MD5 fourni par Linux sert à détecter une copie altérée avant
  exécution ; **ce n'est pas une authentification**. Il ne remplace ni la relecture
  SHA-256 initiale sur PC, ni les permissions root, ni la confiance dans root.
- Les permissions, propriétaire, nombre de liens et taille sont vérifiés ; la
  copie privée vérifie aussi sa propre empreinte SHA-256. Des outils manquants ou
  invalides empêchent la migration, sans réactiver Tuya.

Les copies embarquées de cette couche shell sont comparées à sa source par test.
Les scénarios sans outils natifs, binaire altéré, mauvais droits, liens symboliques
ou physiques, relecture corrompue et interruption à chaque écriture simulée
passent. L'inventaire refuse aussi les FIFO avant de tenter leur lecture.

Le **vrai programme complet**, dérivé du YAML personnel actuel, a été compilé en
`backend: linux_service` et reste privé : interface, entités et secrets conservés.
Les seuls changements sont le backend, la version/commentaire du candidat et le
dossier local de compilation. Aucun YAML de Builder n'a été changé par ce lot.
Le service ARMv5 statique fait 446 848 octets ; le client complet 3 295 248 octets.
Leurs contrats ELF V2 concordent. Sous émulation ARM, l'aide du service et sa
lecture du contrat client fonctionnent ; les 12 vecteurs SHA-256 de la copie
BusyBox et ses métadonnées concordent avec le PC. Ce n'est pas un essai matériel.

### Suite — stockage et transaction de bascule hors panneau

Un nettoyage distinct, sauvegardé en privé sur le PC, a porté l'espace disponible
à **25 620 Kio, soit environ 25,0 Mio**. Le programme actif reste celui d'avant le
nettoyage, d'environ 10,1 Mio. Aucun reboot n'a été effectué.

Le parcours candidat ne duplique plus les sauvegardes ni les gros candidats :

- Le nouveau journal de bascule référence la préparation vérifiée. Les anciennes
  copies restent conservées sur le PC et le panneau, sans effacement automatique.
- Les candidats de `/data` sont déplacés vers un nom temporaire, vérifiés, puis
  renommés à leur destination. Le même système de fichiers est exigé : aucun
  repli vers une copie si les périphériques diffèrent.
- Seul le petit script de démarrage est recopié, car sa destination est l'overlay
  `/etc`. Les deux petits marqueurs sont propres au nouveau journal.
- Le plan compte les fichiers arrondis à 4 Kio, la copie du script, **512 Kio de
  marge de métadonnées** et la réserve inchangée de **8 Mio**. L'espace de l'ancien
  processus encore actif n'est jamais considéré comme récupérable. L'espace est
  contrôlé avant la préparation, avant la bascule et pendant chaque installation.

Avec les tailles compilées ci-dessus et le dernier espace mesuré, l'estimation
rentre dans le budget, y compris les deux copies du BusyBox auxiliaire. Ce calcul
ne dispense pas d'une mesure réelle juste avant l'opération et ne qualifie pas
le comportement de YAFFS2 lors d'une coupure électrique.

`tpp06_relay_handoff.py` implémente la transaction candidate, **raccordée aux boutons
expérimentaux de l'assistant, mais non exécutée sur le panneau**. Les tests
utilisent de vrais fichiers temporaires : perte de réponse avant/après chaque
écriture, réserve insuffisante, copie altérée, changement de démarrage, liens et
FIFO, journal détourné et demande de reboot non rejouable. Le contrôle après
interruption reste en lecture seule ; il ne termine ni ne répare l'installation.
Une fois la bascule commencée, utiliser son **nouveau journal**, pas celui de la
préparation dont certains candidats ont été déplacés.

L'onglet **5. Relais locaux** regroupe les étapes dans l'ordre ; bascule et reboot
exigent chacun une confirmation sur place distincte, non mémorisée. Le contrôle
reste accessible en lecture seule. La demande de reboot est également revendiquée
sur le panneau par un `mkdir` exclusif et synchronisé, après journalisation sur
PC. Une autre copie du journal ne peut donc pas renvoyer la demande. Une présence
de marqueur, même ambiguë, ou un verrou de maintenance restant impose un contrôle
manuel, jamais une suppression automatique. Les fenêtres sont testées sous Tk sur
Mint, avec tous les accès au panneau simulés ; les contrôles FR/EN et l'inclusion
des dépendances dans les paquets sont également testés.

La qualification sur place reste nécessaire.
**Ne pas envoyer le client candidat en OTA seule.** Aucun outil/service candidat
n'a été installé. Les tests de fichiers ne prouvent pas le fonctionnement des
appuis, le maintien des contacts au reboot ni l'indépendance réelle hors réseau.

## Séparation des responsabilités

Le superviseur d'interface appelle le nouveau helper des relais **avant** ses
vérifications SSH, Wi-Fi, DHCP, présence du programme ESPHome ou santé de l'API.
Le helper lance un processus séparé. Il n'est pas enregistré dans `engine.pid`.
Un arrêt, une sortie, une panne réseau ou une mise à jour de l'interface ne lui
envoie donc pas de signal d'arrêt.

Le service garde le moteur existant : contrat matériel vérifié, verrou exclusif,
lecture des niveaux réels, anti-rebond et resynchronisation des touches maintenues.
Il ne réinitialise pas les relais au démarrage ou à l'arrêt. Les voyants peuvent
être synchronisés lors du démarrage explicitement autorisé.

| Entrée du binaire candidat | Effet |
| --- | --- |
| Sans argument ou `--help` | Aide uniquement, aucune ouverture matérielle |
| `--tpp06-runtime-preflight DOSSIER FICHIER` | Diagnostic libc/noyau en lecture, sans initialisation matérielle |
| `--status` | Lecture du socket privé ; aucune commande, création de service ou ouverture GPIO |
| `--serve-switch` | Un moteur au premier plan ; réservé à l'essai explicitement encadré |
| `--supervise-switch` | Superviseur indépendant et moteur enfant, avec reprise bornée après crash |

Le dernier mode utilise un deuxième verrou privé, distinct de celui des GPIO.
Un deuxième superviseur ne peut pas démarrer son propre moteur. Les signaux de
nettoyage visent uniquement un enfant non encore récolté par `waitpid`, jamais
un PID chargé depuis un fichier ou un groupe de processus.

Après un crash par signal inattendu, le superviseur autorise au maximum **trois
relances pendant sa propre durée de vie**, espacées de 1, 2 et 4 secondes. Une
sortie normale, un signal d'arrêt volontaire, un échec de préparation ou la perte
de propriété de l'enfant bloque les relances automatiques. Le superviseur conserve
son verrou en maintenance : relancer l'interface ne remet pas ce compteur à zéro.

Un défaut matériel détecté par le moteur reste verrouillé et consultable ; il
n'est pas effacé par un redémarrage automatique. Un noyau bloqué, une coupure
secteur ou la mort du superviseur lui-même ne sont pas couverts : dans ce dernier
cas, Linux demande l'arrêt du moteur enfant (`PR_SET_PDEATHSIG`). La séparation
protège des pannes de l'interface, pas de toute défaillance du système.

## Activation explicite, pas par OTA ESPHome

Sans `$BASE/relay-service/commissioned`, le chemin historique reste inchangé.
`$BASE` désigne normalement `/data/tpp06-cutter`. Les fichiers candidats attendus
après une **future installation contrôlée** sont :

- `$BASE/tpp06-relay-start.sh`, propriétaire root, mode 0700 ;
- `$BASE/relay-service/`, propriétaire root, mode 0700 ;
- `$BASE/relay-service/tpp06-relay-service`, propriétaire root, mode 0700 ;
- `$BASE/relay-service/commissioned`, fichier normal root 0600, deux lignes exactes :

```text
TPP06_RELAY_SERVICE_V2
<SHA-256 du binaire de service autorisé, 64 caractères hexadécimaux minuscules>
```

Ce schéma descriptif n'est pas un marqueur valide à copier. Le helper vérifie le
format, les permissions, l'absence de liens symboliques, l'empreinte du service
et les confirmations `no_stock_fallback`, `boot_policy=persistent`,
`network_mode=isolated`, `local_control_confirmed=yes`, `persistent_confirmed=yes`.
Il refuse les essais à durée limitée. L'empreinte concerne **le service Linux**,
pas un numéro de version ESPHome : les futures OTA compatibles de l'interface
n'ont pas à modifier cette empreinte.

Une empreinte locale est un contrôle d'intégrité, pas une signature d'éditeur ni
une preuve de compatibilité du firmware ESPHome. Le contrôle du client et la
cohérence de l'ensemble restent nécessaires avant la migration.

La simple présence du marqueur, même corrompu, interdit le lancement automatique
de Tuya par le superviseur modifié. Un helper manquant ou invalide provoque une
maintenance locale, pas un retour silencieux à l'ancien contrôleur.

Le helper propose `status` (action par défaut, lecture seule) et
`start-commissioned`. Il ne comporte aucune commande `stop`, `restart` ou `kill`.
Il conserve un service déjà disponible et attend un service nouvellement lancé
pendant un nombre borné de vérifications. Un échec ne force ni redémarrage,
ni arrêt des sorties, ni suppression du verrou.

## Diagnostics sans journal croissant

Le moteur expose son diagnostic et ses états via le socket privé. Le mode
supervisé conserve aussi deux petits fichiers dans le répertoire privé tmpfs :

- `/var/run/tpp06-relays/supervisor.state` : dernière phase du cycle de vie ;
- `/var/run/tpp06-relays/worker.state` : dernier diagnostic matériel, avec le défaut
  de préparation conservé au lieu d'être remplacé simplement par « Stopped ».

Ces fichiers ne sont pas des PID à tuer et ne prouvent pas la santé actuelle.
`worker-started` signifie seulement que le processus a été créé. Une lecture du
socket vérifiée est nécessaire pour constater la disponibilité des commandes.
Les fichiers peuvent être incomplets pendant leur réécriture et disparaissent
au redémarrage Linux. Ils sont bornés, ne contiennent pas de secrets et n'écrivent
pas un journal permanent en NAND. Leur échec d'écriture ne tue pas les boutons.

## Préparation intégrée à l'assistant — sans activation

Deux actions expérimentales sont maintenant présentes dans les sources locales :

- **Préparer les relais indépendants**, dans Installer / administrer : pour un
  panneau déjà sous ESPHome seul, pas pour sa première installation ;
- **Contrôler la préparation des relais**, dans Reprendre / vérifier : contrôle
  en lecture seule, même après interruption ou perte de la réponse ADB.

La préparation demande le vrai programme ESPHome candidat ARMv5, le service
ARMv5 candidat et le YAML personnel à conserver. Elle contrôle les deux ELF
statiques sans les exécuter, l'identité du panneau, sa politique ESPHome seule,
l'absence d'une migration relais déjà en place et la place disponible sur le
panneau et le PC. Le garde de plateforme historique de l'assistant reste en
place ; il n'est pas remplacé ici par une certification des variantes.

Après confirmation explicite, elle utilise le verrou de maintenance existant et
un nouveau journal privé. Elle copie le programme courant, le lanceur monté,
les six fichiers de politique et les fichiers de préférences. Les liens,
sous-dossiers de préférences, chemins inconnus, doublons et tailles excessives
sont refusés. Les empreintes des copies PC et panneau sont comparées aux sources
relevées ; une modification pendant la copie arrête la préparation. Cela reste
une copie à chaud, **pas un instantané cohérent garanti ni une sauvegarde NAND**.
Ne pas lancer d'OTA ou modifier les réglages pendant cette étape.

Les quatre candidats sont déposés en mode 0600, non exécutable, uniquement sous
`/data/tpp06-assistant/<identifiant-de-l'opération>/`. Le programme actif, le
lanceur, les GPIO, les processus et le marqueur `commissioned` ne sont pas
modifiés. Une synchronisation et une dernière comparaison précèdent la fin de
la préparation. Le YAML choisi reste uniquement dans le dossier privé du PC :
ses fichiers inclus et `secrets.yaml` doivent être sauvegardés séparément.

Le contrôle d'une préparation compare les copies, les fichiers actifs et le
démarrage Linux. Il ne transfère rien, ne réécrit même pas le journal, ne supprime
pas de verrou et ne lance aucun service. Un autre panneau est refusé ; un nouveau
démarrage ou une copie manquante/modifiée demande un contrôle manuel. Le journal
ne fournit jamais des commandes ou des chemins arbitraires à exécuter.

**« Copies vérifiées » ne signifie pas « prêt à activer ».** Le contrôle ELF lit
désormais le contrat compilé du backend/protocole et exige un client
`linux_service` autorisant les commandes pour la préparation. Ce contrat est une
autodescription, pas une signature ou une preuve de comportement à l'exécution.
Il ne vérifie ni l'ensemble du YAML compilé, ni les identifiants HA, ni le
fonctionnement des appuis. Le petit binaire de validation du dépôt ne
doit pas remplacer le programme complet. La bascule est une action distincte avec
confirmation ; aucun retour arrière automatique n'est proposé. Aucune opération
de ce parcours n'a été lancée sur le panneau pendant le développement.

## Ordre de migration et activation restante

Avant toute opération sur place :

1. Valider le YAML candidat en `backend: linux_service`, les trois IDs existants,
   `pulse_duration: 0s`, les contrôles API et les boutons HA/écran. Compiler le
   **vrai programme du panneau**, pas le petit programme de validation du dépôt.
2. Sauvegarder en privé le programme fonctionnel, le superviseur, la configuration
   personnelle et les préférences. Vérifier leurs empreintes et l'espace cible.
3. Préparer les fichiers candidats séparément, sans remplacer l'interface ni
   créer le marqueur de mise en service. Vérifier l'ELF ARMv5 statique du service
   et du client, puis les empreintes après transfert.

La phase d'activation nécessite un opérateur sur place et une récupération :

1. Vérifier de nouveau l'identité, les copies privées, la réserve et la présence
   de l'opérateur. Aucune OTA ni relance de l'interface pendant la bascule.
2. Installer le superviseur compatible, puis créer et synchroniser le verrou de
   migration. Avant ce verrou, l'ancien programme reste intact ; après sa création,
   un boot incomplet doit rester en maintenance, sans lancement de Tuya ni d'un
   ensemble de pilotes partiel.
3. Installer et relire le client, le helper, le service et son marqueur. Vérifier
   encore les sauvegardes, préférences et politiques avant le renommage atomique
   du marqueur final. L'ancien processus n'est pas arrêté par cette transaction.
4. Effectuer le reboot Linux **séparément**, après contrôle complet et confirmation
   sur place. L'intention est journalisée avant l'envoi, puis un marqueur exclusif
   est créé sur le panneau ; une réponse perdue ou une autre copie du journal ne
   déclenche pas un second reboot. Un reboot Linux peut modifier
   les sorties au niveau du matériel ; le moteur ne garantit pas le maintien des
   contacts pendant cette transition. Contrôler les niveaux et les trois appuis.
5. Vérifier la publication HA, puis les appuis avec HA arrêté, sans Wi-Fi,
   interface arrêtée ou bloquée, après relance de l'interface et à froid hors
   réseau. L'absence de redémarrage des relais pendant une OTA doit être observée.

En cas d'abandon, un retour à l'ancien ESPHome exige d'abord l'arrêt vérifié du
service séparé ; ne pas relancer un pilote direct pendant qu'il possède les GPIO.
Ce retour n'autorise aucun lancement automatique de Tuya et aucune restauration
des niveaux par une écriture arbitraire. Ne pas activer le marqueur manuellement
avant la transaction et les contrôles de récupération.

Les essais automatisés sont hors panneau : cycle de vie simulé, fichiers temporaires,
processus factices, accès matériels interceptés. Ils ne remplacent pas ces
validations physiques. Voir l'[état des six chantiers](24-fiabilisation-linux.md).

Dernière validation du 25 novembre 2026 : suite complète de 445 tests, 444 réussis et
1 non exécuté (import GitHub opt-in). Les 10 tests Tk ont été exécutés sur la
session graphique Mint, avec les accès au panneau simulés. Les contrôles
spécifiques de préparation et de packaging ont aussi été relancés après la
réorganisation des tests. Ils couvrent notamment la perte de réponse à chaque
écriture simulée, les copies altérées, les chemins détournés, un autre panneau,
un nouveau démarrage et les échos de console ADB. L'inventaire shell est également
testé dans un arbre temporaire, sans accès matériel. Le paquet source a été
construit et contrôlé temporairement, sans publication et sans binaire privé.
Les 22 tests de bascule incluent les interruptions avant et après chaque
écriture sur fichiers temporaires, la conservation des sauvegardes, la vérification
des marqueurs, le refus de replay et la réserve. Ils vérifient aussi l'arrêt effectif
des scripts devant un verrou, un fichier temporaire préexistant ou une destination
détournée : les gardes successives ne reposent plus sur un `test A && test B`
suivi d'une écriture sous `set -e`. Huit tests supplémentaires couvrent le routage
des boutons, les confirmations distinctes et les dépendances des paquets.
La suite complète a été relancée sur Mint avec les tests C++ natifs ; aucune action
réelle sur le panneau.
