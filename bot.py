#!/usr/bin/env python3
"""
Relais X -> Telegram : retransmet dans un canal Telegram les posts de @JournalDuBet
qui commencent par « 🟢 BOOST U / », « ⚫️ BOOST W / » ou « 🔴 BOOST B / ».

Commandes :
  python bot.py            lance le relais (tourne en continu)
  python bot.py check      affiche les derniers posts lus sur X et ceux qui seraient envoyés
  python bot.py chat-id    affiche l'identifiant du canal Telegram (une fois le bot admin du canal)
  python bot.py test       envoie un message de test dans le canal
  python bot.py login      (optionnel) se connecter à X avec un compte secondaire
  python bot.py healthcheck  code 0 si le relais tourne (healthcheck Docker / Coolify)

Sur un serveur (Docker, Coolify), tous les réglages passent par des variables d'environnement
et les données (session X, posts déjà envoyés, logs) vont dans DATA_DIR (un volume persistant).
"""

import argparse
import json
import logging
import logging.handlers
import os
import random
import re
import signal
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

import requests
from dotenv import load_dotenv
from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import TimeoutError as PlaywrightTimeout
from playwright.sync_api import sync_playwright

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

X_USERNAME = os.getenv("X_USERNAME", "JournalDuBet").strip().lstrip("@")
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "").strip()
TELEGRAM_ALERT_CHAT_ID = os.getenv("TELEGRAM_ALERT_CHAT_ID", "").strip()
POLL_SECONDS = int(os.getenv("POLL_SECONDS", "60"))
MAX_AGE_MINUTES = int(os.getenv("MAX_AGE_MINUTES", "120"))
INCLUDE_LINK = os.getenv("INCLUDE_LINK", "true").strip().lower() in ("1", "true", "yes", "oui")
# « chromium » = Chromium complet de Playwright (Chrome for Testing), séparé du Chrome de l'utilisateur.
# Avec « chrome », macOS confond l'instance invisible du bot avec le vrai Chrome, qui ne s'ouvre plus.
# Vide = Chromium allégé (headless shell), auquel X affiche une page blanche.
BROWSER_CHANNEL = os.getenv("BROWSER_CHANNEL", "chromium").strip() or None
# Session X d'un compte secondaire, pour un serveur sans écran où « bot.py login » est impossible :
# valeurs des cookies « auth_token » et « ct0 » de x.com (voir README).
X_AUTH_TOKEN = os.getenv("X_AUTH_TOKEN", "").strip()
X_CT0 = os.getenv("X_CT0", "").strip()

PROFILE_URL = f"https://x.com/{X_USERNAME}"
# Dossier des données qui doivent survivre aux redémarrages (session X, posts déjà envoyés, logs).
# Par défaut le dossier du projet ; en Docker, un volume monté (ex. DATA_DIR=/data).
DATA_DIR = Path(os.getenv("DATA_DIR", "").strip() or BASE_DIR)
DATA_DIR.mkdir(parents=True, exist_ok=True)
BROWSER_PROFILE_DIR = DATA_DIR / "browser_profile"
SEEN_FILE = DATA_DIR / "seen.json"
DEBUG_SCREENSHOT = DATA_DIR / "debug.png"
HEARTBEAT_FILE = DATA_DIR / "heartbeat"  # mis à jour à chaque tour de boucle, lu par « healthcheck »

