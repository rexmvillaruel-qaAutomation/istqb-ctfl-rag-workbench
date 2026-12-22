"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  AlertTriangle,
  ArrowLeft,
  Award,
  BookOpen,
  CheckCircle2,
  Clock,
  Eye,
  FileImage,
  FileText,
  Flag,
  Loader2,
  Play,
  RotateCcw,
  Target,
  Trash2,
  UploadCloud,
  X,
  XCircle,
} from "lucide-react";
import {
  deleteSampleExam,
  fetchSampleExamDetail,
  fetchSampleExams,
  getSampleExamPageImageUrl,
  submitSampleExam,
  uploadSampleExam,
} from "@/lib/api";
import type {
  SampleExamOptionKey,
  SampleExamPublicQuestion,
  SampleExamQuestionResult,
  SampleExamSubmitResponse,
  SampleExamSummary,
} from "@/lib/types";

const ALL_OPTION_KEYS: SampleExamOptionKey[] = ["A", "B", "C", "D", "E"];
const DEFAULT_TIMER_SECONDS = 60 * 60; // 60 minutes

function getOrderedOptionKeys(
  options: Partial<Record<SampleExamOptionKey, string>>
): SampleExamOptionKey[] {
  return ALL_OPTION_KEYS.filter(
    (k) => typeof options[k] === "string" && options[k]!.length > 0
  );
}

function getQuestionPageNumbers(q: {
  page_number: number;
  page_numbers?: number[];
}): number[] {
  if (q.page_numbers && q.page_numbers.length > 0) {
    return Array.from(new Set(q.page_numbers)).sort((a, b) => a - b);
  }
  return [q.page_number];
}

function formatPageRangeLabel(pages: number[]): string {
  if (pages.length <= 1) {
    return `PDF p. ${pages[0] ?? 1}`;
  }
  const contiguous = pages.every((p, idx) => idx === 0 || p === pages[idx - 1] + 1);
  if (contiguous) {
    return `PDF pp. ${pages[0]}–${pages[pages.length - 1]}`;
  }
  return `PDF pp. ${pages.join(", ")}`;
}

function hasGraphicalOptionsFlag(q: {
  has_graphical_options?: boolean;
  options: Partial<Record<SampleExamOptionKey, string>>;
}): boolean {
  if (q.has_graphical_options) return true;
  return Object.values(q.options).some(
    (val) => typeof val === "string" && /see original pdf page/i.test(val)
  );
}

interface SampleExamTabProps {
  syllabusLoaded: boolean;
  onRefreshMissedLOs: () => Promise<void>;
  onJumpToSection: (sectionId: string, pageNumber?: number) => void;
  onRetestMissedLOs: () => void;
  retestingMissed: boolean;
}

