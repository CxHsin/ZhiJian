export type Check = {
  status: "ok" | "error";
  message?: string;
  version?: string;
  postgres_major?: number;
};

export type ReadyResponse = {
  status: "ready" | "not_ready";
  service: string;
  checks: Record<string, Check>;
  error?: {
    code: string;
    message: string;
  };
};

export type RuntimeResponse = {
  service: string;
  api_version: string;
  app_version: string;
  environment: "development" | "test" | "demo";
  formal_demo: boolean;
  ai_runtime: "real" | "offline_test";
  offline_ai_isolation: string;
  storage_root_configured: boolean;
  database_backend: "postgresql";
  ai: {
    mode: "real" | "offline_test";
    deterministic: boolean;
    formal_demo_eligible: boolean;
    offline_test_only: boolean;
    capabilities: string[];
  };
};

export type User = {
  id: string;
  email: string;
  role: "user" | "admin";
  status: "active" | "disabled";
};

export type AuthResponse = {
  user: User;
  access_token: string;
  token_type: "bearer";
  expires_in: number;
};

export type AdminAccount = User;

export type AdminServiceStatus = {
  capability: "ocr" | "embedding" | "llm";
  status: "available" | "unavailable" | "not_configured";
  last_test_at: string | null;
  failure_category: string | null;
  configured_count: number;
  metrics: {
    requests: number;
    successes: number;
    failures: number;
    latency: { count: number; average_ms: number | null; max_ms: number | null };
  };
};

export type AdminObservability = {
  services: AdminServiceStatus[];
  metrics: {
    requests: number;
    successes: number;
    failures: number;
    latency: { count: number; average_ms: number | null; max_ms: number | null };
  };
  semantic_index_queue: Record<string, number>;
};

export type FormalNote = {
  id: string;
  title: string;
  body: string;
  created_at: string;
  updated_at: string;
  category: OrganizationItem | null;
  tags: OrganizationItem[];
  evidence?: KeywordEvidence[];
  match?: KeywordMatch;
  image?: ImageMetadata;
  latest_ocr_text?: string | null;
  latest_ocr_blocks?: Array<Record<string, unknown>> | null;
};

export type SemanticIndex = {
  status: "pending" | "ready" | "failed" | "invalid" | "unavailable";
  content_version: number;
  indexed_content_version: number | null;
  model: string | null;
  dimension: number | null;
  chunk_count: number;
  failure: {
    category: string;
    recovery_direction: string;
  } | null;
  updated_at: string | null;
};

export type KeywordEvidence = {
  title: string;
  snippet: string;
};

export type KeywordMatch = {
  source: "keyword" | "semantic" | "hybrid";
  explanation: string;
};

export type RetrievalMetadata = {
  mode: "keyword" | "semantic" | "hybrid";
  degraded: boolean;
  incomplete: boolean;
  message: string | null;
};

export type NoteSearchCitation = {
  note_id?: string;
  title: string;
  snippet: string;
};

export type NoteSearchMessage = {
  tool_events?: {tool: string; status: string; note_id?: string; title?: string}[];
  attachments?: {draft_id: string; filename: string; text: string}[];
  id: string;
  role: "user" | "assistant";
  content: string | null;
  citations: NoteSearchCitation[];
  retrieval: RetrievalMetadata | null;
  error: {
    service: string;
    category: string;
    recovery_direction: string;
  } | null;
  created_at: string;
};

export type NoteSearchSession = {
  id: string;
  title: string;
  category_id: string | null;
  tag_ids: string[];
  created_at: string;
  updated_at: string;
  messages?: NoteSearchMessage[];
};

export type OrganizationItem = {
  id: string;
  name: string;
  created_at?: string;
  updated_at?: string;
};

export type ImageMetadata = {
  id: string;
  filename: string;
  content_type: string;
  size: number;
  sha256: string;
  storage_key?: string;
};

