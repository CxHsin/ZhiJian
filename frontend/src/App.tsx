import { useEffect, useState } from "react";

import { ApiError, getReady, getRuntime, type ReadyResponse, type RuntimeResponse } from "./api";

type LoadState = {
  runtime: RuntimeResponse | null;
  ready: ReadyResponse | null;
  error: string | null;
};

function App() {
  const [state, setState] = useState<LoadState>({ runtime: null, ready: null, error: null });

  useEffect(() => {
    Promise.allSettled([getRuntime(), getReady()]).then(([runtimeResult, readyResult]) => {
      const runtime = runtimeResult.status === "fulfilled" ? runtimeResult.value : null;
      const ready = readyResult.status === "fulfilled"
        ? readyResult.value
        : readyResult.reason instanceof ApiError && readyResult.reason.body
          ? (readyResult.reason.body as ReadyResponse)
          : null;
      const error = runtimeResult.status === "rejected" ? runtimeResult.reason.message : null;
      setState({ runtime, ready, error });
    });
  }, []);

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
        <p className="eyebrow">WAYFINDER · T01</p>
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

      <section className="notice">
        <h2>基础运行骨架已启动</h2>
        <p>
          后续票据将在此合同上加入账户、笔记、OCR、检索与问答能力。当前页面只展示运行状态，
          不会把离线测试结果伪装成正式 AI 演示。
        </p>
      </section>
    </main>
  );
}

export default App;