# « 🟢 BOOST U / », « ⚫️ BOOST W / », « 🔴 BOOST B / » — emoji facultatif, espaces et casse tolérés.
BOOST_RE = re.compile(r"^\s*(?:[🟢⚫🔴]\s*)?BOOST\s*[UWB]\s*/", re.IGNORECASE)
TRUNCATION_MARKERS = ("Voir plus", "Afficher plus", "Show more")
ALERT_AFTER_FAILURES = 5
MAX_BACKOFF_FACTOR = 15
HEARTBEAT_EVERY = 60  # une ligne « Lecture de X OK » environ toutes les heures
# Plus long tour de boucle possible : attente maximale (backoff) + aléa + délais de chargement de la page.
HEALTHCHECK_MAX_AGE = POLL_SECONDS * MAX_BACKOFF_FACTOR + 15 + 300
MAX_BROWSER_FAILURES = 3  # au-delà, on quitte pour repartir avec un navigateur neuf
# Chromium (et le pilote Node de Playwright) grossissent au fil des heures sur un site aussi lourd que X :
# on referme tout et on relance un navigateur neuf toutes les N vérifications (~30 min par défaut).
BROWSER_RECYCLE_CHECKS = int(os.getenv("BROWSER_RECYCLE_CHECKS", "30"))
# Inutiles pour lire les posts et coûteux en RAM/CPU. Les photos des posts restent autorisées :
# X n'affiche certaines images (donc leur adresse) qu'une fois chargées.
BLOCKED_RESOURCES = {"image", "media", "font"}
ALLOWED_IMAGES = "pbs.twimg.com/media/"
LIGHT_BROWSER_ARGS = [
    "--autoplay-policy=user-gesture-required", "--mute-audio", "--disable-gpu",
    # Mémoire : /dev/shm ne fait que 64 Mo dans Docker (Chromium y plante), un seul onglet à la fois
    # suffit, et rien ne doit tourner en arrière-plan entre deux vérifications.
    "--disable-dev-shm-usage", "--renderer-process-limit=2", "--disable-background-networking",
    "--disable-extensions", "--disable-component-update", "--js-flags=--max-old-space-size=384",
]

# Lit les posts affichés sur la page de profil. Fonctionne avec la nouvelle interface de X
# (div[dir=auto].whitespace-pre-wrap) comme avec l'ancienne (data-testid="tweetText").
EXTRACT_POSTS_JS = r"""
(user) => {
  const textOf = (el) => {
    let s = "";
    for (const n of el.childNodes) {
      if (n.nodeType === Node.TEXT_NODE) s += n.nodeValue;
      else if (n.nodeName === "IMG") s += n.alt || "";
      else if (n.nodeName === "BR") s += "\n";
      else if (n.nodeType === Node.ELEMENT_NODE) s += textOf(n);
    }
    return s;
  };
  const posts = [];
  for (const article of document.querySelectorAll("article")) {
    // Ignore ce qui appartient à un post cité (article imbriqué).
    const own = (el) => el.closest("article") === article;
    const match = [...article.querySelectorAll('a[href*="/status/"]')]
      .filter(own)
      .map((a) => new URL(a.href, location.href).pathname.match(/^\/([^/]+)\/status\/(\d+)\/?$/))
      .find(Boolean);
    if (!match || match[1].toLowerCase() !== user.toLowerCase()) continue;
    const textEl = [...article.querySelectorAll('[data-testid="tweetText"], div[dir="auto"].whitespace-pre-wrap')]
      .find(own);
    const photos = [...article.querySelectorAll('img[src*="pbs.twimg.com/media/"]')]
      .filter(own)
      .map((img) => img.src);
    posts.push({ id: match[2], text: textEl ? textOf(textEl) : "", photos });
  }
  return posts;
}
"""

log = logging.getLogger("relais")


def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s  %(levelname)-7s %(message)s",
        datefmt="%d/%m %H:%M:%S",
        handlers=[
            logging.StreamHandler(sys.stdout),
            # Taille bornée : sur un serveur, le relais tourne des mois sans qu'on vide le fichier.
            logging.handlers.RotatingFileHandler(DATA_DIR / "bot.log", maxBytes=1_000_000, backupCount=3,
                                                 encoding="utf-8"),
        ],
    )


# ---------------------------------------------------------------------------
# X
# ---------------------------------------------------------------------------

def open_browser(p, headless):
    # X renvoie une erreur 403 aux navigateurs dont l'user-agent contient « HeadlessChrome » :
    # on récupère celui du Chrome installé et on le corrige.
    probe = p.chromium.launch(channel=BROWSER_CHANNEL, headless=True, args=LIGHT_BROWSER_ARGS)
    try:
        user_agent = probe.new_page().evaluate("navigator.userAgent").replace("HeadlessChrome", "Chrome")
    finally:
        probe.close()                   # même en cas d'erreur : sinon ce Chromium reste ouvert
    context = p.chromium.launch_persistent_context(
        str(BROWSER_PROFILE_DIR),
        channel=BROWSER_CHANNEL,
        headless=headless,
        user_agent=user_agent,
        locale="fr-FR",
        viewport={"width": 1280, "height": 1000},
        args=["--disable-blink-features=AutomationControlled"] + (LIGHT_BROWSER_ARGS if headless else []),
    )
    if X_AUTH_TOKEN and X_CT0:
        context.add_cookies([
            {"name": name, "value": value, "domain": ".x.com", "path": "/", "secure": True,
             "httpOnly": name == "auth_token", "sameSite": "None"}
            for name, value in (("auth_token", X_AUTH_TOKEN), ("ct0", X_CT0))
        ])
    if headless:
        def block_heavy(route):
            request = route.request
            if request.resource_type in BLOCKED_RESOURCES and ALLOWED_IMAGES not in request.url:
                route.abort()
            else:
                route.continue_()
        context.route("**/*", block_heavy)
        for page in context.pages:  # onglet vide ouvert d'office
            page.close()
    return context


