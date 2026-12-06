// New password from a reset link. The token came from ?reset= and was moved out of the
// address bar by the start page.

const token = sessionStorage.getItem("resetToken");
if (!token) location.replace("/");

document.getElementById("form-reset").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("[type=submit]");
  const body = { password: form.password.value, repeat: form.repeat.value };
  form.reset();                     // like clear_on_submit in the original
  button.disabled = true;
  const result = await apiRequest("PUT", `/password-resets/${encodeURIComponent(token)}`, body);
  button.disabled = false;
  if (result.ok) {
    sessionStorage.removeItem("resetToken");
    setNotice("success", "Your password was changed. Log in with the new password and your second factor.");
    location.assign("/");
  } else {
    showAlert(document.getElementById("reset-alert"), "error", result.detail);
  }
});

document.getElementById("back").addEventListener("click", () => {
  sessionStorage.removeItem("resetToken");
  location.assign("/");
});
