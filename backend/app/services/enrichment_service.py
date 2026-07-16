"""
EnrichmentService
-----------------
Enriches a Lead with company context and buying-signal data before the lead
is passed to the AI qualification agent.

Current implementation uses structured mock data so the rest of the pipeline
can be built and tested without external API credentials.

Replacing with a real provider
-------------------------------
Implement the ``EnrichmentProvider`` protocol (or subclass ``BaseEnrichmentProvider``)
and pass your provider instance when constructing ``EnrichmentService``:

    class ClearbitProvider(BaseEnrichmentProvider):
        def fetch_company_data(self, domain: str) -> dict: ...
        def fetch_person_data(self, email: str) -> dict: ...

    svc = EnrichmentService(provider=ClearbitProvider(api_key=...))

Supported future providers:
  - Clearbit  (https://clearbit.com/docs)
  - Apollo.io (https://apolloio.github.io/apollo-api-docs/)
  - LinkedIn  (https://docs.microsoft.com/en-us/linkedin/)
"""
from __future__ import annotations

import logging
from typing import Any, Optional, Protocol, runtime_checkable

from app.models.lead import Lead
from app.services.enrichment_helpers import (
    get_buying_signals,
    get_company_size,
    get_industry,
)

logger = logging.getLogger(__name__)


# ── Provider protocol — swap this to plug in a real API ───────────────────────

@runtime_checkable
class BaseEnrichmentProvider(Protocol):
    """
    Minimal interface every external enrichment provider must satisfy.

    Both methods should return a dict with whatever data the provider
    exposes.  Missing keys are silently ignored by EnrichmentService.
    """

    def fetch_company_data(self, domain: str) -> dict[str, Any]:
        """Fetch firmographic data by website domain."""
        ...

    def fetch_person_data(self, email: str) -> dict[str, Any]:
        """Fetch contact / role data by email address."""
        ...


class MockProvider:
    """
    Drop-in provider that returns empty dicts so EnrichmentService falls
    back entirely to its local helper functions.

    Replace this with ClearbitProvider, ApolloProvider, etc. in production.
    """

    def fetch_company_data(self, domain: str) -> dict[str, Any]:  # noqa: ARG002
        return {}

    def fetch_person_data(self, email: str) -> dict[str, Any]:  # noqa: ARG002
        return {}


# ── EnrichedLead return type ──────────────────────────────────────────────────

class EnrichedLead:
    """
    Structured result returned by ``EnrichmentService.enrich_lead``.

    Attributes mirror the fields that will be persisted back to the Lead row
    and/or forwarded to the AI qualification agent.
    """

    def __init__(
        self,
        industry: str,
        company_size: str,
        role: str,
        buying_signals: list[str],
    ) -> None:
        self.industry = industry
        self.company_size = company_size
        self.role = role
        self.buying_signals = buying_signals

    def to_dict(self) -> dict[str, Any]:
        """Return a plain dict suitable for JSON serialisation."""
        return {
            "industry": self.industry,
            "company_size": self.company_size,
            "role": self.role,
            "buying_signals": self.buying_signals,
        }

    def __repr__(self) -> str:  # pragma: no cover
        return (
            f"EnrichedLead(industry={self.industry!r}, "
            f"company_size={self.company_size!r}, role={self.role!r}, "
            f"buying_signals={self.buying_signals!r})"
        )


# ── Service ───────────────────────────────────────────────────────────────────

