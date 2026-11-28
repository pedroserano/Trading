import re

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import MAX_LOGIN_FAILURES, create_app
from app.schwab_service import (
    AccountSummary,
    ConnectionStatus,
    SchwabError,
    SchwabService,
    summarize_account,
)
from app.store import MemoryStore
from app.token_store import TokenStore, TokenStoreError

PASSWORD = "correct horse battery"
SECRET = "s" * 40


class FakeSchwab:
    def __init__(self, connected=False):
        self.connected = connected
        self.completed_with = None
        self.fail_with = None

    def load(self):
        pass

    async def close(self):
        pass

    def status(self):
        return ConnectionStatus(connected=self.connected, token_age_s=86400.0, created_at=1)

    def authorization_url(self, host=None):
        self.auth_host = host
        return "https://api.schwabapi.com/v1/oauth/authorize?client_id=x"

    async def complete_authorization(self, url):
        if self.fail_with:
            raise SchwabError(self.fail_with)
        self.completed_with = url
        self.connected = True

    async def disconnect(self):
        self.connected = False

    async def accounts(self):
        return [AccountSummary("6789", "MARGIN", 51234.5, 1000.0, 20000.0, 10000.0, 3)]


@pytest.fixture
def settings(tmp_path):
    return Settings(
        _env_file=None,
        app_password=PASSWORD,
        secret_key=SECRET,
        schwab_app_key="key",
        schwab_app_secret="secret",
        data_dir=tmp_path,
        db_host="127.0.0.1",
        db_port=1,
        cookie_secure=False,
    )


class FakeSource:
    async def account_numbers(self):
        return [
            {"accountNumber": "11116789", "hashValue": "H1"},
            {"accountNumber": "22224321", "hashValue": "H2"},
        ]

    async def account_names(self):
        return {"11116789": "Joint"}


class FakeNotifier:
    def __init__(self, enabled=True):
        self.enabled = enabled
        self.sent = []

    async def send(self, title, message, url="", priority=0):
        self.sent.append((title, message))


def make_client(settings, schwab, store=None, notifier=None, static_dir=None):
    app = create_app(
        settings,
        schwab,
        store=store or MemoryStore(),
        source=FakeSource(),
        notifier=notifier or FakeNotifier(enabled=False),
        start_background=False,
        static_dir=static_dir or settings.data_dir / "no-frontend-build",
    )
    return TestClient(app, follow_redirects=False)


def login(client):
    r = client.post("/login", data={"password": PASSWORD})
    assert r.status_code == 303


def test_scanner_gets_earnings_and_history(settings):
    """The scanner reads earnings dates (and the quiet window after a report) and price
    history from the app's own services: without them every stock is skipped."""
    with make_client(settings, FakeSchwab()) as c:
        sc = c.app.state.scanner
        assert sc.earnings is not None and hasattr(sc.earnings, "quiet_until")
        assert sc.history is not None and hasattr(sc.history, "ensure")


def test_healthz_is_open(settings):
    with make_client(settings, FakeSchwab()) as c:
        assert c.get("/healthz").json() == {"ok": True}


@pytest.mark.parametrize("path", ["/", "/connect", "/schwab/authorize", "/schwab/callback"])
def test_pages_require_login(settings, path):
    with make_client(settings, FakeSchwab()) as c:
        r = c.get(path)
        assert r.status_code == 303 and r.headers["location"] == "/login"


@pytest.mark.parametrize("path", ["/api/status", "/api/accounts", "/api/snapshot", "/api/events"])
def test_api_requires_login(settings, path):
    with make_client(settings, FakeSchwab(connected=True)) as c:
        assert c.get(path).status_code == 401


def test_posts_require_login(settings):
    schwab = FakeSchwab(connected=True)
    with make_client(settings, schwab) as c:
        assert c.post("/schwab/disconnect").status_code == 303
        assert c.post("/notify/test").status_code == 303
        assert c.post("/schwab/complete", data={"received_url": "x"}).status_code == 303
        assert schwab.connected and schwab.completed_with is None


