"""Pydantic output schema for Agent 3 (Content Strategy).

Nested models follow the BrandDNA/MarketingGap pattern from agent_1_profile —
no loose dict types, enabling reliable frontend rendering and type-safe access.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, field_validator


class SocialPost(BaseModel):
    """A single platform-optimized social post for a named audience segment."""

    segment: str
    platform: str  # "LinkedIn" | "Twitter" | "Instagram"
    post_copy: str
    hashtags: list[str]
    cta: str


class EmailCampaign(BaseModel):
    """A marketing email campaign targeted at a specific audience segment."""

    segment: str
    subject: str
    preview_text: str
    body: str  # Max 200 words, draft quality
    cta: str


def _coerce_sections_value(v: object) -> list[str]:
    """Normalize LLM output: sometimes returns one CSV line instead of a JSON array."""
    if v is None:
        return []
    if isinstance(v, list):
        return [str(x).strip() for x in v if str(x).strip()]
    if isinstance(v, str):
        s = v.strip()
        if not s:
            return []
        if "\n" in s:
            return [p.strip() for p in s.splitlines() if p.strip()]
        if ", " in s:
            return [p.strip() for p in s.split(", ") if p.strip()]
        # Fallback: commas without space — can misfire on "$1,000"-style amounts; rare in headings.
        return [p.strip() for p in re.split(r",\s*", s) if p.strip()]
    raise TypeError(f"sections must be a list or string, got {type(v).__name__}")


class BlogOutline(BaseModel):
    """A blog post outline optimized for a keyword and audience segment."""

    title: str
    target_keyword: str
    sections: list[str]  # Max 5 section headings
    audience_segment: str

    @field_validator("sections", mode="before")
    @classmethod
    def coerce_sections(cls, v: object) -> list[str]:
        return _coerce_sections_value(v)


class CalendarEntry(BaseModel):
    """A single entry in the 30-day content calendar with relative timing."""

    timing: str  # e.g. "Week 1 - Monday"
    channel: str
    content_type: str
    content_ref: str  # References a title/subject/copy from above outputs
    segment: str


class ContentOutput(BaseModel):
    """Structured output from the Content Strategy agent.

    Produces platform-specific content assets and a 30-day content calendar.
    All items are nested Pydantic models — no loose dicts — for reliable
    frontend rendering and downstream agent consumption.
    """

    social_posts: list[SocialPost]
    email_campaigns: list[EmailCampaign]
    blog_outlines: list[BlogOutline]
    content_calendar: list[CalendarEntry]
