"""Pydantic output schema for Agent 0 (Research)."""

from pydantic import BaseModel


class ResearchOutput(BaseModel):
    """Structured output from the Research agent.

    Captures company/institution intelligence, competitive landscape, and AEO
    visibility scores across frontier LLMs.

    Fields:
        company_name: Extracted entity name from URL + page content.
        company_url: The original URL submitted by the user.
        category: Classified category (e.g. "public 4-year university", "expense management software").
        entity_type: "commercial" or "institutional" — controls prompt selection downstream.
        summary: 1-2 paragraph narrative summary of the entity.
        executive_summary: 2-3 sentence summary with key stats for dashboard display.
        press_coverage: List of press/news items with title, url, snippet.
        site_content: Raw markdown from Firecrawl scrape, used downstream by other agents.
        competitors: List of competitor/peer dicts with name, positioning, strengths, weaknesses.
        aeo_score: 0-10 composite AI visibility score.
        aeo_details: Per-model AEO results [{model, mentioned, confidence, quote}].
    """

    company_name: str
    company_url: str
    category: str
    entity_type: str  # "commercial" or "institutional"
    summary: str
    executive_summary: str
    press_coverage: list[dict]  # [{title, url, snippet}]
    site_content: str  # Firecrawl markdown
    competitors: list[dict]  # [{name, positioning, strengths, weaknesses}]
    aeo_score: float  # 0-10 composite AI visibility score
    aeo_details: list[dict]  # [{model, mentioned, confidence, quote}]
