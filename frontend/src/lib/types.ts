export type OptionKey = "A" | "B" | "C" | "D";
export type SampleExamOptionKey = "A" | "B" | "C" | "D" | "E";
export type KLevelFilter = "ALL" | "K1" | "K2" | "K3";
export type QuestionScope = "section" | "chapter" | "full_syllabus" | "missed_los";
export type ExamMode = "practice" | "mock_exam";

export interface LearningObjective {
  lo_code: string;
  k_level: string;
  description: string;
  chapter: number;
  section_id: string;
  page_number: number;
}

export interface PageSegment {
  page_number: number;
  text: string;
}

export interface SectionSummary {
  section_id: string;
  title: string;
  level: number;
  chapter: number;
  chapter_title: string;
  parent_section_id?: string | null;
  page_start: number;
  page_end: number;
  k_levels: string[];
  lo_codes: string[];
  learning_objectives: LearningObjective[];
  chunk_count: number;
  verbatim_text?: string | null;
  page_segments: PageSegment[];
}

export interface ChapterNode {
  chapter: number;
  section_id: string;
  title: string;
  page_start: number;
  page_end: number;
  lo_count: number;
  sections: SectionSummary[];
}

export interface SyllabusMetadata {
  syllabus_id: string;
  filename: string;
  title: string;
  version: string;
  total_pages: number;
  total_chapters: number;
  total_sections: number;
  total_los: number;
  total_chunks: number;
  embedding_provider: string;
  uploaded_at: string;
}

export interface AppStatusResponse {
  status: string;
  syllabus_loaded: boolean;
  syllabus: SyllabusMetadata | null;
  llm_configured: boolean;
  llm_provider: string | null;
  llm_model: string | null;
  embedding_provider: string;
  missed_lo_count: number;
}

export interface UploadResponse {
  status: string;
  message: string;
  syllabus: SyllabusMetadata;
  chapters: ChapterNode[];
}

export interface SectionsResponse {
  syllabus: SyllabusMetadata | null;
  chapters: ChapterNode[];
  sections: SectionSummary[];
}

export interface SearchResultItem {
  chunk_id: string;
  score: number;
  chapter: number;
  chapter_title: string;
  section_id: string;
  section_title: string;
  lo_code: string;
  k_level: string;
  page_number: number;
  page_end: number;
  snippet: string;
}

export interface SearchResponse {
  query: string;
  results: SearchResultItem[];
}

export interface ExplainSectionCitation {
  exact_source_quote: string;
  page_number: number;
  section_id: string;
  verified: boolean;
}

export interface ExplainSectionResponse {
  section_id: string;
  section_title: string;
  page_range: string;
  explanation: string;
  analogy: string | null;
  exam_tips: string[];
  citations: ExplainSectionCitation[];
  not_found_in_syllabus: boolean;
}

export interface PublicQuestion {
  question_id: string;
  stem: string;
  options: Record<OptionKey, string>;
  lo_code: string;
  k_level: string;
  chapter: number;
  chapter_title: string;
  section_id: string;
  section_title: string;
  verified: boolean;
}

export interface GenerateQuestionsRequest {
  scope: QuestionScope;
  section_id?: string | null;
  chapter?: number | null;
  lo_codes?: string[] | null;
  count: number;
  k_level: KLevelFilter;
  mode: ExamMode;
}

export interface SkippedQuestionItem {
  section_id: string;
  page_number: number;
  reason: string;
}

export interface GenerateQuestionsResponse {
  exam_set_id: string;
  mode: ExamMode;
  scope: QuestionScope;
  requested_count: number;
  generated_count: number;
  rejected_unverified_count: number;
  skipped_items: SkippedQuestionItem[];
  time_limit_minutes: number | null;
  pass_threshold_percent: number;
  pass_threshold_count: number | null;
  questions: PublicQuestion[];
}

export interface OptionBreakdown {
  option: OptionKey;
  is_correct: boolean;
  explanation: string;
  exact_source_quote: string;
  page_number: number;
  quote_verified: boolean;
}

export interface VerificationReport {
  verified: boolean;
  matched_chunk_id: string;
  verified_page_number: number;
  quote_match_type: "exact" | "whitespace_normalized" | "partial_verified";
  options_verified_count: number;
  total_options: number;
}

