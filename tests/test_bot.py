import os
import time
from datetime import datetime, timezone

import pytest

import bot


@pytest.mark.parametrize("text", [
    "🟢 BOOST U / Mbappé buteur",
    "⚫️ BOOST W / PSG gagne",
    "⚫ BOOST W / sans sélecteur de variante",
    "🔴 BOOST B / Over 2.5",
    "  boost u/ minuscules et espaces",
    "BOOST B / sans emoji",
])
def test_boost_detecte(text):
    assert bot.is_boost(text)


@pytest.mark.parametrize("text", [
    "",
    "Le BOOST U / du jour arrive",
    "🟢 BOOST X / mauvais bookmaker",
    "🟢 BOOST U sans barre",
    "RT 🔴 BOOST B / repris",
])
def test_pas_un_boost(text):
    assert not bot.is_boost(text)


def test_texte_tronque():
    assert bot.clean_text("Début du post\r\nVoir plus") == "Début du post…"
    assert bot.clean_text("  post complet  ") == "post complet"


def test_date_du_post_depuis_son_identifiant():
    assert bot.tweet_time(1 << 22) == datetime.fromtimestamp(1288834974.658, tz=timezone.utc)
    # Un identifiant réel de 2024 doit donner une date de 2024.
    assert bot.tweet_time("1800000000000000000").year == 2024


def test_photo_en_jpeg_grand_format():
    url = "https://pbs.twimg.com/media/ABC?format=webp&name=small"
    assert bot.full_size_photo(url) == "https://pbs.twimg.com/media/ABC?format=jpg&name=large"


def test_message_avec_lien(monkeypatch):
    post = {"text": "🟢 BOOST U / test", "url": "https://x.com/JournalDuBet/status/1"}
    monkeypatch.setattr(bot, "INCLUDE_LINK", True)
    assert bot.build_message(post) == "🟢 BOOST U / test\n\n🔗 https://x.com/JournalDuBet/status/1"
    monkeypatch.setattr(bot, "INCLUDE_LINK", False)
    assert bot.build_message(post) == "🟢 BOOST U / test"


def test_donnees_dans_data_dir():
    data_dir = os.environ["DATA_DIR"]
    for path in (bot.SEEN_FILE, bot.BROWSER_PROFILE_DIR, bot.HEARTBEAT_FILE, bot.DEBUG_SCREENSHOT):
        assert str(path).startswith(data_dir)


def test_memoire_des_posts_envoyes():
    bot.save_seen({str(i) for i in range(1500)})
    seen = bot.load_seen()
    assert len(seen) == 1000 and "1499" in seen and "0" not in seen


def test_healthcheck(monkeypatch):
    bot.HEARTBEAT_FILE.unlink(missing_ok=True)
    with pytest.raises(SystemExit):
        bot.healthcheck()  # pas encore démarré

    bot.beat()
    bot.healthcheck()  # boucle qui vient de tourner : pas d'exception

    bot.HEARTBEAT_FILE.write_text(str(int(time.time() - bot.HEALTHCHECK_MAX_AGE - 10)))
    with pytest.raises(SystemExit):
        bot.healthcheck()  # boucle bloquée


class FakeContext:
    def __init__(self):
        self.pages, self.cookies = [], []

    def add_cookies(self, cookies):
        self.cookies += cookies

    def close(self):
        pass

    def route(self, *_):
        pass


class FakePlaywright:
    def __init__(self):
        self.context = FakeContext()
        outer = self

        class Page:
            def evaluate(self, _):
                return "Mozilla/5.0 HeadlessChrome/140"

        class Browser:
            def new_page(self):
                return Page()

            def close(self):
                pass

        class Chromium:
            def launch(self, **_):
                return Browser()

            def launch_persistent_context(self, _dir, **kwargs):
                outer.kwargs = kwargs
                return outer.context

        self.chromium = Chromium()


def test_session_x_par_cookies(monkeypatch):
    monkeypatch.setattr(bot, "X_AUTH_TOKEN", "tok")
    monkeypatch.setattr(bot, "X_CT0", "csrf")
    p = FakePlaywright()
    bot.open_browser(p, headless=True)
    assert "HeadlessChrome" not in p.kwargs["user_agent"]
    assert {(c["name"], c["value"], c["domain"]) for c in p.context.cookies} == {
        ("auth_token", "tok", ".x.com"), ("ct0", "csrf", ".x.com")}


def test_sans_cookies_aucune_session_injectee(monkeypatch):
    monkeypatch.setattr(bot, "X_AUTH_TOKEN", "")
    p = FakePlaywright()
    bot.open_browser(p, headless=True)
    assert p.context.cookies == []


def test_options_memoire_du_navigateur():
    p = FakePlaywright()
    bot.open_browser(p, headless=True)
    args = p.kwargs["args"]
    assert "--disable-dev-shm-usage" in args and "--renderer-process-limit=2" in args


def test_sonde_fermee_meme_en_cas_d_erreur():
    closed = []

    class Page:
        def evaluate(self, _):
            raise bot.PlaywrightError("crash")

    class Browser:
        def new_page(self):
            return Page()

        def close(self):
            closed.append(True)

    p = FakePlaywright()
    p.chromium.launch = lambda **_: Browser()
    try:
        bot.open_browser(p, headless=True)
    except bot.PlaywrightError:
        pass
    assert closed == [True]


def test_navigateur_recycle():
    old, new = FakeContext(), FakeContext()
    closed = []
    old.close = lambda: closed.append("old")
    p = FakePlaywright()
    p.context = new
    assert bot.recycle_browser(p, old) is new and closed == ["old"]

    def boom():
        raise bot.PlaywrightError("déjà fermé")
    old.close = boom
    assert bot.recycle_browser(p, old) is new           # une erreur de fermeture ne bloque pas la relance


def test_boucle_relance_le_navigateur(monkeypatch):
    """Toutes les BROWSER_RECYCLE_CHECKS vérifications, la boucle relance un navigateur neuf."""
    monkeypatch.setattr(bot, "BROWSER_RECYCLE_CHECKS", 2)
    monkeypatch.setattr(bot, "require_telegram", lambda: None)
    monkeypatch.setattr(bot, "keep_mac_awake", lambda: None)
    monkeypatch.setattr(bot, "load_seen", lambda: set())
    monkeypatch.setattr(bot, "beat", lambda: None)
    monkeypatch.setattr(bot, "read_posts", lambda ctx: [])
    opened, sleeps = [], []
    monkeypatch.setattr(bot, "open_browser", lambda p, headless: opened.append(1) or FakeContext())

    class Stop(Exception):
        pass

    def fake_sleep(_):
        sleeps.append(1)
        if len(sleeps) >= 5:
            raise Stop

    monkeypatch.setattr(bot.time, "sleep", fake_sleep)

    class PW:
        def __enter__(self):
            return FakePlaywright()

        def __exit__(self, *a):
            return False

    monkeypatch.setattr(bot, "sync_playwright", lambda: PW())
    try:
        bot.run()
    except Stop:
        pass
    assert len(opened) == 3          # lancement + relance après la 2e et la 4e vérification
