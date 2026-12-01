export interface Work {
  id: number;
  kind: string;
  title: string;
  translated_title: string | null;
  author: string | null;
  description: string | null;
  cover_url: string | null;
  source_host: string | null;
  source_lang: string;
  target_lang: string;
  status: "importing" | "ready" | "failed";
  error: string | null;
  followed: boolean;
  auto_translate_new: boolean;
  preload_count: number;
  engine_profile_id: number | null;
  fallback_profile_id: number | null;
  new_chapters: number;
  last_checked_at: string | null;
  has_source: boolean;
  chapter_count: number;
  translated_count: number;
  progress_chapter_id: number | null;
  progress_position: number | null;
}

export interface ChapterRow {
  id: number;
  position: number;
  number: number | null;
  title: string;
  original_title: string;
  status: "pending" | "fetched" | "locked" | "failed";
  error: string | null;
  is_new: boolean;
  translated: boolean;
  job_status: "queued" | "running" | null;
}

export interface ReadPayload {
  id: number;
  work_id: number;
  work_title: string;
  position: number;
  number: number | null;
  title: string;
  chapter_status: ChapterRow["status"];
  chapter_error: string | null;
  url: string | null;
  translated: boolean;
  partial: boolean;
  paragraphs: string[];
  total_paragraphs: number;
  engine: string | null;
  model: string | null;
  warnings: number;
  job: { id: number; status: string; done: number; total: number; error: string | null; ahead: number } | null;
  failure: string | null;
  prev_id: number | null;
  next_id: number | null;
  scroll_ratio: number;
}

export interface GlossaryTerm {
  id: number;
  source: string;
  target: string;
  category: string;
  origin: "auto" | "user";
  notes: string | null;
}

export interface GlossaryChange {
  term: GlossaryTerm;
  affected: number;
}

export interface Engine {
  id: number;
  name: string;
  kind: "ollama" | "gemini" | "openai_compatible";
  model: string;
  base_url: string | null;
  is_default: boolean;
  is_cloud: boolean;
  has_api_key: boolean;
}

export interface Credential {
  id: number;
  domain: string;
  updated_at: string;
}

export interface Job {
  id: number;
  type: string;
  status: "queued" | "running" | "done" | "failed" | "cancelled";
  priority: number;
  origin: string;
  work_id: number | null;
  chapter_id: number | null;
  attempts: number;
  max_attempts: number;
  run_after: string;
  progress_done: number;
  progress_total: number;
  error: string | null;
  work_title: string | null;
  chapter_title: string | null;
}

export interface ExportPreview {
  total: number;
  translated: number;
  missing: number[];
  missing_count: number;
}

export interface EngineStatus {
  engine: string | null;
  ok: boolean;
  detail: string;
}
