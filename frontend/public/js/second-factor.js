// Second-factor page: only reachable with a login in state mfa_pending.

(async () => {
  const result = await apiGet("/auth/login");
  if (!result.ok) {
    location.replace("/");          // no login in progress (or it expired)
    return;
  }
  document.getElementById("account-email").textContent = result.data.email;
})();

document.getElementById("cancel").addEventListener("click", async () => {
  await apiPost("/auth/logout");
  location.assign("/");
});