def test_wrong_password_and_lockout(settings):
    with make_client(settings, FakeSchwab()) as c:
        for _ in range(MAX_LOGIN_FAILURES):
            assert c.post("/login", data={"password": "nope"}).status_code == 401
        # Locked now: even the right password is refused.
        r = c.post("/login", data={"password": PASSWORD})
        assert r.status_code == 401 and "Too many attempts" in r.text


def test_root_falls_back_to_connect_page_without_frontend_build(settings):
    with make_client(settings, FakeSchwab(connected=True)) as c:
        login(c)
        r = c.get("/")
        assert r.status_code == 303 and r.headers["location"] == "/connect"


def test_root_serves_frontend_build(settings, tmp_path):
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<div id=root></div>")
    (static / "assets" / "app.js").write_text("console.log(1)")
    with make_client(settings, FakeSchwab(connected=True), static_dir=static) as c:
        r = c.get("/assets/app.js")
        assert r.status_code == 200  # public, no secrets in the bundle
        assert "immutable" not in r.headers.get("cache-control", "")  # no hash in its name
        assert c.get("/").status_code == 303  # the page itself needs the app login
        login(c)
        assert "id=root" in c.get("/").text


def test_connect_page_lists_every_ticked_account_by_its_schwab_name(settings):
    store = MemoryStore()
    with make_client(settings, FakeSchwab(connected=True), store=store) as c:
        login(c)
        r = c.get("/connect")
        assert r.status_code == 200
        assert "<b>Joint</b>" in r.text and "<b>Account …4321</b>" in r.text
        assert "11116789" not in r.text  # full numbers never on the page
        assert "Notifications off" in r.text
        keys = [a["key"] for a in store.settings["schwab_accounts"]]
        assert keys == ["live", "live-4321"]


def test_connect_flow(settings):
    schwab = FakeSchwab()
    with make_client(settings, schwab) as c:
        login(c)
        assert "Schwab not connected" in c.get("/connect").text
        r = c.get("/schwab/authorize")
        assert r.headers["location"].startswith("https://api.schwabapi.com/")
        url = "https://127.0.0.1:8182/?code=abc&session=def"
        assert c.post("/schwab/complete", data={"received_url": url}).status_code == 303
        assert schwab.completed_with == url
        page = c.get("/connect").text
        assert "Schwab connected" in page and "Schwab sign-in renewed" in page


def test_one_tap_callback(settings):
    settings.schwab_callback_url = "https://192.168.4.102/schwab/callback"
    schwab = FakeSchwab()
    with make_client(settings, schwab) as c:
        login(c)
        assert "Sign in with Schwab" in c.get("/connect").text
        r = c.get("/schwab/callback?code=abc&state=xyz")
        assert r.status_code == 303 and r.headers["location"] == "/connect#connection"
        assert schwab.completed_with.endswith("/schwab/callback?code=abc&state=xyz")


def test_connect_page_follows_the_address_it_is_opened_at(settings):
    settings.schwab_callback_url = (
        "https://127.0.0.1:8182,https://192.168.7.80:8443/schwab/callback"
    )
    schwab = FakeSchwab()
    with make_client(settings, schwab) as c:
        login(c)
        home = c.get("/connect", headers={"host": "192.168.7.80:8443"}).text
        assert "Sign in with Schwab" in home and "not this" not in home
        away = c.get("/connect", headers={"host": "nas.tail1.ts.net"}).text
        assert "https://nas.tail1.ts.net/schwab/callback" in away and "not this" in away
        c.get("/schwab/authorize", headers={"host": "nas.tail1.ts.net"})
        assert schwab.auth_host == "nas.tail1.ts.net"


def test_connect_failure_is_shown_once(settings):
    schwab = FakeSchwab()
    schwab.fail_with = "Schwab rejected the sign-in"
    with make_client(settings, schwab) as c:
        login(c)
        c.post("/schwab/complete", data={"received_url": "x"})
        assert "Schwab rejected the sign-in" in c.get("/connect").text
        assert "Schwab rejected the sign-in" not in c.get("/connect").text


