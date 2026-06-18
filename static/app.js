const form = document.querySelector("#search-form");
const codeInput = document.querySelector("#stock-code");
const statusBox = document.querySelector("#status");
const resultBox = document.querySelector("#result");
let backtestRefreshTimer = null;

const el = {
  dateLine: document.querySelector("#date-line"),
  stockCode: document.querySelector("#stock-code-label"),
  stockName: document.querySelector("#stock-name"),
  companyMeta: document.querySelector("#company-meta"),
  stockPrice: document.querySelector("#stock-price"),
  stockChange: document.querySelector("#stock-change"),
  totalScore: document.querySelector("#total-score"),
  conclusion: document.querySelector("#conclusion"),
  scoreGrid: document.querySelector("#score-grid"),
  backtestSummary: document.querySelector("#backtest-summary"),
  groupCalibration: document.querySelector("#group-calibration"),
  buildProgressSummary: document.querySelector("#build-progress-summary"),
  buildProgress: document.querySelector("#build-progress"),
  backtestTable: document.querySelector("#backtest-table"),
  financialDate: document.querySelector("#financial-date"),
  financialList: document.querySelector("#financial-list"),
  valuationList: document.querySelector("#valuation-list"),
  conceptCount: document.querySelector("#concept-count"),
  conceptTags: document.querySelector("#concept-tags"),
  qualitativeCount: document.querySelector("#qualitative-count"),
  qualitativeList: document.querySelector("#qualitative-list"),
  sourceStatus: document.querySelector("#source-status"),
  reportsList: document.querySelector("#reports-list"),
  announcementsList: document.querySelector("#announcements-list"),
  eventList: document.querySelector("#event-list"),
  incomeTable: document.querySelector("#income-table"),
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

function pct(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "-";
  return `${n(value)}%`;
}

function yi(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "-";
  return `${n(Number(value) / 100000000)} 亿`;
}

function metricValue(metric) {
  if (metric && typeof metric === "object" && "value" in metric) {
    if (metric.value === null || metric.value === undefined || metric.value === "") return "-";
    if (typeof metric.value === "string") return `${metric.value}${metric.unit || ""}`;
    if (Number.isNaN(Number(metric.value))) return "-";
    return `${n(metric.value)}${metric.unit || ""}`;
  }
  if (metric === null || metric === undefined) return "-";
  return `${metric}`;
}

function metricSource(metric) {
  if (metric && typeof metric === "object" && metric.source) return `<em>${metric.source}</em>`;
  return "";
}

function rows(items) {
  return items.map(([key, value]) => `<dt>${key}</dt><dd>${value}</dd>`).join("");
}

function empty(message) {
  return `<p class="empty">${message}</p>`;
}

function scoreClass(score) {
  if (score === null || score === undefined) return "pending";
  if (score >= 8) return "strong";
  if (score >= 6) return "neutral";
  return "weak";
}

function renderScoreCards(scores) {
  el.scoreGrid.innerHTML = scores
    .map((card) => {
      const score = card.display_score ?? card.score ?? "待评";
      const classScore = card.id === "risk" ? card.risk_score : card.score;
      const evidenceItems = card.evidence || [];
      const resultEvidence = evidenceItems.filter(
        (item) => item.startsWith("未达标") || item.startsWith("待取数") || item.startsWith("核心条件")
      );
      const contextEvidence = evidenceItems.filter((item) => !resultEvidence.includes(item));
      const visibleEvidence = [...contextEvidence.slice(0, 1), ...resultEvidence.slice(0, 2)];
      const metrics = Object.entries(card.metrics || {})
        .slice(0, 5)
        .map(
          ([key, value]) => `
            <li>
              <span>${key}${metricSource(value)}</span>
              <strong>${metricValue(value)}</strong>
            </li>
          `
        )
        .join("");
      const evidence = visibleEvidence.map((item) => `<p>${item}</p>`).join("");
      return `
        <article class="score-card ${scoreClass(classScore)}">
          <div class="score-head">
            <div>
              <h3>${card.name}</h3>
              <span>${card.method} · 置信度 ${card.confidence}</span>
            </div>
            <strong>${score}</strong>
          </div>
          <ul>${metrics}</ul>
          <div class="evidence">${evidence}</div>
        </article>
      `;
    })
    .join("");
}

function renderList(target, items, renderer, emptyText) {
  target.innerHTML = items && items.length ? items.slice(0, 6).map(renderer).join("") : empty(emptyText);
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

function renderGroupCalibration(summary) {
  const groups = Object.entries(summary.group_summary || {});
  if (!el.groupCalibration) return;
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
  if (!el.buildProgress || !el.buildProgressSummary) return;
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
  if (!el.backtestSummary || !el.backtestTable) return;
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
  const shouldRefresh = (readiness.building || 0) > 0 || (readiness.queue_size || 0) > 0;
  if (backtestRefreshTimer) window.clearTimeout(backtestRefreshTimer);
  if (!shouldRefresh) return;
  backtestRefreshTimer = window.setTimeout(() => {
    loadBacktest().catch((error) => {
      if (el.backtestSummary) el.backtestSummary.textContent = error.message;
    });
  }, 15000);
}

async function loadBacktest() {
  const response = await fetch("/api/backtest");
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "回测失败");
  renderBacktest(data);
  scheduleBacktestRefresh(data);
}

function sentimentLabel(sentiment) {
  if (sentiment === "risk") return "风险";
  if (sentiment === "positive") return "正向";
  return "观察";
}

function render(data) {
  const quote = data.quote;
  const company = data.company || {};
  const companyType = data.company_type || {};
  const dates = data.data_dates || {};
  const valuationHistory = data.valuation_history || {};
  const financials = data.latest_financials || {};
  const external = data.external || {};
  const qualitative = data.qualitative_evidence || { items: [] };
  const concepts = external.concepts || { tags: [] };
  const change = Number(quote.change_percent || 0);
  const readiness = data.readiness || {};

  el.stockCode.textContent = quote.code;
  el.stockName.textContent = quote.name;
  el.companyMeta.textContent = [
    company.industry,
    companyType.name ? `类型 ${companyType.name}` : "",
    company.list_date ? `上市 ${company.list_date}` : "",
  ]
    .filter(Boolean)
    .join(" · ");
  el.stockPrice.textContent = n(quote.price);
  el.stockChange.textContent = `${n(quote.change_amount)} / ${pct(quote.change_percent)}`;
  el.stockChange.className = change >= 0 ? "up" : "down";
  el.totalScore.textContent = data.total_score ? `${data.total_score}/10` : readiness.core_ready === false ? "建档中" : "-";
  el.conclusion.textContent = data.conclusion || "-";
  el.dateLine.textContent = [
    dates.quote_as_of ? `行情 ${dates.quote_as_of}` : "",
    dates.income_statement ? `财报 ${dates.income_statement}` : "",
    dates.latest_report ? `研报 ${dates.latest_report}` : "",
    dates.latest_announcement ? `公告 ${dates.latest_announcement}` : "",
  ]
    .filter(Boolean)
    .join(" · ");

  renderScoreCards(data.scores || []);
  el.financialDate.textContent = dates.income_statement ? `报告期 ${dates.income_statement}` : "";

  el.financialList.innerHTML = rows([
    ["营业收入", yi(financials.revenue)],
    ["净利润", yi(financials.net_profit)],
    ["经营现金流", yi(financials.operating_cash_flow)],
    ["总资产", yi(financials.total_assets)],
    ["总负债", yi(financials.total_liabilities)],
  ]);

  el.valuationList.innerHTML = rows([
    ["PE TTM", n(quote.pe_ttm)],
    ["PE历史分位", valuationHistory.percentile === null || valuationHistory.percentile === undefined ? "-" : `${n(valuationHistory.percentile, 1)}%`],
    ["静态 PE", n(quote.pe_static)],
    ["PB", n(quote.pb)],
    ["总市值", `${n(quote.market_cap_yi)} 亿`],
    ["流通市值", `${n(quote.float_market_cap_yi)} 亿`],
  ]);

  el.conceptCount.textContent = `${concepts.total || 0} 项`;
  el.conceptTags.innerHTML = (concepts.tags || []).slice(0, 18).map((tag) => `<span>${tag}</span>`).join("") || empty("暂无数据");

  el.qualitativeCount.textContent = [
    `风险 ${qualitative.risk_count || 0}`,
    `观察 ${qualitative.watch_count || 0}`,
    `正向 ${qualitative.positive_count || 0}`,
  ].join(" · ");
  renderList(
    el.qualitativeList,
    qualitative.items || [],
    (item) => {
      const body = `
        <strong><b class="signal ${item.sentiment || "watch"}">${sentimentLabel(item.sentiment)}</b>${item.title || "-"}</strong>
        <span>${item.date || "-"} · ${item.category || "-"} · ${item.source || "-"}</span>
      `;
      return item.url
        ? `<a class="list-item" href="${item.url}" target="_blank" rel="noreferrer">${body}</a>`
        : `<div class="list-item">${body}</div>`;
    },
    "暂无定性线索"
  );

  el.sourceStatus.innerHTML = (data.data_status || [])
    .map((item) => {
      const state = !item.ok ? "失败" : item.fallback ? "降级" : item.cache_stale ? "缓存兜底" : item.cached ? "缓存" : "实时";
      const cls = !item.ok ? "bad" : item.fallback || item.cache_stale ? "warn" : "ok";
      const asOf = item.as_of ? ` · ${item.as_of}` : "";
      return `<div class="${cls}"><span>${item.label || item.name}${asOf}</span><strong>${state}</strong></div>`;
    })
    .join("");

  renderList(
    el.reportsList,
    external.reports || [],
    (item) => `
      <div class="list-item">
        <strong>${item.title || "-"}</strong>
        <span>日期 ${item.publish_date || "-"} · ${item.org || "-"} · ${item.rating || "-"}</span>
      </div>
    `,
    "暂无研报"
  );

  renderList(
    el.announcementsList,
    external.announcements || [],
    (item) => `
      <a class="list-item" href="${item.url}" target="_blank" rel="noreferrer">
        <strong>${item.title || "-"}</strong>
        <span>日期 ${item.date || "-"} · ${item.type || "-"}</span>
      </a>
    `,
    "暂无公告"
  );

  const dividends = (external.dividends || []).slice(0, 3).map((item) => ({
    title: `分红 ${item.bonus_rmb ?? "-"} 元/10股`,
    meta: `${item.date || "-"} · ${item.plan || "-"}`,
  }));
  const holders = (external.holders || []).slice(0, 2).map((item) => ({
    title: `股东户数 ${n(item.holder_num, 0)}`,
    meta: `日期 ${item.date || "-"} · 环比 ${pct(item.change_ratio)}`,
  }));
  const lockups = ((external.lockup || {}).upcoming || []).slice(0, 2).map((item) => ({
    title: `解禁 ${n(item.ratio)}%`,
    meta: `日期 ${item.date || "-"} · ${item.type || "-"}`,
  }));
  renderList(
    el.eventList,
    [...lockups, ...holders, ...dividends],
    (item) => `<div class="list-item"><strong>${item.title}</strong><span>${item.meta}</span></div>`,
    "暂无事件"
  );

  el.incomeTable.innerHTML = (data.statements?.income_statement || [])
    .slice(0, 8)
    .map((row) => {
      const profit = row["归属于母公司所有者的净利润"] ?? row["净利润"];
      return `
        <tr>
          <td>${row.report_date || "-"}</td>
          <td>${yi(row["营业收入"])}</td>
          <td>${yi(profit)}</td>
          <td>${pct((row["营业收入_yoy"] ?? 0) * 100)}</td>
        </tr>
      `;
    })
    .join("");

  resultBox.hidden = false;
}

async function loadResearch(code, pollCount = 0) {
  showStatus(pollCount ? "后台数据更新中，正在刷新缓存..." : "正在读取本地缓存...");
  resultBox.hidden = true;
  const response = await fetch(`/api/research/${encodeURIComponent(code)}`);
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "查询失败");
  render(data);
  if (data.refresh?.needed && pollCount < 5) {
    const readiness = data.readiness || {};
    const progress = readiness.total_count ? `已完成 ${readiness.ok_count}/${readiness.total_count}` : "";
    const missing = readiness.core_missing_labels?.length ? `核心缺失：${readiness.core_missing_labels.join("、")}` : "";
    showStatus([data.refresh.message || "后台更新中，当前展示缓存数据", progress, missing].filter(Boolean).join(" · "));
    window.setTimeout(() => {
      loadResearch(code, pollCount + 1).catch((error) => showStatus(error.message));
    }, 12000);
  } else {
    hideStatus();
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await loadResearch(codeInput.value.trim());
  } catch (error) {
    showStatus(error.message);
  }
});

loadResearch(codeInput.value).catch((error) => showStatus(error.message));
if (el.backtestSummary && el.backtestTable) {
  loadBacktest().catch((error) => {
    if (el.backtestSummary) el.backtestSummary.textContent = error.message;
  });
}
