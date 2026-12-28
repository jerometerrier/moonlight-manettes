#!/bin/sh
# Installe les dépendances et ajoute « Manettes Moonlight » au menu et au bureau.
set -e
dir=$(cd "$(dirname "$0")" && pwd)
sudo apt install -y python3-evdev python3-tk python3-aiohttp python3-qrcode
apps="$HOME/.local/share/applications"
mkdir -p "$apps"
cat > "$apps/manettes-moonlight.desktop" <<END
[Desktop Entry]
Type=Application
Name=Manettes Moonlight
Comment=Wiimotes, SideWinder et téléphones pour Moonlight
Exec=/usr/bin/python3 "$dir/interface.py"
Icon=input-gaming
Categories=Game;
Terminal=false
END
desktop=$(xdg-user-dir DESKTOP 2>/dev/null || echo "$HOME/Desktop")
if [ -d "$desktop" ] && [ "$desktop" != "$HOME" ]; then
    cp "$apps/manettes-moonlight.desktop" "$desktop/"
    chmod +x "$desktop/manettes-moonlight.desktop"
fi
echo "C'est prêt : ouvre « Manettes Moonlight » depuis le menu, rubrique Jeux."
