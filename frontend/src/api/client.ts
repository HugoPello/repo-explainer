import type {
  AnalyzeRequest,
  AnalyzeResponse,
  ExampleRepo,
  ExamplesResponse,
  ExplainNodeRequest,
  ExplainNodeResponse,
  ExplainRepoRequest,
  ExplainRepoResponse,
  FileContentResponse,
  HealthResponse,
  ModelsResponse,
} from '../types/graph';

export const GEMINI_KEY_STORAGE = 'repo_explainer_gemini_api_key';
export const GEMINI_MODEL_STORAGE = 'repo_explainer_gemini_model';

export const FALLBACK_EXAMPLES: ExampleRepo[] = [
  {
    name: 'pallets/click',
    url: 'https://github.com/pallets/click',
    description: 'Composable command-line interface toolkit for Python.',
  },
  {
    name: 'psf/requests',
    url: 'https://github.com/psf/requests',
    description: 'The classic, human-friendly Python HTTP library.',
  },
  {
    name: 'fastapi/typer',
    url: 'https://github.com/fastapi/typer',
    description: 'Build CLIs from Python type hints, built on Click.',
  },
  {
    name: 'encode/httpx',
    url: 'https://github.com/encode/httpx',
    description: 'Next-generation sync/async HTTP client for Python.',
  },
];

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
  }
}

export function sanitizeApiKeyInput(raw: string): string {
  let cleaned = raw.trim();
  cleaned = cleaned.replace(/^(?:GEMINI_API_KEY|GOOGLE_API_KEY)\s*=\s*/i, '').trim();
  cleaned = cleaned.replace(/^(['"])(.*)\1$/, '$2').trim();
  cleaned = cleaned.replace(/^Bearer\s+/i, '').trim();
  cleaned = cleaned.replace(/^(['"])(.*)\1$/, '$2').trim();
  return cleaned;
}

export function getStoredGeminiApiKey(): string | null {
  try {
    const val = sessionStorage.getItem(GEMINI_KEY_STORAGE);
    if (!val) return null;
    const sanitized = sanitizeApiKeyInput(val);
    return sanitized.length > 0 ? sanitized : null;
  } catch {
    return null;
  }
}

export function setStoredGeminiApiKey(key: string | null): void {
  try {
    const sanitized = key ? sanitizeApiKeyInput(key) : '';
    if (sanitized.length > 0) {
      sessionStorage.setItem(GEMINI_KEY_STORAGE, sanitized);
    } else {
      sessionStorage.removeItem(GEMINI_KEY_STORAGE);
    }
  } catch {
    // Ignore storage quota or private mode errors
  }
}

export function getStoredGeminiModel(): string | null {
  try {
    const val = sessionStorage.getItem(GEMINI_MODEL_STORAGE);
    return val && val.trim().length > 0 ? val.trim() : null;
  } catch {
    return null;
  }
}

export function setStoredGeminiModel(model: string | null): void {
  try {
    if (model && model.trim().length > 0) {
      sessionStorage.setItem(GEMINI_MODEL_STORAGE, model.trim());
    } else {
      sessionStorage.removeItem(GEMINI_MODEL_STORAGE);
    }
  } catch {
    // Ignore storage quota or private mode errors
  }
}

export function isApiKeyError(status: number, message: string): boolean {
  return (
    status === 401 ||
    (status === 400 && /api[\s_-]*key/i.test(message))
  );
}

export function isPermissionError(status: number, message: string): boolean {
  return (
    status === 403 ||
    /permission denied|free tier/i.test(message)
  );
}

export function isModelError(status: number, message: string): boolean {
  return (
    status === 422 ||
    /model.*(not found|not supported|no longer available)/i.test(message)
  );
}

async function requestJson<T>(
  url: string,
  options: RequestInit = {},
  includeApiKey = false,
): Promise<T> {
  const headers = new Headers(options.headers);
  if (options.body && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json');
  }
  if (includeApiKey) {
    const apiKey = getStoredGeminiApiKey();
    if (apiKey) {
      headers.set('X-Gemini-Api-Key', apiKey);
    }
  }

  let res: Response;
  try {
    res = await fetch(url, { ...options, headers });
  } catch (err) {
    const msg =
      err instanceof Error ? err.message : 'Unable to reach the backend server.';
    throw new ApiError(0, `Network error: ${msg}`);
  }

  if (!res.ok) {
    let detail = `Request failed with status ${res.status}`;
    try {
      const data = (await res.json()) as { detail?: unknown; message?: unknown };
      if (typeof data.detail === 'string') {
        detail = data.detail;
      } else if (typeof data.message === 'string') {
        detail = data.message;
      } else if (Array.isArray(data.detail) && data.detail.length > 0) {
        const first = data.detail[0] as { msg?: string };
        if (first?.msg) detail = first.msg;
      }
    } catch {
      try {
        const text = await res.text();
        if (text.trim()) detail = text.trim().slice(0, 300);
      } catch {
        // Keep default detail
      }
    }
    throw new ApiError(res.status, detail);
  }

  return (await res.json()) as T;
}

export function fetchHealth(): Promise<HealthResponse> {
  return requestJson<HealthResponse>('/api/health');
}

export function fetchAvailableModels(
  overrideKey?: string,
): Promise<ModelsResponse> {
  const sanitizedOverride = overrideKey?.trim()
    ? sanitizeApiKeyInput(overrideKey)
    : '';
  if (sanitizedOverride) {
    return requestJson<ModelsResponse>('/api/models', {
      headers: { 'X-Gemini-Api-Key': sanitizedOverride },
    });
  }
  return requestJson<ModelsResponse>('/api/models', {}, true);
}

export function fetchExamples(): Promise<ExamplesResponse> {
  return requestJson<ExamplesResponse>('/api/examples');
}

export function analyzeRepository(payload: AnalyzeRequest): Promise<AnalyzeResponse> {
  return requestJson<AnalyzeResponse>('/api/analyze', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function fetchFileContent(
  repoId: string,
  path: string,
): Promise<FileContentResponse> {
  const params = new URLSearchParams({ repo_id: repoId, path });
  return requestJson<FileContentResponse>(`/api/file?${params.toString()}`);
}

export function explainNode(
  payload: ExplainNodeRequest,
): Promise<ExplainNodeResponse> {
  const storedModel = !payload.model ? getStoredGeminiModel() : null;
  const body = storedModel ? { ...payload, model: storedModel } : payload;
  return requestJson<ExplainNodeResponse>(
    '/api/explain/node',
    {
      method: 'POST',
      body: JSON.stringify(body),
    },
    true,
  );
}

export function explainRepo(
  payload: ExplainRepoRequest,
): Promise<ExplainRepoResponse> {
  const storedModel = !payload.model ? getStoredGeminiModel() : null;
  const body = storedModel ? { ...payload, model: storedModel } : payload;
  return requestJson<ExplainRepoResponse>(
    '/api/explain/repo',
    {
      method: 'POST',
      body: JSON.stringify(body),
    },
    true,
  );
}
