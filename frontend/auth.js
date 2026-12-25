(() => {
  "use strict";

  const errorBox = document.getElementById("auth-error");

  function showError(msg) {
    if (!errorBox) return;
    errorBox.textContent = msg;
    errorBox.hidden = false;
  }

  function clearError() {
    if (!errorBox) return;
    errorBox.textContent = "";
    errorBox.hidden = true;
  }

  // Login Form
  const loginForm = document.getElementById("login-form");
  if (loginForm) {
    loginForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      clearError();
      const email = document.getElementById("login-email").value.trim();
      const password = document.getElementById("login-password").value;
      const btn = document.getElementById("login-submit");

      if (!email || !password) {
        showError("Please enter both your email and password.");
        return;
      }

      btn.disabled = true;
      btn.textContent = "Signing in...";
      try {
        const resp = await fetch("/api/auth/login", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ email, password }),
        });
        const data = await resp.json();
        if (!resp.ok) {
          throw new Error(data.detail || "Invalid email or password.");
        }
        window.location.href = data.redirect || "/dashboard";
      } catch (err) {
        showError(err.message || "Unable to sign in.");
        btn.disabled = false;
        btn.textContent = "Sign In";
      }
    });
  }

  // Signup Form
  const signupForm = document.getElementById("signup-form");
  if (signupForm) {
    signupForm.addEventListener("submit", async (e) => {
      e.preventDefault();
      clearError();
      const full_name = document.getElementById("signup-name").value.trim();
      const orgEl = document.getElementById("signup-org");
      const organisation = orgEl ? orgEl.value.trim() : "Allianz";
      const inviteEl = document.getElementById("signup-invite");
      const invite_code = inviteEl ? inviteEl.value.trim() : "";
      const email = document.getElementById("signup-email").value.trim();
      const password = document.getElementById("signup-password").value;
      const confirm = document.getElementById("signup-confirm").value;
      const btn = document.getElementById("signup-submit");

      if (full_name.length < 2) {
        showError("Please enter your full name.");
        return;
      }
      if (!email) {
        showError("Please enter a valid email address.");
        return;
      }
      if (password.length < 6) {
        showError("Password must be at least 6 characters.");
        return;
      }
      if (password !== confirm) {
        showError("Passwords do not match.");
        return;
      }

      btn.disabled = true;
      btn.textContent = "Creating account...";
      try {
        const resp = await fetch("/api/auth/signup", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            full_name,
            organisation,
            email,
            password,
            invite_code: invite_code || null,
          }),
        });
        const data = await resp.json();
        if (!resp.ok) {
          throw new Error(data.detail || "Could not create account.");
        }
        window.location.href = data.redirect || "/dashboard";
      } catch (err) {
        showError(err.message || "Unable to create account.");
        btn.disabled = false;
        btn.textContent = "Create Account";
      }
    });
  }

  // One-click Try Demo button
  document.querySelectorAll(".try-demo-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      clearError();
      const origText = btn.textContent;
      btn.disabled = true;
      btn.textContent = "Opening demo...";
      try {
        const resp = await fetch("/api/auth/demo", { method: "POST" });
        const data = await resp.json();
        if (!resp.ok) {
          throw new Error(data.detail || "Unable to start demo session.");
        }
        window.location.href = data.redirect || "/dashboard";
      } catch (err) {
        showError(err.message || "Unable to start demo session.");
        btn.disabled = false;
        btn.textContent = origText;
      }
    });
  });
})();