def test_test_notification(settings):
    notifier = FakeNotifier()
    with make_client(settings, FakeSchwab(connected=True), notifier=notifier) as c:
        login(c)
        assert "Notifications on" in c.get("/connect").text
        c.post("/notify/test")
        assert notifier.sent and "Test notification sent" in c.get("/connect").text


def test_api_accounts_status_and_snapshot(settings):
    with make_client(settings, FakeSchwab(connected=True)) as c:
        login(c)
        assert c.get("/api/accounts").json()[0]["last4"] == "6789"
        status = c.get("/api/status").json()
        assert status["schwab"] == {"connected": True, "expires_in_days": 6.0, "detail": None}
        assert status["database"]["ok"] is True
        assert c.get("/api/snapshot").json() == {"pending": True}


def test_schwab_keys_are_required():
    with pytest.raises(ValueError, match="SCHWAB_APP_KEY"):
        Settings(_env_file=None, app_password=PASSWORD, secret_key=SECRET)
    # A DEMO_MODE left in an old .env is ignored.
    s = Settings(
        _env_file=None,
        app_password=PASSWORD,
        secret_key=SECRET,
        schwab_app_key="k",
        schwab_app_secret="s",
        demo_mode=True,
    )
    assert not hasattr(s, "demo_mode")


def test_token_store_roundtrip_and_encryption(tmp_path):
    path = tmp_path / "t.enc"
    store = TokenStore(path, SECRET)
    token = {"creation_timestamp": 1, "token": {"refresh_token": "very-secret-value"}}
    store.write(token)
    assert store.read() == token
    assert b"very-secret-value" not in path.read_bytes()
    assert path.stat().st_mode & 0o777 == 0o600
    with pytest.raises(TokenStoreError, match="SECRET_KEY"):
        TokenStore(path, "x" * 40).read()
    store.delete()
    assert not store.exists()


def test_summarize_account_masks_number():
    raw = {
        "securitiesAccount": {
            "accountNumber": "123456789",
            "type": "MARGIN",
            "currentBalances": {"liquidationValue": 10.5, "buyingPower": 20.0},
            "positions": [{}, {}],
        }
    }
    s = summarize_account(raw)
    assert (s.last4, s.type, s.net_liq, s.buying_power, s.positions) == (
        "6789",
        "MARGIN",
        10.5,
        20.0,
        2,
    )
    assert s.cash is None


def test_service_without_token_is_disconnected(tmp_path):
    svc = SchwabService("k", "s", "https://127.0.0.1:8182", TokenStore(tmp_path / "t", SECRET))
    svc.load()
    assert svc.status().connected is False


@pytest.mark.anyio
async def test_service_rejects_wrong_callback_address(tmp_path):
    svc = SchwabService("k", "s", "https://127.0.0.1:8182", TokenStore(tmp_path / "t", SECRET))
    with pytest.raises(SchwabError, match="No sign-in in progress"):
        await svc.complete_authorization("https://127.0.0.1:8182/?code=a")
    url = svc.authorization_url()
    assert "client_id=k" in url and "redirect_uri=https%3A%2F%2F127.0.0.1%3A8182" in url
    with pytest.raises(SchwabError, match="does not start with the callback URL"):
        await svc.complete_authorization("https://evil.example/?code=a")


@pytest.mark.anyio
async def test_sign_in_returns_to_the_address_it_was_started_at(tmp_path):
    from app.schwab_service import pick_callback

    three = (
        "https://127.0.0.1:8182, https://192.168.7.80:8443/schwab/callback,"
        "https://nas.tail1.ts.net/schwab/callback"
    )
    svc = SchwabService("k", "s", three, TokenStore(tmp_path / "t", SECRET))
    url = svc.authorization_url(host="nas.tail1.ts.net")
    assert "redirect_uri=https%3A%2F%2Fnas.tail1.ts.net%2Fschwab%2Fcallback" in url
    with pytest.raises(SchwabError, match="nas.tail1.ts.net/schwab/callback"):
        await svc.complete_authorization("https://192.168.7.80:8443/schwab/callback?code=a")
    url = svc.authorization_url(host="192.168.7.80:8443")
    assert "redirect_uri=https%3A%2F%2F192.168.7.80%3A8443%2Fschwab%2Fcallback" in url
    # An address not registered: the first that returns to the app; none given: the first.
    cbs = [x.strip() for x in three.split(",")]
    assert pick_callback(cbs, "other.example") == cbs[1]
    assert "redirect_uri=https%3A%2F%2F127.0.0.1%3A8182" in svc.authorization_url()


