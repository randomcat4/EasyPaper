from src.agents.vlm_review_agent.models import IssueSeverity, IssueType, LayoutIssue, VLMReviewResult
from src.agents.vlm_review_agent.vlm_review_agent import VLMReviewAgent


def test_high_overlap_issue_is_blocking_layout_issue() -> None:
    agent = VLMReviewAgent.__new__(VLMReviewAgent)
    issue = LayoutIssue(
        issue_type=IssueType.BAD_FIGURE,
        severity=IssueSeverity.HIGH,
        description="Figure overlaps the adjacent text column.",
        page_number=6,
    )

    assert agent._is_blocking_layout_issue(issue) is True


def test_high_table_wrong_span_is_blocking_layout_issue() -> None:
    agent = VLMReviewAgent.__new__(VLMReviewAgent)
    issue = LayoutIssue(
        issue_type=IssueType.TABLE_WRONG_SPAN,
        severity=IssueSeverity.HIGH,
        description="Table 1 is visibly too wide for a single column.",
        page_number=3,
    )

    assert agent._is_blocking_layout_issue(issue) is True


def test_high_table_float_page_is_blocking_layout_issue() -> None:
    agent = VLMReviewAgent.__new__(VLMReviewAgent)
    issue = LayoutIssue(
        issue_type=IssueType.TABLE_FLOAT_PAGE,
        severity=IssueSeverity.HIGH,
        description="Page contains only two tables with large unused whitespace.",
        page_number=8,
    )

    assert agent._is_blocking_layout_issue(issue) is True


def test_medium_table_typography_issue_is_not_blocking_layout_issue() -> None:
    agent = VLMReviewAgent.__new__(VLMReviewAgent)
    issue = LayoutIssue(
        issue_type=IssueType.TABLE_UNREADABLE_SHRINKAGE,
        severity=IssueSeverity.MEDIUM,
        description="Table font is marginally smaller than surrounding text.",
        page_number=4,
    )

    assert agent._is_blocking_layout_issue(issue) is False


def test_high_table_font_inconsistency_is_warning_without_layout_conflict() -> None:
    agent = VLMReviewAgent.__new__(VLMReviewAgent)
    issue = LayoutIssue(
        issue_type=IssueType.TABLE_FONT_INCONSISTENT,
        severity=IssueSeverity.HIGH,
        description="Adjacent tables use visibly inconsistent font sizes.",
        page_number=4,
    )

    assert agent._is_blocking_layout_issue(issue) is False


def test_high_table_oversized_font_is_warning_without_layout_conflict() -> None:
    agent = VLMReviewAgent.__new__(VLMReviewAgent)
    issue = LayoutIssue(
        issue_type=IssueType.TABLE_OVERSIZED_FONT,
        severity=IssueSeverity.HIGH,
        description="Table font is much larger than surrounding body text.",
        page_number=4,
    )

    assert agent._is_blocking_layout_issue(issue) is False


def test_high_table_font_issue_blocks_when_it_overlaps_body_text() -> None:
    agent = VLMReviewAgent.__new__(VLMReviewAgent)
    issue = LayoutIssue(
        issue_type=IssueType.TABLE_OVERSIZED_FONT,
        severity=IssueSeverity.HIGH,
        description="Table font is oversized and overlaps surrounding body text.",
        page_number=4,
    )

    assert agent._is_blocking_layout_issue(issue) is True


def test_vlm_result_carries_typed_layout_repair_fields() -> None:
    issue = LayoutIssue(
        issue_type=IssueType.MARGIN_VIOLATION,
        severity=IssueSeverity.HIGH,
        description="Content extends beyond margin.",
        page_number=2,
    )

    result = VLMReviewResult(
        passed=False,
        total_pages=8,
        needs_layout_repair=True,
        blocking_layout_issues=[issue],
    )

    dumped = result.model_dump()
    assert dumped["needs_layout_repair"] is True
    assert dumped["blocking_layout_issues"][0]["issue_type"] == "margin_violation"
