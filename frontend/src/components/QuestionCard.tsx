"use client";

import React from "react";
import {
  BookOpen,
  CheckCircle2,
  EyeOff,
  Flag,
  Loader2,
  ShieldCheck,
  Target,
  XCircle,
} from "lucide-react";
import type {
  ExamMode,
  OptionKey,
  PublicQuestion,
  VerifiedAnswerResult,
} from "@/lib/types";

const OPTION_KEYS: OptionKey[] = ["A", "B", "C", "D"];

interface QuestionCardProps {
  index: number;
  total: number;
  question: PublicQuestion;
  mode: ExamMode;
  selectedOption: OptionKey | null;
  onSelectOption: (option: OptionKey) => void;
  showHints: boolean;
  flagged: boolean;
  onToggleFlag: () => void;
  result?: VerifiedAnswerResult;
  onSubmitSingle?: () => void;
  submitting?: boolean;
  onLocateInReviewer: (sectionId: string, quote: string, pageNumber: number) => void;
}

function kLevelBadgeStyle(kLevel: string): string {
  switch (kLevel.toUpperCase()) {
    case "K1":
      return "bg-cream-200 text-charcoal-700 border-cream-400";
    case "K2":
      return "bg-sage-100 text-sage-800 border-sage-200";
    case "K3":
      return "bg-amberwarm-100 text-amberwarm-700 border-amberwarm-200";
    default:
      return "bg-cream-200 text-charcoal-700 border-cream-300";
  }
}

