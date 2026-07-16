"""
Unit tests for EnrichmentService and enrichment helpers.

Run from the backend/ directory:
    pytest tests/test_enrichment_service.py -v

No database, no network calls — everything is tested in isolation using
simple mock Lead objects.
"""
import uuid
from typing import Any
from unittest.mock import MagicMock

import pytest

from app.services.enrichment_helpers import (
    get_buying_signals,
    get_company_size,
    get_industry,
)
from app.services.enrichment_service import (
    EnrichedLead,
    EnrichmentService,
    MockProvider,
    _domain_from_email,
    _normalise_signals,
)


# ── Fixtures ──────────────────────────────────────────────────────────────────

def make_lead(**kwargs) -> MagicMock:
    """
    Create a minimal mock Lead object with sensible defaults.
    Override any attribute by passing it as a keyword argument.
    """
    defaults = dict(
        id=uuid.uuid4(),
        name="Jane Smith",
        email="jane@acmecorp.com",
        job_title=None,
        industry=None,
        company_size=None,
        company="Acme Corp",
        buying_signals=None,
    )
    defaults.update(kwargs)
    lead = MagicMock()
    for key, value in defaults.items():
        setattr(lead, key, value)
    return lead


# ═══════════════════════════════════════════════════════════════════════════════
# Helper: get_industry
# ═══════════════════════════════════════════════════════════════════════════════

class TestGetIndustry:
    def test_returns_hint_unchanged(self):
        assert get_industry(hint="FinTech") == "FinTech"

    def test_returns_hint_with_spaces(self):
        assert get_industry(hint="HR Tech") == "HR Tech"

    def test_generates_value_when_no_hint(self):
        result = get_industry(hint=None)
        assert isinstance(result, str)
        assert len(result) > 0

    def test_generated_value_is_from_known_list(self):
        from app.services.enrichment_helpers import _INDUSTRIES
        for _ in range(20):
            assert get_industry() in _INDUSTRIES

    def test_empty_string_hint_treated_as_missing(self):
        # An empty string is falsy; should fall back to generating a value
        result = get_industry(hint="")
        assert isinstance(result, str)
        assert len(result) > 0


# ═══════════════════════════════════════════════════════════════════════════════
# Helper: get_company_size
# ═══════════════════════════════════════════════════════════════════════════════

class TestGetCompanySize:
    _VALID_SIZES = {"1-10", "11-50", "51-200", "201-500", "501-1000", "1000+"}

    def test_returns_hint_unchanged(self):
        assert get_company_size(hint="201-500") == "201-500"

    def test_generates_value_when_no_hint(self):
        result = get_company_size(hint=None)
        assert result in self._VALID_SIZES

    def test_generated_value_always_valid(self):
        for _ in range(30):
            assert get_company_size() in self._VALID_SIZES

    def test_empty_string_hint_falls_back(self):
        result = get_company_size(hint="")
        assert result in self._VALID_SIZES


# ═══════════════════════════════════════════════════════════════════════════════
# Helper: get_buying_signals
# ═══════════════════════════════════════════════════════════════════════════════

class TestGetBuyingSignals:
    def test_returns_hint_when_provided(self):
        existing = ["Visited Pricing Page", "Requested Demo"]
        result = get_buying_signals(hint=existing)
        assert result == existing

    def test_returns_list_when_no_hint(self):
        result = get_buying_signals()
        assert isinstance(result, list)
        assert len(result) >= 1

    def test_min_signals_respected(self):
        for _ in range(20):
            result = get_buying_signals(min_signals=2, max_signals=4)
            assert len(result) >= 2

    def test_max_signals_respected(self):
        for _ in range(20):
            result = get_buying_signals(min_signals=1, max_signals=3)
            assert len(result) <= 3

    def test_no_duplicate_signals(self):
        for _ in range(20):
            result = get_buying_signals(min_signals=3, max_signals=6)
            assert len(result) == len(set(result))

    def test_industry_bias_includes_relevant_signals(self):
        """SaaS-biased pool should be able to produce SaaS-specific signals."""
        from app.services.enrichment_helpers import _INDUSTRY_SIGNAL_BIAS

        saas_signals = set(_INDUSTRY_SIGNAL_BIAS["SaaS"])
        found_at_least_once = False
        for _ in range(50):
            result = get_buying_signals(industry="SaaS", min_signals=3, max_signals=5)
            if saas_signals.intersection(result):
                found_at_least_once = True
                break
        assert found_at_least_once, "Expected at least one SaaS-specific signal in 50 attempts"

    def test_unknown_industry_still_returns_signals(self):
        result = get_buying_signals(industry="UnknownIndustryXYZ")
        assert isinstance(result, list)
        assert len(result) >= 1

    def test_empty_list_hint_generates_new_signals(self):
        # An empty list is falsy; should fall through to generation
        result = get_buying_signals(hint=[])
        assert isinstance(result, list)
        assert len(result) >= 1


# ═══════════════════════════════════════════════════════════════════════════════
# Private helpers
# ═══════════════════════════════════════════════════════════════════════════════

class TestDomainFromEmail:
    def test_standard_email(self):
        assert _domain_from_email("user@example.com") == "example.com"

    def test_subdomain_email(self):
        assert _domain_from_email("user@mail.company.io") == "mail.company.io"

    def test_none_returns_none(self):
        assert _domain_from_email(None) is None

    def test_no_at_sign_returns_none(self):
        assert _domain_from_email("notanemail") is None


