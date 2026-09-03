import { FormEvent, useEffect, useState } from "react";

import {
  ApiError,
  createNote,
  createNoteSearchSession,
  createCategory,
  createTag,
  deleteNote,
  deleteCategory,
  deleteTag,
  deleteAIConfiguration,
  getNotes,
  getCategories,
  getTags,
  getNoteDrafts,
  getNoteSearchSession,
  getNoteSearchSessions,
  getAICapabilities,
  getAIServiceAdapters,
  getAIConfigurations,
  getAdminAccounts,
  getAdminObservability,
  getReady,
  getRuntime,
  getSemanticIndex,
  login,
  getNoteDraftImage,
  register,
  formalizeNoteDraft,
  retryNoteDraftOCR,
  retrySemanticIndex,
  resetAdminLogin,
  setAdminAccountStatus,
  askNoteSearchSession,
  saveAIConfiguration,
  testAIConfiguration,
  updateNoteDraft,
  uploadNoteDraft,
  updateNote,
  updateCategory,
  updateTag,
  type AIConnectionTestResult,
  type AIConfiguration,
  type AIConfigurationInput,
  type AICapabilityStatus,
  type AIServiceAdapter,
  type AdminAccount,
  type AdminObservability,
  type AuthResponse,
  type FormalNote,
  type NoteInput,
  type NoteSearchMessage,
  type NoteSearchSession,
  type NoteDraft,
  type OrganizationItem,
  type ReadyResponse,
  type RuntimeResponse,
  type RetrievalMetadata,
  type SemanticIndex,
  type User,
} from "./api";

type Capability = AIConfiguration["capability"];
type LoadState = {
  runtime: RuntimeResponse | null;
  ready: ReadyResponse | null;
  error: string | null;
};
type ConfigForm = {
  service_type: string;
  endpoint: string;
  api_key: string;
  model: string;
  dimension: string;
  timeout_seconds: string;
  max_retries: string;
};

type WorkspaceSection = "notes" | "drafts" | "sessions" | "settings" | "admin";

const navigationItems: Array<{
  id: WorkspaceSection;
  label: string;
  description: string;
  icon: string;
}> = [
  { id: "notes", label: "正式笔记", description: "记录和整理确认过的知识", icon: "N" },
  { id: "drafts", label: "图片草稿", description: "校对 OCR 后再正式化", icon: "D" },
  { id: "sessions", label: "检索会话", description: "只根据正式笔记问答", icon: "Q" },
  { id: "settings", label: "AI 配置", description: "管理服务与运行状态", icon: "S" },
  { id: "admin", label: "运行观测", description: "管理员运行控制台", icon: "A" },
];

const sectionContent: Record<WorkspaceSection, { eyebrow: string; title: string; description: string }> = {
  notes: { eyebrow: "知识库", title: "正式笔记", description: "把确认过的内容沉淀成随时可检索的知识。" },
  drafts: { eyebrow: "输入整理", title: "图片草稿", description: "先保留原图，再校对 OCR 结果并正式化。" },
  sessions: { eyebrow: "基于证据", title: "检索会话", description: "只根据你的正式笔记回答，依据不足时明确拒答。" },
  settings: { eyebrow: "工作区设置", title: "AI 配置", description: "配置 OCR、语义检索和问答服务，查看当前运行状态。" },
  admin: { eyebrow: "系统管理", title: "运行观测", description: "查看聚合运行指标和管理账户状态。" },
};

