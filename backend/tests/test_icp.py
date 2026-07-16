"""
Comprehensive unit tests for ICPConfig, ICPMatcher, and ICPMatchResult.

Run from the backend/ directory:
    pytest tests/test_icp.py -v

No database, no network, no OpenAI calls.
"""
import pytest

from app.config.icp import ICPConfig, ICPMatchResult, ICPMatcher, icp_config, icp_matcher


# ── Shared fixtures ───────────────────────────────────────────────────────────

@pytest.fixture()
def cfg() -> ICPConfig:
    """Return a fresh default ICPConfig for every test."""
    return ICPConfig()


@pytest.fixture()
def matcher(cfg: ICPConfig) -> ICPMatcher:
    """Return an ICPMatcher bound to the default ICPConfig."""
    return ICPMatcher(config=cfg)


def _perfect_lead() -> dict:
    """Return an enriched lead that hits every ICP criterion."""
    return {
        "industry": "SaaS",
        "company_size": "201-500",
        "role": "CTO",
        "buying_signals": [
            "Requested Demo",
            "Visited Pricing Page",
            "Downloaded Whitepaper",
            "Contacted Sales",
            "Started Free Trial",
            "Multiple Website Visits",
        ],
    }


def _no_match_lead() -> dict:
    """Return an enriched lead that misses every ICP criterion."""
    return {
        "industry": "Agriculture",
        "company_size": "1-10",
        "role": "Intern",
        "buying_signals": ["Subscribed to Newsletter"],
    }


# ═══════════════════════════════════════════════════════════════════════════════
# ICPConfig — defaults and mutability
# ═══════════════════════════════════════════════════════════════════════════════

class TestICPConfigDefaults:
    def test_default_industries(self, cfg: ICPConfig):
        assert "SaaS" in cfg.target_industries
        assert "FinTech" in cfg.target_industries
        assert "Healthcare" in cfg.target_industries
        assert "Cybersecurity" in cfg.target_industries

    def test_default_company_sizes(self, cfg: ICPConfig):
        assert "51-200" in cfg.target_company_sizes
        assert "201-500" in cfg.target_company_sizes
        assert "500-1000" in cfg.target_company_sizes
        assert "1000+" in cfg.target_company_sizes

    def test_default_decision_maker_roles(self, cfg: ICPConfig):
        expected = {"CEO", "CTO", "CIO", "CISO", "VP Engineering",
                    "VP Sales", "Director", "Engineering Manager"}
        for role in expected:
            assert role in cfg.decision_maker_roles

    def test_default_buying_signals(self, cfg: ICPConfig):
        expected = {
            "Requested Demo",
            "Visited Pricing Page",
            "Downloaded Whitepaper",
            "Contacted Sales",
            "Started Free Trial",
            "Multiple Website Visits",
        }
        for signal in expected:
            assert signal in cfg.preferred_buying_signals

    def test_default_match_threshold(self, cfg: ICPConfig):
        assert cfg.match_threshold == 50

    def test_custom_config_overrides_defaults(self):
        custom = ICPConfig(
            target_industries=["Retail"],
            target_company_sizes=["1-10"],
            decision_maker_roles=["Buyer"],
            preferred_buying_signals=["Added to Cart"],
            match_threshold=75,
        )
        assert custom.target_industries == ["Retail"]
        assert custom.match_threshold == 75

    def test_singleton_is_icpconfig_instance(self):
        assert isinstance(icp_config, ICPConfig)

    def test_different_instances_have_independent_lists(self):
        """Mutating one ICPConfig must not affect another."""
        a = ICPConfig()
        b = ICPConfig()
        a.target_industries.append("TestIndustry")
        assert "TestIndustry" not in b.target_industries


# ═══════════════════════════════════════════════════════════════════════════════
# ICPMatcher — industry scoring
# ═══════════════════════════════════════════════════════════════════════════════

class TestIndustryScoring:
    def test_exact_match_scores_100(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "SaaS", "company_size": "", "role": "", "buying_signals": []})
        assert result.details["Industry"] == 100

    def test_case_insensitive_match(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "saas", "company_size": "", "role": "", "buying_signals": []})
        assert result.details["Industry"] == 100

    def test_mixed_case_match(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "FINTECH", "company_size": "", "role": "", "buying_signals": []})
        assert result.details["Industry"] == 100

    def test_non_matching_industry_scores_0(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "Agriculture", "company_size": "", "role": "", "buying_signals": []})
        assert result.details["Industry"] == 0

    def test_empty_industry_scores_0(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "", "company_size": "", "role": "", "buying_signals": []})
        assert result.details["Industry"] == 0

    def test_missing_industry_key_scores_0(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"company_size": "201-500", "role": "CEO", "buying_signals": []})
        assert result.details["Industry"] == 0

    @pytest.mark.parametrize("industry", ["SaaS", "FinTech", "Healthcare", "Cybersecurity"])
    def test_all_target_industries_score_100(self, matcher: ICPMatcher, industry: str):
        result = matcher.matches_icp({"industry": industry, "company_size": "", "role": "", "buying_signals": []})
        assert result.details["Industry"] == 100


