// Second-factor page: only reachable with a login in state mfa_pending.

const NO_APP = "No authenticator app is set up for this account yet. "
  + "Log in with a code by email, then choose 'Set up authenticator app'.";
let hasApp = false;

(async () => {
  const result = await apiGet("/auth/login");
  if (!result.ok) {
    location.replace("/");          // no login in progress (or it expired)
    return;
  }
  hasApp = result.data.methods.includes("app");
  document.getElementById("account-email").textContent = result.data.email;
  document.getElementById("caption-app").textContent = hasApp
    ? "Code from your authenticator app, e.g. Ente Auth"
    : "Not set up yet: log in with a code by email once, then set up the app";
  // Preselect the app if it is set up, otherwise mail (as in the original)
  document.querySelector(`input[name=method][value=${hasApp ? "app" : "mail"}]`).checked = true;
})();

document.getElementById("continue").addEventListener("click", async (event) => {
  const button = event.currentTarget;   // currentTarget is null again after the first await
  const slot = document.getElementById("choice-alert");
  const method = document.querySelector("input[name=method]:checked").value;
  if (method === "app") {
    if (hasApp) location.assign("/app-code");
    else showAlert(slot, "warning", NO_APP);
    return;
  }
  button.disabled = true;
  const result = await apiPost("/auth/login/mail-code");
  button.disabled = false;
  if (result.ok) location.assign("/mail-code");
  else showAlert(slot, "error", result.detail);
});

document.getElementById("cancel").addEventListener("click", async () => {
  await apiPost("/auth/logout");
  location.assign("/");
});
