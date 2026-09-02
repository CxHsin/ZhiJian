import { FormEvent, useEffect, useState } from "react";

import {
  ApiError,
  deleteAIConfiguration,
  getAIConfigurations,
  getReady,
  getRuntime,
  login,
  register,
  saveAIConfiguration,
  type AIConfiguration,
  type AIConfigurationInput,
  type AuthResponse,
  type ReadyResponse,
  type RuntimeResponse,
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
  onChanged,
}: {
  capability: Capability;
  label: string;
  hint: string;
  token: string;
  config: AIConfiguration | null;
  onChanged: (config: AIConfiguration | null) => void;
}) {
  const [form, setForm] = useState<ConfigForm>(() => formFromConfig(config, capability));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => setForm(formFromConfig(config, capability)), [config, capability]);

  const update = (field: keyof ConfigForm, value: string) =>
    setForm((current) => ({ ...current, [field]: value }));

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setError(null);
    const input: AIConfigurationInput = {
      service_type: form.service_type,
      endpoint: form.endpoint,
      api_key: form.api_key.trim() || null,
      model: form.model.trim() || null,
      dimension: form.dimension.trim() ? Number(form.dimension) : null,
      timeout_seconds: Number(form.timeout_seconds),
      max_retries: Number(form.max_retries),
    };
    try {
      onChanged(await saveAIConfiguration(token, capability, input));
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
        <span className={config?.status === "available" ? "status ok" : "status warn"}>
          {config?.status === "available" ? "可用" : config ? "需重新录入" : "未配置"}
        </span>
      </div>
      <form onSubmit={submit}>
        <label>
          服务类型
          <input value={form.service_type} onChange={(event) => update("service_type", event.target.value)} required />
        </label>
        <label>
          Endpoint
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
        {error && <p className="form-error">{error}</p>}
        <div className="actions">
          <button type="submit" disabled={busy}>{busy ? "保存中…" : "保存配置"}</button>
          {config && <button type="button" className="secondary danger" disabled={busy} onClick={remove}>删除配置</button>}
        </div>
      </form>
    </article>
  );
}

function App() {
  const [state, setState] = useState<LoadState>({ runtime: null, ready: null, error: null });
  const [user, setUser] = useState<User | null>(null);
  const [token, setToken] = useState<string | null>(null);
  const [configs, setConfigs] = useState<Record<Capability, AIConfiguration | null>>({ ocr: null, embedding: null, llm: null });
  const [authMode, setAuthMode] = useState<"login" | "register">("login");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [authError, setAuthError] = useState<string | null>(null);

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
      const saved = await getAIConfigurations(response.access_token);
      setConfigs({
        ocr: saved.items.find((item) => item.capability === "ocr") ?? null,
        embedding: saved.items.find((item) => item.capability === "embedding") ?? null,
        llm: saved.items.find((item) => item.capability === "llm") ?? null,
      });
    } catch (error) {
      setAuthError(errorMessage(error));
    }
  };

  const logout = () => {
    setUser(null);
    setToken(null);
    setConfigs({ ocr: null, embedding: null, llm: null });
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

  return (
    <main className="shell">
      <section className="hero">
        <p className="eyebrow">WAYFINDER · T04</p>
        <h1>知笺</h1>
        <p className="subtitle">本地运行的 OCR 与语义检索笔记系统</p>
      </section>

      {state.error && <p className="banner error">后端暂不可用：{state.error}</p>}

      <section className="cards" aria-label="运行状态">
        <article className="card">
          <span className="label">API 状态</span>
          <strong className={ready?.status === "ready" ? "ok" : "warn"}>
            {ready?.status === "ready" ? "已就绪" : ready?.status === "not_ready" ? "依赖不可用" : "等待依赖"}
          </strong>
          <p>服务：{runtime?.service ?? "—"}</p>
          {dependencyErrors && <p className="error-detail">{dependencyErrors}</p>}
        </article>
        <article className="card">
          <span className="label">数据存储</span>
          <strong>{runtime?.database_backend === "postgresql" ? "PostgreSQL 16" : "—"}</strong>
          <p>应用目录：{runtime?.storage_root_configured ? "已配置" : "—"}</p>
        </article>
        <article className="card">
          <span className="label">AI 运行模式</span>
          <strong className={isOffline ? "warn" : "ok"}>{runtime?.ai_runtime ?? "—"}</strong>
          <p>{isOffline ? "仅用于确定性测试，不代表正式演示效果" : "正式演示使用真实服务适配器"}</p>
        </article>
      </section>

      {!user || !token ? (
        <section className="panel auth-panel">
          <div>
            <span className="label">用户配置</span>
            <h2>{authMode === "login" ? "登录后管理 AI 服务" : "注册知笺账户"}</h2>
            <p>API Key 只会以遮蔽形式显示，浏览器不会保存明文密钥。</p>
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
      ) : (
        <>
          <section className="panel account-bar">
            <div><span className="label">当前账户</span><strong>{user.email}</strong></div>
            <button className="secondary" onClick={logout}>退出登录</button>
          </section>
          <section className="config-grid" aria-label="AI 服务配置">
            {capabilities.map(({ id, label, hint }) => (
              <ConfigCard
                key={id}
                capability={id}
                label={label}
                hint={hint}
                token={token}
                config={configs[id]}
                onChanged={(config) => setConfigs((current) => ({ ...current, [id]: config }))}
              />
            ))}
          </section>
        </>
      )}
    </main>
  );
}

export default App;
