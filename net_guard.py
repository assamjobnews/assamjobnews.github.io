"""
net_guard.py – SSRF guard for the job robot (security checklist: "SSRF check").

The robot opens links that it finds on other websites. A bad page could put a link to an
INTERNAL address (127.0.0.1, 10.x, 192.168.x, 169.254.169.254 cloud metadata …) to make the
robot read things it must never read. Importing this module once makes EVERY connection made
from Python (urllib, http.client, redirects included) refuse such addresses.

Allowed: only the India proxy the owner set himself (INDIA_PROXY / VPN_PROXY / PROXY_API_URL).
"""
import ipaddress
import os
import socket
import urllib.parse

_orig_getaddrinfo = socket.getaddrinfo
_ALLOW = set()
for _v in (os.environ.get("INDIA_PROXY"), os.environ.get("VPN_PROXY"), os.environ.get("PROXY_API_URL")):
    try:
        _h = urllib.parse.urlsplit((_v or "").strip().replace("{url}", "x")).hostname
        if _h:
            _ALLOW.add(_h.lower())
    except Exception:
        pass


def _internal(ip):
    try:
        a = ipaddress.ip_address(str(ip).split("%")[0])
    except ValueError:
        return True
    if getattr(a, "ipv4_mapped", None):
        a = a.ipv4_mapped
    return (a.is_private or a.is_loopback or a.is_link_local or a.is_multicast
            or a.is_reserved or a.is_unspecified or a in ipaddress.ip_network("100.64.0.0/10"))


def _guarded_getaddrinfo(host, *args, **kw):
    res = _orig_getaddrinfo(host, *args, **kw)
    if host is None or str(host).lower().strip("[]") in _ALLOW:
        return res
    ok = [r for r in res if not _internal(r[4][0])]
    if not ok:
        raise socket.gaierror(f"net_guard: blocked internal address for {host!r}")
    return ok


def install():
    if socket.getaddrinfo is not _guarded_getaddrinfo:
        socket.getaddrinfo = _guarded_getaddrinfo



def read_capped(r, limit=None, timeout=15):
    """Reads a web answer, but never longer than a hard total time (normal timeouts only count the wait for each small
    piece – a website that sends a few bytes now and then could keep the robot busy for many minutes)."""
    import time as _t
    stop = _t.time() + max(30, timeout * 2)
    buf = bytearray()
    while limit is None or len(buf) < limit:
        if _t.time() > stop:
            raise TimeoutError("download too slow – stopped (hard time limit)")
        piece = r.read(65536 if limit is None else min(65536, limit - len(buf)))
        if not piece:
            break
        buf += piece
    return bytes(buf)


install()
