"""Browser-side hardening for the standalone deployment.

Mate's API can unlock the doors, so the interesting attacker isn't someone on the network —
it's a page in the *victim's own browser*, which is already inside the network. Two shapes of
that attack, and they need different answers — and, on purpose, different environment variables,
because they are different permissions:

  * cross-site submission — evil.example posts a form at http://192.168.1.x:4000/api/command/...
    The browser sends it; the reply is unreadable to the attacker, but the door already opened.
    Answered by `origin_allowed()`: a mutating request that declares a foreign origin is refused,
    except one named in MATE_TRUSTED_ORIGINS — e.g. a reverse proxy that rewrites Host.
  * clickjacking — evil.example frames Mate invisibly and lines a "claim your prize" button up
    with the real Unlock. The click happens INSIDE Mate, same-origin, so no origin check can
    see it. Answered by refusing to be framed at all, except by an origin you've explicitly
    named in MATE_FRAME_ANCESTORS — e.g. your own Home Assistant dashboard (`security_headers()`).

Naming an origin in MATE_TRUSTED_ORIGINS does NOT grant it framing, and naming one in
MATE_FRAME_ANCESTORS does NOT grant it write access — trusting a reverse proxy host is not the
same decision as trusting every page that origin might ever serve (a HACS card, a Lovelace
resource, an add-on) with `/api/command/unlock`. Set whichever one you mean; set both if you
mean both.

Both are skipped as a Home Assistant add-on: there the browser talks to HA and HA proxies to
us, so every request legitimately carries HA's origin and HA frames the panel on purpose.
Keeping either rule on would break the add-on UI for everyone while protecting nobody — ingress
already authenticates, and it isn't reachable cross-origin without an HA session.
"""
import logging
import os
import re
from urllib.parse import urlsplit

log = logging.getLogger(__name__)

# Requests that can change something. GET/HEAD/OPTIONS are not checked: they must stay reachable
# for the browser to render anything, and Mate has no state-changing GET.
MUTATING = frozenset(("POST", "PUT", "PATCH", "DELETE"))

# Paths that must answer before any UI exists — a monitoring probe has no origin to declare.
EXEMPT_PREFIXES = ("/static/", "/healthz")

SECURITY_HEADERS = {
    # No framing by default: clickjacking needs a frame. A page that embeds Mate on purpose (a Home
    # Assistant dashboard, hass_ingress) is named in MATE_FRAME_ANCESTORS — see security_headers();
    # as an add-on this whole module is skipped. X-Frame-Options for older browsers,
    # frame-ancestors for the ones that have moved on.
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'",
    # Don't let a browser second-guess a Content-Type and run something as script.
    "X-Content-Type-Options": "nosniff",
    # A Mate URL can carry a trip id; don't hand it to whatever a user clicks through to.
    "Referrer-Policy": "same-origin",
}

# scheme://host[:port] and NOTHING else — no userinfo, no path/query/fragment, no wildcard, no
# whitespace, ASCII only. Anchored on both ends, so a trailing ";" or a second directive smuggled
# in after the origin fails the match rather than riding along into the header. ASCII-only also
# means a value that passes this can never fail the latin-1 encode Starlette does when it writes
# the header out — that failure mode (a 500 on every response, /healthz included) is exactly what
# unrestricted values risked before. Host is a DNS name/IPv4, or an IPv6 literal in brackets
# (e.g. https://[::1]:4000) — CSP host-source syntax requires the brackets there too.
_FRAME_ANCESTOR_RE = re.compile(
    r"^https?://"
    r"(?:"
    r"\[[0-9a-fA-F:]+\]"
    r"|[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?"
    r"(?:\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)*"
    r")"
    r"(?::[0-9]{1,5})?$"
)


# Entries already reported. `security_headers()` runs on EVERY response, so a warning written
# straight into it repeats with the traffic — Mate's own polling alone is thousands of requests a
# day, and one typo would bury everything else in the very log the message sends you to read.
# Warned per bad value instead: the set is bounded by what the operator put in the variable.
_warned: set[str] = set()


