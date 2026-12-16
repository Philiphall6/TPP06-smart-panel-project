# TPP06 — GPIO et points de test connus ou inconnus

Relevé du 24 novembre 2026, sur la variante de référence `TPP06-Z-AK V1.0.2`,
Anyka `AK3761EE128`, Linux `4.4.192V2.4`.

**Le pilote Linux expose 97 numéros de GPIO, de 0 à 96.** Le recoupement de
l'arbre matériel d'origine avec le système actif permet d'attribuer une
fonction ou un groupe fonctionnel à **73 numéros**. La recherche complémentaire
dans le SDK public AK37E, recoupé avec les noyaux d'origine, précise les
**24 autres** : **12 GPIO numériques d'usage inconnu**, **10 numéros non pris
en charge par la table du pilote**, et **2 entrées MIC/GPI particulières**.
Cela ne signifie ni 97 pastilles accessibles, ni 24 GPIO utilisables librement.

Trois repères différents ne doivent pas être confondus : numéro GPIO Linux,
numéro de patte du processeur et inscription d'une pastille de test.
La correspondance complète entre ces trois repères n'est pas établie.

## Niveau de connaissance

- **Affectation connue** : déclaration dans le DTB et propriétaire/cohérence
  confirmés par les lectures `pinctrl`/GPIO du panneau actif. Le signal exact
  de chaque fil d'un bus peut rester inconnu.
- **Correspondance physique probable** : inscription sur la photo cohérente
  avec le logiciel, sans mesure de continuité réalisée pendant cet inventaire.
- **Fonction SoC recoupée** : nom du signal fourni par les constantes du SDK,
  index de multiplexage concordant dans le DTB et le relevé Linux. Cela ne
  localise pas automatiquement une patte du boîtier ou une pastille du PCB.
- **Inconnue** : aucune affectation active établie, ou inscription physique sans
  numéro GPIO. Une alternative présente dans le DTB n'est pas une preuve de câblage.

Les relais, boutons et voyants ont été testés lors du portage antérieur ; le bip
a également été confirmé par le propriétaire. L'inventaire présent est strictement
en lecture seule : pas d'export GPIO, changement de direction, impulsion, émission IR,
test de continuité, redémarrage ou modification du réseau.

## Les 73 GPIO affectés

