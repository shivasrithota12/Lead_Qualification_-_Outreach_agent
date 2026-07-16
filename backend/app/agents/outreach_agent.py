"""
Outreach Agent
--------------
Uses OpenAI GPT to generate personalized outreach emails for qualified leads.
Supports multiple tones: professional, friendly, casual.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Literal

import openai

logger = logging.getLogger(__name__)

ToneType = Literal["professional", "friendly", "casual"]

_TONE_DESCRIPTIONS: dict[str, str] = {
    "professional": (
        "formal and business-focused, using polished language suitable for "
        "C-suite or senior decision-makers"
    ),
    "friendly": (
        "warm and approachable, conversational yet still business-appropriate, "
        "suitable for mid-level managers and peers"
    ),
    "casual": (
        "relaxed and informal, like an email from a trusted colleague, "
        "suitable for startups or creative industries"
    ),
}

_SYSTEM_PROMPT = """You are an expert B2B sales copywriter who crafts highly personalized, 
concise outreach emails that get replies. Your emails are never generic — they always 
reference specific details about the recipient.

Guidelines:
- Subject line: punchy, specific, under 60 characters
- Body: 3-5 short paragraphs, no fluff, clear value proposition, single CTA
- Do NOT use placeholder brackets like [Company Name] — use the actual data provided
- Do NOT attach attachments or mention them
- Sign off naturally; the sender's name is not provided so omit it

You MUST respond with ONLY a valid JSON object (no markdown, no code fences), like:
{
  "subject": "<email subject line>",
  "body": "<full email body with \\n for newlines>"
}"""


class OutreachAgent:
    """AI-powered outreach email generator backed by OpenAI GPT."""

    def __init__(self, settings: Any) -> None:
        """
        Args:
            settings: Application settings object with OPENAI_API_KEY and OPENAI_MODEL.
        """
        self._client = openai.AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
        self._model: str = getattr(settings, "OPENAI_MODEL", "gpt-4o")

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def generate_outreach(
        self,
        lead_data: dict,
        tone: ToneType = "professional",
    ) -> dict:
        """Generate a personalized outreach email for a lead.

        Args:
            lead_data: Dictionary containing lead fields (name, company,
                       job_title, industry, notes, etc.).
            tone: One of 'professional', 'friendly', 'casual'. Defaults to
                  'professional'.

        Returns:
            dict with keys: subject (str), body (str).
        """
        if tone not in _TONE_DESCRIPTIONS:
            logger.warning("Unknown tone '%s', falling back to 'professional'.", tone)
            tone = "professional"

        user_prompt = self._build_outreach_prompt(lead_data, tone)

        try:
            response = await self._client.chat.completions.create(
                model=self._model,
                messages=[
                    {"role": "system", "content": _SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.7,
                max_tokens=700,
                response_format={"type": "json_object"},
            )

            raw_content = response.choices[0].message.content
            result = json.loads(raw_content)

            subject = str(result.get("subject", "")).strip()
            body = str(result.get("body", "")).strip()

            if not subject:
                subject = f"Quick question for {lead_data.get('first_name', 'you')}"
            if not body:
                raise ValueError("Empty body returned by AI.")

            return {"subject": subject, "body": body}

        except json.JSONDecodeError as exc:
            logger.error("Failed to parse outreach JSON response: %s", exc)
            return self._fallback_outreach(lead_data)
        except openai.OpenAIError as exc:
            logger.error("OpenAI API error during outreach generation: %s", exc)
            raise RuntimeError(f"AI service unavailable: {exc}") from exc
        except Exception as exc:  # noqa: BLE001
            logger.exception("Unexpected error during outreach generation: %s", exc)
            raise RuntimeError(f"Failed to generate outreach email: {exc}") from exc

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _build_outreach_prompt(lead_data: dict, tone: str) -> str:
        """Construct the user-facing outreach prompt from lead data and tone."""
        first_name = lead_data.get("first_name", "")
        last_name = lead_data.get("last_name", "")
        full_name = f"{first_name} {last_name}".strip() or "the recipient"

        tone_desc = _TONE_DESCRIPTIONS.get(tone, _TONE_DESCRIPTIONS["professional"])

        lines = [
            f"Write a {tone} outreach email that is {tone_desc}.",
            "",
            "Recipient details:",
            f"- Full Name:    {full_name}",
            f"- First Name:   {first_name or 'Not provided'}",
            f"- Job Title:    {lead_data.get('job_title') or 'Not provided'}",
            f"- Company:      {lead_data.get('company') or 'Not provided'}",
            f"- Industry:     {lead_data.get('industry') or 'Not provided'}",
            f"- Email:        {lead_data.get('email') or 'Not provided'}",
            f"- Website:      {lead_data.get('website') or 'Not provided'}",
            f"- Notes/Context:{lead_data.get('notes') or 'None'}",
            "",
            "Use all relevant details above to personalise the email. "
            "Respond with the JSON object only.",
        ]
        return "\n".join(lines)

    @staticmethod
    def _fallback_outreach(lead_data: dict) -> dict:
        """Return a minimal fallback email when AI generation fails."""
        first_name = lead_data.get("first_name", "there")
        company = lead_data.get("company", "your company")
        subject = f"Quick question for {first_name} at {company}"
        body = (
            f"Hi {first_name},\n\n"
            "I came across your profile and wanted to reach out — I think there could "
            f"be a great fit between what we do and {company}'s goals.\n\n"
            "Would you be open to a quick 15-minute call this week to explore?\n\n"
            "Best regards"
        )
        return {"subject": subject, "body": body}