function sectionFromHash(): WorkspaceSection {
  const section = window.location.hash.replace(/^#/, "") as WorkspaceSection;
  return navigationItems.some((item) => item.id === section) ? section : "notes";
}

function emptyCapabilityStatus(capability: Capability): AICapabilityStatus {
  return {
    capability,
    status: "not_configured",
    failure_category: "not_configured",
    recovery_direction: "填写服务类型、地址和必要凭据后重新测试",
  };
}

const capabilities: Array<{ id: Capability; label: string; hint: string }> = [
  { id: "ocr", label: "OCR", hint: "图片文字识别" },
  { id: "embedding", label: "Embedding", hint: "语义检索向量" },
  { id: "llm", label: "大模型", hint: "基于笔记证据问答" },
];

function errorMessage(error: unknown): string {
  if (error instanceof ApiError && typeof error.body === "object" && error.body !== null) {
    const body = error.body as { error?: { message?: string } };
    if (body.error?.message) return body.error.message;
  }
  return error instanceof Error ? error.message : "请求失败，请稍后重试";
}

function formFromConfig(config: AIConfiguration | null, capability: Capability): ConfigForm {
  return {
    service_type: config?.service_type ?? (capability === "ocr" ? "json" : "openai_compatible"),
    endpoint: config?.endpoint ?? "",
    api_key: "",
    model: config?.model ?? "",
    dimension: config?.dimension?.toString() ?? "",
    timeout_seconds: config?.timeout_seconds.toString() ?? "10",
    max_retries: config?.max_retries.toString() ?? "2",
  };
}

function ConfigCard({
  capability,
  label,
  hint,
  token,
  config,
  adapters,
  capabilityStatus,
  onChanged,
  onSaved,
}: {
  capability: Capability;
  label: string;
  hint: string;
  token: string;
  config: AIConfiguration | null;
  adapters: AIServiceAdapter[];
  capabilityStatus: AICapabilityStatus;
  onChanged: (config: AIConfiguration | null) => void;
  onSaved?: (config: AIConfiguration) => void;
}) {
  const [form, setForm] = useState<ConfigForm>(() => formFromConfig(config, capability));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<AIConnectionTestResult | null>(null);

  const displayedStatus = config?.status ?? capabilityStatus.status;
  const displayedFailure = config?.failure_category ?? capabilityStatus.failure_category;
  const displayedRecovery = config?.recovery_direction ?? capabilityStatus.recovery_direction;

  useEffect(() => setForm(formFromConfig(config, capability)), [config, capability]);

  const update = (field: keyof ConfigForm, value: string) => {
    setForm((current) => ({ ...current, [field]: value }));
    setTestResult(null);
  };

  const inputFromForm = (): AIConfigurationInput => ({
    service_type: form.service_type,
    endpoint: form.endpoint,
    api_key: form.api_key.trim() || null,
    model: form.model.trim() || null,
    dimension: form.dimension.trim() ? Number(form.dimension) : null,
    timeout_seconds: Number(form.timeout_seconds),
    max_retries: Number(form.max_retries),
  });

  const testConnection = async () => {
    setBusy(true);
    setError(null);
    try {
      setTestResult(await testAIConfiguration(token, capability, inputFromForm()));
    } catch (testError) {
      setError(errorMessage(testError));
    } finally {
      setBusy(false);
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const input: AIConfigurationInput = inputFromForm();
    if (testResult?.status === "unavailable" && testResult.failure) {
      input.status = "unavailable";
      input.failure_category = testResult.failure.category;
    } else if (testResult?.status === "available") {
      input.status = "available";
      input.failure_category = null;
    }
    try {
      const saved = await saveAIConfiguration(token, capability, input);
      onChanged(saved);
      onSaved?.(saved);
      setTestResult(null);
    } catch (submissionError) {
      setError(errorMessage(submissionError));
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!window.confirm(`确定删除 ${label} 配置吗？加密密钥删除后不可恢复。`)) return;
    setBusy(true);
    setError(null);
    try {
      await deleteAIConfiguration(token, capability);
      onChanged(null);
    } catch (deletionError) {
      setError(errorMessage(deletionError));
    } finally {
      setBusy(false);
    }
  };

  return (
    <article className="config-card">
      <div className="config-heading">
        <div>
          <span className="label">{label}</span>
          <h3>{hint}</h3>
        </div>
          <span className={displayedStatus === "available" ? "status ok" : "status warn"}>
            {displayedStatus === "available" ? "可用" : displayedStatus === "unavailable" ? "不可用" : "未配置"}
          </span>
      </div>
      <form onSubmit={submit}>
        <label>
           适配器
           <select value={form.service_type} onChange={(event) => update("service_type", event.target.value)} required>
             {Array.from(new Set([
               ...adapters.filter((adapter) => adapter.capabilities.includes(capability)).map((adapter) => adapter.service_type),
               form.service_type,
             ])).map((serviceType) => (
               <option key={serviceType} value={serviceType}>{serviceType}</option>
             ))}
           </select>
         </label>
         <label>
           Endpoint <span className="muted">支持兼容自定义地址</span>
          <input type="url" value={form.endpoint} onChange={(event) => update("endpoint", event.target.value)} required />
        </label>
        <label>
          API Key <span className="muted">{config?.api_key_masked ?? "仅在此处输入，不会回显"}</span>
          <input
            type="password"
            value={form.api_key}
            onChange={(event) => update("api_key", event.target.value)}
            placeholder={config ? "留空以保留现有密钥" : "输入 API Key"}
            autoComplete="new-password"
            required={!config}
          />
        </label>
        <div className="field-grid">
          <label>
            模型
            <input value={form.model} onChange={(event) => update("model", event.target.value)} required={capability !== "ocr"} />
          </label>
          {capability === "embedding" && (
            <label>
              向量维度
              <input type="number" min="1" value={form.dimension} onChange={(event) => update("dimension", event.target.value)} required />
            </label>
          )}
        </div>
        <div className="field-grid">
          <label>
            超时（秒）
            <input type="number" min="0.1" max="60" step="0.1" value={form.timeout_seconds} onChange={(event) => update("timeout_seconds", event.target.value)} required />
          </label>
          <label>
            最大重试
            <input type="number" min="0" max="3" value={form.max_retries} onChange={(event) => update("max_retries", event.target.value)} required />
          </label>
        </div>
        {testResult && (
          <div className={testResult.status === "available" ? "test-result success" : "test-result failure"}>
            <strong>{testResult.status === "available" ? "连接测试成功" : "连接测试失败"}</strong>
            {testResult.failure && <p>{testResult.failure.category}：{testResult.failure.recovery_direction}</p>}
            {testResult.test_kind === "deterministic" && <p className="muted">当前为离线测试模式，结果仅用于验证流程。</p>}
          </div>
        )}
        {displayedStatus !== "available" && displayedRecovery && !testResult && (
          <p className="form-error">{displayedFailure}：{displayedRecovery}</p>
        )}
        {error && <p className="form-error">{error}</p>}
        <div className="actions">
          <button type="button" className="secondary" disabled={busy} onClick={testConnection}>{busy ? "测试中…" : "测试连接"}</button>
          <button type="submit" disabled={busy}>{busy ? "保存中…" : testResult?.status === "unavailable" ? "保存为不可用" : "保存配置"}</button>
          {config && <button type="button" className="secondary danger" disabled={busy} onClick={remove}>删除配置</button>}
        </div>
      </form>
    </article>
  );
}

function AdminPanel({ token }: { token: string }) {
  const [accounts, setAccounts] = useState<AdminAccount[]>([]);
  const [observability, setObservability] = useState<AdminObservability | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const refresh = async () => {
    setError(null);
    try {
      const [accountResult, observationResult] = await Promise.all([
        getAdminAccounts(token),
        getAdminObservability(token),
      ]);
      setAccounts(accountResult.items);
      setObservability(observationResult);
    } catch (loadError) {
      setError(errorMessage(loadError));
    }
  };

  useEffect(() => { void refresh(); }, [token]);

  const updateStatus = async (account: AdminAccount, action: "enable" | "disable") => {
    setBusyId(account.id);
    setError(null);
    try {
      const updated = await setAdminAccountStatus(token, account.id, action);
      setAccounts((current) => current.map((item) => item.id === updated.id ? updated : item));
    } catch (updateError) {
      setError(errorMessage(updateError));
    } finally {
      setBusyId(null);
    }
  };

  const resetLogin = async (account: AdminAccount) => {
    setBusyId(account.id);
    setError(null);
    try {
      await resetAdminLogin(token, account.id);
    } catch (resetError) {
      setError(errorMessage(resetError));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <section className="panel admin-panel" aria-label="管理员运行观测">
      <div className="notes-heading">
        <div>
          <span className="label">管理员控制台</span>
          <h2>账户与脱敏运行观测</h2>
          <p>这里只显示账户状态、服务可用性和聚合指标，不提供任何用户内容或 API Key。</p>
        </div>
        <button className="secondary" onClick={() => void refresh()}>刷新</button>
      </div>
      {error && <p className="form-error">{error}</p>}
      <div className="admin-summary-grid">
        <article className="admin-summary-card"><span className="label">API 请求</span><strong>{observability?.metrics.requests ?? "—"}</strong><p>成功 {observability?.metrics.successes ?? "—"} · 失败 {observability?.metrics.failures ?? "—"}</p></article>
        <article className="admin-summary-card"><span className="label">平均延迟</span><strong>{observability?.metrics.latency.average_ms == null ? "—" : observability.metrics.latency.average_ms + " ms"}</strong><p>仅保留聚合时间</p></article>
        <article className="admin-summary-card"><span className="label">索引队列</span><strong>{observability?.semantic_index_queue.pending ?? "—"} 待处理</strong><p>处理中 {observability?.semantic_index_queue.processing ?? "—"} · 失败 {observability?.semantic_index_queue.failed ?? "—"}</p></article>
      </div>
      <div className="admin-section">
        <h3>AI 服务状态</h3>
        <div className="admin-service-list">
          {(observability?.services ?? []).map((service) => (
            <div className="admin-service-row" key={service.capability}>
              <strong>{service.capability === "llm" ? "大模型" : service.capability === "embedding" ? "Embedding" : "OCR"}</strong>
              <span className={service.status === "available" ? "status ok" : "status warn"}>{service.status}</span>
              <span className="muted">请求 {service.metrics.requests} · 成功 {service.metrics.successes} · 失败 {service.metrics.failures}</span>
              <span className="muted">最近测试：{service.last_test_at ?? "—"}</span>
              {service.failure_category && <span className="muted">错误类别：{service.failure_category}</span>}
            </div>
          ))}
        </div>
      </div>
      <div className="admin-section">
        <h3>账户</h3>
        <div className="admin-account-list">
          {accounts.map((account) => (
            <div className="admin-account-row" key={account.id}>
              <div><strong>{account.email}</strong><span className="muted">{account.role} · {account.status}</span></div>
              <div className="organization-item-actions">
                <button className="compact" disabled={busyId === account.id} onClick={() => void updateStatus(account, account.status === "active" ? "disable" : "enable")}>{account.status === "active" ? "禁用" : "启用"}</button>
                <button className="compact" disabled={busyId === account.id} onClick={() => void resetLogin(account)}>重置登录</button>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  );
}

function ImageDraftPanel({ token, onFormalized }: { token: string; onFormalized: () => void }) {
  const [drafts, setDrafts] = useState<NoteDraft[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [fileInputKey, setFileInputKey] = useState(0);
  const [imageUrl, setImageUrl] = useState<string | null>(null);

  const selected = drafts.find((draft) => draft.id === selectedId) ?? null;

  useEffect(() => {
    let active = true;
    getNoteDrafts(token)
      .then((response) => {
        if (!active) return;
        setDrafts(response.items);
        if (response.items.length > 0) setSelectedId(response.items[0].id);
      })
      .catch((loadError) => {
        if (active) setError(errorMessage(loadError));
      });
    return () => {
      active = false;
    };
  }, [token]);

  useEffect(() => {
    if (!selected) return;
    setTitle(selected.title);
    setBody(selected.review_body);
    setMessage(null);
    setError(null);
  }, [selected]);

  useEffect(() => {
    let active = true;
    let createdUrl: string | null = null;
    if (!selected) {
      setImageUrl(null);
      return;
    }
    getNoteDraftImage(token, selected.id)
      .then((url) => {
        createdUrl = url;
        if (active) setImageUrl(url);
        else URL.revokeObjectURL(url);
      })
      .catch(() => {
        if (active) setImageUrl(null);
      });
    return () => {
      active = false;
      if (createdUrl) URL.revokeObjectURL(createdUrl);
    };
  }, [token, selected]);

  const replaceDraft = (draft: NoteDraft) => {
    setDrafts((current) => [draft, ...current.filter((item) => item.id !== draft.id)]);
    setSelectedId(draft.id);
  };

  const upload = async (event: FormEvent) => {
    event.preventDefault();
    if (!file) {
      setError("请选择一张 PNG、JPEG、WebP 或 GIF 图片");
      return;
    }
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      replaceDraft(await uploadNoteDraft(token, file));
      setFile(null);
      setFileInputKey((key) => key + 1);
      setMessage("图片已保存为私有草稿，请检查 OCR 结果");
    } catch (uploadError) {
      setError(errorMessage(uploadError));
    } finally {
      setBusy(false);
    }
  };

  const saveDraft = async () => {
    if (!selected) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      replaceDraft(await updateNoteDraft(token, selected.id, { title, body }));
      setMessage("草稿校对内容已保存");
    } catch (saveError) {
      setError(errorMessage(saveError));
    } finally {
      setBusy(false);
    }
  };

  const retryOCR = async () => {
    if (!selected) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      replaceDraft(await retryNoteDraftOCR(token, selected.id));
      setMessage("已取得新的临时 OCR 结果；已保存的校对正文不会被覆盖");
    } catch (retryError) {
      setError(errorMessage(retryError));
    } finally {
      setBusy(false);
    }
  };

  const formalize = async () => {
    if (!selected) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const note = await formalizeNoteDraft(token, selected.id, { title, body });
      replaceDraft({ ...selected, title, review_body: body, status: "formalized", formal_note_id: note.id });
      setMessage("已正式化为正式笔记");
      onFormalized();
    } catch (formalizeError) {
      setError(errorMessage(formalizeError));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel notes-panel" aria-label="图片笔记草稿">
      <div className="notes-heading">
        <div>
          <span className="label">图片笔记草稿</span>
          <h2>先 OCR，再由你确认</h2>
          <p>图片和待校对文字只属于当前账户；显式正式化后才会进入正式笔记。</p>
        </div>
        <form className="draft-upload" onSubmit={upload}>
          <input
            key={fileInputKey}
            type="file"
            accept="image/png,image/jpeg,image/webp,image/gif"
            onChange={(event) => setFile(event.target.files?.[0] ?? null)}
          />
          <button type="submit" disabled={busy}>{busy ? "处理中…" : "上传图片"}</button>
        </form>
      </div>
      <div className="notes-layout">
        <aside className="note-list" aria-label="图片笔记草稿列表">
          <span className="label">我的草稿（{drafts.filter((draft) => draft.status === "draft").length}）</span>
          {drafts.length === 0 ? (
            <p className="muted empty-note-list">还没有图片草稿。</p>
          ) : drafts.map((draft) => (
            <button
              type="button"
              className={`note-list-item${selectedId === draft.id ? " selected" : ""}`}
              key={draft.id}
              onClick={() => setSelectedId(draft.id)}
            >
              <strong>{draft.title}</strong>
              <span>{draft.status === "draft" ? "待校对" : "已正式化"}</span>
            </button>
          ))}
        </aside>
        <div className="note-editor">
          {selected ? (
            <>
              <div className="note-editor-heading">
                <div>
                  <span className="label">{selected.status === "draft" ? "校对草稿" : "已正式化"}</span>
                  <h3>{selected.image.filename}</h3>
                </div>
                <span className="muted">{selected.image.content_type} · {selected.image.size} bytes</span>
              </div>
              <div className="draft-workspace">
                <div className="draft-preview">
                  <span className="field-label">原始图片</span>
                  {imageUrl ? <img className="draft-image" src={imageUrl} alt={`原图：${selected.image.filename}`} /> : <div className="draft-image-placeholder">正在加载原图…</div>}
                  {selected.ocr?.status === "success" ? (
                    <p className="draft-ocr-status">OCR 已完成{selected.ocr.blocks ? "，包含文字块位置" : "，未提供文字块位置"}</p>
                  ) : selected.ocr?.status === "failed" ? (
                    <div className="test-result failure">
                      <strong>OCR 暂时失败</strong>
                      <p>{selected.ocr.failure?.category}：{selected.ocr.failure?.recovery_direction}</p>
                      <p>可以手工录入正文，原图和草稿仍会保留。</p>
                    </div>
                  ) : null}
                </div>
                <div className="draft-form">
                  <label>
                    标题
                    <input value={title} onChange={(event) => setTitle(event.target.value)} maxLength={200} disabled={selected.status === "formalized"} />
                  </label>
                  <label>
                    待校对正文
                    <textarea value={body} onChange={(event) => setBody(event.target.value)} maxLength={100000} rows={10} disabled={selected.status === "formalized"} />
                  </label>
                  {message && <p className="form-success">{message}</p>}
                  {error && <p className="form-error">{error}</p>}
                  {selected.status === "draft" && (
                    <div className="actions">
                      <button type="button" onClick={saveDraft} disabled={busy}>保存校对</button>
                      <button type="button" className="secondary" onClick={retryOCR} disabled={busy}>重新 OCR</button>
                      <button type="button" className="secondary" onClick={formalize} disabled={busy || !title.trim() || !body.trim()}>正式化</button>
                    </div>
                  )}
                </div>
              </div>
            </>
          ) : (
            <p className="muted">上传图片后，在这里检查 OCR 或手工录入正文。</p>
          )}
        </div>
      </div>
    </section>
  );
}

function NotesPanel({ token, refreshKey }: { token: string; refreshKey: number }) {
  const [notes, setNotes] = useState<FormalNote[]>([]);
  const [categories, setCategories] = useState<OrganizationItem[]>([]);
  const [tags, setTags] = useState<OrganizationItem[]>([]);
  const [searchInput, setSearchInput] = useState("");
  const [searchQuery, setSearchQuery] = useState("");
  const [filterCategoryId, setFilterCategoryId] = useState("");
  const [filterTagIds, setFilterTagIds] = useState<string[]>([]);
  const [editingId, setEditingId] = useState<string | null>(null);
  const [mobileEditorOpen, setMobileEditorOpen] = useState(false);
  const [title, setTitle] = useState("");
  const [body, setBody] = useState("");
  const [categoryId, setCategoryId] = useState<string>("");
  const [tagIds, setTagIds] = useState<string[]>([]);
  const [newCategoryName, setNewCategoryName] = useState("");
  const [newTagName, setNewTagName] = useState("");
  const [renaming, setRenaming] = useState<{
    type: "category" | "tag";
    id: string;
    name: string;
  } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [retrieval, setRetrieval] = useState<RetrievalMetadata | null>(null);
  const [semanticIndex, setSemanticIndex] = useState<SemanticIndex | null>(null);
  const [organizationOpen, setOrganizationOpen] = useState(false);

  useEffect(() => {
    if (!editingId) {
      setSemanticIndex(null);
      return;
    }
    let active = true;
    getSemanticIndex(token, editingId)
      .then((index) => {
        if (active) setSemanticIndex(index);
      })
      .catch((loadError) => {
        if (active) setError(errorMessage(loadError));
      });
    return () => {
      active = false;
    };
  }, [token, editingId]);

  useEffect(() => {
    let active = true;
    setError(null);
    getNotes(token, {
      q: searchQuery || undefined,
      category_id: filterCategoryId || undefined,
      tag_ids: filterTagIds,
    })
      .then((response) => {
        if (active) {
          setNotes(response.items);
          setRetrieval(response.retrieval ?? null);
        }
      })
      .catch((loadError) => {
        if (active) setError(errorMessage(loadError));
      });
    return () => {
      active = false;
    };
  }, [token, refreshKey, searchQuery, filterCategoryId, filterTagIds]);

  useEffect(() => {
    let active = true;
    Promise.all([getCategories(token), getTags(token)])
      .then(([categoryResponse, tagResponse]) => {
        if (!active) return;
        setCategories(categoryResponse.items);
        setTags(tagResponse.items);
      })
      .catch((loadError) => {
        if (active) setError(errorMessage(loadError));
      });
    return () => {
      active = false;
    };
  }, [token, refreshKey]);

  const clearEditor = () => {
    setEditingId(null);
    setMobileEditorOpen(true);
    setTitle("");
    setBody("");
    setCategoryId("");
    setTagIds([]);
    setSemanticIndex(null);
    setMessage(null);
    setError(null);
  };

  const submitSearch = (event: FormEvent) => {
    event.preventDefault();
    setSearchQuery(searchInput.trim());
  };

  const clearSearch = () => {
    setSearchInput("");
    setSearchQuery("");
    setFilterCategoryId("");
    setFilterTagIds([]);
  };

  const editNote = (note: FormalNote) => {
    setEditingId(note.id);
    setMobileEditorOpen(true);
    setTitle(note.title);
    setBody(note.body);
    setCategoryId(note.category?.id ?? "");
    setTagIds(note.tags.map((tag) => tag.id));
    setMessage(null);
    setError(null);
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    setMessage(null);
    const input: NoteInput = {
      title,
      body,
      category_id: categoryId || null,
      tag_ids: tagIds,
    };
    try {
      const saved = editingId
        ? await updateNote(token, editingId, input)
        : await createNote(token, input);
      const refreshed = await getNotes(token, {
        q: searchQuery || undefined,
        category_id: filterCategoryId || undefined,
        tag_ids: filterTagIds,
      });
      setNotes(refreshed.items);
      setRetrieval(refreshed.retrieval ?? null);
      setEditingId(saved.id);
      setTitle(saved.title);
      setBody(saved.body);
      setCategoryId(saved.category?.id ?? "");
      setTagIds(saved.tags.map((tag) => tag.id));
      setSemanticIndex(await getSemanticIndex(token, saved.id));
      setMessage(editingId ? "正式笔记已更新" : "正式笔记已保存");
    } catch (saveError) {
      setError(errorMessage(saveError));
    } finally {
      setBusy(false);
    }
  };

  const addCategory = async () => {
    if (!newCategoryName.trim() || busy) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const created = await createCategory(token, newCategoryName);
      setCategories((current) => [...current, created]);
      setCategoryId(created.id);
      setNewCategoryName("");
      setMessage("分类已创建");
    } catch (createError) {
      setError(errorMessage(createError));
    } finally {
      setBusy(false);
    }
  };

  const addTag = async () => {
    if (!newTagName.trim() || busy) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const created = await createTag(token, newTagName);
      setTags((current) => [...current, created]);
      setTagIds((current) => [...current, created.id]);
      setNewTagName("");
      setMessage("标签已创建");
    } catch (createError) {
      setError(errorMessage(createError));
    } finally {
      setBusy(false);
    }
  };

  const saveRename = async () => {
    if (!renaming || !renaming.name.trim() || busy) return;
    const target = renaming;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      const updated = target.type === "category"
        ? await updateCategory(token, target.id, target.name)
        : await updateTag(token, target.id, target.name);
      if (target.type === "category") {
        setCategories((current) => current.map((item) => item.id === updated.id ? updated : item));
        setNotes((current) => current.map((note) => (
          note.category?.id === updated.id ? { ...note, category: updated } : note
        )));
      } else {
        setTags((current) => current.map((item) => item.id === updated.id ? updated : item));
        setNotes((current) => current.map((note) => ({
          ...note,
          tags: note.tags.map((tag) => tag.id === updated.id ? updated : tag),
        })));
      }
      setRenaming(null);
      setMessage(`${target.type === "category" ? "分类" : "标签"}已重命名`);
    } catch (renameError) {
      setError(errorMessage(renameError));
    } finally {
      setBusy(false);
    }
  };

  const removeCategory = async (category: OrganizationItem) => {
    if (busy || !window.confirm(`确定删除分类“${category.name}”吗？关联笔记将变为未分类。`)) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await deleteCategory(token, category.id);
      setCategories((current) => current.filter((item) => item.id !== category.id));
      setNotes((current) => current.map((note) => (
        note.category?.id === category.id ? { ...note, category: null } : note
      )));
      if (categoryId === category.id) setCategoryId("");
      if (renaming?.id === category.id) setRenaming(null);
      setMessage("分类已删除，关联笔记已移入未分类");
    } catch (deleteError) {
      setError(errorMessage(deleteError));
    } finally {
      setBusy(false);
    }
  };

  const removeTag = async (tag: OrganizationItem) => {
    if (busy || !window.confirm(`确定删除标签“${tag.name}”吗？这只会解除笔记关联。`)) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await deleteTag(token, tag.id);
      setTags((current) => current.filter((item) => item.id !== tag.id));
      setTagIds((current) => current.filter((id) => id !== tag.id));
      setNotes((current) => current.map((note) => ({
        ...note,
        tags: note.tags.filter((item) => item.id !== tag.id),
      })));
      if (renaming?.id === tag.id) setRenaming(null);
      setMessage("标签已删除，关联已解除");
    } catch (deleteError) {
      setError(errorMessage(deleteError));
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!editingId || !window.confirm("确定删除这条正式笔记吗？删除后不可恢复。")) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await deleteNote(token, editingId);
      setNotes((current) => current.filter((note) => note.id !== editingId));
      clearEditor();
      setMessage("正式笔记已删除");
    } catch (deleteError) {
      setError(errorMessage(deleteError));
    } finally {
      setBusy(false);
    }
  };

  const retryIndex = async () => {
    if (!editingId || busy) return;
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      await retrySemanticIndex(token, editingId);
      setSemanticIndex(await getSemanticIndex(token, editingId));
      setMessage("语义索引已加入重试队列");
    } catch (retryError) {
      setError(errorMessage(retryError));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="panel notes-panel" aria-label="正式笔记">
      <div className="notes-heading">
        <div>
          <span className="label">正式笔记</span>
          <h2>直接记录已确认的知识</h2>
          <p>无需图片或 AI 服务，也可以创建、编辑和浏览自己的正式笔记。</p>
        </div>
        <button type="button" className="secondary" onClick={clearEditor} disabled={busy}>新建笔记</button>
      </div>
      <div className="organization-manager">
        <div className="organization-manager-heading">
          <div>
            <span className="label">分类与标签</span>
            <p>组织正式笔记；删除组织信息不会删除笔记或正文。</p>
          </div>
          <button type="button" className="secondary manager-toggle" onClick={() => setOrganizationOpen((open) => !open)} aria-expanded={organizationOpen}>
            {organizationOpen ? "收起管理" : "管理分类与标签"}
          </button>
        </div>
        {organizationOpen && <>
          <div className="organization-manager-grid">
          <div className="organization-manager-column">
            <span className="field-label">分类</span>
            {categories.length === 0 ? <p className="muted">暂无分类</p> : categories.map((category) => (
              <div className="organization-item" key={category.id}>
                {renaming?.type === "category" && renaming.id === category.id ? (
                  <div className="organization-rename">
                    <input
                      aria-label="分类名称"
                      value={renaming.name}
                      onChange={(event) => setRenaming({ ...renaming, name: event.target.value })}
                      autoFocus
                    />
                    <div className="organization-item-actions">
                      <button type="button" onClick={saveRename} disabled={busy}>保存</button>
                      <button type="button" className="secondary" onClick={() => setRenaming(null)} disabled={busy}>取消</button>
                    </div>
                  </div>
                ) : (
                  <>
                    <span className="organization-item-name">{category.name}</span>
                    <div className="organization-item-actions">
                      <button type="button" className="secondary compact" onClick={() => setRenaming({ type: "category", id: category.id, name: category.name })} disabled={busy}>重命名</button>
                      <button type="button" className="danger compact" onClick={() => removeCategory(category)} disabled={busy}>删除</button>
                    </div>
                  </>
                )}
              </div>
            ))}
          </div>
          <div className="organization-manager-column">
            <span className="field-label">标签</span>
            {tags.length === 0 ? <p className="muted">暂无标签</p> : tags.map((tag) => (
              <div className="organization-item" key={tag.id}>
                {renaming?.type === "tag" && renaming.id === tag.id ? (
                  <div className="organization-rename">
                    <input
                      aria-label="标签名称"
                      value={renaming.name}
                      onChange={(event) => setRenaming({ ...renaming, name: event.target.value })}
                      autoFocus
                    />
                    <div className="organization-item-actions">
                      <button type="button" onClick={saveRename} disabled={busy}>保存</button>
                      <button type="button" className="secondary" onClick={() => setRenaming(null)} disabled={busy}>取消</button>
                    </div>
                  </div>
                ) : (
                  <>
                    <span className="organization-item-name">{tag.name}</span>
                    <div className="organization-item-actions">
                      <button type="button" className="secondary compact" onClick={() => setRenaming({ type: "tag", id: tag.id, name: tag.name })} disabled={busy}>重命名</button>
                      <button type="button" className="danger compact" onClick={() => removeTag(tag)} disabled={busy}>删除</button>
                    </div>
                  </>
                )}
              </div>
            ))}
          </div>
          </div>
          <div className="organization-create">
            <input aria-label="新建分类名称" value={newCategoryName} onChange={(event) => setNewCategoryName(event.target.value)} placeholder="新建分类" />
            <button type="button" className="secondary" onClick={addCategory} disabled={busy}>添加分类</button>
            <input aria-label="新建标签名称" value={newTagName} onChange={(event) => setNewTagName(event.target.value)} placeholder="新建标签" />
            <button type="button" className="secondary" onClick={addTag} disabled={busy}>添加标签</button>
          </div>
        </>}
      </div>
      <div className={`notes-layout${mobileEditorOpen ? " mobile-editor-open" : ""}`}>
        <aside className="note-list" aria-label="正式笔记列表">
          <form className="note-search" onSubmit={submitSearch}>
            <span className="field-label">关键词检索</span>
            <input
              aria-label="关键词检索"
              value={searchInput}
              onChange={(event) => setSearchInput(event.target.value)}
              placeholder="只检索正式笔记正文"
            />
            <label>
              分类筛选
              <select value={filterCategoryId} onChange={(event) => setFilterCategoryId(event.target.value)}>
                <option value="">全部分类</option>
                {categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
              </select>
            </label>
            <span className="field-label">标签筛选（全部匹配）</span>
            <div className="tag-options search-tag-options">
              {tags.length === 0 ? <span className="muted">暂无标签</span> : tags.map((tag) => (
                <label className="tag-option" key={tag.id}>
                  <input
                    type="checkbox"
                    checked={filterTagIds.includes(tag.id)}
                    onChange={(event) => setFilterTagIds((current) => event.target.checked ? [...current, tag.id] : current.filter((id) => id !== tag.id))}
                  />
                  {tag.name}
                </label>
              ))}
            </div>
            <div className="actions note-search-actions">
              <button type="submit">检索</button>
              <button type="button" className="secondary" onClick={clearSearch}>清除筛选</button>
            </div>
          </form>
          <span className="label">{searchQuery || filterCategoryId || filterTagIds.length > 0 ? "检索结果" : "我的笔记"}（{notes.length}）</span>
          {retrieval && (
            <div className={retrieval.degraded ? "test-result failure" : "test-result success"}>
              <strong>
                检索方式：{retrieval.mode === "hybrid" ? "混合" : retrieval.mode === "semantic" ? "语义" : "关键词"}
              </strong>
              {retrieval.message && <p>{retrieval.message}</p>}
            </div>
          )}
          {notes.length === 0 ? (
            <p className="muted empty-note-list">还没有正式笔记。</p>
          ) : (
            notes.map((note) => (
              <button
                type="button"
                className={`note-list-item${editingId === note.id ? " selected" : ""}`}
                key={note.id}
                onClick={() => editNote(note)}
              >
                <strong>{note.title}</strong>
                <span>{new Date(note.updated_at).toLocaleString("zh-CN")}</span>
                <span className="note-organization" title={[note.category?.name ?? "未分类", ...note.tags.map((tag) => tag.name)].join(" · ")}>{note.category?.name ?? "未分类"}{note.tags.length > 0 ? ` · ${note.tags.map((tag) => tag.name).join("、")}` : ""}</span>
                {note.match && <span className="note-match">{note.match.explanation}</span>}
                {note.evidence?.map((evidence, index) => (
                  <span className="note-evidence" key={`${note.id}-evidence-${index}`}>
                    {evidence.snippet}
                  </span>
                ))}
              </button>
            ))
          )}
        </aside>
        <form className="note-editor" onSubmit={submit}>
          <div className="note-editor-heading">
            <div>
              <span className="label">{editingId ? "编辑正式笔记" : "新建正式笔记"}</span>
              <h3>{editingId ? "确认最新内容" : "记录一条新知识"}</h3>
            </div>
            <div className="note-editor-heading-actions">
              <button type="button" className="secondary mobile-only" onClick={() => setMobileEditorOpen(false)} disabled={busy}>返回列表</button>
              {editingId && <button type="button" className="secondary danger" onClick={remove} disabled={busy}>删除</button>}
            </div>
          </div>
          {editingId && semanticIndex && (
            <div className={semanticIndex.status === "ready" ? "test-result success" : "test-result failure"}>
              <strong>语义索引：{semanticIndex.status === "ready" ? "已就绪" : semanticIndex.status === "pending" ? "生成中" : semanticIndex.status === "invalid" ? "需要重建" : semanticIndex.status === "unavailable" ? "不可用" : "生成失败"}</strong>
              {semanticIndex.failure && <p>{semanticIndex.failure.category}：{semanticIndex.failure.recovery_direction}</p>}
              {semanticIndex.status !== "ready" && semanticIndex.status !== "pending" && (
                <button type="button" className="secondary" onClick={retryIndex} disabled={busy}>重试语义索引</button>
              )}
            </div>
          )}
          <label>
            标题
            <input
              value={title}
              onChange={(event) => setTitle(event.target.value)}
              maxLength={200}
              placeholder="例如：项目复盘要点"
              required
            />
          </label>
          <label>
            正文
            <textarea
              value={body}
              onChange={(event) => setBody(event.target.value)}
              maxLength={100000}
              rows={10}
              placeholder="输入经过确认的正文内容"
              required
            />
          </label>
          <div className="field-grid organization-fields">
            <label>
              分类
              <select value={categoryId} onChange={(event) => setCategoryId(event.target.value)}>
                <option value="">未分类</option>
                {categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
              </select>
            </label>
            <div>
              <span className="field-label">标签</span>
              <div className="tag-options">
                {tags.length === 0 ? <span className="muted">暂无标签</span> : tags.map((tag) => (
                  <label className="tag-option" key={tag.id}>
                    <input
                      type="checkbox"
                      checked={tagIds.includes(tag.id)}
                      onChange={(event) => setTagIds((current) => event.target.checked ? [...current, tag.id] : current.filter((id) => id !== tag.id))}
                    />
                    {tag.name}
                  </label>
                ))}
              </div>
            </div>
          </div>
          {message && <p className="form-success">{message}</p>}
          {error && <p className="form-error">{error}</p>}
          <div className="actions">
            <button type="submit" disabled={busy}>{busy ? "保存中…" : "保存正式笔记"}</button>
            {editingId && <button type="button" className="secondary" onClick={clearEditor} disabled={busy}>取消编辑</button>}
          </div>
        </form>
      </div>
    </section>
  );
}

function NoteSearchSessionPanel({ token, refreshKey }: { token: string; refreshKey: number }) {
  const [sessions, setSessions] = useState<NoteSearchSession[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selected, setSelected] = useState<NoteSearchSession | null>(null);
  const [categories, setCategories] = useState<OrganizationItem[]>([]);
  const [tags, setTags] = useState<OrganizationItem[]>([]);
  const [title, setTitle] = useState("新的笔记检索会话");
  const [categoryId, setCategoryId] = useState("");
  const [tagIds, setTagIds] = useState<string[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadSessions = () => {
    Promise.all([getNoteSearchSessions(token), getCategories(token), getTags(token)])
      .then(([sessionResponse, categoryResponse, tagResponse]) => {
        setSessions(sessionResponse.items);
        setCategories(categoryResponse.items);
        setTags(tagResponse.items);
        if (selectedId) {
          return getNoteSearchSession(token, selectedId).then(setSelected);
        }
        if (sessionResponse.items[0]) {
          setSelectedId(sessionResponse.items[0].id);
          return getNoteSearchSession(token, sessionResponse.items[0].id).then(setSelected);
        }
        setSelected(null);
        return undefined;
      })
      .catch((loadError) => setError(errorMessage(loadError)));
  };

  useEffect(() => {
    loadSessions();
  }, [token, refreshKey]);

  const createSession = async () => {
    setBusy(true);
    setError(null);
    try {
      const created = await createNoteSearchSession(token, {
        title: title.trim() || undefined,
        category_id: categoryId || null,
        tag_ids: tagIds,
      });
      setSessions((current) => [created, ...current]);
      setSelectedId(created.id);
      setSelected(created);
      setTitle("新的笔记检索会话");
      setQuestion("");
    } catch (createError) {
      setError(errorMessage(createError));
    } finally {
      setBusy(false);
    }
  };

  const selectSession = async (sessionId: string) => {
    setSelectedId(sessionId);
    setError(null);
    try {
      setSelected(await getNoteSearchSession(token, sessionId));
    } catch (loadError) {
      setError(errorMessage(loadError));
    }
  };

  const ask = async (event: FormEvent) => {
    event.preventDefault();
    if (!selectedId || !question.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      const response = await askNoteSearchSession(token, selectedId, question.trim());
      setSelected({ ...response.session, messages: response.messages });
      setSessions((current) => current.map((session) => (
        session.id === response.session.id ? response.session : session
      )));
      setQuestion("");
    } catch (askError) {
      setError(errorMessage(askError));
    } finally {
      setBusy(false);
    }
  };

  const messages: NoteSearchMessage[] = selected?.messages ?? [];
  return (
    <section className="panel notes-panel" aria-label="笔记检索会话">
      <div className="notes-heading">
        <div>
          <span className="label">笔记检索会话</span>
          <h2>只根据你的正式笔记回答</h2>
          <p>会话消息不会写入知识库；没有充分依据时，助手会明确拒答。</p>
        </div>
      </div>
      <div className="session-create">
        <input aria-label="会话标题" value={title} onChange={(event) => setTitle(event.target.value)} maxLength={200} />
        <select aria-label="会话分类筛选" value={categoryId} onChange={(event) => setCategoryId(event.target.value)}>
          <option value="">全部分类</option>
          {categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
        </select>
        <div className="tag-options">
          {tags.map((tag) => (
            <label className="tag-option" key={tag.id}>
              <input
                type="checkbox"
                checked={tagIds.includes(tag.id)}
                onChange={(event) => setTagIds((current) => event.target.checked ? [...current, tag.id] : current.filter((id) => id !== tag.id))}
              />
              {tag.name}
            </label>
          ))}
        </div>
        <button type="button" className="secondary" onClick={createSession} disabled={busy}>新建会话</button>
      </div>
      <div className="session-layout">
        <aside className="note-list" aria-label="笔记检索会话列表">
          <span className="label">我的会话（{sessions.length}）</span>
          {sessions.length === 0 ? <p className="muted">还没有检索会话。</p> : sessions.map((session) => (
            <button
              type="button"
              className={`note-list-item${selectedId === session.id ? " selected" : ""}`}
              key={session.id}
              onClick={() => selectSession(session.id)}
            >
              <strong>{session.title}</strong>
              <span>{session.tag_ids.length > 0 ? `标签筛选 ${session.tag_ids.length} 项` : "当前笔记范围"}</span>
            </button>
          ))}
        </aside>
        <div className="session-chat">
          {selected ? (
            <>
              <div className="session-chat-heading">
                <div>
                  <span className="label">当前会话</span>
                  <h3>{selected.title}</h3>
                </div>
                <span className="muted">正式笔记范围</span>
              </div>
              <div className="session-messages" aria-live="polite">
                {messages.length === 0 ? <p className="muted">提出一个关于当前笔记的问题。</p> : messages.map((message) => (
                  <article className={`session-message ${message.role}`} key={message.id}>
                    <strong>{message.role === "user" ? "你" : "助手"}</strong>
                    {message.content && <p>{message.content}</p>}
                    {message.error && (
                      <div className="test-result failure">
                        <strong>{message.error.service}暂时不可用</strong>
                        <p>{message.error.category}：{message.error.recovery_direction}</p>
                      </div>
                    )}
                    {message.citations.map((citation, index) => (
                      <div className="session-citation" key={`${message.id}-${index}`}>
                        <strong>{citation.title}</strong>
                        <span>{citation.snippet}</span>
                      </div>
                    ))}
                  </article>
                ))}
              </div>
              <form className="session-question" onSubmit={ask}>
                <textarea aria-label="问题" value={question} onChange={(event) => setQuestion(event.target.value)} placeholder="继续追问正式笔记中的内容" rows={3} maxLength={4000} />
                <button type="submit" disabled={busy || !question.trim()}>{busy ? "检索中…" : "提问"}</button>
              </form>
            </>
          ) : <p className="muted">新建会话后开始笔记问答。</p>}
          {error && <p className="form-error">{error}</p>}
        </div>
      </div>
    </section>
  );
}

function App() {
  const [state, setState] = useState<LoadState>({ runtime: null, ready: null, error: null });
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [configs, setConfigs] = useState<Record<Capability, AIConfiguration | null>>({ ocr: null, embedding: null, llm: null });
  const [capabilityStatuses, setCapabilityStatuses] = useState<Record<Capability, AICapabilityStatus>>({
    ocr: { capability: "ocr", status: "not_configured", failure_category: "not_configured", recovery_direction: null },
    embedding: { capability: "embedding", status: "not_configured", failure_category: "not_configured", recovery_direction: null },
    llm: { capability: "llm", status: "not_configured", failure_category: "not_configured", recovery_direction: null },
  });
  const [adapters, setAdapters] = useState<AIServiceAdapter[]>([]);
  const [wizardOpen, setWizardOpen] = useState(false);
  const [wizardIndex, setWizardIndex] = useState(0);
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);
  const [notesRefreshKey, setNotesRefreshKey] = useState(0);
  const [activeSection, setActiveSection] = useState<WorkspaceSection>(() => sectionFromHash());
  const [mobileNavOpen, setMobileNavOpen] = useState(false);

  useEffect(() => {
    const syncSection = () => setActiveSection(sectionFromHash());
    window.addEventListener("hashchange", syncSection);
    if (!window.location.hash) window.location.hash = "#notes";
    return () => window.removeEventListener("hashchange", syncSection);
  }, []);

  const navigate = (section: WorkspaceSection) => {
    setActiveSection(section);
    setMobileNavOpen(false);
    window.location.hash = `#${section}`;
  };

  useEffect(() => {
    Promise.allSettled([getRuntime(), getReady()]).then(([runtimeResult, readyResult]) => {
      const runtime = runtimeResult.status === "fulfilled" ? runtimeResult.value : null;
      const ready = readyResult.status === "fulfilled"
        ? readyResult.value
        : readyResult.reason instanceof ApiError && readyResult.reason.body
          ? (readyResult.reason.body as ReadyResponse)
          : null;
      const error = runtimeResult.status === "rejected" ? errorMessage(runtimeResult.reason) : null;
      setState({ runtime, ready, error });
    });
  }, []);

  const authenticate = async (event: FormEvent) => {
    event.preventDefault();
    setAuthError(null);
    try {
      const response: AuthResponse = authMode === "login"
        ? await login(email, password)
        : await register(email, password);
      setUser(response.user);
      setToken(response.access_token);
      setActiveSection(response.user.role === "admin" ? "admin" : "notes");
      setMobileNavOpen(false);
      window.location.hash = response.user.role === "admin" ? "#admin" : "#notes";
      if (response.user.role === "admin") {
        setConfigs({ ocr: null, embedding: null, llm: null });
        setCapabilityStatuses({
          ocr: emptyCapabilityStatus("ocr"),
          embedding: emptyCapabilityStatus("embedding"),
          llm: emptyCapabilityStatus("llm"),
        });
        setAdapters([]);
        setWizardOpen(false);
        return;
      }
      const [saved, capabilityCatalog, adapterCatalog] = await Promise.all([
        getAIConfigurations(response.access_token),
        getAICapabilities(response.access_token),
        getAIServiceAdapters(response.access_token),
      ]);
      setConfigs({
        ocr: saved.items.find((item) => item.capability === "ocr") ?? null,
        embedding: saved.items.find((item) => item.capability === "embedding") ?? null,
        llm: saved.items.find((item) => item.capability === "llm") ?? null,
      });
      setCapabilityStatuses({
        ocr: capabilityCatalog.items.find((item) => item.capability === "ocr") ?? emptyCapabilityStatus("ocr"),
        embedding: capabilityCatalog.items.find((item) => item.capability === "embedding") ?? emptyCapabilityStatus("embedding"),
        llm: capabilityCatalog.items.find((item) => item.capability === "llm") ?? emptyCapabilityStatus("llm"),
      });
      setAdapters(adapterCatalog.items);
      const wizardKey = `zhijian-ai-wizard-skipped:${response.user.id}`;
      setWizardOpen(saved.items.length === 0 && localStorage.getItem(wizardKey) !== "1");
      setWizardIndex(0);
    } catch (error) {
      setAuthError(errorMessage(error));
    }
  };

  const logout = () => {
    setUser(null);
    setToken(null);
    setConfigs({ ocr: null, embedding: null, llm: null });
    setCapabilityStatuses({
      ocr: emptyCapabilityStatus("ocr"),
      embedding: emptyCapabilityStatus("embedding"),
      llm: emptyCapabilityStatus("llm"),
    });
    setAdapters([]);
    setWizardOpen(false);
    setActiveSection("notes");
    setMobileNavOpen(false);
    window.location.hash = "#notes";
    setPassword("");
  };

  const runtime = state.runtime;
  const ready = state.ready;
  const isOffline = runtime?.ai_runtime === "offline_test";
  const dependencyErrors = ready?.status === "not_ready"
    ? Object.entries(ready.checks)
        .filter(([, check]) => check.status === "error")
        .map(([name, check]) => `${name}：${check.message ?? "不可用"}`)
        .join("；")
    : null;
  const currentWizardCapability = capabilities[wizardIndex] ?? capabilities[0];
  const updateConfiguration = (capability: Capability, config: AIConfiguration | null) => {
    setConfigs((current) => ({ ...current, [capability]: config }));
    setCapabilityStatuses((current) => ({
      ...current,
      [capability]: config
        ? {
            capability,
            status: config.status,
            failure_category: config.failure_category,
            recovery_direction: config.recovery_direction,
          }
        : emptyCapabilityStatus(capability),
    }));
  };
  const skipWizard = () => {
    if (user) localStorage.setItem(`zhijian-ai-wizard-skipped:${user.id}`, "1");
    setWizardOpen(false);
  };
  const advanceWizard = () => {
    if (wizardIndex < capabilities.length - 1) setWizardIndex((index) => index + 1);
    else setWizardOpen(false);
  };

  if (!user || !token) {
    return (
      <main className="auth-shell">
        <div className="auth-brand">
          <div className="brand-mark">知</div>
          <div>
            <p className="eyebrow">WAYFINDER · T06</p>
            <strong>知笺</strong>
          </div>
        </div>
        <div className="auth-layout">
          <section className="auth-intro">
            <span className="label">本地知识工作台</span>
            <h1>把零散想法，<em>变成可检索的知识。</em></h1>
            <p>记录正式笔记，校对图片草稿，并在自己的知识范围内进行检索和问答。</p>
            <div className="auth-promise"><span>✓</span><div><strong>你的内容留在当前账户</strong><small>API Key 只以遮蔽形式显示，浏览器不会保存明文密钥。</small></div></div>
          </section>
          <section className="panel auth-panel">
            <div>
              <span className="label">{authMode === "login" ? "欢迎回来" : "创建账户"}</span>
              <h2>{authMode === "login" ? "登录知笺" : "注册知笺账户"}</h2>
              <p>{authMode === "login" ? "继续整理你的个人知识库。" : "开始建立属于你的私人知识库。"}</p>
            </div>
            <form onSubmit={authenticate}>
              <label>邮箱<input type="email" value={email} onChange={(event) => setEmail(event.target.value)} required /></label>
              <label>密码<input type="password" value={password} onChange={(event) => setPassword(event.target.value)} minLength={8} required /></label>
              {authError && <p className="form-error">{authError}</p>}
              <div className="actions">
                <button type="submit">{authMode === "login" ? "登录" : "注册"}</button>
                <button type="button" className="secondary" onClick={() => setAuthMode(authMode === "login" ? "register" : "login")}>
                  {authMode === "login" ? "创建账户" : "已有账户，登录"}
                </button>
              </div>
            </form>
          </section>
        </div>
        <section className="public-status" aria-label="运行状态">
          <div><span className={`status-dot ${ready?.status === "ready" ? "is-ok" : "is-warn"}`} /><span>API {ready?.status === "ready" ? "已就绪" : "等待依赖"}</span></div>
          <div><span className="status-dot is-ok" /><span>{runtime?.database_backend === "postgresql" ? "PostgreSQL 16" : "数据存储检查中"}</span></div>
          <div><span className={`status-dot ${isOffline ? "is-warn" : "is-ok"}`} /><span>AI {runtime?.ai_runtime ?? "运行模式检查中"}</span></div>
        </section>
        {state.error && <p className="banner error">后端暂不可用：{state.error}</p>}
      </main>
    );
  }

  const visibleNavigation = navigationItems.filter((item) => user.role === "admin" ? item.id === "admin" : item.id !== "admin");
  const activeContent = sectionContent[activeSection];

  return (
    <main className="app-shell">
      <aside className={`sidebar${mobileNavOpen ? " open" : ""}`}>
        <div className="sidebar-brand">
          <div className="brand-mark">知</div>
          <div><strong>知笺</strong><span>WAYFINDER · T06</span></div>
        </div>
        <div className="sidebar-label">工作区</div>
        <nav className="main-nav" aria-label="主导航">
          {visibleNavigation.map((item) => (
            <button type="button" key={item.id} className={`nav-item${activeSection === item.id ? " active" : ""}`} onClick={() => navigate(item.id)}>
              <span className="nav-icon" aria-hidden="true">{item.icon}</span>
              <span><strong>{item.label}</strong><small>{item.description}</small></span>
            </button>
          ))}
        </nav>
        <div className="sidebar-footer">
          <div className="sidebar-runtime"><span className={`status-dot ${ready?.status === "ready" ? "is-ok" : "is-warn"}`} /><span>API {ready?.status === "ready" ? "已就绪" : "等待依赖"}</span></div>
          <div className="sidebar-user"><span className="avatar">{user.email.slice(0, 1).toUpperCase()}</span><div><strong>{user.email}</strong><small>{user.role === "admin" ? "管理员" : "个人账户"}</small></div></div>
        </div>
      </aside>
      {mobileNavOpen && <button type="button" className="nav-scrim" aria-label="关闭导航" onClick={() => setMobileNavOpen(false)} />}
      <div className="workspace">
        <header className="topbar">
          <button type="button" className="menu-button" aria-label="打开导航" onClick={() => setMobileNavOpen(true)}><span /><span /><span /></button>
          <div className="breadcrumbs"><span>知笺</span><b>/</b><strong>{activeContent.title}</strong></div>
          <div className="topbar-actions">
            <span className="account-email">{user.email}</span>
            <button type="button" className="topbar-button" onClick={logout}>退出登录</button>
          </div>
        </header>
        {state.error && <p className="banner error">后端暂不可用：{state.error}</p>}
        <section className="section-intro">
          <div><span className="label">{activeContent.eyebrow}</span><h1>{activeContent.title}</h1><p>{activeContent.description}</p></div>
          {activeSection === "notes" && <button type="button" onClick={() => navigate("notes")}>＋ 新建笔记</button>}
          {activeSection === "drafts" && <span className="section-kicker">图片 → 校对 → 正式笔记</span>}
          {activeSection === "sessions" && <span className="section-kicker">RAG · 仅限个人知识库</span>}
        </section>
        <div className="workspace-content">
          {user.role === "admin" ? <AdminPanel token={token} /> : <>
          {activeSection === "notes" && (
            <>
              {wizardOpen && <section className="setup-callout"><div><span className="setup-icon">✦</span><div><strong>AI 服务还未配置</strong><p>基础笔记和关键词检索可以直接使用；需要 OCR、语义检索或问答时，再完成配置。</p></div></div><button type="button" className="secondary" onClick={() => navigate("settings")}>去配置</button></section>}
              <NotesPanel token={token} refreshKey={notesRefreshKey} />
            </>
          )}
          {activeSection === "drafts" && <ImageDraftPanel token={token} onFormalized={() => setNotesRefreshKey((key) => key + 1)} />}
          {activeSection === "sessions" && <NoteSearchSessionPanel token={token} refreshKey={notesRefreshKey} />}
          {activeSection === "settings" && (
            <>
              <section className="status-overview" aria-label="运行状态">
                <article><span className="label">API 状态</span><strong className={ready?.status === "ready" ? "ok" : "warn"}>{ready?.status === "ready" ? "已就绪" : ready?.status === "not_ready" ? "依赖不可用" : "等待依赖"}</strong><p>服务：{runtime?.service ?? "—"}</p></article>
                <article><span className="label">数据存储</span><strong>{runtime?.database_backend === "postgresql" ? "PostgreSQL 16" : "—"}</strong><p>应用目录：{runtime?.storage_root_configured ? "已配置" : "—"}</p></article>
                <article><span className="label">AI 运行模式</span><strong className={isOffline ? "warn" : "ok"}>{runtime?.ai_runtime ?? "—"}</strong><p>{isOffline ? "确定性测试模式" : "真实服务适配器"}</p></article>
              </section>
              {dependencyErrors && <p className="banner error">依赖检查：{dependencyErrors}</p>}
              {wizardOpen ? (
                <section className="panel wizard" aria-label="AI 服务配置向导">
                  <div className="wizard-heading"><div><span className="label">首次配置</span><h2>配置 {currentWizardCapability.label}</h2><p>完成后可以随时在下方修改服务配置。</p></div><span className="step-badge">步骤 {wizardIndex + 1} / {capabilities.length}</span></div>
                  <ConfigCard capability={currentWizardCapability.id} label={currentWizardCapability.label} hint={currentWizardCapability.hint} token={token} config={configs[currentWizardCapability.id]} adapters={adapters} capabilityStatus={capabilityStatuses[currentWizardCapability.id]} onChanged={(config) => updateConfiguration(currentWizardCapability.id, config)} onSaved={advanceWizard} />
                  <div className="wizard-actions"><button type="button" className="secondary" onClick={skipWizard}>跳过向导</button><button type="button" className="secondary" onClick={advanceWizard}>稍后配置此项</button></div>
                </section>
              ) : (
                <section className="config-grid" aria-label="AI 服务配置">{capabilities.map(({ id, label, hint }) => <ConfigCard key={id} capability={id} label={label} hint={hint} token={token} config={configs[id]} adapters={adapters} capabilityStatus={capabilityStatuses[id]} onChanged={(config) => updateConfiguration(id, config)} />)}</section>
              )}
            </>
          )}
          </>}
        </div>
      </div>
    </main>
  );
}

export default App;
