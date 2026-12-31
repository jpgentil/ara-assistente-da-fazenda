from urllib.parse import urlparse
from urllib.request import Request, urlopen


def urlopen_https(request: Request, timeout: int):
    parsed = urlparse(request.full_url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise ValueError("only https URLs are allowed")
    return urlopen(request, timeout=timeout)