function formatClock(totalSeconds: number): string {
  const safe = Math.max(0, totalSeconds);
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

function formatDuration(seconds: number | null): string {
  if (seconds === null || seconds === undefined) return "—";
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins}m ${String(secs).padStart(2, "0")}s`;
}

export function SampleExamTab({
  syllabusLoaded,
  onRefreshMissedLOs,
  onJumpToSection,
  onRetestMissedLOs,
  retestingMissed,
}: SampleExamTabProps) {
  // Exam library state
  const [exams, setExams] = useState<SampleExamSummary[]>([]);
  const [loadingList, setLoadingList] = useState(true);
  const [listError, setListError] = useState<string | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);

  // Upload panel state
  const [uploadOpen, setUploadOpen] = useState(false);
  const [uploadTitle, setUploadTitle] = useState("");
  const [questionsFile, setQuestionsFile] = useState<File | null>(null);
  const [answersFile, setAnswersFile] = useState<File | null>(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadNotice, setUploadNotice] = useState<{
    message: string;
    warnings: string[];
  } | null>(null);

  // Active exam-taking state
  const [activeExam, setActiveExam] = useState<SampleExamSummary | null>(null);
  const [questions, setQuestions] = useState<SampleExamPublicQuestion[]>([]);
  const [loadingExam, setLoadingExam] = useState(false);
  const [selections, setSelections] = useState<Record<string, SampleExamOptionKey[]>>({});
  const [flagged, setFlagged] = useState<Record<string, boolean>>({});
  const [timerEnabled, setTimerEnabled] = useState<boolean>(false);
  const [secondsRemaining, setSecondsRemaining] = useState<number>(DEFAULT_TIMER_SECONDS);
  const [confirmSubmitOpen, setConfirmSubmitOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const autoSubmittedRef = useRef(false);

  // Post-submission review state
  const [submissionResult, setSubmissionResult] =
    useState<SampleExamSubmitResponse | null>(null);
  const [reviewFilter, setReviewFilter] = useState<"all" | "failed">("all");

  // Original PDF page image preview modal & inline graphical-option collapse state
  const [previewPage, setPreviewPage] = useState<{
    examId: string;
    pageNumbers: number[];
    questionNumber: number;
  } | null>(null);
  const [collapsedGraphical, setCollapsedGraphical] = useState<Record<string, boolean>>({});

  const loadExams = useCallback(async () => {
    setLoadingList(true);
    setListError(null);
    try {
      const res = await fetchSampleExams();
      setExams(res.exams);
    } catch (err) {
      setListError(
        err instanceof Error ? err.message : "Failed to load uploaded sample exams."
      );
    } finally {
      setLoadingList(false);
    }
  }, []);

  useEffect(() => {
    void loadExams();
  }, [loadExams]);

  const timerRunning =
    Boolean(activeExam) &&
    questions.length > 0 &&
    submissionResult === null &&
    timerEnabled;

  useEffect(() => {
    if (!timerRunning) return;
    const id = window.setInterval(() => {
      setSecondsRemaining((prev) => {
        if (prev <= 1) {
          window.clearInterval(id);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearInterval(id);
  }, [timerRunning]);

  useEffect(() => {
    if (timerRunning && secondsRemaining === 0 && !autoSubmittedRef.current) {
      autoSubmittedRef.current = true;
      void handleSubmitExam();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [timerRunning, secondsRemaining]);

  const answeredCount = useMemo(
    () =>
      questions.filter((q) => {
        const chosen = selections[q.question_id] ?? [];
        const required = Math.max(1, q.select_count || 1);
        return chosen.length >= required;
      }).length,
    [questions, selections]
  );

  function handleSelectOption(
    question: SampleExamPublicQuestion,
    key: SampleExamOptionKey
  ) {
    const required = Math.max(1, question.select_count || 1);
    setSelections((prev) => {
      const current = prev[question.question_id] ?? [];
      if (required <= 1) {
        return {
          ...prev,
          [question.question_id]: [key],
        };
      }
      // Multi-select (e.g. "Select TWO options"): toggle up to `required` choices
      if (current.includes(key)) {
        return {
          ...prev,
          [question.question_id]: current.filter((item) => item !== key),
        };
      }
      if (current.length >= required) {
        return prev;
      }
      const next = [...current, key].sort(
        (a, b) => ALL_OPTION_KEYS.indexOf(a) - ALL_OPTION_KEYS.indexOf(b)
      );
      return {
        ...prev,
        [question.question_id]: next,
      };
    });
  }

  const unansweredCount = questions.length - answeredCount;

  const visibleResults = useMemo<SampleExamQuestionResult[]>(() => {
    if (!submissionResult) return [];
    if (reviewFilter === "failed") {
      return submissionResult.results.filter((r) => !r.is_correct);
    }
    return submissionResult.results;
  }, [submissionResult, reviewFilter]);

  async function handleUploadSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (!uploadTitle.trim()) {
      setUploadError("Please enter a title for this sample exam.");
      return;
    }
    if (!questionsFile || !answersFile) {
      setUploadError("Please select both the Questions PDF and the Answers PDF.");
      return;
    }

    setUploading(true);
    setUploadError(null);
    setUploadNotice(null);
    try {
      const res = await uploadSampleExam(uploadTitle.trim(), questionsFile, answersFile);
      setUploadNotice({
        message: res.message,
        warnings: res.warnings,
      });
      setUploadTitle("");
      setQuestionsFile(null);
      setAnswersFile(null);
      setUploadOpen(false);
      await loadExams();
    } catch (err) {
      setUploadError(
        err instanceof Error ? err.message : "Failed to upload and parse sample exam."
      );
    } finally {
      setUploading(false);
    }
  }

  async function handleStartExam(examId: string) {
    setLoadingExam(true);
    setListError(null);
    setSubmitError(null);
    setSubmissionResult(null);
    setConfirmSubmitOpen(false);
    setReviewFilter("all");
    autoSubmittedRef.current = false;

    try {
      const detail = await fetchSampleExamDetail(examId);
      setActiveExam(detail.exam);
      setQuestions(detail.questions);
      setSelections({});
      setFlagged({});
      setCollapsedGraphical({});
      setSecondsRemaining(DEFAULT_TIMER_SECONDS);
    } catch (err) {
      setListError(
        err instanceof Error ? err.message : "Failed to load sample exam questions."
      );
    } finally {
      setLoadingExam(false);
    }
  }

  async function handleDeleteExam(examId: string) {
    setDeletingId(examId);
    setListError(null);
    try {
      await deleteSampleExam(examId);
      if (activeExam?.exam_id === examId) {
        setActiveExam(null);
        setQuestions([]);
        setSubmissionResult(null);
      }
      await loadExams();
    } catch (err) {
      setListError(err instanceof Error ? err.message : "Failed to delete sample exam.");
    } finally {
      setDeletingId(null);
    }
  }

  async function handleSubmitExam() {
    if (!activeExam || questions.length === 0) return;
    setSubmitting(true);
    setConfirmSubmitOpen(false);
    setSubmitError(null);

    const elapsed = timerEnabled
      ? Math.max(1, DEFAULT_TIMER_SECONDS - secondsRemaining)
      : null;

    try {
      const res = await submitSampleExam(activeExam.exam_id, {
        elapsed_seconds: elapsed,
        answers: questions.map((q) => {
          const chosen = selections[q.question_id] ?? [];
          return {
            question_id: q.question_id,
            question_number: q.question_number,
            selected_option: chosen.length > 0 ? chosen.join(", ") : null,
            selected_options: chosen,
          };
        }),
      });
      setSubmissionResult(res);
      setReviewFilter("all");
      await Promise.all([onRefreshMissedLOs(), loadExams()]);
    } catch (err) {
      setSubmitError(err instanceof Error ? err.message : "Failed to grade sample exam.");
    } finally {
      setSubmitting(false);
    }
  }

  function handleExitToLibrary() {
    setActiveExam(null);
    setQuestions([]);
    setSelections({});
    setFlagged({});
    setSubmissionResult(null);
    setConfirmSubmitOpen(false);
    setSubmitError(null);
  }

  function scrollToQuestion(qNum: number) {
    const el = document.getElementById(`sample-exam-q-${qNum}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  const timerColorClass =
    secondsRemaining <= 180
      ? "border-terracotta-300 bg-terracotta-50 text-terracotta-700"
      : secondsRemaining <= 600
      ? "border-amberwarm-200 bg-amberwarm-50 text-amberwarm-700"
      : "border-cream-300 bg-white text-charcoal-800";

  return (
    <div className="space-y-4">
      {/* Original PDF Page Lightbox Modal (for K3 tables & diagrams) */}
      {previewPage && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-charcoal-950/60 backdrop-blur-[2px] p-4"
          role="dialog"
          aria-modal="true"
          aria-label={`Original ${formatPageRangeLabel(previewPage.pageNumbers)}`}
          onClick={() => setPreviewPage(null)}
        >
          <div
            className="flex max-h-[90vh] w-full max-w-4xl flex-col rounded-2xl border border-cream-300 bg-cream-50 shadow-elevated overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between border-b border-cream-300 bg-cream-100 px-5 py-3">
              <div className="flex items-center gap-2">
                <FileImage className="h-4 w-4 text-sage-700" />
                <span className="text-xs font-semibold text-charcoal-900">
                  Question #{previewPage.questionNumber} — Original Questions PDF (
                  {formatPageRangeLabel(previewPage.pageNumbers)})
                </span>
              </div>
              <button
                type="button"
                onClick={() => setPreviewPage(null)}
                className="rounded-lg p-1.5 text-charcoal-500 hover:bg-cream-200 hover:text-charcoal-900 transition-colors"
                aria-label="Close PDF preview"
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="flex-1 overflow-auto bg-charcoal-900/10 p-4 flex flex-col items-center gap-4">
              {previewPage.pageNumbers.map((pg) => (
                <div key={pg} className="w-full flex flex-col items-center gap-1.5">
                  {previewPage.pageNumbers.length > 1 && (
                    <span className="rounded-md bg-charcoal-900/80 px-2.5 py-0.5 font-mono text-[10.5px] font-semibold text-cream-50">
                      Page {pg}
                    </span>
                  )}
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img
                    src={getSampleExamPageImageUrl(previewPage.examId, pg)}
                    alt={`Questions PDF Page ${pg}`}
                    className="max-w-full h-auto rounded-lg border border-cream-300 bg-white shadow-paper"
                  />
                </div>
              ))}
            </div>
          </div>
        </div>
      )}

      {/* ================================================================= */}
      {/* VIEW 1: SAMPLE EXAMS LIBRARY & UPLOAD PANEL                       */}
      {/* ================================================================= */}
      {!activeExam && (
        <div className="space-y-4">
          {/* Header Action Strip */}
          <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-cream-300 bg-cream-50 px-4 py-3.5 shadow-paper">
            <div className="space-y-0.5 min-w-0">
              <h2 className="text-sm font-semibold text-charcoal-950">
                Official Sample Exams (ASTQB &amp; ISTQB)
              </h2>
              <p className="text-xs text-charcoal-600">
                Upload paired Questions &amp; Answers PDFs, take the full exam with hidden answers,
                and auto-sync missed LOs to your syllabus study tracker.
              </p>
            </div>
            <button
              type="button"
              onClick={() => {
                setUploadOpen((v) => !v);
                setUploadError(null);
              }}
              className="inline-flex items-center gap-1.5 rounded-xl bg-sage-600 px-3.5 py-2 text-xs font-semibold text-white shadow-sm hover:bg-sage-700 transition-colors shrink-0"
            >
              <UploadCloud className="h-3.5 w-3.5" />
              <span>{uploadOpen ? "Hide Upload Form" : "Upload Sample Exam"}</span>
            </button>
          </div>

          {/* Upload Notice / Warnings Banner */}
          {uploadNotice && (
            <div className="rounded-xl border border-sage-200 bg-sage-50/75 px-4 py-3 text-xs space-y-1.5">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-center gap-2 font-semibold text-sage-800">
                  <CheckCircle2 className="h-4 w-4 shrink-0 text-sage-600" />
                  <span>{uploadNotice.message}</span>
                </div>
                <button
                  type="button"
                  onClick={() => setUploadNotice(null)}
                  className="text-charcoal-500 hover:text-charcoal-800"
                  aria-label="Dismiss upload notice"
                >
                  <X className="h-3.5 w-3.5" />
                </button>
              </div>
              {uploadNotice.warnings.length > 0 && (
                <ul className="space-y-1 pl-6 text-[11px] text-amberwarm-700 list-disc">
                  {uploadNotice.warnings.map((w, idx) => (
                    <li key={idx}>{w}</li>
                  ))}
                </ul>
              )}
            </div>
          )}

          {/* Upload Sample Exam Panel */}
          {uploadOpen && (
            <form
              onSubmit={handleUploadSubmit}
              className="rounded-2xl border border-cream-300 bg-cream-50 p-5 shadow-paper space-y-4"
            >
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-charcoal-700">
                  Pair Official Questions PDF + Answers PDF
                </h3>
                <button
                  type="button"
                  onClick={() => setUploadOpen(false)}
                  className="text-charcoal-400 hover:text-charcoal-700"
                  aria-label="Close upload form"
                >
                  <X className="h-4 w-4" />
                </button>
              </div>

              <div className="space-y-1.5">
                <label
                  htmlFor="sample-exam-title"
                  className="block text-xs font-medium text-charcoal-700"
                >
                  Exam Title
                </label>
                <input
                  id="sample-exam-title"
                  type="text"
                  required
                  value={uploadTitle}
                  onChange={(e) => setUploadTitle(e.target.value)}
                  placeholder="e.g., ISTQB CTFL v4.0.1 Sample Exam A or ASTQB Sample Exam 3"
                  className="w-full rounded-xl border border-cream-300 bg-white px-3 py-2 text-xs text-charcoal-900 placeholder:text-charcoal-400 focus:border-sage-500 focus:outline-none focus:ring-2 focus:ring-sage-200"
                />
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                <div className="space-y-1.5">
                  <label
                    htmlFor="sample-exam-questions-pdf"
                    className="block text-xs font-medium text-charcoal-700"
                  >
                    Questions PDF
                  </label>
                  <input
                    id="sample-exam-questions-pdf"
                    type="file"
                    accept=".pdf,application/pdf"
                    required
                    onChange={(e) => setQuestionsFile(e.target.files?.[0] ?? null)}
                    className="block w-full rounded-xl border border-cream-300 bg-white px-2.5 py-2 text-xs text-charcoal-700 file:mr-2.5 file:rounded-lg file:border-0 file:bg-cream-200 file:px-2.5 file:py-1 file:text-[11px] file:font-semibold file:text-charcoal-800 hover:file:bg-cream-300"
                  />
                </div>
                <div className="space-y-1.5">
                  <label
                    htmlFor="sample-exam-answers-pdf"
                    className="block text-xs font-medium text-charcoal-700"
                  >
                    Answers PDF
                  </label>
                  <input
                    id="sample-exam-answers-pdf"
                    type="file"
                    accept=".pdf,application/pdf"
                    required
                    onChange={(e) => setAnswersFile(e.target.files?.[0] ?? null)}
                    className="block w-full rounded-xl border border-cream-300 bg-white px-2.5 py-2 text-xs text-charcoal-700 file:mr-2.5 file:rounded-lg file:border-0 file:bg-cream-200 file:px-2.5 file:py-1 file:text-[11px] file:font-semibold file:text-charcoal-800 hover:file:bg-cream-300"
                  />
                </div>
              </div>

              {uploadError && (
                <div className="flex items-start gap-2 rounded-lg border border-terracotta-200 bg-terracotta-50 px-3 py-2 text-xs text-terracotta-700">
                  <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
                  <span>{uploadError}</span>
                </div>
              )}

              <div className="flex items-center justify-between gap-2 pt-1">
                <span className="text-[11px] text-charcoal-500">
                  Stored locally in gitignored <code className="font-mono">backend/uploads/sample_exams/</code>
                </span>
                <button
                  type="submit"
                  disabled={uploading}
                  className="inline-flex items-center gap-2 rounded-xl bg-charcoal-900 px-4 py-2 text-xs font-semibold text-cream-50 hover:bg-charcoal-800 disabled:opacity-50 transition-colors"
                >
                  {uploading ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      Parsing &amp; Pairing PDFs...
                    </>
                  ) : (
                    <>
                      <UploadCloud className="h-3.5 w-3.5" />
                      Import Sample Exam
                    </>
                  )}
                </button>
              </div>
            </form>
          )}

          {listError && (
            <div className="flex items-start gap-2 rounded-xl border border-terracotta-200 bg-terracotta-50 px-4 py-3 text-xs text-terracotta-700">
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{listError}</span>
            </div>
          )}

          {/* Uploaded Sample Exams Selector List */}
          {loadingList || loadingExam ? (
            <div className="flex items-center justify-center gap-2 py-16 text-xs text-charcoal-500">
              <Loader2 className="h-4 w-4 animate-spin text-sage-600" />
              <span>{loadingExam ? "Loading official sample exam..." : "Loading sample exams..."}</span>
            </div>
          ) : exams.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-cream-400 bg-cream-50/70 px-6 py-14 text-center space-y-3">
              <div className="mx-auto flex h-12 w-12 items-center justify-center rounded-2xl bg-sage-100 text-sage-700">
                <FileText className="h-6 w-6" />
              </div>
              <div className="space-y-1">
                <p className="text-sm font-semibold text-charcoal-900">
                  No Official Sample Exams Uploaded Yet
                </p>
                <p className="mx-auto max-w-md text-xs leading-relaxed text-charcoal-600">
                  Click <strong>Upload Sample Exam</strong> above to import an ASTQB (Sample Exam
                  3/4) or ISTQB (Sample Exam A–D) Questions + Answers PDF pair. No LLM API key is
                  needed to take official sample exams.
                </p>
              </div>
            </div>
          ) : (
            <div className="space-y-3">
              {exams.map((exam) => (
                <div
                  key={exam.exam_id}
                  className="rounded-2xl border border-cream-300 bg-cream-50 p-4 shadow-paper flex flex-wrap items-center justify-between gap-4 hover:border-sage-300 transition-colors"
                >
                  <div className="min-w-0 flex-1 space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <h3 className="text-sm font-semibold text-charcoal-950 truncate">
                        {exam.title}
                      </h3>
                      <span className="rounded-md border border-cream-300 bg-cream-100 px-2 py-0.5 font-mono text-[10.5px] font-semibold text-charcoal-700">
                        {exam.question_count} Q
                      </span>
                      {exam.best_score_percent !== null && (
                        <span
                          className={`rounded-full px-2 py-0.5 font-mono text-[10.5px] font-semibold ${
                            exam.best_passed
                              ? "bg-sage-100 text-sage-800 border border-sage-200"
                              : "bg-terracotta-100 text-terracotta-700 border border-terracotta-200"
                          }`}
                        >
                          Best: {exam.best_score_percent.toFixed(1)}%{" "}
                          {exam.best_passed ? "PASS" : "FAIL"}
                        </span>
                      )}
                    </div>
                    <p className="text-[11px] text-charcoal-500 truncate">
                      {exam.questions_filename} + {exam.answers_filename} ·{" "}
                      {exam.attempts_count} attempt{exam.attempts_count === 1 ? "" : "s"}
                    </p>
                    {exam.warnings.length > 0 && (
                      <p className="inline-flex items-center gap-1 text-[10.5px] text-amberwarm-700">
                        <AlertTriangle className="h-3 w-3 shrink-0" />
                        {exam.warnings.length} parsing note{exam.warnings.length === 1 ? "" : "s"}
                      </p>
                    )}
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    <button
                      type="button"
                      onClick={() => void handleStartExam(exam.exam_id)}
                      className="inline-flex items-center gap-1.5 rounded-xl bg-charcoal-900 px-3.5 py-2 text-xs font-semibold text-cream-50 hover:bg-charcoal-800 transition-colors"
                    >
                      <Play className="h-3.5 w-3.5" />
                      <span>{exam.attempts_count > 0 ? "Retake Exam" : "Start Exam"}</span>
                    </button>
                    <button
                      type="button"
                      disabled={deletingId === exam.exam_id}
                      onClick={() => void handleDeleteExam(exam.exam_id)}
                      className="rounded-xl border border-cream-300 bg-white p-2 text-charcoal-500 hover:border-terracotta-300 hover:bg-terracotta-50 hover:text-terracotta-700 disabled:opacity-50 transition-colors"
                      title="Delete uploaded sample exam"
                      aria-label={`Delete ${exam.title}`}
                    >
                      {deletingId === exam.exam_id ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                      ) : (
                        <Trash2 className="h-4 w-4" />
                      )}
                    </button>
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* ================================================================= */}
      {/* VIEW 2: ACTIVE SAMPLE EXAM SESSION (ANSWERS HIDDEN UNTIL SUBMIT)  */}
      {/* ================================================================= */}
      {activeExam && !submissionResult && (
        <div className="space-y-4">
          {/* Sticky Exam Progress & Timer Control Bar */}
          <div className="sticky top-0 z-10 rounded-2xl border border-cream-300 bg-cream-50/95 backdrop-blur-sm p-3.5 shadow-paper space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="flex items-center gap-2 min-w-0">
                <button
                  type="button"
                  onClick={handleExitToLibrary}
                  className="inline-flex items-center gap-1 rounded-lg border border-cream-300 bg-white px-2.5 py-1 text-[11px] font-medium text-charcoal-700 hover:bg-cream-100 transition-colors shrink-0"
                >
                  <ArrowLeft className="h-3.5 w-3.5" />
                  Exams
                </button>
                <h2 className="text-xs sm:text-sm font-semibold text-charcoal-950 truncate">
                  {activeExam.title}
                </h2>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                {/* Progress Indicator */}
                <span className="rounded-lg border border-cream-300 bg-cream-100 px-2.5 py-1 font-mono text-[11px] font-semibold text-charcoal-800">
                  {answeredCount} / {questions.length} answered
                </span>

                {/* Optional 60-Minute Countdown Timer Toggle */}
                <button
                  type="button"
                  onClick={() => {
                    setTimerEnabled((prev) => {
                      const next = !prev;
                      if (next && secondsRemaining <= 0) {
                        setSecondsRemaining(DEFAULT_TIMER_SECONDS);
                      }
                      return next;
                    });
                  }}
                  className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 font-mono text-[11px] font-semibold transition-colors ${
                    timerEnabled
                      ? timerColorClass
                      : "border-cream-300 bg-white text-charcoal-600 hover:bg-cream-100"
                  }`}
                  title="Toggle optional 60-minute official exam countdown timer"
                >
                  <Clock className="h-3.5 w-3.5" />
                  <span>{timerEnabled ? formatClock(secondsRemaining) : "60m Timer: Off"}</span>
                </button>

                {/* Batch Submit Exam Button */}
                <button
                  type="button"
                  disabled={submitting}
                  onClick={() => {
                    if (unansweredCount > 0) {
                      setConfirmSubmitOpen(true);
                    } else {
                      void handleSubmitExam();
                    }
                  }}
                  className="inline-flex items-center gap-1.5 rounded-xl bg-sage-600 px-3.5 py-1.5 text-xs font-semibold text-white shadow-sm hover:bg-sage-700 disabled:opacity-50 transition-colors"
                >
                  {submitting ? (
                    <>
                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                      Grading...
                    </>
                  ) : (
                    <>
                      <CheckCircle2 className="h-3.5 w-3.5" />
                      Submit Exam
                    </>
                  )}
                </button>
              </div>
            </div>

            {/* Compact Question Jump Navigator */}
            <div className="flex flex-wrap gap-1">
              {questions.map((q) => {
                const chosenCount = (selections[q.question_id] ?? []).length;
                const required = Math.max(1, q.select_count || 1);
                const isAns = chosenCount >= required;
                const isPartial = chosenCount > 0 && chosenCount < required;
                const isFlag = Boolean(flagged[q.question_id]);
                let cls = "border-cream-300 bg-white text-charcoal-600 hover:bg-cream-100";
                if (isFlag) {
                  cls = "border-amberwarm-600 bg-amberwarm-100 text-amberwarm-700 font-bold";
                } else if (isAns) {
                  cls = "border-sage-500 bg-sage-500 text-white font-semibold";
                } else if (isPartial) {
                  cls = "border-sage-400 bg-sage-100 text-sage-800 font-semibold";
                }
                return (
                  <button
                    key={q.question_id}
                    type="button"
                    onClick={() => scrollToQuestion(q.question_number)}
                    className={`h-6 w-7 rounded border font-mono text-[10.5px] transition-colors ${cls}`}
                    title={
                      isPartial
                        ? `Question #${q.question_number} (${chosenCount}/${required} selected)`
                        : `Jump to Question #${q.question_number}`
                    }
                  >
                    {q.question_number}
                  </button>
                );
              })}
            </div>
          </div>

          {/* Unanswered Confirmation Banner */}
          {confirmSubmitOpen && (
            <div className="rounded-xl border border-amberwarm-200 bg-amberwarm-50 p-4 flex flex-wrap items-center justify-between gap-3 shadow-sm">
              <div className="text-xs text-amberwarm-700">
                <span className="font-semibold">
                  You have {unansweredCount} unanswered question
                  {unansweredCount === 1 ? "" : "s"}.
                </span>{" "}
                Unanswered questions are graded as incorrect. Submit your exam now?
              </div>
              <div className="flex items-center gap-2">
                <button
                  type="button"
                  onClick={() => setConfirmSubmitOpen(false)}
                  className="rounded-lg border border-cream-300 bg-white px-3 py-1.5 text-xs font-medium text-charcoal-700 hover:bg-cream-100"
                >
                  Keep Reviewing
                </button>
                <button
                  type="button"
                  onClick={() => void handleSubmitExam()}
                  className="rounded-lg bg-charcoal-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-charcoal-800"
                >
                  Submit Exam Anyway
                </button>
              </div>
            </div>
          )}

          {submitError && (
            <div className="flex items-start gap-2 rounded-xl border border-terracotta-200 bg-terracotta-50 px-4 py-3 text-xs text-terracotta-700">
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <span>{submitError}</span>
            </div>
          )}

          {/* Question Cards (Answers Strictly Hidden) */}
          <div className="space-y-4">
            {questions.map((q) => {
              const selectedList = selections[q.question_id] ?? [];
              const required = Math.max(1, q.select_count || 1);
              const isMultiSelect = required > 1;
              const optionKeys = getOrderedOptionKeys(q.options);
              const pageNumbers = getQuestionPageNumbers(q);
              const isGraphical = hasGraphicalOptionsFlag(q);
              const isGraphicalExpanded = isGraphical && !collapsedGraphical[q.question_id];
              const isFlagged = Boolean(flagged[q.question_id]);

              return (
                <article
                  key={q.question_id}
                  id={`sample-exam-q-${q.question_number}`}
                  className="scroll-mt-36 rounded-2xl border border-cream-300 bg-cream-50 shadow-paper overflow-hidden"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cream-200 bg-cream-100/70 px-5 py-2.5">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-xs font-bold text-charcoal-800">
                        Question #{q.question_number}
                      </span>
                      <span className="font-mono text-[10.5px] text-charcoal-400">
                        {formatPageRangeLabel(pageNumbers)}
                      </span>
                      {isGraphical && (
                        <span className="inline-flex items-center gap-1 rounded-full border border-sage-200 bg-sage-50 px-2 py-0.5 text-[10.5px] font-semibold text-sage-800">
                          <FileImage className="h-3 w-3" />
                          Graphical Options
                        </span>
                      )}
                      {isMultiSelect && (
                        <span
                          className={`rounded-full border px-2 py-0.5 font-mono text-[10.5px] font-semibold ${
                            selectedList.length >= required
                              ? "border-sage-300 bg-sage-100 text-sage-800"
                              : "border-amberwarm-200 bg-amberwarm-50 text-amberwarm-700"
                          }`}
                        >
                          Select {required} ({selectedList.length}/{required})
                        </span>
                      )}
                    </div>

                    <div className="flex items-center gap-2">
                      <button
                        type="button"
                        onClick={() =>
                          setPreviewPage({
                            examId: activeExam.exam_id,
                            pageNumbers,
                            questionNumber: q.question_number,
                          })
                        }
                        className="inline-flex items-center gap-1 rounded-lg border border-cream-300 bg-white px-2.5 py-1 text-[11px] font-medium text-charcoal-600 hover:border-sage-400 hover:text-sage-800 transition-colors"
                        title="View rendered PDF page for tables, diagrams, and exact formatting"
                      >
                        <Eye className="h-3 w-3" />
                        <span>
                          {pageNumbers.length > 1
                            ? "View Original PDF Pages"
                            : "View Original PDF Page"}
                        </span>
                      </button>

                      <button
                        type="button"
                        onClick={() =>
                          setFlagged((prev) => ({
                            ...prev,
                            [q.question_id]: !prev[q.question_id],
                          }))
                        }
                        className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-medium transition-colors ${
                          isFlagged
                            ? "border-amberwarm-200 bg-amberwarm-100 text-amberwarm-700"
                            : "border-cream-300 bg-white text-charcoal-500 hover:bg-cream-100 hover:text-charcoal-800"
                        }`}
                      >
                        <Flag className={`h-3 w-3 ${isFlagged ? "fill-amberwarm-600" : ""}`} />
                        <span>{isFlagged ? "Flagged" : "Flag"}</span>
                      </button>
                    </div>
                  </div>

                  <div className="p-5 space-y-4">
                    <p className="text-[14.5px] leading-relaxed font-medium text-charcoal-950 whitespace-pre-line">
                      {q.stem}
                    </p>

                    {/* Auto-expanded inline PDF page preview for graphical-option questions */}
                    {isGraphical && (
                      <div className="rounded-xl border border-sage-200 bg-cream-100/70 overflow-hidden">
                        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cream-200 bg-sage-50/75 px-3.5 py-2">
                          <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-sage-800">
                            <FileImage className="h-3.5 w-3.5" />
                            Options are embedded as graphics — showing original{" "}
                            {formatPageRangeLabel(pageNumbers)}
                          </span>
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              onClick={() =>
                                setPreviewPage({
                                  examId: activeExam.exam_id,
                                  pageNumbers,
                                  questionNumber: q.question_number,
                                })
                              }
                              className="text-[11px] font-medium text-sage-700 hover:text-sage-900 underline underline-offset-2"
                            >
                              Zoom Full Size
                            </button>
                            <button
                              type="button"
                              onClick={() =>
                                setCollapsedGraphical((prev) => ({
                                  ...prev,
                                  [q.question_id]: !prev[q.question_id],
                                }))
                              }
                              className="rounded-md border border-cream-300 bg-white px-2 py-0.5 text-[10.5px] font-semibold text-charcoal-700 hover:bg-cream-100 transition-colors"
                            >
                              {isGraphicalExpanded ? "Collapse" : "Expand"}
                            </button>
                          </div>
                        </div>
                        {isGraphicalExpanded && (
                          <div className="p-3 space-y-3 bg-charcoal-900/5 max-h-[540px] overflow-y-auto">
                            {pageNumbers.map((pg) => (
                              <div key={pg} className="space-y-1">
                                {pageNumbers.length > 1 && (
                                  <span className="inline-block rounded bg-cream-200 px-2 py-0.5 font-mono text-[10px] font-semibold text-charcoal-700">
                                    Page {pg}
                                  </span>
                                )}
                                {/* eslint-disable-next-line @next/next/no-img-element */}
                                <img
                                  src={getSampleExamPageImageUrl(activeExam.exam_id, pg)}
                                  alt={`Question #${q.question_number} — Questions PDF Page ${pg}`}
                                  loading="lazy"
                                  className="w-full h-auto rounded-lg border border-cream-300 bg-white shadow-sm cursor-zoom-in"
                                  onClick={() =>
                                    setPreviewPage({
                                      examId: activeExam.exam_id,
                                      pageNumbers,
                                      questionNumber: q.question_number,
                                    })
                                  }
                                />
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    <div
                      className="space-y-2"
                      role={isMultiSelect ? "group" : "radiogroup"}
                      aria-label={`Question ${q.question_number} options`}
                    >
                      {optionKeys.map((key) => {
                        const isSelected = selectedList.includes(key);
                        const atLimit = isMultiSelect && !isSelected && selectedList.length >= required;
                        return (
                          <button
                            key={key}
                            type="button"
                            aria-pressed={isSelected}
                            onClick={() => handleSelectOption(q, key)}
                            title={
                              atLimit
                                ? `Already selected ${required} options — click a selected option to deselect it first`
                                : undefined
                            }
                            className={`flex w-full items-start gap-3 rounded-xl border px-4 py-2.5 text-left transition-all ${
                              isSelected
                                ? "border-sage-500 bg-sage-50/70 ring-1 ring-sage-400/50 text-charcoal-950"
                                : atLimit
                                ? "border-cream-200 bg-cream-100/40 text-charcoal-500 cursor-not-allowed"
                                : "border-cream-300 bg-white hover:border-charcoal-500/50 hover:bg-cream-100/60 text-charcoal-800"
                            }`}
                          >
                            <span
                              className={`flex h-6 w-6 shrink-0 items-center justify-center border font-mono text-xs font-bold transition-colors ${
                                isMultiSelect ? "rounded" : "rounded-md"
                              } ${
                                isSelected
                                  ? "border-sage-600 bg-sage-600 text-white"
                                  : "border-cream-300 bg-cream-100 text-charcoal-700"
                              }`}
                            >
                              {key}
                            </span>
                            <span className="flex-1 pt-0.5 text-sm leading-relaxed">
                              {q.options[key]}
                            </span>
                          </button>
                        );
                      })}
                    </div>
                  </div>
                </article>
              );
            })}
          </div>

          {/* Bottom Submit Exam CTA */}
          <div className="flex items-center justify-between rounded-2xl border border-cream-300 bg-cream-50 px-5 py-3.5 shadow-paper">
            <span className="text-xs text-charcoal-600">
              Progress:{" "}
              <strong className="font-mono text-charcoal-900">
                {answeredCount} / {questions.length}
              </strong>{" "}
              answered
            </span>
            <button
              type="button"
              disabled={submitting}
              onClick={() => {
                if (unansweredCount > 0) {
                  setConfirmSubmitOpen(true);
                } else {
                  void handleSubmitExam();
                }
              }}
              className="inline-flex items-center gap-2 rounded-xl bg-sage-600 px-5 py-2 text-xs font-semibold text-white shadow-sm hover:bg-sage-700 disabled:opacity-50 transition-colors"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Grading Exam...
                </>
              ) : (
                <>
                  <CheckCircle2 className="h-4 w-4" />
                  Submit Exam
                </>
              )}
            </button>
          </div>
        </div>
      )}

      {/* ================================================================= */}
      {/* VIEW 3: POST-SUBMISSION FULL BATCH RESULTS & SYLLABUS CROSS-LINKS */}
      {/* ================================================================= */}
      {activeExam && submissionResult && (
        <div className="space-y-4">
          {/* Results Summary Banner */}
          <div
            className={`rounded-2xl border p-5 shadow-paper space-y-4 ${
              submissionResult.passed
                ? "border-sage-300 bg-sage-50/75"
                : "border-terracotta-200 bg-terracotta-50/65"
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-4">
              <div className="flex items-center gap-3">
                <div
                  className={`flex h-11 w-11 items-center justify-center rounded-xl ${
                    submissionResult.passed
                      ? "bg-sage-600 text-white"
                      : "bg-terracotta-500 text-white"
                  }`}
                >
                  {submissionResult.passed ? (
                    <Award className="h-6 w-6" />
                  ) : (
                    <XCircle className="h-6 w-6" />
                  )}
                </div>
                <div>
                  <div className="flex flex-wrap items-center gap-2">
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wider ${
                        submissionResult.passed
                          ? "bg-sage-600 text-white"
                          : "bg-terracotta-500 text-white"
                      }`}
                    >
                      {submissionResult.passed ? "PASS" : "FAIL"}
                    </span>
                    <span className="text-xs font-semibold text-charcoal-700">
                      {submissionResult.title}
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap items-baseline gap-2">
                    <span className="font-mono text-2xl font-bold text-charcoal-950">
                      {submissionResult.correct_count}/{submissionResult.total_questions}
                    </span>
                    <span className="font-mono text-base font-semibold text-charcoal-700">
                      — {submissionResult.score_percent.toFixed(1)}%
                    </span>
                  </div>
                  <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px] font-medium">
                    <span className="inline-flex items-center gap-1 rounded-md border border-sage-200 bg-white/85 px-2 py-0.5 text-sage-800">
                      <CheckCircle2 className="h-3 w-3 text-sage-600" />
                      Correct: <strong className="font-mono">{submissionResult.correct_count}</strong>
                    </span>
                    <span className="inline-flex items-center gap-1 rounded-md border border-terracotta-200 bg-white/85 px-2 py-0.5 text-terracotta-700">
                      <XCircle className="h-3 w-3 text-terracotta-500" />
                      Failed: <strong className="font-mono">{submissionResult.failed_count}</strong>
                    </span>
                  </div>
                </div>
              </div>

              <div className="flex flex-col items-end gap-1.5">
                <div className="inline-flex items-center gap-1.5 rounded-lg border border-cream-300 bg-white/85 px-2.5 py-1 text-xs font-medium text-charcoal-700">
                  <CheckCircle2 className="h-3.5 w-3.5 text-sage-600" />
                  Pass threshold: {submissionResult.pass_threshold_percent}% (
                  {submissionResult.pass_threshold_count} of {submissionResult.total_questions})
                </div>
                {submissionResult.elapsed_seconds !== null && (
                  <span className="inline-flex items-center gap-1 font-mono text-[11px] text-charcoal-500">
                    <Clock className="h-3 w-3" />
                    Time: {formatDuration(submissionResult.elapsed_seconds)}
                  </span>
                )}
                <div className="flex items-center gap-2 pt-1">
                  <button
                    type="button"
                    onClick={handleExitToLibrary}
                    className="inline-flex items-center gap-1 rounded-lg border border-cream-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-charcoal-700 hover:bg-cream-100 transition-colors"
                  >
                    <ArrowLeft className="h-3 w-3" />
                    All Exams
                  </button>
                  <button
                    type="button"
                    onClick={() => void handleStartExam(activeExam.exam_id)}
                    className="inline-flex items-center gap-1 rounded-lg border border-cream-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-charcoal-800 hover:bg-cream-100 transition-colors"
                  >
                    <RotateCcw className="h-3 w-3" />
                    Retake
                  </button>
                </div>
              </div>
            </div>

            {/* Newly Missed LOs Sync Strip */}
            {submissionResult.newly_missed_los.length > 0 && (
              <div className="border-t border-cream-300/80 pt-3 flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1.5">
                  <span className="inline-flex items-center gap-1 text-[11px] font-semibold text-terracotta-700">
                    <Target className="h-3.5 w-3.5" />
                    Added to Missed LOs:
                  </span>
                  {submissionResult.newly_missed_los.map((lo) => (
                    <span
                      key={lo}
                      className="rounded bg-terracotta-100 px-1.5 py-0.5 font-mono text-[10.5px] font-semibold text-terracotta-700"
                    >
                      {lo}
                    </span>
                  ))}
                </div>
                <button
                  type="button"
                  disabled={!syllabusLoaded || retestingMissed}
                  onClick={onRetestMissedLOs}
                  title={
                    syllabusLoaded
                      ? "Generate targeted RAG practice questions for your missed LOs"
                      : "Upload the official syllabus PDF first to drill missed LOs with RAG"
                  }
                  className="inline-flex items-center gap-1.5 rounded-lg bg-charcoal-900 px-3 py-1.5 text-xs font-semibold text-cream-50 hover:bg-charcoal-800 disabled:opacity-45 transition-colors"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  Retest Missed LOs
                </button>
              </div>
            )}
          </div>

          {/* Filter Toggle: All / Failed Only */}
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div
              className="inline-flex rounded-xl border border-cream-300 bg-cream-50 p-0.5"
              role="group"
              aria-label="Filter exam results"
            >
              <button
                type="button"
                onClick={() => setReviewFilter("all")}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all ${
                  reviewFilter === "all"
                    ? "bg-charcoal-900 text-cream-50 shadow-sm"
                    : "text-charcoal-600 hover:text-charcoal-900"
                }`}
              >
                All ({submissionResult.total_questions})
              </button>
              <button
                type="button"
                onClick={() => setReviewFilter("failed")}
                className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all ${
                  reviewFilter === "failed"
                    ? "bg-terracotta-500 text-white shadow-sm"
                    : "text-charcoal-600 hover:text-charcoal-900"
                }`}
              >
                Failed Only ({submissionResult.failed_count})
              </button>
            </div>
            <span className="text-[11px] text-charcoal-500">
              Showing {visibleResults.length} of {submissionResult.total_questions} questions
            </span>
          </div>

          {visibleResults.length === 0 ? (
            <div className="rounded-2xl border border-sage-200 bg-sage-50/70 p-8 text-center text-xs text-sage-800 font-medium">
              Perfect score — no failed questions to review!
            </div>
          ) : (
            <div className="space-y-4">
              {visibleResults.map((item) => {
                const itemPages = getQuestionPageNumbers(item);
                const itemGraphical = hasGraphicalOptionsFlag(item);
                const itemGraphicalExpanded =
                  itemGraphical && !collapsedGraphical[item.question_id];
                const canJumpToSyllabus = Boolean(
                  syllabusLoaded && item.syllabus_section_id
                );
                const syllabusTooltip = !syllabusLoaded
                  ? "Upload the official ISTQB CTFL v4.0.1 Syllabus PDF to jump to this section"
                  : !item.syllabus_section_id
                  ? item.lo_code
                    ? `No matching section found in loaded syllabus for ${item.lo_code}`
                    : "No Learning Objective (FL-X.Y.Z) listed for this question in the sample exam PDF"
                  : `Jump Left Window Reviewer to Section ${item.syllabus_section_id}${
                      item.syllabus_page_number ? ` (p. ${item.syllabus_page_number})` : ""
                    }`;

                return (
                  <article
                    key={item.question_id}
                    className={`rounded-2xl border bg-cream-50 shadow-paper overflow-hidden ${
                      item.is_correct ? "border-sage-200" : "border-terracotta-200"
                    }`}
                  >
                    {/* Result Card Header */}
                    <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cream-200 bg-cream-100/75 px-5 py-3">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="font-mono text-xs font-bold text-charcoal-900">
                          Question #{item.question_number}
                        </span>
                        {item.lo_code && (
                          <span className="rounded-md border border-cream-300 bg-white px-2 py-0.5 font-mono text-[11px] font-semibold text-charcoal-800">
                            {item.lo_code}
                          </span>
                        )}
                        {item.k_level && (
                          <span className="rounded-md border border-sage-200 bg-sage-50 px-2 py-0.5 font-mono text-[11px] font-semibold text-sage-800">
                            {item.k_level}
                          </span>
                        )}
                        {!item.is_correct && item.added_to_missed_los && (
                          <span className="inline-flex items-center gap-1 rounded-full border border-terracotta-200 bg-terracotta-50 px-2 py-0.5 text-[10.5px] font-semibold text-terracotta-700">
                            <Target className="h-3 w-3" />
                            Added to Missed LOs
                          </span>
                        )}
                      </div>

                      <div className="flex flex-wrap items-center gap-2">
                        <button
                          type="button"
                          onClick={() =>
                            setPreviewPage({
                              examId: activeExam.exam_id,
                              pageNumbers: itemPages,
                              questionNumber: item.question_number,
                            })
                          }
                          className="inline-flex items-center gap-1 rounded-lg border border-cream-300 bg-white px-2.5 py-1 text-[11px] font-medium text-charcoal-600 hover:border-sage-400 hover:text-sage-800 transition-colors"
                        >
                          <Eye className="h-3 w-3" />
                          {itemPages.length > 1
                            ? "View Original PDF Pages"
                            : "View Original PDF Page"}
                        </button>

                        <span
                          className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                            item.is_correct
                              ? "bg-sage-100 text-sage-800 border border-sage-300"
                              : "bg-terracotta-100 text-terracotta-700 border border-terracotta-200"
                          }`}
                        >
                          {item.is_correct ? (
                            <>
                              <CheckCircle2 className="h-3.5 w-3.5" />
                              Correct ({item.correct_option})
                            </>
                          ) : (
                            <>
                              <XCircle className="h-3.5 w-3.5" />
                              Yours: {item.selected_option ?? "None"} · Official:{" "}
                              {item.correct_option}
                            </>
                          )}
                        </span>
                      </div>
                    </div>

                    {/* Stem & Marked Options */}
                    <div className="p-5 space-y-3.5">
                      <p className="text-sm leading-relaxed font-medium text-charcoal-950 whitespace-pre-line">
                        {item.stem}
                      </p>

                      {itemGraphical && (
                        <div className="rounded-xl border border-sage-200 bg-cream-100/70 overflow-hidden">
                          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cream-200 bg-sage-50/75 px-3.5 py-2">
                            <span className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-sage-800">
                              <FileImage className="h-3.5 w-3.5" />
                              Graphical options ({formatPageRangeLabel(itemPages)})
                            </span>
                            <button
                              type="button"
                              onClick={() =>
                                setCollapsedGraphical((prev) => ({
                                  ...prev,
                                  [item.question_id]: !prev[item.question_id],
                                }))
                              }
                              className="rounded-md border border-cream-300 bg-white px-2 py-0.5 text-[10.5px] font-semibold text-charcoal-700 hover:bg-cream-100 transition-colors"
                            >
                              {itemGraphicalExpanded ? "Collapse" : "Expand"}
                            </button>
                          </div>
                          {itemGraphicalExpanded && (
                            <div className="p-3 space-y-3 bg-charcoal-900/5 max-h-[480px] overflow-y-auto">
                              {itemPages.map((pg) => (
                                <div key={pg} className="space-y-1">
                                  {itemPages.length > 1 && (
                                    <span className="inline-block rounded bg-cream-200 px-2 py-0.5 font-mono text-[10px] font-semibold text-charcoal-700">
                                      Page {pg}
                                    </span>
                                  )}
                                  {/* eslint-disable-next-line @next/next/no-img-element */}
                                  <img
                                    src={getSampleExamPageImageUrl(activeExam.exam_id, pg)}
                                    alt={`Question #${item.question_number} — Questions PDF Page ${pg}`}
                                    loading="lazy"
                                    className="w-full h-auto rounded-lg border border-cream-300 bg-white shadow-sm cursor-zoom-in"
                                    onClick={() =>
                                      setPreviewPage({
                                        examId: activeExam.exam_id,
                                        pageNumbers: itemPages,
                                        questionNumber: item.question_number,
                                      })
                                    }
                                  />
                                </div>
                              ))}
                            </div>
                          )}
                        </div>
                      )}

                      <div className="space-y-2">
                        {getOrderedOptionKeys(item.options).map((key) => {
                          const correctSet = new Set<string>(
                            item.correct_options && item.correct_options.length > 0
                              ? item.correct_options
                              : item.correct_option
                                  .split(/[,\s]+/)
                                  .map((s) => s.trim().toUpperCase())
                                  .filter(Boolean)
                          );
                          const selectedSet = new Set<string>(
                            item.selected_options && item.selected_options.length > 0
                              ? item.selected_options
                              : (item.selected_option ?? "")
                                  .split(/[,\s]+/)
                                  .map((s) => s.trim().toUpperCase())
                                  .filter(Boolean)
                          );
                          const isCorrectOpt = correctSet.has(key);
                          const isSelectedOpt = selectedSet.has(key);
                          const isWrongSelected = isSelectedOpt && !isCorrectOpt;

                          let boxCls = "border-cream-200 bg-cream-100/40 text-charcoal-600";
                          let keyCls = "border-cream-300 bg-cream-100 text-charcoal-500";
                          if (isCorrectOpt) {
                            boxCls =
                              "border-sage-500 bg-sage-50 ring-1 ring-sage-300 text-charcoal-950";
                            keyCls = "border-sage-600 bg-sage-600 text-white";
                          } else if (isWrongSelected) {
                            boxCls =
                              "border-terracotta-500 bg-terracotta-50 ring-1 ring-terracotta-200 text-charcoal-950";
                            keyCls = "border-terracotta-500 bg-terracotta-500 text-white";
                          }

                          return (
                            <div
                              key={key}
                              className={`flex items-start gap-3 rounded-xl border px-3.5 py-2.5 text-xs ${boxCls}`}
                            >
                              <span
                                className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-md border font-mono text-[11px] font-bold ${keyCls}`}
                              >
                                {key}
                              </span>
                              <span className="flex-1 pt-0.5 leading-relaxed">
                                {item.options[key]}
                              </span>
                              {isCorrectOpt && (
                                <CheckCircle2 className="h-4 w-4 shrink-0 text-sage-600 mt-0.5" />
                              )}
                              {isWrongSelected && (
                                <XCircle className="h-4 w-4 shrink-0 text-terracotta-500 mt-0.5" />
                              )}
                            </div>
                          );
                        })}
                      </div>
                    </div>

                    {/* Official Explanation + Check in Syllabus Footer */}
                    <div className="border-t border-cream-300 bg-cream-100/60 px-5 py-4 space-y-3">
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <span className="text-[11px] font-semibold uppercase tracking-wider text-charcoal-500">
                          Official Answers PDF Explanation
                        </span>

                        <button
                          type="button"
                          disabled={!canJumpToSyllabus}
                          title={syllabusTooltip}
                          onClick={() => {
                            if (item.syllabus_section_id) {
                              onJumpToSection(
                                item.syllabus_section_id,
                                item.syllabus_page_number ?? undefined
                              );
                            }
                          }}
                          className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-[11px] font-semibold transition-colors ${
                            canJumpToSyllabus
                              ? !item.is_correct
                                ? "bg-charcoal-900 text-cream-50 hover:bg-charcoal-800"
                                : "border border-sage-300 bg-sage-50 text-sage-800 hover:bg-sage-100"
                              : "border border-cream-300 bg-cream-200/70 text-charcoal-400 cursor-not-allowed"
                          }`}
                        >
                          <BookOpen className="h-3.5 w-3.5" />
                          <span>
                            Check in Syllabus
                            {canJumpToSyllabus && item.syllabus_section_id
                              ? ` (Sec ${item.syllabus_section_id}${
                                  item.syllabus_page_number
                                    ? ` · p. ${item.syllabus_page_number}`
                                    : ""
                                })`
                              : ""}
                          </span>
                        </button>
                      </div>

                      {item.official_explanation ? (
                        <p className="rounded-xl border border-cream-300 bg-white px-4 py-3 text-xs leading-relaxed text-charcoal-800 whitespace-pre-line">
                          {item.official_explanation}
                        </p>
                      ) : (
                        <p className="text-xs italic text-charcoal-500">
                          No detailed text rationale was extracted for this item in the Answers PDF.
                        </p>
                      )}
                    </div>
                  </article>
                );
              })}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
