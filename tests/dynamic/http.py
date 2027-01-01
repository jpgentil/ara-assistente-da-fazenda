import json
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.request import HTTPCookieProcessor, Request, build_opener, urlopen


def request_json(url, payload=None, headers=None, method=None):
    data = None
    request_headers = {"Accept": "application/json"}
    if headers:
        request_headers.update(headers)
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        request_headers["Content-Type"] = "application/json"
        method = method or "POST"
    request = Request(url, data=data, headers=request_headers, method=method or "GET")
    try:
        with urlopen(request, timeout=10) as response:
            body = response.read().decode("utf-8")
            return response.status, json.loads(body) if body else {}
    except HTTPError as exc:
        body = exc.read().decode("utf-8")
        try:
            parsed = json.loads(body) if body else {}
        except json.JSONDecodeError:
            parsed = {"raw": body}
        return exc.code, parsed


def request_text(url):
    with urlopen(url, timeout=10) as response:
        return response.status, response.read().decode("utf-8")


def request_text_with_content_type(url):
    with urlopen(url, timeout=10) as response:
        content_type = response.headers.get("Content-Type", "")
        return response.status, response.read().decode("utf-8"), content_type


class BrowserSession:
    def __init__(self, base_url):
        self.base_url = base_url.rstrip("/")
        self.cookies = CookieJar()
        self.opener = build_opener(HTTPCookieProcessor(self.cookies))

    def get(self, path):
        request = Request(self.base_url + path)
        with self.opener.open(request, timeout=10) as response:
            return response.status, response.read().decode("utf-8")

    def csrf_token(self):
        for cookie in self.cookies:
            if cookie.name == "csrftoken":
                return cookie.value
        return ""

    def post_json(self, path, payload):
        data = json.dumps(payload).encode("utf-8")
        request = Request(
            self.base_url + path,
            data=data,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "X-CSRFToken": self.csrf_token(),
                "Referer": self.base_url + "/",
            },
        )
        try:
            with self.opener.open(request, timeout=10) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            body = exc.read().decode("utf-8")
            try:
                parsed = json.loads(body) if body else {}
            except json.JSONDecodeError:
                parsed = {"raw": body}
            return exc.code, parsed
