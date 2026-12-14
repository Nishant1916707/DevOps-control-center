// Runs before first paint so the chosen theme never flashes.
try {
  document.documentElement.dataset.theme = localStorage.getItem("dcc-theme") || "dark";
} catch (e) { /* storage blocked: keep default */ }
