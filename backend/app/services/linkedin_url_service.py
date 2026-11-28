"""Shared validation and normalization for user-supplied LinkedIn URLs.

This module does not contact LinkedIn and cannot establish that a profile or
company page exists, belongs to the named CRM record or is genuine. It only
validates the shape of a URL supplied by a user and produces a stable value for
storage and duplicate comparison.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Optional
from urllib.parse import parse_qsl, quote, urlencode, urlsplit


_LINKEDIN_HOSTS = frozenset({"linkedin.com", "www.linkedin.com"})
_COUNTRY_HOST = re.compile(r"^[a-z]{2}\.linkedin\.com$")
_SAFE_PATH_SEGMENT = re.compile(r"^[A-Za-z0-9._~!$&'()*+,;=:@%\-]+$")
_INVALID_PERCENT_ESCAPE = re.compile(r"%(?![0-9A-Fa-f]{2})")
_WHITESPACE = re.compile(r"\s")

_TRACKING_PARAMETERS = frozenset(
    {
        "eid",
        "fromsignin",
        "isregsignin",
        "lipi",
        "midsig",
        "midtoken",
        "original_referer",
        "originalsubdomain",
        "otptoken",
        "rcm",
        "refid",
        "sessionid",
        "src",
        "trackingid",
        "trk",
        "trkinfo",
        "veh",
    }
)


class LinkedInUrlValidationError(ValueError):
    """A user-facing validation failure for a supplied LinkedIn URL."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


@dataclass(frozen=True)
class NormalizedLinkedInUrl:
    url: str
    kind: str
    identity_key: str


def _fail(message: str) -> None:
    raise LinkedInUrlValidationError(message)


def _allowed_host(host: str) -> bool:
    return host in _LINKEDIN_HOSTS or bool(_COUNTRY_HOST.fullmatch(host))


def _clean_text(value: object) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if len(text) > 500:
        _fail("LinkedIn URL is too long; the maximum is 500 characters.")
    if any(ord(char) < 32 or ord(char) == 127 for char in text):
        _fail("LinkedIn URL cannot contain control characters.")
    if "\\" in text:
        _fail("LinkedIn URL cannot contain backslashes.")
    if _WHITESPACE.search(text):
        _fail("LinkedIn URL cannot contain whitespace. Use the URL copied from LinkedIn.")
    return text


def _normalize_path(path: str) -> tuple[str, str, str]:
    segments = [segment for segment in path.split("/") if segment]
    if not segments:
        _fail(
            "LinkedIn URL must include a personal profile (/in/...) or "
            "company page (/company/...) path."
        )
    for segment in segments:
        if segment in {".", ".."}:
            _fail("LinkedIn URL contains an invalid path segment.")
        if len(segment) > 250 or not _SAFE_PATH_SEGMENT.fullmatch(segment):
            _fail("LinkedIn URL contains unsupported path characters.")
        if _INVALID_PERCENT_ESCAPE.search(segment):
            _fail("LinkedIn URL contains an invalid percent-encoded path value.")
    segments = [
        re.sub(
            r"%[0-9a-fA-F]{2}",
            lambda match: match.group(0).upper(),
            segment,
        )
        for segment in segments
    ]
    if len(segments) < 2:
        _fail("LinkedIn URL must include a profile or company identifier.")

    prefix = segments[0].lower()
    if prefix not in {"in", "company"}:
        kind = "unknown"
        normalized_path = "/" + "/".join(segments)
        return kind, normalized_path, normalized_path.casefold()

    kind = "profile" if prefix == "in" else "company"
    slug = segments[1]
    if not slug or slug in {".", ".."}:
        _fail("LinkedIn URL must include a profile or company identifier.")
    normalized_path = "/" + "/".join([prefix, *segments[1:]])
    identity_path = f"/{prefix}/{slug.casefold()}"
    return kind, normalized_path, identity_path


def _normalize_query(query: str) -> str:
    try:
        pairs = parse_qsl(query, keep_blank_values=True)
    except ValueError as exc:
        raise LinkedInUrlValidationError("LinkedIn URL has an invalid query string.") from exc
    kept: list[tuple[str, str]] = []
    for key, value in pairs:
        if any(ord(char) < 32 or ord(char) == 127 for char in f"{key}{value}"):
            _fail("LinkedIn URL query contains control characters.")
        lowered = key.casefold()
        if lowered in _TRACKING_PARAMETERS or lowered.startswith("utm_"):
            continue
        kept.append((key, value))
    kept.sort(key=lambda item: (item[0].casefold(), item[1].casefold()))
    return urlencode(kept, doseq=True, quote_via=quote)


