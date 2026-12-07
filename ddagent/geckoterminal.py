"""GeckoTerminal public API client (CoinGecko onchain data).

Free, no key required. Gives per-token DEX pools on Solana: liquidity,
24h volume, price and FDV. Docs: https://docs.coingecko.com/reference/dex-api
"""

from .http import get_json

BASE = "https://api.geckoterminal.com/api/v2"


def token(network, address):
    """Token overview: price, FDV, market cap, 24h volume, top pools."""
    return get_json("%s/networks/%s/tokens/%s" % (BASE, network, address))


def token_pools(network, address, page=1):
    """DEX pools for a token, most liquid first."""
    return get_json(
        "%s/networks/%s/tokens/%s/pools?page=%d" % (BASE, network, address, page)
    )


def pool(network, pool_address):
    """One pool by address."""
    return get_json("%s/networks/%s/pools/%s" % (BASE, network, pool_address))