class TestNormaliseSignals:
    def test_none_returns_empty_list(self):
        assert _normalise_signals(None) == []

    def test_list_of_strings_passthrough(self):
        signals = ["Visited Pricing Page", "Requested Demo"]
        assert _normalise_signals(signals) == signals

    def test_dict_truthy_values_become_keys(self):
        raw = {"Visited Pricing Page": True, "Requested Demo": False, "Downloaded Whitepaper": True}
        result = _normalise_signals(raw)
        assert "Visited Pricing Page" in result
        assert "Downloaded Whitepaper" in result
        assert "Requested Demo" not in result

    def test_empty_list(self):
        assert _normalise_signals([]) == []

    def test_empty_dict(self):
        assert _normalise_signals({}) == []

    def test_list_filters_falsy_entries(self):
        result = _normalise_signals(["Signal A", "", None, "Signal B"])
        assert result == ["Signal A", "Signal B"]


# ═══════════════════════════════════════════════════════════════════════════════
# EnrichmentService
# ═══════════════════════════════════════════════════════════════════════════════

class TestEnrichmentService:
    """Tests for EnrichmentService.enrich_lead()."""

    def test_returns_enriched_lead_instance(self):
        svc = EnrichmentService()
        lead = make_lead()
        result = svc.enrich_lead(lead)
        assert isinstance(result, EnrichedLead)

    def test_to_dict_has_required_keys(self):
        svc = EnrichmentService()
        result = svc.enrich_lead(make_lead()).to_dict()
        assert set(result.keys()) == {"industry", "company_size", "role", "buying_signals"}

    def test_existing_industry_preserved(self):
        svc = EnrichmentService()
        lead = make_lead(industry="FinTech")
        result = svc.enrich_lead(lead)
        assert result.industry == "FinTech"

    def test_existing_company_size_preserved(self):
        svc = EnrichmentService()
        lead = make_lead(company_size="51-200")
        result = svc.enrich_lead(lead)
        assert result.company_size == "51-200"

    def test_existing_job_title_preserved(self):
        svc = EnrichmentService()
        lead = make_lead(job_title="Head of Growth")
        result = svc.enrich_lead(lead)
        assert result.role == "Head of Growth"

    def test_existing_buying_signals_preserved(self):
        svc = EnrichmentService()
        signals = ["Visited Pricing Page", "Started Free Trial"]
        lead = make_lead(buying_signals=signals)
        result = svc.enrich_lead(lead)
        assert result.buying_signals == signals

    def test_missing_fields_are_filled(self):
        """All None fields should be filled with non-empty mock data."""
        svc = EnrichmentService()
        lead = make_lead(industry=None, company_size=None, job_title=None, buying_signals=None)
        result = svc.enrich_lead(lead)
        assert result.industry
        assert result.company_size
        assert result.role
        assert isinstance(result.buying_signals, list)
        assert len(result.buying_signals) >= 1

    def test_buying_signals_is_list_of_strings(self):
        svc = EnrichmentService()
        result = svc.enrich_lead(make_lead())
        assert all(isinstance(s, str) for s in result.buying_signals)

    def test_lead_without_email_still_enriched(self):
        svc = EnrichmentService()
        lead = make_lead(email=None)
        result = svc.enrich_lead(lead)
        assert isinstance(result, EnrichedLead)

    def test_provider_value_used_when_lead_field_empty(self):
        """Provider data fills in gaps when the lead has no value."""
        provider = MagicMock(spec=MockProvider)
        provider.fetch_company_data.return_value = {"industry": "Cybersecurity", "company_size": "1000+"}
        provider.fetch_person_data.return_value = {"title": "CISO"}

        svc = EnrichmentService(provider=provider)
        lead = make_lead(industry=None, company_size=None, job_title=None)
        result = svc.enrich_lead(lead)

        assert result.industry == "Cybersecurity"
        assert result.company_size == "1000+"
        assert result.role == "CISO"

    def test_lead_value_takes_priority_over_provider(self):
        """Lead's own field wins over provider data."""
        provider = MagicMock(spec=MockProvider)
        provider.fetch_company_data.return_value = {"industry": "Cybersecurity"}
        provider.fetch_person_data.return_value = {}

        svc = EnrichmentService(provider=provider)
        lead = make_lead(industry="SaaS")  # lead already has a value
        result = svc.enrich_lead(lead)

        assert result.industry == "SaaS"

    def test_provider_exception_is_swallowed(self):
        """A crashing provider must not break the enrichment pipeline."""
        provider = MagicMock(spec=MockProvider)
        provider.fetch_company_data.side_effect = RuntimeError("API timeout")
        provider.fetch_person_data.side_effect = RuntimeError("API timeout")

        svc = EnrichmentService(provider=provider)
        lead = make_lead()
        # Should not raise — falls back to mock helpers
        result = svc.enrich_lead(lead)
        assert isinstance(result, EnrichedLead)

    def test_dict_buying_signals_on_lead_normalised(self):
        """buying_signals stored as a dict (JSON column) is normalised correctly."""
        svc = EnrichmentService()
        lead = make_lead(buying_signals={"Visited Pricing Page": True, "Requested Demo": False})
        result = svc.enrich_lead(lead)
        # Only truthy-valued keys should appear
        assert "Visited Pricing Page" in result.buying_signals
        assert "Requested Demo" not in result.buying_signals

    def test_mock_provider_makes_no_calls(self):
        """MockProvider returns empty dicts — verifies the default behaviour."""
        provider = MockProvider()
        assert provider.fetch_company_data("example.com") == {}
        assert provider.fetch_person_data("user@example.com") == {}
