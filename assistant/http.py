from urllib.parse import urlparse
from urllib.request import Request, urlopen

from django.db import connection


class ProviderUnavailable(Exception):
    pass


def urlopen_https(request: Request, timeout: int):
    parsed = urlparse(request.full_url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("only https URLs are allowed")
    if connection.in_atomic_block:
        raise RuntimeError(
            "External call inside a database transaction. "
            "Fix: ask for it through assistant.external.ExternalCalls."
        )
    return urlopen(request, timeout=timeout)
