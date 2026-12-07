"""Render a diligence report as Markdown and as standalone HTML.

Every figure links to the live source it came from. Nothing is invented:
sections with missing data say so plainly.
"""

import html as html_mod


def _usd(value, decimals=2):
    if value is None:
        return "n/a"
    if value == 0:
        return "$0"
    if abs(value) < 0.01:
        # Small prices (e.g. $0.00000196): fixed notation, never scientific.
        text = ("%.10f" % value).rstrip("0").rstrip(".")
        if text in ("0", "-0", ""):
            return "$%.2e" % value
        return "$" + text
    if abs(value) >= 1_000_000_000:
        return "$%.2fB" % (value / 1_000_000_000)
    if abs(value) >= 1_000_000:
        return "$%.2fM" % (value / 1_000_000)
    if abs(value) >= 1_000:
        return "$%.2fK" % (value / 1_000)
    return "$%.*f" % (decimals, value)


def _f(value):
    """Parse to float (RPC returns some numbers as strings); None if unparseable."""
    try:
        return float(value) if value is not None else None
    except (TypeError, ValueError):
        return None


def _num(value, decimals=2):
    if value is None:
        return "n/a"
    return "%.*f" % (decimals, value)


def _pct(value, signed=True):
    if value is None:
        return "n/a"
    sign = "+" if (signed and value > 0) else ""
    return "%s%.2f%%" % (sign, value)


def _int(value):
    if value is None:
        return "n/a"
    return "{:,}".format(int(value))


def _link(label, url):
    if not url:
        return label
    return "[%s](%s)" % (label, url)


def _esc(text):
    return html_mod.escape("" if text is None else str(text))


