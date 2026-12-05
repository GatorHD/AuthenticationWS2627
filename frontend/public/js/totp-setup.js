// Setting up the authenticator app (only reachable after both factors).

let secret = "";

(async () => {
  const result = await apiPost("/me/totp");
  if (result.status === 401) { location.replace("/"); return; }
  if (!result.ok) { location.replace("/account"); return; }   // e.g. already active (409)
  secret = result.data.secret;
  document.getElementById("qr").src = result.data.qr_code;
  document.getElementById("secret").textContent = secret.match(/.{1,4}/g).join(" ");
})();

document.getElementById("copy").addEventListener("click", () => navigator.clipboard?.writeText(secret));

const input = document.getElementById("code");
const counter = document.getElementById("counter");
input.addEventListener("input", () => { counter.textContent = `${input.value.length}/6`; });

document.getElementById("form-confirm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.currentTarget.querySelector("[type=submit]");
  const code = input.value;
  input.value = "";
  counter.textContent = "0/6";
  button.disabled = true;
  const result = await apiPost("/me/totp/confirm", { code });
  button.disabled = false;
  if (result.ok) {
    sessionStorage.setItem("flash", "Authenticator app activated. Next time you can log in with App.");
    location.assign("/account");
  } else {
    showAlert(document.getElementById("confirm-alert"), "error", result.detail);
  }
});

document.getElementById("cancel").addEventListener("click", () => location.assign("/account"));