# ═══════════════════════════════════════════════════════════════════════════════
# ICPMatcher — company size scoring
# ═══════════════════════════════════════════════════════════════════════════════

class TestCompanySizeScoring:
    @pytest.mark.parametrize("size", ["51-200", "201-500", "500-1000", "1000+"])
    def test_target_sizes_score_100(self, matcher: ICPMatcher, size: str):
        result = matcher.matches_icp({"industry": "", "company_size": size, "role": "", "buying_signals": []})
        assert result.details["Company Size"] == 100

    def test_non_target_size_scores_0(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "", "company_size": "1-10", "role": "", "buying_signals": []})
        assert result.details["Company Size"] == 0

    def test_empty_size_scores_0(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "", "company_size": "", "role": "", "buying_signals": []})
        assert result.details["Company Size"] == 0

    def test_missing_size_key_scores_0(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "SaaS", "role": "CEO", "buying_signals": []})
        assert result.details["Company Size"] == 0

    def test_case_insensitive_size_match(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "", "company_size": "201-500", "role": "", "buying_signals": []})
        assert result.details["Company Size"] == 100


# ═══════════════════════════════════════════════════════════════════════════════
# ICPMatcher — role scoring
# ═══════════════════════════════════════════════════════════════════════════════

class TestRoleScoring:
    @pytest.mark.parametrize("role", [
        "CEO", "CTO", "CIO", "CISO",
        "VP Engineering", "VP Sales", "Director", "Engineering Manager",
    ])
    def test_exact_keyword_roles_score_100(self, matcher: ICPMatcher, role: str):
        result = matcher.matches_icp({"industry": "", "company_size": "", "role": role, "buying_signals": []})
        assert result.details["Role"] == 100

    def test_role_with_keyword_substring_matches(self, matcher: ICPMatcher):
        """'Director of Engineering' contains 'Director' — should match."""
        result = matcher.matches_icp({"industry": "", "company_size": "", "role": "Director of Engineering", "buying_signals": []})
        assert result.details["Role"] == 100

    def test_role_case_insensitive(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "", "company_size": "", "role": "cto", "buying_signals": []})
        assert result.details["Role"] == 100

    def test_non_decision_maker_role_scores_0(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "", "company_size": "", "role": "Intern", "buying_signals": []})
        assert result.details["Role"] == 0

    def test_empty_role_scores_0(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "", "company_size": "", "role": "", "buying_signals": []})
        assert result.details["Role"] == 0

    def test_missing_role_key_scores_0(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "SaaS", "company_size": "201-500", "buying_signals": []})
        assert result.details["Role"] == 0

    def test_partial_title_with_vp_matches(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "", "company_size": "", "role": "VP of Sales", "buying_signals": []})
        # "VP Sales" is not a substring of "VP of Sales"; "VP" alone is not a keyword.
        # Only exact substring matches count — this should be 0.
        assert result.details["Role"] == 0

    def test_engineering_manager_partial_title(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "", "company_size": "", "role": "Senior Engineering Manager", "buying_signals": []})
        assert result.details["Role"] == 100


# ═══════════════════════════════════════════════════════════════════════════════
# ICPMatcher — buying signal scoring
# ═══════════════════════════════════════════════════════════════════════════════

