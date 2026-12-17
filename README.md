# TPP06 · ESPHome + LVGL, en local

[![Téléchargements cumulés de toutes les releases](https://img.shields.io/github/downloads/Philiphall6/TPP06-smart-panel-project/total?label=t%C3%A9l%C3%A9chargements%20cumul%C3%A9s)](https://github.com/Philiphall6/TPP06-smart-panel-project/releases)

Une interface tactile personnalisable pour le panneau **MOES / Tuya TPP06**,
reliée à Home Assistant. ESPHome fonctionne sur le **Linux Anyka d’origine** :
ce n’est pas un ESP32 et il ne faut pas lui envoyer un firmware ESP32.

> L’assistant, les relais Linux indépendants, VNC et les corrections ESPHome
> sont réunis dans le paquet d’installation. Lire les
> [résultats et limites de qualification](docs/fr/26-compatibilite-esphome-2026-12.md).
> Les imports sont figés sur le tag de la release, sans clé personnelle incluse.

**[Dernière release : version, nouveautés et limites](https://github.com/Philiphall6/TPP06-smart-panel-project/releases/latest)** ·
[Historique des releases](https://github.com/Philiphall6/TPP06-smart-panel-project/releases)

**[Release complète « Latest » : projet ESPHome + dernier assistant](https://github.com/Philiphall6/TPP06-smart-panel-project/releases/latest)** :
un seul paquet d’installation avec le YAML, l’assistant FR/EN,
ses services/scripts Linux nécessaires et le logo Home Assistant. Les pilotes et pages
sont téléchargés par ESPHome depuis GitHub. Voir [le démarrage de l’assistant](README-assistant.md).
Le statut « Latest » facilite le téléchargement ; les limites expérimentales
et les validations matérielles restantes restent applicables.

Le ZIP complet contient déjà l’assistant : pas besoin d’un second téléchargement.
Son installation sur le PC ne déclenche aucune OTA du panneau.

**[Commencer ici — guide débutant français](docs/fr/DEMARRER-ICI.md)** ·
**[Start here — English beginner guide](docs/en/START-HERE.md)**

[Documentation FR](README.fr.md) · [English documentation](README.en.md) ·
[Archives démontage / NAND / UART](docs/archive/README.md)

## Le boîtier TPP06

<p align="center">
  <img src="media/visuels-produit/01-panneau-blanc.png" alt="TPP06 blanc / white" width="300">
  &nbsp;&nbsp;
  <img src="media/visuels-produit/02-panneau-noir.png" alt="TPP06 noir / black" width="300">
</p>

*L’apparence seule ne garantit pas la compatibilité du firmware.*

## Interface et fonctions

- Accueil sombre à cartes arrondies, heure, date et météo Home Assistant.
- Logo Home Assistant bleu animé lorsqu’un client HA est connecté, gris sinon ;
  petite horloge et Wi-Fi uniquement dans la barre supérieure de l’accueil.
- Pages volet et lumières, paramètres, luminosité, veille et diagnostics.
- Détection des annonces BLE vers HA, activable dans HA et les paramètres
  (expérimental, sans GATT ni audio), et commandes HA du rétroéclairage.
- Page des trois relais locaux, plages de silence et diagnostics RAM/réseau/OTA.
- Bip tactile local, actif par défaut et désactivable avec choix mémorisé.
- Trois relais locaux avec boutons physiques et voyants, exposés dans HA.
  Le modèle public reste en **observation par défaut** avant validation du matériel.
- Stockage disponible/total et deux commandes distinctes : relancer ESPHome
  ou redémarrer Linux, avec contrôles préalables.
- Paramètres Wi-Fi : recherche, sélection et mot de passe. Cette fonction
  nécessite aussi le service Linux optionnel ; **le changement réel de réseau
  et son retour arrière restent à valider sur matériel**.

![Aperçu illustratif avec données fictives, pas une capture personnelle](docs/images/tpp06-interface-preview.svg)

Les [notes de la dernière release](https://github.com/Philiphall6/TPP06-smart-panel-project/releases/latest)
font foi pour la version, les essais réalisés et les limites. La branche `main`
peut contenir des travaux plus récents. Consulter les [détails de l’interface](docs/fr/interface.md).

## Installation et mises à jour

Compilation dans **ESPHome Device Builder sur Home Assistant**, sans poste Mint
ni serveur de compilation externe obligatoire. Le [YAML complet](esphome/tpp06-lvgl-modern.yaml)
reste éditable : pages, titres, couleurs et entités. Pour une installation
reproductible, prendre les sources du tag indiqué dans la dernière release,
pas une copie arbitraire de `main`.

Télécharger **`TPP06-HA-Panel-v<version>-package.zip`** et son fichier SHA256
depuis la dernière release. Le compteur additionne les téléchargements des fichiers
encore publiés dans **toutes les releases**, y compris les fichiers SHA256.
Ce n’est pas le nombre d’installations ; sa mise à jour peut être différée.
Le paquet contient uniquement les fichiers d’installation et leurs instructions :
assistant, scripts Linux nécessaires, un seul YAML, logo et licences. Les pilotes,
pages et modules ESPHome sont importés depuis GitHub à partir du YAML ; ne pas
copier de dossier de composants dans Home Assistant. Tests, photos et archives
restent dans le dépôt, hors du ZIP. Aucun fichier privé n’est inclus.
Le [modèle complet avec les nouveaux modules](esphome/tpp06-lvgl-complete.yaml)
et le [guide BLE, écran et sections YAML](docs/fr/20-ble-ecran-yaml.md)
expliquent quoi personnaliser. Les relais restent en observation dans le modèle
public : conserver son réglage existant sur un panneau déjà validé.

Les contrôles OTA vérifient le format du programme avant envoi, **sans bloquer
une nouvelle version ESPHome pour son numéro**. Ils ne remplacent pas les essais
sur le panneau ; [périmètre et limites](docs/fr/DEMARRER-ICI.md#protection-technique-des-mises-à-jour).

| Votre situation | Prochaine étape |
| --- | --- |
| ESPHome fonctionne déjà | [Mise à jour OTA](docs/fr/DEMARRER-ICI.md#5-mettre-à-jour-un-panneau-déjà-sous-esphome), sans réinstaller le démarrage |
| Panneau encore d’origine | [Compatibilité, accès réseau, sauvegarde et préparation](docs/fr/DEMARRER-ICI.md) |
| Plus de démarrage ou de réseau | [Récupération avancée](docs/archive/README.md) |

Le parcours courant est **réseau → ADB → sauvegarde → compilation HA → essai
encadré → OTA**. Le démontage et l’UART restent dans les archives de récupération.
L’[assistant de première mise en service](docs/fr/13-installation-assistee.md)
est testé hors ligne ; son parcours complet n’est pas validé pour un novice seul.
L’[assistant graphique sur ordinateur](docs/fr/21-assistant-ordinateur.md) propose
des actions distinctes, avec confirmations et journaux privés. L’état après
déblocage ADB peut servir de référence souhaitée sans dump préalable obligatoire.
La copie des partitions NAND exposées ne certifie ni une image physique intégrale
cohérente ni sa restauration. Ne pas effacer les sauvegardes existantes.

> [!WARNING]
> Projet expérimental, spécifique au matériel testé, pas un installateur universel.
> La première préparation écrit un overlay. Sauvegardes et récupération locale
> sont nécessaires. Le parcours historique revient à **Tuya d’origine**, pas
> automatiquement au précédent programme ESPHome. La politique optionnelle
> [ESPHome seul](docs/fr/20-esphome-seul.md), utilisée par le nouvel assistant,
> conserve une maintenance locale sans relancer Tuya ; elle ne protège pas
> d’une panne NAND ou du noyau.
> Veille/réveil, coupure électrique, perte réseau et endurance restent à tester
> selon votre installation. Ne pas ouvrir un panneau sous tension ni exposer ses ports sur Internet.

Une OTA d’interface ne remplace ni le superviseur Linux ni le logo de démarrage.
Le [logo Home Assistant au démarrage](docs/fr/12-logo-demarrage.md) est une
opération NAND distincte, facultative et avancée.

## Documentation et confidentialité

- [Installer SSH Dropbear et changer le mot de passe root](docs/fr/19-ssh-dropbear.md)
- [Interface, fonctions et limites](docs/fr/interface.md)
- [VNC : installer l’application HA et afficher un tableau de bord sur TPP06](docs/fr/27-vnc-home-assistant.md)
- [Mettre à jour le service Linux et choisir l’ordre des boutons](docs/fr/28-service-relais-mise-a-jour.md)
- [Relais locaux](docs/fr/14-relais-locaux.md) · [Bip tactile](docs/fr/15-bip-tactile.md)
- [Wi-Fi depuis les paramètres](docs/fr/17-wifi-depuis-ecran.md)
- [Fonctions Tuya restantes](docs/fr/16-ecarts-tuya.md)
- [Consolidation Linux : candidat et suivi des 22 domaines](docs/fr/18-consolidation-linux.md)
- [Accès réseau](docs/fr/00-acces-reseau-authkey.md) · [Tuya Cutter](docs/fr/07-tuya-cutter.md)
- [Portage ESPHome et historique](docs/fr/06-esphome-lvgl-natif.md)
- [openHASP — autre voie expérimentale](docs/fr/05-openhasp-local.md)

La release de l’interface distribue les **sources**, pas un programme personnel
prêt à flasher. Les anciennes releases ADB ne sont pas des firmwares ESPHome.
Compiler chez soi : les clés et paramètres privés restent dans votre installation.
Ne publier ni `secrets.yaml`, YAML personnel, programme compilé personnel,
capture privée, dump ou sauvegarde. Les exemples publics sont fictifs.

## Remerciements

Merci à [t0m1o1](https://github.com/t0m1o1), auteur de **TPPwned**, pour la
découverte de l’extraction réseau de l’AUTHKEY et du calcul du mot de passe,
ainsi qu’aux participants du [sujet Home Assistant](https://community.home-assistant.io/t/integration-in-ha-of-new-mini-3-5-smart-control-panel-tpp06/762516).

Projet communautaire indépendant, sans affiliation avec MOES, Tuya,
Home Assistant, ESPHome ou LVGL.
