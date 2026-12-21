document.getElementById("loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const msg = document.getElementById("msg"), btn = document.getElementById("submitBtn");
  const username = document.getElementById("username").value.trim(), password = document.getElementById("password").value;
  if (!username || !password) return showAlert(msg, "Enter both username and password.");
  btn.disabled = true; btn.textContent = "Signing in...";
  try { await api("/api/auth/login", { method: "POST", json: { username, password } }); location.href = "dashboard.html"; }
  catch (err) { showAlert(msg, err.message); btn.disabled = false; btn.textContent = "Sign in"; }
});
