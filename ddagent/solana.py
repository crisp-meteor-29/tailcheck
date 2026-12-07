"""Solana JSON-RPC client (public endpoint, no key required).

Used as the onchain anchor: token supply and mint-account data are read
straight from the chain. getTokenLargestAccounts is best-effort — the public
endpoint rate-limits it, so the agent falls back to RugCheck holder data
when the RPC call is refused.
"""

import os

from .http import HttpError, post_json

DEFAULT_RPC_URL = "https://api.mainnet-beta.solana.com"


class SolanaRpc:
    def __init__(self, url=None):
        self.url = url or os.environ.get("SOLANA_RPC_URL") or DEFAULT_RPC_URL

    def _call(self, method, params):
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        resp = post_json(self.url, payload)
        if "error" in resp:
            err = resp["error"]
            raise HttpError(
                "Solana RPC %s failed: %s" % (method, err.get("message", err)),
                status=err.get("code"),
            )
        return resp["result"]

    def get_token_supply(self, mint):
        """Returns {"amount", "decimals", "uiAmount", "uiAmountString"}."""
        return self._call("getTokenSupply", [mint])

    def get_token_largest_accounts(self, mint):
        """Top 20 token accounts. May 429 on the public endpoint."""
        return self._call(
            "getTokenLargestAccounts", [mint, {"commitment": "confirmed"}]
        )

    def get_mint_info(self, mint):
        """Parsed mint account: mintAuthority / freezeAuthority / supply."""
        result = self._call(
            "getAccountInfo",
            [mint, {"encoding": "jsonParsed", "commitment": "confirmed"}],
        )
        if not result or "value" not in result or result["value"] is None:
            return None
        data = result["value"]["data"]
        if isinstance(data, dict):
            return data.get("parsed", {}).get("info")
        return None
