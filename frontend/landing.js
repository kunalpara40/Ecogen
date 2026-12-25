(() => {
  "use strict";

  const navbar = document.getElementById("navbar");
  const mobileBtn = document.getElementById("mobile-menu-btn");
  const mobileNav = document.getElementById("mobile-nav");

  // Sticky navbar subtle border on scroll
  const onScroll = () => {
    navbar.classList.toggle("scrolled", window.scrollY > 8);
  };
  window.addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  // Mobile menu toggle
  if (mobileBtn && mobileNav) {
    mobileBtn.addEventListener("click", () => {
      const isHidden = mobileNav.hidden;
      mobileNav.hidden = !isHidden;
      mobileBtn.setAttribute("aria-expanded", String(isHidden));
    });
    mobileNav.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => {
        mobileNav.hidden = true;
        mobileBtn.setAttribute("aria-expanded", "false");
      });
    });
  }

  // Load real workspace summary metrics honestly (never fabricate live numbers)
  async function loadWorkspaceSnapshot() {
    const badge = document.getElementById("landing-data-badge");
    const reqEl = document.getElementById("lm-requests");
    const reqNote = document.getElementById("lm-requests-note");
    const engEl = document.getElementById("lm-energy");
    const carbEl = document.getElementById("lm-carbon");
    const savedEl = document.getElementById("lm-saved");
    const savedNote = document.getElementById("lm-saved-note");

    try {
      const resp = await fetch("/api/analytics/summary");
      if (!resp.ok) throw new Error("Summary unavailable");
      const data = await resp.json();
      const total = Number(data.total_requests || 0);

      if (total === 0) {
        badge.textContent = "No requests recorded yet";
        badge.className = "tag tag-neutral";
        reqEl.textContent = "0";
        reqNote.textContent = "Run a query in Dashboard to start tracking";
        engEl.textContent = "—";
        carbEl.textContent = "—";
        savedEl.textContent = "—";
        savedNote.textContent = "Available after first routed request";
        return;
      }

      badge.textContent = "Live workspace summary (estimated)";
      badge.className = "tag tag-est";
      reqEl.textContent = total.toLocaleString();
      reqNote.textContent = `${data.successful_requests || 0} succeeded · ${data.failed_requests || 0} failed`;
      engEl.textContent =
        data.total_energy_kwh != null ? `${Number(data.total_energy_kwh).toFixed(6)} kWh` : "Unavailable";
      carbEl.textContent =
        data.total_carbon_kg_co2e != null ? `${Number(data.total_carbon_kg_co2e).toFixed(6)} kg` : "Unavailable";
      savedEl.textContent =
        data.carbon_saved_kg_co2e != null ? `${Number(data.carbon_saved_kg_co2e).toFixed(6)} kg` : "Unavailable";
      savedNote.textContent =
        data.carbon_saved_pct != null
          ? `${data.carbon_saved_pct.toFixed(1)}% estimated reduction vs. ${data.baseline_model}`
          : `vs. ${data.baseline_model || "baseline model"}`;
    } catch {
      badge.textContent = "Workspace metrics unavailable";
      badge.className = "tag tag-neutral";
    }
  }

  // One-click Try Demo handler (for reviewers / HR without creating an account)
  document.querySelectorAll(".try-demo-btn").forEach((btn) => {
    btn.addEventListener("click", async () => {
      const orig = btn.textContent;
      btn.disabled = true;
      btn.textContent = "Opening demo...";
      try {
        const resp = await fetch("/api/auth/demo", { method: "POST" });
        const data = await resp.json();
        window.location.href = (resp.ok && data.redirect) ? data.redirect : "/dashboard";
      } catch {
        window.location.href = "/dashboard";
      } finally {
        btn.disabled = false;
        btn.textContent = orig;
      }
    });
  });

  loadWorkspaceSnapshot();
})();
