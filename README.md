# Wiimote, SideWinder et téléphones dans Moonlight, sur Raspberry Pi

Utiliser des Wiimotes (avec ou sans Nunchuk) et une Microsoft SideWinder Freestyle Pro ou un smartphone pour jouer en streaming avec [Moonlight](https://moonlight-stream.org/) sur Raspberry Pi OS, avec un PC Windows sous [Sunshine](https://github.com/LizardByte/Sunshine).

`manettes_xbox.py` présente chaque manette comme une **manette Xbox 360 virtuelle**, que Moonlight reconnaît sans configuration.

> **État :** la logique (correspondance des touches, plusieurs manettes, branchement et débranchement) a été testée en simulation. Les essais sur du vrai matériel restent à confirmer.

## Le problème

La chaîne complète est la suivante :

```
manette → Raspberry Pi (Moonlight) → PC Windows (Sunshine) → Steam
```

Si Moonlight comprend mal la manette, ni Sunshine ni Steam ne peuvent corriger.

- **Wiimote :** le pilote Linux `hid-wiimote` présente la croix comme les flèches d'un clavier, + et − comme des touches multimédia, et le Nunchuk comme un appareil séparé. La croix peut donc marcher dans les menus de Moonlight sans qu'aucune manette n'arrive dans Steam.
- **SideWinder :** elle a deux modes. Capteur de mouvement coupé, la croix est envoyée sur les axes X/Y. Capteur actif, elle passe par le « chapeau » (HAT) et les axes X/Y donnent l'inclinaison.

## Ce que fait le programme

- Il réunit chaque Wiimote et son Nunchuk en une seule manette.
- Il gère plusieurs manettes à la fois, une manette virtuelle par joueur.
- Il passe la Wiimote à l'horizontale quand le Nunchuk est débranché, et revient au mode normal quand il est rebranché.
- Il gère les deux modes de la SideWinder.
- Il transforme les smartphones en manettes tactiles, sans application à installer.
- Une petite fenêtre (`interface.py`) le démarre, montre les manettes connectées et change les boutons de la Wiimote à la volée.
- Il masque les manettes d'origine aux autres programmes tant qu'il tourne, pour éviter les doublons. Elles redeviennent visibles à l'arrêt.

## Installation

### Sur le Raspberry Pi

```bash
git clone https://github.com/jerometerrier/moonlight-manettes.git
cd moonlight-manettes
./installer.sh
```

`installer.sh` installe les paquets Python nécessaires (`evdev`, `tk`, `aiohttp`, `qrcode`), puis ajoute « Manettes Moonlight » au menu et au bureau.

Appairer les Wiimotes depuis le menu Bluetooth du Pi, avec le bouton rouge SYNC. Vérifier avec :

```bash
bluetoothctl devices Connected
```

### Sur le PC Windows

1. Installer [ViGEmBus](https://github.com/nefarius/ViGEmBus/releases) 1.17 ou plus récent, s'il n'est pas déjà présent. Sunshine s'en sert pour créer la manette côté Windows.
2. Dans Sunshine (`https://localhost:47990`), **Configuration → Input** :
   - entrée manette activée ;
   - pilote : **ViGEmBus uniquement** ;
   - manette émulée : **Xbox 360**.
3. Pour que le bouton Xbox (Home) ouvre Steam et non la Game Bar : `ms-settings:gaming-gamebar`, puis désactiver l'ouverture par la manette.

## Utilisation

1. Connecter les manettes, dans l'ordre des joueurs.
2. Ouvrir **Manettes Moonlight** depuis le menu, rubrique Jeux (ou `python3 interface.py`, sans `sudo`).
3. Attendre que les manettes apparaissent, puis cliquer sur **Ouvrir Moonlight**.

Laisser la fenêtre ouverte pendant le jeu : la fermer arrête le programme. Le profil choisi s'applique tout de suite, même pendant un stream, et il est conservé pour la fois suivante.

### Avec un smartphone

1. Connecter le téléphone au même réseau que le Pi (le Pi peut être en Ethernet).
2. Scanner le QR code de la fenêtre avec l'appareil photo et ouvrir le lien.
3. Le téléphone affiche « Joueur 2 », par exemple : il est prêt.
4. Toucher ce texte pour saisir son prénom : il s'affiche dans la fenêtre du Pi et le téléphone le retient.

- **Mode simple** : croix ou joystick au choix (bouton au centre), A/B/X/Y, LB et RB. **Mode complet** : croix, deux sticks et gâchettes.
- **Quitter** : maintenir plus d'une seconde pour fermer le stream.
- La manette s'affiche à l'horizontale même si la rotation du téléphone est verrouillée.
- Jusqu'à 4 téléphones. La place est gardée **30 minutes** si l'un d'eux se met en veille ou ferme la page ; il la retrouve en rouvrant la page. Durée réglable avec `GRACE`, dans `telephones.py`.
- Pour savoir à qui est un téléphone : bouton **Faire vibrer** dans la fenêtre. L'écran clignote aussi avec le numéro de joueur, car les iPhone ne vibrent pas depuis une page web.
- Sans prénom, la fenêtre affiche le nom d'appareil connu de la box, ou à défaut « Android » ou « iPhone ».
- Pour libérer une place tout de suite : bouton **Déconnecter** à côté du téléphone, dans la fenêtre. Un toucher sur le téléphone suffit pour revenir.
- Si les 4 places sont prises, un nouveau téléphone remplace celui qui est en veille depuis le plus longtemps.

La page n'est pas chiffrée (HTTP) et l'adresse contient un code secret : elle est faite pour le réseau de la maison. Ne pas ouvrir le port 8770 sur Internet. Pour changer le code, supprimer `~/.config/manettes_xbox.json` et relancer.

Sans interface (les téléphones ne sont alors pas disponibles) :

```bash
sudo python3 manettes_xbox.py --profil ab   # ou xy
```

## Correspondance des touches

### Wiimote

| Xbox | Avec Nunchuk | Horizontale, profil `ab` | Horizontale, profil `xy` |
|---|---|---|---|
| Stick gauche | Stick du Nunchuk | – | – |
| Croix | Croix | Croix (tournée) | Croix (tournée) |
| A | A | 1 | A |
| B | B | 2 | B |
| X | 1 | A | 1 |
| Y | 2 | B | 2 |
| LB / RB | C / Z | – | – |
| Select / Start | − / + | − / + | − / + |
| Bouton Xbox | Home | Home | Home |
| **Quitter le stream** | **− + C Z** | **− + Home** | **− + Home** |

### SideWinder Freestyle Pro

| Xbox | SideWinder |
|---|---|
| Croix | Croix |
| Stick gauche | Inclinaison (capteur actif) |
| A, B, X, Y | A, B, X, Y |
| LT / RT | C / Z |
| LB / RB | Gâchettes gauche / droite |
| Start | Start |
| Select | Dixième bouton (n° 9 dans `jstest`) |

Pour changer une touche, modifier les tableaux `WII_BUTTONS`, `WII_H_PROFILES` ou `SIDEWINDER_BUTTONS` au début de `manettes_xbox.py`. Un profil ajouté dans `WII_H_PROFILES` apparaît tout seul dans la fenêtre.

## Limites

- Beaucoup de jeux Windows acceptent 4 manettes au maximum, tous types confondus.
- Wiimote et SideWinder n'ont pas de stick droit : beaucoup de jeux 3D récents ne sont pas jouables.
- Pas de pointage à l'écran ni de détection de mouvement pour la Wiimote.
- Manette classique et Wii U Pro non prises en charge.
- Windows voit toujours une « manette Xbox 360 », jamais le vrai modèle.

## Dépannage

| Symptôme | À vérifier |
|---|---|
| Rien dans `joy.cpl` sur le PC | La manette virtuelle n'existe que pendant le stream. Lancer le programme avant Moonlight, puis vérifier les réglages de Sunshine. |
| Pas de ligne « Nouvelle manette » | Manette connectée ? `grep "Name=" /proc/bus/input/devices` |
| La croix de la SideWinder ne répond pas | Tester avec `jstest /dev/input/js0` (paquet `joystick`), programme arrêté |
| Le téléphone n'ouvre pas la page | Même réseau que le Pi ? Un réseau « invité » isole souvent les appareils. Désactiver les données mobiles ou le VPN pour tester. |
| Steam ou Big Picture se rouvre après le stream | Voir [Fermer Steam à la fin du stream](#fermer-steam-à-la-fin-du-stream) |
| Manette invisible après un plantage | La débrancher ou la reconnecter |
| Mauvais nom affiché dans `joy.cpl` | Nom gardé en mémoire par Windows, sans effet sur les jeux |

## Fermer Steam à la fin du stream

Par défaut, quitter le stream laisse Steam ouvert, ou le fait revenir à sa version classique. Ce réglage le ferme complètement. Il a été vérifié en conditions réelles (Windows, Sunshine, Moonlight).

### Installation

1. Sur le PC, ouvrir Sunshine (`https://localhost:47990`), puis **Applications → Steam Big Picture → Command Preparations → Undo**.
2. Supprimer les commandes `steam://` du champ **Undo**. Garder celle qui ouvre Big Picture, dans **Detached Commands**.
3. Coller cette commande sur une seule ligne, puis enregistrer :

```
powershell -NoProfile -WindowStyle Hidden -Command "if (Get-Process steam -EA 0) { & (Get-Process steam)[0].Path -shutdown; Wait-Process steam -Timeout 20 -EA 0; Stop-Process -Name steam,steamwebhelper -Force -EA 0 }"
```

4. Dans Moonlight, activer l'option qui **quitte l'application sur le PC hôte à la fin du stream**. Sinon, la session reste en pause et la commande n'est pas exécutée.

Pour l'essayer sans stream : ouvrir Big Picture, puis coller la commande dans PowerShell.

### Ce que fait la commande

| Étape | Rôle |
|---|---|
| `if (Get-Process steam …)` | Ne fait rien si Steam est déjà fermé, donc ne peut pas le rouvrir |
| `… -shutdown` | Demande à Steam de se fermer proprement |
| `Wait-Process … -Timeout 20` | Attend 20 secondes au plus |
| `Stop-Process … -Force` | Force la fermeture de ce qui reste |

**Sauvegarder sa partie avant de quitter :** un jeu encore ouvert peut perdre sa progression, et une synchronisation Steam Cloud de plus de 20 secondes serait interrompue. Augmenter `-Timeout` si besoin.

### Pourquoi pas `steam://` ?

- `steam://close/bigpicture` ferme seulement Big Picture et revient à la version classique.
- `steam://exit` ferme Steam, mais comme toute adresse `steam://`, elle le lance s'il n'est pas ouvert : Big Picture peut alors se rouvrir.

## Sources

- [hid-wiimote-plus](https://github.com/dkosmari/hid-wiimote-plus) : différences avec le pilote Wii d'origine
- [SDL n° 5116](https://github.com/libsdl-org/SDL/issues/5116) : stick du Nunchuk lu en tout ou rien
- [SDL n° 14708](https://github.com/libsdl-org/SDL/issues/14708) : boutons de la SideWinder Freestyle Pro
- [gameport-adapter n° 116](https://github.com/necroware/gameport-adapter/pull/116) : les deux modes de la SideWinder
- [Dépannage de Sunshine](https://docs.lizardbyte.dev/projects/sunshine/latest/md_docs_2troubleshooting.html) : pilotes de manette sous Windows

## Licence

[MIT](LICENSE)
