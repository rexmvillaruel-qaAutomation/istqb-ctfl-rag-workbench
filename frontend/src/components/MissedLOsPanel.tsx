"use client";

import React from "react";
import {
  BookOpen,
  RotateCcw,
  Target,
  Trash2,
  X,
} from "lucide-react";
import type { MissedLORecord } from "@/lib/types";

interface MissedLOsPanelProps {
  items: MissedLORecord[];
  onClose: () => void;
  onRetestAll: () => void;
  onRetestSingle: (loCode: string) => void;
  onJumpToSection: (sectionId: string) => void;
  onClearOne: (loCode: string) => void;
  onResetAll: () => void;
  generating: boolean;
}

export function MissedLOsPanel({
  items,
  onClose,
  onRetestAll,
  onRetestSingle,
  onJumpToSection,
  onClearOne,
  onResetAll,
  generating,
}: MissedLOsPanelProps) {
  return (
    <div className="rounded-xl border border-terracotta-200 bg-cream-50 shadow-elevated overflow-hidden">
      <div className="flex items-center justify-between border-b border-cream-300 bg-terracotta-50/70 px-4 py-2.5">
        <div className="flex items-center gap-2">
          <Target className="h-4 w-4 text-terracotta-600" />
          <h3 className="text-xs font-semibold text-charcoal-900">
            Missed Learning Objectives Tracker ({items.length})
          </h3>
        </div>
        <div className="flex items-center gap-2">
          {items.length > 0 && (
            <>
              <button
                type="button"
                onClick={onRetestAll}
                disabled={generating}
                className="inline-flex items-center gap-1 rounded-lg bg-sage-600 px-2.5 py-1 text-[11px] font-medium text-white hover:bg-sage-700 disabled:opacity-50 transition-colors"
              >
                <RotateCcw className="h-3 w-3" />
                Retest All
              </button>
              <button
                type="button"
                onClick={onResetAll}
                className="inline-flex items-center gap-1 rounded-lg border border-cream-300 bg-white px-2 py-1 text-[11px] font-medium text-charcoal-600 hover:bg-cream-100 transition-colors"
                title="Clear all tracked missed LOs"
              >
                <Trash2 className="h-3 w-3" />
                Reset
              </button>
            </>
          )}
          <button
            type="button"
            onClick={onClose}
            className="rounded-md p-1 text-charcoal-500 hover:bg-cream-200 hover:text-charcoal-900"
            aria-label="Close Missed LOs panel"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {items.length === 0 ? (
        <div className="px-4 py-6 text-center text-xs text-charcoal-500">
          No weak Learning Objectives recorded yet. Missed questions are automatically logged here so you can drill them.
        </div>
      ) : (
        <div className="max-h-64 divide-y divide-cream-200 overflow-y-auto">
          {items.map((item) => {
            const accuracy =
              item.attempts > 0
                ? Math.round((item.correct_count / item.attempts) * 100)
                : 0;
            return (
              <div
                key={item.lo_code}
                className="flex items-start justify-between gap-3 px-4 py-2.5 hover:bg-cream-100/70 transition-colors"
              >
                <div className="min-w-0 flex-1 space-y-0.5">
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="font-mono text-xs font-semibold text-terracotta-700">
                      {item.lo_code}
                    </span>
                    <span className="rounded bg-cream-200 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-charcoal-700">
                      {item.k_level}
                    </span>
                    <span className="text-[11px] text-charcoal-500">
                      Sec {item.section_id}
                    </span>
                    <span className="text-[10px] text-terracotta-600 font-medium">
                      Missed {item.missed_count}× · {accuracy}% accuracy
                    </span>
                  </div>
                  {item.description && (
                    <p className="text-xs text-charcoal-700 line-clamp-2">
                      {item.description}
                    </p>
                  )}
                  <p className="text-[10px] text-charcoal-500">
                    Streak toward mastery: {item.consecutive_correct} / 2 consecutive correct
                  </p>
                </div>

                <div className="flex items-center gap-1 shrink-0 pt-0.5">
                  <button
                    type="button"
                    onClick={() => onJumpToSection(item.section_id)}
                    className="inline-flex items-center gap-1 rounded-md border border-cream-300 bg-white px-2 py-1 text-[11px] font-medium text-charcoal-700 hover:border-sage-400 hover:text-sage-700 transition-colors"
                    title="Open exact syllabus section in Reviewer"
                  >
                    <BookOpen className="h-3 w-3" />
                    Read
                  </button>
                  <button
                    type="button"
                    onClick={() => onRetestSingle(item.lo_code)}
                    disabled={generating}
                    className="inline-flex items-center gap-1 rounded-md border border-sage-300 bg-sage-50 px-2 py-1 text-[11px] font-medium text-sage-700 hover:bg-sage-100 disabled:opacity-50 transition-colors"
                  >
                    Drill
                  </button>
                  <button
                    type="button"
                    onClick={() => onClearOne(item.lo_code)}
                    className="rounded-md p-1 text-charcoal-400 hover:bg-cream-200 hover:text-charcoal-700"
                    title="Dismiss from missed tracker"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