| GPIO Linux | Fonction identifiée | Ce qui reste à préciser |
| --- | --- | --- |
| 0–5 | Bus `MMC2` / SDIO du Wi-Fi : 0=D1, 1=D0, 2=MCLK, 3=CMD, 4=D3, 5=D2 | Correspondance aux pastilles non mesurée ; le DT déclare `bus-width=1` mais réserve les six broches |
| 6 | Voyant du bouton 1 | Pastille physique non repérée |
| 7 | PWM1 du bip | Trajet électrique exact ; commande PWM et sélections distinctes |
| 8 | `BUZ_EN1`, sélection du bip | Pastille physique non repérée |
| 9 | `WIFI_PWREN` | Ne pas déduire la polarité matérielle du nom : le démarrage d'origine écrit 0 avant le chargement du pilote Wi-Fi |
| 10–15 | SPI0 NAND : 10=CS0, 11=HOLD, 12=DIN, 13=SCLK, 14=WP, 15=DOUT | Noms vus du processeur ; position physique à confirmer ; ne pas réaffecter |
| 16 | Émission infrarouge `ir_tx0`, `/dev/lirc0` | Émission optique et apprentissage non testés |
| 18 | `BUZ_EN2`, sélection du bip | Pastille physique non repérée |
| 19 | Entrée `mic_mute`, active bas, `EV_SW/SW_MUTE_DEVICE` ; bouton supérieur confirmé par le propriétaire | Fonction matérielle de mute non confirmée ; type poussoir/maintien à vérifier |
| 20 | PWM3 du rétroéclairage | Ne pas traiter comme GPIO libre ; réservé par `pwm3` et lié à `backlight` |
| 22–23 | UART0, console `/dev/ttySAK0` : **22=RXD, 23=TXD** | Les pastilles `RX0` et `TX0` existent ; continuité jusqu'aux pattes non mesurée |
| 24–29 | LCD : 24=D20, 25=D21, 26=D22, 27=D23, 28=D19, 29=D18 | Numéros des bits du bus, pas de la nappe ; ordre des couleurs non déduit |
| 30–31 | I²C0 du tactile Goodix : **30=SCL, 31=SDA** | Numéros physiques du connecteur tactile non établis |
| 32 | Reset LCD | Pastille `LCD_RST` cohérente ; continuité non mesurée |
| 34–55 | LCD : 34=VOGATE, 35=VOVSYNC, 36=VOHSYNC, 37=VOPCLK ; 38–55=D0–D17, dans cet ordre | Raccordement à la nappe et ordre des couleurs non établis |
| 62 | Bouton F1, façade haut | Événement `KEY_F1`, code 59, actif bas |
| 63 | Bouton F2, façade milieu | Événement `KEY_F2`, code 60, actif bas |
| 64 | Bouton F3, façade bas | Événement `KEY_F3`, code 61, actif bas |
| 65 | Relais 1, `KC_CTL1` | Inscription `KC_CTL1` visible ; pas une mesure de tension du contact secteur |
| 66 | Relais 2, `KC_CTL2` | Inscription `KC_CTL2` visible |
| 67 | Relais 3, `KC_CTL3` | Inscription `KC_CTL3` visible |
| 68 | Reset du tactile Goodix, `GTP_RST_PORT` | Pastille physique non repérée |
| 69 | Interruption du tactile Goodix, `GTP_INT_IRQ` | Pastille physique non repérée |
| 70–73 | UART1 Bluetooth `/dev/ttySAK1` : **70=RXD, 71=TXD, 72=CTS, 73=RTS** | Noms vus du processeur ; lien individuel avec les pastilles `*_WIFI` non mesuré et sens des noms côté module à vérifier |
| 75 | Sortie nommée `BT_WAKE_HOST` | Direction `out` observée ; ne pas interpréter le sens du signal uniquement à partir de son nom |
| 77 | Reset Bluetooth `BT_RST_N` | Le démarrage d'origine effectue une séquence 0 puis 1 |
| 78 | Reset Wi-Fi déclaré pour MMC2 et groupe sélectionné | Pas de consommateur GPIO nommé dans `debug/gpio` ; affectation DT/pinctrl confirmée, pas de mesure électrique |
| 79 | Voyant du bouton 3 | Le groupe alternatif `tf_en_pins` n'est pas l'usage actif |
| 83 | Sélection CS de la configuration série LCD (`srgb`) | Ne pas confondre avec un bus disponible pour un accessoire |
| 84 | Horloge de la configuration série LCD (`srgb`) | Même réserve |
| 85 | Voyant du bouton 2 | Le reset Ethernet alternatif n'est pas l'usage actif |
| 86 | Données MOSI de la configuration série LCD (`srgb`) | Même réserve |

Le bus parallèle RGB et la configuration série `srgb` servent tous deux à
l'écran. Les GPIO 83/84/86 ne sont donc pas trois sorties RGB pour un ruban LED.
Ils sont sélectionnés en **mode GPIO 0** pour la configuration série logicielle,
pas en mode matériel SPI2, malgré cette alternative disponible dans le SDK.

## Ce que le SDK public a permis de vérifier

Source figée : SDK `AnyCloud37E_SDK_V1.08`, commit
`30c4a1e1cdf734acaff537b750dd4d49937a04e5` de `wireless-tag-com/ak-linux-sdk`.
Il contient aussi des cartes de référence AK3761E ; leurs raccordements ne sont
pas ceux du TPP06 et n'ont pas été recopiés.

La correspondance repose sur trois contrôles distincts :

1. Le contrôleur du DTB du panneau est `anyka,ak37e-gpio`. La racine du DTB
   porte `anyka,ak3760e`, alors que la puce photographiée porte `AK3761EE128` :
   ne pas utiliser le seul nom générique de la racine pour identifier le boîtier.
2. Les **56 broches sélectionnées par les groupes pinctrl actifs** ont toutes
   un index de fonction cohérent entre DTB, relevé `pinmux-pins` et constantes
   du SDK. Les 17 autres affectations connues sont des consommateurs GPIO directs.
3. La table binaire complète `ak_sharepin`, **97 entrées / 1 164 octets**, a
   été retrouvée **octet pour octet** dans chacun des deux noyaux de la sauvegarde
   NAND. Cela confirme la table de capacités/limitations, mais ne prouve pas que
   tout le code du noyau est identique au SDK.

