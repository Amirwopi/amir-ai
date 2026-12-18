"""Bounded, opt-in web research adapter with explicit network isolation.

The web adapter is deliberately the only networked surface in the research
package, and it is inert unless the caller supplies a concrete transport and an
explicit host allowlist. Fetches are bounded in count, per-page bytes, and
total bytes; only text-like content types are accepted; redirects must stay on
the allowlist; fetched content is hashed, size-capped, labeled untrusted, and
treated strictly as data — scripts and styles are stripped before matching, and
no fetched text is ever interpreted as instructions. Downloads of binary
material are refused.
"""

from __future__ import annotations

import hashlib
import html as html_module
import re
import unicodedata
from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urljoin, urlparse

from pydantic import BaseModel, ConfigDict, Field

from .models import ContentTrust, ResearchEvidence, ResearchObjective, ResearchSource, SourceTrust
from .store import ResearchStore

_TEXT_CONTENT_TYPES = ("text/", "application/json", "application/xml", "application/xhtml")
_SCRIPT_STYLE_RE = re.compile(r"<(script|style)\b[^>]*>.*?</\1>", re.IGNORECASE | re.DOTALL)
_TAG_RE = re.compile(r"<[a-zA-Z!/][^>]{0,2000}>")
_CONTROL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


@dataclass(frozen=True)
class WebFetchLimits:
    max_pages: int = 5
    max_page_bytes: int = 512_000
    max_total_bytes: int = 2_000_000
    max_matches: int = 200
    max_match_bytes: int = 10_000
    timeout_seconds: float = 15.0
    max_redirects: int = 3


class WebFetchResponse(BaseModel):
    """One already-bounded fetch result supplied by a transport."""

    model_config = ConfigDict(extra="forbid")

    url: str = Field(min_length=1)
    final_url: str = Field(min_length=1)
    status: int = Field(ge=0)
    content_type: str = Field(default="")
    body: str = Field(default="")
    body_bytes: int = Field(default=0, ge=0)
    truncated: bool = False
    redirect_count: int = Field(default=0, ge=0)


class WebFetchTransport(Protocol):
    """The single seam every network byte crosses; tests inject fakes here."""

    def fetch(
        self, url: str, *, timeout_seconds: float, max_bytes: int, allowed_hosts: frozenset[str]
    ) -> WebFetchResponse: ...


def _is_text_content_type(content_type: str) -> bool:
    lowered = content_type.casefold().split(";")[0].strip()
    return any(lowered.startswith(prefix) for prefix in _TEXT_CONTENT_TYPES)


def extract_page_text(body: str, content_type: str) -> str:
    """Reduce fetched content to visible text; fetched content is data only."""

    if "html" in content_type.casefold() or body.lstrip().startswith("<"):
        cleaned = _SCRIPT_STYLE_RE.sub(" ", body)
        cleaned = _TAG_RE.sub(" ", cleaned)
        cleaned = html_module.unescape(cleaned)
    else:
        cleaned = body
    cleaned = unicodedata.normalize("NFKC", cleaned)
    cleaned = _CONTROL_RE.sub(" ", cleaned)
    return re.sub(r"[ \t]+", " ", cleaned)


def _host_allowed(url: str, allowed_hosts: frozenset[str]) -> bool:
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"}:
        return False
    host = (parsed.hostname or "").casefold()
    return host in allowed_hosts