class TestBuyingSignalScoring:
    def test_all_signals_match_scores_100(self, matcher: ICPMatcher):
        result = matcher.matches_icp({
            "industry": "",
            "company_size": "",
            "role": "",
            "buying_signals": [
                "Requested Demo",
                "Visited Pricing Page",
                "Downloaded Whitepaper",
                "Contacted Sales",
                "Started Free Trial",
                "Multiple Website Visits",
            ],
        })
        assert result.details["Buying Signals"] == 100

    def test_half_signals_match_scores_approx_50(self, matcher: ICPMatcher):
        result = matcher.matches_icp({
            "industry": "",
            "company_size": "",
            "role": "",
            "buying_signals": ["Requested Demo", "Visited Pricing Page", "Downloaded Whitepaper"],
        })
        # 3 out of 6 = 50
        assert result.details["Buying Signals"] == 50

    def test_one_signal_match(self, matcher: ICPMatcher):
        result = matcher.matches_icp({
            "industry": "", "company_size": "", "role": "",
            "buying_signals": ["Requested Demo"],
        })
        # 1/6 ≈ 17
        assert result.details["Buying Signals"] == 17

    def test_no_matching_signals_scores_0(self, matcher: ICPMatcher):
        result = matcher.matches_icp({
            "industry": "", "company_size": "", "role": "",
            "buying_signals": ["Subscribed to Newsletter", "Liked a Post"],
        })
        assert result.details["Buying Signals"] == 0

    def test_empty_signal_list_scores_0(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "", "company_size": "", "role": "", "buying_signals": []})
        assert result.details["Buying Signals"] == 0

    def test_missing_signals_key_scores_0(self, matcher: ICPMatcher):
        result = matcher.matches_icp({"industry": "SaaS", "company_size": "201-500", "role": "CTO"})
        assert result.details["Buying Signals"] == 0

    def test_signal_matching_is_case_insensitive(self, matcher: ICPMatcher):
        result = matcher.matches_icp({
            "industry": "", "company_size": "", "role": "",
            "buying_signals": ["requested demo", "VISITED PRICING PAGE"],
        })
        assert result.details["Buying Signals"] == 33  # 2/6

    def test_extra_non_icp_signals_do_not_reduce_score(self, matcher: ICPMatcher):
        result = matcher.matches_icp({
            "industry": "", "company_size": "", "role": "",
            "buying_signals": [
                "Requested Demo",
                "Irrelevant Signal A",
                "Irrelevant Signal B",
            ],
        })
        # Only 1 ICP signal matched; extra signals are ignored
        assert result.details["Buying Signals"] == 17


# ═══════════════════════════════════════════════════════════════════════════════
# ICPMatchResult — overall scoring and matched_fields
# ═══════════════════════════════════════════════════════════════════════════════

class TestOverallScoring:
    def test_perfect_lead_scores_100(self, matcher: ICPMatcher):
        result = matcher.matches_icp(_perfect_lead())
        assert result.match_score == 100

    def test_perfect_lead_is_matched(self, matcher: ICPMatcher):
        result = matcher.matches_icp(_perfect_lead())
        assert result.matched is True

    def test_perfect_lead_has_all_fields(self, matcher: ICPMatcher):
        result = matcher.matches_icp(_perfect_lead())
        assert set(result.matched_fields) == {"Industry", "Company Size", "Role", "Buying Signals"}

    def test_no_match_lead_scores_0(self, matcher: ICPMatcher):
        result = matcher.matches_icp(_no_match_lead())
        assert result.match_score == 0

    def test_no_match_lead_is_not_matched(self, matcher: ICPMatcher):
        result = matcher.matches_icp(_no_match_lead())
        assert result.matched is False

    def test_no_match_lead_has_no_matched_fields(self, matcher: ICPMatcher):
        result = matcher.matches_icp(_no_match_lead())
        assert result.matched_fields == []

    def test_score_is_mean_of_categories(self, matcher: ICPMatcher):
        # Industry=100, Size=0, Role=0, Signals=0 → mean=25
        lead = {"industry": "SaaS", "company_size": "1-10", "role": "Intern", "buying_signals": []}
        result = matcher.matches_icp(lead)
        assert result.match_score == 25

    def test_threshold_at_exact_boundary(self):
        """A lead at exactly the threshold should be matched."""
        custom_cfg = ICPConfig(match_threshold=25)
        m = ICPMatcher(config=custom_cfg)
        lead = {"industry": "SaaS", "company_size": "1-10", "role": "Intern", "buying_signals": []}
        result = m.matches_icp(lead)
        assert result.matched is True
        assert result.match_score == 25

    def test_threshold_one_below_boundary_is_not_matched(self):
        """A lead one point below threshold should not match."""
        custom_cfg = ICPConfig(match_threshold=26)
        m = ICPMatcher(config=custom_cfg)
        lead = {"industry": "SaaS", "company_size": "1-10", "role": "Intern", "buying_signals": []}
        result = m.matches_icp(lead)
        assert result.matched is False

    def test_partially_matching_lead(self, matcher: ICPMatcher):
        lead = {
            "industry": "SaaS",          # 100
            "company_size": "201-500",   # 100
            "role": "Intern",            # 0
            "buying_signals": [],        # 0
        }
        result = matcher.matches_icp(lead)
        assert result.match_score == 50
        assert result.matched is True  # 50 >= 50
        assert "Industry" in result.matched_fields
        assert "Company Size" in result.matched_fields
        assert "Role" not in result.matched_fields
        assert "Buying Signals" not in result.matched_fields

    def test_details_keys_always_present(self, matcher: ICPMatcher):
        result = matcher.matches_icp({})
        assert set(result.details.keys()) == {"Industry", "Company Size", "Role", "Buying Signals"}

    def test_match_score_is_integer(self, matcher: ICPMatcher):
        result = matcher.matches_icp(_perfect_lead())
        assert isinstance(result.match_score, int)

    def test_details_values_are_integers(self, matcher: ICPMatcher):
        result = matcher.matches_icp(_perfect_lead())
        for val in result.details.values():
            assert isinstance(val, int)