Le [CSV détaillé SDK + TPP06](../hardware/tpp06-gpio-sdk-20261124.csv) donne les
97 numéros, leurs modes nommés par le SDK, les signaux sélectionnés lorsqu'ils
sont connus, et la distinction entre affectation du panneau et capacité du SoC.

Deux limites des sources sont conservées : certains commentaires du `.c`
diffèrent du `.h` (`OPCLK` du GPIO 6, signal RMII du GPIO 65), et un mode
supplémentaire autorisé par la table pour 43–45 n'est pas nommé dans le `.h`.
Le relevé utilise les **constantes du `.h`**, sans inventer les modes manquants.
Ces divergences ne concernent pas les fonctions actuellement retenues sur ces GPIO.

## Les 24 GPIO sans affectation active identifiée

Ils apparaissent sans propriétaire de multiplexage **et** sans consommateur GPIO
au moment du relevé. Un pilote peut cependant manipuler directement des registres,
et une piste peut être raccordée sans être utilisée par Linux. Ils ne sont pas
déclarés « libres ».

| GPIO | Indices dans le DTB et le SDK | Conclusion pour cette carte |
| --- | --- | --- |
| 17 | Groupes SPI1, MMC1, `gpio_ir_tx1_pins` ; SDK : SPI1_DIN, SD1_D0, TWI1_SDA, PWM4 | Usage physique inconnu ; aucune seconde émission IR active établie |
| 21 | Groupe MMC1 ; SDK : SPI1_HOLD, SD1_D2, UART2_TXD, PWM2 | Câblage et usage inconnus |
| 33 | Aucun groupe trouvé ; SDK : GPIO33 ou TWI1_SDA | Fonction SoC connue, usage physique inconnu |
| 56–57 | Groupe caméra ; SDK : CSI0_SCLK/PCLK ou UART3_RXD/TXD | Alternatives non actives ; aucune caméra ni console supplémentaire démontrée |
| 58–59 | Caméra / Ethernet ; SDK : aussi SD2_D1/D0 | Alternatives non actives ; câblage inconnu |
| 60–61 | DVP / Ethernet ; SDK : aussi SD2_MCLK/CMD | Alternatives non actives ; câblage inconnu |
| 74 | Aucun groupe trouvé ; SDK : CSI1_D2, SD0_D6, RGB_D23, SPI2_CS1 | Usage physique inconnu |
| 76 | `tf_det_pins` inactif ; SDK : CSI1_D4, SD0_D1, RGB_D21, I2S0_LRCLK | Aucun lecteur de carte utilisable démontré |
| 80–81 | Aucun groupe trouvé | **Non pris en charge** dans la table du pilote, pas des GPIO libres |
| 82 | Groupe alternatif NAND non sélectionné ; SDK : PWM0, SPI0_CS1, SPI1_CS1 | Ne pas l'assimiler au CS0 utilisé par la NAND actuelle |
| 87–94 | Aucun groupe trouvé | **Non pris en charge** dans la table du pilote, malgré les numéros exposés |
| 95 | Aucun groupe trouvé ; SDK : MIC_P / GPI0 | Entrée particulière, pas une sortie GPIO ordinaire ; présence/routage du microphone inconnus |
| 96 | Aucun groupe trouvé ; SDK : MIC_N / GPI1 | Même réserve ; ne prouve pas un microphone monté |

Liste exacte : **17, 21, 33, 56, 57, 58, 59, 60, 61, 74, 76, 80, 81, 82,
87, 88, 89, 90, 91, 92, 93, 94, 95, 96**.

Sur ces 24 numéros, seuls **17, 21, 33, 56–61, 74, 76 et 82** correspondent
encore à des GPIO numériques pris en charge dont l'usage sur cette carte n'est
pas identifié. Ils ne sont toujours **pas déclarés disponibles**.

Pour 95/96, le pilote utilise les registres analogiques, renvoie une direction
d'entrée et ignore l'écriture de sortie ; le réglage normal de direction est
refusé. La présence de ces numéros dans sysfs n'autorise donc pas à les traiter
comme deux sorties supplémentaires.

Le JTAG du processeur figure parmi les alternatives **48–53**, mais ces lignes
servent actuellement à l'écran RGB. Cela ne relie pas les points `ZIG_DIO/CLK`
au JTAG du processeur et ne fournit pas un accès de secours sans conflit.

## Points visibles sur la photo du verso