def recycle_browser(p, context):
    """Referme le navigateur (tous ses processus) et en relance un neuf, pour borner sa mémoire."""
    try:
        context.close()
    except PlaywrightError as exc:
        log.warning("Fermeture du navigateur : %s", str(exc).splitlines()[0])
    return open_browser(p, headless=True)


def read_posts(context):
    # Un onglet neuf par lecture, refermé aussitôt : rien ne tourne entre deux vérifications.
    page = context.new_page()
    try:
        return fetch_posts(page)
    finally:
        page.close()


def tweet_time(tweet_id):
    """Date de publication, déduite de l'identifiant du post (format « snowflake » de X)."""
    return datetime.fromtimestamp(((int(tweet_id) >> 22) + 1288834974657) / 1000, tz=timezone.utc)


def clean_text(raw):
    text = raw.replace("\r", "").strip()
    for marker in TRUNCATION_MARKERS:
        if text.endswith(marker):
            return text[: -len(marker)].rstrip() + "…"
    return text


def full_size_photo(url):
    # Telegram n'accepte pas toujours le WebP : on demande le JPEG en grande taille.
    return urlparse(url)._replace(query="format=jpg&name=large").geturl()


def fetch_posts(page):
    page.goto(PROFILE_URL, wait_until="domcontentloaded", timeout=45_000)
    try:
        page.wait_for_selector("article", timeout=30_000)
    except PlaywrightTimeout:
        page.screenshot(path=str(DEBUG_SCREENSHOT))
        raise RuntimeError(f"aucun post affiché sur {page.url} (capture : {DEBUG_SCREENSHOT.name})")
    page.wait_for_timeout(2_000)  # laisse le temps aux posts suivants de s'afficher

    posts = {}
    for raw in page.evaluate(EXTRACT_POSTS_JS, X_USERNAME):
        if raw["id"] in posts:
            continue
        posts[raw["id"]] = {
            "id": raw["id"],
            "text": clean_text(raw["text"]),
            "photos": [full_size_photo(u) for u in dict.fromkeys(raw["photos"])],
            "created": tweet_time(raw["id"]),
            "url": f"https://x.com/{X_USERNAME}/status/{raw['id']}",
        }
    return sorted(posts.values(), key=lambda post: int(post["id"]))


def is_boost(text):
    return bool(BOOST_RE.match(text.replace("️", "")))


def age_minutes(post):
    return (datetime.now(timezone.utc) - post["created"]).total_seconds() / 60


# ---------------------------------------------------------------------------
# Telegram
# ---------------------------------------------------------------------------

def telegram(method, **params):
    url = f"https://api.telegram.org/bot{TELEGRAM_BOT_TOKEN}/{method}"
    for attempt in range(3):
        resp = requests.post(url, json=params, timeout=30)
        data = resp.json()
        if data.get("ok"):
            return data["result"]
        retry_after = data.get("parameters", {}).get("retry_after")
        if retry_after and attempt < 2:
            time.sleep(retry_after + 1)
            continue
        raise RuntimeError(f"Telegram {method} : {data.get('description', resp.status_code)}")


def build_message(post):
    message = post["text"]
    if INCLUDE_LINK:
        message += f"\n\n🔗 {post['url']}"
    return message


