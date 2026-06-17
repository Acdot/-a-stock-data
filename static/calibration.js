const statusBox = document.querySelector("#calibration-status");
let backtestRefreshTimer = null;

const el = {
  backtestSummary: document.querySelector("#backtest-summary"),
  groupCalibration: document.querySelector("#group-calibration"),
  buildProgressSummary: document.querySelector("#build-progress-summary"),
  buildProgress: document.querySelector("#build-progress"),
  backtestTable: document.querySelector("#backtest-table"),
};

function showStatus(message) {
  statusBox.hidden = false;
  statusBox.textContent = message;
}

function hideStatus() {
  statusBox.hidden = true;
  statusBox.textContent = "";
}

function n(value, digits = 2) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "-";
  return Number(value).toLocaleString("zh-CN", { maximumFractionDigits: digits });
}

function rows(items) {
  return items.map(([key, value]) => `<dt>${key}</dt><dd>${value}</dd>`).join("");
}

function empty(message) {
  return `<p class="empty">${message}</p>`;
}

function moduleScore(row, id) {
  const value = row.scores ? row.scores[id] : null;
  return value === null || value === undefined ? "-" : value;
}

function diagnosticText(row) {
  const issues = row.diagnostics?.issues || [];
  if (!issues.length) return "-";
  const visible = issues.slice(0, 2);
  const redline = issues.find((item) => item.includes("估值红线"));
  if (redline && !visible.includes(redline)) visible[1] = redline;
  return visible.join("；");
}

function diagnosticTitle(row) {
  const issues = row.diagnostics?.issues || [];
  return issues.length ? issues.join("；").replaceAll('"', "&quot;") : "";
}

const moduleNames = {
  financial_resilience: "抗压",
  growth: "增长",
  moat_proxy: "质量",
  valuation_safety: "估值",
  risk: "风险",
};

function lowModuleText(counts) {
  const entries = Object.entries(counts || {}).sort((a, b) => b[1] - a[1]);
  if (!entries.length) return "暂无集中低分模块";
  return entries
    .slice(0, 3)
    .map(([id, count]) => `${moduleNames[id] || id} ${count}`)
    .join(" · ");
}

function renderGroupCalibration(summary) {
  const groups = Object.entries(summary.group_summary || {});
  el.groupCalibration.innerHTML = groups.length
    ? groups
        .map(([name, item]) => {
          const completion = item.completion_percent ?? 0;
          return `
            <div class="calibration-row">
              <div>
                <strong>${name}</strong>
                <span>完成 ${item.complete || 0}/${item.total || 0} · 均分 ${n(item.avg_score, 2)} · 高 ${item.high_count || 0} · 低 ${item.low_count || 0}</span>
                <em>${lowModuleText(item.low_module_counts)}</em>
              </div>
              <b>${n(completion, 0)}%</b>
            </div>
          `;
        })
        .join("")
    : empty("暂无样本组数据");
}

function renderBuildProgress(summary) {
  const readiness = summary.readiness || {};
  const missing = Object.entries(readiness.missing_source_counts || {}).sort((a, b) => b[1] - a[1]);
  el.buildProgressSummary.textContent = `完成 ${readiness.complete || 0}/${summary.total || 0}`;
  el.buildProgress.innerHTML = `
    <div class="progress-meter">
      <span style="width: ${Math.max(0, Math.min(100, readiness.completion_percent || 0))}%"></span>
    </div>
    <dl class="kv">
      ${rows([
        ["建档完成", `${readiness.complete || 0} 只`],
        ["建档中", `${readiness.building || 0} 只`],
        ["后台队列", `${readiness.queue_size || 0} 只`],
        ["完成度", `${n(readiness.completion_percent, 0)}%`],
      ])}
    </dl>
    <div class="missing-list">
      ${
        missing.length
          ? missing.slice(0, 5).map(([name, count]) => `<span>${name} ${count}</span>`).join("")
          : "<span>核心数据已齐</span>"
      }
    </div>
  `;
}

function renderBacktest(data) {
  const summary = data.summary || {};
  const groupCount = summary.group_summary ? Object.keys(summary.group_summary).length : 0;
  el.backtestSummary.textContent = summary.total
    ? `已评分 ${summary.scored}/${summary.total} · 样本组 ${groupCount} · 平均 ${n(summary.avg_score, 2)} · 高分 ${summary.high_count || 0} · 低分 ${summary.low_count || 0}`
    : "";
  renderGroupCalibration(summary);
  renderBuildProgress(summary);
  el.backtestTable.innerHTML = (data.samples || [])
    .map(
      (row) => `
        <tr>
          <td>${row.code}</td>
          <td>${row.name || "-"}</td>
          <td>${row.company_type || "-"}</td>
          <td>${row.sample_group || "-"}</td>
          <td><strong>${row.total_score ?? "-"}</strong></td>
          <td>${moduleScore(row, "financial_resilience")}</td>
          <td>${moduleScore(row, "growth")}</td>
          <td>${moduleScore(row, "moat_proxy")}</td>
          <td>${moduleScore(row, "valuation_safety")}</td>
          <td>${moduleScore(row, "risk")}</td>
          <td class="diagnostic-cell" title="${diagnosticTitle(row)}">${diagnosticText(row)}</td>
          <td>${row.conclusion || "-"}</td>
        </tr>
      `
    )
    .join("");
}

function scheduleBacktestRefresh(data) {
  const readiness = data.summary?.readiness || {};
  const shouldRefresh = (readiness.building || 0) > 0 || (readiness.queue_size || 0) > 0;
  if (backtestRefreshTimer) window.clearTimeout(backtestRefreshTimer);
  if (!shouldRefresh) {
    hideStatus();
    return;
  }
  showStatus("样本建档仍在后台进行，页面会自动刷新进度。");
  backtestRefreshTimer = window.setTimeout(() => {
    loadBacktest().catch((error) => showStatus(error.message));
  }, 15000);
}

async function loadBacktest() {
  showStatus("正在读取样本校准数据...");
  const response = await fetch("/api/backtest");
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "回测失败");
  renderBacktest(data);
  scheduleBacktestRefresh(data);
}

loadBacktest().catch((error) => showStatus(error.message));
