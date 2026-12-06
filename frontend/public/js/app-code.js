// App-code page: second factor with the code from the authenticator app.

(async () => {
  const result = await apiGet("/auth/login");
  if (!result.ok) {
    location.replace("/");
    return;
  }
  document.getElementById("account-email").textContent = result.data.email;
})();

const input = document.getElementById("code");
const counter = document.getElementById("counter");
input.addEventListener("input", () => { counter.textContent = `${input.value.length}/6`; });

document.getElementById("form-code").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.currentTarget.querySelector("[type=submit]");
  const code = input.value;
  input.value = "";                 // like clear_on_submit in the original
  counter.textContent = "0/6";
  button.disabled = true;
  const result = await apiPost("/auth/login/verify", { method: "app", code });
  button.disabled = false;
  if (result.ok) {
    location.assign("/account");
  } else if (result.status === 423) {   // locked: the login was ended, back to the start page
    setNotice("error", result.detail);
    location.assign("/");
  } else {
    showAlert(document.getElementById("verify-alert"), "error", result.detail);
  }
});

document.getElementById("cancel").addEventListener("click", async () => {
  await apiPost("/auth/logout");
  location.assign("/");
});
