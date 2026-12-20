"""Google Maps location links. Fetch only allow-listed shorteners, never the destination."""
from http.client import HTTPSConnection, HTTPException
import math
import re
from urllib.parse import parse_qs, unquote, urlsplit

_HOSTS = {prefix + domain for domain in ("google.com", "google.co.in")
          for prefix in ("", "www.", "maps.")}
_NUM = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)"
_PAIR = re.compile(rf"\s*({_NUM})\s*,\s*({_NUM})\s*")
_PIN = re.compile(rf"!3d({_NUM})!4d({_NUM})(?=!|/|$)")
_INVALID = "Use a Google Maps place link or paste latitude, longitude."


def _parts(url):
    if (not isinstance(url, str) or len(url) > 2048 or re.search(r"[\s\\\x00-\x1f\x7f]", url)
            or not url.startswith("https://")):
        return None
    try:
        p = urlsplit(url)
    except ValueError:
        return None
    if p.netloc != p.hostname or p.fragment:
        return None
    path = unquote(p.path)
    if (re.search(r"[\\\x00-\x1f\x7f]", path) or any(part in (".","..") for part in path.split("/"))):
        return None
    return p


def safe_url(url):
    """Reject credentials, custom ports, non-map paths, routes and redirect endpoints."""
    p = _parts(url)
    if not p or p.hostname not in _HOSTS:
        return False
    path = unquote(p.path)
    if p.hostname.startswith("maps.") and path in ("", "/"):
        return True
    return bool(re.fullmatch(r"/maps(?:/?|/(?:place|search|@[^/]*|data=[^/]*)(?:/.*)?)", path))


def matches_pin(url, latitude, longitude):
    """Accept only a single, explicit pin matching the supplied coordinates."""
    if not safe_url(url):
        return False
    p = urlsplit(url)
    path = unquote(p.path)
    query = parse_qs(p.query)
    pairs = _PIN.findall(path)
    for entry in query.get("data", []):
        pairs.extend(_PIN.findall(entry))
    values = query.get("q", []) + query.get("query", [])
    values.extend(re.findall(r"/maps/(?:place|search)/([^/]+)", path))
    for value in values:
        match = _PAIR.fullmatch(value)
        if match:
            pairs.append(match.groups())
    try:
        return bool(pairs) and all(abs(float(lat)) <= 90 and abs(float(lng)) <= 180
            and math.isclose(float(lat),float(latitude),abs_tol=1e-7,rel_tol=0)
            and math.isclose(float(lng),float(longitude),abs_tol=1e-7,rel_tol=0)
            for lat,lng in pairs)
    except (TypeError,ValueError,OverflowError):
        return False


def expand(url):
    """Resolve a Google Maps short URL without following arbitrary redirects."""
    original = url
    for _ in range(2):
        if safe_url(url):
            return url
        p = _parts(url)
        if not p or not ((p.hostname == "maps.app.goo.gl" and re.fullmatch(r"/[a-zA-Z0-9_-]{3,128}/?",p.path))
                         or (p.hostname == "goo.gl" and re.fullmatch(r"/maps/[a-zA-Z0-9_-]{3,128}/?",p.path))):
            raise ValueError(_INVALID)
        # Share tracking query parameters are unnecessary to resolve the short code.
        connection = HTTPSConnection(p.hostname,timeout=4)
        try:
            connection.request("GET", p.path, headers={"User-Agent":"BlanketRun/1.0"})
            response = connection.getresponse()
            if response.status not in (301,302,303,307,308):
                raise ValueError(_INVALID)
            url = response.getheader("Location")
            if not url or url == original:
                raise ValueError(_INVALID)
        except (HTTPException, OSError) as exc:
            raise ValueError("Could not expand the link. Open it and copy the full URL or coordinates.") from exc
        finally:
            connection.close()
    if safe_url(url):
        return url
    raise ValueError(_INVALID)
