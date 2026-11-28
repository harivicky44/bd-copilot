"""LinkedIn OpenID Connect protocol client and strict ID-token validation.

The only LinkedIn product used here is "Sign In with LinkedIn using OpenID
Connect" for the authenticated member's own lite profile. No Connections,
messaging, Sales Navigator, organization, Marketing or posting API is called.

The discovery document is fetched from the official HTTPS endpoint and its
issuer/endpoints are validated before use. ID tokens are verified with an RSA
public key from LinkedIn's JWKS, RS256 only, and exact issuer/audience/expiry/
issued-at checks. LinkedIn currently omits the OIDC nonce from its ID tokens;
a nonce that is present is verified, and the absence is recorded rather than
silently treated as a match. See ``LINKEDIN_REQUIRE_ID_TOKEN_NONCE``.
"""

from __future__ import annotations

import base64
import binascii
import datetime
import hmac
import json
import threading
import time
from dataclasses import dataclass
from typing import Any, Optional
from urllib.parse import urlsplit

import httpx
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from backend.app.config import settings


LINKEDIN_ISSUER = "https://www.linkedin.com/oauth"
LINKEDIN_DISCOVERY_URL = (
    "https://www.linkedin.com/oauth/.well-known/openid-configuration"
)
LINKEDIN_AUTHORIZATION_ENDPOINT = "https://www.linkedin.com/oauth/v2/authorization"
LINKEDIN_TOKEN_ENDPOINT = "https://www.linkedin.com/oauth/v2/accessToken"
LINKEDIN_USERINFO_ENDPOINT = "https://api.linkedin.com/v2/userinfo"
LINKEDIN_JWKS_URI = "https://www.linkedin.com/oauth/openid/jwks"

LINKEDIN_SCOPES: tuple[str, ...] = ("openid", "profile", "email")
LINKEDIN_PUBLISHING_SCOPES: tuple[str, ...] = (
    "openid",
    "profile",
    "email",
    "w_member_social",
)
LINKEDIN_CONSENT_VERSION = "2026-11-28.1"
LINKEDIN_PUBLISHING_CONSENT_VERSION = "2026-11-28.1"

_MAX_DISCOVERY_BYTES = 64 * 1024
_MAX_JWKS_BYTES = 256 * 1024
_MAX_PROVIDER_RESPONSE_BYTES = 256 * 1024
_MAX_ACCESS_TOKEN_LENGTH = 8192
_MAX_REFRESH_TOKEN_LENGTH = 8192
_MAX_ID_TOKEN_LENGTH = 32768
_MAX_CODE_LENGTH = 4096
_MAX_SUBJECT_LENGTH = 255
_CLOCK_SKEW_SECONDS = 120
_MAX_ID_TOKEN_AGE_SECONDS = 15 * 60
_CACHE_TTL_SECONDS = 60 * 60