def _valid_frame_ancestors() -> list[str]:
    """MATE_FRAME_ANCESTORS, split, stripped, and filtered to entries that are exactly
    scheme://host[:port]. A single trailing "/" is forgiven before checking — that's the bare
    form a browser's address bar shows for an origin with no path, and rejecting it outright
    would silently break the single most likely way to paste one in. Anything else malformed
    (an actual path, a wildcard, a stray ";") is dropped and logged rather than passed through,
    so a typo degrades to 'nothing configured, and it says why in the log', never to 'whatever
    slipped past the regex'."""
    raw = os.environ.get("MATE_FRAME_ANCESTORS", "")
    seen: list[str] = []
    for entry in raw.split(","):
        entry = entry.strip()
        if not entry:
            continue
        candidate = entry
        if not _FRAME_ANCESTOR_RE.match(candidate) and candidate.endswith("/"):
            candidate = candidate[:-1]
        if _FRAME_ANCESTOR_RE.match(candidate):
            if candidate not in seen:
                seen.append(candidate)
        elif entry not in _warned:
            _warned.add(entry)
            log.warning("MATE_FRAME_ANCESTORS: rejected %r — must be exactly "
                        "scheme://host[:port], no path/query/wildcard", entry)
    return seen


def security_headers() -> dict[str, str]:
    """SECURITY_HEADERS, relaxed to name specific trusted embedders when MATE_FRAME_ANCESTORS is
    set — e.g. a Home Assistant dashboard you control, embedding Mate as a panel. X-Frame-Options
    has no multi-origin form (ALLOW-FROM is dead in every current browser), so once a trusted
    embedder is configured we rely on CSP frame-ancestors alone and drop X-Frame-Options, rather
    than send a value that would just re-block the very origin we were asked to trust. Only the
    named origins are listed — 'self' is not added for free, since nobody asked for Mate to frame
    itself. No valid MATE_FRAME_ANCESTORS (unset, or every entry rejected) means no change: still
    'none', still DENY."""
    ancestors = _valid_frame_ancestors()
    if not ancestors:
        return dict(SECURITY_HEADERS)
    headers = dict(SECURITY_HEADERS)
    del headers["X-Frame-Options"]
    headers["Content-Security-Policy"] = "frame-ancestors " + " ".join(ancestors)
    return headers


def is_addon() -> bool:
    """Running under the HA Supervisor (add-on), where ingress owns the browser relationship."""
    return bool(os.environ.get("SUPERVISOR_TOKEN") or os.environ.get("HASSIO_TOKEN"))


def _raw_trusted_origins() -> list[str]:
    """MATE_TRUSTED_ORIGINS, split and stripped, scheme intact — e.g. ['https://mate.example.com'].
    Kept separate from trusted_origins() because that one deliberately drops the scheme for the
    origin-match comparison. Unlike MATE_FRAME_ANCESTORS, these values never reach a response
    header — they are only ever compared for equality against `Origin`/`Referer` — so a malformed
    entry is harmless noise rather than a header-injection risk, and isn't validated here."""
    raw = os.environ.get("MATE_TRUSTED_ORIGINS", "")
    return [o.strip() for o in raw.split(",") if o.strip()]


def trusted_origins() -> set[str]:
    """Extra origins to accept, comma-separated in MATE_TRUSTED_ORIGINS. The escape hatch for a
    reverse proxy that rewrites Host, where the browser's (correct) origin can't match what we
    see. Values are compared as scheme://host[:port], e.g. https://mate.example.com."""
    return {_host_of(o) or o.lower() for o in _raw_trusted_origins()}


def _host_of(value: str) -> str:
    """host[:port] of a URL or origin string; '' if it isn't one.

    Scheme is deliberately NOT compared. Behind an HTTPS reverse proxy the browser's origin is
    https://… while we usually see http://… — uvicorn only trusts X-Forwarded-Proto from
    127.0.0.1, so a proxy on a Docker network doesn't correct it — and comparing schemes would
    hand every one of those users a 403 on their own UI. What the check is for is the host: the
    attack is a page on some *other* site, and it cannot spell our host whatever scheme it uses.
    Anyone who can serve our exact host over http already owns the connection.
    """
    if not value:
        return ""
    parts = urlsplit(value)
    if not parts.scheme or not parts.netloc:
        return ""
    return parts.netloc.lower()


