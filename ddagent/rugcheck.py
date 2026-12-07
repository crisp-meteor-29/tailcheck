"""RugCheck public API client (free, no key required).

One call returns the security report for a Solana token: risk score,
flagged risks, mint / freeze authority, top holders, LP lockers and
total holder count. Docs: https://api.rugcheck.xyz
"""

from .http import get_json

BASE = "https://api.rugcheck.xyz/v1"


def get_report(mint):
    """Full RugCheck report for a Solana mint address."""
    return get_json("%s/tokens/%s/report" % (BASE, mint))


def report_url(mint):
    return "https://rugcheck.xyz/tokens/%s" % mint
