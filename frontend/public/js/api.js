// Thin client for the REST API behind the nginx gateway (same origin, so no CORS).
// Errors come as application/problem+json; `detail` is the text to show.

const UNREACHABLE = "The service is not reachable right now. Please try again in a moment.";

async function apiPost(path, body) {
  let response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: JSON.stringify(body),
    });
  } catch {
    return { ok: false, status: 0, detail: UNREACHABLE };
  }
  const isJson = (response.headers.get("content-type") || "").includes("json");
  const data = isJson ? await response.json().catch(() => ({})) : {};
  const detail = data.detail || (response.ok ? "" : UNREACHABLE);
  return { ok: response.ok, status: response.status, data, detail };
}