export type OCRAttempt = {
  status: "success" | "failed";
  text: string | null;
  blocks: Array<Record<string, unknown>> | null;
  failure?: {
    category: string;
    recovery_direction: string;
  };
};

export type NoteDraft = {
  id: string;
  title: string;
  review_body: string;
  status: "draft" | "formalized";
  image: ImageMetadata;
  ocr: OCRAttempt | null;
  formal_note_id: string | null;
  created_at: string;
  updated_at: string;
};

export type NoteInput = {
  title: string;
  body: string;
  category_id?: string | null;
  tag_ids?: string[];
};

export type AIConfiguration = {
  id: string;
  capability: "ocr" | "embedding" | "llm";
  service_type: string;
  endpoint: string;
  model: string | null;
  dimension: number | null;
  timeout_seconds: number;
  max_retries: number;
  status: "available" | "unavailable";
  failure_category: string | null;
  has_api_key: boolean;
  api_key_masked: string | null;
  requires_reentry: boolean;
  recovery_direction: string | null;
  created_at: string;
  updated_at: string;
};

export type AICapabilityStatus = {
  capability: AIConfiguration["capability"];
  status: "not_configured" | "available" | "unavailable";
  failure_category: string | null;
  recovery_direction: string | null;
};

export type AIConfigurationInput = {
  service_type: string;
  endpoint: string;
  api_key: string | null;
  model: string | null;
  dimension: number | null;
  timeout_seconds: number;
  max_retries: number;
  status?: "available" | "unavailable";
  failure_category?: string | null;
};

export type AIServiceAdapter = {
  service_type: string;
  label: string;
  capabilities: Array<AIConfiguration["capability"]>;
  endpoint_hint: string;
  supports_custom_endpoint: boolean;
};

export type AIConnectionTestResult = {
  capability: AIConfiguration["capability"];
  deterministic: boolean;
  status: "available" | "unavailable";
  test_kind: "real" | "deterministic";
  payload?: Record<string, unknown>;
  failure?: {
    category: string;
    recovery_direction: string;
  };
};

const apiBase = import.meta.env.VITE_API_BASE_URL ?? "/api/v1";

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly body: unknown,
  ) {
    super(message);
    this.name = "ApiError";
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers as Record<string, string> | undefined),
    },
  });
  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      // Preserve the status even when the dependency failure has no JSON body.
    }
    throw new ApiError(`请求失败（${response.status}）`, response.status, body);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

async function getJson<T>(path: string): Promise<T> {
  return requestJson<T>(path);
}

async function requestFormData<T>(path: string, formData: FormData, token: string): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: formData,
  });
  if (!response.ok) {
    let body: unknown = null;
    try {
      body = await response.json();
    } catch {
      // Preserve the status even when the dependency failure has no JSON body.
    }
    throw new ApiError(`请求失败（${response.status}）`, response.status, body);
  }
  return response.json() as Promise<T>;
}

export const getReady = (): Promise<ReadyResponse> => getJson<ReadyResponse>("/health/ready");
export const getRuntime = (): Promise<RuntimeResponse> => getJson<RuntimeResponse>("/system/runtime");

export const register = (email: string, password: string): Promise<AuthResponse> =>
  requestJson<AuthResponse>("/auth/register", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });

export const login = (email: string, password: string): Promise<AuthResponse> =>
  requestJson<AuthResponse>("/auth/login", {
    method: "POST",
    body: JSON.stringify({ email, password }),
  });

export const getAdminAccounts = (token: string): Promise<{ items: AdminAccount[] }> =>
  requestJson<{ items: AdminAccount[] }>("/admin/users", {
    headers: { Authorization: `Bearer ${token}` },
  });

export const setAdminAccountStatus = (
  token: string,
  userId: string,
  status: "enable" | "disable",
): Promise<AdminAccount> =>
  requestJson<AdminAccount>(`/admin/users/${userId}/${status}`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
  });