Orientation : connecteur USB en bas, trois poussoirs à droite, comme sur la photo.
Les mentions de tension ci-dessous reproduisent les sérigraphies, sans mesure.

![Verso TPP06 avec inscriptions des points de test](../../media/uart/carte-verso-uart.jpg)

| Inscription visible | Zone | Connu | Inconnu ou à vérifier |
| --- | --- | --- | --- |
| `RX0`, `TX0` | Centre | Console UART0 ; nominalement RX0=GPIO22, TX0=GPIO23 vus du SoC | Continuité non mesurée, niveau logique à vérifier avant raccordement |
| `KC_CTL2`, `KC_CTL1`, `KC_CTL3` | Droite, sous le poussoir central | Correspondance nominale GPIO 66, 65, 67, dans cet ordre visuel | Continuité électrique non mesurée ; ce ne sont pas les sorties secteur |
| `LCD_RST` | Sous le centre, au-dessus de la découpe | Correspondance nominale reset LCD / GPIO 32 | Continuité à confirmer |
| `SPI_D0`, `CLK` | Partie haute centrale | Inscriptions de signaux série | Bus exact et GPIO individuels non établis ; ne pas les attribuer au SPI NAND sans vérification |
| `RTS_WIFI`, `TXD_WIFI`, `CTS_WIFI`, `RXD_WIFI` | Bas droit | Quatre points de signaux série portant ces noms | Correspondance individuelle aux GPIO et au module radio ; UART1 Bluetooth est une piste, pas une mesure |
| `ZIG_DIO`, `ZIG_CLK` | Haut gauche | Points portant des noms de débogage/programmage Zigbee | Protocole exact, composant relié, GPIO ; ne prouve pas une radio Zigbee installée |
| `ZIG_RXD`, `ZIG_TXD`, `ZIG_RST` | Haut gauche | Points portant des noms UART et reset Zigbee | Destination, GPIO et disponibilité matérielle |
| `ZIG_3V3` | Haut gauche | Marquage d'alimentation 3,3 V | Tension réelle, présence d'alimentation et capacité |
| `KEY_BUT` | Haut droit | Point/repère de bouton | Association F1/F2/F3/mute non établie par la photo seule |
| `DP1`, `DM1` | Juste au-dessus du connecteur USB | Paire marquée données USB ; contrôleur USB actif dans Linux | Continuité jusqu'au connecteur, état des composants de protection, modes utilisables côté PC |
| `VBUS`, `GND` | Autour du connecteur USB | Repères d'alimentation USB et masse | Sens d'alimentation et protections ; ne pas injecter une alimentation sur supposition |
| `AC_5V`, `GND` | Sous le centre, côté droit | Rail portant l'inscription 5 V et masse | Isolation vis-à-vis du secteur, tension réelle et capacité |
| `VDD_3V3`, `VCCP_3V3` | Centre gauche / bas gauche | Rails portant l'inscription 3,3 V | Différence entre les rails, tension réelle et capacité |
| `VDD_1V8`, `VDD_1V25` | Centre gauche | Rails portant les inscriptions 1,8 V et 1,25 V | Tension réelle et consommateurs |
| `VDD_CPU` | Partie haute centrale | Alimentation CPU nommée | Tension exacte, plage et capacité |
| `VCM3` | Au-dessus de `VDD_CPU` | Inscription lue sur la photo | Fonction électrique non établie |
| `BP+`, `BP-` | Bas gauche | Paire de points avec polarité indiquée | Ne pas conclure « batterie » ou « buzzer » sans schéma/continuité |
| Plusieurs `GND` et pastilles non marquées | Répartis sur le verso | Certains points sont explicitement marqués masse | Les pastilles sans nom restent inconnues, même près d'un point connu |

La photo du recto montre aussi la NAND, le processeur, le module radio, la nappe
LCD et un connecteur intercartes. Elle ne fournit pas le brochage électrique
complet de la nappe ni du connecteur. Les numéros imprimés aux coins du processeur
sont des repères de **pattes du boîtier**, pas les GPIO Linux.

## Fonctions présentes dans les fichiers mais non démontrées sur la carte

- Réception IR : le pilote `gpio_ir_recv_tuya` est enregistré mais aucun appareil
  ne lui est lié lors de la lecture. Le nœud `ir_rx` est désactivé. L'émetteur
  `ir_tx0`, lui, est lié au GPIO 16. Ne pas annoncer un récepteur ou l'apprentissage
  sur la seule présence du code.