# The Supervisor's ingress proxy. Home Assistant's developer docs: an add-on serving ingress must
# accept connections from this address only. A request from anywhere else reached the add-on
# through its port 4000, opened by the owner, and gets the standalone rules.
INGRESS_PROXY = "172.30.32.2"


def via_ingress(client_host: "str | None") -> bool:
    """Under the add-on, whether this request came through Home Assistant's ingress."""
    return is_addon() and client_host == INGRESS_PROXY


# The names a home network uses, and the ones reserved for tests (RFC 2606/6761). A DNS-rebinding
# page needs a name whose DNS its author controls, which is a public one; none of these can be, and
# an IP address is no name at all.
_HOME_SUFFIXES = (".local", ".lan", ".home", ".home.arpa", ".internal", ".localdomain", ".localhost",
                  ".test", ".example", ".invalid")


def _host_name(host_header: str) -> str:
    """The name in a Host header, lower case, without port or trailing dot; IPv6 without brackets."""
    host = (host_header or "").strip().lower()
    if host.startswith("["):
        return host[1:host.find("]")] if "]" in host else host[1:]
    if host.count(":") == 1:
        host = host.split(":", 1)[0]
    return host.rstrip(".")


def allowed_hosts() -> set[str]:
    """Names the owner put in MATE_ALLOWED_HOSTS or MATE_TRUSTED_ORIGINS, port dropped."""
    names = {_host_name(h) for h in os.environ.get("MATE_ALLOWED_HOSTS", "").split(",") if h.strip()}
    names |= {_host_name(urlsplit(o).netloc or o) for o in _raw_trusted_origins()}
    return names


def host_allowed(host_header: str) -> bool:
    """Whether a Mate with no password answers a request addressed to this name.

    The origin guard compares the page's origin with the Host the request came to, and a page that
    gets its own name to resolve to the owner's Mate (DNS rebinding) sends the same name in both:
    the guard saw a same-origin request, and the API, unlock included, was the page's. Refusing the
    names such a page can have closes it. A request with no Host is no browser's."""
    name = _host_name(host_header)
    return not name or is_home_name(name) or name in allowed_hosts()


def is_home_name(host: str) -> bool:
    """An IP address, localhost, a single-label name, or one under a suffix no public DNS serves."""
    import ipaddress
    name = _host_name(host)
    if name == "localhost" or (name and "." not in name):
        return True
    try:
        ipaddress.ip_address(name)
        return True
    except ValueError:
        return bool(name) and name.endswith(_HOME_SUFFIXES)


HOST_REFUSED = ("Mate answers on this name only with a password. Open Mate by its address on your "
                "network and set one in Settings → Access, or name this host in MATE_ALLOWED_HOSTS.")
# The add-on has no environment to set: without a password its port answers only on a home network
# name, and the panel always works.
HOST_REFUSED_ADDON = ("Mate answers on this name only through Home Assistant. Open it from the Home "
                      "Assistant panel, or by this machine's address on your network.")


def host_refused() -> str:
    return HOST_REFUSED_ADDON if is_addon() else HOST_REFUSED


def origin_allowed(method: str, path: str, headers, base_url: str, *, ingress: "bool | None" = None) -> bool:
    """May this request change something?

    A declared origin must match the host the request arrived on (or be explicitly trusted).
    An ABSENT origin passes: browsers always declare one on a cross-origin submission, which is
    the attack; what has none is curl, a script, an HA automation — refusing those would break
    real automation without stopping anything. `Referer` is the fallback for the handful of
    browser cases that omit `Origin` on same-origin navigations.
    """
    if ingress is None:                 # a caller that does not know the peer keeps the old answer
        ingress = is_addon()
    if ingress or method.upper() not in MUTATING:
        return True
    if any(path.startswith(p) for p in EXEMPT_PREFIXES):
        return True
    declared = _host_of(headers.get("origin", "")) or _host_of(headers.get("referer", ""))
    if not declared:
        return True
    return declared == _host_of(base_url) or declared in trusted_origins()