export const resetAdminLogin = (token: string, userId: string): Promise<void> =>
  requestJson<void>(`/admin/users/${userId}/reset-login`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
  });

export const getAdminObservability = (token: string): Promise<AdminObservability> =>
  requestJson<AdminObservability>("/admin/observability", {
    headers: { Authorization: `Bearer ${token}` },
  });

export type NoteSearchParams = {
  q?: string;
  category_id?: string;
  tag_ids?: string[];
};

export const getNotes = (
  token: string,
  params: NoteSearchParams = {},
): Promise<{ items: FormalNote[]; retrieval?: RetrievalMetadata }> => {
  const search = new URLSearchParams();
  if (params.q?.trim()) search.set("q", params.q.trim());
  if (params.category_id) search.set("category_id", params.category_id);
  for (const tagId of params.tag_ids ?? []) search.append("tag_ids", tagId);
  const suffix = search.toString() ? `?${search.toString()}` : "";
  return requestJson<{ items: FormalNote[]; retrieval?: RetrievalMetadata }>(`/notes${suffix}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
};

export const getNoteSearchSessions = (
  token: string,
): Promise<{ items: NoteSearchSession[] }> =>
  requestJson<{ items: NoteSearchSession[] }>("/note-search-sessions", {
    headers: { Authorization: `Bearer ${token}` },
  });

export const createNoteSearchSession = (
  token: string,
  input: { title?: string; category_id?: string | null; tag_ids?: string[] },
): Promise<NoteSearchSession> =>
  requestJson<NoteSearchSession>("/note-search-sessions", {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify(input),
  });

export const getNoteSearchSession = (
  token: string,
  sessionId: string,
): Promise<NoteSearchSession> =>
  requestJson<NoteSearchSession>(`/note-search-sessions/${sessionId}`, {
    headers: { Authorization: `Bearer ${token}` },
  });

export const askNoteSearchSession = (
  token: string,
  sessionId: string,
  question: string,
  imageDraftIds: string[] = [],
): Promise<{
  session: NoteSearchSession;
  user_message: NoteSearchMessage;
  assistant_message: NoteSearchMessage;
  messages: NoteSearchMessage[];
}> =>
  requestJson(`/note-search-sessions/${sessionId}/messages`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({ question, image_draft_ids: imageDraftIds }),
  });

export const createNote = (token: string, input: NoteInput): Promise<FormalNote> =>
  requestJson<FormalNote>("/notes", {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify(input),
  });

export const updateNote = (
  token: string,
  noteId: string,
  input: NoteInput,
): Promise<FormalNote> =>
  requestJson<FormalNote>(`/notes/${noteId}`, {
    method: "PUT",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify(input),
  });

export const deleteNote = (token: string, noteId: string): Promise<void> =>
  requestJson<void>(`/notes/${noteId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });

export const getSemanticIndex = (token: string, noteId: string): Promise<SemanticIndex> =>
  requestJson<SemanticIndex>(`/notes/${noteId}/semantic-index`, {
    headers: { Authorization: `Bearer ${token}` },
  });

export const retrySemanticIndex = (token: string, noteId: string): Promise<FormalNote> =>
  requestJson<FormalNote>(`/notes/${noteId}/semantic-index/retry`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
  });

export const getCategories = (token: string): Promise<{ items: OrganizationItem[] }> =>
  requestJson<{ items: OrganizationItem[] }>("/categories", {
    headers: { Authorization: `Bearer ${token}` },
  });

export const createCategory = (token: string, name: string): Promise<OrganizationItem> =>
  requestJson<OrganizationItem>("/categories", {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({ name }),
  });

export const updateCategory = (
  token: string,
  categoryId: string,
  name: string,
): Promise<OrganizationItem> =>
  requestJson<OrganizationItem>(`/categories/${categoryId}`, {
    method: "PUT",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({ name }),
  });