# ═══════════════════════════════════════════════════════════════════════════════
# ICPMatchResult.to_dict()
# ═══════════════════════════════════════════════════════════════════════════════

class TestICPMatchResultToDict:
    def test_to_dict_keys(self, matcher: ICPMatcher):
        result = matcher.matches_icp(_perfect_lead()).to_dict()
        assert set(result.keys()) == {"matched", "matched_fields", "match_score", "details"}

    def test_to_dict_matched_is_bool(self, matcher: ICPMatcher):
        result = matcher.matches_icp(_perfect_lead()).to_dict()
        assert isinstance(result["matched"], bool)

    def test_to_dict_matched_fields_is_list(self, matcher: ICPMatcher):
        result = matcher.matches_icp(_perfect_lead()).to_dict()
        assert isinstance(result["matched_fields"], list)

    def test_to_dict_match_score_is_int(self, matcher: ICPMatcher):
        result = matcher.matches_icp(_perfect_lead()).to_dict()
        assert isinstance(result["match_score"], int)

    def test_to_dict_details_is_dict(self, matcher: ICPMatcher):
        result = matcher.matches_icp(_perfect_lead()).to_dict()
        assert isinstance(result["details"], dict)

    def test_to_dict_exact_shape_for_perfect_lead(self, matcher: ICPMatcher):
        result = matcher.matches_icp(_perfect_lead()).to_dict()
        assert result["matched"] is True
        assert result["match_score"] == 100
        assert set(result["matched_fields"]) == {"Industry", "Company Size", "Role", "Buying Signals"}


# ═══════════════════════════════════════════════════════════════════════════════
# Custom ICPConfig — extensibility
# ═══════════════════════════════════════════════════════════════════════════════

class TestCustomConfig:
    def test_custom_industry_config(self):
        cfg = ICPConfig(target_industries=["Retail", "Manufacturing"])
        m = ICPMatcher(config=cfg)
        assert m.matches_icp({"industry": "Retail", "company_size": "", "role": "", "buying_signals": []}).details["Industry"] == 100
        assert m.matches_icp({"industry": "SaaS", "company_size": "", "role": "", "buying_signals": []}).details["Industry"] == 0

    def test_custom_threshold_100_only_perfect_leads_match(self):
        cfg = ICPConfig(match_threshold=100)
        m = ICPMatcher(config=cfg)
        assert m.matches_icp(_perfect_lead()).matched is True
        assert m.matches_icp(_no_match_lead()).matched is False

    def test_custom_threshold_0_all_leads_match(self):
        cfg = ICPConfig(match_threshold=0)
        m = ICPMatcher(config=cfg)
        assert m.matches_icp(_no_match_lead()).matched is True

    def test_custom_buying_signals(self):
        cfg = ICPConfig(preferred_buying_signals=["Custom Signal A", "Custom Signal B"])
        m = ICPMatcher(config=cfg)
        result = m.matches_icp({
            "industry": "", "company_size": "", "role": "",
            "buying_signals": ["Custom Signal A"],
        })
        assert result.details["Buying Signals"] == 50  # 1/2

    def test_empty_string_industry_does_not_match_real_industry(self):
        cfg = ICPConfig(target_industries=[""])
        m = ICPMatcher(config=cfg)
        result = m.matches_icp({"industry": "", "company_size": "", "role": "", "buying_signals": []})
        # Empty string hint → 0 because the guard `if not industry` fires first
        assert result.details["Industry"] == 0


# ═══════════════════════════════════════════════════════════════════════════════
# Module-level singletons
# ═══════════════════════════════════════════════════════════════════════════════

class TestSingletons:
    def test_icp_config_singleton_has_correct_type(self):
        assert isinstance(icp_config, ICPConfig)

    def test_icp_matcher_singleton_has_correct_type(self):
        assert isinstance(icp_matcher, ICPMatcher)

    def test_icp_matcher_singleton_uses_default_config(self):
        result = icp_matcher.matches_icp(_perfect_lead())
        assert result.match_score == 100

    def test_imports_work(self):
        from app.config.icp import ICPConfig, ICPMatcher, ICPMatchResult  # noqa: F401
        assert True
