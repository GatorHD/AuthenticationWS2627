// Logged-in page: only reachable after both factors.

const METHOD_NAMES = { mail: "Mail", app: "App" };

(async () => {
  const result = await apiGet("/me");
  if (!result.ok) {
    location.replace("/");
    return;
  }
  const me = result.data;
  document.getElementById("account-email").textContent = me.email;
  document.getElementById("tile-method").textContent = METHOD_NAMES[me.mfa_method] || me.mfa_method;
  document.getElementById("tile-logins").textContent = me.login_count;
  document.getElementById("tile-role").textContent = me.role === "admin" ? "Admin" : "User";
  document.getElementById(me.has_app ? "app-active" : "app-setup").hidden = false;

  // One-time message from the setup page (like state.flash in the original)
  const flash = sessionStorage.getItem("flash");
  if (flash) {
    sessionStorage.removeItem("flash");
    showAlert(document.getElementById("flash"), "success", flash);
  }
})();

document.getElementById("setup").addEventListener("click", () => location.assign("/totp-setup"));

document.getElementById("logout").addEventListener("click", async () => {
  await apiPost("/auth/logout");
  location.assign("/");
});
