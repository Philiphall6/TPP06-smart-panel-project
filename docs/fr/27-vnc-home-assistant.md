# Home Assistant sur l’écran TPP06 avec VNC

[Accueil du projet](../../README.md) · [English](../en/27-vnc-home-assistant.md)

Le panneau conserve ESPHome/LVGL et ses commandes locales. Un navigateur sur
le serveur Home Assistant calcule le tableau de bord ; le TPP06 reçoit son image
et transmet le tactile. Ce n’est pas un navigateur Chromium installé dans le
panneau. Avec le service relais indépendant, la liaison VNC n’intervient pas
dans la boucle des boutons physiques.

## 1. Installer l’application dans Home Assistant

Il faut une installation HA disposant de la boutique d’applications/modules
complémentaires. **Ne pas ajouter ce dépôt dans HACS/Marketplace** : ce n’est
pas une intégration HACS.

- [Ajouter le dépôt MindFreeze à Home Assistant](https://my.home-assistant.io/redirect/supervisor_addon_repository/?repository_url=https%3A%2F%2Fgithub.com%2FMindFreeze%2Fhome-assistant-addons)
- [Dépôt à ajouter manuellement](https://github.com/MindFreeze/home-assistant-addons)
- [Application VNC Web Browser et documentation amont](https://github.com/MindFreeze/ha-vnc-web-browser)

Depuis **Paramètres → Applications / Modules complémentaires → Boutique → ⋮ →
Dépôts**, ajouter le dépôt ci-dessus, puis installer **VNC Web Browser**.
Le lien direct peut demander de sélectionner votre instance HA.

## 2. Préparer un tableau de bord et ses accès

Créer un tableau de bord dédié, par exemple `/dashboard-tpp06/accueil`, avec
des cartes simples en une colonne. Vérifier ce chemin dans un navigateur.
Un compte HA dédié, non administrateur, est préférable. Le tableau de bord doit
être accessible à ce compte ; choisir son tableau par défaut ne remplace pas
l’URL explicite dans VNC Web Browser.

Deux secrets distincts sont nécessaires :

| Secret | Destination | Rôle |
| --- | --- | --- |
| Jeton longue durée HA du compte dédié | `ha_access_token` dans VNC Web Browser | Session du navigateur sur HA |
| Mot de passe VNC | `vnc_password` dans l’application et `tpp06_vnc_password` dans les secrets ESPHome | Connexion du panneau au serveur VNC |

Ne jamais mettre le jeton HA dans le mot de passe VNC. Le client VNC classique
n’utilise que les **8 premiers octets** du mot de passe : employer 8 caractères
ASCII aléatoires dédiés, jamais le mot de passe root ou le jeton HA. Ne pas
publier ces valeurs ni les ajouter à l’URL. Le jeton reste côté application HA,
pas dans le YAML public.

## 3. Configurer VNC Web Browser

Exemple à adapter dans la configuration de l’application, **pas** dans ESPHome :

```yaml
displays:
  - url: "http://homeassistant:8123/dashboard-tpp06/accueil"
    resolution: "320x424"
    port: 5901
    depth: 16
    view_only: false
    pull_to_refresh: false
    browser_args: "--force-device-scale-factor=1"
vnc_password: "REMPLACER_PAR_VOTRE_MOT_DE_PASSE_VNC"
ha_access_token: "REMPLACER_PAR_VOTRE_JETON_HA"
```

L’URL doit être joignable **depuis l’application** et correspondre à votre
configuration HTTP/HTTPS. `homeassistant.local` n’est pas garanti résolvable
dans son conteneur. Ne pas désactiver la sécurité TLS pour contourner une URL
incorrecte. Les options et la connexion par jeton sont décrites dans le
[guide amont](https://github.com/MindFreeze/ha-vnc-web-browser#configuration).

Enregistrer, exposer `5901/tcp` sur le LAN si nécessaire, démarrer l’application.
Le navigateur fonctionne sans barre d’adresse ; cela ne supprime pas à lui seul
la barre latérale de Home Assistant. Un éventuel mode kiosque HA se configure
séparément et doit conserver un accès d’administration depuis un autre appareil.

## 4. Activer la vue dans votre YAML ESPHome

Dans le YAML complet de la release, décommenter cette ligne dans
`packages.release.files` (ne pas créer un deuxième bloc `packages`) :

```yaml
      - esphome/packages/web-browser.yaml
```

Le modèle complet référence déjà le pilote `tpp06_vnc_view`. Dans le bloc
`substitutions` existant, ajouter :

```yaml
  tpp06_vnc_host: "192.0.2.10" # Remplacer par l’IP LAN du serveur HA, pas du panneau.
  tpp06_vnc_port: "5901"
  tpp06_vnc_return_bar_height: "32"
```

Dans le `secrets.yaml` **existant**, ajouter `tpp06_vnc_password` avec le même
mot de passe que l’application. Ne pas remplacer les autres secrets. Conserver
l’identité du panneau, sa clé API, ses entités et son backend relais.
Valider, compiler puis envoyer l’OTA depuis ESPHome Device Builder.

Une pression sur le logo HA ouvre le tableau de bord. Le bouton HA
**Ouvrir Home Assistant** fait la même chose à distance. La ligne locale
**Retour ESPHome** reste disponible même si le serveur VNC ne répond plus.

## 5. Taille, gestes et fluidité

L’écran physique fait 320×480. La surface VNC de cette version est **320×424**,
avec la ligne de retour locale de 32 pixels en dessous. Réduire cette ligne
n’agrandit pas automatiquement le tampon VNC : ne pas configurer 320×448 ou
un bureau 1920×1080 en espérant une adaptation.

Le glissement vertical défile la page sans clic parasite en fin de geste.
Le glissement horizontal est transmis au navigateur : changer de vue exige
que votre tableau de bord sache interpréter ce geste ; ce n’est pas une fonction
universelle de toutes les cartes HA. Les curseurs verticaux peuvent entrer en
conflit avec le défilement : préférer des contrôles simples sur ce petit écran.

Commencer avec des cartes natives, peu d’animations, pas de fond vidéo ni de
caméra en direct sur l’accueil. Les optimisations RGB565 et de regroupement des
images réduisent le travail côté panneau ; elles ne garantissent pas la fluidité
d’un téléphone. Le Wi-Fi et le temps de rendu du serveur comptent aussi.

## Dépannage et sécurité

- Échec de connexion : vérifier l’IP de HA, le port publié et les journaux VNC.
- Écran de connexion HA : vérifier l’URL, le compte et le jeton dans l’application.
- Tableau vide : ouvrir exactement la même URL avec le compte dédié sur un PC.
- Image coupée : rétablir 320×424 et une seule colonne.
- Tactile sans effet : `view_only` doit être `false` ; ne pas ajouter de renvoi
  tactile direct dans `vnc`, car le pilote TPP06 gère déjà les gestes.
- Ne jamais publier les ports VNC sur Internet. L’authentification VNC classique
  ne chiffre pas la session. Garder VNC sur un réseau de confiance ; ne pas
  exposer les ports CDP de débogage, inutiles pour cet usage.

L’installation VNC ne remplace pas le service relais et ne modifie pas le Wi-Fi
du panneau. Voir le [guide de mise à jour Linux](28-service-relais-mise-a-jour.md).