def send_post(post):
    message = build_message(post)
    photos = post["photos"][:10]
    caption = message if len(message) <= 1024 else None  # limite Telegram pour une légende
    if photos:
        try:
            if len(photos) == 1:
                params = {"chat_id": TELEGRAM_CHAT_ID, "photo": photos[0]}
                if caption:
                    params["caption"] = caption
                telegram("sendPhoto", **params)
            else:
                media = [{"type": "photo", "media": url} for url in photos]
                if caption:
                    media[0]["caption"] = caption
                telegram("sendMediaGroup", chat_id=TELEGRAM_CHAT_ID, media=media)
            if caption:
                return
        except RuntimeError as exc:
            log.warning("Image non envoyée (%s), envoi du texte seul", exc)
    telegram("sendMessage", chat_id=TELEGRAM_CHAT_ID, text=message, link_preview_options={"is_disabled": True})


def alert(message):
    if not TELEGRAM_ALERT_CHAT_ID:
        return
    try:
        telegram("sendMessage", chat_id=TELEGRAM_ALERT_CHAT_ID, text=f"⚠️ Relais X → Telegram : {message}")
    except Exception as exc:  # une alerte ratée ne doit pas arrêter le relais
        log.warning("Alerte non envoyée : %s", exc)


def require_telegram(chat_id=True):
    missing = [name for name, value in (("TELEGRAM_BOT_TOKEN", TELEGRAM_BOT_TOKEN),
                                        ("TELEGRAM_CHAT_ID", TELEGRAM_CHAT_ID if chat_id else "ok"))
               if not value]
    if missing:
        sys.exit(f"❌ À renseigner dans le fichier .env : {', '.join(missing)}")


# ---------------------------------------------------------------------------
# Mémoire des posts déjà envoyés
# ---------------------------------------------------------------------------

def load_seen():
    try:
        return set(json.loads(SEEN_FILE.read_text()))
    except (FileNotFoundError, ValueError):
        return set()


def save_seen(seen):
    SEEN_FILE.write_text(json.dumps(sorted(seen, key=int)[-1000:]))


# ---------------------------------------------------------------------------
# Commandes
# ---------------------------------------------------------------------------

def beat():
    try:
        HEARTBEAT_FILE.write_text(str(int(time.time())))
    except OSError as exc:
        log.warning("Heartbeat non écrit : %s", exc)


def healthcheck():
    """Code 0 si la boucle du relais a tourné récemment (le relais peut être en échec de lecture de X :
    ça se voit dans les logs et l'alerte Telegram, et redémarrer le conteneur n'y changerait rien)."""
    try:
        age = time.time() - int(HEARTBEAT_FILE.read_text())
    except (FileNotFoundError, ValueError):
        sys.exit("unhealthy : pas encore de heartbeat")
    if age > HEALTHCHECK_MAX_AGE:
        sys.exit(f"unhealthy : dernier tour de boucle il y a {age:.0f} s")
    print(f"healthy : dernier tour de boucle il y a {age:.0f} s")


def keep_mac_awake():
    # Empêche la mise en veille tant que ce processus vit ; caffeinate s'arrête tout seul avec lui.
    if sys.platform == "darwin":
        subprocess.Popen(["/usr/bin/caffeinate", "-is", "-w", str(os.getpid())])


def run():
    require_telegram()
    seen = load_seen()
    failures = 0
    checks = 0
    browser_failures = 0
    keep_mac_awake()
    log.info("Surveillance de %s toutes les ~%s s%s", PROFILE_URL, POLL_SECONDS,
             " (session X fournie par cookies)" if X_AUTH_TOKEN and X_CT0 else "")
    with sync_playwright() as p:
        context = open_browser(p, headless=True)
        since_launch = 0
        while True:
            beat()
            if since_launch >= BROWSER_RECYCLE_CHECKS:
                context = recycle_browser(p, context)
                since_launch = 0
            since_launch += 1
            try:
                posts = read_posts(context)
                if failures:
                    log.info("Lecture de X rétablie")
                failures = browser_failures = 0
                checks += 1
                if checks % HEARTBEAT_EVERY == 1:
                    log.info("Lecture de X OK : %s posts lus (%s vérifications depuis le lancement)",
                             len(posts), checks)
                for post in posts:
                    if post["id"] in seen or not is_boost(post["text"]):
                        continue
                    if age_minutes(post) > MAX_AGE_MINUTES:
                        continue  # trop ancien (ex. post épinglé) : on ne le renvoie pas
                    send_post(post)
                    seen.add(post["id"])
                    save_seen(seen)
                    log.info("✅ Boost envoyé : %s", post["text"].splitlines()[0][:80])
            except PlaywrightError as exc:
                failures += 1
                browser_failures += 1
                log.error("Erreur navigateur (%s d'affilée) : %s", failures, str(exc).splitlines()[0])
                if browser_failures >= MAX_BROWSER_FAILURES:
                    sys.exit("❌ Navigateur en échec, arrêt pour redémarrer avec un navigateur neuf")
            except Exception as exc:
                failures += 1
                log.error("Erreur (%s d'affilée) : %s", failures, exc)
            if failures == ALERT_AFTER_FAILURES:
                alert(f"{failures} erreurs d'affilée, les boosts ne sont plus relayés. Regarde bot.log.")

            # En cas d'erreurs répétées (ex. limite de X), on espace les tentatives.
            delay = POLL_SECONDS * min(2 ** max(failures - 1, 0), MAX_BACKOFF_FACTOR)
            time.sleep(delay + random.uniform(0, 15))