@pytest.mark.anyio
async def test_sign_in_client_can_renew_the_token(tmp_path, monkeypatch):
    # schwab-py's sign-in client has no token address, so its renewals fail with
    # token_invalid. The service must swap in a client built from the stored token.
    import time

    from schwab import auth

    store = TokenStore(tmp_path / "t", SECRET)

    class Bare:
        async def close_async_session(self):
            self.closed = True

    bare = Bare()

    def fake_exchange(key, secret, ctx, url, write, asyncio):
        token = {"access_token": "a", "refresh_token": "r", "expires_at": time.time() + 1800}
        write({"creation_timestamp": int(time.time()), "token": token})
        return bare

    monkeypatch.setattr(auth, "client_from_received_url", fake_exchange)
    svc = SchwabService("k", "s", "https://127.0.0.1:8182", store)
    svc.authorization_url()
    await svc.complete_authorization("https://127.0.0.1:8182/?code=a")
    assert bare.closed
    assert svc._client.session.metadata["token_endpoint"].endswith("/oauth/token")
    assert svc.status().connected


class _Resp:
    def __init__(self, status, body=b"{}"):
        self.status_code = status
        self.content = body
        self.text = body.decode()
        self.headers = {}

    def json(self):
        return {"ok": True}


class _FakeSchwab:
    """A signed-in schwab-py client whose get_accounts answers from a script."""

    def __init__(self, script):
        self.script = list(script)
        self.session = type("S", (), {"token": {"expires_at": 10**12}})()
        self.renewals = 0

    def token_age(self):
        return 3600

    async def get_accounts(self):
        if self.session.token["expires_at"] == 0:
            self.renewals += 1
            self.session.token["expires_at"] = 10**12
        step = self.script.pop(0)
        if isinstance(step, Exception):
            raise step
        return _Resp(step)


def _signed_in(tmp_path, script):
    svc = SchwabService("k", "s", "https://127.0.0.1:8182", TokenStore(tmp_path / "t", SECRET))
    svc._client = _FakeSchwab(script)
    return svc


@pytest.mark.anyio
async def test_a_stray_401_renews_and_retries(tmp_path):
    svc = _signed_in(tmp_path, [401, 200])
    assert await svc.call("get_accounts") == {"ok": True}
    assert svc._client.renewals == 1
    assert svc.status().connected


@pytest.mark.anyio
async def test_repeated_401s_disconnect_only_after_three_and_then_recover(tmp_path):
    from app.schwab_service import SchwabAuthError

    svc = _signed_in(tmp_path, [401, 401, 401, 401, 401, 401, 200])
    for _ in range(2):
        with pytest.raises(SchwabError) as e:
            await svc.call("get_accounts")
        assert not isinstance(e.value, SchwabAuthError)
        assert svc.status().connected
    with pytest.raises(SchwabAuthError):
        await svc.call("get_accounts")
    assert not svc.status().connected
    # Still tried: the next good answer reconnects by itself.
    assert await svc.call("get_accounts") == {"ok": True}
    assert svc.status().connected and svc._soft_401s == 0


@pytest.mark.anyio
async def test_a_good_answer_resets_the_401_count(tmp_path):
    svc = _signed_in(tmp_path, [401, 401, 200, 401, 401, 401, 401])
    with pytest.raises(SchwabError):
        await svc.call("get_accounts")
    await svc.call("get_accounts")
    assert svc._soft_401s == 0
    for _ in range(2):
        with pytest.raises(SchwabError):
            await svc.call("get_accounts")
    assert svc.status().connected


