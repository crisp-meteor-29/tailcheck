"""CoinGecko public API client.

Free tier, no key required. An optional key (COINGECKO_API_KEY) raises the
rate limit; set COINGECKO_API_PRO=1 when the key is a Pro key.
Docs: https://docs.coingecko.com/reference/introduction
"""

import os
import time
from urllib.parse import urlencode

from .http import get_json

PUBLIC_BASE = "https://api.coingecko.com/api/v3"
PRO_BASE = "https://pro-api.coingecko.com/api/v3"


class CoinGecko:
    def __init__(self, api_key=None, pro=False):
        self.api_key = api_key or os.environ.get("COINGECKO_API_KEY") or None
        self.pro = pro or os.environ.get("COINGECKO_API_PRO") == "1"
        self.base = PRO_BASE if self.pro else PUBLIC_BASE
        self._last_call = 0.0

    def _headers(self):
        if not self.api_key:
            return {}
        if self.pro:
            return {"x-cg-pro-api-key": self.api_key}
        return {"x-cg-demo-api-key": self.api_key}

    def _get(self, path, params=None):
        # Polite pacing for the free tier (roughly one call per second).
        elapsed = time.time() - self._last_call
        if elapsed < 1.0:
            time.sleep(1.0 - elapsed)
        url = self.base + path
        if params:
            url += "?" + urlencode(params)
        self._last_call = time.time()
        return get_json(url, headers=self._headers())

    def search(self, query):
        """Search coins by name / ticker. Returns the raw /search payload."""
        return self._get("/search", {"query": query})

    def coin(self, coin_id):
        """Full coin detail: market data, categories, platforms, links."""
        return self._get(
            "/coins/%s" % coin_id,
            {
                "localization": "false",
                "tickers": "false",
                "market_data": "true",
                "community_data": "false",
                "developer_data": "false",
                "sparkline": "false",
            },
        )

    def market_chart(self, coin_id, days=30):
        """Price history: {"prices": [[ms, usd], ...], ...}."""
        return self._get(
            "/coins/%s/market_chart" % coin_id,
            {"vs_currency": "usd", "days": days},
        )

    def categories_list(self):
        """All categories: [{"category_id": ..., "name": ...}]."""
        return self._get("/coins/categories/list")

    def markets_by_category(self, category, per_page=6):
        """Top coins in a category, ordered by market cap."""
        return self._get(
            "/coins/markets",
            {
                "vs_currency": "usd",
                "category": category,
                "order": "market_cap_desc",
                "per_page": per_page,
                "page": 1,
                "sparkline": "false",
            },
        )
