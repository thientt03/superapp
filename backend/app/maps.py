import http.client
from urllib.parse import urljoin, urlsplit

# Chỉ theo redirect trong các host Google: không cho dùng endpoint này để gọi tới máy khác (SSRF).
ALLOWED_HOSTS = {"maps.app.goo.gl", "goo.gl", "maps.google.com", "www.google.com", "google.com", "www.google.com.vn", "google.com.vn"}
MAX_HOPS = 5


class MapsLinkError(Exception):
    pass


def _check(url: str):
    u = urlsplit(url)
    if u.scheme != "https" or (u.hostname or "").lower() not in ALLOWED_HOSTS or u.port not in (None, 443):
        raise MapsLinkError("Chỉ hỗ trợ link Google Maps")
    return u


def _location(u) -> tuple[int, str | None]:
    conn = http.client.HTTPSConnection(u.hostname, timeout=5)
    try:
        conn.request("GET", (u.path or "/") + (f"?{u.query}" if u.query else ""), headers={"User-Agent": "Mozilla/5.0"})
        r = conn.getresponse()
        return r.status, r.getheader("Location")  # không đọc body
    finally:
        conn.close()


def resolve(url: str) -> str:
    """Theo redirect của link rút gọn Google Maps, trả về link đầy đủ (có toạ độ)."""
    for _ in range(MAX_HOPS):
        u = _check(url)
        try:
            status, loc = _location(u)
        except OSError as e:
            raise MapsLinkError("Không mở được link Google Maps") from e
        if status in (301, 302, 303, 307, 308) and loc:
            url = urljoin(url, loc)
            continue
        return url
    raise MapsLinkError("Link chuyển hướng quá nhiều lần")