@pytest.mark.anyio
async def test_refresh_refusals_are_sorted(tmp_path):
    from authlib.integrations.httpx_client import OAuthError

    from app.schwab_service import SchwabAuthError, SchwabNotConnected

    svc = _signed_in(tmp_path, [OAuthError(error="server_error")])
    with pytest.raises(SchwabError) as e:
        await svc.call("get_accounts")
    assert not isinstance(e.value, SchwabAuthError)
    assert svc.status().connected

    svc = _signed_in(tmp_path, [OAuthError(error="invalid_grant"), 200])
    with pytest.raises(SchwabAuthError, match="invalid_grant"):
        await svc.call("get_accounts")
    assert not svc.status().connected
    with pytest.raises(SchwabNotConnected):
        await svc.call("get_accounts")


@pytest.fixture
def anyio_backend():
    return "asyncio"


def test_db_password_accepts_postgres_variable_name(monkeypatch):
    monkeypatch.setenv("POSTGRES_PASSWORD", "from-postgres-name")
    s = Settings(
        _env_file=None,
        app_password=PASSWORD,
        secret_key=SECRET,
        schwab_app_key="k",
        schwab_app_secret="s",
    )
    assert s.db_password == "from-postgres-name"


def test_settings_live_inside_the_app_when_it_is_built(settings, tmp_path):
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<div id=root></div>")
    with make_client(settings, FakeSchwab(connected=True), static_dir=static) as c:
        login(c)
        r = c.get("/connect")
        assert r.status_code == 303 and r.headers["location"] == "/#/settings"
        frag = c.get("/connect?fragment=1")
        assert frag.status_code == 200 and "<html" not in frag.text and "Earnings" in frag.text
        r = c.post("/rules", data={"manage_dte": "999"})
        assert r.headers["location"] == "/#/settings/rules"
        assert "must be between" in c.get("/connect?fragment=1").text


def test_automanage_settings_and_api(settings):
    store = MemoryStore()
    with make_client(settings, FakeSchwab(connected=True), store=store) as c:
        login(c)
        r = c.post("/automation/settings", data={"level_loss": "auto", "daily_cap": "4"})
        assert r.status_code == 303
        saved = store.settings["automation_settings"]
        assert saved["levels"]["loss"] == "auto" and saved["daily_cap"] == 4
        c.post("/automation/settings", data={"daily_cap": "0"})
        assert "must be between" in c.get("/connect").text
        assert store.settings["automation_settings"]["daily_cap"] == 4
        view = c.post("/api/automation/trade", json={"trade_id": 7, "enabled": True}).json()
        assert view["trades"]["7"]["enabled"] is True
        assert c.post("/api/automation/pause", json={"paused": True}).json()["paused"] is True


def test_buying_power_limits_are_settings_with_warnings(settings):
    store = MemoryStore()
    with make_client(settings, FakeSchwab(connected=True), store=store) as c:
        login(c)
        page = c.get("/connect").text
        assert "Buying power in one underlying" in page and "Hard limit" in page
        c.post("/rules", data={"max_underlying_bp": "20", "max_index_bp": "60"})
        saved = store.settings["rules"]
        assert saved["max_underlying_bp"] == 0.20 and saved["max_index_bp"] == 0.60
        assert saved["block_over_ceiling"] is False  # unticked on that form
        c.post("/rules", data={"block_over_ceiling": "on"})
        assert store.settings["rules"]["block_over_ceiling"] is True


