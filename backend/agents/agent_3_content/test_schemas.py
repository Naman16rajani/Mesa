"""Unit tests for Agent 3 Pydantic schemas (no LLM)."""

from agents.agent_3_content.schemas import BlogOutline, ContentOutput


def _minimal_content_payload(**blog_outline_overrides):
    base = {
        "social_posts": [
            {
                "segment": "S",
                "platform": "LinkedIn",
                "post_copy": "x",
                "hashtags": ["#a"],
                "cta": "c",
            }
        ],
        "email_campaigns": [
            {
                "segment": "S",
                "subject": "sub",
                "preview_text": "p",
                "body": "b",
                "cta": "c",
            }
        ],
        "blog_outlines": [
            {
                "title": "How Out-of-State First-Gen Black Families Save 30k at CSUEB",
                "target_keyword": "affordable CSU in-state tuition for Black students",
                "sections": [
                    "FAFSA Debt Trap Exposed: $7,989 vs Flagships",
                    "9.3% Black in Top 2 Mobility",
                    "80% ROI Proof",
                    "The $30k Escape Plan",
                ],
                "audience_segment": "seg",
            }
        ],
        "content_calendar": [
            {
                "timing": "Week 1 - Monday",
                "channel": "LinkedIn",
                "content_type": "Social Post",
                "content_ref": "ref",
                "segment": "S",
            }
        ],
    }
    blog = {**base["blog_outlines"][0], **blog_outline_overrides}
    base["blog_outlines"] = [blog]
    return base


def test_content_output_coerces_sections_csv_string():
    """Regression: LLM sometimes returns one comma-separated string instead of a JSON array."""
    bad_sections = (
        "FAFSA Debt Trap Exposed 7,989 vs Flagships, "
        "9.3 Black in Top 2 Mobility, 80 ROI Proof, 30 Escape Plan"
    )
    data = _minimal_content_payload(sections=bad_sections)
    out = ContentOutput(**data)
    assert len(out.blog_outlines) == 1
    assert len(out.blog_outlines[0].sections) == 4
    assert out.blog_outlines[0].sections[0] == "FAFSA Debt Trap Exposed 7,989 vs Flagships"
    assert out.blog_outlines[0].sections[-1] == "30 Escape Plan"


def test_blog_outline_sections_list_passthrough():
    data = _minimal_content_payload()
    out = ContentOutput(**data)
    assert len(out.blog_outlines[0].sections) == 4


def test_blog_outline_sections_empty_string():
    b = BlogOutline(
        title="t",
        target_keyword="k",
        sections="   ",
        audience_segment="s",
    )
    assert b.sections == []


def test_blog_outline_sections_newline_split():
    b = BlogOutline(
        title="t",
        target_keyword="k",
        sections="First line\nSecond line",
        audience_segment="s",
    )
    assert b.sections == ["First line", "Second line"]
