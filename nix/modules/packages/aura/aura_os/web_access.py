"""How the assistant reaches the web: search, and reading pages. Public addresses only."""

from __future__ import annotations

import http.client
import ipaddress
import socket
import urllib.error
import urllib.request
from html.parser import HTMLParser
from urllib.parse import parse_qs, urlencode, urljoin, urlparse

SEARCH = "https://html.duckduckgo.com/html/?"
AGENT = "AURA/1.0"
LIMIT = 2_000_000
SKIP = {"script", "style", "noscript", "svg", "template", "head"}
BREAKS = {"p", "br", "div", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article", "pre"}


class WebError(Exception):
    pass


def _connect_public(address, *args, **kwargs):
    """Connect only to public addresses, so a page can't point the assistant at your router or this PC."""
    host, port = address
    found = [info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    if not found or not all(ipaddress.ip_address(ip.partition("%")[0]).is_global for ip in found):
        raise WebError(f"{host} is on a private network, so the assistant may not read it.")
    # Connect to the address that was checked, not to whatever the name says a moment later.
    return socket.create_connection((found[0], port), *args, **kwargs)


def _public(kind):
    def make(*args, **kwargs):
        connection = kind(*args, **kwargs)
        connection._create_connection = _connect_public
        return connection
    return make


class _Http(urllib.request.HTTPHandler):
    def http_open(self, request):
        return self.do_open(_public(http.client.HTTPConnection), request)


class _Https(urllib.request.HTTPSHandler):
    def https_open(self, request):
        return self.do_open(_public(http.client.HTTPSConnection), request)


def fetch(url: str) -> tuple[str, str, str]:
    """(final address, content type, text) of a public page."""
    if urlparse(url).scheme not in ("http", "https"):
        raise WebError("Only http and https addresses can be read.")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _Http, _Https)
    request = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "text/html,text/plain,*/*;q=0.5"})
    try:
        with opener.open(request, timeout=25) as response:
            kind = response.headers.get_content_type()
            if not (kind.startswith("text/") or kind in ("application/json", "application/xml", "application/xhtml+xml")):
                raise WebError(f"That is a {kind} file, not a page the assistant can read.")
            charset = response.headers.get_content_charset() or "utf-8"
            body = response.read(LIMIT)
            try:
                return response.url, kind, body.decode(charset, errors="replace")
            except LookupError:
                return response.url, kind, body.decode("utf-8", errors="replace")
    except urllib.error.HTTPError as error:
        error.close()
        raise WebError(f"The site answered with error {error.code}.") from error
    except (OSError, http.client.HTTPException, ValueError) as error:
        raise WebError(f"Could not reach the site: {getattr(error, 'reason', error)}") from error


class _Page(HTMLParser):
    def __init__(self, base: str):
        super().__init__()
        self.base, self.parts, self.links, self.skipping = base, [], [], []

    def handle_starttag(self, tag, attrs):
        if tag in SKIP:
            self.skipping.append(tag)
        elif tag in BREAKS:
            self.parts.append("\n")
        elif tag == "a" and not self.skipping:
            target = urljoin(self.base, dict(attrs).get("href") or "")
            if urlparse(target).scheme in ("http", "https"):
                self.links.append(target)

    def handle_endtag(self, tag):
        if self.skipping and tag == self.skipping[-1]:
            self.skipping.pop()
        elif tag == "body":
            self.skipping.clear()
        elif tag in BREAKS:
            self.parts.append("\n")

    def handle_data(self, data):
        if not self.skipping:
            self.parts.append(data)


def readable(base: str, html: str) -> tuple[str, list[str]]:
    page = _Page(base)
    page.feed(html)
    lines = (" ".join(line.split()) for line in "".join(page.parts).splitlines())
    return "\n".join(line for line in lines if line), list(dict.fromkeys(page.links))


class _Results(HTMLParser):
    """DuckDuckGo's plain results page."""

    def __init__(self):
        super().__init__()
        self.found, self.target = [], None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        style = (attrs.get("class") or "").split()
        if tag == "a" and "result__a" in style:
            link = urlparse(attrs.get("href") or "")
            url = parse_qs(link.query).get("uddg", [link.geturl()])[0]
            self.found.append({"title": "", "url": url, "about": ""})
            self.target = "title"
        elif tag == "a" and "result__snippet" in style and self.found:
            self.target = "about"

    def handle_endtag(self, tag):
        if tag == "a":
            self.target = None

    def handle_data(self, data):
        if self.target:
            self.found[-1][self.target] += data


def search(query: str, limit: int = 6) -> list[dict]:
    _, _, html = fetch(SEARCH + urlencode({"q": query}))
    results = _Results()
    results.feed(html)
    found = [r for r in results.found if urlparse(r["url"]).scheme in ("http", "https")
             and urlparse(r["url"]).hostname != "duckduckgo.com"]  # what is left there are adverts
    if not found and "result__a" not in html and "No results" not in html:
        raise WebError("The search service did not give results. It may be limiting searches; try again later.")
    return found[:limit]