def check():
    with sync_playwright() as p:
        context = open_browser(p, headless=True)
        posts = read_posts(context)
        context.close()
    print(f"\n{len(posts)} posts lus sur {PROFILE_URL} :\n")
    for post in reversed(posts):
        flag = "✅ BOOST" if is_boost(post["text"]) else "   —   "
        first_line = post["text"].splitlines()[0][:90] if post["text"] else "(sans texte)"
        photos = f"  [{len(post['photos'])} image(s)]" if post["photos"] else ""
        print(f"{flag}  {post['created'].astimezone():%d/%m %H:%M}  {first_line}{photos}")
    boosts = [post for post in posts if is_boost(post["text"])]
    if boosts:
        print("\nMessage Telegram qui serait envoyé pour le dernier boost :\n")
        print(build_message(boosts[-1]))


def show_chat_ids():
    require_telegram(chat_id=False)
    chats = {}
    for update in telegram("getUpdates"):
        for key in ("my_chat_member", "channel_post", "edited_channel_post", "message"):
            chat = update.get(key, {}).get("chat")
            if chat:
                chats[chat["id"]] = chat
    if not chats:
        print("Aucun canal trouvé. Ajoute le bot comme administrateur du canal, publie un message "
              "dans le canal, puis relance cette commande.")
        return
    print("Canaux / discussions vus par le bot :\n")
    for chat in chats.values():
        name = chat.get("title") or chat.get("username") or chat.get("first_name", "")
        print(f"  TELEGRAM_CHAT_ID={chat['id']}    ({chat.get('type')} : {name})")


def send_test():
    require_telegram()
    telegram("sendMessage", chat_id=TELEGRAM_CHAT_ID,
             text="✅ Test : le relais des boosts X → Telegram est bien connecté à ce canal.")
    print("✅ Message de test envoyé dans le canal.")


def login():
    if sys.platform.startswith("linux") and not os.getenv("DISPLAY"):
        sys.exit("❌ Pas d'écran sur ce serveur : renseigne plutôt X_AUTH_TOKEN et X_CT0 (voir README).")
    with sync_playwright() as p:
        context = open_browser(p, headless=False)
        page = context.pages[0] if context.pages else context.new_page()
        page.goto("https://x.com/login")
        input("Connecte-toi avec ton compte X secondaire dans la fenêtre Chrome, puis appuie sur Entrée ici… ")
        logged_in = any(c["name"] == "auth_token" for c in context.cookies("https://x.com"))
        context.close()
    if logged_in:
        print("✅ Session X enregistrée, le relais l'utilisera automatiquement.")
    else:
        print("❌ Aucune session X détectée, réessaie.")


def main():
    parser = argparse.ArgumentParser(description="Relais des boosts X → Telegram")
    parser.add_argument("command", nargs="?", default="run", choices=["run", "check", "chat-id", "test", "login", "healthcheck"])
    command = parser.parse_args().command
    if command == "healthcheck":  # appelé toutes les minutes par Docker : pas de log
        return healthcheck()
    setup_logging()
    # À l'extinction du Mac (SIGTERM), on sort proprement pour fermer Chrome avec nous.
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        {"run": run, "check": check, "chat-id": show_chat_ids, "test": send_test, "login": login}[command]()
    except KeyboardInterrupt:
        print("\nArrêt demandé.")


if __name__ == "__main__":
    main()