export const deleteCategory = (token: string, categoryId: string): Promise<void> =>
  requestJson<void>(`/categories/${categoryId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });

export const getTags = (token: string): Promise<{ items: OrganizationItem[] }> =>
  requestJson<{ items: OrganizationItem[] }>("/tags", {
    headers: { Authorization: `Bearer ${token}` },
  });

export const createTag = (token: string, name: string): Promise<OrganizationItem> =>
  requestJson<OrganizationItem>("/tags", {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({ name }),
  });

export const updateTag = (
  token: string,
  tagId: string,
  name: string,
): Promise<OrganizationItem> =>
  requestJson<OrganizationItem>(`/tags/${tagId}`, {
    method: "PUT",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify({ name }),
  });

export const deleteTag = (token: string, tagId: string): Promise<void> =>
  requestJson<void>(`/tags/${tagId}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });

export const getNoteDrafts = (token: string): Promise<{ items: NoteDraft[] }> =>
  requestJson<{ items: NoteDraft[] }>("/note-drafts", {
    headers: { Authorization: `Bearer ${token}` },
  });

export const uploadNoteDraft = (token: string, file: File): Promise<NoteDraft> => {
  const formData = new FormData();
  formData.append("file", file);
  return requestFormData<NoteDraft>("/note-drafts", formData, token);
};

export const getNoteDraftImage = async (token: string, draftId: string): Promise<string> => {
  const response = await fetch(`${apiBase}/note-drafts/${draftId}/image`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!response.ok) {
    throw new ApiError(`请求失败（${response.status}）`, response.status, null);
  }
  return URL.createObjectURL(await response.blob());
};

export const updateNoteDraft = (
  token: string,
  draftId: string,
  input: { title?: string; body?: string },
): Promise<NoteDraft> =>
  requestJson<NoteDraft>(`/note-drafts/${draftId}`, {
    method: "PUT",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify(input),
  });

export const retryNoteDraftOCR = (token: string, draftId: string): Promise<NoteDraft> =>
  requestJson<NoteDraft>(`/note-drafts/${draftId}/ocr`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
  });

export const formalizeNoteDraft = (
  token: string,
  draftId: string,
  input: { title: string; body: string },
): Promise<FormalNote> =>
  requestJson<FormalNote>(`/note-drafts/${draftId}/formalize`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify(input),
  });

export const getAIConfigurations = (token: string): Promise<{ items: AIConfiguration[] }> =>
  requestJson<{ items: AIConfiguration[] }>("/ai-configurations", {
    headers: { Authorization: `Bearer ${token}` },
  });

export const getAICapabilities = (token: string): Promise<{ items: AICapabilityStatus[] }> =>
  requestJson<{ items: AICapabilityStatus[] }>("/ai-capabilities", {
    headers: { Authorization: `Bearer ${token}` },
  });

export const getAIServiceAdapters = (token: string): Promise<{ items: AIServiceAdapter[] }> =>
  requestJson<{ items: AIServiceAdapter[] }>("/ai-service-adapters", {
    headers: { Authorization: `Bearer ${token}` },
  });

export const testAIConfiguration = (
  token: string,
  capability: AIConfiguration["capability"],
  input: AIConfigurationInput,
): Promise<AIConnectionTestResult> =>
  requestJson<AIConnectionTestResult>(`/ai-configurations/${capability}/test`, {
    method: "POST",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify(input),
  });

export const saveAIConfiguration = (
  token: string,
  capability: AIConfiguration["capability"],
  input: AIConfigurationInput,
): Promise<AIConfiguration> =>
  requestJson<AIConfiguration>(`/ai-configurations/${capability}`, {
    method: "PUT",
    headers: { Authorization: `Bearer ${token}` },
    body: JSON.stringify(input),
  });

export const deleteAIConfiguration = (
  token: string,
  capability: AIConfiguration["capability"],
): Promise<void> =>
  requestJson<void>(`/ai-configurations/${capability}`, {
    method: "DELETE",
    headers: { Authorization: `Bearer ${token}` },
  });