export interface VerifiedAnswerResult {
  question_id: string;
  stem: string;
  options: Record<OptionKey, string>;
  selected_option: OptionKey | null;
  correct_option: OptionKey;
  is_correct: boolean;
  lo_code: string;
  k_level: string;
  chapter: number;
  chapter_title: string;
  section_id: string;
  section_title: string;
  exact_source_quote: string;
  page_number: number;
  option_breakdowns: Record<OptionKey, OptionBreakdown>;
  verification: VerificationReport;
}

export interface ChapterScoreBreakdown {
  chapter: number;
  chapter_title: string;
  correct: number;
  total: number;
  percent: number;
}

export interface KLevelScoreBreakdown {
  k_level: string;
  correct: number;
  total: number;
  percent: number;
}

export interface ExamScoreSummary {
  total_questions: number;
  answered_questions: number;
  correct_count: number;
  incorrect_count: number;
  score_percent: number;
  passed: boolean;
  pass_threshold_percent: number;
  pass_threshold_count: number;
  elapsed_seconds: number | null;
  by_chapter: ChapterScoreBreakdown[];
  by_k_level: KLevelScoreBreakdown[];
  newly_missed_los: string[];
}

export interface VerifyAnswerResponse {
  mode: ExamMode;
  results: VerifiedAnswerResult[];
  summary: ExamScoreSummary;
}

export interface MissedQuote {
  quote: string;
  page_number?: number | null;
  section_id?: string | null;
}

export interface MissedLORecord {
  lo_code: string;
  k_level: string;
  description: string;
  chapter: number;
  section_id: string;
  section_title: string;
  attempts: number;
  correct_count: number;
  missed_count: number;
  consecutive_correct: number;
  needs_review: boolean;
  missed_quotes?: MissedQuote[];
  last_missed_at: string | null;
  last_attempted_at: string | null;
}

export interface MissedLOsResponse {
  total_missed_los: number;
  items: MissedLORecord[];
}

// ---------------------------------------------------------------------------
// Official Sample Exams (ASTQB / ISTQB Paired PDFs)
// ---------------------------------------------------------------------------

export interface SampleExamSummary {
  exam_id: string;
  title: string;
  questions_filename: string;
  answers_filename: string;
  total_pages: number;
  question_count: number;
  attempts_count: number;
  best_score_percent: number | null;
  best_passed: boolean | null;
  warnings: string[];
  created_at: string;
}

export interface SampleExamUploadResponse {
  status: string;
  message: string;
  exam: SampleExamSummary;
  parsed_count: number;
  warnings: string[];
}

export interface SampleExamListResponse {
  exams: SampleExamSummary[];
}

export interface SampleExamPublicQuestion {
  question_id: string;
  question_number: number;
  stem: string;
  options: Partial<Record<SampleExamOptionKey, string>>;
  page_number: number;
  page_numbers?: number[];
  has_graphical_options?: boolean;
  lo_code: string;
  k_level: string;
  select_count: number;
}

export interface SampleExamDetailResponse {
  exam: SampleExamSummary;
  questions: SampleExamPublicQuestion[];
}

export interface SampleExamQuestionResult {
  question_id: string;
  question_number: number;
  stem: string;
  options: Partial<Record<SampleExamOptionKey, string>>;
  page_number: number;
  page_numbers?: number[];
  has_graphical_options?: boolean;
  select_count: number;
  selected_option: string | null;
  selected_options: SampleExamOptionKey[];
  correct_option: string;
  correct_options: SampleExamOptionKey[];
  is_correct: boolean;
  official_explanation: string;
  lo_code: string;
  k_level: string;
  added_to_missed_los: boolean;
  syllabus_section_id: string | null;
  syllabus_section_title: string | null;
  syllabus_page_number: number | null;
}

export interface SampleExamSubmitResponse {
  attempt_id: string;
  exam_id: string;
  title: string;
  total_questions: number;
  answered_questions: number;
  correct_count: number;
  failed_count: number;
  score_percent: number;
  passed: boolean;
  pass_threshold_percent: number;
  pass_threshold_count: number;
  elapsed_seconds: number | null;
  newly_missed_los: string[];
  results: SampleExamQuestionResult[];
}