def test_portfolio_margin_halves_the_sizing_defaults(settings):
    from app.analytics import bp_ceiling

    store = MemoryStore()
    with make_client(settings, FakeSchwab(connected=True), store=store) as c:
        login(c)
        assert "Portfolio margin" in c.get("/connect").text
        c.post("/rules", data={"margin_type": "pm", "max_underlying_bp": "15"})
        r = store.settings["rules"]
        assert r["margin_type"] == "pm"
        assert r["max_underlying_bp"] == 0.075 and r["max_index_bp"] == 0.25
        assert store.settings["scanner_settings"]["max_bp_share"] == 0.025
        assert store.settings["live_trading"]["max_bp_share"] == pytest.approx(0.025)
        assert "Portfolio margin" in c.get("/connect").text
        # Adjusting a limit afterwards keeps the margin type and the new value.
        c.post("/rules", data={"margin_type": "pm", "max_underlying_bp": "10"})
        assert store.settings["rules"]["max_underlying_bp"] == 0.10
        # Back to Reg T: its defaults return.
        c.post("/rules", data={"margin_type": "reg_t"})
        assert store.settings["rules"]["max_underlying_bp"] == 0.15
        assert store.settings["scanner_settings"]["max_bp_share"] == 0.05
        bad = c.post("/rules", data={"margin_type": "cash"})
        assert bad.status_code == 303
    assert bp_ceiling(18) == 0.30 and bp_ceiling(18, 0.5) == 0.15


def test_settings_page_shows_portfolio_margin_values_everywhere(settings):
    with make_client(settings, FakeSchwab(connected=True), store=MemoryStore()) as c:
        login(c)
        c.post("/rules", data={"margin_type": "pm"})
        page = c.get("/connect").text
        assert 'id="r-max_underlying_bp"' in page and 'value="7.5"' in page
        assert 'id="s-max_bp_share"' in page and 'value="2.5"' in page
        assert "saves at once" in page


def test_delta_bias_from_the_full_settings_form(settings):
    """The bias select saves the whole rules form at once, with the old band in it."""
    import re

    store = MemoryStore()
    with make_client(settings, FakeSchwab(connected=True), store=store) as c:
        login(c)
        page = c.get("/connect").text
        assert 'id="r-bias"' in page and "Portfolio targets" in page
        form = dict(
            re.findall(
                r'<input id="r-[^"]+" type="number" name="([^"]+)"[^>]*?value="([^"]*)"', page, re.S
            )
        )
        assert form["delta_min"] == "-5" and form["delta_max"] == "5"
        for bias, band in (
            ("bullish", (0.0, 0.15)),
            ("bearish", (-0.15, 0.0)),
            ("neutral", (-0.05, 0.05)),
        ):
            c.post("/rules", data={**form, "margin_type": "reg_t", "delta_bias": bias})
            r = store.settings["rules"]
            assert r["delta_bias"] == bias and (r["delta_min"], r["delta_max"]) == band
        page = c.get("/connect").text
        assert 'id="r-delta_min"' in page and "0.1% to 0.3% of net liq" in page


def test_the_env_alone_decides_schwab_orders_and_each_account_has_its_own_levels(settings):
    store = MemoryStore()
    on = settings.model_copy(update={"live_trading": True, "live_auto": True})
    with make_client(on, FakeSchwab(connected=True), store=store) as c:
        login(c)
        # LIVE_TRADING and LIVE_AUTO in .env: nothing else to switch on.
        assert c.get("/api/automation?account=live").json()["max_level"] == "auto"
        page = c.get("/connect").text
        assert 'id="l-mode"' not in page and "automatic ones too (LIVE_AUTO=true)" in page
        assert 'id="a-live-profit"' in page and "What runs by itself now" in page
        live_select = re.search(r'<select id="a-live-profit".*?</select>', page, re.S).group(0)
        assert 'value="auto"' in live_select
        # Each account's own levels: Schwab at Auto leaves the simulated level alone.
        c.post(
            "/automation/settings",
            data={"_form": "automation", "level_profit": "off", "live_level_profit": "auto"},
        )
        assert c.get("/api/automation?account=live").json()["settings"]["levels"]["profit"] == (
            "auto"
        )
        assert c.get("/api/automation?account=sim").json()["settings"]["levels"]["profit"] == (
            "off"
        )
    store = MemoryStore()
    allowed = settings.model_copy(update={"live_trading": True})
    with make_client(allowed, FakeSchwab(connected=True), store=store) as c:
        login(c)
        assert c.get("/api/automation?account=live").json()["max_level"] == "propose"
        page = c.get("/connect").text
        assert "automatic ones not: add LIVE_AUTO=true" in page
        live_select = re.search(r'<select id="a-live-profit".*?</select>', page, re.S).group(0)
        assert 'value="auto"' not in live_select  # not offered, so never lowered quietly
        c.post("/automation/settings", data={"_form": "automation", "live_level_dte": "auto"})
        assert "LIVE_AUTO" in str(c.get("/connect").text)
        assert c.get("/api/automation?account=live").json()["settings"]["levels"]["dte"] == (
            "propose"
        )


