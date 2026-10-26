# Relais boosts X → Telegram

Surveille le profil X de [@JournalDuBet](https://x.com/JournalDuBet) et retransmet dans un canal Telegram
chaque post qui commence par :

- `🟢 BOOST U /` (Unibet)
- `⚫️ BOOST W /` (Winamax)
- `🔴 BOOST B /` (Betclic)

Le texte, la ou les images et le lien du post sont envoyés. Le bot lit la page publique du profil
toutes les ~60 s, sans compte X ni API payante.

## 1. Créer le bot Telegram (une seule fois)

1. Dans Telegram, ouvre **@BotFather**, envoie `/newbot`, choisis un nom puis un identifiant finissant par `bot`.
   BotFather te donne un **token** (`1234567890:AAH…`).
2. Ouvre ton canal → **Paramètres → Administrateurs → Ajouter un administrateur** → cherche ton bot →
   laisse **Publier des messages** activé → Enregistrer.

## 2. Configurer

Ouvre le fichier `.env` et remplis :

```
TELEGRAM_BOT_TOKEN=le token de BotFather
TELEGRAM_CHAT_ID=@nomducanal
```

Si le canal est **privé**, il n'a pas de @nom. Mets seulement le token, puis lance :

```
.venv/bin/python bot.py chat-id
```

et recopie la ligne `TELEGRAM_CHAT_ID=-100…` affichée dans `.env`.

## 3. Tester

```
.venv/bin/python bot.py test     # envoie un message de test dans le canal
.venv/bin/python bot.py check    # affiche les derniers posts lus sur X et marque les boosts
```

## 4. Lancer

Le relais est installé comme service macOS (`~/Library/LaunchAgents/com.alexb.boost-relay.plist`) :
il démarre tout seul à l'ouverture de session, tourne en arrière-plan et redémarre s'il plante.
Il empêche la mise en veille du Mac, mais **s'arrête si le Mac est éteint ou l'écran du MacBook fermé**.
Au réveil, il renvoie les boosts de moins de 2 h encore visibles sur le profil.

Suivre ce qu'il fait : `tail -f bot.log` (une ligne « Lecture de X OK » par heure, une ligne par boost envoyé).

```
launchctl bootout gui/$(id -u)/com.alexb.boost-relay                                  # arrêter
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.alexb.boost-relay.plist   # relancer
launchctl kickstart -k gui/$(id -u)/com.alexb.boost-relay                             # redémarrer (après modif du .env)
```

Pour le désactiver définitivement : l'arrêter, puis supprimer le fichier `.plist`.
`./start.sh` lance le relais dans un Terminal à la place du service. Ne fais jamais tourner les deux
en même temps.

## Réglages (`.env`)

| Variable | Rôle | Défaut |
|---|---|---|
| `POLL_SECONDS` | intervalle entre deux vérifications | `60` |
| `MAX_AGE_MINUTES` | un boost plus ancien n'est pas envoyé (ex. au redémarrage) | `120` |
| `INCLUDE_LINK` | ajoute le lien du post X sous le message | `true` |
| `TELEGRAM_ALERT_CHAT_ID` | ton identifiant Telegram perso pour être prévenu si le relais tombe en panne | vide |

## Si X bloque la lecture sans compte

Si `bot.log` affiche des erreurs « aucun post affiché » (capture dans `debug.png`), connecte le relais
à un **compte X secondaire** (jamais ton compte principal) :

```
.venv/bin/python bot.py login
```

Une fenêtre Chrome s'ouvre : connecte-toi, puis appuie sur Entrée dans le Terminal. Le relais doit
être arrêté pendant cette opération. Pour se déconnecter, supprime le dossier `browser_profile`.

## Installation sur un autre ordinateur

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/playwright install chromium        # sous Linux : --with-deps chromium
cp .env.example .env
```

Le bot utilise son propre Chromium, pas ton Google Chrome. Avec `BROWSER_CHANNEL=chrome`, macOS confondrait
l'instance invisible du bot avec ton Chrome, qui ne s'ouvrirait plus quand tu cliques dessus.
