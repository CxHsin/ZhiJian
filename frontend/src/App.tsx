import { createPortal } from "react-dom";
import { FormEvent, useEffect, useRef, useState } from "react";
import { AppearanceSettings, BrandMark, useAppearance } from "./AppearanceSettings";

import {
  ApiError,
  getCurrentUser,
  revokeLogin,
  renameNoteSearchSession,
  deleteNoteSearchSession,
  createNote,
  createNoteSearchSession,
  createCategory,
  createTag,
  deleteNote,
  deleteCategory,
  deleteTag,
  deleteAIConfiguration,
  getNotes,
  getNoteDrafts,
  getNoteDraftImage,
  type NoteDraft,
  getCategories,
  getTags,
  getNoteSearchSession,
  getNoteSearchSessions,
  getAICapabilities,
  getAIServiceAdapters,
  getAIConfigurations,
  getAdminAccounts,
  getAdminAccountDetail,
  getAdminAccountContent,
  type AdminAccountDetail,
  type AdminContent,
  getAdminObservability,
  getReady,
  getRuntime,
  getSemanticIndex,
  login,
  register,
  retrySemanticIndex,
  resetAdminLogin,
  setAdminAccountStatus,
  streamNoteSearchSession,
  saveAIConfiguration,
  testAIConfiguration,
  uploadNoteDraft,
  importDocument,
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

type WorkspaceSection = "notes" | "sessions" | "admin";
type SettingsSection = "appearance" | "models";

const navigationItems: Array<{
  id: WorkspaceSection;
  label: string;
  description: string;
  icon: string;
}> = [
  { id: "notes", label: "笔记", description: "", icon: "notes" },
  { id: "sessions", label: "新聊天", description: "", icon: "sessions" },
  { id: "admin", label: "管理控制台", description: "", icon: "admin" },
];

const sectionContent: Record<WorkspaceSection, { eyebrow: string; title: string; description: string }> = {
  notes: { eyebrow: "知识库", title: "笔记", description: "文字记录与图片整理，都在这里。" },
  sessions: { eyebrow: "基于证据", title: "对话", description: "直接聊天，或结合你的笔记回答。" },
  admin: { eyebrow: "系统管理", title: "管理控制台", description: "查看聚合运行指标和管理账户状态。" },
};

function sectionFromHash(): WorkspaceSection {
  const section = window.location.hash.replace(/^#/, "") as WorkspaceSection;
  return navigationItems.some((item) => item.id === section) ? section : "notes";
}

function NavigationIcon({ name }: { name: string }) {
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    {name === "notes" ? <><path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z" /><path d="M14 3v6h6M8 13h8M8 17h5" /></>
      : name === "sessions" ? <path d="M21 11.5a8.4 8.4 0 0 1-.9 3.8 8.5 8.5 0 0 1-7.6 4.7 8.4 8.4 0 0 1-3.8-.9L3 21l1.9-5.7a8.4 8.4 0 0 1-.9-3.8 8.5 8.5 0 0 1 4.7-7.6 8.4 8.4 0 0 1 3.8-.9h.5a8.5 8.5 0 0 1 8 8z" />
      : name === "settings" ? <><path d="m9 3-1 3-3 1-2 5 2 5 3 1 1 3h6l1-3 3-1 2-5-2-5-3-1-1-3z" /><circle cx="12" cy="12" r="3" /></>
      : name === "appearance" ? <><rect x="3" y="4" width="18" height="13" rx="2" /><path d="M8 21h8m-4-4v4" /></>
      : name === "models" ? <><rect x="5" y="5" width="14" height="14" rx="3" /><rect x="9" y="9" width="6" height="6" rx="1" /><path d="M9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3" /></>
      : <><path d="M4 19V5M4 19h16M8 15v-4M13 15V7M18 15v-6" /></>}
  </svg>;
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
  { id: "llm", label: "大模型", hint: "聊天与笔记问答" },
];

const modelCapabilities = [...capabilities].reverse();
const cloudflareAccount = "YOUR_ACCOUNT_ID";
const cloudflareBase = `https://api.cloudflare.com/client/v4/accounts/${cloudflareAccount}/ai`;
const moondreamModel = "@cf/moondream/moondream3.1-9B-A2B";

type ServicePreset = Pick<ConfigForm, "service_type" | "endpoint" | "model" | "dimension"> & { label: string };
const servicePresets: Record<Capability, ServicePreset[]> = {
  llm: [
    { label: "OpenAI · GPT-4o mini", service_type: "openai_compatible", endpoint: "https://api.openai.com/v1", model: "gpt-4o-mini", dimension: "" },
    { label: "Cloudflare · GLM-4.7-Flash", service_type: "openai_compatible", endpoint: `${cloudflareBase}/v1`, model: "@cf/zai-org/glm-4.7-flash", dimension: "" },
  ],
  embedding: [
    { label: "OpenAI · Text Embedding 3 Small", service_type: "openai_compatible", endpoint: "https://api.openai.com/v1", model: "text-embedding-3-small", dimension: "1536" },
    { label: "Cloudflare · BGE-M3", service_type: "openai_compatible", endpoint: `${cloudflareBase}/v1`, model: "@cf/baai/bge-m3", dimension: "1024" },
  ],
  ocr: [
    { label: "Cloudflare · Moondream OCR", service_type: "cloudflare_ocr", endpoint: `${cloudflareBase}/run`, model: moondreamModel, dimension: "" },
    { label: "通用 JSON OCR", service_type: "json", endpoint: "", model: "", dimension: "" },
  ],
};

function endpointOrigin(endpoint: string) {
  try { return new URL(endpoint.trim()).origin; }
  catch { return null; }
}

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
  const [action, setAction] = useState<"test" | "save" | "delete" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [presetLabel, setPresetLabel] = useState("");
  const [testResult, setTestResult] = useState<AIConnectionTestResult | null>(null);
  const formRef = useRef<HTMLFormElement>(null);
  const busy = action !== null;
  const isMoondream = form.service_type === "cloudflare_ocr";
  const adapter = adapters.find(item => item.service_type === form.service_type);
  const originChanged = config !== null && endpointOrigin(form.endpoint) !== endpointOrigin(config.endpoint);
  const needsAccountId = form.endpoint.includes(`/accounts/${cloudflareAccount}/`);
  const requiresKey = !config?.has_api_key || originChanged;

  const displayedStatus = config?.status ?? capabilityStatus.status;
  const displayedFailure = config?.failure_category ?? capabilityStatus.failure_category;
  const displayedRecovery = config?.recovery_direction ?? capabilityStatus.recovery_direction;

  useEffect(() => setForm(formFromConfig(config, capability)), [config, capability]);

  const update = (field: keyof ConfigForm, value: string) => {
    setForm((current) => ({
      ...current,
      [field]: value,
      ...(field === "endpoint" && endpointOrigin(value) !== endpointOrigin(current.endpoint) ? { api_key: "" } : {}),
      ...(field === "service_type" && value !== current.service_type && capability === "ocr"
        ? { model: value === "cloudflare_ocr" ? moondreamModel : "" } : {}),
    }));
    setTestResult(null);
    setError(null);
    setNotice(null);
    if (field === "service_type" || field === "endpoint" || field === "model" || field === "dimension") setPresetLabel("");
  };

  const applyPreset = ({ label, service_type, endpoint, model, dimension }: ServicePreset) => {
    setForm(current => ({ ...current, service_type, endpoint, model, dimension, api_key: "" }));
    setPresetLabel(label);
    setTestResult(null);
    setError(null);
    setNotice(null);
  };

  const inputFromForm = (): AIConfigurationInput => ({
    service_type: form.service_type,
    endpoint: form.endpoint.trim(),
    api_key: form.api_key.trim() || null,
    model: isMoondream ? moondreamModel : form.model.trim() || null,
    dimension: form.dimension.trim() ? Number(form.dimension) : null,
    timeout_seconds: Number(form.timeout_seconds),
    max_retries: Number(form.max_retries),
  });

  const validate = () => {
    if (needsAccountId) setError("请将地址中的 YOUR_ACCOUNT_ID 替换为你的 Cloudflare 账户 ID。");
    else if (requiresKey && !form.api_key.trim()) setError("请输入此服务的 API Key。");
    else if (capability !== "ocr" && !form.model.trim()) setError("请输入模型 ID。");
    else return formRef.current?.reportValidity() ?? false;
    return false;
  };

  const testConnection = async () => {
    if (!validate()) return;
    setAction("test");
    setError(null);
    setNotice(null);
    try {
      setTestResult(await testAIConfiguration(token, capability, inputFromForm()));
    } catch (testError) {
      setError(errorMessage(testError));
    } finally {
      setAction(null);
    }
  };

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (!validate()) return;
    setAction("save");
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
      setNotice("配置已保存");
      setTestResult(null);
    } catch (submissionError) {
      setError(errorMessage(submissionError));
    } finally {
      setAction(null);
    }
  };

  const remove = async () => {
    if (!window.confirm(`确定删除 ${label} 配置吗？加密密钥删除后不可恢复。`)) return;
    setAction("delete");
    setError(null);
    try {
      await deleteAIConfiguration(token, capability);
      onChanged(null);
      setPresetLabel("");
      setTestResult(null);
      setNotice("配置已删除");
    } catch (deletionError) {
      setError(errorMessage(deletionError));
    } finally {
      setAction(null);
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
      <form ref={formRef} onSubmit={submit}>
        <fieldset disabled={busy} className="model-fields">
          <label>
            服务预设
            <select value={presetLabel} onChange={event => {
              const preset = servicePresets[capability].find(item => item.label === event.target.value);
              if (preset) applyPreset(preset);
            }}>
              <option value="" disabled>选择预设（可选）</option>
              {servicePresets[capability].map(preset => <option key={preset.label} value={preset.label}>{preset.label}</option>)}
            </select>
          </label>
          <label>
            适配器
            <select value={form.service_type} onChange={(event) => update("service_type", event.target.value)} required>
              {Array.from(new Set([
                ...adapters.filter((adapter) => adapter.capabilities.includes(capability)).map((adapter) => adapter.service_type),
                form.service_type,
              ])).map((serviceType) => (
                <option key={serviceType} value={serviceType}>{adapters.find(adapter => adapter.service_type === serviceType)?.label ?? serviceType}</option>
              ))}
            </select>
          </label>
          <label>
            服务地址 <span className="muted">{needsAccountId ? "请替换地址中的 YOUR_ACCOUNT_ID" : "可填写兼容服务的自定义地址"}</span>
            <input type="url" value={form.endpoint} placeholder={adapter?.endpoint_hint} onChange={(event) => update("endpoint", event.target.value)} required />
          </label>
          <label>
            API Key <span className="muted">{originChanged ? "服务地址已更改，请重新填写" : config?.api_key_masked}</span>
            <input
              type="password"
              value={form.api_key}
              onChange={(event) => update("api_key", event.target.value)}
              placeholder={requiresKey ? "输入 API Key" : "留空以保留现有密钥"}
              autoComplete="new-password"
              required={requiresKey}
            />
          </label>
          <div className={capability === "embedding" ? "field-grid" : undefined}>
            <label>
              模型 ID
              <input value={isMoondream ? moondreamModel : form.model} onChange={(event) => update("model", event.target.value)} placeholder={capability === "ocr" ? "可选" : "输入服务提供的模型 ID"} readOnly={isMoondream} required={capability !== "ocr"} />
            </label>
            {capability === "embedding" && (
              <label>
                向量维度
                <input type="number" min="1" value={form.dimension} onChange={(event) => update("dimension", event.target.value)} required />
              </label>
            )}
          </div>
          <details className="model-advanced" onInvalid={event => { event.currentTarget.open = true; }}>
            <summary>高级设置</summary>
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
          </details>
        </fieldset>
        {testResult && (
          <div role="status" className={testResult.status === "available" ? "test-result success" : "test-result failure"}>
            <strong>{testResult.status === "available" ? "连接测试成功" : "连接测试失败"}</strong>
            {testResult.failure && <p>{testResult.failure.category}：{testResult.failure.recovery_direction}</p>}
            {testResult.test_kind === "deterministic" && <p className="muted">当前为离线测试模式，结果仅用于验证流程。</p>}
          </div>
        )}
        {displayedStatus === "unavailable" && displayedRecovery && !testResult && (
          <p className="form-error">{displayedFailure}：{displayedRecovery}</p>
        )}
        {error && <p className="form-error" role="alert">{error}</p>}
        {notice && <p className="form-success" role="status">{notice}</p>}
        <div className="actions">
          <button type="button" className="secondary" disabled={busy} onClick={testConnection}>{action === "test" ? "测试中…" : "测试连接"}</button>
          <button type="submit" disabled={busy}>{action === "save" ? "保存中…" : testResult?.status === "unavailable" ? "保存为不可用" : "保存配置"}</button>
          {config && <button type="button" className="secondary danger" disabled={busy} onClick={remove}>{action === "delete" ? "删除中…" : "删除配置"}</button>}
        </div>
      </form>
    </article>
  );
}

