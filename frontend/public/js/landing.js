// Start page: registration and the confirmation link from the mail (?verify=<token>).

const REGISTERED = "Thank you. We have sent a mail to this address. "
  + "Open the link in it to confirm your account, then log in.";

// Reset link (?reset=<token>): keep the token out of the address bar and the history.
const params = new URLSearchParams(location.search);
if (params.has("reset")) {
  sessionStorage.setItem("resetToken", params.get("reset"));
  location.replace("/reset-password");
}

// One-time message from another page (lockout, password changed)
const notice = sessionStorage.getItem("notice");
if (notice) {
  sessionStorage.removeItem("notice");
  const [kind, text] = JSON.parse(notice);
  showAlert(document.getElementById("notice"), kind, text);
}

document.querySelector(".forgot").addEventListener("click", () => location.assign("/forgot"));

// Confirmation link: take the token out of the address bar at once, then redeem it.
(async () => {
  const token = params.get("verify");
  if (token === null) return;
  history.replaceState(null, "", location.pathname);
  const result = await apiPost("/users/verify", { token });
  showAlert(document.getElementById("notice"), result.ok ? "success" : "error",
    result.ok ? "Your email address is confirmed. You can log in now." : result.detail);
})();

document.getElementById("form-register").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const slot = document.getElementById("register-alert");
  const button = form.querySelector("[type=submit]");
  button.disabled = true;
  const result = await apiPost("/users", {
    email: form.email.value,
    password: form.password.value,
    repeat: form.repeat.value,
  });
  button.disabled = false;
  if (result.ok) {
    form.reset();               // like clear_on_submit in the original
    showAlert(slot, "success", REGISTERED);
  } else {
    showAlert(slot, "error", result.detail);
  }
});

// Login, step 1: the password. On success the backend sets the session cookie
// (state mfa_pending) and the second-factor page takes over.
document.getElementById("form-login").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const slot = document.getElementById("login-alert");
  const button = form.querySelector("[type=submit]");
  button.disabled = true;
  const result = await apiPost("/auth/login", { email: form.email.value, password: form.password.value });
  button.disabled = false;
  if (result.ok) {
    location.assign("/second-factor");
    return;
  }
  // 403: password correct but address not confirmed yet (a warning, as in the original)
  showAlert(slot, result.status === 403 ? "warning" : "error", result.detail);
});
