"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  Clock,
  Eye,
  EyeOff,
  GraduationCap,
  Loader2,
  RotateCcw,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Target,
  X,
} from "lucide-react";
import {
  ApiError,
  clearMissedLO,
  generateQuestions,
  resetMissedLOs,
  verifyAnswers,
} from "@/lib/api";
import type {
  ChapterNode,
  ExamMode,
  ExamScoreSummary,
  KLevelFilter,
  MissedLORecord,
  OptionKey,
  PublicQuestion,
  QuestionScope,
  SkippedQuestionItem,
  SyllabusMetadata,
  VerifiedAnswerResult,
} from "@/lib/types";
import { MissedLOsPanel } from "./MissedLOsPanel";
import { MockExamSummary } from "./MockExamSummary";
import { QuestionCard } from "./QuestionCard";
import { SampleExamTab } from "./SampleExamTab";

type SimulatorTab = ExamMode | "sample_exams";

const MOCK_EXAM_SECONDS = 60 * 60; // 60 minutes

interface ExamSimulatorProps {
  syllabus: SyllabusMetadata | null;
  chapters: ChapterNode[];
  activeSectionId: string | null;
  activeChapter: number | null;
  llmConfigured: boolean;
  missedLOs: MissedLORecord[];
  onRefreshMissedLOs: () => Promise<void>;
  onLocateInReviewer: (sectionId: string, quote: string, pageNumber: number) => void;
  onJumpToSection: (sectionId: string, pageNumber?: number) => void;
}