function SettingsDialog({ section, onSectionChange, onClose, children, modelContent }: {
  section: SettingsSection;
  onSectionChange: (section: SettingsSection) => void;
  onClose: () => void;
  children: React.ReactNode;
  modelContent: React.ReactNode;
}) {
  const dialog = useRef<HTMLDialogElement>(null);
  const closeButton = useRef<HTMLButtonElement>(null);
  const scrollArea = useRef<HTMLDivElement>(null);
  const close = () => {
    dialog.current?.close();
    onClose();
  };

  useEffect(() => {
    const element = dialog.current;
    element?.showModal();
    closeButton.current?.focus();
    return () => element?.close();
  }, []);

  useEffect(() => { if (scrollArea.current) scrollArea.current.scrollTop = 0; }, [section]);

  return (
    <dialog ref={dialog} className="settings-dialog" aria-labelledby="settings-title" onCancel={event => {
      event.preventDefault();
      close();
    }}>
      <div className="settings-layout">
        <header className="settings-sidebar">
          <h1 id="settings-title">设置</h1>
          <nav aria-label="设置分类">
            {([{ id: "appearance", label: "外观" }, { id: "models", label: "模型" }] as const).map(({ id, label }) => (
              <button key={id} type="button" aria-pressed={section === id} onClick={() => onSectionChange(id)}>
                <NavigationIcon name={id} />{label}
              </button>
            ))}
          </nav>
        </header>
        <div className="settings-content">
          <div className="settings-content-heading"><h2>{section === "appearance" ? "外观" : "模型"}</h2></div>
          <div ref={scrollArea} className="settings-scroll">
            <div hidden={section !== "appearance"}>{children}</div>
            <div hidden={section !== "models"}>{modelContent}</div>
          </div>
        </div>
        <button ref={closeButton} type="button" className="settings-close" aria-label="关闭设置" onClick={close}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18" /></svg>
        </button>
      </div>
    </dialog>
  );
}