def to_markdown(report):
    tok = report["token"]
    score = report["score"]
    lines = []
    lines.append("# Due-diligence memo: %s (%s)" % (tok["name"], tok["symbol"]))
    lines.append("")
    lines.append("Generated %s · Not investment advice." % report["generated_at"])
    lines.append("")
    if report["resolution"].get("note"):
        lines.append("> %s" % report["resolution"]["note"])
        lines.append("")
    lines.append("## Verdict: %s — %d/100" % (score["band"], score["value"]))
    lines.append("")
    if score["deductions"]:
        lines.append("Score starts at 100. Deductions:")
        lines.append("")
        for d in score["deductions"]:
            lines.append("- **%d** — %s *(%s)*" % (d["points"], d["reason"], d["source"]))
        lines.append("")
    else:
        lines.append("No risk deductions applied — no red flags found in the data checked.")
        lines.append("")
    if report.get("gaps"):
        lines.append("**Data gaps (stated, not filled in):**")
        for gap in report["gaps"]:
            lines.append("- %s" % gap)
        lines.append("")

    market = report.get("market")
    if market:
        cg = tok["coingecko_url"]
        lines.append("## Market snapshot — [CoinGecko](%s)" % cg)
        lines.append("")
        lines.append("| Metric | Value |")
        lines.append("|---|---|")
        lines.append("| Price | %s |" % _usd(market.get("price_usd"), 6))
        lines.append("| Market cap (rank #%s) | %s |" % (_int(market.get("market_cap_rank")), _usd(market.get("market_cap_usd"))))
        lines.append("| Fully diluted valuation | %s |" % _usd(market.get("fdv_usd")))
        lines.append("| 24h trading volume | %s |" % _usd(market.get("volume_24h_usd")))
        lines.append("| Change 1h / 24h / 7d / 30d | %s / %s / %s / %s |" % (
            _pct(market.get("change_1h_pct")), _pct(market.get("change_24h_pct")),
            _pct(market.get("change_7d_pct")), _pct(market.get("change_30d_pct"))))
        lines.append("| All-time high | %s (%s, %s) |" % (
            _usd(market.get("ath_usd"), 6), _pct(market.get("ath_change_pct")),
            market.get("ath_date") or "n/a"))
        lines.append("| Circulating / total supply | %s / %s |" % (
            _num(market.get("circulating_supply"), 0), _num(market.get("total_supply"), 0)))
        lines.append("| Categories | %s |" % (
            ", ".join((market.get("categories") or [])[:5])
            + ("…" if len(market.get("categories") or []) > 5 else "") or "n/a"))
        lines.append("")
    else:
        lines.append("## Market snapshot")
        lines.append("")
        lines.append("CoinGecko market data was not available for this token.")
        lines.append("")

    history = report.get("history")
    if history:
        lines.append("## Price history, last 30 days — [CoinGecko chart](%s)" % tok["coingecko_url"])
        lines.append("")
        lines.append("| Metric | Value |")
        lines.append("|---|---|")
        lines.append("| 30-day high / low | %s / %s |" % (
            _usd(history.get("high_30d_usd"), 6), _usd(history.get("low_30d_usd"), 6)))
        lines.append("| vs 30-day high | %s |" % _pct(history.get("drawdown_from_high_pct")))
        lines.append("| 30-day change | %s |" % _pct(history.get("change_30d_pct")))
        lines.append("| Daily volatility (std of daily returns) | %s |" % _pct(history.get("daily_volatility_pct"), signed=False))
        lines.append("")

    liquidity = report.get("liquidity")
    if liquidity and liquidity.get("pools"):
        lines.append("## Liquidity — [GeckoTerminal](%s)" % tok["geckoterminal_url"])
        lines.append("")
        lines.append("Total DEX liquidity tracked: **%s**; "
                     "24h DEX volume **%s** (volume/liquidity **%s**). Top pools:" % (
                         _usd(liquidity.get("total_liquidity_usd")),
                         _usd(liquidity.get("total_volume_24h_usd")),
                         _num((liquidity.get("volume_liquidity_ratio") or 0) * 100) + "%"
                         if liquidity.get("volume_liquidity_ratio") is not None else "n/a"))
        lines.append("")
        lines.append("| Pool | Liquidity | 24h volume | Price |")
        lines.append("|---|---|---|---|")
        for pool in liquidity["pools"]:
            lines.append("| [%s](%s) | %s | %s | %s |" % (
                pool.get("name") or pool.get("address", "")[:8],
                pool.get("url"),
                _usd(pool.get("liquidity_usd")),
                _usd(pool.get("volume_24h_usd")),
                _usd(pool.get("price_usd"), 6)))
        lines.append("")
    elif liquidity:
        lines.append("## Liquidity")
        lines.append("")
        lines.append("No DEX pools found for this token on Solana.")
        lines.append("")

    security = report.get("security")
    chain = report.get("chain") or {}
    if security:
        lines.append("## Holders & security — [RugCheck](%s) · [Solscan](%s)" % (
            tok["rugcheck_url"], tok["solscan_url"]))
        lines.append("")
        lines.append("| Check | Result |")
        lines.append("|---|---|")
        lines.append("| RugCheck risk score (0–100, lower is safer) | %s |" % _num(security.get("score_normalised"), 0))
        lines.append("| Total holders | %s |" % _int(security.get("total_holders")))
        lines.append("| Top 10 holders own | %s |" % _pct(security.get("top10_share_pct"), signed=False))
        lines.append("| Largest single holder | %s |" % _pct(security.get("largest_holder_pct"), signed=False))
        lines.append("| Mint authority | %s |" % ("ACTIVE — " + str(security.get("mint_authority")) if security.get("mint_authority") else "none (revoked)"))
        lines.append("| Freeze authority | %s |" % ("ACTIVE — " + str(security.get("freeze_authority")) if security.get("freeze_authority") else "none (revoked)"))
        lines.append("| LP lockers found | %s |" % ("yes (%d)" % security.get("lockers_count") if security.get("lockers") else "none found"))
        lines.append("| Metadata mutable | %s |" % ("yes" if security.get("mutable_metadata") else "no"))
        supply = (chain.get("supply") or {})
        if supply:
            lines.append("| Onchain supply (Solana RPC) | %s (decimals %s) |" % (
                _num(_f(supply.get("uiAmount")), 0), supply.get("decimals")))
        lines.append("")
        if security.get("risks"):
            lines.append("**RugCheck flags:**")
            lines.append("")
            for risk in security["risks"]:
                lines.append("- **%s** (%s): %s" % (
                    risk.get("name"), risk.get("level"), risk.get("description") or ""))
            lines.append("")
        if security.get("top_holders"):
            lines.append("**Largest holders:**")
            lines.append("")
            for holder in security["top_holders"][:5]:
                lines.append("- [%s…](https://solscan.io/account/%s) — %s%s" % (
                    (holder.get("address") or "")[:10], holder.get("address"),
                    _pct(holder.get("pct"), signed=False),
                    " (insider)" if holder.get("insider") else ""))
            lines.append("")

    comparables = report.get("comparables") or {}
    if comparables.get("rows"):
        cat_url = "https://www.coingecko.com/en/categories/%s" % comparables.get("category_id")
        lines.append("## Same-category comparables — [%s](%s)" % (
            comparables.get("category"), cat_url))
        lines.append("")
        lines.append("| Token | Market cap | 24h change |")
        lines.append("|---|---|---|")
        for row in comparables["rows"]:
            lines.append("| [%s (%s)](%s) | %s | %s |" % (
                row.get("name"), row.get("symbol"), row.get("url"),
                _usd(row.get("market_cap_usd")), _pct(row.get("change_24h_pct"))))
        lines.append("")

    lines.append("## Sources")
    lines.append("")
    for src in report.get("sources") or []:
        lines.append("- [%s](%s)" % (src["label"], src["url"]))
    lines.append("")
    lines.append("Market data by CoinGecko. Onchain data by Solana RPC. "
                 "Pool data by GeckoTerminal. Security data by RugCheck.")
    lines.append("")
    lines.append("_This memo is research output, not investment advice. "
                 "Figures are live at generation time and move fast — re-run before acting._")
    return "\n".join(lines)


