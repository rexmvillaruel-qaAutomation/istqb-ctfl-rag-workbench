"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import {
  BookOpen,
  ChevronDown,
  ChevronRight,
  FileText,
  Loader2,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  Sparkles,
  UploadCloud,
  X,
} from "lucide-react";
import { fetchSectionDetail, searchSyllabus } from "@/lib/api";
import type {
  ChapterNode,
  MissedLORecord,
  SearchResultItem,
  SectionSummary,
  SyllabusMetadata,
} from "@/lib/types";
import { InstructorDrawer } from "./InstructorDrawer";

interface HighlightTarget {
  quote: string;
  pageNumber?: number;
  nonce: number;
}

interface SyllabusReviewerProps {
  syllabus: SyllabusMetadata | null;
  chapters: ChapterNode[];
  activeSectionId: string | null;
  onSelectSection: (sectionId: string) => void;
  highlightTarget: HighlightTarget | null;
  onClearHighlight: () => void;
  missedLOs: MissedLORecord[];
  llmConfigured: boolean;
  onOpenUpload: () => void;
}

const LO_LINE_REGEX = /^(FL-\d+\.\d+(?:\.\d+)?)\s*\((K[1-3])\)\s*(.*)$/;
const BULLET_LINE_REGEX = /^([•●▪◦○■□➢➤▸–—\-*]|\d+\)|\([a-z0-9]\))\s+(.*)$/;