class LinkedInOIDCError(Exception):
    """Normalized provider/protocol failure without secret material."""

    def __init__(
        self,
        code: str,
        message: str,
        *,
        provider_status: Optional[int] = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.provider_status = provider_status


@dataclass(frozen=True)
class LinkedInTokenSet:
    access_token: str
    refresh_token: Optional[str]
    token_type: str
    scopes: tuple[str, ...]
    access_token_expires_in: Optional[int]
    refresh_token_expires_in: Optional[int]
    id_token: str


@dataclass(frozen=True)
class ValidatedIdToken:
    subject: str
    nonce_echoed: bool
    issued_at: int
    expires_at: int


def _utc_now() -> datetime.datetime:
    return datetime.datetime.now(datetime.timezone.utc)


def _require_secure_linkedin_url(value: Any, *, field: str) -> str:
    if not isinstance(value, str) or not value:
        raise LinkedInOIDCError(
            "discovery_invalid",
            f"LinkedIn discovery is missing {field}.",
        )
    parsed = urlsplit(value)
    host = (parsed.hostname or "").lower()
    if (
        parsed.scheme != "https"
        or not host
        or (host != "linkedin.com" and not host.endswith(".linkedin.com"))
        or parsed.username
        or parsed.password
        or parsed.fragment
    ):
        raise LinkedInOIDCError(
            "discovery_invalid",
            f"LinkedIn discovery returned an unsafe {field}.",
        )
    return value


def validate_discovery(metadata: Any) -> dict[str, Any]:
    """Validate the official discovery document before any endpoint is used."""
    if not isinstance(metadata, dict):
        raise LinkedInOIDCError(
            "discovery_invalid",
            "LinkedIn discovery did not return a JSON object.",
        )
    issuer = metadata.get("issuer")
    if issuer != LINKEDIN_ISSUER:
        raise LinkedInOIDCError(
            "discovery_invalid",
            "LinkedIn discovery returned an unexpected issuer.",
        )

    for field in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
        _require_secure_linkedin_url(metadata.get(field), field=field)
    _require_secure_linkedin_url(
        metadata.get("userinfo_endpoint"),
        field="userinfo_endpoint",
    )

    response_types = metadata.get("response_types_supported")
    if not isinstance(response_types, list) or "code" not in response_types:
        raise LinkedInOIDCError(
            "discovery_invalid",
            "LinkedIn discovery does not support the authorization code flow.",
        )
    algorithms = metadata.get("id_token_signing_alg_values_supported")
    if not isinstance(algorithms, list) or "RS256" not in algorithms:
        raise LinkedInOIDCError(
            "discovery_invalid",
            "LinkedIn discovery does not advertise RS256 ID tokens.",
        )
    subject_types = metadata.get("subject_types_supported")
    if not isinstance(subject_types, list) or "pairwise" not in subject_types:
        raise LinkedInOIDCError(
            "discovery_invalid",
            "LinkedIn discovery does not advertise pairwise subjects.",
        )
    scopes = metadata.get("scopes_supported")
    if not isinstance(scopes, list) or not set(LINKEDIN_SCOPES).issubset(scopes):
        raise LinkedInOIDCError(
            "discovery_invalid",
            "LinkedIn discovery does not support the required OIDC scopes.",
        )
    return metadata


def _decode_json_object(segment: str, *, label: str) -> dict[str, Any]:
    if not segment or len(segment) > _MAX_ID_TOKEN_LENGTH:
        raise LinkedInOIDCError("id_token_invalid", f"ID token {label} is invalid.")
    if any(
        char not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
        for char in segment
    ):
        raise LinkedInOIDCError("id_token_invalid", f"ID token {label} is invalid.")
    padding = "=" * (-len(segment) % 4)
    try:
        raw = base64.urlsafe_b64decode(segment + padding)
        decoded = json.loads(raw.decode("utf-8"))
    except (binascii.Error, UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        raise LinkedInOIDCError(
            "id_token_invalid",
            f"ID token {label} is not valid JSON.",
        ) from exc
    if not isinstance(decoded, dict):
        raise LinkedInOIDCError(
            "id_token_invalid",
            f"ID token {label} is not a JSON object.",
        )
    return decoded


def _decode_signature(segment: str) -> bytes:
    if not segment:
        raise LinkedInOIDCError("id_token_invalid", "ID token signature is missing.")
    padding = "=" * (-len(segment) % 4)
    try:
        signature = base64.urlsafe_b64decode(segment + padding)
    except (binascii.Error, ValueError) as exc:
        raise LinkedInOIDCError(
            "id_token_invalid",
            "ID token signature is invalid.",
        ) from exc
    if not signature:
        raise LinkedInOIDCError("id_token_invalid", "ID token signature is missing.")
    return signature


def _numeric_claim(value: Any, *, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise LinkedInOIDCError(
            "id_token_invalid",
            f"ID token {name} claim is invalid.",
        )
    return int(value)


def _optional_text(value: Any, *, field: str, max_length: int) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise LinkedInOIDCError(
            "provider_response_invalid",
            f"LinkedIn {field} is not text.",
        )
    cleaned = value.strip()
    if not cleaned:
        return None
    if len(cleaned) > max_length or any(ord(char) < 32 for char in cleaned):
        raise LinkedInOIDCError(
            "provider_response_invalid",
            f"LinkedIn {field} is invalid.",
        )
    return cleaned


def _optional_https_url(value: Any, *, field: str) -> Optional[str]:
    if value is None:
        return None
    if not isinstance(value, str):
        raise LinkedInOIDCError(
            "provider_response_invalid",
            f"LinkedIn {field} is not a URL.",
        )
    cleaned = value.strip()
    if not cleaned:
        return None
    parsed = urlsplit(cleaned)
    if (
        len(cleaned) > 2048
        or parsed.scheme.lower() != "https"
        or not parsed.netloc
        or parsed.username
        or parsed.password
    ):
        raise LinkedInOIDCError(
            "provider_response_invalid",
            f"LinkedIn {field} is not a safe HTTPS URL.",
        )
    return cleaned


class LinkedInOIDCClient:
    """Synchronous LinkedIn OIDC client with discovery/JWKS caching."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._discovery: Optional[dict[str, Any]] = None
        self._discovery_expires_at = 0.0
        self._jwks: Optional[dict[str, Any]] = None
        self._jwks_expires_at = 0.0

    def _http_get_json(
        self,
        url: str,
        *,
        max_bytes: int,
        headers: Optional[dict[str, str]] = None,
    ) -> tuple[int, Optional[dict[str, Any]]]:
        try:
            with httpx.Client(
                timeout=httpx.Timeout(10.0, connect=5.0),
                follow_redirects=False,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "BD-Copilot/1.0 LinkedIn-OIDC",
                    **(headers or {}),
                },
            ) as client:
                response = client.get(url)
        except httpx.HTTPError as exc:
            raise LinkedInOIDCError(
                "provider_unavailable",
                "LinkedIn is unavailable right now.",
            ) from exc

        if len(response.content) > max_bytes:
            raise LinkedInOIDCError(
                "provider_response_invalid",
                "LinkedIn returned an oversized response.",
            )
        if response.status_code != 200:
            return response.status_code, None
        try:
            payload = response.json()
        except (ValueError, json.JSONDecodeError) as exc:
            raise LinkedInOIDCError(
                "provider_response_invalid",
                "LinkedIn returned an invalid JSON response.",
            ) from exc
        if not isinstance(payload, dict):
            raise LinkedInOIDCError(
                "provider_response_invalid",
                "LinkedIn returned an invalid JSON response.",
            )
        return response.status_code, payload

    def discover(self, *, force: bool = False) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            if (
                not force
                and self._discovery is not None
                and now < self._discovery_expires_at
            ):
                return self._discovery
        status_code, payload = self._http_get_json(
            LINKEDIN_DISCOVERY_URL,
            max_bytes=_MAX_DISCOVERY_BYTES,
        )
        if status_code != 200 or payload is None:
            raise LinkedInOIDCError(
                "discovery_unavailable",
                "LinkedIn discovery is unavailable right now.",
                provider_status=status_code,
            )
        metadata = validate_discovery(payload)
        with self._lock:
            self._discovery = metadata
            self._discovery_expires_at = time.monotonic() + _CACHE_TTL_SECONDS
        return metadata

    def get_jwks(
        self,
        discovery: dict[str, Any],
        *,
        force: bool = False,
    ) -> dict[str, Any]:
        now = time.monotonic()
        with self._lock:
            if not force and self._jwks is not None and now < self._jwks_expires_at:
                return self._jwks
        status_code, payload = self._http_get_json(
            discovery["jwks_uri"],
            max_bytes=_MAX_JWKS_BYTES,
        )
        if status_code != 200 or payload is None:
            raise LinkedInOIDCError(
                "jwks_unavailable",
                "LinkedIn signing keys are unavailable right now.",
                provider_status=status_code,
            )
        keys = payload.get("keys")
        if not isinstance(keys, list) or not keys:
            raise LinkedInOIDCError(
                "jwks_invalid",
                "LinkedIn returned an invalid signing key set.",
            )
        with self._lock:
            self._jwks = payload
            self._jwks_expires_at = time.monotonic() + _CACHE_TTL_SECONDS
        return payload

    def exchange_code(
        self,
        *,
        code: str,
        redirect_uri: str,
        client_id: str,
        token_endpoint: str,
        code_verifier: Optional[str] = None,
    ) -> LinkedInTokenSet:
        if not isinstance(code, str) or not code or len(code) > _MAX_CODE_LENGTH:
            raise LinkedInOIDCError(
                "authorization_code_invalid",
                "The LinkedIn authorization code is invalid.",
            )
        client_secret = settings.LINKEDIN_CLIENT_SECRET
        if not client_id or not client_secret:
            raise LinkedInOIDCError(
                "not_configured",
                "LinkedIn OIDC is not configured on this server.",
            )

        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": redirect_uri,
            "client_id": client_id,
            "client_secret": client_secret,
        }
        if code_verifier:
            form["code_verifier"] = code_verifier

        try:
            with httpx.Client(
                timeout=httpx.Timeout(10.0, connect=5.0),
                follow_redirects=False,
                headers={
                    "Accept": "application/json",
                    "User-Agent": "BD-Copilot/1.0 LinkedIn-OIDC",
                },
            ) as client:
                response = client.post(token_endpoint, data=form)
        except httpx.HTTPError as exc:
            raise LinkedInOIDCError(
                "provider_unavailable",
                "LinkedIn is unavailable right now.",
            ) from exc

        if len(response.content) > _MAX_PROVIDER_RESPONSE_BYTES:
            raise LinkedInOIDCError(
                "provider_response_invalid",
                "LinkedIn returned an oversized token response.",
            )
        try:
            payload = response.json()
        except (ValueError, json.JSONDecodeError):
            payload = None
        if not isinstance(payload, dict):
            payload = {}
        if response.status_code != 200:
            provider_error = payload.get("error")
            if response.status_code == 400 and provider_error == "invalid_grant":
                code_name = "authorization_code_rejected"
            elif response.status_code in {400, 401} and provider_error == "invalid_client":
                code_name = "client_authentication_failed"
            elif response.status_code == 400 and provider_error in {
                "invalid_scope",
                "unauthorized_scope",
            }:
                code_name = "scope_not_provisioned"
            elif response.status_code == 429:
                code_name = "rate_limited"
            elif response.status_code >= 500:
                code_name = "provider_unavailable"
            else:
                code_name = "token_exchange_failed"
            raise LinkedInOIDCError(
                code_name,
                "LinkedIn rejected the authorization code exchange.",
                provider_status=response.status_code,
            )

        access_token = payload.get("access_token")
        if (
            not isinstance(access_token, str)
            or not access_token
            or len(access_token) > _MAX_ACCESS_TOKEN_LENGTH
            or any(ord(char) < 33 or ord(char) == 127 for char in access_token)
        ):
            raise LinkedInOIDCError(
                "provider_response_invalid",
                "LinkedIn returned an invalid access token.",
            )

        token_type = payload.get("token_type")
        if not isinstance(token_type, str) or token_type.strip().lower() != "bearer":
            raise LinkedInOIDCError(
                "provider_response_invalid",
                "LinkedIn returned an unsupported token type.",
            )

        id_token = payload.get("id_token")
        if (
            not isinstance(id_token, str)
            or not id_token
            or len(id_token) > _MAX_ID_TOKEN_LENGTH
        ):
            raise LinkedInOIDCError(
                "provider_response_invalid",
                "LinkedIn did not return a valid ID token.",
            )

        refresh_token = payload.get("refresh_token")
        if refresh_token is not None and (
            not isinstance(refresh_token, str)
            or not refresh_token
            or len(refresh_token) > _MAX_REFRESH_TOKEN_LENGTH
            or any(ord(char) < 33 or ord(char) == 127 for char in refresh_token)
        ):
            raise LinkedInOIDCError(
                "provider_response_invalid",
                "LinkedIn returned an invalid refresh token.",
            )

        expires_in = self._positive_seconds(
            payload.get("expires_in"),
            field="expires_in",
        )
        refresh_expires_in = self._positive_seconds(
            payload.get("refresh_token_expires_in"),
            field="refresh_token_expires_in",
        )

        raw_scope = payload.get("scope")
        if raw_scope is None:
            scopes = LINKEDIN_SCOPES
        else:
            if not isinstance(raw_scope, str) or len(raw_scope) > 300:
                raise LinkedInOIDCError(
                    "provider_response_invalid",
                    "LinkedIn returned invalid granted scopes.",
                )
            scopes = tuple(dict.fromkeys(part for part in raw_scope.split() if part))
            if (
                not scopes
                or len(scopes) > 20
                or any(len(part) > 100 for part in scopes)
                or sum(len(part) + 1 for part in scopes) > 300
            ):
                raise LinkedInOIDCError(
                    "provider_response_invalid",
                    "LinkedIn returned invalid granted scopes.",
                )

        return LinkedInTokenSet(
            access_token=access_token,
            refresh_token=refresh_token,
            token_type="Bearer",
            scopes=scopes,
            access_token_expires_in=expires_in,
            refresh_token_expires_in=refresh_expires_in,
            id_token=id_token,
        )

    @staticmethod
    def _positive_seconds(value: Any, *, field: str) -> Optional[int]:
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise LinkedInOIDCError(
                "provider_response_invalid",
                f"LinkedIn returned an invalid {field}.",
            )
        seconds = int(value)
        if seconds <= 0 or seconds > 366 * 24 * 60 * 60:
            raise LinkedInOIDCError(
                "provider_response_invalid",
                f"LinkedIn returned an invalid {field}.",
            )
        return seconds

    def _candidate_public_keys(
        self,
        jwks: dict[str, Any],
        *,
        kid: str,
    ) -> list[rsa.RSAPublicKey]:
        candidates: list[rsa.RSAPublicKey] = []
        keys = jwks.get("keys")
        if not isinstance(keys, list):
            return candidates
        for item in keys:
            if not isinstance(item, dict):
                continue
            if item.get("kid") != kid or item.get("kty") != "RSA":
                continue
            if item.get("use") not in (None, "sig"):
                continue
            key_ops = item.get("key_ops")
            if isinstance(key_ops, list) and "verify" not in key_ops:
                continue
            algorithm = item.get("alg")
            if algorithm is not None and algorithm != "RS256":
                continue
            modulus = item.get("n")
            exponent = item.get("e")
            if not isinstance(modulus, str) or not isinstance(exponent, str):
                continue
            try:
                n = int.from_bytes(self._b64url_bytes(modulus), "big")
                e = int.from_bytes(self._b64url_bytes(exponent), "big")
                if n.bit_length() < 2048 or e < 3:
                    continue
                candidates.append(rsa.RSAPublicNumbers(e, n).public_key())
            except (ValueError, TypeError, binascii.Error):
                continue
        return candidates

    @staticmethod
    def _b64url_bytes(value: str) -> bytes:
        if not value or any(
            char
            not in "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_"
            for char in value
        ):
            raise ValueError("Invalid base64url value.")
        return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))

    def validate_id_token(
        self,
        id_token: str,
        *,
        discovery: dict[str, Any],
        client_id: str,
        expected_nonce: str,
        require_nonce: bool = False,
    ) -> ValidatedIdToken:
        if (
            not isinstance(id_token, str)
            or not id_token
            or len(id_token) > _MAX_ID_TOKEN_LENGTH
        ):
            raise LinkedInOIDCError("id_token_invalid", "ID token is invalid.")
        parts = id_token.split(".")
        if len(parts) != 3:
            raise LinkedInOIDCError(
                "id_token_invalid",
                "ID token must have three segments.",
            )
        header_segment, payload_segment, signature_segment = parts
        header = _decode_json_object(header_segment, label="header")
        claims = _decode_json_object(payload_segment, label="payload")

        if header.get("alg") != "RS256":
            raise LinkedInOIDCError(
                "id_token_algorithm_invalid",
                "ID token must use RS256.",
            )
        if header.get("crit") is not None:
            raise LinkedInOIDCError(
                "id_token_invalid",
                "Unsupported critical ID token header.",
            )
        if header.get("b64") not in (None, True):
            raise LinkedInOIDCError(
                "id_token_invalid",
                "Unsupported encoded ID token payload.",
            )
        token_type = header.get("typ")
        if token_type is not None and token_type != "JWT":
            raise LinkedInOIDCError(
                "id_token_invalid",
                "ID token type is invalid.",
            )
        kid = header.get("kid")
        if not isinstance(kid, str) or not kid or len(kid) > 255:
            raise LinkedInOIDCError(
                "id_token_invalid",
                "ID token key identifier is missing.",
            )

        signing_input = f"{header_segment}.{payload_segment}".encode("ascii")
        signature = _decode_signature(signature_segment)
        candidates = self._candidate_public_keys(
            self.get_jwks(discovery),
            kid=kid,
        )
        verified = False
        for public_key in candidates:
            try:
                public_key.verify(
                    signature,
                    signing_input,
                    padding.PKCS1v15(),
                    hashes.SHA256(),
                )
                verified = True
                break
            except InvalidSignature:
                continue
        if not verified:
            # A key rotation may have happened since the cached JWKS.
            candidates = self._candidate_public_keys(
                self.get_jwks(discovery, force=True),
                kid=kid,
            )
            for public_key in candidates:
                try:
                    public_key.verify(
                        signature,
                        signing_input,
                        padding.PKCS1v15(),
                        hashes.SHA256(),
                    )
                    verified = True
                    break
                except InvalidSignature:
                    continue
        if not verified:
            raise LinkedInOIDCError(
                "id_token_signature_invalid",
                "ID token signature verification failed.",
            )

        issuer = claims.get("iss")
        if issuer != LINKEDIN_ISSUER or issuer != discovery.get("issuer"):
            raise LinkedInOIDCError(
                "id_token_issuer_invalid",
                "ID token issuer is invalid.",
            )

        audience = claims.get("aud")
        if isinstance(audience, str):
            audiences = [audience]
        elif isinstance(audience, list) and all(
            isinstance(item, str) for item in audience
        ):
            audiences = audience
        else:
            raise LinkedInOIDCError(
                "id_token_audience_invalid",
                "ID token audience is invalid.",
            )
        if client_id not in audiences:
            raise LinkedInOIDCError(
                "id_token_audience_invalid",
                "ID token audience does not include this application.",
            )
        authorized_party = claims.get("azp")
        if authorized_party is not None and authorized_party != client_id:
            raise LinkedInOIDCError(
                "id_token_audience_invalid",
                "ID token authorized party is invalid.",
            )
        if len(audiences) > 1 and authorized_party != client_id:
            raise LinkedInOIDCError(
                "id_token_audience_invalid",
                "Multiple ID token audiences require this application as azp.",
            )

        now = int(_utc_now().timestamp())
        expires_at = _numeric_claim(claims.get("exp"), name="exp")
        issued_at = _numeric_claim(claims.get("iat"), name="iat")
        if now >= expires_at + _CLOCK_SKEW_SECONDS:
            raise LinkedInOIDCError("id_token_expired", "ID token has expired.")
        if issued_at > now + _CLOCK_SKEW_SECONDS:
            raise LinkedInOIDCError(
                "id_token_issued_at_invalid",
                "ID token issued-at time is in the future.",
            )
        if issued_at < now - _MAX_ID_TOKEN_AGE_SECONDS:
            raise LinkedInOIDCError(
                "id_token_issued_at_invalid",
                "ID token is too old for a fresh authorization response.",
            )
        not_before = claims.get("nbf")
        if not_before is not None:
            not_before_value = _numeric_claim(not_before, name="nbf")
            if now + _CLOCK_SKEW_SECONDS < not_before_value:
                raise LinkedInOIDCError(
                    "id_token_not_yet_valid",
                    "ID token is not valid yet.",
                )

        subject = claims.get("sub")
        if (
            not isinstance(subject, str)
            or not subject
            or len(subject) > _MAX_SUBJECT_LENGTH
            or any(ord(char) < 33 or ord(char) == 127 for char in subject)
        ):
            raise LinkedInOIDCError(
                "id_token_subject_invalid",
                "ID token subject is invalid.",
            )

        nonce_present = "nonce" in claims
        if nonce_present:
            nonce = claims.get("nonce")
            if not isinstance(nonce, str) or not hmac.compare_digest(
                nonce,
                expected_nonce,
            ):
                raise LinkedInOIDCError(
                    "id_token_nonce_invalid",
                    "ID token nonce does not match this authorization request.",
                )
        elif require_nonce:
            raise LinkedInOIDCError(
                "id_token_nonce_missing",
                "ID token did not include the required nonce.",
            )

        # These claims are optional and are not stored or used for BD_Copilot
        # identity. Validate their types so malformed provider data is rejected.
        email = claims.get("email")
        if email is not None and (
            not isinstance(email, str)
            or len(email) > 320
            or any(ord(char) < 32 for char in email)
        ):
            raise LinkedInOIDCError(
                "id_token_invalid",
                "ID token email claim is invalid.",
            )
        if "email_verified" in claims and not isinstance(
            claims.get("email_verified"),
            bool,
        ):
            raise LinkedInOIDCError(
                "id_token_invalid",
                "ID token email_verified claim is invalid.",
            )

        return ValidatedIdToken(
            subject=subject,
            nonce_echoed=nonce_present,
            issued_at=issued_at,
            expires_at=expires_at,
        )

    def fetch_userinfo(
        self,
        access_token: str,
        *,
        userinfo_endpoint: str,
    ) -> dict[str, Any]:
        if not access_token:
            raise LinkedInOIDCError(
                "reauthorization_required",
                "The LinkedIn access token is missing.",
            )
        status_code, payload = self._http_get_json(
            userinfo_endpoint,
            max_bytes=_MAX_PROVIDER_RESPONSE_BYTES,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if status_code in {401, 403}:
            raise LinkedInOIDCError(
                "reauthorization_required",
                "LinkedIn rejected the stored access token. Reauthorize the connection.",
                provider_status=status_code,
            )
        if status_code == 429:
            raise LinkedInOIDCError(
                "rate_limited",
                "LinkedIn rate-limited the profile request. Try again later.",
                provider_status=status_code,
            )
        if status_code != 200 or payload is None:
            raise LinkedInOIDCError(
                "provider_unavailable",
                "LinkedIn userinfo is unavailable right now.",
                provider_status=status_code,
            )

        subject = _optional_text(
            payload.get("sub"),
            field="subject",
            max_length=_MAX_SUBJECT_LENGTH,
        )
        if subject is None:
            raise LinkedInOIDCError(
                "provider_response_invalid",
                "LinkedIn userinfo did not include a subject.",
            )

        email_verified = payload.get("email_verified")
        if email_verified is not None and not isinstance(email_verified, bool):
            raise LinkedInOIDCError(
                "provider_response_invalid",
                "LinkedIn email_verified is invalid.",
            )

        return {
            "sub": subject,
            "name": _optional_text(payload.get("name"), field="name", max_length=255),
            "given_name": _optional_text(
                payload.get("given_name"),
                field="given_name",
                max_length=255,
            ),
            "family_name": _optional_text(
                payload.get("family_name"),
                field="family_name",
                max_length=255,
            ),
            "email": _optional_text(
                payload.get("email"),
                field="email",
                max_length=320,
            ),
            "email_verified": email_verified,
            "locale": _optional_text(
                payload.get("locale"),
                field="locale",
                max_length=40,
            ),
            "picture": _optional_https_url(
                payload.get("picture"),
                field="picture",
            ),
        }
