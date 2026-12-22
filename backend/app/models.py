"""Pydantic schemas for API requests, responses, and domain objects."""

from __future__ import annotations

from typing import Literal
from pydantic import BaseModel, Field


OptionKey = Literal["A", "B", "C", "D"]
SampleExamOptionKey = Literal["A", "B", "C", "D", "E"]
KLevel = Literal["K1", "K2", "K3"]
KLevelFilter = Literal["ALL", "K1", "K2", "K3"]
QuestionScope = Literal["section", "chapter", "full_syllabus", "missed_los"]
ExamMode = Literal["practice", "mock_exam"]


# ---------------------------------------------------------------------------
# Syllabus & Reviewer Models
# ---------------------------------------------------------------------------

class LearningObjective(BaseModel):
    lo_code: str
    k_level: str
    description: str
    chapter: int
    section_id: str
    page_number: int


class PageSegment(BaseModel):
    page_number: int
    text: str


class SectionRecord(BaseModel):
    section_id: str
    title: str
    level: int  # 1 = Chapter, 2 = Section (1.1), 3 = Subsection (1.1.1)
    chapter: int
    chapter_title: str
    parent_section_id: str | None = None
    page_start: int
    page_end: int
    verbatim_text: str
    page_segments: list[PageSegment] = Field(default_factory=list)
    learning_objectives: list[LearningObjective] = Field(default_factory=list)
    k_levels: list[str] = Field(default_factory=list)
    lo_codes: list[str] = Field(default_factory=list)
    chunk_count: int = 0


class SectionSummary(BaseModel):
    section_id: str
    title: str
    level: int
    chapter: int
    chapter_title: str
    parent_section_id: str | None = None
    page_start: int
    page_end: int
    k_levels: list[str] = Field(default_factory=list)
    lo_codes: list[str] = Field(default_factory=list)
    learning_objectives: list[LearningObjective] = Field(default_factory=list)
    chunk_count: int = 0
    verbatim_text: str | None = None
    page_segments: list[PageSegment] = Field(default_factory=list)


class ChapterNode(BaseModel):
    chapter: int
    section_id: str
    title: str
    page_start: int
    page_end: int
    lo_count: int
    sections: list[SectionSummary] = Field(default_factory=list)


class SyllabusMetadata(BaseModel):
    syllabus_id: str
    filename: str
    title: str
    version: str
    total_pages: int
    total_chapters: int
    total_sections: int
    total_los: int
    total_chunks: int
    embedding_provider: str
    uploaded_at: str


class UploadResponse(BaseModel):
    status: str
    message: str
    syllabus: SyllabusMetadata
    chapters: list[ChapterNode]


class SectionsResponse(BaseModel):
    syllabus: SyllabusMetadata | None = None
    chapters: list[ChapterNode] = Field(default_factory=list)
    sections: list[SectionSummary] = Field(default_factory=list)


class SearchResultItem(BaseModel):
    chunk_id: str
    score: float
    chapter: int
    chapter_title: str
    section_id: str
    section_title: str
    lo_code: str
    k_level: str
    page_number: int
    page_end: int
    snippet: str


class SearchResponse(BaseModel):
    query: str
    results: list[SearchResultItem]


# ---------------------------------------------------------------------------
# Instructor Explanation Drawer
# ---------------------------------------------------------------------------

class ExplainSectionRequest(BaseModel):
    section_id: str
    user_question: str | None = Field(
        default=None,
        description="Optional follow-up question strictly grounded in the uploaded syllabus.",
    )


class ExplainSectionResponse(BaseModel):
    section_id: str
    section_title: str
    page_range: str
    explanation: str
    analogy: str | None = None
    exam_tips: list[str] = Field(default_factory=list)
    citations: list[dict] = Field(default_factory=list)
    not_found_in_syllabus: bool = False


# ---------------------------------------------------------------------------
# Question Generation & Anti-Hallucination Verification
# ---------------------------------------------------------------------------

class OptionBreakdown(BaseModel):
    option: OptionKey
    is_correct: bool
    explanation: str
    exact_source_quote: str
    page_number: int
    quote_verified: bool = True


class VerificationReport(BaseModel):
    verified: bool
    matched_chunk_id: str
    verified_page_number: int
    quote_match_type: Literal["exact", "whitespace_normalized", "partial_verified"]
    options_verified_count: int
    total_options: int = 4


class PublicQuestion(BaseModel):
    """Question payload sent to frontend BEFORE answer submission (no answer leak)."""

    question_id: str
    stem: str
    options: dict[OptionKey, str]
    lo_code: str
    k_level: str
    chapter: int
    chapter_title: str
    section_id: str
    section_title: str
    verified: bool = True


class FullQuestionRecord(PublicQuestion):
    """Complete verified question persisted server-side until submission."""

    correct_option: OptionKey
    exact_source_quote: str
    page_number: int
    option_breakdowns: dict[OptionKey, OptionBreakdown]
    verification: VerificationReport


class GenerateQuestionsRequest(BaseModel):
    scope: QuestionScope = "section"
    section_id: str | None = None
    chapter: int | None = None
    lo_codes: list[str] | None = None
    count: int = Field(default=5, ge=1, le=40)
    k_level: KLevelFilter = "ALL"
    mode: ExamMode = "practice"


class SkippedQuestionItem(BaseModel):
    section_id: str
    page_number: int
    reason: str


class GenerateQuestionsResponse(BaseModel):
    exam_set_id: str
    mode: ExamMode
    scope: QuestionScope
    requested_count: int
    generated_count: int
    rejected_unverified_count: int = 0
    skipped_items: list[SkippedQuestionItem] = Field(default_factory=list)
    time_limit_minutes: int | None = None
    pass_threshold_percent: float = 65.0
    pass_threshold_count: int | None = None
    questions: list[PublicQuestion]


