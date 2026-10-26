#!/bin/bash
# Installe et pilote le relais comme service macOS : il démarre à l'ouverture de session,
# tourne en arrière-plan et redémarre s'il plante.
cd "$(dirname "$0")"
DIR="$(pwd)"
LABEL="com.$(whoami).boost-relay"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"
TARGET="gui/$(id -u)/$LABEL"

case "$1" in
  install)
    if [ ! -x .venv/bin/python ] || [ ! -f .env ]; then
      echo "❌ Fais d'abord l'installation et remplis le fichier .env (étapes 2 à 4 du README)."
      exit 1
    fi
    mkdir -p "$HOME/Library/LaunchAgents"
    cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>$LABEL</string>

    <!-- bot.py empêche lui-même la mise en veille du Mac tant qu'il tourne -->
    <key>ProgramArguments</key>
    <array>
        <string>$DIR/.venv/bin/python</string>
        <string>$DIR/bot.py</string>
    </array>
    <key>WorkingDirectory</key>
    <string>$DIR</string>

    <!-- Démarre à l'ouverture de session et redémarre s'il s'arrête -->
    <key>RunAtLoad</key>
    <true/>
    <key>KeepAlive</key>
    <true/>
    <key>ThrottleInterval</key>
    <integer>30</integer>

    <!-- Le journal normal est déjà dans bot.log ; ici seulement les plantages -->
    <key>StandardOutPath</key>
    <string>/dev/null</string>
    <key>StandardErrorPath</key>
    <string>$DIR/crash.log</string>
</dict>
</plist>
EOF
    launchctl bootout "$TARGET" 2>/dev/null && sleep 2
    launchctl bootstrap "gui/$(id -u)" "$PLIST" && echo "✅ Relais installé et lancé. Pour le suivre : tail -f bot.log"
    ;;
  start)
    launchctl bootstrap "gui/$(id -u)" "$PLIST" && echo "✅ Relais lancé."
    ;;
  stop)
    launchctl bootout "$TARGET" && echo "⏹ Relais arrêté."
    ;;
  restart)
    launchctl kickstart -k "$TARGET" && echo "✅ Relais redémarré."
    ;;
  status)
    if launchctl print "$TARGET" 2>/dev/null | grep -q "state = running"; then
      echo "✅ Le relais tourne."
    else
      echo "⏹ Le relais ne tourne pas."
    fi
    ;;
  uninstall)
    launchctl bootout "$TARGET" 2>/dev/null
    rm -f "$PLIST"
    echo "🗑 Service supprimé : le relais ne se lancera plus tout seul."
    ;;
  *)
    echo "Usage : bash service.sh install | start | stop | restart | status | uninstall"
    exit 1
    ;;
esac