def test_settings_tabs_show_every_setting_with_its_default(settings):
    """Each setting is on the page once, in a tab, with a default for the change markers."""
    import re

    from app import scanner as scan_mod
    from app.automation import RULES, SETTING_FIELDS
    from app.preferences import BAND_FIELDS, RULE_FIELDS

    store = MemoryStore()
    with make_client(settings, FakeSchwab(connected=True), store=store) as c:
        login(c)
        page = c.get("/connect").text
        tabs = re.findall(r'class="tab-panel" data-tab="([a-z]+)"', page)
        assert tabs == ["rules", "portfolio", "automation", "scanner", "connection"]
        keys = (
            [("r", f[0]) for f in RULE_FIELDS + BAND_FIELDS]
            + [("a", f[0]) for f in SETTING_FIELDS]
            + [("s", f[0]) for f in scan_mod.FIELDS]
        )
        for prefix, key in keys:
            tag = re.search(rf'<(?:input|select) id="{prefix}-{key}"[^>]*>', page)
            assert tag and "data-default=" in tag.group(0), key
        for rule in RULES:
            assert f'id="a-{rule}"' in page
        # The Portfolio tab's form leaves the Rules tab's checkboxes alone.
        c.post("/rules", data={"block_over_ceiling": "on", "notify_flags": "on"})
        r = c.post("/rules", data={"_form": "targets", "delta_bias": "neutral", "theta_max": "0.4"})
        assert r.headers["location"].endswith("#targets")
        saved = store.settings["rules"]
        assert saved["notify_flags"] and saved["block_over_ceiling"] and saved["theta_max"] == 0.004


def test_home_screen_icon_at_the_standard_addresses_without_sign_in(settings, tmp_path):
    static = tmp_path / "static"
    (static / "assets" / "icons").mkdir(parents=True)
    (static / "index.html").write_text("<div id=root></div>")
    for name in ("apple-touch-icon.png", "icon-32.png"):
        (static / "assets" / "icons" / name).write_bytes(b"\x89PNG fake")
    with make_client(settings, FakeSchwab(), static_dir=static) as c:
        for path in ("/apple-touch-icon.png", "/apple-touch-icon-precomposed.png", "/favicon.ico"):
            r = c.get(path)
            assert r.status_code == 200 and r.headers["content-type"] == "image/png", path
        assert c.get("/assets/icons/apple-touch-icon.png").status_code == 200
        login = c.get("/login").text
        assert "viewport-fit=cover" in login and 'apple-touch-icon" href=' in login


def test_settings_written_into_the_explanations_save_as_they_are(settings):
    """The scanner's and automanage's step lists are their forms: posting them unchanged
    keeps every setting, and a value changed in the text is saved."""
    import re

    from app import scanner as scan_mod
    from app.automation import DEFAULT_SETTINGS, SETTINGS_KEY

    store = MemoryStore()
    with make_client(settings, FakeSchwab(connected=True), store=store) as c:
        login(c)
        page = c.get("/connect").text

        def form_data(action):
            body = page[page.index(f'action="{action}"') :]
            body = body[: body.index("</form>")]
            data = {}
            for tag in re.findall(r"<input[^>]*>|<select[^>]*>.*?</select>", body, re.S):
                name = re.search(r'name="([^"]+)"', tag).group(1)
                if tag.startswith("<select"):
                    data[name] = re.search(r'<option value="([^"]*)" selected', tag).group(1)
                elif 'type="checkbox"' in tag:
                    if " checked" in tag:
                        data[name] = "on"
                else:
                    data[name] = re.search(r'value="([^"]*)"', tag).group(1)
            return data

        scan = form_data("/scanner/settings")
        assert scan["_form"] == "scanner" and scan["min_ivr"] == "30"
        c.post("/scanner/settings", data={**scan, "min_ivr": "35"})
        saved = scan_mod.merged(store.settings.get(scan_mod.SETTINGS_KEY))
        assert saved["min_ivr"] == 35
        for k, v in scan_mod.DEFAULTS.items():
            if k != "min_ivr":
                assert saved[k] == (pytest.approx(v, abs=1e-4) if isinstance(v, float) else v), k
        auto = form_data("/automation/settings")
        c.post("/automation/settings", data=auto)
        assert store.settings[SETTINGS_KEY] == DEFAULT_SETTINGS


