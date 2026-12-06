// Forgotten password: request a reset link. The answer is the same for every address.

document.getElementById("form-forgot").addEventListener("submit", async (event) => {
  event.preventDefault();
  const form = event.currentTarget;
  const button = form.querySelector("[type=submit]");
  const email = form.email.value;
  form.reset();                     // like clear_on_submit in the original
  button.disabled = true;
  const result = await apiPost("/password-resets", { email });
  button.disabled = false;
  const minutes = result.data?.valid_minutes ?? 30;
  showAlert(document.getElementById("forgot-alert"), result.ok ? "success" : "error", result.ok
    ? `If an account exists for this address, we have sent a link. It is valid for ${minutes} minutes and works once.`
    : result.detail);
});

document.getElementById("back").addEventListener("click", () => location.assign("/"));
