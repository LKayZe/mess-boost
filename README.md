# Relais boosts X → Telegram

Surveille le profil X de [@JournalDuBet](https://x.com/JournalDuBet) et retransmet dans **ton** canal Telegram
chaque post qui commence par :

- `🟢 BOOST U /` (Unibet)
- `⚫️ BOOST W /` (Winamax)
- `🔴 BOOST B /` (Betclic)

Le texte, la ou les images et le lien du post sont envoyés. Le relais lit la page publique du profil
toutes les ~60 s, sans API payante.

## Ce qu'il te faut

- Un **Mac** qui reste allumé : le relais tourne sur ton ordinateur et s'arrête quand le Mac est éteint
  ou l'écran du MacBook fermé.
- **Telegram**, pour créer ton propre bot et ton propre canal. Ne réutilise jamais le token du bot de quelqu'un d'autre.
- Une dizaine de minutes.

Toutes les commandes ci-dessous se tapent dans l'app **Terminal** (`Cmd + Espace`, tape « Terminal », Entrée) :
copie une ligne, colle-la, appuie sur Entrée.

## 1. Récupérer le projet

1. Sur la page GitHub du projet, clique sur le bouton vert **Code** → **Download ZIP**.
2. Dézippe le fichier, renomme le dossier obtenu en `boost-relay`.
3. Déplace ce dossier dans ton **dossier personnel** (Finder → menu **Aller** → **Départ**, celui avec ta petite maison).
   ⚠️ Pas dans Documents, Bureau ou Téléchargements : macOS empêche le relais d'y accéder quand il tourne en arrière-plan.
4. Dans le Terminal, place-toi dans le dossier :

   ```
   cd ~/boost-relay
   ```

   Refais cette commande à chaque fois que tu rouvres le Terminal, avant les autres.

## 2. Installer

Colle ce bloc dans le Terminal :

```
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
.venv/bin/playwright install chromium
cp -n .env.example .env
```

- Si une fenêtre te propose d'installer les **outils de développement en ligne de commande**, clique sur
  **Installer**, attends la fin, puis recolle le bloc.
- Le téléchargement de Chromium (le navigateur invisible du relais) prend quelques minutes.

## 3. Créer ton canal et ton bot Telegram

1. **Le canal** : dans Telegram, crée un nouveau canal (crayon ✏️ → **Nouveau canal**). Public ou privé, au choix.
2. **Le bot** : ouvre **@BotFather**, envoie `/newbot`, choisis un nom puis un identifiant qui finit par `bot`.
   BotFather te donne un **token** qui ressemble à `1234567890:AAH…`. Garde-le pour toi.
3. **Le bot dans le canal** : ouvre ton canal → **Paramètres** → **Administrateurs** → **Ajouter un administrateur** →
   cherche ton bot → laisse **Publier des messages** activé → **Enregistrer**.

## 4. Remplir le fichier `.env`

Le fichier `.env` contient tes réglages. Il est invisible dans le Finder (son nom commence par un point),
ouvre-le depuis le Terminal :

```
open -e .env
```

Remplis les deux premières lignes, puis enregistre (`Cmd + S`) :

```
TELEGRAM_BOT_TOKEN=le token donné par BotFather
TELEGRAM_CHAT_ID=@nomdetoncanal
```

**Si ton canal est privé**, il n'a pas de @nom. Mets seulement le token, publie n'importe quel message
dans le canal, puis lance :

```
.venv/bin/python bot.py chat-id
```

Recopie dans `.env` la ligne `TELEGRAM_CHAT_ID=-100…` qui correspond à ton canal.

**Facultatif : être prévenu si le relais tombe en panne.** Envoie `/start` à ton bot en message privé,
relance `.venv/bin/python bot.py chat-id`, et recopie le nombre de la ligne marquée `private` dans
`TELEGRAM_ALERT_CHAT_ID=`.

## 5. Tester

```
.venv/bin/python bot.py test     # envoie un message de test dans ton canal
.venv/bin/python bot.py check    # affiche les derniers posts lus sur X et marque les boosts
```

Si le message de test arrive dans ton canal et que `check` affiche des posts, tout est prêt.

## 6. Lancer le relais en continu

```
bash service.sh install
```

Le relais est maintenant un service de ton Mac : il démarre tout seul quand tu ouvres ta session,
tourne en arrière-plan (tu peux fermer le Terminal), redémarre s'il plante et empêche le Mac de se mettre
en veille. Après une coupure (Mac éteint, écran fermé), il envoie les boosts de moins de 2 h encore
visibles sur le profil.

| Commande | Effet |
|---|---|
| `bash service.sh status` | dit si le relais tourne |
| `bash service.sh stop` | arrête le relais |
| `bash service.sh start` | relance le relais |
| `bash service.sh restart` | redémarre le relais (à faire après chaque modification du `.env`) |
| `bash service.sh uninstall` | supprime le service : le relais ne se lancera plus tout seul |

Pour voir ce qu'il fait : `tail -f bot.log`. Tu y trouves une ligne « Lecture de X OK » par heure et une
ligne par boost envoyé. `Ctrl + C` ferme l'affichage sans arrêter le relais.

Sans service, tu peux aussi lancer `bash start.sh` : le relais tourne tant que la fenêtre du Terminal
reste ouverte. Ne fais jamais tourner les deux en même temps, sinon chaque boost est envoyé deux fois.

## Réglages (`.env`)

Après une modification, enregistre puis lance `bash service.sh restart`.

| Variable | Rôle | Défaut |
|---|---|---|
| `TELEGRAM_BOT_TOKEN` | token de ton bot (BotFather) | à remplir |
| `TELEGRAM_CHAT_ID` | ton canal : `@nom` ou `-100…` | à remplir |
| `TELEGRAM_ALERT_CHAT_ID` | ton identifiant Telegram perso pour être prévenu en cas de panne | vide |
| `POLL_SECONDS` | intervalle entre deux vérifications (secondes) | `60` |
| `MAX_AGE_MINUTES` | un boost plus ancien n'est pas envoyé (ex. au redémarrage) | `120` |
| `INCLUDE_LINK` | ajoute le lien du post X sous le message | `true` |
| `BROWSER_CHANNEL` | navigateur utilisé, laisse `chromium` | `chromium` |
| `X_AUTH_TOKEN`, `X_CT0` | session d'un compte X secondaire, pour un serveur (voir « Héberger avec Coolify ») | vide |
| `DATA_DIR` | dossier de `seen.json`, `browser_profile`, `bot.log` | dossier du projet (`/data` en Docker) |

`BROWSER_CHANNEL=chrome` utiliserait ton Google Chrome : macOS le confondrait avec l'instance invisible du
relais, et Chrome ne s'ouvrirait plus quand tu cliques dessus.

## Si ça ne marche pas

- **`bot.py test` échoue** : vérifie le token dans `.env` et que le bot est bien administrateur du canal.
- **`bot.py chat-id` dit « Aucun canal trouvé »** : ajoute le bot comme administrateur, publie un message
  dans le canal, puis relance la commande.
- **Rien n'arrive dans le canal** : lance `bash service.sh status`, puis regarde la fin de `bot.log`
  (`tail -50 bot.log`) et `crash.log`.
- **`bot.log` affiche « aucun post affiché »** (capture d'écran dans `debug.png`) : X bloque la lecture
  sans compte. Connecte le relais à un **compte X secondaire**, jamais ton compte principal :

  ```
  bash service.sh stop
  .venv/bin/python bot.py login
  bash service.sh start
  ```

  Une fenêtre de navigateur s'ouvre : connecte-toi, puis appuie sur Entrée dans le Terminal.
  Pour déconnecter le relais de X, supprime le dossier `browser_profile`.

## Mettre à jour

Retélécharge le ZIP, copie son contenu dans ton dossier `boost-relay` en remplaçant les fichiers, puis lance
`bash service.sh restart`. Tes réglages (`.env`) et ta session X (`browser_profile`) ne sont pas dans le ZIP,
ils ne sont donc pas écrasés.

## À ne jamais partager

- Le fichier **`.env`** : il contient le token de ton bot. Avec, n'importe qui peut publier dans ton canal.
- Le dossier **`browser_profile`** : il contient ta session X. Avec, n'importe qui peut utiliser ton compte X.

Ni l'un ni l'autre n'est envoyé sur GitHub (voir `.gitignore`).

## Sous Linux

Le relais fonctionne aussi. À l'étape 2, remplace la troisième ligne par
`.venv/bin/playwright install --with-deps chromium`, puis lance-le avec `bash start.sh`.
`service.sh` ne marche que sur Mac.

## Héberger avec Coolify (déploiement automatique)

Le relais tourne 24h/24 sur un VPS où est installé [Coolify](https://coolify.io). Chaque push sur `main`
lance les tests, puis — s'ils passent — demande à Coolify de reconstruire l'image et de relancer le relais
(workflow `.github/workflows/deploy.yml`). Une pull request lance seulement les tests.

```
git push main ──► GitHub Actions : pytest ──► POST /api/v1/deploy ──► Coolify : build Dockerfile ──► relais relancé
                                      └─ échec : rien n'est déployé, l'ancienne version continue de tourner
```

Mémoire : Chromium prend 300 à 500 Mo. Avec Coolify et d'autres projets sur le même serveur, vise 2 Go de RAM au minimum.

### La ressource Coolify

Projet → *New resource → Private Repository (with Deploy Key)* :

- dépôt en `git@github.com:…/mess-boost.git`, branche `main`, build pack **Dockerfile** ;
- *Domains* : aucun (le relais n'a pas de site web) ;
- *Persistent Storage* : volume monté sur **`/data`** — sinon la mémoire des boosts envoyés est perdue
  à chaque déploiement et les boosts des 2 dernières heures repartent en double ;
- *Healthcheck* : type *Container command*, commande `python bot.py healthcheck`,
  intervalle 60 s, timeout 10 s, 3 essais, start period 120 s ;
- *Advanced → Container naming* : **Consistent name (no rolling updates)**, sinon deux relais tournent
  en même temps pendant chaque déploiement et chaque boost part en double ;
- *Environment Variables* : `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, et au besoin `TELEGRAM_ALERT_CHAT_ID`,
  `X_AUTH_TOKEN`, `X_CT0`, `POLL_SECONDS`…

Pour la CI/CD : un token d'API Coolify avec la seule permission **deploy**, limité à cette ressource, puis dans GitHub
(*Settings → Secrets and variables → Actions*) les secrets `COOLIFY_URL` (sans `/` final) et `COOLIFY_TOKEN`.
L'identifiant de la ressource (`APP_UUID`) est écrit dans le workflow.

### Si X bloque la lecture depuis le serveur

Les adresses IP de serveurs sont plus souvent bloquées par X que celles d'une box. Si les logs affichent
« aucun post affiché » (capture dans `/data/debug.png`), donne au relais la session d'un **compte X secondaire**,
jamais ton compte principal. `bot.py login` ne marche pas sur un serveur sans écran, on passe donc par deux cookies :

1. Sur ton ordinateur, connecte-toi à x.com avec le compte secondaire.
2. Outils de développement (`F12`) → onglet **Application** (Chrome) ou **Stockage** (Firefox) → **Cookies** → `https://x.com`.
3. Copie les valeurs de `auth_token` et `ct0` dans les variables `X_AUTH_TOKEN` et `X_CT0` de Coolify, puis **Restart**.
4. Ne te déconnecte pas de ce compte sur ton ordinateur : la déconnexion invalide la session du relais aussi.
   Ferme simplement l'onglet.

Ces deux valeurs donnent accès au compte X : traite-les comme un mot de passe.

### Changer un réglage

Modifie la variable dans *Environment Variables*, puis **Restart** (il n'y a pas de fichier `.env` dans le conteneur).
Les logs sont dans l'onglet *Logs* de la ressource, et dans `/data/bot.log`.
