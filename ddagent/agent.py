"""Orchestration for the token due-diligence agent.

Pipeline: resolve the input (ticker or Solana mint) -> gather live data
from CoinGecko, GeckoTerminal, Solana RPC and RugCheck -> compute a
transparent, explainable risk score -> assemble a report dict that the
renderers turn into a memo. Every section is best-effort: if a source
fails, the gap is recorded in the report instead of inventing a number.
"""

import math
from datetime import datetime, timezone

from . import coingecko as cg_mod
from . import geckoterminal as gt
from . import rugcheck as rc
from . import solana as sol_mod
from .http import HttpError

BASE58 = set("123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz")
BURN_ADDRESS = "11111111111111111111111111111111"


def is_mint(text):
    """True when the text looks like a Solana mint address (base58, 32-44)."""
    text = (text or "").strip()
    return 32 <= len(text) <= 44 and all(ch in BASE58 for ch in text)


def utcnow_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")


def _num(value, default=None):
    try:
        if value is None:
            return default
        return float(value)
    except (TypeError, ValueError):
        return default


def _slugify(name):
    return (
        (name or "")
        .strip()
        .lower()
        .replace("&", "and")
        .replace(" ", "-")
    )


def verdict_band(score):
    if score >= 85:
        return "Lower risk"
    if score >= 70:
        return "Moderate risk"
    if score >= 50:
        return "Elevated risk"
    return "High risk"


