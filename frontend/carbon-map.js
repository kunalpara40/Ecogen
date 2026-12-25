(() => {
  "use strict";

  const $ = (id) => document.getElementById(id);

  let mapRegions = [];
  let selectedZone = null;
  let googleMap = null;
  let googleMarkers = [];
  let googleScriptLoading = false;
  let googleMapsLoaded = false;

  const LEVEL_COLORS = {
    low: "#176B4D",
    medium: "#D97706",
    high: "#DC2626",
    unavailable: "#9CA3AF",
  };

  function escapeHtml(text) {
    const div = document.createElement("div");
    div.textContent = text == null ? "" : String(text);
    return div.innerHTML;
  }

  function fmtNum(val, decimals = 2, suffix = "") {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return "Unavailable";
    return `${Number(val).toFixed(decimals)}${suffix}`;
  }

  function levelBadgeClass(level) {
    if (level === "low") return "tag-ok";
    if (level === "medium") return "tag-warn";
    if (level === "high") return "tag-err";
    return "tag-neutral";
  }

  function populateRegionDropdowns(regions) {
    const dropdown = $("cmap-region-dropdown");
    const chatSel = $("region-select");
    const cmpA = $("cmp-zone-a");
    const cmpB = $("cmp-zone-b");
    const cmpC = $("cmp-zone-c");

    const optionsHtml = regions
      .map((r) => `<option value="${escapeHtml(r.zone)}">${escapeHtml(r.name)} (${escapeHtml(r.zone)})</option>`)
      .join("");

    dropdown.innerHTML = `<option value="">Select a region...</option>${optionsHtml}`;
    if (chatSel) {
      const currentVal = chatSel.value;
      chatSel.innerHTML = `<option value="">Region: Global Default</option>${optionsHtml}`;
      if (currentVal) chatSel.value = currentVal;
    }
    cmpA.innerHTML = optionsHtml;
    cmpB.innerHTML = optionsHtml;
    cmpC.innerHTML = `<option value="">None</option>${optionsHtml}`;

    if (regions.length >= 2) {
      cmpA.value = regions.find((r) => r.zone === "FR")?.zone || regions[0].zone;
      cmpB.value = regions.find((r) => r.zone === "DE")?.zone || regions[1].zone;
      if (regions.find((r) => r.zone === "IN-NO")) cmpC.value = "IN-NO";
    }
  }

  function loadGoogleMapsScript(apiKey) {
    return new Promise((resolve, reject) => {
      if (googleMapsLoaded && window.google?.maps) {
        resolve();
        return;
      }
      if (googleScriptLoading) {
        const wait = setInterval(() => {
          if (window.google?.maps) {
            clearInterval(wait);
            resolve();
          }
        }, 120);
        return;
      }
      googleScriptLoading = true;
      const script = document.createElement("script");
      script.src = `https://maps.googleapis.com/maps/api/js?key=${encodeURIComponent(apiKey)}`;
      script.async = true;
      script.defer = true;
      script.onload = () => {
        googleMapsLoaded = true;
        googleScriptLoading = false;
        resolve();
      };
      script.onerror = () => {
        googleScriptLoading = false;
        reject(new Error("Failed to load Google Maps JavaScript API."));
      };
      document.head.appendChild(script);
    });
  }

  function renderGoogleMapMarkers(regions) {
    if (!googleMap || !window.google?.maps) return;
    googleMarkers.forEach((m) => m.setMap(null));
    googleMarkers = [];

    regions.forEach((r) => {
      const color = LEVEL_COLORS[r.level] || LEVEL_COLORS.unavailable;
      const marker = new window.google.maps.Marker({
        position: { lat: r.lat, lng: r.lng },
        map: googleMap,
        title: `${r.name} (${r.zone}) — ${
          r.carbon_intensity_gco2_kwh != null ? `${r.carbon_intensity_gco2_kwh} gCO₂e/kWh` : "Unavailable"
        }`,
        icon: {
          path: window.google.maps.SymbolPath.CIRCLE,
          fillColor: color,
          fillOpacity: 0.9,
          strokeColor: "#ffffff",
          strokeWeight: 2,
          scale: selectedZone === r.zone ? 12 : 9,
        },
      });
      marker.addListener("click", () => selectRegion(r.zone));
      googleMarkers.push(marker);
    });
  }

  function renderFallbackGrid(regions) {
    const grid = $("cmap-fallback-grid");
    grid.hidden = false;
    $("google-map").hidden = true;
    grid.innerHTML = regions
      .map(
        (r) => `
      <button type="button" class="region-tile ${selectedZone === r.zone ? "active" : ""}" data-zone="${escapeHtml(r.zone)}">
        <div class="region-tile-top">
          <strong>${escapeHtml(r.name)}</strong>
          <span class="legend-dot ${escapeHtml(r.level)}"></span>
        </div>
        <div class="region-tile-meta">
          <code>${escapeHtml(r.zone)}</code> ·
          ${r.carbon_intensity_gco2_kwh != null ? `${fmtNum(r.carbon_intensity_gco2_kwh, 1)} gCO₂e/kWh` : "Unavailable"}
        </div>
        <div class="region-tile-status">${escapeHtml(r.status)}</div>
      </button>`
      )
      .join("");

    grid.querySelectorAll(".region-tile").forEach((btn) => {
      btn.addEventListener("click", () => selectRegion(btn.dataset.zone));
    });
  }

  function renderDetailsPanel(region) {
    if (!region) return;
    selectedZone = region.zone;
    $("cmap-region-dropdown").value = region.zone;
    $("cmap-det-name").textContent = region.name;
    $("cmap-det-zone").textContent = region.zone;
    $("cmap-det-value").textContent =
      region.carbon_intensity_gco2_kwh != null ? fmtNum(region.carbon_intensity_gco2_kwh, 1) : "Unavailable";
    $("cmap-det-level").textContent = region.level;
    $("cmap-det-level").className = `tag ${levelBadgeClass(region.level)}`;
    $("cmap-det-status").textContent = region.stale
      ? "Stale Cache"
      : region.is_live
      ? "Live"
      : region.status;
    $("cmap-det-source").textContent = region.source || "Unavailable";
    $("cmap-det-updated").textContent = region.data_timestamp
      ? String(region.data_timestamp).replace("T", " ").slice(0, 19)
      : region.fetched_at
      ? String(region.fetched_at).replace("T", " ").slice(0, 19)
      : "Unavailable";
    $("cmap-det-error").textContent = region.error_message || "";
    $("cmap-use-in-chat-btn").disabled = false;

    if (googleMap) renderGoogleMapMarkers(getFilteredRegions());
    else renderFallbackGrid(getFilteredRegions());
  }

  async function selectRegion(zone) {
    if (!zone) return;
    try {
      const resp = await fetch(`/api/carbon-intensity/region/${encodeURIComponent(zone)}`);
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      const idx = mapRegions.findIndex((r) => r.zone === data.zone);
      if (idx >= 0) mapRegions[idx] = data;
      renderDetailsPanel(data);
      if (googleMap && window.google?.maps) {
        googleMap.panTo({ lat: data.lat, lng: data.lng });
      }
      await calculateEstimate();
    } catch {
      $("cmap-det-error").textContent = `Unable to fetch data for zone '${zone}'.`;
    }
  }

  async function calculateEstimate() {
    if (!selectedZone) return;
    const energy = Number($("cmap-energy-input").value);
    if (Number.isNaN(energy) || energy < 0) {
      $("cmap-est-result").textContent = "Enter a valid non-negative energy value in kWh.";
      return;
    }
    try {
      const resp = await fetch(
        `/api/carbon-intensity/estimate?zone=${encodeURIComponent(selectedZone)}&energy_kwh=${encodeURIComponent(energy)}`
      );
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);
      if (data.co2e_grams != null) {
        $("cmap-est-result").innerHTML = `
          <strong>${fmtNum(data.co2e_grams, 4, " g CO₂e")}</strong> (${fmtNum(data.co2e_kg, 6, " kg CO₂e")})<br/>
          <span class="muted">${energy} kWh × ${fmtNum(data.carbon_intensity_gco2_kwh, 1)} gCO₂e/kWh (${escapeHtml(data.source)}). Scenario estimate only.</span>`;
      } else {
        $("cmap-est-result").textContent =
          `Unavailable for ${data.zone}: live regional carbon-intensity data is not currently available.`;
      }
    } catch (err) {
      $("cmap-est-result").textContent = err.message || "Unable to calculate emissions.";
    }
  }

  function getFilteredRegions() {
    const q = ($("cmap-search").value || "").trim().toLowerCase();
    if (!q) return mapRegions;
    return mapRegions.filter(
      (r) =>
        r.name.toLowerCase().includes(q) ||
        r.country.toLowerCase().includes(q) ||
        r.zone.toLowerCase().includes(q) ||
        r.continent.toLowerCase().includes(q)
    );
  }

  async function loadMapData() {
    const notice = $("cmap-config-notice");
    const badge = $("cmap-source-badge");
    try {
      const resp = await fetch("/api/carbon-intensity/map");
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const data = await resp.json();
      mapRegions = data.regions || [];
      const sum = data.summary || {};

      populateRegionDropdowns(mapRegions);

      const notes = [];
      if (!sum.electricity_maps_configured) {
        notes.push(
          "ELECTRICITY_MAPS_API_KEY is not configured on the backend — regional values show 'unavailable' rather than invented live data."
        );
      }
      if (!sum.google_maps_configured) {
        notes.push(
          "GOOGLE_MAPS_API_KEY is not configured — showing the interactive regional tile selector fallback."
        );
      }
      if (notes.length) {
        notice.hidden = false;
        notice.textContent = notes.join(" ");
      } else {
        notice.hidden = true;
      }

      badge.textContent = sum.electricity_maps_configured
        ? `${sum.with_data}/${sum.total_regions} zones with data`
        : "Electricity Maps key needed";
      badge.className = `tag ${sum.electricity_maps_configured ? "tag-ok" : "tag-warn"}`;

      if (sum.google_maps_configured && data.google_maps_api_key) {
        try {
          await loadGoogleMapsScript(data.google_maps_api_key);
          $("google-map").hidden = false;
          $("cmap-fallback-grid").hidden = true;
          if (!googleMap) {
            googleMap = new window.google.maps.Map($("google-map"), {
              center: { lat: 30, lng: 10 },
              zoom: 2,
              mapTypeControl: false,
              streetViewControl: false,
              fullscreenControl: true,
            });
          }
          renderGoogleMapMarkers(getFilteredRegions());
        } catch {
          renderFallbackGrid(getFilteredRegions());
        }
      } else {
        renderFallbackGrid(getFilteredRegions());
      }

      const defaultZone = selectedZone || sum.default_execution_region || (mapRegions[0] && mapRegions[0].zone);
      if (defaultZone) {
        const match = mapRegions.find((r) => r.zone === defaultZone);
        if (match) renderDetailsPanel(match);
      }
    } catch {
      badge.textContent = "Error loading map data";
      badge.className = "tag tag-err";
    }
  }

  async function runComparison() {
    const zones = [$("cmp-zone-a").value, $("cmp-zone-b").value, $("cmp-zone-c").value].filter(Boolean);
    const energy = Number($("cmp-energy-input").value || 0.05);
    const tbody = $("cmp-tbody");
    const bars = $("cmp-bars");
    const sumEl = $("cmp-summary");

    try {
      const resp = await fetch(
        `/api/carbon-intensity/compare?zones=${encodeURIComponent(zones.join(","))}&energy_kwh=${encodeURIComponent(energy)}`
      );
      const data = await resp.json();
      if (!resp.ok) throw new Error(data.detail || `HTTP ${resp.status}`);

      const list = data.regions || [];
      const maxCi = Math.max(...list.map((r) => Number(r.carbon_intensity_gco2_kwh || 0)), 1);

      bars.innerHTML = list
        .map((r) => {
          const val = r.carbon_intensity_gco2_kwh;
          const pct = val != null ? Math.max(4, Math.round((val / maxCi) * 100)) : 0;
          return `
          <div class="bar-row">
            <div>${escapeHtml(r.zone)}</div>
            <div class="bar-track"><div class="bar-fill" style="width:${pct}%;background:${LEVEL_COLORS[r.level] || "#94a3b8"}"></div></div>
            <div style="text-align:right;font-family:var(--mono)">${val != null ? fmtNum(val, 0) : "—"}</div>
          </div>`;
        })
        .join("");

      tbody.innerHTML = list
        .map(
          (r) => `
        <tr>
          <td><code>${escapeHtml(r.zone)}</code></td>
          <td>${escapeHtml(r.name)}</td>
          <td>${fmtNum(r.carbon_intensity_gco2_kwh, 1)}</td>
          <td><span class="tag ${levelBadgeClass(r.level)}">${escapeHtml(r.level)}</span></td>
          <td>${fmtNum(r.estimated_co2e_grams, 4)}</td>
          <td>${escapeHtml(r.status)}</td>
          <td>${escapeHtml(r.source)}</td>
        </tr>`
        )
        .join("");

      if (data.comparison_summary) {
        const s = data.comparison_summary;
        sumEl.hidden = false;
        sumEl.innerHTML = `
          Lowest intensity: <strong>${escapeHtml(s.lowest_zone)}</strong> vs highest: <strong>${escapeHtml(s.highest_zone)}</strong> —
          difference of <strong>${fmtNum(s.intensity_difference_gco2_kwh, 1)} gCO₂e/kWh</strong>
          (<strong>${fmtNum(s.relative_difference_pct, 1)}%</strong> lower;
          <strong>${fmtNum(s.estimated_emissions_difference_grams, 4)} g CO₂e</strong> difference for ${energy} kWh).
          <br/><span class="muted">${escapeHtml(data.disclaimer)}</span>`;
      } else {
        sumEl.hidden = false;
        sumEl.textContent = "At least two selected regions need available carbon-intensity data to compute a relative difference.";
      }
    } catch (err) {
      sumEl.hidden = false;
      sumEl.textContent = err.message || "Comparison failed.";
    }
  }

  // Wire UI events
  $("cmap-search").addEventListener("input", () => {
    const filtered = getFilteredRegions();
    if (googleMap) renderGoogleMapMarkers(filtered);
    else renderFallbackGrid(filtered);
  });

  $("cmap-region-dropdown").addEventListener("change", (e) => {
    if (e.target.value) selectRegion(e.target.value);
  });

  $("cmap-refresh-btn").addEventListener("click", loadMapData);
  $("cmap-calc-btn").addEventListener("click", calculateEstimate);
  $("cmp-run-btn").addEventListener("click", runComparison);

  $("cmap-use-in-chat-btn").addEventListener("click", () => {
    if (!selectedZone) return;
    const chatSel = $("region-select");
    if (chatSel) {
      chatSel.value = selectedZone;
      // Switch to AI Gateway tab
      document.querySelector('.nav-btn[data-tab="gateway"]')?.click();
    }
  });

  // Load map data lazily when switching to Carbon Map, and populate chat region dropdown on startup
  document.querySelector('.nav-btn[data-tab="carbon-map"]')?.addEventListener("click", () => {
    if (!mapRegions.length) loadMapData();
  });

  // Populate lightweight EcoChat region selector on initial page load without hitting external API
  fetch("/api/carbon-intensity/regions")
    .then((r) => r.json())
    .then((data) => {
      if (data.regions) {
        mapRegions = data.regions.map((r) => ({ ...r, level: "unavailable", status: "not_loaded" }));
        populateRegionDropdowns(mapRegions);
        if (data.default_execution_region && $("region-select")) {
          $("region-select").value = data.default_execution_region;
        }
      }
    })
    .catch(() => {});
})();
