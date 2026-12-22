import type {
  AppStatusResponse,
  ExamMode,
  ExplainSectionResponse,
  GenerateQuestionsRequest,
  GenerateQuestionsResponse,
  MissedLOsResponse,
  OptionKey,
  SampleExamDetailResponse,
  SampleExamListResponse,
  SampleExamOptionKey,
  SampleExamSubmitResponse,
  SampleExamUploadResponse,
  SearchResponse,
  SectionsResponse,
  SectionSummary,
  UploadResponse,
  VerifyAnswerResponse,
} from "./types";

const API_BASE = (
  process.env.NEXT_PUBLIC_API_URL || "http://127.0.0.1:8000"
).replace(/\/+$/, "");

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function handleResponse<T>(res: Response): Promise<T> {
  if (!res.ok) {
    let detail = `Request failed (${res.status})`;
    try {
      const data = await res.json();
      if (typeof data?.detail === "string") {
        detail = data.detail;
      } else if (data?.detail) {
        detail = JSON.stringify(data.detail);
      }
    } catch {
      const txt = await res.text().catch(() => "");
      if (txt) detail = txt;
    }
    throw new ApiError(detail, res.status);
  }
  return (await res.json()) as T;
}

export async function fetchStatus(): Promise<AppStatusResponse> {
  const res = await fetch(`${API_BASE}/status`, { cache: "no-store" });
  return handleResponse<AppStatusResponse>(res);
}

export async function uploadSyllabusPdf(file: File): Promise<UploadResponse> {
  const form = new FormData();
  form.append("file", file);
  const res = await fetch(`${API_BASE}/upload`, {
    method: "POST",
    body: form,
  });
  return handleResponse<UploadResponse>(res);
}

export async function fetchSections(params?: {
  chapter?: number;
  k_level?: string;
  search?: string;
  include_text?: boolean;
}): Promise<SectionsResponse> {
  const qs = new URLSearchParams();
  if (params?.chapter !== undefined) qs.set("chapter", String(params.chapter));
  if (params?.k_level) qs.set("k_level", params.k_level);
  if (params?.search) qs.set("search", params.search);
  if (params?.include_text !== undefined) {
    qs.set("include_text", String(params.include_text));
  }
  const query = qs.toString() ? `?${qs.toString()}` : "";
  const res = await fetch(`${API_BASE}/sections${query}`, { cache: "no-store" });
  return handleResponse<SectionsResponse>(res);
}

export async function fetchSectionDetail(sectionId: string): Promise<SectionSummary> {
  const res = await fetch(
    `${API_BASE}/sections/${encodeURIComponent(sectionId)}`,
    { cache: "no-store" }
  );
  return handleResponse<SectionSummary>(res);
}

export async function searchSyllabus(
  query: string,
  topK = 10
): Promise<SearchResponse> {
  const qs = new URLSearchParams({ q: query, top_k: String(topK) });
  const res = await fetch(`${API_BASE}/search?${qs.toString()}`, {
    cache: "no-store",
  });
  return handleResponse<SearchResponse>(res);
}

export async function explainSection(
  sectionId: string,
  userQuestion?: string
): Promise<ExplainSectionResponse> {
  const res = await fetch(`${API_BASE}/explain-section`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      section_id: sectionId,
      user_question: userQuestion?.trim() || null,
    }),
  });
  return handleResponse<ExplainSectionResponse>(res);
}

export async function generateQuestions(
  payload: GenerateQuestionsRequest
): Promise<GenerateQuestionsResponse> {
  const res = await fetch(`${API_BASE}/generate-questions`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<GenerateQuestionsResponse>(res);
}

export async function verifyAnswers(payload: {
  mode: ExamMode;
  exam_set_id?: string | null;
  elapsed_seconds?: number | null;
  answers: Array<{ question_id: string; selected_option: OptionKey | null }>;
}): Promise<VerifyAnswerResponse> {
  const res = await fetch(`${API_BASE}/verify-answer`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  return handleResponse<VerifyAnswerResponse>(res);
}

export async function fetchMissedLOs(
  includeMastered = false
): Promise<MissedLOsResponse> {
  const res = await fetch(
    `${API_BASE}/missed-los?include_mastered=${String(includeMastered)}`,
    { cache: "no-store" }
  );
  return handleResponse<MissedLOsResponse>(res);
}

export async function clearMissedLO(loCode: string): Promise<void> {
  const res = await fetch(
    `${API_BASE}/missed-los/${encodeURIComponent(loCode)}`,
    { method: "DELETE" }
  );
  await handleResponse(res);
}

export async function resetMissedLOs(): Promise<void> {
  const res = await fetch(`${API_BASE}/missed-los/reset`, { method: "POST" });
  await handleResponse(res);
}

// ---------------------------------------------------------------------------
// Official Sample Exams API
// ---------------------------------------------------------------------------

export async function uploadSampleExam(
  title: string,
  questionsPdf: File,
  answersPdf: File
): Promise<SampleExamUploadResponse> {
  const form = new FormData();
  form.append("title", title);
  form.append("questions_pdf", questionsPdf);
  form.append("answers_pdf", answersPdf);
  const res = await fetch(`${API_BASE}/api/sample-exams/upload`, {
    method: "POST",
    body: form,
  });
  return handleResponse<SampleExamUploadResponse>(res);
}

export async function fetchSampleExams(): Promise<SampleExamListResponse> {
  const res = await fetch(`${API_BASE}/api/sample-exams`, { cache: "no-store" });
  return handleResponse<SampleExamListResponse>(res);
}

export async function fetchSampleExamDetail(
  examId: string
): Promise<SampleExamDetailResponse> {
  const res = await fetch(
    `${API_BASE}/api/sample-exams/${encodeURIComponent(examId)}`,
    { cache: "no-store" }
  );
  return handleResponse<SampleExamDetailResponse>(res);
}

export async function submitSampleExam(
  examId: string,
  payload: {
    answers: Array<{
      question_id?: string;
      question_number?: number;
      selected_option?: string | null;
      selected_options?: SampleExamOptionKey[];
    }>;
    elapsed_seconds?: number | null;
  }
): Promise<SampleExamSubmitResponse> {
  const res = await fetch(
    `${API_BASE}/api/sample-exams/${encodeURIComponent(examId)}/submit`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }
  );
  return handleResponse<SampleExamSubmitResponse>(res);
}

export async function deleteSampleExam(examId: string): Promise<void> {
  const res = await fetch(
    `${API_BASE}/api/sample-exams/${encodeURIComponent(examId)}`,
    { method: "DELETE" }
  );
  await handleResponse(res);
}

export function getSampleExamPageImageUrl(
  examId: string,
  pageNumber: number
): string {
  return `${API_BASE}/api/sample-exams/${encodeURIComponent(examId)}/page-image/${pageNumber}`;
}
