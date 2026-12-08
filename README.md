# TailCheck — a token due-diligence agent for Solana

Give it a ticker or a Solana mint address and it writes a short memo:
price history, DEX liquidity, holder concentration, security flags and
same-category comparables — **every figure linked to the live data behind
it**. Built for the Superteam + CoinGecko **Long Tail** hackathon,
**AI Agents** track.

> Research output, not investment advice. Figures are live at generation
> time and move fast — re-run before acting on anything.

## Quickstart

No install needed — Python 3.10+ standard library only, no dependencies,
no API key required.

```bash
# Memo for a ticker (writes memos/bonk-<timestamp>/memo.md, memo.html, report.json)
python3 -m ddagent BONK

# Memo for a mint address
python3 -m ddagent --mint DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263

# Print just the Markdown memo
python3 -m ddagent BONK --format md

# Web UI
python3 -m ddagent serve --port 8000
# open http://127.0.0.1:8000
```

## What it does

1. **Resolves the input.** A mint address goes straight to the chain; a
   ticker is resolved through CoinGecko search (exact symbol match first,
   prefers the Solana version, and says so when several coins share a
   ticker).
2. **Gathers live data from four sources**, each section best-effort — if a
   source fails, the memo records the gap instead of inventing a number:
   - **CoinGecko** — price, market cap, FDV, 24h volume, 1h/24h/7d/30d
     changes, ATH, supply, categories, 30-day price history.
   - **GeckoTerminal (CoinGecko onchain)** — top DEX pools on Solana with
     liquidity, 24h volume and price.
   - **Solana JSON-RPC** — onchain token supply and mint-account data.
   - **RugCheck** — risk score, flagged risks, mint/freeze authority,
     top holders, LP lockers, total holder count.
3. **Compares** the token with the top coins in its CoinGecko category
   (e.g. Solana Meme) by market cap and 24h change.
4. **Scores transparently.** The memo starts at 100 and lists every
   deduction with its reason and source — mint authority still active,
   holder concentration, thin liquidity, RugCheck flags, weak momentum.
   Verdict bands: 85+ Lower risk, 70–84 Moderate, 50–69 Elevated,
   under 50 High risk.

## How CoinGecko API is used

CoinGecko is the core data source: `/search` resolves tickers,
`/coins/{id}` provides market data, categories and the Solana contract
address, `/coins/{id}/market_chart` provides 30-day price history, and
`/coins/markets?category=…` provides same-category comparables.
GeckoTerminal (CoinGecko's onchain API) provides Solana DEX pool data.
The agent works on the free public API with polite pacing (~1 call/sec);
set `COINGECKO_API_KEY` (see `.env.example`) to raise the limit, or claim
the complimentary hackathon Analyst key. Never commit a real key — the
repo ships only `.env.example`.

## How Solana is used

Solana is not a label on top: the token is identified by its Solana mint
address, supply and mint authority are read from Solana JSON-RPC, DEX
pools are Solana pools on GeckoTerminal, holder and security data are for
the Solana token, and every memo links to the token on Solscan.

## Project structure

```
ddagent/          agent package (stdlib only)
  __main__.py     CLI: `run` and `serve`
  agent.py        orchestration + transparent risk scoring
  coingecko.py    CoinGecko public API client
  geckoterminal.py GeckoTerminal (onchain) client
  solana.py       Solana JSON-RPC client
  rugcheck.py     RugCheck report client
  render.py       memo -> Markdown / standalone HTML
  server.py       web UI server (stdlib http.server)
web/index.html    single-page UI (calls /api/diligence)
examples/         memos produced by live demo runs
```

## Demo

`examples/bonk-memo.md` is a memo produced by a live run against BONK
on 8 Dec 2026 (run `python3 -m ddagent BONK` to reproduce with fresh
data). Screenshots from the same run:

![CLI run](examples/screenshot-cli.png)

![Web UI result](examples/screenshot-webui.png)

![Memo HTML](examples/screenshot-memo.png)

## Attribution

Market data by [CoinGecko](https://www.coingecko.com/en/api).
Pool data by [GeckoTerminal](https://www.geckoterminal.com/).
Onchain data by [Solana](https://solana.com/). Security data by
[RugCheck](https://rugcheck.xyz/).

## Team

Built by Jack — X: [@JackRenr5ol](https://x.com/JackRenr5ol).

## Hackathon notes

Built during the Long Tail hackathon (1–15 Dec 2026) for the AI Agents
track. Submission: public GitHub repo + demo video (≤ 3 min) via
Superteam Earn. This repo is new work built from 1 Dec 2026.
