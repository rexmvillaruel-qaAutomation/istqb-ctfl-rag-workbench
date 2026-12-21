"use client";

import React, { useEffect, useState } from "react";
import {
  AlertCircle,
  BookMarked,
  ChevronDown,
  ChevronUp,
  Lightbulb,
  Loader2,
  Send,
  Sparkles,
} from "lucide-react";
import { explainSection } from "@/lib/api";
import type { ExplainSectionResponse } from "@/lib/types";

interface InstructorDrawerProps {
  sectionId: string;
  sectionTitle: string;
  llmConfigured: boolean;
  onHighlightQuote: (quote: string, pageNumber: number) => void;
}

export function InstructorDrawer({
  sectionId,
  sectionTitle,
  llmConfigured,
  onHighlightQuote,
}: InstructorDrawerProps) {
  const [open, setOpen] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [data, setData] = useState<ExplainSectionResponse | null>(null);
  const [question, setQuestion] = useState("");

  // Clear cached explanation when switching sections
  useEffect(() => {
    setData(null);
    setError(null);
    setQuestion("");
  }, [sectionId]);

  async function runExplain(customQuestion?: string) {
    setLoading(true);
    setError(null);
    try {
      const res = await explainSection(sectionId, customQuestion);
      setData(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Unable to load explanation.");
    } finally {
      setLoading(false);
    }
  }

  function handleToggle() {
    const nextOpen = !open;
    setOpen(nextOpen);
    if (nextOpen && !data && !loading && llmConfigured) {
      void runExplain();
    }
  }

  return (
    <div className="border-t border-cream-300 bg-cream-100/95 shrink-0">
      <button
        type="button"
        onClick={handleToggle}
        className="flex w-full items-center justify-between px-4 py-2.5 text-left hover:bg-cream-200/70 transition-colors"
      >
        <div className="flex items-center gap-2 min-w-0">
          <div className="flex h-6 w-6 items-center justify-center rounded-md bg-sage-100 text-sage-700 shrink-0">
            <Lightbulb className="h-3.5 w-3.5" />
          </div>
          <span className="text-xs font-semibold text-charcoal-800 truncate">
            Instructor Explanation
          </span>
          <span className="hidden sm:inline-block rounded-full border border-cream-300 bg-cream-50 px-2 py-0.5 text-[10px] font-medium text-charcoal-500">
            Analogies only · Official verbatim text untouched
          </span>
        </div>
        <div className="flex items-center gap-1.5 text-charcoal-500 shrink-0">
          <span className="text-[11px]">{open ? "Hide" : "Explain"}</span>
          {open ? (
            <ChevronDown className="h-4 w-4" />
          ) : (
            <ChevronUp className="h-4 w-4" />
          )}
        </div>
      </button>

      {open && (
        <div className="max-h-72 overflow-y-auto border-t border-cream-300 bg-cream-50 px-4 py-3.5 space-y-3">
          {!llmConfigured && (
            <div className="flex items-start gap-2 rounded-lg border border-amberwarm-200 bg-amberwarm-50 px-3 py-2 text-xs text-amberwarm-700">
              <AlertCircle className="h-4 w-4 shrink-0 mt-0.5" />
              <span>
                Add <code className="font-mono font-semibold">OPENAI_API_KEY</code> or{" "}
                <code className="font-mono font-semibold">GEMINI_API_KEY</code> in{" "}
                <code className="font-mono">backend/.env</code> to enable Instructor Explanations.
              </span>
            </div>
          )}

          {loading && (
            <div className="flex items-center gap-2 py-4 text-xs text-charcoal-500">
              <Loader2 className="h-4 w-4 animate-spin text-sage-600" />
              <span>
                Preparing grounded instructor notes for Section {sectionId} ({sectionTitle})...
              </span>
            </div>
          )}

          {error && (
            <div className="rounded-lg border border-terracotta-200 bg-terracotta-50 px-3 py-2 text-xs text-terracotta-700">
              {error}
            </div>
          )}

          {data && !loading && (
            <div className="space-y-3 text-xs leading-relaxed">
              {data.not_found_in_syllabus ? (
                <div className="rounded-lg border border-cream-400 bg-cream-100 px-3.5 py-2.5 font-medium text-charcoal-700">
                  {data.explanation}
                </div>
              ) : (
                <>
                  <p className="text-charcoal-800">{data.explanation}</p>

                  {data.analogy && (
                    <div className="rounded-lg border border-sage-200 bg-sage-50/70 px-3.5 py-2.5">
                      <div className="mb-1 flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-sage-700">
                        <Sparkles className="h-3 w-3" />
                        Practical Analogy
                      </div>
                      <p className="text-charcoal-700">{data.analogy}</p>
                    </div>
                  )}

                  {data.exam_tips.length > 0 && (
                    <div className="space-y-1">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-charcoal-500">
                        ISTQB CTFL v4.0.1 Exam Pointers
                      </div>
                      <ul className="space-y-1 pl-4 list-disc text-charcoal-700">
                        {data.exam_tips.map((tip, i) => (
                          <li key={i}>{tip}</li>
                        ))}
                      </ul>
                    </div>
                  )}

                  {data.citations.length > 0 && (
                    <div className="space-y-1.5 pt-1">
                      <div className="text-[11px] font-semibold uppercase tracking-wider text-charcoal-500">
                        Verified Verbatim Citations
                      </div>
                      <div className="space-y-1.5">
                        {data.citations.map((cit, i) => (
                          <button
                            key={i}
                            type="button"
                            onClick={() =>
                              onHighlightQuote(cit.exact_source_quote, cit.page_number)
                            }
                            className="flex w-full items-start gap-2 rounded-lg border border-cream-300 bg-cream-100/70 px-2.5 py-1.5 text-left hover:border-sage-400 hover:bg-sage-50/60 transition-colors"
                          >
                            <BookMarked className="h-3.5 w-3.5 text-sage-600 shrink-0 mt-0.5" />
                            <span className="flex-1 text-[11px] italic text-charcoal-700">
                              &ldquo;{cit.exact_source_quote}&rdquo;
                            </span>
                            <span className="font-mono text-[10px] font-semibold text-sage-700 shrink-0">
                              p. {cit.page_number}
                            </span>
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </>
              )}
            </div>
          )}

          {/* Ask a strictly grounded question about this section */}
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!llmConfigured || loading) return;
              void runExplain(question.trim() || undefined);
            }}
            className="flex items-center gap-2 pt-1"
          >
            <input
              type="text"
              value={question}
              onChange={(e) => setQuestion(e.target.value)}
              disabled={!llmConfigured || loading}
              placeholder="Ask a clarifying question strictly grounded in the PDF..."
              className="flex-1 rounded-lg border border-cream-300 bg-white px-3 py-1.5 text-xs text-charcoal-900 placeholder:text-charcoal-500 focus:border-sage-500 focus:outline-none focus:ring-2 focus:ring-sage-200 disabled:opacity-60"
            />
            <button
              type="submit"
              disabled={!llmConfigured || loading}
              className="inline-flex items-center gap-1.5 rounded-lg bg-charcoal-900 px-3 py-1.5 text-xs font-medium text-cream-50 hover:bg-charcoal-800 disabled:opacity-50 transition-colors"
            >
              <Send className="h-3 w-3" />
              <span>{question.trim() ? "Ask" : "Explain"}</span>
            </button>
          </form>
        </div>
      )}
    </div>
  );
}
