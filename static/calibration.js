const statusBox = document.querySelector("#calibration-status");
let backtestRefreshTimer = null;
let currentBacktestData = null;
let backtestSortMode = "default";

const el = {
  calibrationReportSummary: document.querySelector("#calibration-report-summary"),
  calibrationReport: document.querySelector("#calibration-report"),
  backtestSummary: document.querySelector("#backtest-summary"),
  groupCalibration: document.querySelector("#group-calibration"),
  buildProgressSummary: document.querySelector("#build-progress-summary"),
  buildProgress: document.querySelector("#build-progress"),
  backtestTable: document.querySelector("#backtest-table"),
  backtestSort: document.querySelector("#backtest-sort"),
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

function riskAlertText(row) {
  const alert = row.risk_alert || {};
  const reasons = Array.isArray(alert.reasons) && alert.reasons.length ? `：${alert.reasons.slice(0, 2).join("、")}` : "";
  return alert.level ? `${alert.level}${reasons}` : "-";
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

function compactSamples(samples, valueKey, suffix = "") {
  if (!samples || !samples.length) return "<span>暂无</span>";
  return samples
    .map((item) => `<span>${item.code} ${item.name || ""}${item[valueKey] === null || item[valueKey] === undefined ? "" : ` ${n(item[valueKey], 1)}${suffix}`}</span>`)
    .join("");
}

function renderCalibrationReport(summary) {
  const report = summary.calibration_report || {};
  const overall = report.overall || {};
  const modules = report.module_report || [];
  const valuation = report.valuation_report || {};
  const groups = report.group_alerts || [];
  const reviews = report.review_samples || [];
  const topModules = modules.slice(0, 3);

  el.calibrationReportSummary.textContent = overall.sample_count
    ? `已评分 ${overall.scored_count}/${overall.sample_count} · 均分 ${n(overall.avg_score, 2)} · 低分 ${overall.low_count || 0}`
    : "";

  el.calibrationReport.innerHTML = `
    <article class="report-card">
      <h4>规则结论</h4>
      <ul class="report-list">
        ${(report.recommendations || []).map((item) => `<li>${item}</li>`).join("")}
      </ul>
    </article>
    <article class="report-card">
      <h4>模块压力</h4>
      <div class="module-pressure">
        ${
          topModules.length
            ? topModules
                .map(
                  (item) => `
                    <div>
                      <strong>${item.name}</strong>
                      <span>均分 ${n(item.avg_score, 2)} · 低分 ${item.low_count || 0} · 待评 ${item.pending_count || 0} · 复核 ${item.review_count || 0}</span>
                      <em>${compactSamples(item.low_samples, "score")}</em>
                    </div>
                  `
                )
                .join("")
            : empty("暂无模块数据")
        }
      </div>
    </article>
    <article class="report-card">
      <h4>估值分位影响</h4>
      <dl class="kv">
        ${rows([
          ["PE分位样本", `${valuation.sample_count || 0} 只`],
          ["平均PE分位", valuation.avg_percentile === null || valuation.avg_percentile === undefined ? "-" : `${n(valuation.avg_percentile, 1)}%`],
          ["高于70%", `${valuation.high_percentile_count || 0} 只`],
          ["估值低分", `${valuation.low_valuation_count || 0} 只`],
        ])}
      </dl>
      <div class="missing-list">${compactSamples(valuation.high_percentile_samples, "pe_percentile", "%")}</div>
    </article>
    <article class="report-card">
      <h4>样本组异常</h4>
      <div class="report-items">
        ${
          groups.length
            ? groups
                .map(
                  (item) => `
                    <div class="${item.severity || "normal"}">
                      <strong>${item.name}</strong>
                      <span>均分 ${n(item.avg_score, 2)} · 完成 ${item.complete || 0}/${item.total || 0}</span>
                      <em>${(item.reasons || []).join("；")}</em>
                    </div>
                  `
                )
                .join("")
            : empty("暂无明显异常样本组")
        }
      </div>
    </article>
    <article class="report-card wide">
      <h4>待复核样本</h4>
      <div class="review-samples">
        ${
          reviews.length
            ? reviews
                .map(
                  (item) => `
                    <div>
                      <strong>${item.code} ${item.name || ""}</strong>
                      <span>${item.group || "-"} · 总分 ${item.score ?? "-"}</span>
                      <em>${item.reason || "-"}</em>
                    </div>
                  `
                )
                .join("")
            : empty("暂无需要优先复核的样本")
        }
      </div>
    </article>
  `;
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
  currentBacktestData = data;
  const summary = data.summary || {};
  const groupCount = summary.group_summary ? Object.keys(summary.group_summary).length : 0;
  el.backtestSummary.textContent = summary.total
    ? `已评分 ${summary.scored}/${summary.total} · 样本组 ${groupCount} · 平均 ${n(summary.avg_score, 2)} · 高分 ${summary.high_count || 0} · 低分 ${summary.low_count || 0}`
    : "";
  renderGroupCalibration(summary);
  renderCalibrationReport(summary);
  renderBuildProgress(summary);
  renderBacktestTable(data.samples || []);
}

function scoreValue(row) {
  return typeof row.total_score === "number" ? row.total_score : Number.NEGATIVE_INFINITY;
}

function sortedBacktestRows(samples) {
  const rows = [...samples];
  if (backtestSortMode === "score-desc") {
    return rows.sort((a, b) => scoreValue(b) - scoreValue(a));
  }
  if (backtestSortMode === "score-asc") {
    return rows.sort((a, b) => {
      const aScore = scoreValue(a);
      const bScore = scoreValue(b);
      if (aScore === Number.NEGATIVE_INFINITY && bScore === Number.NEGATIVE_INFINITY) return 0;
      if (aScore === Number.NEGATIVE_INFINITY) return 1;
      if (bScore === Number.NEGATIVE_INFINITY) return -1;
      return aScore - bScore;
    });
  }
  return rows;
}

function renderBacktestTable(samples) {
  el.backtestTable.innerHTML = sortedBacktestRows(samples)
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
          <td>${row.pe_percentile === null || row.pe_percentile === undefined ? "-" : `${n(row.pe_percentile, 1)}%`}</td>
          <td>${riskAlertText(row)}</td>
          <td class="diagnostic-cell" title="${diagnosticTitle(row)}">${diagnosticText(row)}</td>
          <td>${row.conclusion || "-"}</td>
        </tr>
      `
    )
    .join("");
}

function scheduleBacktestRefresh(data) {
  const readiness = data.summary?.readiness || {};
  const shouldRefresh = (readiness.building || 0) > 0;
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

if (el.backtestSort) {
  el.backtestSort.addEventListener("change", () => {
    backtestSortMode = el.backtestSort.value;
    if (currentBacktestData) renderBacktestTable(currentBacktestData.samples || []);
  });
}
