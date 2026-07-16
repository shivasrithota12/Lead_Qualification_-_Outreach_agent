"""
Ideal Customer Profile (ICP) Configuration
-------------------------------------------
Defines the target customer profile and provides ``matches_icp()`` to score
any enriched lead against it.

Modifying the ICP
-----------------
All criteria live in ``ICPConfig`` dataclass fields.  Edit the ``icp_config``
singleton at the bottom of this file (or construct a custom ``ICPConfig``
instance in tests) — no other code needs to change.

Scoring model
-------------
Each criterion category carries an equal weight.  Partial credit is awarded
within each category when only some values match:

    category_score = matched_values / total_icp_values_in_category  (0.0 – 1.0)
    final_score    = mean(category_scores) * 100   (0 – 100, integer)

A lead is considered a match when ``match_score >= match_threshold`` (default 50).

Extending
---------
Add a new criterion by:
1. Adding a field to ``ICPConfig``.
2. Adding a ``_score_<field>`` method to ``ICPMatcher``.
3. Registering the scorer in ``ICPMatcher._scorers``.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


# ═══════════════════════════════════════════════════════════════════════════════
# Data classes
# ═══════════════════════════════════════════════════════════════════════════════

@dataclass
class ICPConfig:
    """
    Holds all configurable ICP criteria.

    All string comparisons are case-insensitive.

    Attributes:
        target_industries:      Exact industry names that fit the ICP.
        target_company_sizes:   Company-size bands that fit the ICP.
        decision_maker_roles:   Job-title keywords that indicate a decision maker.
                                Matching is substring-based (e.g. "Director" matches
                                "Director of Engineering").
        preferred_buying_signals: Buying signal strings that indicate purchase intent.
        match_threshold:        Minimum ``match_score`` (0–100) to consider a lead
                                a match (default 50).
    """

    target_industries: list[str] = field(default_factory=lambda: [
        "SaaS",
        "FinTech",
        "Healthcare",
        "Cybersecurity",
    ])

    target_company_sizes: list[str] = field(default_factory=lambda: [
        "51-200",
        "201-500",
        "500-1000",
        "1000+",
    ])

    decision_maker_roles: list[str] = field(default_factory=lambda: [
        "CEO",
        "CTO",
        "CIO",
        "CISO",
        "VP Engineering",
        "VP Sales",
        "Director",
        "Engineering Manager",
    ])

    preferred_buying_signals: list[str] = field(default_factory=lambda: [
        "Requested Demo",
        "Visited Pricing Page",
        "Downloaded Whitepaper",
        "Contacted Sales",
        "Started Free Trial",
        "Multiple Website Visits",
    ])

    match_threshold: int = 50


@dataclass(frozen=True)
class ICPMatchResult:
    """
    Result returned by ``ICPMatcher.matches_icp()``.

    Attributes:
        matched:        ``True`` when ``match_score >= match_threshold``.
        matched_fields: Human-readable list of criteria categories that matched.
        match_score:    Integer 0–100 representing overall ICP alignment.
        details:        Per-category breakdown (category → score 0–100).
    """
    matched: bool
    matched_fields: list[str]
    match_score: int
    details: dict[str, int]

    def to_dict(self) -> dict[str, Any]:
        return {
            "matched": self.matched,
            "matched_fields": self.matched_fields,
            "match_score": self.match_score,
            "details": self.details,
        }


# ═══════════════════════════════════════════════════════════════════════════════
# Matcher
# ═══════════════════════════════════════════════════════════════════════════════

class ICPMatcher:
    """
    Evaluates an enriched lead against an :class:`ICPConfig`.

    Args:
        config: The ICP to match against.  Defaults to the module-level
                ``icp_config`` singleton.

    Example::

        from app.config.icp import ICPMatcher, icp_config

        matcher = ICPMatcher()
        result  = matcher.matches_icp(enriched_lead.to_dict())
        print(result.to_dict())
    """

    # Label used in matched_fields / details per criterion
    _INDUSTRY_LABEL = "Industry"
    _SIZE_LABEL = "Company Size"
    _ROLE_LABEL = "Role"
    _SIGNALS_LABEL = "Buying Signals"

    def __init__(self, config: ICPConfig | None = None) -> None:
        self._cfg = config or icp_config

    # ── Public API ────────────────────────────────────────────────────────────

    def matches_icp(self, enriched_lead: dict[str, Any]) -> ICPMatchResult:
        """
        Score *enriched_lead* against the configured ICP.

        Args:
            enriched_lead: Dict with keys ``industry``, ``company_size``,
                           ``role``, and ``buying_signals`` (list[str]).
                           Missing keys are treated as empty / unknown.

        Returns:
            :class:`ICPMatchResult` with ``matched``, ``matched_fields``,
            ``match_score``, and ``details``.
        """
        industry_score  = self._score_industry(enriched_lead.get("industry", ""))
        size_score      = self._score_company_size(enriched_lead.get("company_size", ""))
        role_score      = self._score_role(enriched_lead.get("role", ""))
        signals_score   = self._score_buying_signals(enriched_lead.get("buying_signals", []))

        category_scores = {
            self._INDUSTRY_LABEL:   industry_score,
            self._SIZE_LABEL:       size_score,
            self._ROLE_LABEL:       role_score,
            self._SIGNALS_LABEL:    signals_score,
        }

        # Overall score = mean of all category scores (already 0–100 each)
        overall = int(round(sum(category_scores.values()) / len(category_scores)))

        matched_fields = [label for label, score in category_scores.items() if score > 0]
        matched        = overall >= self._cfg.match_threshold

        return ICPMatchResult(
            matched=matched,
            matched_fields=matched_fields,
            match_score=overall,
            details={label: int(round(score)) for label, score in category_scores.items()},
        )

    # ── Scoring helpers ───────────────────────────────────────────────────────

    def _score_industry(self, industry: str) -> float:
        """
        100 if industry matches any ICP target (case-insensitive), else 0.

        Industry is an exact categorical match — partial credit is not
        meaningful here (either the vertical fits or it does not).
        """
        if not industry:
            return 0.0
        normalised = industry.strip().lower()
        for target in self._cfg.target_industries:
            if normalised == target.strip().lower():
                return 100.0
        return 0.0

    def _score_company_size(self, company_size: str) -> float:
        """
        100 if company_size is in target bands, else 0.
        """
        if not company_size:
            return 0.0
        normalised = company_size.strip().lower()
        for target in self._cfg.target_company_sizes:
            if normalised == target.strip().lower():
                return 100.0
        return 0.0

    def _score_role(self, role: str) -> float:
        """
        Score how well *role* aligns with ICP decision-maker roles.

        Matching is **substring-based** so "VP of Engineering" matches
        the ICP keyword "VP Engineering" is not a substring match — exact
        keyword must be a substring of the supplied role string.

        Returns 100 if any keyword matches, else 0.
        Rationale: a role is a binary decision-maker signal for the ICP.
        """
        if not role:
            return 0.0
        normalised = role.strip().lower()
        for keyword in self._cfg.decision_maker_roles:
            if keyword.strip().lower() in normalised:
                return 100.0
        return 0.0

    def _score_buying_signals(self, signals: list[str]) -> float:
        """
        Partial-credit score: ``matched / total_icp_signals * 100``.

        Example: ICP has 6 preferred signals, lead has 2 matching → 33 points.
        """
        if not signals or not self._cfg.preferred_buying_signals:
            return 0.0

        normalised_signals = {s.strip().lower() for s in signals}
        matched = sum(
            1
            for preferred in self._cfg.preferred_buying_signals
            if preferred.strip().lower() in normalised_signals
        )
        return matched / len(self._cfg.preferred_buying_signals) * 100


# ═══════════════════════════════════════════════════════════════════════════════
# Singletons — import these in application code
# ═══════════════════════════════════════════════════════════════════════════════

#: Default ICP configuration.  Edit the constructor arguments to tune the ICP
#: without changing any calling code.
icp_config: ICPConfig = ICPConfig()

#: Default matcher wired to ``icp_config``.
icp_matcher: ICPMatcher = ICPMatcher(config=icp_config)
