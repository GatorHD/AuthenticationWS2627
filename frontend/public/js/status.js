// Live system status in the top bar, read from the readiness endpoint every 5 seconds.
// It shows what the demo is about: stop the database or a backend and the bar changes.

function setStatus(id, text, up) {
  const el = document.getElementById(id);
  if (!el) return;
  el.textContent = text;
  el.dataset.state = up ? "up" : "down";
  // Architecture page: the boxes of the diagram follow the same status
  document.querySelectorAll(`[data-status-for="${id}"]`).forEach((n) => n.classList.toggle("is-down", !up));
}

async function pollStatus() {
  let response;
  try {
    response = await fetch("/api/ready", { cache: "no-store", credentials: "same-origin" });
  } catch {
    ["st-gateway", "st-backend", "st-db", "st-queue"].forEach((id) => setStatus(id, "down", false));
    return;
  }
  setStatus("st-gateway", "up", true);
  const data = await response.json().catch(() => ({}));
  const backendAnswered = "database" in data;     // the gateway's own 502/503 page has no such field
  setStatus("st-backend", backendAnswered ? "up" : "down", backendAnswered);
  if (!backendAnswered) {
    setStatus("st-db", "unknown", false);
    setStatus("st-queue", "unknown", false);
    return;
  }
  setStatus("st-db", data.database === "ok" ? "up" : "down", data.database === "ok");
  setStatus("st-queue", data.mail_queue === "ok" ? "up" : "down", data.mail_queue === "ok");
  // Before the first own API call, show who answered the status check.
  const trace = document.getElementById("trace-instance");
  if (trace && trace.textContent === "–") {
    showInstance(response.headers.get("X-Instance"), response.headers.get("X-Request-ID"));
  }
}

pollStatus();
setInterval(pollStatus, 5000);