function escapeRegExp(s: string): string {
  return s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function renderWithHighlight(
  text: string,
  highlightQuote: string | null
): React.ReactNode {
  if (!highlightQuote || highlightQuote.trim().length < 8) {
    return text;
  }

  const trimmed = highlightQuote.trim().replace(/^["']|["']$/g, "");
  // Build whitespace-flexible regex so exact verbatim quote matches cleanly across punctuation/spaces
  const tokens = trimmed
    .split(/\s+/)
    .filter(Boolean)
    .map(escapeRegExp);
  if (tokens.length === 0) return text;

  try {
    const pattern = new RegExp(`(${tokens.join("\\s+")})`, "i");
    const parts = text.split(pattern);
    if (parts.length <= 1) return text;

    return parts.map((part, idx) =>
      idx % 2 === 1 ? (
        <mark
          key={idx}
          data-highlight-anchor="true"
          className="verbatim-quote-highlight text-charcoal-950"
        >
          {part}
        </mark>
      ) : (
        <React.Fragment key={idx}>{part}</React.Fragment>
      )
    );
  } catch {
    return text;
  }
}

export function SyllabusReviewer({
  syllabus,
  chapters,
  activeSectionId,
  onSelectSection,
  highlightTarget,
  onClearHighlight,
  missedLOs,
  llmConfigured,
  onOpenUpload,
}: SyllabusReviewerProps) {
  const [treeOpen, setTreeOpen] = useState(true);
  const [expandedChapters, setExpandedChapters] = useState<Record<number, boolean>>({});
  const [sectionDetail, setSectionDetail] = useState<SectionSummary | null>(null);
  const [childDetails, setChildDetails] = useState<SectionSummary[]>([]);
  const [loadingSection, setLoadingSection] = useState(false);
  const [sectionError, setSectionError] = useState<string | null>(null);

  // Search state (instant filter + FAISS semantic search)
  const [searchQuery, setSearchQuery] = useState("");
  const [semanticResults, setSemanticResults] = useState<SearchResultItem[] | null>(null);
  const [searching, setSearching] = useState(false);

  const [localHighlight, setLocalHighlight] = useState<HighlightTarget | null>(null);
  const readerScrollRef = useRef<HTMLDivElement | null>(null);

  const effectiveHighlight = highlightTarget || localHighlight;

  const missedSectionSet = useMemo(
    () => new Set(missedLOs.filter((m) => m.needs_review).map((m) => m.section_id)),
    [missedLOs]
  );
  const missedLoSet = useMemo(
    () => new Set(missedLOs.filter((m) => m.needs_review).map((m) => m.lo_code)),
    [missedLOs]
  );

  // Expand all chapters initially when a syllabus loads
  useEffect(() => {
    if (chapters.length > 0) {
      const init: Record<number, boolean> = {};
      chapters.forEach((ch) => {
        init[ch.chapter] = true;
      });
      setExpandedChapters(init);
    }
  }, [chapters]);

  // Flat section lookup for child detection
  const allSectionsFlat = useMemo(
    () => chapters.flatMap((c) => c.sections),
    [chapters]
  );

  const childSectionsOfActive = useMemo(() => {
    if (!activeSectionId) return [];
    return allSectionsFlat.filter(
      (s) => s.parent_section_id === activeSectionId && s.section_id !== activeSectionId
    );
  }, [allSectionsFlat, activeSectionId]);

  // Fetch complete untruncated verbatim content whenever activeSectionId changes
  useEffect(() => {
    if (!activeSectionId) {
      setSectionDetail(null);
      setChildDetails([]);
      return;
    }

    let cancelled = false;
    setLoadingSection(true);
    setSectionError(null);
    setLocalHighlight(null);

    async function load() {
      try {
        const detail = await fetchSectionDetail(activeSectionId!);
        if (cancelled) return;
        setSectionDetail(detail);

        // If this is a parent section (e.g. 1.1) with minimal direct text, also fetch
        // its immediate child sub-sections verbatim so no syllabus context is ever missing.
        const kids = allSectionsFlat.filter(
          (s) => s.parent_section_id === activeSectionId && s.section_id !== activeSectionId
        );
        if (detail.level === 2 && kids.length > 0 && (detail.verbatim_text?.length ?? 0) < 400) {
          const loadedKids = await Promise.all(
            kids.map((k) => fetchSectionDetail(k.section_id).catch(() => null))
          );
          if (!cancelled) {
            setChildDetails(loadedKids.filter((k): k is SectionSummary => k !== null));
          }
        } else {
          setChildDetails([]);
        }
      } catch (err) {
        if (!cancelled) {
          setSectionError(err instanceof Error ? err.message : "Failed to load section.");
        }
      } finally {
        if (!cancelled) setLoadingSection(false);
      }
    }

    void load();
    return () => {
      cancelled = true;
    };
  }, [activeSectionId, allSectionsFlat]);

  // Scroll highlighted quote into view smoothly
  useEffect(() => {
    if (!effectiveHighlight || loadingSection) return;
    const timer = window.setTimeout(() => {
      const container = readerScrollRef.current;
      if (!container) return;
      const mark = container.querySelector('[data-highlight-anchor="true"]');
      if (mark) {
        mark.scrollIntoView({ behavior: "smooth", block: "center" });
      }
    }, 120);
    return () => window.clearTimeout(timer);
  }, [effectiveHighlight, loadingSection, sectionDetail]);

  // Filter chapter tree by search input
  const filteredChapters = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return chapters;
    return chapters
      .map((ch) => {
        const matchingSections = ch.sections.filter(
          (s) =>
            s.section_id.toLowerCase().includes(q) ||
            s.title.toLowerCase().includes(q) ||
            s.lo_codes.some((lo) => lo.toLowerCase().includes(q)) ||
            s.k_levels.some((k) => k.toLowerCase() === q)
        );
        if (
          ch.title.toLowerCase().includes(q) ||
          `chapter ${ch.chapter}`.includes(q)
        ) {
          return ch;
        }
        return { ...ch, sections: matchingSections };
      })
      .filter((ch) => ch.sections.length > 0);
  }, [chapters, searchQuery]);

  async function handleSemanticSearch(e: React.FormEvent) {
    e.preventDefault();
    const q = searchQuery.trim();
    if (!q) {
      setSemanticResults(null);
      return;
    }
    setSearching(true);
    try {
      const res = await searchSyllabus(q, 10);
      setSemanticResults(res.results);
    } catch {
      setSemanticResults([]);
    } finally {
      setSearching(false);
    }
  }

  function renderVerbatimBlock(
    segmentText: string,
    pageNumber: number,
    blockKey: string
  ) {
    const paragraphs = segmentText
      .split(/\n{2,}/)
      .map((p) => p.trim())
      .filter(Boolean);

    return (
      <div key={blockKey} className="space-y-3.5">
        <div className="flex items-center gap-2 pt-1">
          <span className="h-px flex-1 bg-cream-300" />
          <span className="rounded-full border border-cream-300 bg-cream-100 px-2.5 py-0.5 font-mono text-[10px] font-medium text-charcoal-500">
            PDF Page {pageNumber}
          </span>
          <span className="h-px flex-1 bg-cream-300" />
        </div>

        {paragraphs.map((para, idx) => {
          // Learning Objective line (FL-X.Y.Z (K1/K2/K3) ...)
          const loMatch = para.match(LO_LINE_REGEX);
          if (loMatch) {
            const [, loCode, kLvl, loDesc] = loMatch;
            const isMissed = missedLoSet.has(loCode);
            return (
              <div
                key={`${blockKey}-p-${idx}`}
                className={`rounded-xl border px-3.5 py-2.5 ${
                  isMissed
                    ? "border-terracotta-200 bg-terracotta-50/60"
                    : "border-sage-200 bg-sage-50/55"
                }`}
              >
                <div className="flex flex-wrap items-baseline gap-2">
                  <span className="font-mono text-xs font-bold text-charcoal-900">
                    {loCode}
                  </span>
                  <span className="rounded border border-sage-300 bg-white px-1.5 py-0.5 font-mono text-[10px] font-semibold text-sage-800">
                    ({kLvl})
                  </span>
                  {isMissed && (
                    <span className="rounded bg-terracotta-100 px-1.5 py-0.5 text-[10px] font-semibold text-terracotta-700">
                      Missed LO
                    </span>
                  )}
                  <span className="font-serif text-[15px] leading-relaxed text-charcoal-900">
                    {renderWithHighlight(loDesc, effectiveHighlight?.quote ?? null)}
                  </span>
                </div>
              </div>
            );
          }

          // Bullet item (preserves verbatim wording)
          const bulletMatch = para.match(BULLET_LINE_REGEX);
          if (bulletMatch) {
            const [, marker, content] = bulletMatch;
            return (
              <div
                key={`${blockKey}-p-${idx}`}
                className="flex items-start gap-2.5 pl-2 font-serif text-[15.5px] leading-[1.75] text-charcoal-900"
              >
                <span className="mt-0.5 shrink-0 font-sans text-sage-600 font-bold select-none">
                  {marker}
                </span>
                <p className="flex-1">
                  {renderWithHighlight(content, effectiveHighlight?.quote ?? null)}
                </p>
              </div>
            );
          }

          // Keywords header line
          if (/^keywords\b/i.test(para)) {
            return (
              <div
                key={`${blockKey}-p-${idx}`}
                className="rounded-xl border border-cream-300 bg-cream-100/70 px-4 py-2.5 font-serif text-[14.5px] leading-relaxed text-charcoal-800"
              >
                {renderWithHighlight(para, effectiveHighlight?.quote ?? null)}
              </div>
            );
          }

          // Standard verbatim syllabus paragraph
          return (
            <p
              key={`${blockKey}-p-${idx}`}
              className="font-serif text-[15.5px] leading-[1.8] text-charcoal-900"
            >
              {renderWithHighlight(para, effectiveHighlight?.quote ?? null)}
            </p>
          );
        })}
      </div>
    );
  }

  // Empty state before uploading the official syllabus PDF
  if (!syllabus) {
    return (
      <div className="flex h-full flex-col items-center justify-center bg-cream-50 p-8 text-center">
        <div className="max-w-md space-y-5">
          <div className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-sage-100 text-sage-700">
            <BookOpen className="h-7 w-7" />
          </div>
          <div className="space-y-2">
            <h2 className="text-lg font-semibold text-charcoal-950">
              Verbatim Syllabus Reviewer
            </h2>
            <p className="text-sm leading-relaxed text-charcoal-600">
              Upload the official{" "}
              <span className="font-semibold text-charcoal-900">
                ISTQB CTFL Syllabus v4.0.1 PDF
              </span>{" "}
              to browse chapters, sub-sections, and learning objectives verbatim without
              truncation or paraphrasing.
            </p>
          </div>
          <button
            type="button"
            onClick={onOpenUpload}
            className="inline-flex items-center gap-2 rounded-xl bg-sage-600 px-5 py-2.5 text-sm font-semibold text-white shadow-sm hover:bg-sage-700 transition-colors"
          >
            <UploadCloud className="h-4 w-4" />
            Upload Official Syllabus PDF
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col bg-cream-50 min-h-0">
      {/* Left Window Top Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-cream-300 bg-cream-100/80 px-3.5 py-2.5 shrink-0">
        <div className="flex items-center gap-2 min-w-0">
          <button
            type="button"
            onClick={() => setTreeOpen((v) => !v)}
            className="rounded-lg border border-cream-300 bg-white p-1.5 text-charcoal-600 hover:bg-cream-200 hover:text-charcoal-900 transition-colors"
            title={treeOpen ? "Collapse chapter sidebar" : "Expand chapter sidebar"}
            aria-label="Toggle chapter tree"
          >
            {treeOpen ? (
              <PanelLeftClose className="h-4 w-4" />
            ) : (
              <PanelLeftOpen className="h-4 w-4" />
            )}
          </button>

          <div className="min-w-0">
            <div className="flex items-center gap-1.5">
              <span className="text-xs font-semibold text-charcoal-900 truncate">
                Verbatim Syllabus Reviewer
              </span>
              <span className="rounded bg-sage-100 px-1.5 py-0.5 font-mono text-[10px] font-semibold text-sage-800">
                {syllabus.version}
              </span>
            </div>
          </div>
        </div>

        {/* Search Input (Instant Tree Filter + Enter for Semantic RAG Search) */}
        <form onSubmit={handleSemanticSearch} className="relative flex-1 max-w-xs min-w-[180px]">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-charcoal-400" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => {
              setSearchQuery(e.target.value);
              if (!e.target.value.trim()) setSemanticResults(null);
            }}
            placeholder="Search sections, FL-code, or press Enter..."
            className="w-full rounded-lg border border-cream-300 bg-white pl-8 pr-7 py-1 text-xs text-charcoal-900 placeholder:text-charcoal-400 focus:border-sage-500 focus:outline-none focus:ring-2 focus:ring-sage-200"
          />
          {searchQuery && (
            <button
              type="button"
              onClick={() => {
                setSearchQuery("");
                setSemanticResults(null);
              }}
              className="absolute right-2 top-1/2 -translate-y-1/2 text-charcoal-400 hover:text-charcoal-700"
              aria-label="Clear search"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </form>
      </div>

      {/* Main Split inside Left Pane: Collapsible Chapter Tree + Verbatim Canvas */}
      <div className="flex flex-1 min-h-0 overflow-hidden">
        {/* Hierarchical Chapter / Section Tree */}
        {treeOpen && (
          <aside className="w-60 xl:w-64 shrink-0 border-r border-cream-300 bg-cream-100/55 overflow-y-auto p-2.5 space-y-2">
            {/* Semantic RAG Search Results Drawer */}
            {semanticResults !== null && (
              <div className="rounded-xl border border-sage-200 bg-white p-2 space-y-1.5">
                <div className="flex items-center justify-between px-1">
                  <span className="inline-flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-sage-700">
                    <Sparkles className="h-3 w-3" />
                    RAG Matches ({semanticResults.length})
                  </span>
                  <button
                    type="button"
                    onClick={() => setSemanticResults(null)}
                    className="text-[10px] text-charcoal-500 hover:text-charcoal-800"
                  >
                    Close
                  </button>
                </div>
                {searching ? (
                  <div className="flex items-center gap-1.5 px-1 py-2 text-xs text-charcoal-500">
                    <Loader2 className="h-3.5 w-3.5 animate-spin" />
                    Searching FAISS...
                  </div>
                ) : semanticResults.length === 0 ? (
                  <p className="px-1 py-1.5 text-[11px] text-charcoal-500">
                    Not found in the uploaded ISTQB CTFL v4.0.1 syllabus.
                  </p>
                ) : (
                  <div className="space-y-1 max-h-56 overflow-y-auto">
                    {semanticResults.map((hit) => (
                      <button
                        key={hit.chunk_id}
                        type="button"
                        onClick={() => {
                          onSelectSection(hit.section_id);
                          setLocalHighlight({
                            quote: searchQuery.trim(),
                            pageNumber: hit.page_number,
                            nonce: Date.now(),
                          });
                        }}
                        className="w-full rounded-lg border border-cream-200 bg-cream-50/80 px-2 py-1.5 text-left hover:border-sage-400 hover:bg-sage-50/70 transition-colors"
                      >
                        <div className="flex items-center justify-between gap-1">
                          <span className="font-mono text-[10px] font-semibold text-sage-700">
                            Sec {hit.section_id}
                          </span>
                          <span className="font-mono text-[10px] text-charcoal-500">
                            p. {hit.page_number}
                          </span>
                        </div>
                        <p className="text-[11px] font-medium text-charcoal-800 truncate">
                          {hit.section_title}
                        </p>
                        <p className="text-[10px] text-charcoal-500 line-clamp-2 mt-0.5">
                          {hit.snippet}
                        </p>
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {/* Dynamic Chapter Tree */}
            <nav aria-label="Syllabus Chapters and Sections" className="space-y-1.5">
              {filteredChapters.map((ch) => {
                const isExpanded = expandedChapters[ch.chapter] ?? true;
                return (
                  <div key={ch.chapter} className="space-y-0.5">
                    <button
                      type="button"
                      onClick={() =>
                        setExpandedChapters((prev) => ({
                          ...prev,
                          [ch.chapter]: !isExpanded,
                        }))
                      }
                      className="flex w-full items-center gap-1.5 rounded-lg px-2 py-1.5 text-left text-xs font-semibold text-charcoal-800 hover:bg-cream-200/80 transition-colors"
                    >
                      {isExpanded ? (
                        <ChevronDown className="h-3.5 w-3.5 shrink-0 text-charcoal-500" />
                      ) : (
                        <ChevronRight className="h-3.5 w-3.5 shrink-0 text-charcoal-500" />
                      )}
                      <span className="truncate flex-1">
                        {ch.chapter >= 1 && ch.chapter <= 6
                          ? `Ch ${ch.chapter}: ${ch.title}`
                          : ch.title}
                      </span>
                      {ch.lo_count > 0 && (
                        <span className="rounded bg-cream-200 px-1.5 py-0.5 font-mono text-[9px] font-semibold text-charcoal-600 shrink-0">
                          {ch.lo_count} LO
                        </span>
                      )}
                    </button>

                    {isExpanded && (
                      <div className="space-y-0.5 pl-2">
                        {ch.sections.map((sec) => {
                          const isActive = activeSectionId === sec.section_id;
                          const hasMissed = missedSectionSet.has(sec.section_id);
                          const indentClass =
                            sec.level === 1
                              ? "pl-2 font-medium"
                              : sec.level === 2
                              ? "pl-3 font-medium"
                              : "pl-5 text-[11.5px]";

                          return (
                            <button
                              key={sec.section_id}
                              type="button"
                              onClick={() => onSelectSection(sec.section_id)}
                              className={`flex w-full items-start justify-between gap-1.5 rounded-lg py-1.5 pr-2 text-left text-xs transition-colors ${indentClass} ${
                                isActive
                                  ? "bg-sage-100/90 text-sage-900 font-semibold border border-sage-200"
                                  : "text-charcoal-700 hover:bg-cream-200/70 hover:text-charcoal-950"
                              }`}
                            >
                              <span className="flex-1 min-w-0 leading-snug">
                                <span className="font-mono text-[10.5px] text-sage-700 mr-1.5">
                                  {sec.section_id}
                                </span>
                                <span className="break-words">
                                  {sec.level === 1 ? "Overview & LOs" : sec.title}
                                </span>
                              </span>
                              <span className="flex items-center gap-1 shrink-0 pt-0.5">
                                {hasMissed && (
                                  <span
                                    className="h-2 w-2 rounded-full bg-terracotta-500"
                                    title="Contains missed Learning Objective"
                                  />
                                )}
                                <span className="font-mono text-[9.5px] text-charcoal-400">
                                  p.{sec.page_start}
                                </span>
                              </span>
                            </button>
                          );
                        })}
                      </div>
                    )}
                  </div>
                );
              })}
            </nav>
          </aside>
        )}

        {/* Verbatim Reading Canvas */}
        <div className="flex flex-1 flex-col min-w-0 min-h-0">
          <div
            ref={readerScrollRef}
            className="flex-1 overflow-y-auto px-6 py-6 md:px-8 space-y-6"
          >
            {loadingSection ? (
              <div className="flex items-center justify-center py-20 text-xs text-charcoal-500 gap-2">
                <Loader2 className="h-4 w-4 animate-spin text-sage-600" />
                Loading verbatim section text...
              </div>
            ) : sectionError ? (
              <div className="rounded-xl border border-terracotta-200 bg-terracotta-50 p-4 text-xs text-terracotta-700">
                {sectionError}
              </div>
            ) : !sectionDetail ? (
              <div className="py-16 text-center text-sm text-charcoal-500">
                Select any chapter or sub-section from the tree to read its complete verbatim syllabus text.
              </div>
            ) : (
              <div className="mx-auto max-w-3xl space-y-6">
                {/* Active Section Header & Source Citation Badge */}
                <header className="space-y-3 border-b border-cream-300 pb-5">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="inline-flex items-center gap-1.5 rounded-full border border-sage-200 bg-sage-50 px-3 py-1 font-mono text-[11px] font-semibold text-sage-800">
                      <FileText className="h-3.5 w-3.5 text-sage-600" />
                      <span>
                        Section {sectionDetail.section_id} ·{" "}
                        {sectionDetail.page_start === sectionDetail.page_end
                          ? `Page ${sectionDetail.page_start}`
                          : `Pages ${sectionDetail.page_start}–${sectionDetail.page_end}`}
                      </span>
                    </div>

                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="rounded-full border border-cream-300 bg-cream-100 px-2.5 py-0.5 text-[10.5px] font-medium text-charcoal-600">
                        Exact Verbatim Text
                      </span>
                      {effectiveHighlight && (
                        <button
                          type="button"
                          onClick={() => {
                            setLocalHighlight(null);
                            onClearHighlight();
                          }}
                          className="inline-flex items-center gap-1 rounded-full border border-sage-300 bg-sage-100 px-2.5 py-0.5 text-[10.5px] font-medium text-sage-800 hover:bg-sage-200"
                        >
                          Clear highlight
                          <X className="h-3 w-3" />
                        </button>
                      )}
                    </div>
                  </div>

                  <div>
                    <p className="text-xs font-medium uppercase tracking-wider text-charcoal-500">
                      {sectionDetail.chapter >= 1 && sectionDetail.chapter <= 6
                        ? `Chapter ${sectionDetail.chapter} — ${sectionDetail.chapter_title}`
                        : sectionDetail.chapter_title}
                    </p>
                    <h1 className="mt-1 text-xl md:text-2xl font-semibold tracking-tight text-charcoal-950">
                      <span className="font-mono text-sage-700 mr-2">
                        {sectionDetail.section_id}
                      </span>
                      {sectionDetail.title}
                    </h1>
                  </div>

                  {/* Learning Objectives Mapped to this Section */}
                  {sectionDetail.learning_objectives.length > 0 && (
                    <div className="rounded-xl border border-cream-300 bg-cream-100/70 p-3 space-y-2">
                      <div className="text-[10.5px] font-semibold uppercase tracking-wider text-charcoal-500">
                        Learning Objectives for Section {sectionDetail.section_id}
                      </div>
                      <div className="space-y-1.5">
                        {sectionDetail.learning_objectives.map((lo) => {
                          const isMissed = missedLoSet.has(lo.lo_code);
                          return (
                            <div
                              key={lo.lo_code}
                              className="flex items-start gap-2 text-xs leading-snug"
                            >
                              <span
                                className={`shrink-0 rounded px-1.5 py-0.5 font-mono text-[10.5px] font-semibold ${
                                  isMissed
                                    ? "bg-terracotta-100 text-terracotta-700"
                                    : "bg-sage-100 text-sage-800"
                                }`}
                              >
                                {lo.lo_code} ({lo.k_level})
                              </span>
                              <span className="text-charcoal-800">{lo.description}</span>
                            </div>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {/* Quick Jump Chips to Sub-sections if viewing a Parent Section */}
                  {childSectionsOfActive.length > 0 && (
                    <div className="flex flex-wrap items-center gap-1.5 pt-1">
                      <span className="text-[11px] font-medium text-charcoal-500 mr-1">
                        Sub-sections:
                      </span>
                      {childSectionsOfActive.map((kid) => (
                        <button
                          key={kid.section_id}
                          type="button"
                          onClick={() => onSelectSection(kid.section_id)}
                          className="rounded-lg border border-cream-300 bg-white px-2.5 py-1 text-[11px] font-medium text-charcoal-700 hover:border-sage-400 hover:bg-sage-50 hover:text-sage-800 transition-colors"
                        >
                          <span className="font-mono text-sage-700 mr-1">
                            {kid.section_id}
                          </span>
                          {kid.title}
                        </button>
                      ))}
                    </div>
                  )}
                </header>

                {/* Complete Untruncated Verbatim Body */}
                <div className="space-y-6">
                  {sectionDetail.page_segments.length > 0 ? (
                    sectionDetail.page_segments.map((seg, idx) =>
                      renderVerbatimBlock(
                        seg.text,
                        seg.page_number,
                        `${sectionDetail.section_id}-seg-${idx}`
                      )
                    )
                  ) : sectionDetail.verbatim_text ? (
                    renderVerbatimBlock(
                      sectionDetail.verbatim_text,
                      sectionDetail.page_start,
                      `${sectionDetail.section_id}-full`
                    )
                  ) : childDetails.length === 0 ? (
                    <p className="text-sm italic text-charcoal-500">
                      This heading opens directly into its sub-sections. Select a sub-section above or in the chapter tree to read its verbatim text.
                    </p>
                  ) : null}

                  {/* Seamless Verbatim Sub-sections when parent section opens straight into subsections */}
                  {childDetails.length > 0 && (
                    <div className="space-y-8 pt-2">
                      {childDetails.map((kid) => (
                        <section
                          key={kid.section_id}
                          className="border-t border-cream-300 pt-5 space-y-4"
                        >
                          <div className="flex items-center justify-between gap-2">
                            <h2 className="text-base font-semibold text-charcoal-950">
                              <span className="font-mono text-sage-700 mr-2">
                                {kid.section_id}
                              </span>
                              {kid.title}
                            </h2>
                            <button
                              type="button"
                              onClick={() => onSelectSection(kid.section_id)}
                              className="font-mono text-[11px] text-sage-700 hover:underline shrink-0"
                            >
                              Focus section →
                            </button>
                          </div>
                          {kid.page_segments.map((seg, idx) =>
                            renderVerbatimBlock(
                              seg.text,
                              seg.page_number,
                              `${kid.section_id}-seg-${idx}`
                            )
                          )}
                        </section>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            )}
          </div>

          {/* Toggleable Instructor Explanation Drawer (Does not alter verbatim text above) */}
          {sectionDetail && (
            <InstructorDrawer
              sectionId={sectionDetail.section_id}
              sectionTitle={sectionDetail.title}
              llmConfigured={llmConfigured}
              onHighlightQuote={(quote, pageNumber) =>
                setLocalHighlight({ quote, pageNumber, nonce: Date.now() })
              }
            />
          )}
        </div>
      </div>
    </div>
  );
}
