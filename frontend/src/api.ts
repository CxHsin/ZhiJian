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

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`${apiBase}${path}`);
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
