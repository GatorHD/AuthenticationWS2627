// Logged-in page: only reachable after both factors.

(async () => {
  const result = await apiGet("/me");
  if (!result.ok) {
    location.replace("/");
    return;
  }
  document.getElementById("account-email").textContent = result.data.email;
})();

document.getElementById("logout").addEventListener("click", async () => {
  await apiPost("/auth/logout");
  location.assign("/");
});
