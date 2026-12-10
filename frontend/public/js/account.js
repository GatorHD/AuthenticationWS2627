// Logged-in page: only reachable after both factors.

const METHOD_NAMES = { mail: "Email code", app: "Authenticator app" };

// A table like st.table: index column 0, 1, 2 ... and one column per key.
function addTable(title, columns, rows) {
  const box = document.getElementById("tables");
  const heading = document.createElement("h3");
  heading.className = "subheader";
  heading.textContent = title;
  const table = document.createElement("table");
  table.className = "data-table";
  const head = table.createTHead().insertRow();
  [" ", ...columns.map(([label]) => label)].forEach((label) => {
    const th = document.createElement("th");
    th.textContent = label;
    head.append(th);
  });
  const body = table.createTBody();
  if (rows.length === 0) {
    const cell = body.insertRow().insertCell();
    cell.colSpan = columns.length + 1;
    cell.className = "empty";
    cell.textContent = "No entries yet.";
  }
  rows.forEach((row, i) => {
    const tr = body.insertRow();
    const index = tr.insertCell();
    index.className = "index";
    index.textContent = i;
    columns.forEach(([, value]) => { tr.insertCell().textContent = value(row); });
  });
  const wrap = document.createElement("div");
  wrap.className = "table-wrap";
  wrap.append(table);
  box.append(heading, wrap);
}

const LOGIN_COLUMNS = [["Time (UTC)", (r) => r.time], ["Account", (r) => r.account], ["Second factor", (r) => ({ Mail: "Email code", App: "Authenticator app" }[r.method] || r.method)]];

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

  if (me.role === "admin") {
    const [users, logins] = await Promise.all([apiGet("/admin/users"), apiGet("/admin/logins")]);
    addTable("Admin: all users", [["Email", (u) => u.email], ["Admin", (u) => (u.admin ? "yes" : "")],
      ["Created (UTC)", (u) => u.created], ["Last login (UTC)", (u) => u.last_login || "never"]], users.data || []);
    addTable("Admin: all logins", LOGIN_COLUMNS, logins.data || []);
  } else {
    const logins = await apiGet("/me/logins");
    addTable("Your logins", LOGIN_COLUMNS, logins.data || []);
  }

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