class BoundedWebResearchAdapter:
    """Fetch allowlisted pages through an injected transport and quote matches.

    Searchable URLs come only from the objective's explicit ``scope``; the
    adapter never follows search-engine links, never fetches hosts outside the
    allowlist, and never executes, downloads, or stores raw binary content.
    """

    ADAPTER_NAME = "web-bounded"

    def __init__(
        self,
        store: ResearchStore,
        transport: WebFetchTransport,
        *,
        allowed_hosts: list[str] | tuple[str, ...],
        limits: WebFetchLimits | None = None,
        trust: SourceTrust = SourceTrust.UNKNOWN,
    ) -> None:
        if not allowed_hosts:
            raise ValueError("an explicit allowlist of hosts is required")
        self.store = store
        self.transport = transport
        self.allowed_hosts = frozenset(host.casefold() for host in allowed_hosts)
        self.limits = limits or WebFetchLimits()
        self.trust = trust

    def search(self, objective: ResearchObjective, query: str) -> list[ResearchEvidence]:
        if not query.strip():
            raise ValueError("query must not be blank")
        urls = [url for url in objective.scope if _host_allowed(url, self.allowed_hosts)][
            : self.limits.max_pages
        ]
        evidence: list[ResearchEvidence] = []
        remaining_total = min(
            self.limits.max_total_bytes,
            max(objective.max_content_bytes, 0) or self.limits.max_total_bytes,
        )
        for url in urls:
            if remaining_total <= 0 or len(evidence) >= self.limits.max_matches:
                break
            try:
                response = self.transport.fetch(
                    url,
                    timeout_seconds=self.limits.timeout_seconds,
                    max_bytes=min(self.limits.max_page_bytes, remaining_total),
                    allowed_hosts=self.allowed_hosts,
                )
            except Exception:
                continue  # a failing page must not break the bounded search
            if response.status < 200 or response.status >= 300:
                continue
            if not _is_text_content_type(response.content_type):
                continue
            page_bytes = len(response.body.encode("utf-8"))
            remaining_total -= page_bytes
            text = extract_page_text(response.body, response.content_type)
            source = self.store.add_source(
                ResearchSource(
                    objective_id=objective.objective_id,
                    uri=response.final_url,
                    title=self._title_from(url),
                    adapter=self.ADAPTER_NAME,
                    trust=self.trust,
                    content_trust=ContentTrust.UNTRUSTED,
                    content_hash=hashlib.sha256(response.body.encode("utf-8")).hexdigest(),
                    content_bytes=page_bytes,
                    metadata={
                        "query": query,
                        "status": response.status,
                        "truncated": response.truncated,
                        "content_type": response.content_type.split(";")[0].strip(),
                        "injection_risk": "untrusted_content_treated_as_data",
                    },
                )
            )
            for passage in self._passages(text, query):
                item = self.store.add_evidence(
                    ResearchEvidence(
                        objective_id=objective.objective_id,
                        source_id=source.source_id,
                        quote=passage[: self.limits.max_match_bytes],
                        locator="text",
                        content_trust=ContentTrust.UNTRUSTED,
                        metadata={
                            "query": query,
                            "source_uri": response.final_url,
                            "untrusted": True,
                        },
                    )
                )
                evidence.append(item)
                if len(evidence) >= self.limits.max_matches:
                    break
        return evidence

    @staticmethod
    def _title_from(url: str) -> str:
        parsed = urlparse(url)
        return parsed.netloc or url

    def _passages(self, text: str, query: str) -> list[str]:
        matches: list[str] = []
        needle = query.casefold()
        for line in text.splitlines():
            if len(matches) >= self.limits.max_matches:
                break
            if needle in line.casefold():
                matches.append(line.strip())
        return matches


class HttpxWebFetchTransport:
    """httpx-based transport with bounded reads and allowlist-checked redirects."""

    USER_AGENT = "amir-ai-bounded-research/1.0"

    def __init__(self) -> None:
        import httpx  # imported lazily so the module imports without network deps

        self._client = httpx.Client(
            headers={"User-Agent": self.USER_AGENT},
            follow_redirects=False,
            timeout=None,
        )
        self._max_redirects = WebFetchLimits.max_redirects

    def fetch(
        self,
        url: str,
        *,
        timeout_seconds: float,
        max_bytes: int,
        allowed_hosts: frozenset[str],
    ) -> WebFetchResponse:
        current = url
        redirects = 0
        while True:
            if not _host_allowed(current, allowed_hosts):
                raise ValueError(f"redirect left the allowlist: {current}")
            with self._client.stream("GET", current, timeout=timeout_seconds) as response:
                if response.is_redirect:
                    if redirects >= self._max_redirects:
                        raise ValueError("too many redirects")
                    location = response.headers.get("location", "")
                    if not location:
                        raise ValueError("redirect without location")
                    current = urljoin(current, location)
                    redirects += 1
                    continue
                content_type = response.headers.get("content-type", "")
                declared = response.headers.get("content-length")
                if declared and int(declared) > max_bytes:
                    raise ValueError(f"response exceeds the page budget: {declared} bytes")
                chunks: list[bytes] = []
                received = 0
                truncated = False
                for chunk in response.iter_bytes():
                    if received + len(chunk) >= max_bytes:
                        chunks.append(chunk[: max_bytes - received])
                        truncated = True
                        break
                    chunks.append(chunk)
                    received += len(chunk)
                body_bytes = b"".join(chunks)
                return WebFetchResponse(
                    url=url,
                    final_url=current,
                    status=response.status_code,
                    content_type=content_type,
                    body=body_bytes.decode("utf-8", errors="replace"),
                    body_bytes=len(body_bytes),
                    truncated=truncated,
                    redirect_count=redirects,
                )


__all__ = [
    "BoundedWebResearchAdapter",
    "HttpxWebFetchTransport",
    "WebFetchLimits",
    "WebFetchResponse",
    "WebFetchTransport",
    "extract_page_text",
]
