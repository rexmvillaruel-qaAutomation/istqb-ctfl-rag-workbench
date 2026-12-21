"use client";

import React, { useRef, useState } from "react";
import {
  CheckCircle2,
  FileText,
  Loader2,
  ShieldCheck,
  UploadCloud,
  X,
} from "lucide-react";
import { uploadSyllabusPdf } from "@/lib/api";
import type { UploadResponse } from "@/lib/types";

interface UploadModalProps {
  isOpen: boolean;
  onClose: () => void;
  onUploaded: (result: UploadResponse) => void;
  hasExistingSyllabus: boolean;
}

export function UploadModal({
  isOpen,
  onClose,
  onUploaded,
  hasExistingSyllabus,
}: UploadModalProps) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedName, setSelectedName] = useState<string | null>(null);

  if (!isOpen) return null;

  async function handleFile(file: File) {
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setError("Please select a valid PDF file (official ISTQB CTFL v4.0.1 Syllabus PDF).");
      return;
    }
    setSelectedName(file.name);
    setError(null);
    setUploading(true);
    try {
      const res = await uploadSyllabusPdf(file);
      onUploaded(res);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to upload and index PDF.");
    } finally {
      setUploading(false);
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-charcoal-950/45 backdrop-blur-[2px] p-4"
      role="dialog"
      aria-modal="true"
      aria-label="Upload ISTQB CTFL v4.0.1 Syllabus PDF"
    >
      <div className="w-full max-w-lg rounded-2xl border border-cream-300 bg-cream-50 shadow-elevated overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-cream-300 bg-cream-100/80 px-6 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-sage-100 text-sage-700">
              <FileText className="h-4 w-4" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-charcoal-900">
                Upload Official ISTQB CTFL v4.0.1 Syllabus
              </h2>
              <p className="text-xs text-charcoal-500">
                Parsed hierarchically as your sole source of truth
              </p>
            </div>
          </div>
          {hasExistingSyllabus && !uploading && (
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg p-1.5 text-charcoal-500 hover:bg-cream-200 hover:text-charcoal-900 transition-colors"
              aria-label="Close upload dialog"
            >
              <X className="h-4 w-4" />
            </button>
          )}
        </div>

        {/* Body */}
        <div className="p-6 space-y-4">
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setDragging(true);
            }}
            onDragLeave={() => setDragging(false)}
            onDrop={(e) => {
              e.preventDefault();
              setDragging(false);
              const file = e.dataTransfer.files?.[0];
              if (file) void handleFile(file);
            }}
            onClick={() => !uploading && inputRef.current?.click()}
            className={`cursor-pointer rounded-xl border-2 border-dashed px-6 py-10 text-center transition-all ${
              dragging
                ? "border-sage-500 bg-sage-50"
                : "border-cream-400 bg-cream-100/50 hover:border-sage-400 hover:bg-cream-100"
            } ${uploading ? "pointer-events-none opacity-80" : ""}`}
          >
            <input
              ref={inputRef}
              type="file"
              accept=".pdf,application/pdf"
              className="hidden"
              onChange={(e) => {
                const file = e.target.files?.[0];
                if (file) void handleFile(file);
                e.target.value = "";
              }}
            />

            {uploading ? (
              <div className="flex flex-col items-center gap-3">
                <Loader2 className="h-9 w-9 animate-spin text-sage-600" />
                <div className="space-y-1">
                  <p className="text-sm font-medium text-charcoal-900">
                    Parsing & indexing {selectedName || "syllabus PDF"}...
                  </p>
                  <p className="text-xs text-charcoal-500">
                    Extracting Chapters, Sections, FL Learning Objectives, K-levels & building FAISS index
                  </p>
                </div>
              </div>
            ) : (
              <div className="flex flex-col items-center gap-3">
                <div className="flex h-12 w-12 items-center justify-center rounded-full bg-sage-100 text-sage-700">
                  <UploadCloud className="h-6 w-6" />
                </div>
                <div className="space-y-1">
                  <p className="text-sm font-medium text-charcoal-900">
                    Drop the official ISTQB CTFL v4.0.1 PDF here, or{" "}
                    <span className="text-sage-600 underline underline-offset-2">
                      browse files
                    </span>
                  </p>
                  <p className="text-xs text-charcoal-500">
                    PDF only · Stored locally on your machine
                  </p>
                </div>
              </div>
            )}
          </div>

          {error && (
            <div className="rounded-lg border border-terracotta-200 bg-terracotta-50 px-3.5 py-2.5 text-xs text-terracotta-700">
              {error}
            </div>
          )}

          {/* Pipeline guarantees */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1">
            <div className="flex items-start gap-2 rounded-lg border border-cream-300 bg-cream-100/60 p-2.5">
              <ShieldCheck className="h-4 w-4 text-sage-600 shrink-0 mt-0.5" />
              <div className="text-[11px] leading-relaxed text-charcoal-600">
                <span className="font-semibold text-charcoal-800">Strict Single Source:</span>{" "}
                Zero web search; every answer & quote verified verbatim against this PDF.
              </div>
            </div>
            <div className="flex items-start gap-2 rounded-lg border border-cream-300 bg-cream-100/60 p-2.5">
              <CheckCircle2 className="h-4 w-4 text-sage-600 shrink-0 mt-0.5" />
              <div className="text-[11px] leading-relaxed text-charcoal-600">
                <span className="font-semibold text-charcoal-800">Structure-Aware RAG:</span>{" "}
                Preserves Chapters, Sub-sections, FL-X.Y.Z codes, K1–K3 tags & exact pages.
              </div>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