def _html_table(rows, headers):
    out = ["<table><thead><tr>"]
    for header in headers:
        out.append("<th>%s</th>" % _esc(header))
    out.append("</tr></thead><tbody>")
    for row in rows:
        out.append("<tr>")
        for cell in row:
            out.append("<td>%s</td>" % cell)
        out.append("</tr>")
    out.append("</tbody></table>")
    return "".join(out)


def to_html(report):
    tok = report["token"]
    score = report["score"]
    band_class = {
        "Lower risk": "good", "Moderate risk": "ok",
        "Elevated risk": "warn", "High risk": "bad",
    }.get(score["band"], "ok")
    parts = []
    parts.append("<!DOCTYPE html><html lang=\"en\"><head><meta charset=\"utf-8\">")
    parts.append("<meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">")
    parts.append("<title>Due diligence: %s (%s)</title>" % (_esc(tok["name"]), _esc(tok["symbol"])))
    parts.append("<style>body{font-family:system-ui,-apple-system,'Segoe UI',sans-serif;"
                 "max-width:860px;margin:32px auto;padding:0 20px;color:#1c2333;line-height:1.55}"
                 "h1{font-size:26px}h2{font-size:19px;margin-top:32px;border-bottom:1px solid #e3e6ee;padding-bottom:6px}"
                 "table{border-collapse:collapse;width:100%;margin:12px 0}th,td{border:1px solid #e3e6ee;"
                 "padding:8px 10px;text-align:left;font-size:14px}th{background:#f4f6fa}"
                 "a{color:#2563eb}.badge{display:inline-block;padding:4px 12px;border-radius:999px;"
                 "font-weight:700;font-size:15px}.good{background:#dcfce7;color:#166534}"
                 ".ok{background:#fef9c3;color:#854d0e}.warn{background:#ffedd5;color:#9a3412}"
                 ".bad{background:#fee2e2;color:#991b1b}.muted{color:#64748b;font-size:13px}"
                 "code{background:#f4f6fa;padding:2px 5px;border-radius:4px;font-size:13px}</style></head><body>")
    parts.append("<h1>Due-diligence memo: %s (%s)</h1>" % (_esc(tok["name"]), _esc(tok["symbol"])))
    parts.append("<p class=\"muted\">Generated %s · Not investment advice.</p>" % _esc(report["generated_at"]))
    if tok.get("mint"):
        parts.append("<p><code>%s</code> · <a href=\"%s\">Solscan</a> · "
                     "<a href=\"%s\">RugCheck</a> · <a href=\"%s\">CoinGecko</a></p>" % (
                         _esc(tok["mint"]), tok["solscan_url"], tok["rugcheck_url"],
                         tok["coingecko_url"] or "#"))
    if report["resolution"].get("note"):
        parts.append("<p><em>%s</em></p>" % _esc(report["resolution"]["note"]))
    parts.append("<h2>Verdict: <span class=\"badge %s\">%s — %d/100</span></h2>" % (
        band_class, _esc(score["band"]), score["value"]))
    if score["deductions"]:
        parts.append("<p>Score starts at 100. Deductions:</p><ul>")
        for d in score["deductions"]:
            parts.append("<li><b>%d</b> — %s <span class=\"muted\">(%s)</span></li>" % (
                d["points"], _esc(d["reason"]), _esc(d["source"])))
        parts.append("</ul>")
    else:
        parts.append("<p>No risk deductions applied — no red flags found in the data checked.</p>")
    if report.get("gaps"):
        parts.append("<h2>Data gaps</h2><ul>")
        for gap in report["gaps"]:
            parts.append("<li>%s</li>" % _esc(gap))
        parts.append("</ul>")

    market = report.get("market")
    if market:
        rows = [
            ["Price", _usd(market.get("price_usd"), 6)],
            ["Market cap (rank #%s)" % _int(market.get("market_cap_rank")),
             _usd(market.get("market_cap_usd"))],
            ["Fully diluted valuation", _usd(market.get("fdv_usd"))],
            ["24h trading volume", _usd(market.get("volume_24h_usd"))],
            ["Change 1h / 24h / 7d / 30d",
             "%s / %s / %s / %s" % (_pct(market.get("change_1h_pct")),
             _pct(market.get("change_24h_pct")), _pct(market.get("change_7d_pct")),
             _pct(market.get("change_30d_pct")))],
            ["All-time high", "%s (%s, %s)" % (_usd(market.get("ath_usd"), 6),
             _pct(market.get("ath_change_pct")), market.get("ath_date") or "n/a")],
            ["Circulating / total supply",
             "%s / %s" % (_num(market.get("circulating_supply"), 0),
                          _num(market.get("total_supply"), 0))],
            ["Categories", _esc(", ".join(market.get("categories") or []) or "n/a")],
        ]
        parts.append("<h2>Market snapshot — <a href=\"%s\">CoinGecko</a></h2>" % tok["coingecko_url"])
        parts.append(_html_table(rows, ["Metric", "Value"]))

    history = report.get("history")
    if history:
        rows = [
            ["30-day high / low", "%s / %s" % (_usd(history.get("high_30d_usd"), 6),
                                                _usd(history.get("low_30d_usd"), 6))],
            ["vs 30-day high", _pct(history.get("drawdown_from_high_pct"))],
            ["30-day change", _pct(history.get("change_30d_pct"))],
            ["Daily volatility (std of daily returns)", _pct(history.get("daily_volatility_pct"), signed=False)],
        ]
        parts.append("<h2>Price history, last 30 days — <a href=\"%s\">CoinGecko chart</a></h2>"
                     % tok["coingecko_url"])
        parts.append(_html_table(rows, ["Metric", "Value"]))

    liquidity = report.get("liquidity")
    if liquidity and liquidity.get("pools"):
        parts.append("<h2>Liquidity — <a href=\"%s\">GeckoTerminal</a></h2>" % tok["geckoterminal_url"])
        parts.append("<p>Total DEX liquidity tracked: <b>%s</b>; "
                     "24h DEX volume <b>%s</b> (volume/liquidity <b>%s</b>). Top pools:</p>" % (
                         _usd(liquidity.get("total_liquidity_usd")),
                         _usd(liquidity.get("total_volume_24h_usd")),
                         _num((liquidity.get("volume_liquidity_ratio") or 0) * 100) + "%"
                         if liquidity.get("volume_liquidity_ratio") is not None else "n/a"))
        rows = []
        for pool in liquidity["pools"]:
            rows.append([
                "<a href=\"%s\">%s</a>" % (pool.get("url"), _esc(pool.get("name") or pool.get("address", "")[:8])),
                _usd(pool.get("liquidity_usd")),
                _usd(pool.get("volume_24h_usd")),
                _usd(pool.get("price_usd"), 6),
            ])
        parts.append(_html_table(rows, ["Pool", "Liquidity", "24h volume", "Price"]))

    security = report.get("security")
    chain = report.get("chain") or {}
    if security:
        rows = [
            ["RugCheck risk score (0–100, lower is safer)", _num(security.get("score_normalised"), 0)],
            ["Total holders", _int(security.get("total_holders"))],
            ["Top 10 holders own", _pct(security.get("top10_share_pct"), signed=False)],
            ["Largest single holder", _pct(security.get("largest_holder_pct"), signed=False)],
            ["Mint authority", "ACTIVE — " + _esc(str(security.get("mint_authority"))) if security.get("mint_authority") else "none (revoked)"],
            ["Freeze authority", "ACTIVE — " + _esc(str(security.get("freeze_authority"))) if security.get("freeze_authority") else "none (revoked)"],
            ["LP lockers found", ("yes (%d)" % security.get("lockers_count")) if security.get("lockers") else "none found"],
            ["Metadata mutable", "yes" if security.get("mutable_metadata") else "no"],
        ]
        supply = chain.get("supply") or {}
        if supply:
            rows.append(["Onchain supply (Solana RPC)",
                         "%s (decimals %s)" % (_num(_f(supply.get("uiAmount")), 0), supply.get("decimals"))])
        parts.append("<h2>Holders &amp; security — <a href=\"%s\">RugCheck</a> · "
                     "<a href=\"%s\">Solscan</a></h2>" % (tok["rugcheck_url"], tok["solscan_url"]))
        parts.append(_html_table(rows, ["Check", "Result"]))
        if security.get("risks"):
            parts.append("<p><b>RugCheck flags:</b></p><ul>")
            for risk in security["risks"]:
                parts.append("<li><b>%s</b> (%s): %s</li>" % (
                    _esc(risk.get("name")), _esc(risk.get("level")),
                    _esc(risk.get("description") or "")))
            parts.append("</ul>")
        if security.get("top_holders"):
            parts.append("<p><b>Largest holders:</b></p><ul>")
            for holder in security["top_holders"][:5]:
                parts.append("<li><a href=\"https://solscan.io/account/%s\">%s…</a> — %s%s</li>" % (
                    holder.get("address"), _esc((holder.get("address") or "")[:10]),
                    _pct(holder.get("pct"), signed=False), " (insider)" if holder.get("insider") else ""))
            parts.append("</ul>")

    comparables = report.get("comparables") or {}
    if comparables.get("rows"):
        cat_url = "https://www.coingecko.com/en/categories/%s" % comparables.get("category_id")
        rows = []
        for row in comparables["rows"]:
            rows.append([
                "<a href=\"%s\">%s (%s)</a>" % (row.get("url"), _esc(row.get("name")), _esc(row.get("symbol"))),
                _usd(row.get("market_cap_usd")),
                _pct(row.get("change_24h_pct")),
            ])
        parts.append("<h2>Same-category comparables — <a href=\"%s\">%s</a></h2>" % (
            cat_url, _esc(comparables.get("category"))))
        parts.append(_html_table(rows, ["Token", "Market cap", "24h change"]))

    parts.append("<h2>Sources</h2><ul>")
    for src in report.get("sources") or []:
        parts.append("<li><a href=\"%s\">%s</a></li>" % (src["url"], _esc(src["label"])))
    parts.append("</ul>")
    parts.append("<p class=\"muted\">Market data by CoinGecko. Onchain data by Solana RPC. "
                 "Pool data by GeckoTerminal. Security data by RugCheck.</p>")
    parts.append("<p class=\"muted\"><em>This memo is research output, not investment advice. "
                 "Figures are live at generation time and move fast — re-run before acting.</em></p>")
    parts.append("</body></html>")
    return "".join(parts)