# ---------------------------------------------------------------------------
# Answer Verification & Missed LO Tracking
# ---------------------------------------------------------------------------

class SubmittedAnswerItem(BaseModel):
    question_id: str
    selected_option: OptionKey | None = None


class VerifyAnswerRequest(BaseModel):
    mode: ExamMode = "practice"
    exam_set_id: str | None = None
    elapsed_seconds: int | None = None
    answers: list[SubmittedAnswerItem] = Field(min_length=1)


class VerifiedAnswerResult(BaseModel):
    question_id: str
    stem: str
    options: dict[OptionKey, str]
    selected_option: OptionKey | None
    correct_option: OptionKey
    is_correct: bool
    lo_code: str
    k_level: str
    chapter: int
    chapter_title: str
    section_id: str
    section_title: str
    exact_source_quote: str
    page_number: int
    option_breakdowns: dict[OptionKey, OptionBreakdown]
    verification: VerificationReport


class ChapterScoreBreakdown(BaseModel):
    chapter: int
    chapter_title: str
    correct: int
    total: int
    percent: float


class KLevelScoreBreakdown(BaseModel):
    k_level: str
    correct: int
    total: int
    percent: float


class ExamScoreSummary(BaseModel):
    total_questions: int
    answered_questions: int
    correct_count: int
    incorrect_count: int
    score_percent: float
    passed: bool
    pass_threshold_percent: float = 65.0
    pass_threshold_count: int
    elapsed_seconds: int | None = None
    by_chapter: list[ChapterScoreBreakdown] = Field(default_factory=list)
    by_k_level: list[KLevelScoreBreakdown] = Field(default_factory=list)
    newly_missed_los: list[str] = Field(default_factory=list)


class VerifyAnswerResponse(BaseModel):
    mode: ExamMode
    results: list[VerifiedAnswerResult]
    summary: ExamScoreSummary


class MissedQuote(BaseModel):
    quote: str
    page_number: int | None = None
    section_id: str | None = None


class MissedLORecord(BaseModel):
    lo_code: str
    k_level: str
    description: str
    chapter: int
    section_id: str
    section_title: str
    attempts: int
    correct_count: int
    missed_count: int
    consecutive_correct: int
    needs_review: bool
    missed_quotes: list[MissedQuote] = Field(default_factory=list)
    last_missed_at: str | None = None
    last_attempted_at: str | None = None


class MissedLOsResponse(BaseModel):
    total_missed_los: int
    items: list[MissedLORecord]


class AppStatusResponse(BaseModel):
    status: str
    syllabus_loaded: bool
    syllabus: SyllabusMetadata | None = None
    llm_configured: bool
    llm_provider: str | None = None
    llm_model: str | None = None
    embedding_provider: str
    missed_lo_count: int = 0


# ---------------------------------------------------------------------------
# Official Sample Exams (ASTQB / ISTQB Paired PDFs)
# ---------------------------------------------------------------------------

class SampleExamSummary(BaseModel):
    exam_id: str
    title: str
    questions_filename: str
    answers_filename: str
    total_pages: int
    question_count: int
    attempts_count: int = 0
    best_score_percent: float | None = None
    best_passed: bool | None = None
    warnings: list[str] = Field(default_factory=list)
    created_at: str


class SampleExamUploadResponse(BaseModel):
    status: str
    message: str
    exam: SampleExamSummary
    parsed_count: int
    warnings: list[str] = Field(default_factory=list)


class SampleExamListResponse(BaseModel):
    exams: list[SampleExamSummary] = Field(default_factory=list)


class SampleExamPublicQuestion(BaseModel):
    """Sample exam question sent BEFORE submission — never exposes correct_option or explanation."""

    question_id: str
    question_number: int
    stem: str
    options: dict[SampleExamOptionKey, str]
    page_number: int
    page_numbers: list[int] = Field(default_factory=list)
    has_graphical_options: bool = False
    lo_code: str = ""
    k_level: str = ""
    select_count: int = 1


class SampleExamDetailResponse(BaseModel):
    exam: SampleExamSummary
    questions: list[SampleExamPublicQuestion] = Field(default_factory=list)


class SampleExamSubmittedAnswer(BaseModel):
    question_id: str | None = None
    question_number: int | None = None
    selected_option: str | None = None
    selected_options: list[SampleExamOptionKey] | None = None


class SampleExamSubmitRequest(BaseModel):
    answers: list[SampleExamSubmittedAnswer] = Field(default_factory=list)
    elapsed_seconds: int | None = None


class SampleExamQuestionResult(BaseModel):
    question_id: str
    question_number: int
    stem: str
    options: dict[SampleExamOptionKey, str]
    page_number: int
    page_numbers: list[int] = Field(default_factory=list)
    has_graphical_options: bool = False
    select_count: int = 1
    selected_option: str | None = None
    selected_options: list[SampleExamOptionKey] = Field(default_factory=list)
    correct_option: str
    correct_options: list[SampleExamOptionKey] = Field(default_factory=list)
    is_correct: bool
    official_explanation: str = ""
    lo_code: str = ""
    k_level: str = ""
    added_to_missed_los: bool = False
    syllabus_section_id: str | None = None
    syllabus_section_title: str | None = None
    syllabus_page_number: int | None = None


class SampleExamSubmitResponse(BaseModel):
    attempt_id: str
    exam_id: str
    title: str
    total_questions: int
    answered_questions: int
    correct_count: int
    failed_count: int
    score_percent: float
    passed: bool
    pass_threshold_percent: float = 65.0
    pass_threshold_count: int
    elapsed_seconds: int | None = None
    newly_missed_los: list[str] = Field(default_factory=list)
    results: list[SampleExamQuestionResult] = Field(default_factory=list)