export function QuestionCard({
  index,
  total,
  question,
  mode,
  selectedOption,
  onSelectOption,
  showHints,
  flagged,
  onToggleFlag,
  result,
  onSubmitSingle,
  submitting = false,
  onLocateInReviewer,
}: QuestionCardProps) {
  const isSubmitted = Boolean(result);
  const effectiveSelected = isSubmitted ? result?.selected_option ?? null : selectedOption;

  return (
    <article className="rounded-2xl border border-cream-300 bg-cream-50 shadow-paper overflow-hidden transition-shadow">
      {/* Question Meta Header */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cream-200 bg-cream-100/70 px-5 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-xs font-semibold text-charcoal-700">
            Question {index + 1} <span className="text-charcoal-400">/ {total}</span>
          </span>

          {showHints || isSubmitted ? (
            <>
              <span className="rounded-md border border-cream-300 bg-white px-2 py-0.5 font-mono text-[11px] font-semibold text-charcoal-800">
                {question.lo_code}
              </span>
              <span
                className={`rounded-md border px-2 py-0.5 font-mono text-[11px] font-semibold ${kLevelBadgeStyle(
                  question.k_level
                )}`}
              >
                {question.k_level}
              </span>
              <span className="hidden sm:inline text-[11px] text-charcoal-500">
                Sec {question.section_id}
              </span>
            </>
          ) : (
            <span className="inline-flex items-center gap-1 rounded-md border border-cream-300 bg-cream-200/60 px-2 py-0.5 text-[10px] font-medium text-charcoal-500">
              <EyeOff className="h-3 w-3" />
              LO &amp; K-Level hidden
            </span>
          )}
        </div>

        <div className="flex items-center gap-2">
          {isSubmitted && result && (
            <span
              className={`inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-[11px] font-semibold ${
                result.is_correct
                  ? "bg-sage-100 text-sage-800 border border-sage-300"
                  : "bg-terracotta-100 text-terracotta-700 border border-terracotta-200"
              }`}
            >
              {result.is_correct ? (
                <>
                  <CheckCircle2 className="h-3.5 w-3.5" />
                  Correct
                </>
              ) : (
                <>
                  <XCircle className="h-3.5 w-3.5" />
                  Incorrect · Key: {result.correct_option}
                </>
              )}
            </span>
          )}

          {!isSubmitted && (
            <button
              type="button"
              onClick={onToggleFlag}
              className={`inline-flex items-center gap-1 rounded-lg border px-2 py-1 text-[11px] font-medium transition-colors ${
                flagged
                  ? "border-amberwarm-200 bg-amberwarm-100 text-amberwarm-700"
                  : "border-cream-300 bg-white text-charcoal-500 hover:bg-cream-100 hover:text-charcoal-800"
              }`}
              title="Flag question for review"
            >
              <Flag className={`h-3 w-3 ${flagged ? "fill-amberwarm-600" : ""}`} />
              <span>{flagged ? "Flagged" : "Flag"}</span>
            </button>
          )}
        </div>
      </div>

      {/* Stem & Options */}
      <div className="p-5 space-y-4">
        <p className="text-[15px] leading-relaxed font-medium text-charcoal-950 whitespace-pre-line">
          {question.stem}
        </p>

        {/* Option Buttons A / B / C / D */}
        <div className="space-y-2.5" role="radiogroup" aria-label={`Question ${index + 1} options`}>
          {OPTION_KEYS.map((key) => {
            const isSelected = effectiveSelected === key;
            const isCorrectOption = isSubmitted && result?.correct_option === key;
            const isWrongSelected = isSubmitted && isSelected && !isCorrectOption;

            let containerClass =
              "border-cream-300 bg-white hover:border-charcoal-500/50 hover:bg-cream-100/60 text-charcoal-800";
            let keycapClass =
              "border-cream-300 bg-cream-100 text-charcoal-700";

            if (!isSubmitted && isSelected) {
              containerClass =
                "border-sage-500 bg-sage-50/70 ring-1 ring-sage-400/50 text-charcoal-950";
              keycapClass = "border-sage-600 bg-sage-600 text-white";
            } else if (isCorrectOption) {
              containerClass =
                "border-sage-500 bg-sage-50 ring-1 ring-sage-300 text-charcoal-950";
              keycapClass = "border-sage-600 bg-sage-600 text-white";
            } else if (isWrongSelected) {
              containerClass =
                "border-terracotta-500 bg-terracotta-50 ring-1 ring-terracotta-200 text-charcoal-950";
              keycapClass = "border-terracotta-500 bg-terracotta-500 text-white";
            } else if (isSubmitted) {
              containerClass =
                "border-cream-200 bg-cream-100/40 text-charcoal-600";
              keycapClass = "border-cream-300 bg-cream-100 text-charcoal-500";
            }

            return (
              <button
                key={key}
                type="button"
                disabled={isSubmitted}
                onClick={() => !isSubmitted && onSelectOption(key)}
                className={`flex w-full items-start gap-3.5 rounded-xl border px-4 py-3 text-left transition-all ${containerClass} ${
                  isSubmitted ? "cursor-default" : "cursor-pointer"
                }`}
              >
                <span
                  className={`flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border font-mono text-xs font-bold transition-colors ${keycapClass}`}
                >
                  {key}
                </span>
                <span className="flex-1 pt-0.5 text-sm leading-relaxed">
                  {question.options[key]}
                </span>
                {isCorrectOption && (
                  <CheckCircle2 className="h-5 w-5 shrink-0 text-sage-600 mt-0.5" />
                )}
                {isWrongSelected && (
                  <XCircle className="h-5 w-5 shrink-0 text-terracotta-500 mt-0.5" />
                )}
              </button>
            );
          })}
        </div>

        {/* Practice Mode Immediate Submit Action */}
        {mode === "practice" && !isSubmitted && onSubmitSingle && (
          <div className="flex items-center justify-between pt-2">
            <span className="text-xs text-charcoal-500">
              {selectedOption
                ? `Selected option ${selectedOption}. Submit to view verified breakdown.`
                : "Select option A, B, C, or D to answer."}
            </span>
            <button
              type="button"
              onClick={onSubmitSingle}
              disabled={!selectedOption || submitting}
              className="inline-flex items-center gap-2 rounded-xl bg-sage-600 px-4 py-2 text-xs font-semibold text-white shadow-sm hover:bg-sage-700 disabled:opacity-45 disabled:cursor-not-allowed transition-colors"
            >
              {submitting ? (
                <>
                  <Loader2 className="h-3.5 w-3.5 animate-spin" />
                  Verifying...
                </>
              ) : (
                <span>Submit Answer</span>
              )}
            </button>
          </div>
        )}
      </div>

      {/* Post-Submission Full Grounded Breakdown */}
      {isSubmitted && result && (
        <div className="border-t border-cream-300 bg-cream-100/60 px-5 py-4 space-y-4">
          {/* Failed Item Quick Action Bar: Added to Missed LOs + Check in Syllabus */}
          {!result.is_correct && (
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-terracotta-200 bg-terracotta-50/75 px-3.5 py-2.5">
              <div className="flex flex-wrap items-center gap-2 text-xs">
                <span className="font-medium text-terracotta-700">
                  Your answer:{" "}
                  <strong className="font-mono">
                    {result.selected_option ?? "Unanswered"}
                  </strong>{" "}
                  · Correct:{" "}
                  <strong className="font-mono text-sage-800">
                    {result.correct_option}
                  </strong>
                </span>
                {result.lo_code && result.lo_code !== "N/A" && (
                  <span className="inline-flex items-center gap-1 rounded-full border border-terracotta-200 bg-white px-2 py-0.5 text-[10.5px] font-semibold text-terracotta-700">
                    <Target className="h-3 w-3" />
                    Added to Missed LOs ({result.lo_code})
                  </span>
                )}
              </div>
              <button
                type="button"
                onClick={() =>
                  onLocateInReviewer(
                    result.section_id,
                    result.exact_source_quote,
                    result.page_number
                  )
                }
                className="inline-flex items-center gap-1.5 rounded-lg bg-charcoal-900 px-3 py-1.5 text-[11px] font-semibold text-cream-50 hover:bg-charcoal-800 transition-colors shrink-0"
              >
                <BookOpen className="h-3.5 w-3.5" />
                Check in Syllabus (Sec {result.section_id} · p. {result.page_number})
              </button>
            </div>
          )}

          {/* Primary Verified Syllabus Quote */}
          <div className="rounded-xl border border-sage-200 bg-white p-3.5 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="inline-flex items-center gap-1.5 text-[11px] font-semibold text-sage-700">
                <ShieldCheck className="h-3.5 w-3.5" />
                <span>
                  Anti-Hallucination Verified Quote · Section {result.section_id} · Page{" "}
                  {result.page_number}
                </span>
              </div>
              <button
                type="button"
                onClick={() =>
                  onLocateInReviewer(
                    result.section_id,
                    result.exact_source_quote,
                    result.page_number
                  )
                }
                className="inline-flex items-center gap-1 rounded-md border border-sage-300 bg-sage-50 px-2 py-0.5 text-[11px] font-medium text-sage-700 hover:bg-sage-100 transition-colors"
              >
                <BookOpen className="h-3 w-3" />
                View p. {result.page_number} in Reviewer
              </button>
            </div>
            <blockquote className="border-l-2 border-sage-400 pl-3 font-serif text-[13px] italic leading-relaxed text-charcoal-800">
              &ldquo;{result.exact_source_quote}&rdquo;
            </blockquote>
          </div>

          {/* All 4 Option Breakdowns (Correct + Every Distractor) */}
          <div className="space-y-2">
            <h4 className="text-[11px] font-semibold uppercase tracking-wider text-charcoal-500">
              Full Option Breakdown (Correct Answer &amp; All Distractors)
            </h4>
            <div className="space-y-2">
              {OPTION_KEYS.map((key) => {
                const bd = result.option_breakdowns[key];
                if (!bd) return null;
                const isUserWrong = result.selected_option === key && !bd.is_correct;
                return (
                  <div
                    key={key}
                    className={`rounded-xl border px-3.5 py-2.5 text-xs leading-relaxed space-y-1.5 ${
                      bd.is_correct
                        ? "border-sage-300 bg-sage-50/70"
                        : isUserWrong
                        ? "border-terracotta-200 bg-terracotta-50/60"
                        : "border-cream-300 bg-white/80"
                    }`}
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2">
                        <span
                          className={`inline-flex h-5 w-5 items-center justify-center rounded font-mono text-[11px] font-bold ${
                            bd.is_correct
                              ? "bg-sage-600 text-white"
                              : isUserWrong
                              ? "bg-terracotta-500 text-white"
                              : "bg-cream-200 text-charcoal-700"
                          }`}
                        >
                          {key}
                        </span>
                        <span
                          className={`font-semibold ${
                            bd.is_correct
                              ? "text-sage-800"
                              : isUserWrong
                              ? "text-terracotta-700"
                              : "text-charcoal-700"
                          }`}
                        >
                          {bd.is_correct
                            ? "Correct Answer"
                            : isUserWrong
                            ? "Your Selection (Distractor)"
                            : "Distractor (Incorrect)"}
                        </span>
                      </div>
                      <button
                        type="button"
                        onClick={() =>
                          onLocateInReviewer(
                            result.section_id,
                            bd.exact_source_quote,
                            bd.page_number
                          )
                        }
                        className="font-mono text-[10px] font-semibold text-sage-700 hover:underline underline-offset-2"
                      >
                        Syllabus p. {bd.page_number}
                      </button>
                    </div>

                    <p className="text-charcoal-800">{bd.explanation}</p>

                    <p className="border-l-2 border-cream-400 pl-2.5 font-serif text-[12px] italic text-charcoal-600">
                      &ldquo;{bd.exact_source_quote}&rdquo;{" "}
                      <span className="not-italic font-mono text-[10px] text-charcoal-500">
                        (p. {bd.page_number})
                      </span>
                    </p>
                  </div>
                );
              })}
            </div>
          </div>
        </div>
      )}
    </article>
  );
}
