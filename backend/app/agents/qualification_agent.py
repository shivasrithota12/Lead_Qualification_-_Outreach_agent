"""
AI Qualification Agent
----------------------
Accepts an enriched lead + ICP match result, anonymises the data, calls
the OpenAI Responses API, and returns a structured qualification decision.

Workflow
--------
1. Strip identity fields (name, email, gender, …) from the input.
2. Build a prompt that presents only business signals to the LLM.
3. Call OpenAI and parse the JSON response.
4. Validate the response schema; retry once if the JSON is invalid.
5. Return a QualificationResult.

Usage
-----
    from app.agents.qualification_agent import QualificationAgent
    from app.config import settings

    agent = QualificationAgent(api_key=settings.OPENAI_API_KEY,
                               model=settings.OPENAI_MODEL)

    result = await agent.qualify(
        lead={"company": "Acme", "industry": "SaaS", ...},
        enrichment={"role": "CTO", "company_size": "201-500", "buying_signals": [...]},
        icp_match={"match_score": 88, "matched_fields": ["Industry", "Role"], "details": {...}},
    )
    print(result.to_dict())
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

import openai

from app.agents.email_draft_agent import _ResponsesCompat

from app.agents.prompts import (
    QUALIFICATION_SYSTEM_PROMPT,
    THRESHOLD_HOT,
    THRESHOLD_NURTURE,
    _IDENTITY_FIELDS,
    _strip_identity,
    build_qualification_user_message,
)

logger = logging.getLogger(__name__)

# ── Valid classification values ───────────────────────────────────────────────
_VALID_CLASSIFICATIONS = frozenset({"HOT", "NURTURE", "DISQUALIFY"})


# ── Result dataclass ──────────────────────────────────────────────────────────

@dataclass(frozen=True)
class QualificationResult:
    """
    Structured output of the qualification agent.

    Attributes:
        score:          Integer 0–100.
        classification: "HOT" | "NURTURE" | "DISQUALIFY"
        reason:         List of short, factual rationale strings.
        raw_response:   The raw string returned by the model (for debugging).
    """
    score: int
    classification: str
    reason: list[str]
    raw_response: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "score": self.score,
            "classification": self.classification,
            "reason": self.reason,
        }


# ── Agent ─────────────────────────────────────────────────────────────────────

class QualificationAgent:
    """
    Uses GPT to qualify a lead based on enriched business signals and ICP data.

    No identity attributes (name, email, gender, etc.) are ever sent to the LLM.
    Prompt-injection text in lead fields is neutralised before the API call.

    Args:
        api_key: OpenAI API key.
        model:   Model identifier (default ``"gpt-4o"``).
        temperature: Sampling temperature (default 0.1 for deterministic output).
        max_retries: How many times to retry on invalid JSON (default 1).
    """

    def __init__(
        self,
        api_key: str,
        model: str = "gpt-4o",
        temperature: float = 0.1,
        max_retries: int = 1,
    ) -> None:
        self._client = openai.AsyncOpenAI(api_key=api_key)
        if not hasattr(self._client, "responses"):
            self._client.responses = _ResponsesCompat(self._client)
        self._model = model
        self._temperature = temperature
        self._max_retries = max_retries

    # ── Public API ────────────────────────────────────────────────────────────

    async def qualify(
        self,
        lead: dict[str, Any],
        enrichment: dict[str, Any],
        icp_match: dict[str, Any],
    ) -> QualificationResult:
        """
        Qualify a single lead.

        Args:
            lead:       Raw lead dict from the database (identity fields will
                        be stripped automatically).
            enrichment: Output of ``EnrichmentService.enrich_lead().to_dict()``.
                        Expected keys: industry, company_size, role,
                        buying_signals.
            icp_match:  Output of ``ICPMatcher.matches_icp().to_dict()``.
                        Expected keys: match_score, matched_fields, details.

        Returns:
            :class:`QualificationResult`
        """
        # Step 1 — build anonymised context (never send identity to LLM)
        anonymised = self._build_anonymised_context(lead, enrichment, icp_match)

        # Step 2 — build prompt
        user_message = build_qualification_user_message(anonymised)

        # Step 3 — call model with retry on bad JSON
        raw = await self._call_with_retry(user_message)

        # Step 4 — parse and validate
        return self._parse_and_validate(raw)

    # ── Anonymisation ─────────────────────────────────────────────────────────

    @staticmethod
    def _build_anonymised_context(
        lead: dict[str, Any],
        enrichment: dict[str, Any],
        icp_match: dict[str, Any],
    ) -> dict[str, Any]:
        """
        Merge lead, enrichment, and ICP data into a single dict, removing
        all identity attributes.

        Priority: enrichment values override raw lead values for overlapping
        keys (enrichment is fresher / AI-enhanced data).
        """
        # Start from raw lead — only safe fields
        safe_lead = _strip_identity(lead)

        # Enrichment provides role, industry, company_size, buying_signals
        safe_enrichment = _strip_identity(enrichment)

        # ICP match result
        context: dict[str, Any] = {
            # From lead (lowest priority)
            "company": safe_lead.get("company"),
            # From enrichment (overrides lead)
            "industry": safe_enrichment.get("industry") or safe_lead.get("industry"),
            "company_size": safe_enrichment.get("company_size") or safe_lead.get("company_size"),
            "role": safe_enrichment.get("role") or safe_lead.get("job_title"),
            "buying_signals": safe_enrichment.get("buying_signals") or [],
            # From ICP match
            "icp_match_score": icp_match.get("match_score", 0),
            "icp_matched_fields": icp_match.get("matched_fields", []),
            "icp_details": icp_match.get("details", {}),
        }

        # Final defence-in-depth strip
        return _strip_identity(context)

    # ── OpenAI call ───────────────────────────────────────────────────────────

    async def _call_with_retry(self, user_message: str) -> str:
        """
        Call the OpenAI Responses API and return the raw text content.
        Retries ``self._max_retries`` times on non-JSON responses.
        """
        last_raw = ""
        attempts = self._max_retries + 1  # first try + retries

        for attempt in range(attempts):
            try:
                response = await self._client.responses.create(
                    model=self._model,
                    instructions=QUALIFICATION_SYSTEM_PROMPT,
                    input=user_message,
                    temperature=self._temperature,
                    text={
                        "format": {
                            "type": "json_object",
                        }
                    },
                )
                last_raw = response.output_text.strip()

                # Validate early so we retry on bad JSON
                json.loads(last_raw)
                return last_raw

            except json.JSONDecodeError:
                logger.warning(
                    "Attempt %d/%d: model returned non-JSON. Raw: %.200s",
                    attempt + 1, attempts, last_raw,
                )
            except openai.OpenAIError as exc:
                logger.error("OpenAI API error: %s", exc)
                raise  # don't retry on auth/rate errors — bubble up immediately

        logger.error("All %d attempts returned invalid JSON. Last raw: %.500s", attempts, last_raw)
        return last_raw  # caller will handle the fallback

    # ── Parsing and validation ────────────────────────────────────────────────

    def _parse_and_validate(self, raw: str) -> QualificationResult:
        """
        Parse *raw* JSON and validate against the expected schema.

        Falls back to a DISQUALIFY result if parsing or validation fails.
        """
        try:
            data = json.loads(raw)
        except (json.JSONDecodeError, TypeError):
            logger.error("Cannot parse model response as JSON. Falling back to DISQUALIFY.")
            return self._fallback_result("Model returned unparseable response.")

        # ── score ──────────────────────────────────────────────────────────────
        raw_score = data.get("score")
        if not isinstance(raw_score, (int, float)):
            return self._fallback_result(
                f"Invalid 'score' type: expected int, got {type(raw_score).__name__}."
            )
        score = int(round(float(raw_score)))
        if not (0 <= score <= 100):
            return self._fallback_result(
                f"Score {score} is outside 0–100 range."
            )

        # ── classification ─────────────────────────────────────────────────────
        classification = str(data.get("classification", "")).upper().strip()
        if classification not in _VALID_CLASSIFICATIONS:
            # Derive from score rather than fail hard — model may have used wrong case
            classification = _derive_classification(score)
            logger.warning(
                "Model returned invalid classification %r — derived %r from score %d.",
                data.get("classification"), classification, score,
            )
        else:
            # Sanity-check: ensure score and classification are consistent
            expected = _derive_classification(score)
            if classification != expected:
                logger.warning(
                    "Score %d implies %r but model said %r — trusting score.",
                    score, expected, classification,
                )
                classification = expected

        # ── reason ────────────────────────────────────────────────────────────
        raw_reason = data.get("reason", [])
        if isinstance(raw_reason, str):
            reason: list[str] = [raw_reason]
        elif isinstance(raw_reason, list):
            reason = [str(r) for r in raw_reason if r]
        else:
            reason = ["No reason provided."]

        if not reason:
            reason = ["No reason provided."]

        return QualificationResult(
            score=score,
            classification=classification,
            reason=reason,
            raw_response=raw,
        )

    # ── Fallback ──────────────────────────────────────────────────────────────

    @staticmethod
    def _fallback_result(reason_msg: str) -> QualificationResult:
        """Return a safe DISQUALIFY result when anything goes wrong."""
        return QualificationResult(
            score=0,
            classification="DISQUALIFY",
            reason=[reason_msg],
            raw_response="",
        )


# ── Module-level helpers ──────────────────────────────────────────────────────

def _derive_classification(score: int) -> str:
    """Map a numeric score to its classification string."""
    if score >= THRESHOLD_HOT:
        return "HOT"
    if score >= THRESHOLD_NURTURE:
        return "NURTURE"
    return "DISQUALIFY"
