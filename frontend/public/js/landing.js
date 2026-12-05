// Start page: registration and the confirmation link from the mail (?verify=<token>).

const REGISTERED = "Thank you. We have sent a mail to this address. "
  + "Open the link in it to confirm your account, then log in.";

// Confirmation link: take the token out of the address bar at once, then redeem it.
(async () => {
  const params = new URLSearchParams(location.search);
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

// Login follows in v0.5.0.
document.getElementById("form-login").addEventListener("submit", (event) => event.preventDefault());
