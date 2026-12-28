import type { ChatMessage } from "./types";

export class ApiError extends Error {
  readonly code: string;
  readonly status: number;
  readonly details: unknown;
  readonly correlationId: string | null;

  constructor(code: string, message: string, status: number, details: unknown = null, correlationId: string | null = null) {
    super(message);
    this.name = "ApiError";
    this.code = code;
    this.status = status;
    this.details = details;
    this.correlationId = correlationId;
  }
}

export type Query = Record<string, string | number | boolean | null | undefined>;

export function withQuery(path: string, query?: Query): string {
  const params = new URLSearchParams();
  for (const [key, value] of Object.entries(query ?? {})) {
    if (value !== null && value !== undefined && value !== "") params.set(key, String(value));
  }
  const text = params.toString();
  return text ? `${path}?${text}` : path;
}

async function toError(response: Response): Promise<ApiError> {
  const body: unknown = await response.json().catch(() => null);
  const error = (body as { error?: Record<string, unknown> } | null)?.error;
  if (!error) return new ApiError("HTTP_ERROR", `The server answered with status ${response.status}`, response.status);
  const details = error.details;
  const fields = Array.isArray(details)
    ? details.flatMap((d: { field?: string; message?: string }) => (d?.field ? [`${d.field}: ${d.message}`] : []))
    : [];
  const message = [String(error.message), ...fields].join(". ");
  return new ApiError(String(error.code), message, response.status, details, error.correlation_id as string | null);
}

/** Parse complete server-sent events from a buffer and return what is left over. */
export function parseSse(buffer: string): { events: { event: string; data: string }[]; rest: string } {
  const blocks = buffer.split("\n\n");
  const rest = blocks.pop() ?? "";
  const events = blocks.flatMap((block) => {
    let event = "message";
    const data: string[] = [];
    for (const line of block.split("\n")) {
      if (line.startsWith("event: ")) event = line.slice(7);
      else if (line.startsWith("data: ")) data.push(line.slice(6));
    }
    return data.length ? [{ event, data: data.join("\n") }] : [];
  });
  return { events, rest };
}

export interface ClientOptions {
  baseUrl: string;
  getToken: () => Promise<string | null>;
  onUnauthenticated?: () => void;
}

export class ApiClient {
  private readonly options: ClientOptions;

  constructor(options: ClientOptions) {
    this.options = options;
  }

  private async send(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<Response> {
    const token = await this.options.getToken();
    const headers: Record<string, string> = {};
    if (token) headers.Authorization = `Bearer ${token}`;
    const isForm = typeof FormData !== "undefined" && body instanceof FormData;
    if (body !== undefined && !isForm) headers["Content-Type"] = "application/json";
    let response: Response;
    try {
      response = await fetch(`${this.options.baseUrl}/api/v1${path}`, {
        method,
        headers,
        body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body),
        signal,
      });
    } catch (error) {
      if (signal?.aborted) throw error;
      throw new ApiError("NETWORK_ERROR", "Can't reach the PineFlow API. Check that it is running.", 0);
    }
    if (response.ok) return response;
    if (response.status === 401) this.options.onUnauthenticated?.();
    throw await toError(response);
  }

  private async json<T>(method: string, path: string, body?: unknown, signal?: AbortSignal): Promise<T> {
    const response = await this.send(method, path, body, signal);
    return (response.status === 204 ? undefined : await response.json()) as T;
  }

  get<T>(path: string, query?: Query, signal?: AbortSignal): Promise<T> {
    return this.json<T>("GET", withQuery(path, query), undefined, signal);
  }
  post<T = void>(path: string, body?: unknown): Promise<T> {
    return this.json<T>("POST", path, body);
  }
  put<T>(path: string, body: unknown): Promise<T> {
    return this.json<T>("PUT", path, body);
  }
  patch<T>(path: string, body: unknown): Promise<T> {
    return this.json<T>("PATCH", path, body);
  }

  /** Stream an assistant reply. Resolves with the saved message. */
  async chat(conversationId: string, message: string, onDelta: (text: string) => void): Promise<ChatMessage> {
    const response = await this.send("POST", "/ai/chat", { conversation_id: conversationId, message });
    const reader = response.body?.getReader();
    if (!reader) throw new ApiError("STREAM_ERROR", "The reply could not be read", response.status);
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { done, value } = await reader.read();
      if (done) break;
      const parsed = parseSse(buffer + decoder.decode(value, { stream: true }));
      buffer = parsed.rest;
      for (const { event, data } of parsed.events) {
        const payload = JSON.parse(data);
        if (event === "delta") onDelta(payload.text);
        else if (event === "done") return payload as ChatMessage;
        else if (event === "error") throw new ApiError(payload.code, payload.message, 502);
      }
    }
    throw new ApiError("STREAM_ENDED", "The reply was interrupted. Try again.", 502);
  }
}