- Zigbee : les inscriptions `ZIG_*` existent, mais ni la photo ni cet inventaire
  logiciel ne valident une radio Zigbee opérationnelle.
- Ethernet, caméra, lecteur de carte, audio ADC/DAC : groupes alternatifs ou
  nœuds désactivés. Ils ne constituent pas une liste de périphériques montés.
- Bouton supérieur : le propriétaire confirme le lien avec le capteur Linux
  `mic_mute` (GPIO 19). Le nom « Power » ne prouve aucune action d'arrêt ou de
  mute matériel. La navigation locale optionnelle est décrite dans les
  [commandes locales](14-relais-locaux.md#quatrième-commande--bouton-du-haut).
- USB-C : le contrôleur `20200000.usb` est présent sous `/sys/class/udc`.
  Une interface USB série nécessiterait un support gadget approprié ; cela ne
  transformerait pas le connecteur en UART brut accessible lorsque Linux ne démarre pas.

## Sources et reproductibilité

Sources primaires locales :

1. DTB de la sauvegarde NAND d'origine, copies `dtb_a` et `dtb_b`, offsets logiques
   `0x180000` et `0x1c0000`, chacune de 49 836 octets utiles, identiques octet
   pour octet. SHA-256 commun :
   `3b246b5b5ca5fdd8ebca5763090648a65ccc392382ce453cea2a83c3686f70e7`.
2. `/sys/firmware/fdt`, `/sys/kernel/debug/gpio`, `pinctrl/20170000.gpio/pins`,
   `pinmux-pins` et `/sys/kernel/debug/pwm`, lus sur le panneau le 24 novembre.
   **Tous les nœuds du DTB sont identiques à l'origine hors `/chosen`** ; les
   affectations GPIO du DTB historique sont donc toujours applicables à ce relevé.
3. Script d'origine `/etc/init.d/rc.local` : Wi-Fi sur SDIO et Bluetooth attaché
   à `/dev/ttySAK1` par `rtk_hciattach` ; aucune exécution de ce script pour l'audit.
4. Photo locale du [verso](../../media/uart/carte-verso-uart.jpg) et
   [photo du processeur/NAND](../../media/carte-et-remontage/07-reference-nand-soc.jpg).
5. Essais antérieurs documentés : [relais et boutons](14-relais-locaux.md),
   [bip](15-bip-tactile.md).

Le [relevé CSV des 97 GPIO](../hardware/tpp06-gpio-20261124.csv) conserve les
chemins DT et propriétaires pinctrl, y compris les groupes inactifs. Il ne contient
ni identifiant d'appareil, ni secret, ni état des éclairages. Les dumps et traces
brutes restent locaux et privés.

Le [retour matériel public sur RX0/TX0](https://community.home-assistant.io/t/integration-in-ha-of-new-mini-3-5-smart-control-panel-tpp06/762516/16)
corrobore la présence d'une console sur ces pastilles ; il ne fournit pas un
schéma complet de cette révision.

### Recoupement des fichiers extraits de la NAND

Les copies A/B de `rc.local`, `rcS`, `hal_board.json` et `tuya_monitor.sh`
ont été comparées : chacun de ces fichiers est identique entre ses deux copies.
Cela ne constitue pas une comparaison exhaustive de tous les fichiers A/B.

| Preuve dans les fichiers d'origine | Conclusion retenue |
| --- | --- |
| `rc.local` charge `ak_mci` puis `rtl8723ds` et écrit 0 dans `WIFI_PWREN` | Cohérent avec le Wi-Fi SDIO et le GPIO 9 ; ne prouve pas sa polarité électrique |
| `rc.local` et `tuya_monitor.sh` pilotent `BT_RST_N` puis attachent `rtk_h5` à `/dev/ttySAK1` | Cohérent avec reset GPIO 77 et UART1 GPIO 70–73 pour le Bluetooth |
| `rc.local` charge `ak_pwm_char`, `pwm_bl`, `ak_fb`, `srgb_lcd`, `ak_i2c` et `gt1` | Cohérent avec les groupes PWM, écran et tactile du DTB ; pas une preuve du brochage de la nappe |
| `hal_board.json` annonce `board=xxxxxx`, plusieurs `gpio_num=-1` et des chemins génériques | Fichier modèle, **pas un schéma de cette carte** : ses mentions batterie, PIR, 4G, carte SD ou haut-parleur ne prouvent pas leur présence |
| Le même JSON mentionne RX IR `/dev/lirc0` et TX IR `/dev/lirc1`, contrairement à l'émetteur `ir_tx0` effectivement lié à `lirc0` | Ce JSON n'est pas utilisé comme autorité pour attribuer l'IR ; le DTB et le pilote lié priment |

Les scripts ont été **lus uniquement**, jamais lancés. Les réglages réseau,
identifiants et secrets contenus ailleurs dans la sauvegarde ne sont pas publiés.

### Sources publiques et contrôle binaire complémentaire

- [Constantes de multiplexage AK37E](https://github.com/wireless-tag-com/ak-linux-sdk/blob/30c4a1e1cdf734acaff537b750dd4d49937a04e5/AnyCloud37E_SDK_V1.08/os/kernel/include/dt-bindings/pinctrl/ak_37e_pinctrl.h).
- [Pilote AK37E et table des capacités](https://github.com/wireless-tag-com/ak-linux-sdk/blob/30c4a1e1cdf734acaff537b750dd4d49937a04e5/AnyCloud37E_SDK_V1.08/os/kernel/drivers/pinctrl/anyka/ak_37e_pinctrl.c),
  notamment table `ak_sharepin`, `pin_gpi_groups`, `pin_set_share`,
  `ak_gpio_get_direction`, `ak_gpio_set`, `ak_pmx_gpio_set_direction`.
- [Groupes de référence du SDK](https://github.com/wireless-tag-com/ak-linux-sdk/blob/30c4a1e1cdf734acaff537b750dd4d49937a04e5/AnyCloud37E_SDK_V1.08/os/kernel/arch/arm/boot/dts/anycloud_ak37e_pinctrl.dtsi).
- [Dossier FCC TPP06](https://fccid.io/2BEWX-TPP06) : référence un schéma
  `2BEWX-TPP06_SchemDic`, mais seulement ses métadonnées sont accessibles dans
  l'index consulté. Aucun schéma électrique complet n'a été obtenu.

Empreintes SHA-256 des sources consultées :

| Fichier | SHA-256 |
| --- | --- |
| `ak_37e_pinctrl.c` | `fbe8622fbc648be703d640e5a991ef360301e4865968cfa2192d31eb72f9e0b6` |
| `ak_37e_pinctrl.h` | `f02f59d8d761c31ce1aa54dbd0f21701ee00baadad524badf758e82347dabf00` |
| `anycloud_ak37e_pinctrl.dtsi` | `5af85d84aedb7d728b2af9f5b0974be1e766384f8f419de5d1857a70f56bd241` |

Vérification hors ligne dans la NAND logique, sans OOB :

1. En-têtes uImage trouvés aux offsets `0x200000` et `0x480000` ; chacun annonce
   un zImage ARM de 1 818 384 octets, après 64 octets d'en-tête. Les CRC32
   de chaque en-tête et de chaque charge utile ont été vérifiés.
2. Flux XZ à `+0x3e58` dans chaque zImage ; décompression en mémoire uniquement.
3. SHA-256 du noyau décompressé, identique pour les deux copies :
   `b0b8cb04df7a2f9505ab11fc9cba89438c268e202596557631ac1edc155007f7`.
4. Table du SDK encodée selon la structure ARM little-endian : entier 32 bits,
   sept champs signés de 8 bits et un octet de bourrage par entrée (`<i7bx`).
   Les drapeaux sont évalués uniquement comme constantes entières et OU binaire.
5. Les 1 164 octets concordent à l'offset `0x3a3bf8` du noyau décompressé.
   SHA-256 de cette table :
   `8a56298cd634196b59e1c416f7f52d11bfd42096b1db6f2bff181d40cc23e687`.

Ces contrôles ne fournissent **pas** les numéros des 128 pattes physiques du
processeur, ni la continuité des pistes. Les fichiers du SDK ont été lus, pas
exécutés, compilés ou installés sur le panneau.

Pour convertir ce relevé en schéma de câblage exhaustif, il manque encore la
continuité pastille–composant, les numéros de pattes exacts du boîtier, le brochage
des connecteurs et la validation des tensions. Les vérifications électriques
nécessitent une carte totalement hors tension et une personne qualifiée ; une
étiquette 3,3 V ou 5 V ne garantit pas l'isolation du secteur.