function formatClock(totalSeconds: number): string {
  const safe = Math.max(0, totalSeconds);
  const mins = Math.floor(safe / 60);
  const secs = safe % 60;
  return `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
}

export function ExamSimulator({
  syllabus,
  chapters,
  activeSectionId,
  activeChapter,
  llmConfigured,
  missedLOs,
  onRefreshMissedLOs,
  onLocateInReviewer,
  onJumpToSection,
}: ExamSimulatorProps) {
  const [activeTab, setActiveTab] = useState<SimulatorTab>("practice");
  const [mode, setMode] = useState<ExamMode>("practice");
  const [mockReviewFilter, setMockReviewFilter] = useState<"all" | "failed">("all");
  const [scope, setScope] = useState<QuestionScope>("section");
  const [selectedChapter, setSelectedChapter] = useState<number>(1);
  const [questionCount, setQuestionCount] = useState<number>(5);
  const [kLevel, setKLevel] = useState<KLevelFilter>("ALL");
  const [showHints, setShowHints] = useState<boolean>(true);
  const [missedPanelOpen, setMissedPanelOpen] = useState<boolean>(false);

  // Active exam set state
  const [examSetId, setExamSetId] = useState<string | null>(null);
  const [activeSetMode, setActiveSetMode] = useState<ExamMode>("practice");
  const [questions, setQuestions] = useState<PublicQuestion[]>([]);
  const [rejectedCount, setRejectedCount] = useState<number>(0);
  const [skippedItems, setSkippedItems] = useState<SkippedQuestionItem[]>([]);
  const [selections, setSelections] = useState<Record<string, OptionKey>>({});
  const [flagged, setFlagged] = useState<Record<string, boolean>>({});
  const [resultsById, setResultsById] = useState<Record<string, VerifiedAnswerResult>>({});
  const [examSummary, setExamSummary] = useState<ExamScoreSummary | null>(null);
  const [activeMockIdx, setActiveMockIdx] = useState<number>(0);

  // Async & timer states
  const [generating, setGenerating] = useState(false);
  const [submittingId, setSubmittingId] = useState<string | null>(null);
  const [submittingExam, setSubmittingExam] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [errorStatus, setErrorStatus] = useState<number | null>(null);
  const [canRetryGenerate, setCanRetryGenerate] = useState<boolean>(false);
  const lastGenerateOptsRef = useRef<{
    overrideMode?: ExamMode;
    overrideScope?: QuestionScope;
    overrideLoCodes?: string[];
    overrideCount?: number;
  } | undefined>(undefined);
  const [confirmSubmitOpen, setConfirmSubmitOpen] = useState(false);

  // 60-minute countdown for Mock Exam Mode
  const [secondsRemaining, setSecondsRemaining] = useState<number>(MOCK_EXAM_SECONDS);
  const timerRunning =
    activeSetMode === "mock_exam" &&
    questions.length > 0 &&
    examSummary === null;
  const autoSubmittedRef = useRef(false);

  // Sync default chapter dropdown with active chapter
  useEffect(() => {
    if (activeChapter && activeChapter >= 1 && activeChapter <= 6) {
      setSelectedChapter(activeChapter);
    } else if (chapters.length > 0) {
      const firstCore = chapters.find((c) => c.chapter >= 1 && c.chapter <= 6);
      if (firstCore) setSelectedChapter(firstCore.chapter);
    }
  }, [activeChapter, chapters]);

  // Countdown tick in Mock Exam Mode
  useEffect(() => {
    if (!timerRunning) return;
    const interval = window.setInterval(() => {
      setSecondsRemaining((prev) => {
        if (prev <= 1) {
          window.clearInterval(interval);
          return 0;
        }
        return prev - 1;
      });
    }, 1000);
    return () => window.clearInterval(interval);
  }, [timerRunning]);

  // Auto-submit Mock Exam when timer hits 00:00
  useEffect(() => {
    if (timerRunning && secondsRemaining === 0 && !autoSubmittedRef.current) {
      autoSubmittedRef.current = true;
      void handleSubmitWholeExam();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [timerRunning, secondsRemaining]);

  const coreChapters = useMemo(
    () => chapters.filter((c) => c.chapter >= 1 && c.chapter <= 6),
    [chapters]
  );

  const answeredCount = useMemo(
    () => questions.filter((q) => Boolean(selections[q.question_id])).length,
    [questions, selections]
  );

  const submittedCount = useMemo(
    () => questions.filter((q) => Boolean(resultsById[q.question_id])).length,
    [questions, resultsById]
  );

  async function runGenerate(opts?: {
    overrideMode?: ExamMode;
    overrideScope?: QuestionScope;
    overrideLoCodes?: string[];
    overrideCount?: number;
  }) {
    if (!syllabus) {
      setError("Upload the ISTQB CTFL v4.0.1 Syllabus PDF first.");
      return;
    }

    const targetMode = opts?.overrideMode ?? mode;
    const targetScope =
      opts?.overrideScope ??
      (targetMode === "mock_exam" ? "full_syllabus" : scope);
    const targetCount =
      opts?.overrideCount ?? (targetMode === "mock_exam" ? 40 : questionCount);

    if (targetScope === "section" && !activeSectionId) {
      setError("Select a syllabus section on the left, or switch scope to Chapter / Full Syllabus.");
      return;
    }

    setGenerating(true);
    setError(null);
    setErrorStatus(null);
    setCanRetryGenerate(false);
    lastGenerateOptsRef.current = opts;
    setSkippedItems([]);
    setConfirmSubmitOpen(false);
    setMissedPanelOpen(false);
    autoSubmittedRef.current = false;

    try {
      const res = await generateQuestions({
        mode: targetMode,
        scope: targetScope,
        section_id: targetScope === "section" ? activeSectionId : null,
        chapter: targetScope === "chapter" ? selectedChapter : null,
        lo_codes: opts?.overrideLoCodes ?? null,
        count: targetCount,
        k_level: targetMode === "mock_exam" ? "ALL" : kLevel,
      });

      setExamSetId(res.exam_set_id);
      setActiveSetMode(res.mode);
      setQuestions(res.questions);
      setRejectedCount(res.rejected_unverified_count);
      setSkippedItems(res.skipped_items ?? []);
      setSelections({});
      setFlagged({});
      setResultsById({});
      setExamSummary(null);
      setMockReviewFilter("all");
      setActiveMockIdx(0);
      setSecondsRemaining(MOCK_EXAM_SECONDS);
      if (res.mode === "mock_exam") {
        setShowHints(false);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to generate practice questions.");
      setErrorStatus(err instanceof ApiError ? err.status : null);
      setCanRetryGenerate(true);
    } finally {
      setGenerating(false);
    }
  }

  async function handleSubmitSingle(questionId: string) {
    const selected = selections[questionId];
    if (!selected) return;

    setSubmittingId(questionId);
    setError(null);
    try {
      const res = await verifyAnswers({
        mode: "practice",
        exam_set_id: examSetId,
        answers: [{ question_id: questionId, selected_option: selected }],
      });
      const updated = { ...resultsById };
      for (const item of res.results) {
        updated[item.question_id] = item;
      }
      setResultsById(updated);
      await onRefreshMissedLOs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to verify answer.");
    } finally {
      setSubmittingId(null);
    }
  }

  async function handleSubmitWholeExam() {
    if (questions.length === 0) return;
    setSubmittingExam(true);
    setConfirmSubmitOpen(false);
    setError(null);

    const elapsed =
      activeSetMode === "mock_exam"
        ? Math.max(1, MOCK_EXAM_SECONDS - secondsRemaining)
        : null;

    try {
      const res = await verifyAnswers({
        mode: activeSetMode,
        exam_set_id: examSetId,
        elapsed_seconds: elapsed,
        answers: questions.map((q) => ({
          question_id: q.question_id,
          selected_option: selections[q.question_id] ?? null,
        })),
      });

      const nextMap: Record<string, VerifiedAnswerResult> = {};
      for (const r of res.results) {
        nextMap[r.question_id] = r;
      }
      setResultsById(nextMap);
      setExamSummary(res.summary);
      await onRefreshMissedLOs();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to grade exam.");
    } finally {
      setSubmittingExam(false);
    }
  }

  function handleModeSwitch(nextTab: SimulatorTab) {
    setActiveTab(nextTab);
    if (nextTab === "mock_exam") {
      setMode("mock_exam");
      setShowHints(false);
    } else if (nextTab === "practice") {
      setMode("practice");
      setShowHints(true);
    }
  }

  const unansweredCount = questions.length - answeredCount;
  const timerColorClass =
    secondsRemaining <= 180
      ? "border-terracotta-300 bg-terracotta-50 text-terracotta-700"
      : secondsRemaining <= 600
      ? "border-amberwarm-200 bg-amberwarm-50 text-amberwarm-700"
      : "border-cream-300 bg-white text-charcoal-800";

  return (
    <div className="flex h-full flex-col bg-cream-100/70 min-h-0">
      {/* Right Window Header: Mode Switch + Controls */}
      <div className="border-b border-cream-300 bg-cream-50 px-4 py-3 space-y-3 shrink-0">
        {/* Top Row: Practice vs Mock Exam vs Official Sample Exams + Hint Toggle + Missed LOs Button */}
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="inline-flex flex-wrap rounded-xl border border-cream-300 bg-cream-100 p-0.5">
            <button
              type="button"
              onClick={() => handleModeSwitch("practice")}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all ${
                activeTab === "practice"
                  ? "bg-white text-charcoal-950 shadow-sm"
                  : "text-charcoal-600 hover:text-charcoal-900"
              }`}
            >
              Practice Mode
            </button>
            <button
              type="button"
              onClick={() => handleModeSwitch("mock_exam")}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all ${
                activeTab === "mock_exam"
                  ? "bg-charcoal-900 text-cream-50 shadow-sm"
                  : "text-charcoal-600 hover:text-charcoal-900"
              }`}
            >
              Mock Exam (40 Q · 60m)
            </button>
            <button
              type="button"
              onClick={() => handleModeSwitch("sample_exams")}
              className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all ${
                activeTab === "sample_exams"
                  ? "bg-sage-600 text-white shadow-sm"
                  : "text-charcoal-600 hover:text-charcoal-900"
              }`}
            >
              Official Sample Exams
            </button>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {/* Toggle LO & K-Level Hints (for Practice & Mock Exam tabs) */}
            {activeTab !== "sample_exams" && (
              <button
                type="button"
                onClick={() => setShowHints((v) => !v)}
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 text-[11px] font-medium transition-colors ${
                  showHints
                    ? "border-sage-300 bg-sage-50 text-sage-800"
                    : "border-cream-300 bg-white text-charcoal-600 hover:bg-cream-100"
                }`}
                title="Show or hide LO code & K-level hints before submitting"
              >
                {showHints ? (
                  <Eye className="h-3.5 w-3.5" />
                ) : (
                  <EyeOff className="h-3.5 w-3.5" />
                )}
                <span>{showHints ? "Hints On" : "Hints Off"}</span>
              </button>
            )}

            {/* Missed LOs Tracker & Retest Button (Shared across Practice, Mock Exam & Official Sample Exams) */}
            <div className="inline-flex items-center rounded-lg border border-cream-300 bg-white overflow-hidden">
              <button
                type="button"
                onClick={() => setMissedPanelOpen((v) => !v)}
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 text-[11px] font-medium text-charcoal-700 hover:bg-cream-100 transition-colors"
                title="View tracked missed Learning Objectives"
              >
                <Target
                  className={`h-3.5 w-3.5 ${
                    missedLOs.length > 0 ? "text-terracotta-500" : "text-charcoal-400"
                  }`}
                />
                <span>Missed LOs</span>
                <span
                  className={`rounded-full px-1.5 py-0.5 font-mono text-[10px] font-bold ${
                    missedLOs.length > 0
                      ? "bg-terracotta-100 text-terracotta-700"
                      : "bg-cream-200 text-charcoal-500"
                  }`}
                >
                  {missedLOs.length}
                </span>
              </button>
              <button
                type="button"
                disabled={missedLOs.length === 0 || generating || !syllabus}
                onClick={() => {
                  setActiveTab("practice");
                  setMode("practice");
                  void runGenerate({
                    overrideMode: "practice",
                    overrideScope: "missed_los",
                    overrideCount: Math.min(Math.max(missedLOs.length * 2, 3), 10),
                  });
                }}
                className="border-l border-cream-300 bg-sage-50 px-2.5 py-1.5 text-[11px] font-semibold text-sage-800 hover:bg-sage-100 disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
              >
                Retest Missed LOs
              </button>
            </div>
          </div>
        </div>

        {/* Filters + Primary Generate CTA (Practice & Mock Exam tabs only) */}
        {activeTab !== "sample_exams" && (
          <div className="flex flex-wrap items-center gap-2">
          {mode === "practice" ? (
            <>
              <select
                aria-label="Question scope"
                value={scope}
                onChange={(e) => setScope(e.target.value as QuestionScope)}
                className="rounded-lg border border-cream-300 bg-white px-2.5 py-2 text-xs font-medium text-charcoal-800 focus:border-sage-500 focus:outline-none"
              >
                <option value="section">
                  Current Section {activeSectionId ? `(${activeSectionId})` : ""}
                </option>
                <option value="chapter">Specific Chapter</option>
                <option value="full_syllabus">Full Syllabus</option>
              </select>

              {scope === "chapter" && (
                <select
                  aria-label="Select chapter"
                  value={selectedChapter}
                  onChange={(e) => setSelectedChapter(Number(e.target.value))}
                  className="rounded-lg border border-cream-300 bg-white px-2.5 py-2 text-xs font-medium text-charcoal-800 focus:border-sage-500 focus:outline-none max-w-[170px]"
                >
                  {(coreChapters.length > 0 ? coreChapters : chapters).map((ch) => (
                    <option key={ch.chapter} value={ch.chapter}>
                      Ch {ch.chapter}: {ch.title}
                    </option>
                  ))}
                </select>
              )}

              <select
                aria-label="Question count"
                value={questionCount}
                onChange={(e) => setQuestionCount(Number(e.target.value))}
                className="rounded-lg border border-cream-300 bg-white px-2.5 py-2 text-xs font-medium text-charcoal-800 focus:border-sage-500 focus:outline-none"
              >
                <option value={3}>3 Questions</option>
                <option value={5}>5 Questions</option>
                <option value={10}>10 Questions</option>
                <option value={20}>20 Questions</option>
                <option value={40}>40 Questions</option>
              </select>

              <select
                aria-label="Cognitive level filter"
                value={kLevel}
                onChange={(e) => setKLevel(e.target.value as KLevelFilter)}
                className="rounded-lg border border-cream-300 bg-white px-2.5 py-2 text-xs font-medium text-charcoal-800 focus:border-sage-500 focus:outline-none"
              >
                <option value="ALL">All K-Levels</option>
                <option value="K1">K1 (Remember)</option>
                <option value="K2">K2 (Understand)</option>
                <option value="K3">K3 (Apply)</option>
              </select>

              <button
                type="button"
                disabled={!syllabus || generating}
                onClick={() => void runGenerate()}
                className="ml-auto inline-flex items-center gap-2 rounded-xl bg-sage-600 px-4 py-2 text-xs font-semibold text-white shadow-sm hover:bg-sage-700 disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
              >
                {generating ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Generating &amp; Verifying...
                  </>
                ) : (
                  <>
                    <Sparkles className="h-3.5 w-3.5" />
                    Generate Practice Questions
                  </>
                )}
              </button>
            </>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-2 w-full">
              <div className="text-xs text-charcoal-600">
                <span className="font-semibold text-charcoal-900">Official CTFL v4.0.1 Simulation:</span>{" "}
                40 weighted questions · 60-minute timer · 65% (26/40) passing score · No feedback until submission.
              </div>
              <button
                type="button"
                disabled={!syllabus || generating}
                onClick={() =>
                  void runGenerate({
                    overrideMode: "mock_exam",
                    overrideScope: "full_syllabus",
                    overrideCount: 40,
                  })
                }
                className="inline-flex items-center gap-2 rounded-xl bg-charcoal-900 px-4 py-2 text-xs font-semibold text-cream-50 shadow-sm hover:bg-charcoal-800 disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
              >
                {generating ? (
                  <>
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Building 40-Q Verified Exam...
                  </>
                ) : (
                  <>
                    <GraduationCap className="h-3.5 w-3.5" />
                    Start 40-Question Mock Exam
                  </>
                )}
              </button>
            </div>
          )}
          </div>
        )}

        {/* Mock Exam Live Status & Countdown Timer Bar */}
        {activeTab !== "sample_exams" &&
          activeSetMode === "mock_exam" &&
          questions.length > 0 &&
          !examSummary && (
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-cream-300 bg-cream-100/80 px-3 py-2">
            <div className="flex items-center gap-3">
              <div
                className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1 font-mono text-xs font-bold ${timerColorClass}`}
              >
                <Clock className="h-3.5 w-3.5" />
                {formatClock(secondsRemaining)}
              </div>
              <span className="text-xs font-medium text-charcoal-700">
                Answered:{" "}
                <span className="font-mono font-semibold text-charcoal-950">
                  {answeredCount}/{questions.length}
                </span>
              </span>
              <span className="hidden sm:inline text-xs text-charcoal-500">
                Flagged:{" "}
                <span className="font-mono font-semibold text-amberwarm-700">
                  {Object.values(flagged).filter(Boolean).length}
                </span>
              </span>
            </div>

            <button
              type="button"
              disabled={submittingExam}
              onClick={() => {
                if (unansweredCount > 0) {
                  setConfirmSubmitOpen(true);
                } else {
                  void handleSubmitWholeExam();
                }
              }}
              className="inline-flex items-center gap-1.5 rounded-lg bg-sage-600 px-3.5 py-1.5 text-xs font-semibold text-white hover:bg-sage-700 disabled:opacity-50 transition-colors"
            >
              {submittingExam ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Grading Exam...
                </>
              ) : (
                <>
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Submit Exam
                </>
              )}
            </button>
          </div>
        )}

        {/* Collapsible Missed LOs Panel */}
        {missedPanelOpen && (
          <MissedLOsPanel
            items={missedLOs}
            onClose={() => setMissedPanelOpen(false)}
            onRetestAll={() => {
              setActiveTab("practice");
              setMode("practice");
              void runGenerate({
                overrideMode: "practice",
                overrideScope: "missed_los",
                overrideCount: Math.min(Math.max(missedLOs.length * 2, 3), 10),
              });
            }}
            onRetestSingle={(loCode) => {
              setActiveTab("practice");
              setMode("practice");
              void runGenerate({
                overrideMode: "practice",
                overrideScope: "missed_los",
                overrideLoCodes: [loCode],
                overrideCount: 3,
              });
            }}
            onJumpToSection={(secId) => {
              onJumpToSection(secId);
              setMissedPanelOpen(false);
            }}
            onClearOne={async (loCode) => {
              await clearMissedLO(loCode);
              await onRefreshMissedLOs();
            }}
            onResetAll={async () => {
              await resetMissedLOs();
              await onRefreshMissedLOs();
            }}
            generating={generating}
          />
        )}
      </div>

      {/* Scrollable Exam Workspace Body */}
      <div className="flex-1 overflow-y-auto px-4 py-5 md:px-6 space-y-5">
        {activeTab === "sample_exams" ? (
          <SampleExamTab
            syllabusLoaded={Boolean(syllabus)}
            onRefreshMissedLOs={onRefreshMissedLOs}
            onJumpToSection={onJumpToSection}
            retestingMissed={generating}
            onRetestMissedLOs={() => {
              setActiveTab("practice");
              setMode("practice");
              void runGenerate({
                overrideMode: "practice",
                overrideScope: "missed_los",
                overrideCount: Math.min(Math.max(missedLOs.length * 2, 3), 10),
              });
            }}
          />
        ) : (
          <>
        {!llmConfigured && syllabus && (
          <div className="flex items-start gap-2.5 rounded-xl border border-amberwarm-200 bg-amberwarm-50 px-4 py-3 text-xs text-amberwarm-700">
            <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
            <div>
              <p className="font-semibold">LLM API Key Needed for Question Generation</p>
              <p className="mt-0.5 text-amberwarm-700/90">
                Add <code className="font-mono font-semibold">OPENAI_API_KEY</code> or{" "}
                <code className="font-mono font-semibold">GEMINI_API_KEY</code> to{" "}
                <code className="font-mono">backend/.env</code> and restart the backend server.
                Verbatim syllabus browsing &amp; search are already active!
              </p>
            </div>
          </div>
        )}

        {error && (
          <div
            role="alert"
            className={`flex flex-wrap items-start justify-between gap-3 rounded-xl border px-4 py-3 text-xs shadow-sm ${
              errorStatus === 503
                ? "border-amberwarm-200 bg-amberwarm-50 text-amberwarm-700"
                : "border-terracotta-200 bg-terracotta-50 text-terracotta-700"
            }`}
          >
            <div className="flex items-start gap-2.5 min-w-0 flex-1">
              {errorStatus === 503 ? (
                <Clock className="h-4 w-4 shrink-0 mt-0.5 text-amberwarm-700" />
              ) : (
                <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              )}
              <div className="space-y-0.5 min-w-0">
                {errorStatus === 503 && (
                  <p className="font-semibold text-charcoal-900">
                    Temporary High Demand (503)
                  </p>
                )}
                <p className="leading-relaxed">{error}</p>
              </div>
            </div>

            <div className="flex items-center gap-1.5 shrink-0">
              {canRetryGenerate && (
                <button
                  type="button"
                  disabled={generating}
                  onClick={() => void runGenerate(lastGenerateOptsRef.current)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-cream-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-charcoal-800 hover:bg-cream-100 disabled:opacity-50 transition-colors"
                >
                  <RotateCcw className="h-3 w-3" />
                  <span>Retry</span>
                </button>
              )}
              <button
                type="button"
                onClick={() => {
                  setError(null);
                  setErrorStatus(null);
                  setCanRetryGenerate(false);
                }}
                className="rounded-md p-1 text-charcoal-500 hover:bg-black/5 hover:text-charcoal-800 transition-colors"
                aria-label="Dismiss error"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>
        )}

        {/* Confirm Submit Modal Banner for Unanswered Mock Exam Questions */}
        {confirmSubmitOpen && (
          <div className="rounded-xl border border-amberwarm-200 bg-amberwarm-50 p-4 flex flex-wrap items-center justify-between gap-3 shadow-sm">
            <div className="text-xs text-amberwarm-700">
              <span className="font-semibold">
                You have {unansweredCount} unanswered question{unansweredCount === 1 ? "" : "s"}.
              </span>{" "}
              Unanswered questions count as incorrect. Submit your Mock Exam now?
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
                onClick={() => void handleSubmitWholeExam()}
                className="rounded-lg bg-charcoal-900 px-3 py-1.5 text-xs font-semibold text-white hover:bg-charcoal-800"
              >
                Submit Exam Anyway
              </button>
            </div>
          </div>
        )}

        {/* Empty / Ready State */}
        {questions.length === 0 && skippedItems.length === 0 && !generating && (
          <div className="mx-auto max-w-md py-16 text-center space-y-4">
            <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-sage-100 text-sage-700">
              <GraduationCap className="h-7 w-7" />
            </div>
            <div className="space-y-1.5">
              <h2 className="text-base font-semibold text-charcoal-950">
                Official-Style Practice Exam Simulator
              </h2>
              <p className="text-xs leading-relaxed text-charcoal-600">
                {syllabus
                  ? "Choose your scope, question count, and cognitive level (K1–K3) above, then click Generate Practice Questions. Every generated question passes an anti-hallucination verbatim quote check before appearing."
                  : "Upload the ISTQB CTFL v4.0.1 Syllabus PDF on the left to unlock grounded practice questions and 40-question timed mock exams."}
              </p>
            </div>
            <div className="inline-flex items-center gap-1.5 rounded-full border border-cream-300 bg-cream-50 px-3 py-1 text-[11px] font-medium text-charcoal-600">
              <ShieldCheck className="h-3.5 w-3.5 text-sage-600" />
              temperature 0.0 · 100% syllabus-verified quotes &amp; pages
            </div>
          </div>
        )}

        {/* Generating Skeleton */}
        {generating && (
          <div className="mx-auto max-w-md py-16 text-center space-y-3">
            <Loader2 className="mx-auto h-8 w-8 animate-spin text-sage-600" />
            <div className="space-y-1">
              <p className="text-sm font-semibold text-charcoal-900">
                {mode === "mock_exam"
                  ? "Generating & verifying 40-question Mock Exam..."
                  : "Generating & verifying grounded ISTQB questions..."}
              </p>
              <p className="text-xs text-charcoal-500">
                Retrieving structured syllabus chunks, drafting options, and checking every exact
                quote against the uploaded PDF.
              </p>
            </div>
          </div>
        )}

        {/* Post-Submission Scorecard (Mock Exam or Batch Submit) */}
        {examSummary && (
          <MockExamSummary
            summary={examSummary}
            mode={activeSetMode}
            onRetestMissed={() =>
              void runGenerate({
                overrideMode: "practice",
                overrideScope: "missed_los",
                overrideCount: Math.min(Math.max(missedLOs.length * 2, 3), 10),
              })
            }
            generating={generating}
          />
        )}

        {/* Verification Audit Ribbon */}
        {questions.length > 0 && !generating && (
          <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-charcoal-500">
            <div className="inline-flex items-center gap-1.5">
              <ShieldCheck className="h-3.5 w-3.5 text-sage-600" />
              <span>
                <strong className="text-charcoal-800">{questions.length} verified</strong>{" "}
                syllabus-grounded question{questions.length === 1 ? "" : "s"}
                {rejectedCount > 0 && skippedItems.length === 0 &&
                  ` (${rejectedCount} unverified draft${rejectedCount === 1 ? "" : "s"} filtered out)`}
              </span>
            </div>

            {activeSetMode === "practice" &&
              questions.length > 1 &&
              submittedCount < questions.length && (
                <button
                  type="button"
                  disabled={answeredCount === 0 || submittingExam}
                  onClick={() => void handleSubmitWholeExam()}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-sage-300 bg-sage-50 px-2.5 py-1 text-[11px] font-semibold text-sage-800 hover:bg-sage-100 disabled:opacity-45 transition-colors"
                >
                  {submittingExam ? (
                    <Loader2 className="h-3 w-3 animate-spin" />
                  ) : (
                    <CheckCircle2 className="h-3 w-3" />
                  )}
                  Submit All ({answeredCount}/{questions.length} answered)
                </button>
              )}
          </div>
        )}

        {/* Anti-Hallucination Skipped Questions Notice */}
        {skippedItems.length > 0 && !generating && (
          <div
            role="status"
            className="rounded-xl border border-amberwarm-200 bg-amberwarm-50/75 px-4 py-3 space-y-2.5 shadow-sm"
          >
            <div className="flex items-start gap-2.5">
              <ShieldAlert className="h-4 w-4 text-amberwarm-700 shrink-0 mt-0.5" />
              <div className="min-w-0 flex-1 space-y-0.5">
                <p className="text-xs font-semibold text-charcoal-900">
                  {skippedItems.length} question{skippedItems.length === 1 ? "" : "s"} skipped after
                  failing exact source-quote verification
                </p>
                <p className="text-[11px] leading-relaxed text-charcoal-600">
                  To prevent hallucination, drafts that still lacked a verbatim quote after automatic
                  retry were discarded. Inspect the raw syllabus text directly:
                </p>
              </div>
            </div>

            <div className="space-y-1.5 pl-6">
              {skippedItems.map((item, idx) => (
                <div
                  key={`${item.section_id}-${item.page_number}-${idx}`}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-cream-300/90 bg-cream-50/90 px-3 py-2"
                >
                  <div className="min-w-0 flex-1 space-y-0.5">
                    <div className="flex items-center gap-1.5 font-mono text-[11px] font-semibold text-charcoal-800">
                      <span>Section {item.section_id}</span>
                      <span className="text-charcoal-400">·</span>
                      <span>Page {item.page_number}</span>
                    </div>
                    <p className="text-[11px] text-charcoal-600 break-words">
                      {item.reason}
                    </p>
                  </div>
                  <button
                    type="button"
                    onClick={() => onJumpToSection(item.section_id, item.page_number)}
                    className="inline-flex items-center gap-1.5 rounded-lg border border-sage-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-sage-800 hover:bg-sage-50 hover:border-sage-400 shrink-0 transition-colors"
                  >
                    <BookOpen className="h-3.5 w-3.5 text-sage-600" />
                    <span>View Raw Chunk</span>
                  </button>
                </div>
              ))}
            </div>

            {questions.length === 0 && (
              <div className="pl-6 pt-1">
                <button
                  type="button"
                  onClick={() => void runGenerate()}
                  disabled={generating}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-cream-300 bg-white px-3 py-1.5 text-[11px] font-semibold text-charcoal-800 hover:bg-cream-100 transition-colors"
                >
                  <RotateCcw className="h-3 w-3" />
                  Retry Generation
                </button>
              </div>
            )}
          </div>
        )}

        {/* MOCK EXAM ACTIVE VIEW: Official Question Navigator + Single Focused Card */}
        {activeSetMode === "mock_exam" && questions.length > 0 && !examSummary && !generating && (
          <div className="space-y-4">
            {/* Compact 1..40 Exam Navigator Grid */}
            <div className="rounded-xl border border-cream-300 bg-cream-50 p-3 space-y-2">
              <div className="flex items-center justify-between text-[11px] text-charcoal-500">
                <span className="font-semibold uppercase tracking-wider">
                  Exam Question Navigator
                </span>
                <div className="flex items-center gap-3">
                  <span className="inline-flex items-center gap-1">
                    <span className="h-2.5 w-2.5 rounded-sm bg-sage-500" /> Answered
                  </span>
                  <span className="inline-flex items-center gap-1">
                    <span className="h-2.5 w-2.5 rounded-sm bg-amberwarm-200 border border-amberwarm-600" /> Flagged
                  </span>
                </div>
              </div>
              <div className="grid grid-cols-8 sm:grid-cols-10 gap-1.5">
                {questions.map((q, idx) => {
                  const isAnswered = Boolean(selections[q.question_id]);
                  const isFlagged = Boolean(flagged[q.question_id]);
                  const isCurrent = idx === activeMockIdx;

                  let btnStyle = "border-cream-300 bg-white text-charcoal-600 hover:bg-cream-100";
                  if (isFlagged) {
                    btnStyle = "border-amberwarm-600 bg-amberwarm-100 text-amberwarm-700 font-bold";
                  } else if (isAnswered) {
                    btnStyle = "border-sage-500 bg-sage-500 text-white font-semibold";
                  }

                  return (
                    <button
                      key={q.question_id}
                      type="button"
                      onClick={() => setActiveMockIdx(idx)}
                      className={`h-7 rounded-md border font-mono text-[11px] transition-all ${btnStyle} ${
                        isCurrent ? "ring-2 ring-charcoal-900 ring-offset-1" : ""
                      }`}
                    >
                      {idx + 1}
                    </button>
                  );
                })}
              </div>
            </div>

            {/* Active Mock Exam Question Card */}
            {questions[activeMockIdx] && (
              <QuestionCard
                index={activeMockIdx}
                total={questions.length}
                question={questions[activeMockIdx]}
                mode="mock_exam"
                selectedOption={selections[questions[activeMockIdx].question_id] ?? null}
                onSelectOption={(opt) =>
                  setSelections((prev) => ({
                    ...prev,
                    [questions[activeMockIdx].question_id]: opt,
                  }))
                }
                showHints={showHints}
                flagged={Boolean(flagged[questions[activeMockIdx].question_id])}
                onToggleFlag={() =>
                  setFlagged((prev) => ({
                    ...prev,
                    [questions[activeMockIdx].question_id]:
                      !prev[questions[activeMockIdx].question_id],
                  }))
                }
                onLocateInReviewer={onLocateInReviewer}
              />
            )}

            {/* Prev / Next Navigation Footer */}
            <div className="flex items-center justify-between pt-1">
              <button
                type="button"
                disabled={activeMockIdx === 0}
                onClick={() => setActiveMockIdx((i) => Math.max(0, i - 1))}
                className="inline-flex items-center gap-1.5 rounded-xl border border-cream-300 bg-white px-3.5 py-2 text-xs font-semibold text-charcoal-700 hover:bg-cream-100 disabled:opacity-40 transition-colors"
              >
                <ChevronLeft className="h-4 w-4" />
                Previous
              </button>

              {activeMockIdx < questions.length - 1 ? (
                <button
                  type="button"
                  onClick={() =>
                    setActiveMockIdx((i) => Math.min(questions.length - 1, i + 1))
                  }
                  className="inline-flex items-center gap-1.5 rounded-xl bg-charcoal-900 px-4 py-2 text-xs font-semibold text-cream-50 hover:bg-charcoal-800 transition-colors"
                >
                  Next Question
                  <ChevronRight className="h-4 w-4" />
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() =>
                    unansweredCount > 0
                      ? setConfirmSubmitOpen(true)
                      : void handleSubmitWholeExam()
                  }
                  className="inline-flex items-center gap-1.5 rounded-xl bg-sage-600 px-4 py-2 text-xs font-semibold text-white hover:bg-sage-700 transition-colors"
                >
                  <CheckCircle2 className="h-4 w-4" />
                  Finish &amp; Submit Exam
                </button>
              )}
            </div>
          </div>
        )}

        {/* PRACTICE MODE OR POST-SUBMISSION MOCK EXAM FULL REVIEW LIST */}
        {questions.length > 0 &&
          !generating &&
          (activeSetMode === "practice" || examSummary !== null) && (
            <div className="space-y-4">
              {/* All / Failed Only Filter Toggle on Post-Submission Mock Exam Review */}
              {examSummary !== null && activeSetMode === "mock_exam" && (
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div
                    className="inline-flex rounded-xl border border-cream-300 bg-cream-50 p-0.5"
                    role="group"
                    aria-label="Filter mock exam review items"
                  >
                    <button
                      type="button"
                      onClick={() => setMockReviewFilter("all")}
                      className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all ${
                        mockReviewFilter === "all"
                          ? "bg-charcoal-900 text-cream-50 shadow-sm"
                          : "text-charcoal-600 hover:text-charcoal-900"
                      }`}
                    >
                      All ({examSummary.total_questions})
                    </button>
                    <button
                      type="button"
                      onClick={() => setMockReviewFilter("failed")}
                      className={`rounded-lg px-3 py-1.5 text-xs font-semibold transition-all ${
                        mockReviewFilter === "failed"
                          ? "bg-terracotta-500 text-white shadow-sm"
                          : "text-charcoal-600 hover:text-charcoal-900"
                      }`}
                    >
                      Failed Only ({examSummary.incorrect_count})
                    </button>
                  </div>
                  <span className="text-[11px] text-charcoal-500">
                    Click <strong>Check in Syllabus</strong> on any failed item to jump straight to
                    the exact syllabus section.
                  </span>
                </div>
              )}

              {questions
                .map((q, idx) => ({ q, idx }))
                .filter(({ q }) => {
                  if (
                    examSummary !== null &&
                    activeSetMode === "mock_exam" &&
                    mockReviewFilter === "failed"
                  ) {
                    return !resultsById[q.question_id]?.is_correct;
                  }
                  return true;
                })
                .map(({ q, idx }) => (
                  <QuestionCard
                    key={q.question_id}
                    index={idx}
                    total={questions.length}
                    question={q}
                    mode={activeSetMode}
                    selectedOption={selections[q.question_id] ?? null}
                    onSelectOption={(opt) =>
                      setSelections((prev) => ({
                        ...prev,
                        [q.question_id]: opt,
                      }))
                    }
                    showHints={showHints}
                    flagged={Boolean(flagged[q.question_id])}
                    onToggleFlag={() =>
                      setFlagged((prev) => ({
                        ...prev,
                        [q.question_id]: !prev[q.question_id],
                      }))
                    }
                    result={resultsById[q.question_id]}
                    onSubmitSingle={() => void handleSubmitSingle(q.question_id)}
                    submitting={submittingId === q.question_id}
                    onLocateInReviewer={onLocateInReviewer}
                  />
                ))}

              {/* Quick Generate Another Set Footer */}
              {submittedCount === questions.length && (
                <div className="flex justify-center pt-2 pb-4">
                  <button
                    type="button"
                    onClick={() => void runGenerate()}
                    disabled={generating}
                    className="inline-flex items-center gap-2 rounded-xl border border-sage-300 bg-white px-4 py-2 text-xs font-semibold text-sage-800 hover:bg-sage-50 transition-colors"
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                    Generate Another Grounded Set
                  </button>
                </div>
              )}
            </div>
          )}
          </>
        )}
      </div>
    </div>
  );
}
