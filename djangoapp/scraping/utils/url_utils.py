import hashlib
import ipaddress
import socket
from typing import Tuple
from urllib.parse import parse_qsl, urlencode, urljoin, urlparse, urlunparse


TRACKING_QUERY_PARAMS = {
    'utm_source',
    'utm_medium',
    'utm_campaign',
    'utm_term',
    'utm_content',
    'utm_id',
    'fbclid',
    'gclid',
    'mc_cid',
    'mc_eid',
    'trk',
    'ref',
    'referrer',
}

BLOCKED_HOSTNAMES = {
    'localhost',
    '127.0.0.1',
    '0.0.0.0',
    '::1',
    'metadata.google.internal',
    '169.254.169.254',
}


def canonicalize_url(raw_url: str) -> str:
    """Normalize a URL by lowercasing host/scheme, dropping fragments and tracking parameters."""
    cleaned = (raw_url or '').strip()
    if not cleaned:
        return ''

    parsed = urlparse(cleaned)
    scheme = parsed.scheme.lower()
    if scheme not in ('http', 'https'):
        return cleaned

    hostname = (parsed.hostname or '').lower()
    port = parsed.port
    if (scheme == 'http' and port == 80) or (scheme == 'https' and port == 443):
        port = None

    netloc = hostname
    if port:
        netloc = f"{hostname}:{port}"

    path = parsed.path or '/'
    if path != '/' and path.endswith('/'):
        path = path.rstrip('/')

    filtered_query = [
        (k, v)
        for k, v in parse_qsl(parsed.query, keep_blank_values=False)
        if k.lower() not in TRACKING_QUERY_PARAMS
    ]
    filtered_query.sort(key=lambda item: item[0])
    query_str = urlencode(filtered_query)

    return urlunparse((scheme, netloc, path, '', query_str, ''))


def resolve_url(base_url: str, href: str) -> str:
    """Resolve a possibly-relative href against a base URL and return canonical form."""
    if not href:
        return ''
    joined = urljoin(base_url, href.strip())
    return canonicalize_url(joined)


def url_sha256(url: str) -> str:
    """Compute SHA-256 hex digest of a canonicalized URL."""
    canonical = canonicalize_url(url)
    return hashlib.sha256(canonical.encode('utf-8')).hexdigest()


def is_safe_public_url(url: str, resolve_dns: bool = False) -> Tuple[bool, str]:
    """
    Validate that a URL uses http/https and does not target private, loopback, or internal addresses (SSRF protection).
    """
    if not url or not isinstance(url, str):
        return False, 'Empty URL'

    parsed = urlparse(url.strip())
    scheme = parsed.scheme.lower()
    if scheme not in ('http', 'https'):
        return False, f"Disallowed scheme '{scheme or 'missing'}'"

    hostname = (parsed.hostname or '').strip().lower()
    if not hostname:
        return False, 'Missing hostname'

    if hostname in BLOCKED_HOSTNAMES or hostname.endswith('.local') or hostname.endswith('.internal'):
        return False, f"Disallowed internal hostname '{hostname}'"

    # Check if hostname is a direct IP literal
    try:
        ip_obj = ipaddress.ip_address(hostname)
        if _is_restricted_ip(ip_obj):
            return False, f"Disallowed private/loopback IP '{hostname}'"
    except ValueError:
        pass

    if resolve_dns:
        try:
            infos = socket.getaddrinfo(hostname, parsed.port or (443 if scheme == 'https' else 80))
            for info in infos:
                resolved_ip = info[4][0]
                ip_obj = ipaddress.ip_address(resolved_ip)
                if _is_restricted_ip(ip_obj):
                    return False, f"Hostname '{hostname}' resolved to restricted IP '{resolved_ip}'"
        except OSError:
            # DNS resolution may legitimately fail in isolated environments; let HTTP layer handle fetch errors.
            pass

    return True, ''


def _is_restricted_ip(ip_obj: ipaddress._BaseAddress) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )
