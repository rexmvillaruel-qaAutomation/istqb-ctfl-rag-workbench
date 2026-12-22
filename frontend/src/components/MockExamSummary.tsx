"use client";

import React from "react";
import {
  Award,
  CheckCircle2,
  Clock,
  RotateCcw,
  XCircle,
} from "lucide-react";
import type { ExamScoreSummary } from "@/lib/types";

interface MockExamSummaryProps {
  summary: ExamScoreSummary;
  mode: "practice" | "mock_exam";
  onRetestMissed: () => void;
  generating: boolean;
}

function formatDuration(seconds: number | null): string {
  if (seconds === null || seconds === undefined) return "—";
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins}m ${String(secs).padStart(2, "0")}s`;
}

export function MockExamSummary({
  summary,
  mode,
  onRetestMissed,
  generating,
}: MockExamSummaryProps) {
  const passed = summary.passed;

  return (
    <div
      className={`rounded-2xl border p-5 shadow-paper space-y-4 ${
        passed
          ? "border-sage-300 bg-sage-50/70"
          : "border-terracotta-200 bg-terracotta-50/60"
      }`}
    >
      {/* Top Score Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <div
            className={`flex h-11 w-11 items-center justify-center rounded-xl ${
              passed
                ? "bg-sage-600 text-white"
                : "bg-terracotta-500 text-white"
            }`}
          >
            {passed ? (
              <Award className="h-6 w-6" />
            ) : (
              <XCircle className="h-6 w-6" />
            )}
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span
                className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold uppercase tracking-wider ${
                  passed
                    ? "bg-sage-600 text-white"
                    : "bg-terracotta-500 text-white"
                }`}
              >
                {passed ? "Passed" : "Not Passed"}
              </span>
              <span className="text-xs font-medium text-charcoal-600">
                {mode === "mock_exam"
                  ? "Official ISTQB CTFL v4.0.1 Mock Exam Result"
                  : "Practice Set Summary"}
              </span>
            </div>
            <div className="mt-1 flex flex-wrap items-baseline gap-2.5">
              <span className="font-mono text-2xl font-bold text-charcoal-950">
                {summary.correct_count} / {summary.total_questions}
              </span>
              <span className="font-mono text-base font-semibold text-charcoal-700">
                — {summary.score_percent.toFixed(1)}%
              </span>
            </div>
            <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px] font-medium">
              <span className="inline-flex items-center gap-1 rounded-md border border-sage-200 bg-white/80 px-2 py-0.5 text-sage-800">
                <CheckCircle2 className="h-3 w-3 text-sage-600" />
                Correct: <strong className="font-mono">{summary.correct_count}</strong>
              </span>
              <span className="inline-flex items-center gap-1 rounded-md border border-terracotta-200 bg-white/80 px-2 py-0.5 text-terracotta-700">
                <XCircle className="h-3 w-3 text-terracotta-500" />
                Failed: <strong className="font-mono">{summary.incorrect_count}</strong>
              </span>
            </div>
          </div>
        </div>

        <div className="flex flex-col items-end gap-1 text-right">
          <div className="inline-flex items-center gap-1.5 rounded-lg border border-cream-300 bg-white/80 px-2.5 py-1 text-xs font-medium text-charcoal-700">
            <CheckCircle2 className="h-3.5 w-3.5 text-sage-600" />
            Pass threshold: {summary.pass_threshold_percent}% ({summary.pass_threshold_count} of{" "}
            {summary.total_questions})
          </div>
          {summary.elapsed_seconds !== null && (
            <div className="inline-flex items-center gap-1 text-[11px] text-charcoal-500 font-mono">
              <Clock className="h-3 w-3" />
              Time spent: {formatDuration(summary.elapsed_seconds)}
            </div>
          )}
        </div>
      </div>

      {/* Chapter & K-Level Breakdown */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
        {summary.by_chapter.length > 0 && (
          <div className="rounded-xl border border-cream-300/90 bg-cream-50/90 p-3 space-y-2">
            <div className="text-[11px] font-semibold uppercase tracking-wider text-charcoal-500">
              By Chapter
            </div>
            <div className="space-y-2">
              {summary.by_chapter.map((ch) => (
                <div key={ch.chapter} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="truncate font-medium text-charcoal-800 pr-2">
                      Ch {ch.chapter}: {ch.chapter_title}
                    </span>
                    <span className="font-mono text-[11px] text-charcoal-600 shrink-0">
                      {ch.correct}/{ch.total} ({ch.percent}%)
                    </span>
                  </div>
                  <div className="h-1.5 w-full rounded-full bg-cream-200 overflow-hidden">
                    <div
                      className={`h-full rounded-full ${
                        ch.percent >= 65 ? "bg-sage-500" : "bg-terracotta-500"
                      }`}
                      style={{ width: `${Math.max(4, ch.percent)}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {summary.by_k_level.length > 0 && (
          <div className="rounded-xl border border-cream-300/90 bg-cream-50/90 p-3 flex flex-col justify-between gap-3">
            <div className="space-y-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-charcoal-500">
                By Cognitive Level
              </div>
              <div className="grid grid-cols-3 gap-2">
                {summary.by_k_level.map((kl) => (
                  <div
                    key={kl.k_level}
                    className="rounded-lg border border-cream-300 bg-white px-2.5 py-2 text-center"
                  >
                    <div className="font-mono text-xs font-bold text-charcoal-800">
                      {kl.k_level}
                    </div>
                    <div className="mt-0.5 font-mono text-sm font-semibold text-sage-700">
                      {kl.correct}/{kl.total}
                    </div>
                    <div className="text-[10px] text-charcoal-500">
                      {kl.percent}%
                    </div>
                  </div>
                ))}
              </div>
            </div>

            {summary.newly_missed_los.length > 0 && (
              <div className="border-t border-cream-200 pt-2.5 flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-1">
                  <span className="text-[11px] font-medium text-terracotta-700">
                    Logged to Missed LOs:
                  </span>
                  {summary.newly_missed_los.slice(0, 6).map((lo) => (
                    <span
                      key={lo}
                      className="rounded bg-terracotta-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-terracotta-700"
                    >
                      {lo}
                    </span>
                  ))}
                  {summary.newly_missed_los.length > 6 && (
                    <span className="text-[10px] text-charcoal-500">
                      +{summary.newly_missed_los.length - 6} more
                    </span>
                  )}
                </div>
                <button
                  type="button"
                  onClick={onRetestMissed}
                  disabled={generating}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-charcoal-900 px-3 py-1.5 text-xs font-medium text-cream-50 hover:bg-charcoal-800 disabled:opacity-50 transition-colors"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  Retest Missed LOs
                </button>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
