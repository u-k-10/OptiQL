export const API_BASE_URL = (
  import.meta.env["VITE_API_BASE_URL"] ||
  (typeof window !== "undefined" && (window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1")
    ? `http://${window.location.hostname}:8000/api/v1`
    : "/api/v1")
).trim();

export class ApiClientError extends Error {
  status: number;
  details?: any;

  constructor(message: string, status: number, details?: any) {
    super(message);
    this.name = "ApiClientError";
    this.status = status;
    this.details = details;
  }
}

export function formatErrorMessage(status: number, data: any): string {
  if (data?.detail) {
    if (typeof data.detail === "string") {
      return data.detail;
    }
    if (Array.isArray(data.detail)) {
      return data.detail.map((d: any) => d.msg || JSON.stringify(d)).join("; ");
    }
    if (data.detail.message) {
      return data.detail.message;
    }
  }
  if (data?.message) {
    return data.message;
  }

  switch (status) {
    case 400:
      return "Bad request. Please verify your SQL input syntax and parameters.";
    case 401:
      return "Authentication required. Please sign in to continue.";
    case 403:
      return "Permission denied. You do not have access to this resource.";
    case 404:
      return "Requested resource not found.";
    case 409:
      return "A conflict occurred with the existing record.";
    case 422:
      return "SQL syntax or input validation failed. Please check statement structure.";
    case 429:
      return "Rate limit exceeded. Too many requests, please wait a moment and try again.";
    case 500:
      return "Internal server error in the SQL optimizer engine. Please try again later.";
    case 503:
      return "Optimizer service temporarily unavailable.";
    default:
      return `Request failed with status code ${status}.`;
  }
}

export async function request<T>(
  endpoint: string,
  options: RequestInit = {}
): Promise<T> {
  const url = endpoint.startsWith("http")
    ? endpoint
    : `${API_BASE_URL.replace(/\/$/, "")}/${endpoint.replace(/^\//, "")}`;

  const headers = new Headers(options.headers || {});
  
  if (!headers.has("Content-Type") && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  if (typeof window !== "undefined") {
    const token = localStorage.getItem("optiql_token");
    if (token && !headers.has("Authorization")) {
      headers.set("Authorization", `Bearer ${token}`);
    }
  }

  try {
    const response = await fetch(url, {
      ...options,
      headers,
    });

    if (!response.ok) {
      let errorData: any = null;
      try {
        errorData = await response.json();
      } catch {
        errorData = { message: await response.text() };
      }
      const message = formatErrorMessage(response.status, errorData);
      throw new ApiClientError(message, response.status, errorData);
    }

    if (response.status === 204) {
      return {} as T;
    }

    return (await response.json()) as T;
  } catch (err: any) {
    if (err instanceof ApiClientError) {
      throw err;
    }
    if (err.name === "TypeError" && err.message.includes("fetch")) {
      throw new ApiClientError(
        "Cannot connect to the AI SQL Optimizer backend. Please ensure the server is running on port 8000.",
        0
      );
    }
    throw new ApiClientError(err.message || "Network request failed", 0);
  }
}
