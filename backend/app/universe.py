"""The Core Universe: the stocks the core lens considers, kept apart from the options Watchlist.

Built from the S&P 500, 400 and 600 index lists you tick (their members and GICS sectors, read
from Wikipedia's tables once a week; only the page is requested, nothing about you) plus any
symbols you add. Sectors the Buffett screen does not judge (financials, utilities, real estate
by default) are dropped here, before any SEC or Schwab request is made, and only counted.

The Watchlist pulls option chains every fifteen minutes, so a thousand names there would crowd
Schwab's request budget; the Core Universe needs no chains.
"""

import logging
import re
import time
from html import unescape

import httpx

log = logging.getLogger(__name__)

# An HTML tag, allowing a ">" inside a quoted attribute (some Wikipedia cells carry JSON there).
COMMENT = re.compile(r"<!--.*?-->", re.S)
TAG = re.compile(r"""<(?:[^>"']|"[^"]*"|'[^']*')*>""")

KEY = "core_universe_settings"
LEGACY_KEY = "buffett_universe"
CACHE_KEY = "core_universe_indexes"
REFRESH_S = 7 * 24 * 3600
WIKI = "https://en.wikipedia.org/wiki/List_of_S%26P_{n}_companies"
INDEXES = {
    "sp500": ("S&P 500", WIKI.format(n=500)),
    "sp400": ("S&P 400 (mid caps)", WIKI.format(n=400)),
    "sp600": ("S&P 600 (small caps)", WIKI.format(n=600)),
}
DEFAULT_DROPPED = ["Financials", "Utilities", "Real Estate"]
# Nasdaq's sector names, for a stock added by hand that is in no index, as GICS names.
NASDAQ_TO_GICS = {
    "Technology": "Information Technology",
    "Finance": "Financials",
    "Basic Materials": "Materials",
    "Telecommunications": "Communication Services",
}


def parse_index(html: str) -> list[dict]:
    """{symbol, name, sector} from an index page's constituents table (the one with Symbol and
    GICS Sector columns). Class shares are written the app's way (BRK/B)."""
    for table in re.findall(r"<table[^>]*wikitable[^>]*>(.*?)</table>", html, re.S):
        rows = re.findall(r"<tr[^>]*>(.*?)</tr>", table, re.S)
        if not rows:
            continue

        def cells(row: str) -> list[str]:
            return [
                " ".join(unescape(TAG.sub("", COMMENT.sub("", c))).split())
                for c in re.findall(
                    r"<t[hd](?:[^>\"']|\"[^\"]*\"|'[^']*')*>(.*?)</t[hd]>", row, re.S
                )
            ]

        head = cells(rows[0])
        if "Symbol" not in head or "GICS Sector" not in head:
            continue
        i, n, g = head.index("Symbol"), head.index("Security"), head.index("GICS Sector")
        out = []
        for r in rows[1:]:
            c = cells(r)
            if len(c) > max(i, n, g) and c[i]:
                out.append({"symbol": c[i].upper().replace(".", "/"), "name": c[n], "sector": c[g]})
        return out
    return []


def merge_members(per_index: dict[str, list[dict]], extra: list[str], sectors: dict) -> list[dict]:
    """Every member once, with the index it came from: indexes in order (500, 400, 600), then the
    symbols added by hand (their sector from Nasdaq's, as GICS names, or none)."""
    seen: dict[str, dict] = {}
    for key in INDEXES:
        for m in per_index.get(key, []):
            seen.setdefault(m["symbol"], {**m, "source": INDEXES[key][0]})
    for sym in extra:
        if sym not in seen:
            nas = sectors.get(sym)
            seen[sym] = {
                "symbol": sym,
                "name": None,
                "sector": NASDAQ_TO_GICS.get(nas, nas) if nas else None,
                "source": "added by you",
            }
    return list(seen.values())


class CoreUniverse:
    def __init__(
        self, store, earnings=None, client: httpx.AsyncClient | None = None, clock=time.time
    ):
        self.store = store
        self.earnings = earnings
        self.client = client
        self.clock = clock

    async def settings(self) -> dict:
        saved = await self.store.get_setting(KEY)
        if saved is None:  # before the universe existed, the one typed list you kept
            saved = {"extra": await self.store.get_setting(LEGACY_KEY) or []}
        return {
            "indexes": [k for k in saved.get("indexes", []) if k in INDEXES],
            "extra": list(saved.get("extra", [])),
            "dropped_sectors": saved.get("dropped_sectors", DEFAULT_DROPPED),
        }

    async def save(self, indexes: list[str], extra: list[str], dropped: list[str] | None = None):
        bad = [k for k in indexes if k not in INDEXES]
        if bad:
            raise ValueError(f"Unknown index: {bad[0]}")
        cur = await self.settings()
        await self.store.set_setting(
            KEY,
            {
                "indexes": indexes,
                "extra": extra,
                "dropped_sectors": cur["dropped_sectors"] if dropped is None else dropped,
            },
        )

    async def _fetch(self, url: str) -> str:
        headers = {"User-Agent": "TradingApp research client"}
        if self.client is not None:
            resp = await self.client.get(url, headers=headers)
        else:
            async with httpx.AsyncClient(timeout=60, follow_redirects=True) as c:
                resp = await c.get(url, headers=headers)
        if resp.status_code >= 300:
            raise RuntimeError(f"{url.rsplit('/', 1)[-1]}: HTTP {resp.status_code}")
        return resp.text

    async def lists(self, wanted: list[str], fetch: bool = True) -> dict[str, list[dict]]:
        """The members of the wanted indexes: the saved copy while under a week old, else read
        again; an index that cannot be read keeps its older copy. With fetch off, only what is
        saved (the page you look at must never wait on Wikipedia)."""
        cache = await self.store.get_setting(CACHE_KEY) or {}
        changed = False
        for key in wanted:
            have = cache.get(key) or {}
            if not fetch or (have.get("members") and self.clock() - have.get("at", 0) < REFRESH_S):
                continue
            try:
                members = parse_index(await self._fetch(INDEXES[key][1]))
            except Exception as e:
                log.warning("Core universe: %s failed: %s", key, e)
                if not have.get("members"):
                    raise RuntimeError(f"Could not read the {INDEXES[key][0]} list: {e}") from e
                continue
            if not members:
                if not have.get("members"):
                    raise RuntimeError(f"The {INDEXES[key][0]} page had no member table")
                continue
            cache[key] = {"at": self.clock(), "members": members}
            changed = True
        if changed:
            await self.store.set_setting(CACHE_KEY, cache)
        return {k: (cache.get(k) or {}).get("members", []) for k in wanted}

    async def members(self, fetch: bool = True) -> dict:
        """{"symbols": [member dicts], "dropped": {sector: count}, "total": n, "loaded": [index
        keys with a list]}: who will be read, and who was left out by sector before anything was
        fetched."""
        s = await self.settings()
        per_index = await self.lists(s["indexes"], fetch) if s["indexes"] else {}
        sectors = getattr(self.earnings, "sectors", None) or {}
        everyone = merge_members(per_index, s["extra"], sectors)
        dropped: dict[str, int] = {}
        kept = []
        for m in everyone:
            if m["sector"] in s["dropped_sectors"]:
                dropped[m["sector"]] = dropped.get(m["sector"], 0) + 1
            else:
                kept.append(m)
        return {
            "symbols": kept,
            "dropped": dropped,
            "total": len(everyone),
            "loaded": [k for k in s["indexes"] if per_index.get(k)],
        }
