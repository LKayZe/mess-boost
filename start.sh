#!/bin/bash
# Lance le relais en continu dans le Terminal et le redémarre s'il s'arrête.
cd "$(dirname "$0")"
trap 'echo; echo "Relais arrêté."; exit 0' INT
while true; do
  .venv/bin/python bot.py
  echo "Le relais s'est arrêté, redémarrage dans 30 s (Ctrl+C pour quitter)…"
  sleep 30
done
