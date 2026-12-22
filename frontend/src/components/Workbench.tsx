"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AlertTriangle,
  BookOpen,
  Columns2,
  FileCheck2,
  GraduationCap,
  Maximize2,
  ShieldCheck,
  UploadCloud,
} from "lucide-react";
import { fetchMissedLOs, fetchSections, fetchStatus } from "@/lib/api";
import type {
  AppStatusResponse,
  ChapterNode,
  MissedLORecord,
  UploadResponse,
} from "@/lib/types";
import { ExamSimulator } from "./ExamSimulator";
import { SyllabusReviewer } from "./SyllabusReviewer";
import { UploadModal } from "./UploadModal";

type PaneLayout = "split" | "left" | "right";
type MobileTab = "reviewer" | "exam";

export function Workbench() {
  const [status, setStatus] = useState<AppStatusResponse | null>(null);
  const [chapters, setChapters] = useState<ChapterNode[]>([]);
  const [activeSectionId, setActiveSectionId] = useState<string | null>(null);
  const [missedLOs, setMissedLOs] = useState<MissedLORecord[]>([]);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [backendOffline, setBackendOffline] = useState(false);

  // Dual-window split state
  const [layout, setLayout] = useState<PaneLayout>("split");
  const [splitPercent, setSplitPercent] = useState<number>(48);
  const [isDragging, setIsDragging] = useState(false);
  const [mobileTab, setMobileTab] = useState<MobileTab>("reviewer");
  const splitContainerRef = useRef<HTMLDivElement | null>(null);

  // Cross-pane quote jump highlight & raw-chunk scroll state
  const [highlightTarget, setHighlightTarget] = useState<{
    quote: string;
    pageNumber?: number;
    nonce: number;
  } | null>(null);
  const [jumpTarget, setJumpTarget] = useState<{
    sectionId: string;
    pageNumber?: number;
    nonce: number;
  } | null>(null);

  const loadMissedLOs = useCallback(async () => {
    try {
      const res = await fetchMissedLOs(false);
      setMissedLOs(res.items);
    } catch {
      // ignore if backend temporarily unavailable
    }
  }, []);

  const bootstrap = useCallback(async () => {
    try {
      const [statusData, sectionsData, missedData] = await Promise.all([
        fetchStatus(),
        fetchSections({ include_text: false }),
        fetchMissedLOs(false),
      ]);
      setStatus(statusData);
      setChapters(sectionsData.chapters);
      setMissedLOs(missedData.items);
      setBackendOffline(false);

      if (sectionsData.chapters.length > 0) {
        const firstCore =
          sectionsData.chapters.find((c) => c.chapter === 1) ||
          sectionsData.chapters[0];
        const firstReadable =
          firstCore.sections.find((s) => s.level >= 2) || firstCore.sections[0];
        if (firstReadable) {
          setActiveSectionId((prev) => prev || firstReadable.section_id);
        }
      }
    } catch {
      setBackendOffline(true);
    }
  }, []);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  // Smooth horizontal drag resize for the vertical split divider
  useEffect(() => {
    if (!isDragging) return;

    function onPointerMove(e: PointerEvent) {
      const container = splitContainerRef.current;
      if (!container) return;
      const rect = container.getBoundingClientRect();
      if (rect.width <= 0) return;
      const pct = ((e.clientX - rect.left) / rect.width) * 100;
      setSplitPercent(Math.min(72, Math.max(28, pct)));
    }

    function onPointerUp() {
      setIsDragging(false);
    }

    window.addEventListener("pointermove", onPointerMove);
    window.addEventListener("pointerup", onPointerUp);
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";

    return () => {
      window.removeEventListener("pointermove", onPointerMove);
      window.removeEventListener("pointerup", onPointerUp);
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
    };
  }, [isDragging]);

  const activeChapter = useMemo(() => {
    if (!activeSectionId) return null;
    for (const ch of chapters) {
      if (ch.sections.some((s) => s.section_id === activeSectionId)) {
        return ch.chapter;
      }
    }
    return null;
  }, [chapters, activeSectionId]);

  function handleUploaded(res: UploadResponse) {
    setChapters(res.chapters);
    setStatus((prev) => ({
      status: "ok",
      syllabus_loaded: true,
      syllabus: res.syllabus,
      llm_configured: prev?.llm_configured ?? false,
      llm_provider: prev?.llm_provider ?? null,
      llm_model: prev?.llm_model ?? null,
      embedding_provider: res.syllabus.embedding_provider,
      missed_lo_count: missedLOs.length,
    }));

    const firstCore =
      res.chapters.find((c) => c.chapter === 1) || res.chapters[0];
    const firstReadable =
      firstCore?.sections.find((s) => s.level >= 2) || firstCore?.sections[0];
    if (firstReadable) {
      setActiveSectionId(firstReadable.section_id);
    }
    setHighlightTarget(null);
  }

  function handleLocateInReviewer(
    sectionId: string,
    quote: string,
    pageNumber: number
  ) {
    setActiveSectionId(sectionId);
    setHighlightTarget({ quote, pageNumber, nonce: Date.now() });
    if (layout === "right") {
      setLayout("split");
    }
    setMobileTab("reviewer");
  }

  function handleJumpToSection(sectionId: string, pageNumber?: number) {
    setActiveSectionId(sectionId);
    setHighlightTarget(null);
    setJumpTarget({ sectionId, pageNumber, nonce: Date.now() });
    if (layout === "right") {
      setLayout("split");
    }
    setMobileTab("reviewer");
  }

  const syllabus = status?.syllabus ?? null;

  return (
    <div className="flex h-screen flex-col bg-cream-100 text-charcoal-900 overflow-hidden">
      {/* Minimalist Top Navigation Header */}
      <header className="flex h-14 shrink-0 items-center justify-between gap-3 border-b border-cream-300 bg-cream-50 px-4 shadow-[0_1px_0_rgba(30,37,43,0.04)]">
        {/* Brand Identity */}
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-xl bg-charcoal-900 text-cream-50 font-mono text-xs font-bold tracking-tight">
            FL
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <h1 className="text-sm font-bold tracking-tight text-charcoal-950 truncate">
                ISTQB CTFL v4.0.1 Workbench
              </h1>
              <span className="hidden md:inline-flex items-center gap-1 rounded-full border border-sage-200 bg-sage-50 px-2 py-0.5 text-[10px] font-semibold text-sage-800">
                <ShieldCheck className="h-3 w-3" />
                Strict RAG · Sole Source
              </span>
            </div>
            {syllabus && (
              <p className="hidden sm:block text-[11px] text-charcoal-500 truncate">
                {syllabus.filename} · {syllabus.total_pages} pages · {syllabus.total_los} LOs ·{" "}
                {syllabus.total_chunks} chunks ({syllabus.embedding_provider})
              </p>
            )}
          </div>
        </div>

        {/* Center/Right Controls */}
        <div className="flex items-center gap-2 shrink-0">
          {/* LLM Status Pill */}
          {status && (
            <div
              className={`hidden xl:inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 font-mono text-[10.5px] font-medium ${
                status.llm_configured
                  ? "border-cream-300 bg-cream-100 text-charcoal-700"
                  : "border-amberwarm-200 bg-amberwarm-50 text-amberwarm-700"
              }`}
              title={
                status.llm_configured
                  ? `Active LLM: ${status.llm_provider} (${status.llm_model}) at temperature=0.0`
                  : "Configure OPENAI_API_KEY or GEMINI_API_KEY in backend/.env"
              }
            >
              <span
                className={`h-1.5 w-1.5 rounded-full ${
                  status.llm_configured ? "bg-sage-500" : "bg-amberwarm-600"
                }`}
              />
              {status.llm_configured
                ? `${status.llm_model} · T=0.0`
                : "API Key Required"}
            </div>
          )}

          {/* Upload / Replace Syllabus PDF Button */}
          <button
            type="button"
            onClick={() => setUploadOpen(true)}
            className="inline-flex items-center gap-1.5 rounded-xl border border-cream-300 bg-white px-3 py-1.5 text-xs font-semibold text-charcoal-800 hover:border-sage-400 hover:bg-sage-50 hover:text-sage-800 transition-colors"
          >
            {syllabus ? (
              <>
                <FileCheck2 className="h-3.5 w-3.5 text-sage-600" />
                <span className="hidden sm:inline">Replace PDF</span>
              </>
            ) : (
              <>
                <UploadCloud className="h-3.5 w-3.5 text-sage-600" />
                <span>Upload Syllabus PDF</span>
              </>
            )}
          </button>

          {/* Desktop Dual-Pane Layout Controls */}
          <div
            className="hidden lg:inline-flex items-center rounded-xl border border-cream-300 bg-cream-100 p-0.5"
            role="group"
            aria-label="Window layout"
          >
            <button
              type="button"
              onClick={() => setLayout("left")}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-medium transition-all ${
                layout === "left"
                  ? "bg-white text-charcoal-950 shadow-sm"
                  : "text-charcoal-600 hover:text-charcoal-900"
              }`}
              title="Maximize Verbatim Syllabus Reviewer"
            >
              <Maximize2 className="h-3 w-3" />
              <span>Reviewer</span>
            </button>
            <button
              type="button"
              onClick={() => setLayout("split")}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-medium transition-all ${
                layout === "split"
                  ? "bg-white text-charcoal-950 shadow-sm"
                  : "text-charcoal-600 hover:text-charcoal-900"
              }`}
              title="Side-by-side Split View"
            >
              <Columns2 className="h-3 w-3" />
              <span>Split</span>
            </button>
            <button
              type="button"
              onClick={() => setLayout("right")}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-medium transition-all ${
                layout === "right"
                  ? "bg-white text-charcoal-950 shadow-sm"
                  : "text-charcoal-600 hover:text-charcoal-900"
              }`}
              title="Maximize Practice Exam Simulator"
            >
              <Maximize2 className="h-3 w-3" />
              <span>Exam</span>
            </button>
          </div>
        </div>
      </header>

      {/* Backend Offline Banner */}
      {backendOffline && (
        <div className="flex items-center justify-between gap-3 border-b border-terracotta-200 bg-terracotta-50 px-4 py-2 text-xs text-terracotta-700 shrink-0">
          <div className="flex items-center gap-2">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>
              Cannot reach the FastAPI backend at{" "}
              <code className="font-mono font-semibold">
                {process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"}
              </code>
              . Start the Python server and retry.
            </span>
          </div>
          <button
            type="button"
            onClick={() => void bootstrap()}
            className="rounded-lg border border-terracotta-300 bg-white px-2.5 py-1 text-[11px] font-semibold text-terracotta-700 hover:bg-terracotta-100"
          >
            Retry
          </button>
        </div>
      )}

      {/* Mobile / Tablet Tab Switcher (< lg) */}
      <div className="flex lg:hidden border-b border-cream-300 bg-cream-50 px-3 py-1.5 gap-1.5 shrink-0">
        <button
          type="button"
          onClick={() => setMobileTab("reviewer")}
          className={`flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-semibold transition-colors ${
            mobileTab === "reviewer"
              ? "bg-charcoal-900 text-cream-50"
              : "bg-cream-100 text-charcoal-600"
          }`}
        >
          <BookOpen className="h-3.5 w-3.5" />
          Syllabus Reviewer
        </button>
        <button
          type="button"
          onClick={() => setMobileTab("exam")}
          className={`flex-1 inline-flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-semibold transition-colors ${
            mobileTab === "exam"
              ? "bg-charcoal-900 text-cream-50"
              : "bg-cream-100 text-charcoal-600"
          }`}
        >
          <GraduationCap className="h-3.5 w-3.5" />
          Exam Simulator
        </button>
      </div>

      {/* Main Dual-Window Split Workspace */}
      <main
        ref={splitContainerRef}
        className="flex flex-1 min-h-0 w-full overflow-hidden"
      >
        {/* LEFT WINDOW: Verbatim Syllabus Reviewer */}
        <section
          aria-label="Verbatim Syllabus Reviewer"
          style={
            layout === "split" ? { width: `${splitPercent}%` } : undefined
          }
          className={`h-full min-h-0 min-w-0 flex-col ${
            layout === "right"
              ? "hidden"
              : layout === "left"
              ? "flex w-full"
              : `${mobileTab === "reviewer" ? "flex w-full" : "hidden"} lg:flex`
          }`}
        >
          <SyllabusReviewer
            syllabus={syllabus}
            chapters={chapters}
            activeSectionId={activeSectionId}
            onSelectSection={(id) => {
              setActiveSectionId(id);
              setHighlightTarget(null);
            }}
            highlightTarget={highlightTarget}
            jumpTarget={jumpTarget}
            onClearHighlight={() => setHighlightTarget(null)}
            missedLOs={missedLOs}
            llmConfigured={status?.llm_configured ?? false}
            onOpenUpload={() => setUploadOpen(true)}
          />
        </section>

        {/* RESIZABLE SPLIT DIVIDER (Desktop Split Mode) */}
        {layout === "split" && (
          <div
            role="separator"
            aria-orientation="vertical"
            aria-label="Resize Reviewer and Exam panes"
            tabIndex={0}
            onPointerDown={() => setIsDragging(true)}
            onDoubleClick={() => setSplitPercent(48)}
            onKeyDown={(e) => {
              if (e.key === "ArrowLeft") {
                setSplitPercent((p) => Math.max(28, p - 3));
              } else if (e.key === "ArrowRight") {
                setSplitPercent((p) => Math.min(72, p + 3));
              }
            }}
            title="Drag to resize · Double-click to reset"
            className={`hidden lg:flex w-2 shrink-0 cursor-col-resize items-center justify-center border-x border-cream-300 transition-colors ${
              isDragging
                ? "bg-sage-200"
                : "bg-cream-200/75 hover:bg-sage-100"
            }`}
          >
            <div
              className={`h-12 w-1 rounded-full transition-colors ${
                isDragging ? "bg-sage-600" : "bg-cream-400"
              }`}
            />
          </div>
        )}

        {/* RIGHT WINDOW: Official-Style Practice Exam Simulator */}
        <section
          aria-label="Official-Style Practice Exam Simulator"
          style={
            layout === "split"
              ? { width: `${100 - splitPercent}%` }
              : undefined
          }
          className={`h-full min-h-0 min-w-0 flex-col ${
            layout === "left"
              ? "hidden"
              : layout === "right"
              ? "flex w-full"
              : `${mobileTab === "exam" ? "flex w-full" : "hidden"} lg:flex`
          }`}
        >
          <ExamSimulator
            syllabus={syllabus}
            chapters={chapters}
            activeSectionId={activeSectionId}
            activeChapter={activeChapter}
            llmConfigured={status?.llm_configured ?? false}
            missedLOs={missedLOs}
            onRefreshMissedLOs={loadMissedLOs}
            onLocateInReviewer={handleLocateInReviewer}
            onJumpToSection={handleJumpToSection}
          />
        </section>
      </main>

      {/* PDF Upload Modal */}
      <UploadModal
        isOpen={uploadOpen}
        onClose={() => setUploadOpen(false)}
        onUploaded={handleUploaded}
        hasExistingSyllabus={Boolean(syllabus)}
      />
    </div>
  );
}
