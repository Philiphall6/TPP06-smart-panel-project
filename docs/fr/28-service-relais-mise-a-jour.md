# Mettre à jour le service Linux des relais

[Accueil](../../README.md) · [Assistant](21-assistant-ordinateur.md) · [VNC](27-vnc-home-assistant.md)

Cette procédure concerne un **service relais V2 déjà installé et validé**.
Elle ne transforme pas un panneau Tuya neuf et ne réalise pas la première
[migration vers les relais indépendants](25-migration-relais-linux.md).
Une OTA ESPHome ne met pas ce service à jour.

## Choisir l’ordre des touches

La release fournit deux exécutables ARMv5 sans secret :

| Dossier du paquet | F1 → relais | F2 → relais | F3 → relais |
| --- | --- | --- | --- |
| `device/relay-service/123/` | 1 | 2 | 3 |
| `device/relay-service/321/` | 3 | 2 | 1 |

Ces codes sont les événements Linux, pas une garantie de position haut/bas sur
toutes les révisions. Conserver `123` si les boutons correspondent déjà aux
bonnes charges. `321` concerne un câblage inversé **vérifié**. Aucun détecteur
automatique ne commute les relais pour deviner leur ordre.

La variante est compilée dans le service et contrôlée par une section ELF.
Elle fonctionne dès le démarrage sans HA, Wi-Fi ou interface. Le réglage
`key_map` du YAML s’applique au backend **direct** ; en `linux_service`, laisser
le YAML à sa valeur par défaut et choisir la variante du service. Un changement
de variante exige une nouvelle mise à jour Linux, pas une simple OTA.

## Depuis l’assistant Python

1. Décompresser tout le paquet V0.2. Installer ses dépendances et ouvrir
   `Assistant-TPP06.cmd` ou `Assistant-TPP06.sh`.
2. Avoir un accès ADB authentifié, une alimentation stable, une sauvegarde et
   une récupération UART sur place. Ne lancer aucune OTA en parallèle.
3. Onglet **5. Relais locaux → Mettre à jour le service Linux installé**.
   Le service `123` du paquet est proposé par défaut. Choisir le service `321`
   uniquement si nécessaire, puis saisir l’ordre correspondant dans le champ.
4. Confirmer. L’assistant contrôle architecture, protocole, ordre déclaré,
   fichiers existants, espace libre et compatibilité Linux sans GPIO. Il conserve
   les sauvegardes privées et remplace les fichiers avec un journal. Le service
   en mémoire continue de fonctionner ; aucun reboot n’est envoyé à cette étape.
5. Utiliser **Contrôler la mise à jour Linux** avec le nouveau `operation.json`.
6. Si tout est conforme, **Redémarrer après la mise à jour Linux**. C’est une
   action séparée confirmée sur place. Les charges peuvent changer au démarrage.
7. Contrôler de nouveau le journal, puis tester physiquement les trois boutons,
   voyants, l’interface et HA. Les essais sans réseau demandent un périmètre et
   une récupération adaptés ; ne pas couper le réseau pendant une maintenance.

Un mauvais ordre déclaré ou une ancienne variante sans section de correspondance
est refusé comme **nouveau candidat**. Cela n’empêche pas de sauvegarder et de
mettre à jour un ancien service V2 déjà installé. Cette section n’est pas une
signature : télécharger les fichiers depuis la release du projet et vérifier
le SHA-256 du paquet.

## Depuis un terminal sur le PC

Les mêmes contrôles sont disponibles manuellement, sans écraser un exécutable
actif avec `scp`. Après installation des dépendances de l’assistant, depuis le
dossier extrait (remplacer les exemples d’adresse et de chemin) :

```sh
python tools/tpp06_relay_update.py install --host 192.0.2.20 --backup-dir ./sauvegardes-privees --service device/relay-service/123/tpp06-relay-service --key-map 123 --confirm-on-site
python tools/tpp06_relay_update.py status --host 192.0.2.20 --journal ./CHEMIN_RETOURNE/operation.json
python tools/tpp06_relay_update.py reboot --host 192.0.2.20 --journal ./CHEMIN_RETOURNE/operation.json --confirm-on-site
python tools/tpp06_relay_update.py status --host 192.0.2.20 --journal ./CHEMIN_RETOURNE/operation.json
```

Créer d’abord le dossier privé des sauvegardes. Le mot de passe root est demandé
sans affichage, jamais en argument. Ces commandes utilisent ADB : il doit déjà
être débloqué. Sur Linux, la commande Python peut s’appeler `python3`.

**Après une interruption : uniquement `status`.** Ne pas répéter `install`,
effacer un verrou, remplacer un fichier à la main ou redémarrer à l’aveugle.
L’ancien programme et les sauvegardes sont conservés ; un état incomplet peut
mettre le prochain démarrage en maintenance. Une demande de reboot déjà
enregistrée n’est jamais renvoyée automatiquement.

## Construction avancée d’une variante

Les sources du dépôt permettent les six permutations, avec la toolchain ARMv5
du composant host :

```sh
python tools/build_relay_service.py --cxx /chemin/zig-cxx --output-dir /dossier-vide --key-map 321
```

Le dossier doit déjà exister et être vide. Ce programme est un **service Linux**,
pas un firmware ESPHome à téléverser. Ne pas installer les programmes synthétiques
de tests ni compiler le service avec un compilateur ARM récent quelconque.
