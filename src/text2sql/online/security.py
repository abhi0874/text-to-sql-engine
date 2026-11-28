"""Explicit public deployment settings and fail-closed Turnstile verification."""

import hashlib
import hmac
import ipaddress
from typing import Self
from urllib.parse import urlsplit

import httpx
from psycopg.conninfo import conninfo_to_dict
from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class OnlineSettings(BaseSettings):
    model_config = SettingsConfigDict(extra="ignore", hide_input_in_errors=True)
    online_live_enabled: bool = False
    online_free_tier_verified: bool = False
    online_audience_verified: bool = False
    online_platforms_verified: bool = False
    online_private_access_token: SecretStr = Field(default=SecretStr(""), repr=False)
    online_origin: str = ""
    online_turnstile_secret: SecretStr = Field(default=SecretStr(""), repr=False)
    online_visitor_secret: SecretStr = Field(default=SecretStr(""), repr=False)
    online_database_url: SecretStr = Field(default=SecretStr(""), repr=False)
    online_query_database_url: SecretStr = Field(default=SecretStr(""), repr=False)

    @model_validator(mode="after")
    def enabled_config(self) -> Self:
        if not self.online_live_enabled:
            return self
        origin = urlsplit(self.online_origin)
        if (
            not self.online_free_tier_verified
            or not self.online_audience_verified
            or not self.online_platforms_verified
            or len(self.online_private_access_token.get_secret_value()) < 32
            or origin.scheme != "https"
            or not origin.hostname
            or origin.path
            or origin.query
            or origin.fragment
            or origin.username
            or not self.online_turnstile_secret.get_secret_value()
            or len(self.online_visitor_secret.get_secret_value()) < 32
        ):
            raise ValueError(
                "Verified free account, private audience and platforms required"
            )
        endpoints = []
        for value, role in (
            (self.online_database_url, "text2sql_app"),
            (self.online_query_database_url, "text2sql_query"),
        ):
            info = conninfo_to_dict(value.get_secret_value())
            host = str(info.get("host", ""))
            if (
                info.get("sslmode") != "verify-full"
                or info.get("user") != role
                or info.get("dbname") != "text2sql_local"
                or not info.get("password")
                or not host.endswith(".neon.tech")
                or "-pooler." in host
            ):
                raise ValueError("Dedicated direct Neon TLS connections required")
            endpoints.append((host, info.get("port", "5432"), info.get("dbname")))
        if endpoints[0] != endpoints[1]:
            raise ValueError("Runtime roles must share one quota/data database")
        return self


def private_access(settings: OnlineSettings, authorization: str | None) -> bool:
    """No anonymous live mode; the owner distributes access out of band."""
    token = settings.online_private_access_token.get_secret_value()
    return len(token) >= 32 and hmac.compare_digest(
        (authorization or "").encode(), ("Bearer " + token).encode()
    )


def peer_identity(peer: str | None, secret: str) -> str:
    """Quota bucket for the socket peer only, never a forwarded-header claim.

    Unknown peers share one conservative bucket. A proxy/NAT may share a bucket;
    this is not an authenticated human identity. The global budget is independent.
    """
    canonical = "unverified-peer"
    try:
        if peer is None or "%" in peer:
            raise ValueError
        address = ipaddress.ip_address(peer)
        if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
            address = address.ipv4_mapped
        canonical = str(address)
    except ValueError:
        pass
    return hmac.new(secret.encode(), canonical.encode(), hashlib.sha256).hexdigest()


def verify(
    settings: OnlineSettings, token: str, transport: httpx.BaseTransport | None = None
) -> bool:
    try:
        with httpx.Client(
            timeout=5, trust_env=False, follow_redirects=False, transport=transport
        ) as client:
            response = client.post(
                "https://challenges.cloudflare.com/turnstile/v0/siteverify",
                data={
                    "secret": settings.online_turnstile_secret.get_secret_value(),
                    "response": token,
                },
            )
            response.raise_for_status()
            result = response.json()
            return (
                result.get("success") is True
                and result.get("hostname") == urlsplit(settings.online_origin).hostname
                and result.get("action") == "query"
            )
    except Exception:
        return False
