/* DevOps Control Center front-end. Plain JavaScript: one small renderer per page. */
(() => {
  "use strict";

  const $ = (sel, root = document) => root.querySelector(sel);
  const csrf = document.querySelector('meta[name="csrf-token"]')?.content || "";
  const isAdmin = document.body.dataset.role === "admin";
  const page = document.body.dataset.page;
  const timers = [];

  // ---------- helpers ----------
  const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const icons = () => window.lucide && window.lucide.createIcons();
  const fmtDate = (iso) => (iso ? new Date(iso).toLocaleString() : "—");
  const ago = (iso) => {
    if (!iso) return "never";
    const s = Math.max(0, (Date.now() - new Date(iso).getTime()) / 1000);
    if (s < 60) return `${Math.floor(s)}s ago`;
    if (s < 3600) return `${Math.floor(s / 60)} min ago`;
    if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
    return `${Math.floor(s / 86400)} d ago`;
  };
  const fmtBytes = (b) => {
    if (b == null) return "—";
    const u = ["B", "KB", "MB", "GB", "TB"]; let i = 0; let n = b;
    while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
    return `${n.toFixed(n >= 100 || i === 0 ? 0 : 1)} ${u[i]}`;
  };
  const fmtDur = (s) => {
    if (s == null) return "—";
    if (s < 60) return `${s}s`;
    const m = Math.floor(s / 60);
    return m < 60 ? `${m}m ${s % 60}s` : `${Math.floor(m / 60)}h ${m % 60}m`;
  };
  const fmtUptime = (s) => {
    if (s == null) return "—";
    const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
    return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m`;
  };
  const pct = (v) => (v == null ? "—" : `${Number(v).toFixed(1)}%`);
  const shortSha = (s) => (s ? `<span class="mono">${esc(s.slice(0, 7))}</span>` : "—");

  const TONES = {
    success: "success", healthy: "success", running: "success", up: "success", completed: "success", info: "info",
    failed: "danger", failure: "danger", unhealthy: "danger", down: "danger", exited: "danger", error: "danger", dead: "danger",
    warning: "warning", in_progress: "warning", pending: "warning", queued: "warning", restarting: "warning",
    paused: "warning", rolled_back: "warning", cancelled: "muted", unknown: "muted", created: "muted",
  };
  const badge = (status, label) => `<span class="badge ${TONES[status] || "muted"}">${esc((label || status || "unknown").replace(/_/g, " "))}</span>`;
  const demoBadge = (row) => (row && row.is_demo ? ' <span class="badge demo">DEMO</span>' : "");

  // ---------- API ----------
  async function api(path, { method = "GET", body } = {}) {
    const headers = { Accept: "application/json" };
    if (method !== "GET") headers["X-CSRFToken"] = csrf;
    if (body !== undefined) headers["Content-Type"] = "application/json";
    const res = await fetch(path, { method, headers, credentials: "same-origin", body: body !== undefined ? JSON.stringify(body) : undefined });
    let payload = null;
    try { payload = await res.json(); } catch (_) { /* non-JSON response */ }
    if (res.status === 401) { window.location.href = "/login"; throw new Error("Session expired"); }
    if (!res.ok) {
      const err = new Error(payload?.error?.message || `Request failed (${res.status})`);
      err.details = payload?.error?.details;
      throw err;
    }
    return payload;
  }

  function toast(message, type = "info") {
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    $("#toasts").appendChild(el);
    setTimeout(() => el.remove(), 4500);
  }

  const loading = (el, rows = 4) => { el.innerHTML = '<div class="skeleton"></div>'.repeat(rows); };
  const empty = (title, text) => `<div class="empty"><strong>${esc(title)}</strong>${esc(text)}</div>`;
  function showError(el, err, retry) {
    el.innerHTML = `<div class="empty"><strong>Could not load this data</strong>${esc(err.message)}<br><br><button class="btn btn-sm" id="retry">Try again</button></div>`;
    $("#retry", el)?.addEventListener("click", retry);
  }
  const stamp = () => { const el = $("#updated"); if (el) el.textContent = `Updated ${new Date().toLocaleTimeString()}`; };
  const kpi = (icon, label, value, sub = "", tone = "") =>
    `<div class="card kpi t-${tone}"><div class="kpi-top"><span>${esc(label)}</span><i data-lucide="${icon}"></i></div><div class="kpi-value">${value}</div><div class="kpi-sub">${sub}</div></div>`;
  const meter = (value) => `<div class="progress ${value >= 90 ? "bad" : value >= 75 ? "warn" : ""}"><span style="width:${Math.min(value || 0, 100)}%"></span></div>`;

  // ---------- charts ----------
  const charts = {};
  if (window.Chart) {
    Chart.defaults.color = "#94A3B8";
    Chart.defaults.borderColor = "rgba(148,163,184,.14)";
    Chart.defaults.font.family = getComputedStyle(document.body).fontFamily;
    Chart.defaults.maintainAspectRatio = false;
  }
  function chart(id, config) {
    const canvas = document.getElementById(id);
    if (!canvas || !window.Chart) return;
    if (charts[id]) { charts[id].data = config.data; charts[id].update("none"); return; }
    charts[id] = new Chart(canvas, config);
  }
  const lineConfig = (rows) => ({
    type: "line",
    data: {
      labels: rows.map((r) => new Date(r.t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })),
      datasets: [
        { label: "CPU %", data: rows.map((r) => r.cpu), borderColor: "#6366F1", backgroundColor: "rgba(99,102,241,.12)", fill: true, tension: .3, pointRadius: 0, borderWidth: 2 },
        { label: "Memory %", data: rows.map((r) => r.memory), borderColor: "#10B981", tension: .3, pointRadius: 0, borderWidth: 2 },
      ],
    },
    options: { scales: { y: { min: 0, max: 100, ticks: { callback: (v) => `${v}%` } }, x: { ticks: { maxTicksLimit: 6 } } }, plugins: { legend: { position: "bottom" } }, interaction: { intersect: false, mode: "index" } },
  });

  // ---------- pages ----------
  const pages = {};

  pages.overview = async () => {
    const [{ data: o }, { data: hist }] = await Promise.all([api("/api/overview"), api("/api/monitoring/history?minutes=60")]);
    $("#banners").innerHTML = o.demo_data_present
      ? '<div class="banner banner-warning"><i data-lucide="flask-conical"></i><span><strong>Demo data present.</strong> Rows marked DEMO are simulated sample data, not real monitoring results. Remove them with <span class="mono">flask purge-demo</span>.</span></div>' : "";
    const a = o.applications, d = o.deployments, p = o.pipelines, s = o.system;
    const latest = p.latest;
    $("#kpis").innerHTML = [
      kpi("layers", "Total applications", a.total, `${a.unknown} not checked yet`, "primary"),
      kpi("heart-pulse", "Healthy applications", a.healthy, "responding normally", "success"),
      kpi("alert-triangle", "Failed applications", a.unhealthy, a.unhealthy ? "needs attention" : "none failing", a.unhealthy ? "danger" : ""),
      kpi("container", "Active containers", o.docker.available ? o.docker.running : "—", o.docker.available ? `${o.docker.total} total` : "Docker not connected", "primary"),
      kpi("check-circle", "Successful deployments", d.success, `${d.total} recorded`, "success"),
      kpi("x-circle", "Failed deployments", d.failed, "", d.failed ? "danger" : ""),
      kpi("git-branch", "CI/CD pipeline", latest ? badge(latest.display_status) : "—", p.configured ? `${p.success} passed · ${p.failed} failed` : "GitHub not configured", latest && latest.display_status === "failure" ? "danger" : "primary"),
      kpi("cpu", "Server CPU", pct(s.cpu_percent), "host", s.cpu_percent >= 85 ? "warning" : ""),
      kpi("memory-stick", "Memory usage", pct(s.memory_percent), "host", s.memory_percent >= 85 ? "warning" : ""),
      kpi("hard-drive", "Disk utilization", pct(s.disk_percent), "host", s.disk_percent >= 90 ? "danger" : ""),
    ].join("");

    const dep = o.delivery.deployment;
    $("#delivery").innerHTML = `<h2>Delivery flow</h2><div class="flow">
      <div class="flow-step"><div class="label">Latest CI run</div>${latest ? `<div class="title">${esc(latest.workflow)}</div>${badge(latest.display_status)}${demoBadge(latest)}<div class="cell-sub">${esc(latest.branch || "")} · ${shortSha(latest.commit_sha)} · ${fmtDur(latest.duration_seconds)}</div>` : '<div class="muted">No pipeline runs yet</div>'}</div>
      <div class="flow-step"><div class="label">Latest deployment</div>${dep ? `<div class="title">${esc(dep.application)} ${esc(dep.version)}</div>${badge(dep.status)}${demoBadge(dep)}<div class="cell-sub">${esc(dep.environment)} · ${shortSha(dep.commit_sha)} · ${ago(dep.deployed_at)}</div>` : '<div class="muted">No deployments recorded yet</div>'}</div>
      <div class="flow-step"><div class="label">Live health</div><div class="title">${a.healthy}/${a.total} applications healthy</div>${badge(a.unhealthy ? "unhealthy" : a.healthy ? "healthy" : "unknown")}<div class="cell-sub">Database ${esc(o.database.status)}${o.database.latency_ms != null ? ` · ${o.database.latency_ms} ms` : ""}</div></div></div>`;

    chart("chart-health", { type: "doughnut", data: { labels: ["Healthy", "Failed", "Not checked"], datasets: [{ data: [a.healthy, a.unhealthy, a.unknown], backgroundColor: ["#10B981", "#EF4444", "#475569"], borderWidth: 0 }] }, options: { cutout: "68%", plugins: { legend: { position: "bottom" } } } });
    chart("chart-deploys", { type: "bar", data: { labels: d.by_day.map((x) => x.date.slice(5)), datasets: [{ label: "Success", data: d.by_day.map((x) => x.success), backgroundColor: "#10B981", borderRadius: 4 }, { label: "Failed", data: d.by_day.map((x) => x.failed), backgroundColor: "#EF4444", borderRadius: 4 }] }, options: { scales: { x: { stacked: true }, y: { stacked: true, beginAtZero: true, ticks: { precision: 0 } } }, plugins: { legend: { position: "bottom" } } } });
    chart("chart-system", lineConfig(hist));

    $("#components").innerHTML = o.components.map((c) => `<div class="list-row"><div class="grow"><div class="cell-title">${esc(c.name)}</div><div class="cell-sub">${esc(c.detail)}</div></div>${badge(c.status, c.status === "unknown" ? "not connected" : c.status)}</div>`).join("");
    $("#recent").innerHTML = o.recent_activity.length ? o.recent_activity.map((e) => `<div class="list-row"><div class="grow"><div>${esc(e.message)}</div><div class="cell-sub">${esc(e.category)} · ${ago(e.created_at)}</div></div>${badge(e.severity)}</div>`).join("") : empty("No activity yet", "Events appear here as people use the dashboard.");
  };

  pages.applications = async () => {
    const el = $("#apps-table");
    const render = (apps) => {
      el.innerHTML = apps.length ? `<table><thead><tr><th>Application</th><th>Status</th><th>HTTP</th><th>Response</th><th>Uptime 24h</th><th>Last check</th><th></th></tr></thead><tbody>${apps.map((x) => `<tr>
        <td><div class="cell-title">${esc(x.name)}${demoBadge(x)}</div><div class="cell-sub">${esc(x.environment)} · <span class="mono">${esc(x.base_url)}${esc(x.health_path)}</span></div></td>
        <td>${badge(x.status)}${x.error ? `<div class="cell-sub">${esc(x.error)}</div>` : ""}</td>
        <td>${x.http_status ?? "—"}</td><td>${x.response_ms != null ? `${Math.round(x.response_ms)} ms` : "—"}</td>
        <td>${x.uptime_24h != null ? `${x.uptime_24h}%` : "—"}</td><td>${ago(x.last_checked_at)}</td>
        <td><button class="btn btn-sm" data-check="${x.id}" ${x.is_demo ? "disabled title='Demo apps are not probed'" : ""}>Check</button>${isAdmin && !x.is_self ? ` <button class="btn btn-sm btn-danger" data-del="${x.id}" data-name="${esc(x.name)}">Remove</button>` : ""}</td></tr>`).join("")}</tbody></table>` : empty("No applications yet", "Add an application to start monitoring its health endpoint.");
      icons();
    };
    loading(el);
    try {
      render((await api("/api/applications")).data);       // stored results show instantly
      render((await api("/api/applications/health")).data); // then refresh with live probes
      stamp();
    } catch (e) { showError(el, e, pages.applications); }
  };

  pages.docker = async () => {
    const el = $("#docker-table");
    loading(el);
    try {
      const { data } = await api("/api/docker/containers");
      $("#docker-banner").innerHTML = data.available ? "" : `<div class="banner banner-warning"><i data-lucide="plug-zap"></i><span><strong>Docker is not connected.</strong> ${esc(data.reason)}</span></div>`;
      if (!data.available) { el.innerHTML = empty("No Docker data", "Container information appears here once the Docker socket is reachable."); icons(); return; }
      const control = data.control_enabled && isAdmin;
      el.innerHTML = data.containers.length ? `<table><thead><tr><th>Container</th><th>Image</th><th>Status</th><th>CPU</th><th>Memory</th><th>Uptime</th><th>Ports</th>${control ? "<th></th>" : ""}</tr></thead><tbody>${data.containers.map((c) => `<tr>
        <td><div class="cell-title">${esc(c.name)}</div><div class="cell-sub mono">${esc(c.id)}</div></td><td class="mono">${esc(c.image)}</td>
        <td>${badge(c.status)}${c.health ? `<div class="cell-sub">health: ${esc(c.health)}</div>` : ""}</td>
        <td>${c.cpu_percent != null ? pct(c.cpu_percent) : "—"}</td>
        <td>${c.memory_used != null ? `${fmtBytes(c.memory_used)}${c.memory_limit ? ` / ${fmtBytes(c.memory_limit)}` : ""}` : "—"}</td>
        <td>${fmtUptime(c.uptime_seconds)}</td><td class="mono">${esc((c.ports || []).join(", ") || "—")}</td>
        ${control ? `<td>${["start", "stop", "restart"].map((a) => `<button class="btn btn-sm" data-act="${a}" data-id="${esc(c.id)}">${a}</button>`).join(" ")}</td>` : ""}</tr>`).join("")}</tbody></table>` : empty("No containers", "Docker is connected but has no containers.");
      icons(); stamp();
    } catch (e) { showError(el, e, pages.docker); }
  };

  pages.pipelines = async () => {
    const el = $("#pipelines-table");
    loading(el);
    try {
      const { data, meta } = await api("/api/pipelines");
      const errs = Object.entries(meta.sync_errors || {});
      $("#pipeline-banner").innerHTML = !meta.configured
        ? '<div class="banner banner-warning"><i data-lucide="plug-zap"></i><span><strong>GitHub is not configured.</strong> Set <span class="mono">GITHUB_REPOSITORIES</span> (and <span class="mono">GITHUB_TOKEN</span> for private repos) in your environment, then restart.</span></div>'
        : errs.map(([r, m]) => `<div class="banner banner-danger"><i data-lucide="alert-circle"></i><span><strong>${esc(r)}:</strong> ${esc(m)}</span></div>`).join("");
      el.innerHTML = data.length ? `<table><thead><tr><th>Repository</th><th>Workflow</th><th>Status</th><th>Branch</th><th>Commit</th><th>Duration</th><th>Started</th></tr></thead><tbody>${data.map((r) => `<tr>
        <td>${esc(r.repository)}${demoBadge(r)}</td><td>${r.url ? `<a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">${esc(r.workflow)} #${r.run_number ?? ""}</a>` : `${esc(r.workflow)} #${r.run_number ?? ""}`}</td>
        <td>${badge(r.display_status)}</td><td class="mono">${esc(r.branch || "—")}</td>
        <td class="wrap">${shortSha(r.commit_sha)} <span class="cell-sub">${esc(r.commit_message || "")}</span></td>
        <td>${fmtDur(r.duration_seconds)}</td><td>${ago(r.started_at)}</td></tr>`).join("")}</tbody></table>` : empty("No workflow runs yet", meta.configured ? "Push a commit or press Sync from GitHub." : "Configure GitHub to see your workflow runs.");
      icons(); stamp();
    } catch (e) { showError(el, e, pages.pipelines); }
  };

  let depPage = 1;
  pages.deployments = async () => {
    const el = $("#dep-table");
    loading(el);
    const q = new URLSearchParams({ page: depPage, per_page: 15 });
    if ($("#flt-env").value) q.set("environment", $("#flt-env").value);
    if ($("#flt-status").value) q.set("status", $("#flt-status").value);
    try {
      const { data } = await api(`/api/deployments/history?${q}`);
      el.innerHTML = data.items.length ? `<table><thead><tr><th>Application</th><th>Environment</th><th>Version</th><th>Commit</th><th>Status</th><th>Rollback</th><th>Deployed</th><th></th></tr></thead><tbody>${data.items.map((x) => `<tr>
        <td><div class="cell-title">${esc(x.application)}${demoBadge(x)}</div><div class="cell-sub">${esc(x.source.replace("_", " "))}${x.triggered_by ? ` · ${esc(x.triggered_by)}` : ""}</div></td>
        <td>${esc(x.environment)}</td><td class="mono">${esc(x.version)}</td><td>${shortSha(x.commit_sha)}</td><td>${badge(x.status)}</td>
        <td>${x.rollback_status === "none" ? "—" : esc(x.rollback_status.replace(/_/g, " "))}</td><td>${fmtDate(x.deployed_at)}</td>
        <td>${x.has_logs ? `<button class="btn btn-sm" data-logs="${x.id}">Logs</button>` : ""} ${isAdmin && x.status === "success" ? `<button class="btn btn-sm" data-rollback="${x.id}">Roll back</button>` : ""}</td></tr>`).join("")}</tbody></table>` : empty("No deployments recorded", "Deployments appear here when CI reports them or an admin records one.");
      const pg = data.pagination;
      $("#dep-pager").innerHTML = pg.pages > 1 ? `<button class="btn btn-sm" id="pg-prev" ${pg.page <= 1 ? "disabled" : ""}>Previous</button> Page ${pg.page} of ${pg.pages} <button class="btn btn-sm" id="pg-next" ${pg.page >= pg.pages ? "disabled" : ""}>Next</button>` : "";
      icons(); stamp();
    } catch (e) { showError(el, e, pages.deployments); }
  };

  pages.server = async () => {
    const [{ data: m }, { data: hist }] = await Promise.all([api("/api/monitoring/system"), api("/api/monitoring/history?minutes=30")]);
    $("#server-kpis").innerHTML = [
      `<div class="card kpi"><div class="kpi-top"><span>CPU utilization</span><i data-lucide="cpu"></i></div><div class="kpi-value">${pct(m.cpu_percent)}</div><div class="kpi-sub">${m.cpu_count} logical cores</div>${meter(m.cpu_percent)}</div>`,
      `<div class="card kpi"><div class="kpi-top"><span>RAM utilization</span><i data-lucide="memory-stick"></i></div><div class="kpi-value">${pct(m.memory.percent)}</div><div class="kpi-sub">${fmtBytes(m.memory.used)} of ${fmtBytes(m.memory.total)}</div>${meter(m.memory.percent)}</div>`,
      `<div class="card kpi"><div class="kpi-top"><span>Disk usage</span><i data-lucide="hard-drive"></i></div><div class="kpi-value">${pct(m.disk.percent)}</div><div class="kpi-sub">${fmtBytes(m.disk.used)} of ${fmtBytes(m.disk.total)}</div>${meter(m.disk.percent)}</div>`,
      kpi("clock", "System uptime", fmtUptime(m.uptime_seconds), m.load_average ? `load ${m.load_average.join(" / ")}` : "load average n/a on Windows"),
    ].join("");
    const n = m.network;
    $("#server-net").innerHTML = `<dl class="kv"><dt>Data sent</dt><dd>${fmtBytes(n.bytes_sent)}</dd><dt>Data received</dt><dd>${fmtBytes(n.bytes_recv)}</dd><dt>Packets sent / received</dt><dd>${n.packets_sent.toLocaleString()} / ${n.packets_recv.toLocaleString()}</dd><dt>Network errors (in / out)</dt><dd>${n.errors_in} / ${n.errors_out}</dd><dt>Hostname</dt><dd class="mono">${esc(m.hostname)}</dd><dt>Platform</dt><dd>${esc(m.platform)}</dd><dt>Runs in a container</dt><dd>${m.in_container ? "Yes (values reflect the host kernel / VM)" : "No"}</dd></dl>`;
    chart("chart-server", lineConfig(hist));
    icons(); stamp();
  };

  pages.database = async () => {
    const { data: d } = await api("/api/database/status");
    $("#db-kpis").innerHTML = [
      kpi("database", "Connection", badge(d.status), esc(d.message), d.available ? "success" : "danger"),
      kpi("timer", "Query response time", d.latency_ms != null ? `${d.latency_ms} ms` : "—", "SELECT 1 round trip"),
      kpi("plug", "Active connections", d.active_connections ?? "—", d.dialect === "postgresql" ? "this database" : "PostgreSQL only"),
      kpi("hard-drive", "Database size", d.size_bytes != null ? fmtBytes(d.size_bytes) : "—"),
    ].join("");
    $("#db-info").innerHTML = `<dl class="kv"><dt>Engine</dt><dd>${esc(d.dialect)}${d.dialect !== "postgresql" ? ' <span class="badge warning">not PostgreSQL</span>' : ""}</dd><dt>Version</dt><dd>${esc(d.version || "—")}</dd><dt>Pool in use</dt><dd>${d.pool ? `${d.pool.checked_out ?? "—"} of ${d.pool.size ?? "—"}` : "—"}</dd></dl><p class="muted small">Connection strings and credentials are never shown.</p>`;
    $("#db-records").innerHTML = d.records ? `<dl class="kv">${Object.entries(d.records).map(([k, v]) => `<dt>${esc(k.replace(/_/g, " "))}</dt><dd>${v.toLocaleString()}</dd>`).join("")}</dl>` : "";
    icons(); stamp();
  };

  pages.activity = async () => {
    const el = $("#activity-table");
    loading(el);
    const q = new URLSearchParams({ limit: 100 });
    if ($("#flt-sev").value) q.set("severity", $("#flt-sev").value);
    if ($("#flt-cat").value) q.set("category", $("#flt-cat").value);
    try {
      const { data } = await api(`/api/activity-logs?${q}`);
      el.innerHTML = data.length ? `<table><thead><tr><th>Time</th><th>Severity</th><th>Category</th><th>Event</th><th>User</th></tr></thead><tbody>${data.map((e) => `<tr><td>${fmtDate(e.created_at)}</td><td>${badge(e.severity)}</td><td>${esc(e.category)}</td><td class="wrap">${esc(e.message)}</td><td>${esc(e.user || "system")}</td></tr>`).join("")}</tbody></table>` : empty("No events match", "Try clearing the filters.");
      stamp();
    } catch (e) { showError(el, e, pages.activity); }
  };

  pages.settings = async () => {
    const { data: s } = await api("/api/settings");
    const row = (k, v) => `<dt>${k}</dt><dd>${v}</dd>`;
    $("#settings-grid").innerHTML = [
      `<div class="card"><h2>Application</h2><dl class="kv">${row("Name", esc(s.application.name))}${row("Version", esc(s.application.version))}${row("Environment", esc(s.application.environment))}</dl></div>`,
      `<div class="card"><h2>GitHub integration</h2><dl class="kv">${row("Status", badge(s.github.configured ? "healthy" : "unknown", s.github.configured ? "configured" : "not configured"))}${row("Repositories", esc(s.github.repositories.join(", ") || "—"))}${row("Access token", s.github.token_configured ? "set (hidden)" : "not set")}</dl><p class="muted small">Configured with environment variables, never stored in the database.</p></div>`,
      `<div class="card"><h2>Database</h2><dl class="kv">${row("Engine", esc(s.database.dialect))}${row("Connection", badge(s.database.available ? "up" : "down"))}</dl></div>`,
      `<div class="card"><h2>Environment</h2><dl class="kv">${row("Python", esc(s.environment.python))}${row("Platform", esc(s.environment.platform))}${row("In a container", s.environment.in_container ? "Yes" : "No")}${row("Docker engine", badge(s.environment.docker_available ? "up" : "unknown", s.environment.docker_available ? "connected" : "not connected"))}${row("Container control", s.environment.docker_control_enabled ? "enabled" : "disabled")}${row("Deploy webhook", s.environment.deploy_webhook_enabled ? "enabled" : "disabled")}</dl></div>`,
      `<div class="card"><h2>Your profile</h2><dl class="kv">${row("Username", esc(s.user.username))}${row("Email", esc(s.user.email))}${row("Role", esc(s.user.role))}${row("Last sign-in", fmtDate(s.user.last_login_at))}</dl></div>`,
    ].join("");
    icons(); stamp();
  };

  // ---------- events ----------
  const dlg = (id) => document.getElementById(id);
  document.addEventListener("click", async (ev) => {
    const t = ev.target.closest("button");
    if (!t) return;
    if (t.hasAttribute("data-close")) t.closest("dialog").close();
    try {
      if (t.dataset.check) {
        t.disabled = true;
        const { data } = await api(`/api/applications/${t.dataset.check}/check`, { method: "POST" });
        toast(`${data.name}: ${data.status}`, data.status === "healthy" ? "success" : "error");
        pages.applications();
      } else if (t.dataset.del) {
        if (!confirm(`Remove "${t.dataset.name}" and its deployment history?`)) return;
        await api(`/api/applications/${t.dataset.del}`, { method: "DELETE" });
        toast("Application removed", "success"); pages.applications();
      } else if (t.dataset.act) {
        if (!confirm(`${t.dataset.act} container ${t.dataset.id}?`)) return;
        await api(`/api/docker/containers/${t.dataset.id}/${t.dataset.act}`, { method: "POST" });
        toast(`Container ${t.dataset.act} requested`, "success"); pages.docker();
      } else if (t.dataset.logs) {
        const { data } = await api(`/api/deployments/${t.dataset.logs}`);
        $("#log-title").textContent = `${data.application} ${data.version}`;
        $("#log-body").textContent = data.logs || "No logs stored.";
        dlg("log-dialog").showModal();
      } else if (t.dataset.rollback) {
        if (!confirm("Record a rollback to the previous successful version? This only updates the history; it does not touch your servers.")) return;
        await api(`/api/deployments/${t.dataset.rollback}/rollback`, { method: "POST" });
        toast("Rollback recorded", "warning"); pages.deployments();
      } else if (t.id === "pg-prev" || t.id === "pg-next") {
        depPage += t.id === "pg-next" ? 1 : -1; pages.deployments();
      }
    } catch (e) { toast(e.message, "error"); t.disabled = false; }
  });

  async function submitForm(formId, errId, path, ok) {
    const form = dlg(formId);
    form.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      const body = Object.fromEntries(new FormData(form));
      if (body.application_id) body.application_id = Number(body.application_id);
      $(`#${errId}`).textContent = "";
      try { await api(path, { method: "POST", body }); form.closest("dialog").close(); form.reset(); ok(); }
      catch (e) { $(`#${errId}`).textContent = e.details ? Object.values(e.details).join(" ") : e.message; }
    });
  }

  function wirePageActions() {
    $("#menu-btn").addEventListener("click", () => document.body.classList.toggle("nav-open"));
    $("#scrim").addEventListener("click", () => document.body.classList.remove("nav-open"));
    $("#refresh-btn").addEventListener("click", () => run(true));
    if (page === "applications") {
      $("#check-all").addEventListener("click", () => pages.applications());
      $("#add-app")?.addEventListener("click", () => dlg("app-dialog").showModal());
      submitForm("app-form", "app-form-error", "/api/applications", () => { toast("Application added", "success"); pages.applications(); });
    }
    if (page === "pipelines") {
      $("#sync-btn")?.addEventListener("click", async () => {
        try { const { data } = await api("/api/pipelines/sync", { method: "POST" }); toast(`Synced: ${data.created} new, ${data.updated} updated`, "success"); } catch (e) { toast(e.message, "error"); }
        pages.pipelines();
      });
    }
    if (page === "deployments") {
      ["flt-env", "flt-status"].forEach((id) => $(`#${id}`).addEventListener("change", () => { depPage = 1; pages.deployments(); }));
      $("#add-dep")?.addEventListener("click", async () => {
        const { data } = await api("/api/applications");
        $("#d-app").innerHTML = data.map((a) => `<option value="${a.id}">${esc(a.name)}</option>`).join("");
        dlg("dep-dialog").showModal();
      });
      submitForm("dep-form", "dep-form-error", "/api/deployments", () => { toast("Deployment recorded", "success"); pages.deployments(); });
    }
    if (page === "activity") ["flt-sev", "flt-cat"].forEach((id) => $(`#${id}`).addEventListener("change", () => pages.activity()));
    if (page === "settings") {
      const sel = $("#theme-select");
      sel.value = document.documentElement.dataset.theme || "dark";
      sel.addEventListener("change", () => { document.documentElement.dataset.theme = sel.value; try { localStorage.setItem("dcc-theme", sel.value); } catch (_) {} });
      $("#pw-form").addEventListener("submit", async (ev) => {
        ev.preventDefault(); $("#pw-error").textContent = "";
        try {
          await api("/api/settings/password", { method: "POST", body: { current_password: $("#pw-cur").value, new_password: $("#pw-new").value } });
          ev.target.reset(); toast("Password updated", "success");
        } catch (e) { $("#pw-error").textContent = e.details ? Object.values(e.details).join(" ") : e.message; }
      });
    }
  }

  // ---------- boot ----------
  async function run(manual = false) {
    try { await pages[page](); if (manual) toast("Refreshed", "success"); }
    catch (e) { if (page !== "applications") toast(e.message, "error"); }
    icons();
  }
  wirePageActions();
  run();
  // Live pages refresh themselves; pages with forms or tables you are reading do not.
  const LIVE = { overview: 15000, server: 5000 };
  if (LIVE[page]) timers.push(setInterval(() => { if (!document.hidden) run(); }, LIVE[page]));
  window.addEventListener("beforeunload", () => timers.forEach(clearInterval));
})();