class EnrichmentService:
    """
    Enriches a Lead instance with firmographic and intent data.

    Args:
        provider: An object satisfying ``BaseEnrichmentProvider``.
                  Defaults to ``MockProvider`` (no external calls).

    Example::

        svc = EnrichmentService()
        result = svc.enrich_lead(lead)
        print(result.to_dict())
    """

    def __init__(self, provider: Optional[BaseEnrichmentProvider] = None) -> None:
        self._provider: BaseEnrichmentProvider = provider or MockProvider()

    # ── Public API ────────────────────────────────────────────────────────────

    def enrich_lead(self, lead: Lead) -> EnrichedLead:
        """
        Produce enriched data for *lead*.

        Priority order for each field:
        1. Value already stored on the Lead record (always preserved).
        2. Value returned by the external provider (if configured).
        3. Mock / generated fallback via helper functions.

        No database writes are performed — the caller decides whether and
        how to persist the returned data.

        Args:
            lead: The SQLAlchemy Lead instance to enrich.

        Returns:
            An :class:`EnrichedLead` instance.
        """
        logger.debug("Enriching lead id=%s name=%r", lead.id, lead.name)

        # ── Step 1: fetch provider data (no-op with MockProvider) ─────────────
        provider_company: dict[str, Any] = {}
        provider_person: dict[str, Any] = {}

        if lead.email:
            try:
                provider_person = self._provider.fetch_person_data(lead.email)
            except Exception:  # noqa: BLE001
                logger.warning("Provider.fetch_person_data failed for lead %s", lead.id)

        website = getattr(lead, "website", None) or _domain_from_email(lead.email)
        if website:
            try:
                provider_company = self._provider.fetch_company_data(website)
            except Exception:  # noqa: BLE001
                logger.warning("Provider.fetch_company_data failed for lead %s", lead.id)

        # ── Step 2: resolve each field using priority order ───────────────────
        industry = _resolve(
            lead_value=lead.industry,
            provider_value=provider_company.get("industry"),
            fallback=get_industry,
        )

        company_size = _resolve(
            lead_value=lead.company_size,
            provider_value=provider_company.get("company_size"),
            fallback=get_company_size,
        )

        role = _resolve(
            lead_value=lead.job_title,
            provider_value=provider_person.get("title"),
            fallback=lambda: _mock_role(industry),
        )

        # buying_signals is stored as a dict or list on the model;
        # normalise to list[str] before passing to the helper.
        existing_signals = _normalise_signals(lead.buying_signals)
        buying_signals = get_buying_signals(industry=industry, hint=existing_signals or None)

        enriched = EnrichedLead(
            industry=industry,
            company_size=company_size,
            role=role,
            buying_signals=buying_signals,
        )
        logger.debug("Enrichment result for lead %s: %s", lead.id, enriched.to_dict())
        return enriched


# ── Private helpers ───────────────────────────────────────────────────────────

def _resolve(
    lead_value: Optional[str],
    provider_value: Optional[str],
    fallback,
) -> str:
    """Return the first non-empty value from: lead → provider → fallback."""
    if lead_value and lead_value.strip():
        return lead_value.strip()
    if provider_value and provider_value.strip():
        return provider_value.strip()
    return fallback()


def _domain_from_email(email: Optional[str]) -> Optional[str]:
    """Extract ``example.com`` from ``user@example.com``."""
    if email and "@" in email:
        return email.split("@", 1)[1]
    return None


def _normalise_signals(raw: Any) -> list[str]:
    """
    Coerce buying_signals from whatever shape is stored on the Lead to list[str].

    The model stores it as a JSON column which can be:
      - None
      - list[str]  → {"visited_pricing": true}  stored as a list
      - dict       → keys are treated as signal names
    """
    if raw is None:
        return []
    if isinstance(raw, list):
        return [str(s) for s in raw if s]
    if isinstance(raw, dict):
        return [k for k, v in raw.items() if v]
    return []


# Realistic role mock per industry so AI prompts feel grounded
_INDUSTRY_ROLES: dict[str, list[str]] = {
    "SaaS": ["VP of Engineering", "CTO", "Product Manager", "Engineering Manager", "Head of Growth"],
    "FinTech": ["CFO", "Head of Compliance", "Director of Finance", "VP of Product"],
    "HealthTech": ["Chief Medical Officer", "VP of Clinical Operations", "Director of IT"],
    "E-commerce": ["Head of Digital Marketing", "Director of E-commerce", "Growth Lead"],
    "EdTech": ["Chief Academic Officer", "VP of Product", "Director of Curriculum"],
    "Cybersecurity": ["CISO", "Head of Security", "VP of Information Security"],
}

_DEFAULT_ROLES = [
    "CEO", "COO", "Director of Operations", "VP of Sales",
    "Head of Partnerships", "Business Development Manager",
]

def _mock_role(industry: Optional[str] = None) -> str:
    import random  # noqa: PLC0415
    roles = _INDUSTRY_ROLES.get(industry or "", _DEFAULT_ROLES) if industry else _DEFAULT_ROLES
    return random.choice(roles)