def test_what_runs_by_itself_counts_rules_on_auto_and_links_to_them(settings):
    with make_client(settings, FakeSchwab(connected=True)) as c:
        login(c)
        page = c.get("/connect").text
        # The simulated account: one rule at Auto, the rest at Propose.
        assert (
            'rules running: 1 auto · 9 propose (see <a href="#/settings/auto-rules">'
            "automation</a>)" in page
        )
        # Schwab without LIVE_AUTO: everything runs at Propose, and the page says why.
        assert "rules running: All propose" in page


def test_the_header_auto_switch_on_schwab_follows_the_env_only(settings):
    with make_client(settings, FakeSchwab(connected=True)) as c:
        login(c)
        v = c.get("/api/automation?account=live").json()
        assert v["auto_possible"] is False and "LIVE_AUTO=true" in v["auto_why"]
        assert c.get("/api/automation?account=sim").json()["auto_possible"] is True
    on = settings.model_copy(update={"live_trading": True, "live_auto": True})
    with make_client(on, FakeSchwab(connected=True)) as c:
        login(c)
        v = c.get("/api/automation?account=live").json()  # whatever the levels are
        assert v["auto_possible"] is True and v["auto_why"] is None


def test_two_schwab_accounts_each_keep_their_own_positions_and_history(tmp_path):
    import asyncio

    from fake_source import DemoDataSource

    s = Settings(
        _env_file=None,
        app_password=PASSWORD,
        secret_key=SECRET,
        schwab_app_key="k",
        schwab_app_secret="s",
        data_dir=tmp_path,
    )
    store = MemoryStore()
    app = create_app(
        s,
        FakeSchwab(connected=True),
        store=store,
        source=DemoDataSource(),
        notifier=FakeNotifier(enabled=False),
        start_background=False,
        static_dir=tmp_path / "none",
    )
    with TestClient(app, follow_redirects=False):
        reg = app.state.registry
        assert {a["key"]: a["name"] for a in reg.in_use()} == {
            "live": "Joint",
            "live-5678": "Individual",
        }
        acc = app.state.accounts
        pf, cs = acc["portfolios"], acc["chains"]

        async def go():
            for k in ("live", "live-5678"):
                await pf[k].tick()
                await cs[k].sync()

        asyncio.run(go())
        joint = {u["symbol"] for u in pf["live"].snapshot["underlyings"]}
        indiv = {u["symbol"] for u in pf["live-5678"].snapshot["underlyings"]}
        assert {"SPY", "QQQ", "IWM", "AAPL"} <= joint and indiv == {"SPY"}
        assert store.transactions_raw and all(a == "live" for a, _ in store.transactions_raw)
        assert "transactions_synced_to:live-5678" in store.settings
        assert acc["brokers"]["live-5678"].config_key == "live_trading:live-5678"


def test_hashed_assets_are_kept_by_the_browser(settings, tmp_path):
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<div id=root></div>")
    (static / "assets" / "index-3S7LdCXx.js").write_text("console.log(1)")
    with make_client(settings, FakeSchwab(connected=True), static_dir=static) as c:
        r = c.get("/assets/index-3S7LdCXx.js")
        assert r.status_code == 200
        assert r.headers["cache-control"] == "public, max-age=31536000, immutable"
