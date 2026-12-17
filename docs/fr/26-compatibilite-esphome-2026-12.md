# v0.2 — ESPHome 2026.12, assistant et contrôles locaux

Qualification initiale du 16 décembre 2026, prolongée le 17 sous
[ESPHome 2026.12.1](https://github.com/esphome/esphome/releases/tag/2026.12.1).
Ce document ne certifie pas toutes les variantes TPP06. Aucun programme
synthétique de test n’a été envoyé au panneau.

## Corrections de compatibilité

- **Préférences ESPHome 2026.12 :** ajout de `HostPreferenceBackend::sync() const`,
  requis par la nouvelle API. L’écriture reste celle du stockage atomique existant ;
  les erreurs sont propagées et la persistance est couverte par un test de relecture.
- **Relais et Linux 4.4 :** le moteur partagé par le pilote direct et le service
  indépendant conserve la lecture habituelle de `/proc`. Si la libc renvoie
  `ENOSYS`, il utilise `open` et `getdents64`, puis `getdents` si nécessaire.
  Les refus d’accès, erreurs de lecture et résultats invalides restent bloquants.
  La présence de Tuya continue d’interdire la prise de contrôle des GPIO.
  Ce correctif concerne le moteur relais, pas tous les accès `/proc` du projet.
- Tests remis en phase avec les 15 pages actuelles et les macros de journalisation
  ESPHome. Aucun blocage arbitraire sur le numéro de version ESPHome n’est ajouté.
- **Affichage :** emploi de `draw_pixels_internal()` à partir de l’API 2026.11,
  sans l’ancien appel déprécié. La copie rapide RGB565/BGR565 reste couverte
  par les tests ; le chemin de l’ancienne API est conservé. Un rectangle de
  clipping actif utilise le traitement pixel par pixel de l’API récente.

## Fonctions rassemblées

| Fonction | Intégration et limite |
| --- | --- |
| Boutons physiques, relais et voyants | Backend direct ou service Linux indépendant ; migration explicite nécessaire pour ce dernier. |
| Diagnostics relais | État du pilote, disponibilité des commandes et contrat de compatibilité. |
| VNC / tableau de bord HA | Ouverture par le logo ou la commande HA, ligne de retour locale, optimisations de rendu et gestes tactiles. Serveur VNC séparé requis. |
| Bouton supérieur | Package optionnel pour ouvrir les paramètres et revenir à l’interface ; vérifier la touche de sa variante. |
| Wi-Fi | Commande temporaire ON/OFF et retour ON au redémarrage, sous réserve d’installer le service Linux correspondant. |
| Assistant FR/EN | `0.2.0`, contrôle des exécutables, migration et mise à jour distinctes du service relais installé. |

Les vues VNC et le bouton supérieur sont des options explicites du YAML public,
pas des changements imposés aux utilisateurs. Le modèle public reste en
observation (`control_enabled: false`). Sur un panneau déjà validé, conserver
son identité, ses secrets et son réglage de contrôle existant.

**Indépendance locale :** le service Linux gère les touches et les sorties sans
attendre Home Assistant, le Wi-Fi ou l’interface. Le backend direct ne dépend
pas de HA mais reste dans le processus ESPHome. Une panne de VNC ne doit pas
devenir une panne des boutons ; cela demande aussi une validation sur matériel.

## Assistant mis à jour

Le contrôle d’un programme indique maintenant son backend relais, le mode
observation/commande et la présence du diagnostic Linux sans GPIO. Il lit les
sections ELF, sans exécuter le fichier ni contacter un panneau. Ces déclarations
ne sont pas des signatures cryptographiques ni une preuve de compatibilité matérielle.

La première installation refuse un service relais sélectionné à la place du
programme d’écran, ainsi qu’un client `linux_service` dont elle n’installe pas
le service. Le parcours de migration reste distinct, avec sauvegardes,
confirmations et contrôles des deux exécutables. **Une OTA seule ne remplace
pas le service Linux.** Les dépendances de l’assistant sont actualisées et son
module de version est inclus dans la liste des fichiers à empaqueter.

Le paquet final restera un seul ZIP d’installation : assistant, YAML d’entrée,
scripts Linux nécessaires, logo et instructions. Les pilotes/pages restent
des imports externes ; tests, captures, dumps et outils privés ne doivent pas
entrer dans le ZIP. Aucune clé utilisateur ni firmware personnel n’est distribué.

## Vérifications réalisées et reproductibles

Le 17 décembre : suite locale **494 tests, aucune erreur, 11 ignorés** sous
2026.12.1. Compilations complètes des deux backends avec VNC et bouton supérieur,
ainsi que des services `123` et `321`. Ces deux derniers exécutent uniquement
`--key-map` sous QEMU pour vérifier leur déclaration, sans accès matériel.

Le service `123` a ensuite été installé sur le panneau de référence par le
parcours journalisé, avec sauvegardes, diagnostic Linux et reboot séparé.
Le service actif, ses empreintes, le contrat V2 et l’API ESPHome 12.1 ont été
vérifiés. Le propriétaire a confirmé le retour de l’interface et des trois
boutons physiques. La variante `321`, les pertes réseau et l’endurance ne sont
pas qualifiées par cet essai.

- Suite de régression sous ESPHome 2026.12.1 : préférences, GPIO simulés, relais,
  service, superviseur, Wi-Fi, gestes/rendu VNC, outils et transactions d’assistant.
- Compilations ARMv5TE statiques des configurations synthétiques avec VNC et
  bouton supérieur, pour les backends `direct` et `linux_service`.
- Compilation du service indépendant et vérification de ses contrats ELF.
  Son lancement sous QEMU a été limité à l’aide, sans mode service ni matériel.
- Vérification des exécutables par le nouveau contrôle local de l’assistant.
- Tests spécifiques du repli `/proc` : libc et appels bruts indisponibles,
  ancien format `getdents`, lectures interrompues, erreurs, trames mal formées,
  présence de Tuya et récupération. Tests natifs avec sanitizers.

Dans un environnement Python de test, installer la version ESPHome à qualifier,
`pyelftools` et `paramiko`, puis lancer :

```sh
python -m unittest discover -s tests -v
python tools/check_esphome_build.py --backend direct
python tools/check_esphome_build.py --backend linux_service
```

Le générateur emploie des identifiants fictifs publics, une adresse de
documentation et des relais désactivés. **Ne jamais installer ces résultats.**
Les tests graphiques et ceux nécessitant un accès distant restent optionnels ;
un test ignoré n’est pas un test matériel réussi. La CI ajoute des contrôles
sur ESPHome 2026.11.2 et 2026.12.1 ; son résultat doit être consulté séparément.

## Qualification à poursuivre selon l’installation

- Qualifier le candidat 2026.12 sur le vrai noyau, puis les trois appuis et
  voyants, l’API HA, la veille/réveil et une OTA complète.
- Vérifier les boutons sans HA, sans Wi-Fi, pendant l’arrêt de l’interface et
  après démarrage à froid, avec récupération sur place.
- Mesurer la fluidité VNC sur le panneau, vérifier le glissement vertical et
  horizontal et le retour local lors d’une coupure du serveur VNC.
- Tester l’assistant sur Windows réel et le parcours neuf de bout en bout.
- Vérifier la marge de stockage et les sauvegardes avant chaque migration.
- Les imports et le ZIP sont figés au tag de la release ; vérifier son manifeste
  et son SHA-256 avant installation.

Le retour communautaire mentionnant `key_map: [3, 2, 1]` est pris en charge : le
pilote direct permet ce réglage ; le service indépendant fournit désormais des
variantes compilées `123` et `321`, contrôlées par l’assistant. Ce choix se fait
dans le service, pas dans le YAML client. Voir le
[guide de mise à jour](28-service-relais-mise-a-jour.md). La compilation seule
ne valide ni les huit panneaux d’un lot ni une restauration NAND.
