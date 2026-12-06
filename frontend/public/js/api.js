// Thin client for the REST API behind the nginx gateway (same origin, so no CORS).
// Errors come as application/problem+json; `detail` is the text to show.

const UNREACHABLE = "The service is not reachable right now. Please try again in a moment.";

async function apiRequest(method, path, body) {
  let response;
  try {
    response = await fetch(`/api/v1${path}`, {
      method,
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      credentials: "same-origin",
      body: body === undefined ? undefined : JSON.stringify(body),
    });
  } catch {
    return { ok: false, status: 0, detail: UNREACHABLE };
  }
  showInstance(response.headers.get("X-Instance"));
  const isJson = (response.headers.get("content-type") || "").includes("json");
  const data = isJson ? await response.json().catch(() => ({})) : {};
  const detail = data.detail || (response.ok ? "" : UNREACHABLE);
  return { ok: response.ok, status: response.status, data, detail };
}

const apiPost = (path, body = {}) => apiRequest("POST", path, body);

// GET is idempotent, so it may safely be sent twice: if the gateway could not reach a
// backend instance (e.g. one just failed), try once more after a short pause.
async function apiGet(path) {
  const first = await apiRequest("GET", path);
  if (first.status !== 0 && first.status < 502) return first;
  await new Promise((resolve) => setTimeout(resolve, 300));
  return apiRequest("GET", path);
}

// Small note in the corner: which backend instance answered the last API call.
// With several instances behind the gateway it changes from request to request.
function showInstance(instance) {
  if (!instance) return;
  let badge = document.getElementById("instance");
  if (!badge) {
    badge = document.createElement("div");
    badge.id = "instance";
    badge.className = "instance-badge";
    badge.setAttribute("aria-hidden", "true");
    document.body.append(badge);
  }
  badge.textContent = `backend ${instance.slice(0, 12)}`;
}