export const renameNoteSearchSession = (token: string, id: string, title: string): Promise<NoteSearchSession> => requestJson<NoteSearchSession>(`/note-search-sessions/${id}`, {method: "PATCH", headers: {Authorization: `Bearer ${token}`}, body: JSON.stringify({title})});
export const deleteNoteSearchSession = (token: string, id: string): Promise<void> => requestJson<void>(`/note-search-sessions/${id}`, {method: "DELETE", headers: {Authorization: `Bearer ${token}`}});

export type AdminContent = { title: string; body?: string; messages?: {role: string; content: string | null; created_at: string}[] };
export type AdminAccountDetail = {
  account: AdminAccount & {created_at: string | null; last_login_at: string | null};
  stats: {notes: number; drafts: number; sessions: number; messages: number; attachment_bytes: number};
  notes: {id: string; title: string; updated_at: string}[];
  drafts: {id: string; title: string; filename: string; status: string; updated_at: string}[];
  sessions: {id: string; title: string; updated_at: string}[];
  configurations: {capability: string; service_type: string; model: string | null; has_api_key: boolean; status: string; last_test_at: string | null; failure_category: string | null}[];
  usage: {available: boolean; reason: string};
  events: {id: string; actor: string; time: string; action: string; outcome: string}[];
};
export const getAdminAccountDetail = (token: string, id: string): Promise<AdminAccountDetail> =>
  requestJson(`/admin/users/${id}`, {headers: {Authorization: `Bearer ${token}`}});
export const getAdminAccountContent = (token: string, id: string, kind: string, resourceId: string): Promise<AdminContent> =>
  requestJson(`/admin/users/${id}/content/${kind}/${resourceId}`, {headers: {Authorization: `Bearer ${token}`}});

export const importDocument = (token: string, file: File): Promise<{text: string; warnings: string[]}> => {
  const form = new FormData();
  form.append("file", file);
  return requestFormData("/document-imports", form, token);
};

export async function streamNoteSearchSession(token: string, sessionId: string, question: string, imageDraftIds: string[], onEvent: (kind: string, data: any) => void): Promise<Awaited<ReturnType<typeof askNoteSearchSession>>> {
  const response = await fetch(`${apiBase}/note-search-sessions/${sessionId}/stream`, {method: "POST", headers: {Authorization: `Bearer ${token}`, "Content-Type": "application/json"}, body: JSON.stringify({question, image_draft_ids: imageDraftIds})});
  if (!response.ok) throw new ApiError(`请求失败（${response.status}）`, response.status, await response.json().catch(() => null));
  if (!response.body) throw new Error("浏览器未提供响应流");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result: Awaited<ReturnType<typeof askNoteSearchSession>> | undefined;
  try {
    while (true) {
      const {value, done} = await reader.read();
      buffer += decoder.decode(value, {stream: !done}).replace(/\r\n/g, "\n");
      let boundary;
      while ((boundary = buffer.indexOf("\n\n")) !== -1) {
        const frame = buffer.slice(0, boundary); buffer = buffer.slice(boundary + 2);
        const kind = frame.split("\n").find(line => line.startsWith("event:"))?.slice(6).trim();
        const raw = frame.split("\n").filter(line => line.startsWith("data:")).map(line => line.slice(5).trimStart()).join("\n");
        if (!kind || !raw) continue;
        const data = JSON.parse(raw);
        if (kind === "error") throw new Error(data.message);
        if (kind === "done") result = data;
        else onEvent(kind, data);
      }
      if (done) break;
    }
  } finally { reader.releaseLock(); }
  if (!result) throw new Error("连接中断，请重新打开会话查看结果");
  return result;
}

export const getCurrentUser = (token: string): Promise<User> => requestJson("/auth/me", {headers: {Authorization: `Bearer ${token}`}});
export const revokeLogin = (token: string): Promise<void> => requestJson("/auth/logout", {method: "POST", headers: {Authorization: `Bearer ${token}`}});