function ChatMessageBody({ text }: { text: string }) {
  const blocks = text.split(/^```[^\r\n`]*\r?\n([\s\S]*?)^```[ \t]*\r?(?:\n|$)/gm);
  return <>{blocks.map((block, index) => index % 2 === 1
    ? <pre key={index}><code>{block}</code></pre>
    : block && <p key={index}>{block}</p>)}</>;
}

function AdminAccountDrawer({token, accountId, onClose}: {token: string; accountId: string; onClose: () => void}) {
  const [detail, setDetail] = useState<AdminAccountDetail | null>(null);
  const [content, setContent] = useState<AdminContent | null>(null);
  const [tab, setTab] = useState<"notes" | "drafts" | "sessions" | "ai" | "events">("notes");
  const [error, setError] = useState<string | null>(null);
  const [loadingContent, setLoadingContent] = useState(false);
  const requestId = useRef(0);
  const closeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    const previousFocus = document.activeElement as HTMLElement | null;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    closeRef.current?.focus();
    return () => { document.body.style.overflow = previousOverflow; previousFocus?.focus(); };
  }, []);
  useEffect(() => {
    let active = true;
    getAdminAccountDetail(token, accountId).then(value => {if (active) setDetail(value);})
      .catch(e => {if (active) setError(errorMessage(e));});
    return () => {active = false; requestId.current++;};
  }, [token, accountId]);
  const date = (value: string | null) => value ? new Date(value).toLocaleString("zh-CN") : "暂无记录";
  const showContent = async (kind: string, id: string) => {
    const current = ++requestId.current;
    setLoadingContent(true); setError(null); setContent(null);
    try {
      const value = await getAdminAccountContent(token, accountId, kind, id);
      if (current === requestId.current) {
        setContent(value);
        const refreshed = await getAdminAccountDetail(token, accountId);
        if (current === requestId.current) setDetail(refreshed);
      }
    } catch(e) {if (current === requestId.current) setError(errorMessage(e));}
    finally {if (current === requestId.current) setLoadingContent(false);}
  };
  const actions: Record<string, string> = {
    "auth.login": "登录", "auth.logout": "退出登录", "admin.account.view": "管理员查看账号",
    "admin.content.view": "管理员查看内容", "admin.account.enable": "启用账号",
    "admin.account.disable": "禁用账号", "admin.session.reset": "强制重新登录",
    "ai.configuration.update": "更新 AI 配置", "ai.configuration.test": "测试 AI 配置",
    "ai.configuration.delete": "删除 AI 配置",
  };
  return createPortal(<div className="admin-drawer-backdrop" onClick={onClose}>
    <aside className="admin-drawer" role="dialog" aria-modal="true" aria-labelledby="account-detail-title" onClick={event => event.stopPropagation()}
      onKeyDown={event => {
        if (event.key === "Escape") onClose();
        if (event.key === "Tab") {
          const elements = Array.from(event.currentTarget.querySelectorAll<HTMLElement>('button:not(:disabled), [href], input, [tabindex="0"]'));
          const first = elements[0], last = elements[elements.length - 1];
          if (event.shiftKey && document.activeElement === first) {event.preventDefault(); last?.focus();}
          else if (!event.shiftKey && document.activeElement === last) {event.preventDefault(); first?.focus();}
        }
      }}>
      <header className="notes-heading"><h2 id="account-detail-title">账号详情</h2><button ref={closeRef} className="secondary compact" onClick={onClose} aria-label="关闭账号详情">关闭</button></header>
      {error && <p className="form-error" role="alert">{error}</p>}
      {!detail && !error && <p className="muted">正在加载账号数据…</p>}
      {detail && <>
        <h3 className="admin-account-email">{detail.account.email}</h3>
        <dl className="admin-account-meta">
          <dt>账号 ID</dt><dd>{detail.account.id}</dd><dt>角色 / 状态</dt><dd>{detail.account.role} / {detail.account.status}</dd>
          <dt>注册时间</dt><dd>{date(detail.account.created_at)}</dd><dt>最近登录</dt><dd>{date(detail.account.last_login_at)}</dd>
        </dl>
        <div className="admin-detail-stats">{[["笔记", detail.stats.notes], ["待整理草稿", detail.stats.drafts], ["会话", detail.stats.sessions], ["消息", detail.stats.messages], ["附件", (detail.stats.attachment_bytes / 1024 / 1024).toFixed(2) + " MB"]].map(([label, value]) => <div key={label}><strong>{value}</strong><span className="muted">{label}</span></div>)}</div>
        <nav className="admin-detail-tabs" aria-label="账号数据分类">
          {([["notes", "笔记"], ["drafts", "图片草稿"], ["sessions", "聊天"], ["ai", "AI 配置"], ["events", "操作记录"]] as const).map(([key, label]) => <button key={key} className={tab === key ? "secondary active" : "secondary"} aria-pressed={tab === key} onClick={() => {requestId.current++; setTab(key); setContent(null); setLoadingContent(false); setError(null);}}>{label}</button>)}
        </nav>
        {(tab === "notes" || tab === "drafts" || tab === "sessions") && <>
          <p className="muted">点击记录查看内容，查看行为会写入管理记录。</p>
          {detail[tab].length === 0 && <p className="muted">暂无记录</p>}
          <div className="admin-resource-list">{detail[tab].map(item => <button className="secondary admin-resource" key={item.id} onClick={() => void showContent(tab, item.id)}><strong>{item.title || "未命名"}</strong><span className="muted">{date(item.updated_at)}</span></button>)}</div>
        </>}
        {loadingContent && <p className="muted">正在加载内容…</p>}
        {content && <article className="admin-content"><h3>{content.title}</h3>{content.body !== undefined && <div className="admin-content-text">{content.body || "暂无正文"}</div>}{content.messages?.map((message, index) => <div className="admin-message" key={index}><span className="muted">{message.role === "user" ? "用户" : "助手"} · {date(message.created_at)}</span><div className="admin-content-text">{message.content || "无文本内容"}</div></div>)}</article>}
        {tab === "ai" && <><p className="muted">{detail.usage.reason}</p>{detail.configurations.length === 0 && <p className="muted">尚未配置 AI 服务</p>}{detail.configurations.map(config => <article className="admin-content" key={config.capability}><strong>{config.capability.toUpperCase()} · {config.status}</strong><p>{config.model || config.service_type}</p><p className="muted">{config.has_api_key ? "密钥已配置" : "密钥未配置或需重新填写"} · 最近测试：{date(config.last_test_at)}</p>{config.failure_category && <p className="form-error">{config.failure_category}</p>}</article>)}</>}
        {tab === "events" && <><p className="muted">最近 100 条与本账号相关的操作</p>{detail.events.length === 0 && <p className="muted">暂无记录</p>}{detail.events.map(event => <div className="admin-event" key={event.id}><strong>{actions[event.action] || event.action} · {event.outcome === "success" ? "成功" : "失败"}</strong><span className="muted">{date(event.time)}</span><span className="muted">操作人：{event.actor === accountId ? "本账号" : event.actor}</span></div>)}</>}
      </>}
    </aside>
  </div>, document.body);
}

function AdminPanel({ token }: { token: string }) {
  const [accounts, setAccounts] = useState<AdminAccount[]>([]);
  const [selectedAccountId, setSelectedAccountId] = useState<string | null>(null);
  const [observability, setObservability] = useState<AdminObservability | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const refresh = async () => {
    setError(null);
    try {
      const [accountResult, observationResult] = await Promise.allSettled([
        getAdminAccounts(token),
        getAdminObservability(token),
      ]);
      const errors: string[] = [];
      if (accountResult.status === "fulfilled") setAccounts(accountResult.value.items);
      else errors.push("账户加载失败：" + errorMessage(accountResult.reason));
      if (observationResult.status === "fulfilled") setObservability(observationResult.value);
      else errors.push("运行数据加载失败：" + errorMessage(observationResult.reason));
      if (errors.length) setError(errors.join("；"));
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
    <section className="panel admin-panel" aria-label="管理员控制台">
      {selectedAccountId && <AdminAccountDrawer key={selectedAccountId} token={token} accountId={selectedAccountId} onClose={() => setSelectedAccountId(null)} />}
      <div className="notes-heading">
        <div>
          <span className="label">管理员控制台</span>
          <h2>账户与运行管理</h2>
          <p>点击账号查看数据与操作记录。AI 密钥不会显示。</p>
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
              <div><button className="admin-account-link" onClick={() => setSelectedAccountId(account.id)}>{account.email}</button><span className="muted">{account.role} · {account.status}</span></div>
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

function DraftImagePreview({token, draftId}: {token: string; draftId: string}) {
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    let active = true;
    let objectUrl: string | null = null;
    getNoteDraftImage(token, draftId).then(value => {
      objectUrl = value;
      if (active) setUrl(value); else URL.revokeObjectURL(value);
    }).catch(() => {});
    return () => { active = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [token, draftId]);
  return url ? <details className="import-preview"><summary>查看原图</summary><img src={url} alt="导入的笔记原图" /></details> : null;
}

function NotesPanel({ token, refreshKey, newNoteRequest }: { token: string; refreshKey: number; newNoteRequest: number }) {
  const [draggingNoteImage, setDraggingNoteImage] = useState(false);
  const [pendingDrafts, setPendingDrafts] = useState<NoteDraft[]>([]);
  useEffect(() => { getNoteDrafts(token).then(response => setPendingDrafts(response.items.filter(item => item.status === "draft"))).catch(e => setError(errorMessage(e))); }, [token]);
  const [importedImages, setImportedImages] = useState<{id: string; name: string; text: string; document?: boolean}[]>([]);
  const importImages = async (files: File[]) => {
    if (!files.length) return;
    setBusy(true); setError(null); setMobileEditorOpen(true);
    try {
      for (const file of files) {
        if (!file.type.startsWith("image/")) {
          try {
            const result = await importDocument(token, file);
            setImportedImages(current => [...current, {id: crypto.randomUUID(), name: file.name, text: result.text, document: true}]);
            setBody(current => [current, result.text].filter(Boolean).join("\n\n"));
            if (result.warnings.length) setMessage(result.warnings.join("\n"));
          } catch (e) { setError(errorMessage(e)); }
          continue;
        }
        const draft = await uploadNoteDraft(token, file);
        setPendingDrafts(current => [...current, draft]);
        const text = draft.review_body || draft.ocr?.text || "";
        setImportedImages(current => [...current, {id: draft.id, name: file.name, text}]);
        if (text) setBody(current => [current, text].filter(Boolean).join("\n\n"));
        else setError("图片已保留，但文字识别未完成。可以手工录入正文后保存。");
      }
    } catch(e) { setError(errorMessage(e)); } finally { setBusy(false); }
  };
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
    setImportedImages([]);
    setMobileEditorOpen(true);
    setTitle("");
    setBody("");
    setCategoryId("");
    setTagIds([]);
    setSemanticIndex(null);
    setMessage(null);
    setError(null);
  };

  useEffect(() => {
    if (newNoteRequest > 0) clearEditor();
  }, [newNoteRequest]);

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
      title: title.trim() || body.trim().split("\n")[0].slice(0, 60),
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
    <section className="panel notes-panel" aria-label="正式笔记" onPaste={e => { const files = Array.from(e.clipboardData.files); if (files.length && !busy) { e.preventDefault(); void importImages(files); } }}>
      <div className={`note-import${draggingNoteImage ? " dragging" : ""}`} onDragOver={e => { e.preventDefault(); setDraggingNoteImage(true); }} onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDraggingNoteImage(false); }} onDrop={e => { e.preventDefault(); setDraggingNoteImage(false); if (!busy) void importImages(Array.from(e.dataTransfer.files)); }} onPaste={e => { const files = Array.from(e.clipboardData.files); if(files.length && !busy) { e.preventDefault(); e.stopPropagation(); void importImages(files); } }}>
        <label className="import-trigger">{busy ? "正在导入并提取文字…" : draggingNoteImage ? "松开文件，开始导入" : "点击导入文件或图片，也可拖入文件、粘贴图片"}<input type="file" accept="image/*,.pdf,.docx,.pptx,.txt,.md" multiple disabled={busy} onChange={e => { void importImages(Array.from(e.target.files ?? [])); e.target.value = ""; }} /></label>
        <p className="muted">支持图片、PDF、Word（DOCX）、PPTX、TXT 和 Markdown。多个文件按顺序合并，提取后可校对编辑。</p>
        {pendingDrafts.length > 0 && <details><summary>继续校阅已导入图片（{pendingDrafts.length}）</summary>{pendingDrafts.map(draft => <button type="button" className="secondary" key={draft.id} disabled={busy || importedImages.some(image => image.id === draft.id)} onClick={() => { const text = draft.review_body || draft.ocr?.text || ""; setImportedImages(current => [...current, {id: draft.id, name: draft.image.filename, text}]); setBody(current => [current, text].filter(Boolean).join("\n\n")); setMobileEditorOpen(true); }}>{draft.image.filename}</button>)}</details>}
        {importedImages.map((image, index) => <div className="imported-image" key={image.id}><span>{index + 1}. {image.name}</span>{!image.document && <DraftImagePreview token={token} draftId={image.id} />}<button type="button" disabled={busy || index === 0} onClick={() => { const next = [...importedImages]; [next[index-1], next[index]] = [next[index], next[index-1]]; setImportedImages(next); if(body === importedImages.map(i => i.text).filter(Boolean).join("\n\n")) setBody(next.map(i => i.text).filter(Boolean).join("\n\n")); }}>上移</button><button type="button" disabled={busy} onClick={() => { const next = importedImages.filter(i => i.id !== image.id); setImportedImages(next); if(body === importedImages.map(i => i.text).filter(Boolean).join("\n\n")) setBody(next.map(i => i.text).filter(Boolean).join("\n\n")); }}>移除</button></div>)}
      </div>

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
            <details className="note-filters"><summary>筛选{filterCategoryId || filterTagIds.length > 0 ? ` · 已选 ${Number(Boolean(filterCategoryId)) + filterTagIds.length} 项` : ""}</summary>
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
            </details>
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
              placeholder="留空时从正文生成标题"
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
            <button type="submit" disabled={busy}>{busy ? "保存中…" : "保存笔记"}</button>
            {editingId && <button type="button" className="secondary" onClick={clearEditor} disabled={busy}>取消编辑</button>}
          </div>
        </form>
      </div>
    </section>
  );
}

function NoteSearchSessionPanel({ token, refreshKey, onOpen }: { token: string; refreshKey: number; onOpen: () => void }) {
  const chatImageInput = useRef<HTMLInputElement>(null);
  const [chatImages, setChatImages] = useState<NoteDraft[]>([]);
  const [uploadingImage, setUploadingImage] = useState(false);
  const [draggingImages, setDraggingImages] = useState(false);
  const addChatImages = async (files: File[]) => {
    if (!files.length || busy || uploadingImage) return;
    if (chatImages.length + files.length > 8) { setError("每条消息最多添加 8 张图片"); return; }
    setUploadingImage(true); setError(null);
    try {
      for (const file of files) {
        if (!file.type.startsWith("image/")) { setError("请选择图片文件进行文字识别"); continue; }
        const draft = await uploadNoteDraft(token, file);
        setChatImages(current => [...current, draft]);
        if (!draft.review_body.trim()) setError("图片文字识别未成功，请移除该图片后重试。");
      }
    } catch(e) { setError(errorMessage(e)); } finally { setUploadingImage(false); }
  };
  const [sessions, setSessions] = useState<NoteSearchSession[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [selected, setSelected] = useState<NoteSearchSession | null>(null);
  const [renamingSession, setRenamingSession] = useState<string | null>(null);
  const [renameTitle, setRenameTitle] = useState("");
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadSessions = () => {
    getNoteSearchSessions(token)
      .then((sessionResponse) => {
        setSessions(sessionResponse.items);
        if (selectedId) {
          return getNoteSearchSession(token, selectedId).then(setSelected);
        }
        setSelected(null);
        return undefined;
      })
      .catch((loadError) => setError(errorMessage(loadError)));
  };

  useEffect(() => {
    loadSessions();
  }, [token, refreshKey]);

  const selectSession = async (sessionId: string) => {
    onOpen();
    if (busy || uploadingImage) return;
    setChatImages([]);
    setSelectedId(sessionId);
    setError(null);
    try {
      const loaded = await getNoteSearchSession(token, sessionId);
      setSelected(loaded);
    } catch (loadError) {
      setError(errorMessage(loadError));
    }
  };

  const [pendingQuestion, setPendingQuestion] = useState("");
  const [streamText, setStreamText] = useState("");
  const [streamStatus, setStreamStatus] = useState("");
  const ask = async (event: FormEvent) => {
    event.preventDefault();
    if ((!question.trim() && !chatImages.length) || busy || uploadingImage || chatImages.some(image => !image.review_body.trim())) return;
    setBusy(true);
    setError(null);
    try {
      let id = selectedId;
      if (!id) { const created = await createNoteSearchSession(token, {title: "新对话", category_id: null, tag_ids: []}); id = created.id; setSelectedId(id); setSessions(current => [created, ...current]); }
      const submitted = question.trim() || "请提取并解读图片中的文字。";
      setPendingQuestion(submitted); setQuestion(""); setStreamText(""); setStreamStatus("正在连接…");
      const response = await streamNoteSearchSession(token, id, submitted, chatImages.map(image => image.id), (kind, data) => {
        if (kind === "delta") setStreamText(current => current + data.text);
        if (kind === "status") setStreamStatus(data.text);
        if (kind === "tool_start") {
          setStreamText("");
          setStreamStatus((({list_notes: "正在查看笔记目录…", search_notes: "正在搜索笔记…", read_note: "正在读取笔记…", create_note: "正在新建笔记…", update_note: "正在更新笔记…"} as Record<string, string>)[data.tool]) || "正在执行工具…");
        }
        if (kind === "tool_end") setStreamStatus(data.status === "success" ? "工具执行完成，继续生成回答…" : "工具执行失败，正在处理…");
      });
      setSelected({ ...response.session, messages: response.messages });
      setSessions((current) => current.map((session) => (
        session.id === response.session.id ? response.session : session
      )));
      setQuestion("");
      setPendingQuestion(""); setStreamText(""); setStreamStatus("");
      setChatImages([]);
    } catch (askError) {
      setError(errorMessage(askError));
      setPendingQuestion(""); setStreamText("");
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    const reset = () => { setSelectedId(null); setSelected(null); setQuestion(""); setChatImages([]); };
    window.addEventListener("zhijian-new-chat", reset);
    return () => window.removeEventListener("zhijian-new-chat", reset);
  }, []);
  const renameSession = async (id: string) => {
    if (!renameTitle.trim()) return;
    try {
      const updated = await renameNoteSearchSession(token, id, renameTitle.trim());
      setSessions(current => current.map(item => item.id === id ? updated : item));
      if (selectedId === id) setSelected(updated);
      setRenamingSession(null);
    } catch (e) { setError(errorMessage(e)); }
  };
  const removeSession = async (id: string) => {
    if (!window.confirm("删除这条会话及聊天记录？引用的笔记会保留。")) return;
    try {
      await deleteNoteSearchSession(token, id);
      setSessions(current => current.filter(item => item.id !== id));
      if (selectedId === id) { setSelectedId(null); setSelected(null); setQuestion(""); setChatImages([]); }
    } catch (e) { setError(errorMessage(e)); }
  };
  const messages: NoteSearchMessage[] = selected?.messages ?? [];
  return (
    <section className="panel notes-panel sessions-panel" aria-label="笔记检索会话">
      <div className="session-layout">
        {document.getElementById("sidebar-sessions") && createPortal(<div className="sidebar-conversations" aria-label="会话列表">
          {sessions.map(session => <div className={`sidebar-conversation${selectedId === session.id ? " selected" : ""}`} key={session.id}>
            {renamingSession === session.id ? <form onSubmit={e => { e.preventDefault(); void renameSession(session.id); }}><input autoFocus aria-label="重命名会话" value={renameTitle} onChange={e => setRenameTitle(e.target.value)} maxLength={200} onKeyDown={e => { if(e.key === "Escape") setRenamingSession(null); }} /><button type="submit">保存</button></form> : <>
              <button className="conversation-title" type="button" onClick={() => selectSession(session.id)}>{session.title}</button>
              <details className="conversation-menu"><summary aria-label={`${session.title}的操作`}>⋯</summary><div><button onClick={() => { setRenamingSession(session.id); setRenameTitle(session.title); }}>重命名</button><button onClick={() => removeSession(session.id)}>删除</button></div></details>
            </>}
          </div>)}
        </div>, document.getElementById("sidebar-sessions")!)}
        <div className="session-chat">
          <>
              <div className="session-chat-heading">
                <div>
                  <h3>{selected?.title ?? "新聊天"}</h3>
                </div>
              </div>
              <div className="session-messages" aria-live="polite">
                {messages.length === 0 ? <div className="chat-empty"><NavigationIcon name="sessions" /><h2>有什么想聊的？</h2><p>直接开始聊天，也可以询问你的笔记。</p></div> : messages.map((message) => (
                  <article className={`session-message ${message.role}`} key={message.id}>
                    <strong>{message.role === "user" ? "你" : "助手"}</strong>
                    {message.tool_events?.map((event, index) => <div className="muted" key={index}>{({list_notes: "查看笔记目录", search_notes: "搜索笔记", read_note: "读取笔记", create_note: "新建笔记", update_note: "更新笔记"} as Record<string, string>)[event.tool] || event.tool} · {event.status === "success" ? "完成" : "失败"}{event.title ? " · " + event.title : ""}</div>)}
                    {message.content && <ChatMessageBody text={message.content} />}
                    {message.attachments?.map(image => <div className="chat-sent-image" key={image.draft_id}><span>{image.filename}</span><DraftImagePreview token={token} draftId={image.draft_id} /></div>)}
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
              {busy && <div className="session-messages" aria-live="polite"><article className="session-message user"><strong>你</strong><ChatMessageBody text={pendingQuestion || question} /></article><article className="session-message assistant"><strong>助手</strong><p className="muted" role="status">{streamStatus || "正在准备…"}</p>{streamText && <ChatMessageBody text={streamText} />}</article></div>}
              <form className={`session-question${draggingImages ? " dragging" : ""}`} onSubmit={ask} onDragOver={e => { e.preventDefault(); setDraggingImages(true); }} onDragLeave={e => { if (!e.currentTarget.contains(e.relatedTarget as Node)) setDraggingImages(false); }} onDrop={e => { e.preventDefault(); setDraggingImages(false); void addChatImages(Array.from(e.dataTransfer.files)); }} onPaste={e => { const files = Array.from(e.clipboardData.files); if (files.length) { e.preventDefault(); void addChatImages(files); } }}>
                {chatImages.length > 0 && <div className="chat-image-attachments">{chatImages.map(image => <div className="chat-image-attachment" key={image.id}><span>{image.image.filename}</span><DraftImagePreview token={token} draftId={image.id} /><button type="button" className="remove-chat-image" aria-label={`移除 ${image.image.filename}`} disabled={busy || uploadingImage} onClick={() => setChatImages(current => current.filter(item => item.id !== image.id))}>×</button><small>{image.review_body.trim() ? "文字已识别" : "识别失败"}</small></div>)}</div>}
                {uploadingImage && <p className="chat-upload-status" role="status">正在上传并识别图片文字…</p>}
                {draggingImages && <p className="chat-upload-status">松开以添加图片</p>}
                <input ref={chatImageInput} className="chat-image-input" type="file" accept="image/*" multiple aria-label="选择聊天图片" onChange={e => { void addChatImages(Array.from(e.target.files ?? [])); e.target.value = ""; }} />
                <textarea aria-label="问题" value={question} onChange={(event) => setQuestion(event.target.value)} onKeyDown={(event) => {
                  if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing && event.keyCode !== 229) {
                    event.preventDefault();
                    if (!busy && !uploadingImage && (question.trim() || chatImages.length)) event.currentTarget.form?.requestSubmit();
                  }
                }} placeholder="发消息，或询问你的笔记…" title="Enter 发送，Shift+Enter 换行" rows={3} maxLength={4000} />
                <button type="button" className="chat-add-image" aria-label="添加图片" title="添加图片，也可拖入或粘贴" disabled={busy || uploadingImage} onClick={() => chatImageInput.current?.click()}>＋</button>
                <button type="submit" className="chat-send" aria-label="提问" disabled={busy || uploadingImage || (!question.trim() && !chatImages.length) || chatImages.some(image => !image.review_body.trim())}>{busy ? "…" : "↑"}</button>
              </form>
          </>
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
  const [restoringLogin, setRestoringLogin] = useState(true);
  const [restoreError, setRestoreError] = useState<string | null>(null);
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
  const [notesRefreshKey] = useState(0);
  const [newNoteRequest, setNewNoteRequest] = useState(0);
  const [activeSection, setActiveSection] = useState<WorkspaceSection>(() => sectionFromHash());
  const [mobileNavOpen, setMobileNavOpen] = useState(false);
  const [settingsSection, setSettingsSection] = useState<SettingsSection | null>(null);
  const [modelCapability, setModelCapability] = useState<Capability>("llm");
  const settingsButton = useRef<HTMLButtonElement>(null);
  const { appearance, brand, saveAppearance } = useAppearance(user?.id);

  useEffect(() => {
    const syncSection = () => {
      if (window.location.hash === "#settings") {
        if (!user) return;
        const admin = user.role === "admin";
        setActiveSection(admin ? "admin" : "notes");
        if (!admin) setSettingsSection("models");
        window.history.replaceState(null, "", admin ? "#admin" : "#notes");
      } else {
        setActiveSection(user?.role === "admin" ? "admin" : sectionFromHash());
      }
    };
    window.addEventListener("hashchange", syncSection);
    if (!window.location.hash) window.location.hash = "#notes";
    return () => window.removeEventListener("hashchange", syncSection);
  }, [user]);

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

  const applyLogin = async (response: Pick<AuthResponse, "user" | "access_token">, restoring: boolean) => {
      const legacySettings = window.location.hash === "#settings";
      setUser(response.user);
      setToken(response.access_token);
      const section = response.user.role === "admin" ? "admin" : restoring && sectionFromHash() !== "admin" ? sectionFromHash() : "notes";
      setActiveSection(section);
      setMobileNavOpen(false);
      if (legacySettings) {
        window.history.replaceState(null, "", `#${section}`);
        if (response.user.role !== "admin") setSettingsSection("models");
      } else {
        window.location.hash = `#${section}`;
      }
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
  };

  const restoreLogin = async () => {
    setRestoringLogin(true); setRestoreError(null);
    try {
      const savedToken = localStorage.getItem("zhijian-session-token");
      if (savedToken) {
        const restoredUser = await getCurrentUser(savedToken);
        await applyLogin({user: restoredUser, access_token: savedToken}, true);
      }
    } catch (error) {
      if (error instanceof ApiError && [401, 403].includes(error.status)) {
        localStorage.removeItem("zhijian-session-token");
        setUser(null); setToken(null);
      } else setRestoreError("暂时无法恢复登录：" + errorMessage(error));
    } finally { setRestoringLogin(false); }
  };
  useEffect(() => { void restoreLogin(); }, []);

  const authenticate = async (event: FormEvent) => {
    event.preventDefault();
    setAuthError(null);
    try {
      const response: AuthResponse = authMode === "login"
        ? await login(email, password)
        : await register(email, password);
      localStorage.setItem("zhijian-session-token", response.access_token);
      setPassword("");
      await applyLogin(response, false);
    } catch (error) {
      setAuthError(errorMessage(error));
    }
  };

  const logout = () => {
    if (token) void revokeLogin(token).catch(() => {});
    localStorage.removeItem("zhijian-session-token");
    setRestoreError(null);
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
    setSettingsSection(null);
    setModelCapability("llm");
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

  const closeSettings = () => {
    setSettingsSection(null);
    settingsButton.current?.focus();
  };

  if (restoringLogin || restoreError) return <main className="app-shell"><section className="panel"><p>{restoreError || "正在恢复登录…"}</p>{restoreError && <button onClick={() => void restoreLogin()}>重试</button>}</section></main>;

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
          <BrandMark icon={appearance.icon} />
          <div><strong>{brand}</strong></div>
        </div>
        <div className="sidebar-label">工作区</div>
        <nav className="main-nav" aria-label="主导航">
          {visibleNavigation.map((item) => (
            <button type="button" key={item.id} className={`nav-item${activeSection === item.id ? " active" : ""}`} onClick={() => { navigate(item.id); if (item.id === "sessions") window.dispatchEvent(new Event("zhijian-new-chat")); }}>
              <NavigationIcon name={item.icon} />
              <span><strong>{item.label}</strong></span>
            </button>
          ))}
        </nav>
        <div id="sidebar-sessions" />
        <div className="sidebar-footer">
          {user.role !== "admin" && <button ref={settingsButton} type="button" className={`nav-item${settingsSection ? " active" : ""}`} aria-haspopup="dialog" onClick={() => setSettingsSection("appearance")}><NavigationIcon name="settings" /><strong>设置</strong></button>}
          <div className="sidebar-user"><span className="avatar">{user.email.slice(0, 1).toUpperCase()}</span><div><strong>{user.email}</strong><small>{user.role === "admin" ? "管理员" : "个人账户"}</small></div></div>
        </div>
      </aside>
      {mobileNavOpen && <button type="button" className="nav-scrim" aria-label="关闭导航" onClick={() => setMobileNavOpen(false)} />}
      <div className="workspace">
        <header className="topbar">
          <button type="button" className="menu-button" aria-label="打开导航" onClick={() => setMobileNavOpen(true)}><span /><span /><span /></button>
          <div className="breadcrumbs"><span>{brand}</span><b>/</b><strong>{activeContent.title}</strong></div>
          <div className="topbar-actions">
            <span className="account-email">{user.email}</span>
            <button type="button" className="topbar-button" onClick={logout}>退出登录</button>
          </div>
        </header>
        {state.error && <p className="banner error">后端暂不可用：{state.error}</p>}
        {activeSection === "notes" && <div className="notes-toolbar">
          <button type="button" className="secondary" onClick={() => { setNewNoteRequest((request) => request + 1); }}>＋ 新建笔记</button>
        </div>}
        <div className={`workspace-content${activeSection === "sessions" ? " chat-workspace" : ""}`}>
          {user.role === "admin" ? <AdminPanel token={token} /> : <>
          {activeSection === "notes" && (
            <>
              <div><NotesPanel token={token} refreshKey={notesRefreshKey} newNoteRequest={newNoteRequest} /></div>

            </>
          )}
          <div hidden={activeSection !== "sessions"}><NoteSearchSessionPanel token={token} refreshKey={notesRefreshKey} onOpen={() => navigate("sessions")} /></div>
          </>}
        </div>
      </div>
      {settingsSection && user.role !== "admin" && (
        <SettingsDialog section={settingsSection} onSectionChange={setSettingsSection} onClose={closeSettings} modelContent={<>
          {wizardOpen ? (
            <section className="wizard" aria-label="AI 服务配置向导">
              <div className="wizard-heading">
                <div><h3>配置 {currentWizardCapability.label}</h3><p>可随时在「模型」中修改服务配置。</p></div>
                <span className="step-badge">{wizardIndex + 1} / {capabilities.length}</span>
              </div>
              <ConfigCard key={currentWizardCapability.id} capability={currentWizardCapability.id} label={currentWizardCapability.label} hint={currentWizardCapability.hint} token={token} config={configs[currentWizardCapability.id]} adapters={adapters} capabilityStatus={capabilityStatuses[currentWizardCapability.id]} onChanged={(config) => updateConfiguration(currentWizardCapability.id, config)} onSaved={advanceWizard} />
              <div className="wizard-actions"><button type="button" className="secondary" onClick={skipWizard}>跳过向导</button><button type="button" className="secondary" onClick={advanceWizard}>稍后配置此项</button></div>
            </section>
          ) : (
            <section aria-label="AI 服务配置">
              <nav className="model-capabilities" aria-label="服务类型">
                {modelCapabilities.map(({ id, label }) => <button key={id} type="button" aria-pressed={id === modelCapability} onClick={() => setModelCapability(id)}>{label}</button>)}
              </nav>
              {modelCapabilities.map(({ id, label, hint }) => (
                <div key={id} hidden={id !== modelCapability}>
                  <ConfigCard capability={id} label={label} hint={hint} token={token} config={configs[id]} adapters={adapters} capabilityStatus={capabilityStatuses[id]} onChanged={(config) => updateConfiguration(id, config)} />
                </div>
              ))}
            </section>
          )}
          <details className="runtime-details">
            <summary>运行状态 · {ready?.status === "ready" ? "已就绪" : "等待依赖"}</summary>
            <section className="status-overview" aria-label="运行状态">
              <article><span className="label">API 状态</span><strong className={ready?.status === "ready" ? "ok" : "warn"}>{ready?.status === "ready" ? "已就绪" : ready?.status === "not_ready" ? "依赖不可用" : "等待依赖"}</strong><p>服务：{runtime?.service ?? "—"}</p></article>
              <article><span className="label">数据存储</span><strong>{runtime?.database_backend === "postgresql" ? "PostgreSQL 16" : "—"}</strong><p>应用目录：{runtime?.storage_root_configured ? "已配置" : "—"}</p></article>
              <article><span className="label">AI 运行模式</span><strong className={isOffline ? "warn" : "ok"}>{runtime?.ai_runtime ?? "—"}</strong><p>{isOffline ? "确定性测试模式" : "真实服务适配器"}</p></article>
            </section>
            {dependencyErrors && <p className="banner error">依赖检查：{dependencyErrors}</p>}
          </details>
        </>}>
          <AppearanceSettings appearance={appearance} onSave={saveAppearance} />
        </SettingsDialog>
      )}
    </main>
  );
}

export default App;