def parse_linkedin_url(value: object) -> Optional[NormalizedLinkedInUrl]:
    """Parse and normalize a LinkedIn URL without checking the live page."""
    text = _clean_text(value)
    if text is None:
        return None

    if "://" not in text:
        host_candidate = text.split("/", 1)[0].split(":", 1)[0].casefold()
        if _allowed_host(host_candidate):
            text = f"https://{text}"
        else:
            scheme_match = re.match(r"^([A-Za-z][A-Za-z0-9+.-]*):", text)
            if scheme_match:
                supplied_scheme = scheme_match.group(1).lower()
                if supplied_scheme not in {"http", "https"}:
                    _fail(
                        "Only HTTP(S) LinkedIn URLs are accepted. "
                        "javascript:, data: and other schemes are not allowed."
                    )
            else:
                text = f"https://{text}"

    try:
        parsed = urlsplit(text)
    except ValueError as exc:
        raise LinkedInUrlValidationError("LinkedIn URL is malformed.") from exc
    scheme = parsed.scheme.lower()
    if scheme not in {"http", "https"}:
        _fail(
            "Only HTTP(S) LinkedIn URLs are accepted. "
            "javascript:, data: and other schemes are not allowed."
        )
    if not parsed.netloc:
        _fail("LinkedIn URL must include a hostname.")
    if parsed.username or parsed.password:
        _fail("LinkedIn URL cannot include a username or password.")
    try:
        port = parsed.port
    except ValueError as exc:
        raise LinkedInUrlValidationError("LinkedIn URL has an invalid port.") from exc
    default_port = 443 if scheme == "https" else 80
    if port not in (None, default_port):
        _fail("LinkedIn URL cannot use a non-standard port.")
    if parsed.fragment:
        _fail("LinkedIn URL cannot include a # fragment.")

    host = (parsed.hostname or "").casefold().rstrip(".")
    if not _allowed_host(host):
        _fail(
            "Use a URL on linkedin.com only, such as "
            "https://www.linkedin.com/in/name or "
            "https://www.linkedin.com/company/name."
        )

    kind, normalized_path, identity_path = _normalize_path(parsed.path or "")
    query = _normalize_query(parsed.query)
    normalized = f"https://www.linkedin.com{normalized_path}"
    if query:
        normalized = f"{normalized}?{query}"
    if len(normalized) > 500:
        _fail("LinkedIn URL is too long after normalization; the maximum is 500 characters.")

    identity_key = f"linkedin.com{identity_path.casefold()}"
    return NormalizedLinkedInUrl(
        url=normalized,
        kind=kind,
        identity_key=identity_key,
    )


def normalize_linkedin_url(
    value: object,
    *,
    expected_kind: Optional[str] = None,
) -> Optional[str]:
    """Return a canonical URL or None for a blank value.

    ``expected_kind`` may be ``"lead"`` for a personal profile or ``"company"``
    for a company page. A mismatch produces a useful validation message.
    """
    parsed = parse_linkedin_url(value)
    if parsed is None:
        return None
    if expected_kind == "lead" and parsed.kind != "profile":
        if parsed.kind == "company":
            _fail(
                "Use a personal LinkedIn profile URL in the form "
                "https://www.linkedin.com/in/name, not a company page URL."
            )
        _fail(
            "Use a personal LinkedIn profile URL in the form "
            "https://www.linkedin.com/in/name."
        )
    if expected_kind == "company" and parsed.kind != "company":
        if parsed.kind == "profile":
            _fail(
                "Use a LinkedIn company page URL in the form "
                "https://www.linkedin.com/company/name, not a personal profile URL."
            )
        _fail(
            "Use a LinkedIn company page URL in the form "
            "https://www.linkedin.com/company/name."
        )
    return parsed.url


def linkedin_duplicate_key(value: object) -> Optional[str]:
    """Return a stable key for duplicate comparison.

    Valid LinkedIn URLs use the canonical host and identity path, ignoring
    tracking parameters, subpages and trailing slashes. Values that predate the
    stricter validator fall back to the previous host/path normalization so
    legacy duplicates can still be reviewed without rewriting stored data.
    """
    try:
        parsed = parse_linkedin_url(value)
    except LinkedInUrlValidationError:
        return _legacy_duplicate_key(value)
    if parsed is None:
        return None
    return parsed.identity_key


def _legacy_duplicate_key(value: object) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    if not text:
        return None
    if "://" not in text:
        text = f"https://{text}"
    try:
        parsed = urlsplit(text)
    except ValueError:
        return None
    if parsed.scheme and parsed.scheme.lower() not in {"http", "https"}:
        return None
    host = (parsed.hostname or "").casefold().rstrip(".")
    if host.startswith("www."):
        host = host[4:]
    path = (parsed.path or "").casefold().rstrip("/")
    if not host:
        return text.casefold().rstrip("/")
    return f"{host}{path}" if path else host


def linkedin_url_kind(value: object) -> Optional[str]:
    parsed = parse_linkedin_url(value)
    return parsed.kind if parsed else None
