"""
Enrichment helpers — pure functions that produce mock enrichment data.

Design contract
---------------
Each helper accepts optional *hint* values already present on the lead so
the mock data can be made contextually consistent (e.g. buying signals for a
SaaS company differ from those for a Retail company).

When you integrate a real provider (Clearbit, Apollo, LinkedIn) swap out the
body of each helper while keeping the function signatures and return types
identical — callers in EnrichmentService will require zero changes.
"""
import random
from typing import Optional


# ── Industry ──────────────────────────────────────────────────────────────────

_INDUSTRIES = [
    "SaaS",
    "FinTech",
    "HealthTech",
    "E-commerce",
    "EdTech",
    "Cybersecurity",
    "MarTech",
    "HR Tech",
    "Logistics & Supply Chain",
    "Real Estate Tech",
    "Media & Entertainment",
    "Manufacturing",
    "Retail",
    "Consulting",
    "Legal Tech",
]

def get_industry(hint: Optional[str] = None) -> str:
    """
    Return an industry string.

    Args:
        hint: If the lead already has an industry value, it is returned as-is.
              Pass ``None`` to generate a mock value.

    Returns:
        Industry name string.
    """
    if hint:
        return hint
    return random.choice(_INDUSTRIES)


# ── Company size ──────────────────────────────────────────────────────────────

_COMPANY_SIZES = [
    "1-10",
    "11-50",
    "51-200",
    "201-500",
    "501-1000",
    "1000+",
]

def get_company_size(hint: Optional[str] = None) -> str:
    """
    Return a company-size band string.

    Args:
        hint: Existing value on the lead; returned unchanged if provided.

    Returns:
        One of: ``"1-10"``, ``"11-50"``, ``"51-200"``, ``"201-500"``,
        ``"501-1000"``, ``"1000+"``.
    """
    if hint:
        return hint
    return random.choice(_COMPANY_SIZES)


# ── Buying signals ────────────────────────────────────────────────────────────

_ALL_BUYING_SIGNALS: list[str] = [
    "Visited Pricing Page",
    "Requested Demo",
    "Downloaded Whitepaper",
    "Started Free Trial",
    "Opened 3+ Emails",
    "Attended Webinar",
    "Viewed Case Studies",
    "Clicked ROI Calculator",
    "Submitted Contact Form",
    "Followed on LinkedIn",
    "Engaged with LinkedIn Ad",
    "Searched for Competitor Comparison",
    "Multiple Stakeholders Involved",
    "Repeated Site Visits",
    "Asked About Integrations",
]

# Signals that are especially relevant for certain industries
_INDUSTRY_SIGNAL_BIAS: dict[str, list[str]] = {
    "SaaS": ["Started Free Trial", "Asked About Integrations", "Clicked ROI Calculator"],
    "FinTech": ["Downloaded Whitepaper", "Attended Webinar", "Multiple Stakeholders Involved"],
    "HealthTech": ["Requested Demo", "Downloaded Whitepaper", "Submitted Contact Form"],
    "E-commerce": ["Visited Pricing Page", "Repeated Site Visits", "Engaged with LinkedIn Ad"],
}

def get_buying_signals(
    industry: Optional[str] = None,
    hint: Optional[list[str]] = None,
    min_signals: int = 1,
    max_signals: int = 4,
) -> list[str]:
    """
    Return a list of buying-signal strings.

    Args:
        industry:    Used to bias signal selection toward industry-relevant
                     signals.  Ignored when *hint* is provided.
        hint:        Existing signals already stored on the lead.  If the list
                     is non-empty it is returned unchanged.
        min_signals: Minimum number of signals to generate (default 1).
        max_signals: Maximum number of signals to generate (default 4).

    Returns:
        List of buying-signal strings.
    """
    if hint:
        return hint

    pool = list(_ALL_BUYING_SIGNALS)

    # Bias: weight industry-specific signals by adding them twice to the pool
    if industry and industry in _INDUSTRY_SIGNAL_BIAS:
        pool = pool + _INDUSTRY_SIGNAL_BIAS[industry]

    count = random.randint(min_signals, max_signals)
    # random.sample handles deduplication automatically
    return random.sample(pool, k=min(count, len(pool)))