class DiligenceAgent:
    def __init__(self, coingecko=None, solana_rpc=None, progress=None):
        self.cg = coingecko or cg_mod.CoinGecko()
        self.rpc = solana_rpc or sol_mod.SolanaRpc()
        self.progress = progress or (lambda msg: None)

    # ------------------------------------------------------------------
    # Resolution
    # ------------------------------------------------------------------
    def resolve(self, query):
        """Turn a ticker or mint address into (coin_id, mint, name, symbol).

        Returns a dict with the resolution method, the chosen token and any
        other candidates that matched, so the memo can show ambiguity.
        """
        query = (query or "").strip()
        if is_mint(query):
            self.progress("Input looks like a mint address; resolving via GeckoTerminal…")
            info = gt.token("solana", query)
            attrs = info["data"]["attributes"]
            return {
                "method": "mint",
                "mint": query,
                "coin_id": attrs.get("coingecko_coin_id"),
                "name": attrs.get("name"),
                "symbol": attrs.get("symbol"),
                "candidates": [],
                "note": None,
            }
        self.progress("Searching CoinGecko for ticker %r…" % query)
        results = self.cg.search(query).get("coins", [])
        exact = [
            c
            for c in results
            if (c.get("symbol") or "").upper() == query.upper()
            or (c.get("name") or "").lower() == query.lower()
        ]
        pool = exact or results
        pool.sort(key=lambda c: (c.get("market_cap_rank") or 10**9))
        chosen = None
        checked = []
        for cand in pool[:3]:
            detail = self.cg.coin(cand["id"])
            platforms = detail.get("platforms") or {}
            checked.append(
                {
                    "id": cand["id"],
                    "name": cand.get("name"),
                    "symbol": cand.get("symbol"),
                    "market_cap_rank": cand.get("market_cap_rank"),
                    "has_solana": bool(platforms.get("solana")),
                }
            )
            if platforms.get("solana"):
                chosen = (cand, detail)
                break
        if chosen is None:
            if not pool:
                raise HttpError("CoinGecko found nothing for %r" % query)
            cand = pool[0]
            detail = self.cg.coin(cand["id"])
            chosen = (cand, detail)
            note = (
                "No Solana version found for this ticker; the memo uses the "
                "top-ranked match and Solana sections are marked unavailable."
            )
        else:
            note = None
        cand, detail = chosen
        return {
            "method": "ticker",
            "mint": (detail.get("platforms") or {}).get("solana"),
            "coin_id": cand["id"],
            "name": detail.get("name") or cand.get("name"),
            "symbol": (detail.get("symbol") or cand.get("symbol") or "").upper(),
            "candidates": checked,
            "detail": detail,
            "note": note,
        }

    # ------------------------------------------------------------------
    # Section gatherers (each best-effort)
    # ------------------------------------------------------------------
    def _gather_market(self, coin_id):
        detail = self.cg.coin(coin_id)
        md = detail.get("market_data") or {}
        price = md.get("current_price", {}) or {}
        market = {
            "price_usd": _num(price.get("usd")),
            "market_cap_usd": _num((md.get("market_cap") or {}).get("usd")),
            "fdv_usd": _num((md.get("fully_diluted_valuation") or {}).get("usd")),
            "volume_24h_usd": _num((md.get("total_volume") or {}).get("usd")),
            "change_1h_pct": _num(
                (md.get("price_change_percentage_1h_in_currency") or {}).get("usd")
            ),
            "change_24h_pct": _num(md.get("price_change_percentage_24h")),
            "change_7d_pct": _num(md.get("price_change_percentage_7d")),
            "change_30d_pct": _num(md.get("price_change_percentage_30d")),
            "ath_usd": _num((md.get("ath") or {}).get("usd")),
            "ath_change_pct": _num((md.get("ath_change_percentage") or {}).get("usd")),
            "ath_date": ((md.get("ath_date") or {}).get("usd") or "")[:10],
            "circulating_supply": _num(md.get("circulating_supply")),
            "total_supply": _num(md.get("total_supply")),
            "max_supply": _num(md.get("max_supply")),
            "market_cap_rank": md.get("market_cap_rank"),
            "categories": detail.get("categories") or [],
            "homepage": ((detail.get("links") or {}).get("homepage") or [""])[0],
            "last_updated": md.get("last_updated"),
        }
        return market

    def _gather_history(self, coin_id):
        chart = self.cg.market_chart(coin_id, days=30)
        prices = chart.get("prices") or []
        if len(prices) < 2:
            return None
        values = [p[1] for p in prices]
        high = max(values)
        low = min(values)
        last = values[-1]
        # Daily volatility: last price of each UTC day, std of log returns.
        by_day = {}
        for ms, price in prices:
            day = datetime.fromtimestamp(ms / 1000, tz=timezone.utc).date().isoformat()
            by_day[day] = price
        days = sorted(by_day)
        returns = []
        for i in range(1, len(days)):
            prev, cur = by_day[days[i - 1]], by_day[days[i]]
            if prev and cur and prev > 0 and cur > 0:
                returns.append(math.log(cur / prev))
        if len(returns) >= 2:
            mean = sum(returns) / len(returns)
            var = sum((r - mean) ** 2 for r in returns) / (len(returns) - 1)
            daily_vol = math.sqrt(var) * 100
        else:
            daily_vol = None
        return {
            "points": len(prices),
            "high_30d_usd": high,
            "low_30d_usd": low,
            "last_usd": last,
            "drawdown_from_high_pct": ((last - high) / high * 100) if high else None,
            "change_30d_pct": ((last - values[0]) / values[0] * 100) if values[0] else None,
            "daily_volatility_pct": daily_vol,
        }

    def _gather_liquidity(self, mint):
        info = gt.token("solana", mint)
        attrs = (info.get("data") or {}).get("attributes") or {}
        pools_payload = gt.token_pools("solana", mint)
        pools = []
        for item in pools_payload.get("data", []):
            p_attrs = item.get("attributes", {}) or {}
            pool_addr = (item.get("id") or "").replace("solana_", "")
            pools.append(
                {
                    "name": p_attrs.get("name"),
                    "dex": (p_attrs.get("dex_id") or ""),
                    "address": pool_addr,
                    "liquidity_usd": _num(p_attrs.get("reserve_in_usd")) or 0.0,
                    "volume_24h_usd": _num((p_attrs.get("volume_usd") or {}).get("h24")) or 0.0,
                    "price_usd": _num(p_attrs.get("base_token_price_usd")),
                    "url": "https://www.geckoterminal.com/solana/pools/%s" % pool_addr,
                }
            )
        pools.sort(key=lambda p: p["liquidity_usd"], reverse=True)
        # Totals come from the token endpoint (all pools), not the page sum.
        total_liq = _num(attrs.get("total_reserve_in_usd"))
        if total_liq is None:
            total_liq = sum(p["liquidity_usd"] for p in pools)
        total_vol = _num((attrs.get("volume_usd") or {}).get("h24"))
        if total_vol is None:
            total_vol = sum(p["volume_24h_usd"] for p in pools)
        return {
            "pools": pools[:5],
            "pools_counted": len(pools),
            "total_liquidity_usd": total_liq,
            "total_volume_24h_usd": total_vol,
            "volume_liquidity_ratio": (total_vol / total_liq) if total_liq else None,
        }

    def _gather_chain(self, mint):
        chain = {"supply": None, "supply_error": None, "largest": None,
                 "largest_error": None, "mint_info": None}
        try:
            result = self.rpc.get_token_supply(mint)
            chain["supply"] = (result or {}).get("value") or result
        except HttpError as exc:
            chain["supply_error"] = str(exc)
        try:
            result = self.rpc.get_token_largest_accounts(mint)
            chain["largest"] = (result or {}).get("value") or []
        except HttpError as exc:
            chain["largest_error"] = str(exc)
        try:
            chain["mint_info"] = self.rpc.get_mint_info(mint)
        except HttpError:
            chain["mint_info"] = None
        return chain

    def _gather_security(self, mint):
        report = rc.get_report(mint)
        top = report.get("topHolders") or []
        top10 = sum(_num(h.get("pct")) or 0.0 for h in top[:10])
        lockers = report.get("lockers") or {}
        locked = bool(lockers)
        risks = report.get("risks") or []
        return {
            "score_normalised": report.get("score_normalised"),
            "score_raw": report.get("score"),
            "rugged": report.get("rugged"),
            "mint_authority": report.get("mintAuthority"),
            "freeze_authority": report.get("freezeAuthority"),
            "risks": [
                {
                    "name": r.get("name"),
                    "level": r.get("level"),
                    "description": r.get("description"),
                    "score": r.get("score"),
                }
                for r in risks
            ],
            "top_holders": [
                {
                    "address": h.get("address"),
                    "owner": h.get("owner"),
                    "pct": _num(h.get("pct")),
                    "insider": h.get("insider"),
                }
                for h in top[:10]
            ],
            "top10_share_pct": top10 if top else None,
            "largest_holder_pct": _num(top[0].get("pct")) if top else None,
            "total_holders": report.get("totalHolders"),
            "total_market_liquidity_usd": _num(report.get("totalMarketLiquidity")),
            "lockers_count": len(lockers),
            "lockers": locked,
            "creator": report.get("creator"),
            "mutable_metadata": (report.get("tokenMeta") or {}).get("mutable"),
        }

    def _gather_comparables(self, coin_id, categories):
        if not categories:
            return {"category": None, "category_id": None, "rows": []}
        try:
            cat_list = self.cg.categories_list()
        except HttpError:
            cat_list = []
        name_to_id = {c.get("name"): c.get("category_id") for c in cat_list}
        # Pick the most specific category: prefer one mentioning both the
        # token's theme and Solana (e.g. "Solana Meme") over a broad bucket
        # like "Solana Ecosystem" (which is mostly stablecoins and SOL).
        def _specificity(name):
            lowered = name.lower()
            return (2 if "meme" in lowered else 0) + (1 if "solana" in lowered else 0)

        ranked = sorted(categories, key=_specificity, reverse=True)
        chosen_name = ranked[0]
        chosen_id = name_to_id.get(chosen_name) or _slugify(chosen_name)
        rows = self.cg.markets_by_category(chosen_id, per_page=6)
        out = []
        for row in rows:
            if row.get("id") == coin_id:
                continue
            out.append(
                {
                    "id": row.get("id"),
                    "name": row.get("name"),
                    "symbol": (row.get("symbol") or "").upper(),
                    "market_cap_usd": _num(row.get("market_cap")),
                    "change_24h_pct": _num(row.get("price_change_percentage_24h")),
                    "url": "https://www.coingecko.com/en/coins/%s" % row.get("id"),
                }
            )
            if len(out) >= 4:
                break
        return {"category": chosen_name, "category_id": chosen_id, "rows": out}

    # ------------------------------------------------------------------
    # Scoring — transparent, every deduction lists its reason + source.
    # ------------------------------------------------------------------
    def _score(self, market, liquidity, security, history):
        score = 100
        deductions = []

        def deduct(points, reason, source):
            nonlocal score
            score -= points
            deductions.append(
                {"points": -points, "reason": reason, "source": source}
            )

        mint_auth = security.get("mint_authority") if security else None
        freeze_auth = security.get("freeze_authority") if security else None
        if security is not None:
            if mint_auth:
                deduct(30, "Mint authority still active — supply can be increased",
                       "RugCheck")
            if freeze_auth:
                deduct(15, "Freeze authority still active — transfers can be frozen",
                       "RugCheck")
            danger = [r for r in security.get("risks", []) if r.get("level") == "danger"]
            for risk in danger[:2]:
                deduct(15, "RugCheck danger flag: %s" % risk.get("name"), "RugCheck")
            warns = [r for r in security.get("risks", []) if r.get("level") == "warn"]
            for risk in warns[:3]:
                deduct(3, "RugCheck warning: %s" % risk.get("name"), "RugCheck")
            top10 = security.get("top10_share_pct")
            if top10 is not None:
                if top10 > 50:
                    deduct(15, "Top 10 holders own %.1f%% of supply" % top10, "RugCheck")
                elif top10 > 35:
                    deduct(10, "Top 10 holders own %.1f%% of supply" % top10, "RugCheck")
                elif top10 > 25:
                    deduct(5, "Top 10 holders own %.1f%% of supply" % top10, "RugCheck")
            largest = security.get("largest_holder_pct")
            if largest is not None and largest > 15:
                deduct(5, "Largest single holder owns %.1f%%" % largest, "RugCheck")
            if not security.get("lockers") and liquidity:
                top_pool = (liquidity.get("pools") or [{}])[0]
                if top_pool.get("address") and top_pool.get("address") != BURN_ADDRESS:
                    deduct(8, "No LP locker found for the top pool — liquidity may be removable",
                           "RugCheck / GeckoTerminal")
        if liquidity is not None:
            liq = liquidity.get("total_liquidity_usd") or 0.0
            if liq < 50_000:
                deduct(20, "Total DEX liquidity only $%s" % _fmt_compact(liq), "GeckoTerminal")
            elif liq < 250_000:
                deduct(12, "Total DEX liquidity only $%s" % _fmt_compact(liq), "GeckoTerminal")
            elif liq < 1_000_000:
                deduct(6, "Total DEX liquidity $%s — thin for its size" % _fmt_compact(liq),
                       "GeckoTerminal")
            ratio = liquidity.get("volume_liquidity_ratio")
            if ratio is not None and ratio < 0.05:
                deduct(5, "24h DEX volume is only %.1f%% of liquidity — thin trading"
                       % (ratio * 100), "GeckoTerminal")
        if history is not None:
            chg30 = history.get("change_30d_pct")
            if chg30 is not None and chg30 < -50:
                deduct(5, "Price down %.0f%% over the last 30 days" % chg30, "CoinGecko")
        score = max(0, min(100, score))
        return {"value": score, "band": verdict_band(score), "deductions": deductions}

    # ------------------------------------------------------------------
    # Main entry point
    # ------------------------------------------------------------------
    def run(self, query):
        """Build the full diligence report for a ticker or mint address."""
        generated_at = utcnow_iso()
        gaps = []
        resolution = self.resolve(query)
        mint = resolution.get("mint")
        coin_id = resolution.get("coin_id")
        name = resolution.get("name")
        symbol = resolution.get("symbol")
        detail = resolution.get("detail")

        market = None
        history = None
        if coin_id:
            self.progress("Fetching CoinGecko market data…")
            try:
                market = self._gather_market(coin_id)
                name = market and name or name
            except HttpError as exc:
                gaps.append("CoinGecko market data unavailable: %s" % exc)
            if market:
                self.progress("Fetching 30-day price history…")
                try:
                    history = self._gather_history(coin_id)
                except HttpError as exc:
                    gaps.append("CoinGecko price history unavailable: %s" % exc)
                if detail is None:
                    try:
                        detail = self.cg.coin(coin_id)
                    except HttpError:
                        detail = None
        categories = (market or {}).get("categories") or []
        if detail and not categories:
            categories = detail.get("categories") or []

        liquidity = None
        if mint:
            self.progress("Fetching DEX pools from GeckoTerminal…")
            try:
                liquidity = self._gather_liquidity(mint)
            except HttpError as exc:
                gaps.append("GeckoTerminal pool data unavailable: %s" % exc)

        chain = None
        if mint:
            self.progress("Reading onchain data from Solana RPC…")
            chain = self._gather_chain(mint)
            if chain.get("supply_error"):
                gaps.append("Solana RPC getTokenSupply failed: %s" % chain["supply_error"])
            if chain.get("largest_error"):
                gaps.append(
                    "Solana RPC getTokenLargestAccounts rate-limited; "
                    "holder data below comes from RugCheck instead."
                )

        security = None
        if mint:
            self.progress("Fetching RugCheck security report…")
            try:
                security = self._gather_security(mint)
            except HttpError as exc:
                gaps.append("RugCheck report unavailable: %s" % exc)

        comparables = {"category": None, "category_id": None, "rows": []}
        if coin_id and categories:
            self.progress("Fetching same-category comparables…")
            try:
                comparables = self._gather_comparables(coin_id, categories)
            except HttpError as exc:
                gaps.append("Category comparables unavailable: %s" % exc)

        score = self._score(market, liquidity, security, history)
        if gaps:
            score["partial_data"] = True

        sources = []
        if coin_id:
            sources.append(
                {"label": "CoinGecko coin page",
                 "url": "https://www.coingecko.com/en/coins/%s" % coin_id}
            )
        if mint:
            sources.append(
                {"label": "GeckoTerminal token page",
                 "url": "https://www.geckoterminal.com/solana/tokens/%s" % mint}
            )
            sources.append(
                {"label": "Solscan token page",
                 "url": "https://solscan.io/token/%s" % mint}
            )
            sources.append(
                {"label": "RugCheck report",
                 "url": "https://rugcheck.xyz/tokens/%s" % mint}
            )
        if comparables.get("category_id"):
            sources.append(
                {"label": "CoinGecko category: %s" % comparables["category"],
                 "url": "https://www.coingecko.com/en/categories/%s"
                        % comparables["category_id"]}
            )

        return {
            "query": query,
            "generated_at": generated_at,
            "token": {
                "name": name,
                "symbol": symbol,
                "mint": mint,
                "coingecko_id": coin_id,
                "coingecko_url": ("https://www.coingecko.com/en/coins/%s" % coin_id)
                                  if coin_id else None,
                "geckoterminal_url": ("https://www.geckoterminal.com/solana/tokens/%s" % mint)
                                     if mint else None,
                "solscan_url": ("https://solscan.io/token/%s" % mint) if mint else None,
                "rugcheck_url": ("https://rugcheck.xyz/tokens/%s" % mint) if mint else None,
            },
            "resolution": {
                "method": resolution.get("method"),
                "candidates": resolution.get("candidates") or [],
                "note": resolution.get("note"),
            },
            "market": market,
            "history": history,
            "liquidity": liquidity,
            "chain": chain,
            "security": security,
            "comparables": comparables,
            "score": score,
            "gaps": gaps,
            "sources": sources,
        }


def _fmt_compact(value):
    if value is None:
        return "n/a"
    if value >= 1_000_000_000:
        return "%.2fB" % (value / 1_000_000_000)
    if value >= 1_000_000:
        return "%.2fM" % (value / 1_000_000)
    if value >= 1_000:
        return "%.1fK" % (value / 1_000)
    return "%.0f" % value
