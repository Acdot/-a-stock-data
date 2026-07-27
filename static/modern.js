const form = document.querySelector("#search-form");
const codeInput = document.querySelector("#stock-code");
const statusBox = document.querySelector("#status");
const resultBox = document.querySelector("#result");
const radarCanvas = document.querySelector("#radar-canvas");

const el = {
  stockCode: document.querySelector("#stock-code-label"),
  stockName: document.querySelector("#stock-name"),
  companyMeta: document.querySelector("#company-meta"),
  companyTypeChip: document.querySelector("#company-type-chip"),
  dataFreshness: document.querySelector("#data-freshness"),
  marketCap: document.querySelector("#market-cap"),
  stockPrice: document.querySelector("#stock-price"),
  stockChange: document.querySelector("#stock-change"),
  totalScore: document.querySelector("#total-score"),
  conclusion: document.querySelector("#conclusion"),
  rubricVersion: document.querySelector("#rubric-version"),
  aiButton: document.querySelector("#ai-button"),
  refreshAiButton: document.querySelector("#refresh-ai-button"),
  exportImageButton: document.querySelector("#export-image-button"),
  printReportMeta: document.querySelector("#print-report-meta"),
  overviewAsOf: document.querySelector("#overview-as-of"),
  overviewNarrative: document.querySelector("#overview-narrative"),
  overviewStrengths: document.querySelector("#overview-strengths"),
  overviewValuation: document.querySelector("#overview-valuation"),
  overviewTensions: document.querySelector("#overview-tensions"),
  overviewTracking: document.querySelector("#overview-tracking"),
  businessModelSummary: document.querySelector("#business-model-summary"),
  businessModelGrid: document.querySelector("#business-model-grid"),
  jobProgress: document.querySelector("#job-progress"),
  jobStage: document.querySelector("#job-stage"),
  jobPercent: document.querySelector("#job-percent"),
  jobProgressBar: document.querySelector("#job-progress-bar"),
  jobDetail: document.querySelector("#job-detail"),
  loadingShell: document.querySelector("#loading-shell"),
  dimensionList: document.querySelector("#dimension-list"),
  riskContent: document.querySelector("#risk-content"),
  scenarioValuationHorizon: document.querySelector("#scenario-valuation-horizon"),
  scenarioValuationNote: document.querySelector("#scenario-valuation-note"),
  scenarioValuationContent: document.querySelector("#scenario-valuation-content"),
};

function normalizeStockCode(value) {
  const text = String(value || "").trim().toUpperCase().replaceAll(" ", "");
  if (/^\d{6}$/.test(text)) return text;
  const match = text.match(/^(?:HK)?(\d{1,5})(?:\.HK)?$/);
  if (!match) return null;
  const digits = match[1].padStart(5, "0");
  return digits === "00000" ? null : `HK${digits}`;
}

const savedCode = window.localStorage.getItem("modernStockCode");
const normalizedSavedCode = normalizeStockCode(savedCode);
if (normalizedSavedCode) codeInput.value = normalizedSavedCode;

let currentCode = codeInput.value;
let currentData = null;
let jobPollTimer = null;
let jobPollCode = null;
let reportIndexObserver = null;

const DIMENSION_STYLES = {
  financial_resilience: { color: "#0b5f5b", open: "#edf4f2" },
  moat_quality: { color: "#0b5f5b", open: "#edf4f2" },
  growth_potential: { color: "#0b5f5b", open: "#edf4f2" },
  valuation_safety: { color: "#0b5f5b", open: "#edf4f2" },
  governance_capital: { color: "#0b5f5b", open: "#edf4f2" },
};

const DIMENSION_KICKERS = {
  financial_resilience: "01 / Financial Resilience",
  moat_quality: "02 / Moat Quality",
  growth_potential: "03 / Growth Potential",
  valuation_safety: "04 / Valuation Safety",
  governance_capital: "05 / Governance & Capital",
};

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function n(value, digits = 1) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "-";
  return Number(value).toLocaleString("zh-CN", { maximumFractionDigits: digits });
}

function pct(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "-";
  return `${n(value, 2)}%`;
}

function currencyYiUnit(currency) {
  const text = String(currency || "").toUpperCase();
  if (text.includes("HKD") || text.includes("港")) return "亿港元";
  if (text.includes("USD") || text.includes("美")) return "亿美元";
  return "亿元";
}

function marketCapText(quote) {
  const value = Number(quote?.market_cap_yi);
  if (!Number.isFinite(value) || value <= 0) return "-";
  const digits = value >= 1000 ? 0 : value >= 100 ? 1 : 2;
  return `${n(value, digits)}${currencyYiUnit(quote?.currency)}`;
}

function shortDate(value) {
  const text = String(value || "").trim();
  if (!text) return "";
  return text.slice(0, 10).replaceAll("-", ".");
}

function scoreTone(score) {
  if (score === null || score === undefined) return "pending";
  if (score < 6) return "low";
  if (score < 8) return "mid";
  return "high";
}

function conciseText(value, limit = 110) {
  const text = String(value || "").trim();
  if (!text) return "";
  const sentence = text.split(/(?<=[。！？；])/u)[0] || text;
  return sentence.length > limit ? `${sentence.slice(0, limit)}…` : sentence;
}

function overviewLines(items) {
  return items
    .filter(Boolean)
    .map((item) => `<p>${escapeHtml(item)}</p>`)
    .join("");
}

function setStatus(message, state = "neutral") {
  statusBox.textContent = message;
  statusBox.dataset.state = state;
}

function setLoading(loading) {
  el.loadingShell.hidden = !loading;
}

function initReportIndex() {
  if (reportIndexObserver) reportIndexObserver.disconnect();
  const links = [...document.querySelectorAll(".report-index a[href^='#']")];
  const sections = links
    .map((link) => document.querySelector(link.getAttribute("href")))
    .filter(Boolean);
  if (!links.length || !sections.length || !("IntersectionObserver" in window)) return;
  reportIndexObserver = new IntersectionObserver(
    (entries) => {
      const visible = entries
        .filter((entry) => entry.isIntersecting)
        .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];
      if (!visible) return;
      links.forEach((link) => {
        const active = link.getAttribute("href") === `#${visible.target.id}`;
        link.classList.toggle("active", active);
        if (active) link.setAttribute("aria-current", "location");
        else link.removeAttribute("aria-current");
      });
    },
    { rootMargin: "-18% 0px -68% 0px", threshold: [0.05, 0.2, 0.5] }
  );
  sections.forEach((section) => reportIndexObserver.observe(section));
}

function renderInvestmentOverview(data) {
  const dimensions = data.dimensions || [];
  const dimensionMap = new Map(dimensions.map((item) => [item.id, item]));
  const overview = data.investment_overview || {};
  const ranked = dimensions
    .filter((item) => Number.isFinite(Number(item.score)))
    .sort((a, b) => Number(b.score) - Number(a.score));
  const strengths = ranked.slice(0, 2).map((item) => {
    const detail = conciseText(item.ai_reason || item.ai_summary, 88);
    return `${item.name} ${n(item.score, 0)}分${detail ? `：${detail}` : ""}`;
  });
  const valuation = dimensionMap.get("valuation_safety") || {};
  const governance = dimensionMap.get("governance_capital") || {};
  const growth = dimensionMap.get("growth_potential") || {};
  const nonFundamentalRisk = /股东户数|筹码|大宗交易|折价|换手|技术面/u;
  const risks = [
    ...(growth.ai_risks || []),
    ...(data.risk_alerts || []),
  ]
    .filter((item) => !nonFundamentalRisk.test(String(item || "")))
    .map((item) => conciseText(item, 88))
    .filter((item, index, list) => item && list.indexOf(item) === index);
  const tracking = [
    ...(governance.tracking || []),
    ...risks,
  ]
    .filter((item) => !nonFundamentalRisk.test(String(item || "")))
    .map((item) => conciseText(item, 88))
    .filter((item, index, list) => item && list.indexOf(item) === index)
    .slice(0, 3);

  el.overviewNarrative.textContent =
    overview.overall ||
    `公司综合评分为${n(data.total_score, 1)}分，${data.conclusion || "需要结合核心模块进一步复核"}。`;
  el.overviewAsOf.textContent = overview.as_of ? `分析日期 ${shortDate(overview.as_of)}` : "";
  el.overviewStrengths.innerHTML = overviewLines(strengths.length ? strengths : ["当前尚未形成明确优势判断"]);
  el.overviewValuation.textContent =
    conciseText(valuation.ai_summary || valuation.ai_reason, 140) ||
    `估值安全垫评分为${n(valuation.score, 0)}分，需结合盈利兑现情况持续复核。`;
  el.overviewTensions.innerHTML = overviewLines(risks.slice(0, 2).length ? risks.slice(0, 2) : ["当前未发现明确风险红线"]);
  el.overviewTracking.innerHTML = overviewLines(tracking.length ? tracking : ["持续跟踪盈利、现金流和估值变化"]);
}

function renderBusinessModel(data) {
  const model = data.business_model || {};
  const items = model.items || [];
  el.businessModelSummary.textContent =
    model.summary || "生成完整 AI 评分后，将从年报、研报和公告中还原公司的产品、客户、收入方式与现金流来源。";
  el.businessModelSummary.classList.toggle("muted-text", !model.summary);
  el.businessModelGrid.innerHTML = items.length
    ? items
        .map(
          (item) => `
            <article class="business-model-item">
              <span>${escapeHtml(item.dimension || "-")}</span>
              <strong>${escapeHtml(item.finding || "材料未披露")}</strong>
              ${item.comment ? `<p>${escapeHtml(item.comment)}</p>` : ""}
            </article>
          `
        )
        .join("")
    : `
      <article class="business-model-item empty">
        <span>商业模式</span>
        <strong>等待完整材料分析</strong>
        <p>该部分不参与评分，用于解释后续五个维度的商业背景。</p>
      </article>
    `;
}

function metricValue(metric) {
  if (!metric || typeof metric !== "object") return "-";
  const value = metric.value;
  if (value === null || value === undefined || value === "") return "-";
  if (typeof value === "string") return `${value}${metric.unit || ""}`;
  return `${n(value, 2)}${metric.unit || ""}`;
}

function renderFinancialResilience(item) {
  const comments = item.ai_metric_comments || {};
  const metricRows = Object.entries(item.metrics || {})
    .map(([key, value]) => {
      const comment = comments[key] || "生成 AI 评分后显示该指标的原因解释。";
      const muted = comments[key] ? "" : " muted-text";
      return `
        <tr>
          <td>${escapeHtml(key)}</td>
          <td><strong>${escapeHtml(metricValue(value))}</strong></td>
          <td class="${muted}">${escapeHtml(comment)}</td>
        </tr>
      `;
    })
    .join("");
  const summary = item.ai_summary || "生成 AI 评分后显示财务抗压性的综述和总分解释。";
  const summaryMuted = item.ai_summary ? "" : " muted";

  return `
    <article id="dimension-financial-resilience" class="dimension-card financial-card ${scoreTone(item.score)}">
      <div class="dimension-head">
        <div>
          <span class="dimension-kicker">${DIMENSION_KICKERS.financial_resilience}</span>
          <h4>${escapeHtml(item.name)}</h4>
        </div>
        <strong>${n(item.score, 0)}</strong>
      </div>
      <div class="resilience-table-wrap">
        <table class="resilience-table">
          <thead>
            <tr>
              <th>核心指标</th>
              <th>数值</th>
              <th>AI 点评</th>
            </tr>
          </thead>
          <tbody>${metricRows}</tbody>
        </table>
      </div>
      <div class="ai-note${summaryMuted}">
        <strong>AI 总结</strong>
        <p>${escapeHtml(summary)}</p>
      </div>
    </article>
  `;
}

function renderMoatQuality(item) {
  const rows = (item.analysis_rows || [])
    .map((row) => {
      const comment = row.comment || "生成 AI 评分后显示该维度的护城河解释。";
      const muted = row.comment ? "" : " muted-text";
      return `
        <tr>
          <td>${escapeHtml(row.metric || "-")}</td>
          <td><strong>${escapeHtml(row.value || "-")}</strong></td>
          <td class="${muted}">${escapeHtml(comment)}</td>
        </tr>
      `;
    })
    .join("");
  const fallbackRows = Object.entries(item.metrics || {})
    .map(
      ([key, value]) => `
        <tr>
          <td>${escapeHtml(key)}</td>
          <td><strong>${escapeHtml(metricValue(value))}</strong></td>
          <td class="muted-text">生成 AI 评分后显示该维度的护城河解释。</td>
        </tr>
      `
    )
    .join("");
  const summary = item.ai_summary || item.ai_reason || "生成 AI 评分后显示护城河质量的综述和总分解释。";
  const summaryMuted = item.ai_summary || item.ai_reason ? "" : " muted";
  const aiEvidence = (item.ai_evidence || []).slice(0, 3).map((text) => `<li>${escapeHtml(text)}</li>`).join("");

  return `
    <article id="dimension-moat-quality" class="dimension-card moat-card ${scoreTone(item.score)}">
      <div class="dimension-head">
        <div>
          <span class="dimension-kicker">${DIMENSION_KICKERS.moat_quality}</span>
          <h4>${escapeHtml(item.name)}</h4>
        </div>
        <strong>${n(item.score, 0)}</strong>
      </div>
      <div class="resilience-table-wrap">
        <table class="resilience-table">
          <thead>
            <tr>
              <th>核心维度</th>
              <th>数值或业务特点</th>
              <th>AI 点评</th>
            </tr>
          </thead>
          <tbody>${rows || fallbackRows}</tbody>
        </table>
      </div>
      <div class="ai-note${summaryMuted}">
        <strong>AI 总结</strong>
        <p>${escapeHtml(summary)}</p>
        ${aiEvidence ? `<ul>${aiEvidence}</ul>` : ""}
      </div>
    </article>
  `;
}

function renderGrowthPotential(item) {
  const financialGrowth =
    item.is_financial_growth ||
    /金融|保险|银行|券商|综合金融/u.test(`${item.name || ""} ${item.method || ""}`);
  const historyHeaders = financialGrowth
    ? ["业务线", "规模/收入指标", "价值率/成本率", "利润/价值线索", "规模/地位", "AI点评"]
    : ["产品/业务", "营收表现", "毛利率表现", "毛利/利润线索", "占比/规模", "AI点评"];
  const forecastHeaders = financialGrowth
    ? ["业务线", "规模增长判断", "盈利质量判断", "依据", "风险", "置信度"]
    : ["产品/业务", "收入判断", "毛利率判断", "依据", "风险", "置信度"];
  const historicalRows = (item.historical_rows || [])
    .map(
      (row) => `
        <tr>
          <td>${escapeHtml(row.business || "-")}</td>
          <td>${escapeHtml(row.revenue_history || "材料未披露")}</td>
          <td>${escapeHtml(row.gross_margin_history || "材料未披露")}</td>
          <td>${escapeHtml(row.profit_history || "材料未披露")}</td>
          <td>${escapeHtml(row.share_or_scale || "材料未披露")}</td>
          <td>${escapeHtml(row.comment || "")}</td>
        </tr>
      `
    )
    .join("");
  const forecastRows = (item.forecast_rows || [])
    .map(
      (row) => `
        <tr>
          <td>${escapeHtml(row.business || "-")}</td>
          <td>${escapeHtml(row.revenue_outlook || "-")}</td>
          <td>${escapeHtml(row.margin_outlook || "-")}</td>
          <td>${escapeHtml(row.basis || "-")}</td>
          <td>${escapeHtml(row.risk || "-")}</td>
          <td>${escapeHtml(row.confidence || "-")}</td>
        </tr>
      `
    )
    .join("");
  const summary = item.ai_summary || item.ai_reason || "生成 AI 评分后显示增长潜力的综述和未来1-3年判断。";
  const summaryMuted = item.ai_summary || item.ai_reason ? "" : " muted";
  const aiEvidence = (item.ai_evidence || []).slice(0, 3).map((text) => `<li>${escapeHtml(text)}</li>`).join("");
  const aiRisks = (item.ai_risks || []).slice(0, 3).map((text) => `<li>${escapeHtml(text)}</li>`).join("");
  const capitalQualityRows = (item.capital_quality_rows || [])
    .map(
      (row) => `
        <tr>
          <td>${escapeHtml(row.dimension || "-")}</td>
          <td><strong>${escapeHtml(row.status || "材料未披露")}</strong></td>
          <td>${escapeHtml(row.comment || "")}</td>
        </tr>
      `
    )
    .join("");
  const capitalQualitySummary =
    item.capital_quality_summary ||
    "生成完整 AI 评分后，将结合资本开支、营运资金和自由现金流判断增长是否能够自我造血。";

  return `
    <article id="dimension-growth-potential" class="dimension-card growth-card ${scoreTone(item.score)}">
      <div class="dimension-head">
        <div>
          <span class="dimension-kicker">${DIMENSION_KICKERS.growth_potential}</span>
          <h4>${escapeHtml(item.name)}</h4>
        </div>
        <strong>${n(item.score, 0)}</strong>
      </div>
      <div class="growth-table-block">
        <div class="table-title">
          <strong>历史产品/业务拆解</strong>
        </div>
        <div class="resilience-table-wrap">
          <table class="resilience-table growth-table">
            <thead>
              <tr>
                ${historyHeaders.map((label) => `<th>${escapeHtml(label)}</th>`).join("")}
              </tr>
            </thead>
            <tbody>${historicalRows}</tbody>
          </table>
        </div>
      </div>
      <div class="growth-table-block">
        <div class="table-title">
          <strong>未来 1-3 年增长判断</strong>
        </div>
        <div class="resilience-table-wrap">
          <table class="resilience-table growth-table">
            <thead>
              <tr>
                ${forecastHeaders.map((label) => `<th>${escapeHtml(label)}</th>`).join("")}
              </tr>
            </thead>
            <tbody>${forecastRows}</tbody>
          </table>
        </div>
      </div>
      <div class="growth-table-block capital-quality-block">
        <div class="table-title">
          <strong>增长质量与资金需求</strong>
        </div>
        <div class="resilience-table-wrap">
          <table class="resilience-table">
            <thead>
              <tr>
                <th>核心维度</th>
                <th>当前状态</th>
                <th>AI 点评</th>
              </tr>
            </thead>
            <tbody>
              ${
                capitalQualityRows ||
                `<tr><td>资金效率</td><td><strong>等待材料分析</strong></td><td>${escapeHtml(capitalQualitySummary)}</td></tr>`
              }
            </tbody>
          </table>
        </div>
        <p class="capital-quality-summary">${escapeHtml(capitalQualitySummary)}</p>
      </div>
      <div class="ai-note${summaryMuted}">
        <strong>AI 总结</strong>
        <p>${escapeHtml(summary)}</p>
        ${aiEvidence ? `<ul>${aiEvidence}</ul>` : ""}
        ${aiRisks ? `<ul class="risk-lines">${aiRisks}</ul>` : ""}
      </div>
    </article>
  `;
}

function renderValuationSafety(item) {
  const analysisRows = (item.analysis_rows || [])
    .map((row) => {
      const comment = row.comment || "生成 AI 评分后显示该估值维度的解释。";
      const muted = row.comment ? "" : " muted-text";
      return `
        <tr>
          <td>${escapeHtml(row.dimension || "-")}</td>
          <td><strong>${escapeHtml(row.status || "材料不足")}</strong></td>
          <td class="${muted}">${escapeHtml(comment)}</td>
        </tr>
      `;
    })
    .join("");
  const scenarioRows = (item.scenario_rows || [])
    .map(
      (row) => `
        <tr>
          <td><strong>${escapeHtml(row.scenario || "-")}</strong></td>
          <td>${escapeHtml(row.trigger || "-")}</td>
          <td>${escapeHtml(row.valuation_view || "-")}</td>
          <td>${escapeHtml(row.risk || "-")}</td>
        </tr>
      `
    )
    .join("");
  const summary = item.ai_summary || "生成 AI 评分后显示估值安全垫的综述、关键盈利假设和总分解释。";
  const summaryMuted = item.ai_summary ? "" : " muted";

  return `
    <article id="dimension-valuation-safety" class="dimension-card valuation-card ${scoreTone(item.score)}">
      <div class="dimension-head">
        <div>
          <span class="dimension-kicker">${DIMENSION_KICKERS.valuation_safety}</span>
          <h4>${escapeHtml(item.name)}</h4>
        </div>
        <strong>${n(item.score, 0)}</strong>
      </div>
      <div class="valuation-table-block">
        <div class="table-title">
          <strong>核心估值判断</strong>
        </div>
        <div class="resilience-table-wrap">
          <table class="resilience-table">
            <thead>
              <tr>
                <th>核心维度</th>
                <th>当前估值状态</th>
                <th>AI 点评</th>
              </tr>
            </thead>
            <tbody>${analysisRows}</tbody>
          </table>
        </div>
      </div>
      <div class="valuation-table-block">
        <div class="table-title">
          <strong>估值情景</strong>
        </div>
        <div class="resilience-table-wrap">
          <table class="resilience-table scenario-table">
            <thead>
              <tr>
                <th>情景</th>
                <th>触发条件</th>
                <th>估值判断</th>
                <th>主要风险</th>
              </tr>
            </thead>
            <tbody>${scenarioRows}</tbody>
          </table>
        </div>
      </div>
      <div class="ai-note${summaryMuted}">
        <strong>AI 估值总结</strong>
        <p>${escapeHtml(summary)}</p>
      </div>
    </article>
  `;
}

function renderGovernanceCapital(item) {
  const analysisRows = (item.analysis_rows || [])
    .map((row) => {
      const comment = row.comment || "生成 AI 评分后显示该维度的材料分析。";
      const muted = row.comment ? "" : " muted-text";
      return `
        <tr>
          <td>${escapeHtml(row.dimension || "-")}</td>
          <td><strong>${escapeHtml(row.status || "材料不足")}</strong></td>
          <td class="${muted}">${escapeHtml(comment)}</td>
        </tr>
      `;
    })
    .join("");
  const summary = item.ai_summary || "生成 AI 评分后显示资本配置、股东利益保护、治理规范和战略执行的综合评价。";
  const summaryMuted = item.ai_summary ? "" : " muted";
  const redFlags = (item.red_flags || []).map((text) => `<li>${escapeHtml(text)}</li>`).join("");
  const tracking = (item.tracking || []).map((text) => `<li>${escapeHtml(text)}</li>`).join("");

  return `
    <article id="dimension-governance-capital" class="dimension-card governance-card ${scoreTone(item.score)}">
      <div class="dimension-head">
        <div>
          <span class="dimension-kicker">${DIMENSION_KICKERS.governance_capital}</span>
          <h4>${escapeHtml(item.name)}</h4>
        </div>
        <strong>${n(item.score, 0)}</strong>
      </div>
      <div class="resilience-table-wrap">
        <table class="resilience-table">
          <thead>
            <tr>
              <th>核心维度</th>
              <th>事实与结果</th>
              <th>AI 点评</th>
            </tr>
          </thead>
          <tbody>${analysisRows}</tbody>
        </table>
      </div>
      <div class="ai-note${summaryMuted}">
        <strong>AI 总结</strong>
        <p>${escapeHtml(summary)}</p>
      </div>
      ${
        redFlags
          ? `<div class="governance-list warning-list"><strong>重大治理红线</strong><ul>${redFlags}</ul></div>`
          : ""
      }
      ${
        tracking
          ? `<div class="governance-list"><strong>未来跟踪事项</strong><ul>${tracking}</ul></div>`
          : ""
      }
    </article>
  `;
}

function renderDimensions(data) {
  el.dimensionList.innerHTML = (data.dimensions || [])
    .map((item) => {
      if (item.id === "financial_resilience") return renderFinancialResilience(item);
      if (item.id === "moat_quality") return renderMoatQuality(item);
      if (item.id === "growth_potential") return renderGrowthPotential(item);
      if (item.id === "valuation_safety") return renderValuationSafety(item);
      if (item.id === "governance_capital") return renderGovernanceCapital(item);
      const metrics = Object.entries(item.metrics || {})
        .slice(0, 3)
        .map(
          ([key, value]) => `
            <div class="metric-row">
              <span>${escapeHtml(key)}</span>
              <strong>${escapeHtml(metricValue(value))}</strong>
            </div>
          `
        )
        .join("");
      const aiEvidence = (item.ai_evidence || []).slice(0, 2).map((text) => `<li>${escapeHtml(text)}</li>`).join("");
      const aiRisks = (item.ai_risks || []).slice(0, 2).map((text) => `<li>${escapeHtml(text)}</li>`).join("");
      return `
        <article class="dimension-card ${scoreTone(item.score)}">
          <div class="dimension-head">
            <div>
              <h4>${escapeHtml(item.name)}</h4>
            </div>
            <strong>${n(item.score, 0)}</strong>
          </div>
          <div class="score-breakdown">
            <span>规则分 <b>${n(item.rule_score, 0)}</b></span>
            <span>AI分 <b>${n(item.ai_score, 0)}</b></span>
            <span>权重 <b>${n((item.weight || 0) * 100, 0)}%</b></span>
          </div>
          <div class="metric-grid">${metrics}</div>
          ${
            item.ai_reason
              ? `<div class="ai-note"><strong>AI 判断</strong><p>${escapeHtml(item.ai_reason)}</p>${aiEvidence ? `<ul>${aiEvidence}</ul>` : ""}${aiRisks ? `<ul class="risk-lines">${aiRisks}</ul>` : ""}</div>`
              : `<div class="ai-note muted"><strong>AI 判断</strong><p>尚未生成 AI 合成评分，当前显示规则底座。</p></div>`
          }
        </article>
      `;
    })
    .join("");
}

function renderRisks(data) {
  const risks = data.risk_alerts || [];
  const reverse = data.reverse_validation || {};
  const failureConditions = reverse.failure_conditions || [];
  const nextChecks = reverse.next_report_checks || [];
  const bearCase = reverse.bear_case || "生成完整 AI 评分后，将给出当前证据支持的最强看空逻辑。";
  const conditionRows = failureConditions.length
    ? failureConditions
        .map(
          (item) => `
            <tr>
              <td><strong>${escapeHtml(item.signal || "-")}</strong></td>
              <td>${escapeHtml(item.trigger || "-")}</td>
              <td>${escapeHtml(item.implication || "-")}</td>
            </tr>
          `
        )
        .join("")
    : `<tr><td><strong>投资逻辑失效信号</strong></td><td>等待完整材料分析</td><td>尚未形成可验证条件</td></tr>`;
  const riskItems = risks.length
    ? risks.map((item) => `<li>${escapeHtml(item)}</li>`).join("")
    : "<li>当前没有规则红线或明确的 AI 风险提示。</li>";
  const checkItems = nextChecks.length
    ? nextChecks.map((item) => `<li>${escapeHtml(item)}</li>`).join("")
    : "<li>持续复核核心业务增长、利润质量与现金流变化。</li>";

  el.riskContent.innerHTML = `
    <article class="bear-case">
      <span>最强看空逻辑</span>
      <p>${escapeHtml(bearCase)}</p>
    </article>
    <div class="failure-table-wrap">
      <table class="failure-table">
        <thead>
          <tr>
            <th>观察信号</th>
            <th>重审条件</th>
            <th>影响判断</th>
          </tr>
        </thead>
        <tbody>${conditionRows}</tbody>
      </table>
    </div>
    <div class="risk-review-grid">
      <article>
        <span>当前风险提示</span>
        <ul>${riskItems}</ul>
      </article>
      <article>
        <span>下一份报告重点检查</span>
        <ul>${checkItems}</ul>
      </article>
    </div>
  `;
}

function signedPct(value) {
  if (value === null || value === undefined || Number.isNaN(Number(value))) return "-";
  const number = Number(value);
  return `${number > 0 ? "+" : ""}${n(number, 1)}%`;
}

function valuationCurrencyPrefix(currency) {
  const code = String(currency || "").toUpperCase();
  if (code.includes("HKD")) return "HK$";
  if (code.includes("USD")) return "$";
  return "¥";
}

function renderScenarioValuation(data) {
  const valuation = data.scenario_valuation || {};
  const rows = valuation.rows || [];
  const prefix = valuationCurrencyPrefix(valuation.currency);
  el.scenarioValuationHorizon.textContent = valuation.horizon || "未来1-3年";
  el.scenarioValuationNote.textContent =
    valuation.method_note || "目标价值依据情景基本面变化和合理估值倍数计算，不构成目标价承诺。";
  const body = rows.length
    ? rows
        .map((row) => {
          const fundamental =
            row.fundamental_change_pct === null || row.fundamental_change_pct === undefined
              ? "材料不足"
              : `${row.fundamental_label || "基本面变化"} ${signedPct(row.fundamental_change_pct)}`;
          const probability =
            row.probability_pct === null || row.probability_pct === undefined
              ? "-"
              : `${n(row.probability_pct, 0)}%`;
          const multiple =
            row.target_multiple_low === null || row.target_multiple_high === null
              ? "材料不足"
              : `${n(row.target_multiple_low, 1)}-${n(row.target_multiple_high, 1)}x ${row.method || ""}`;
          const value = row.available
            ? `${prefix}${n(row.value_low, 2)}-${prefix}${n(row.value_high, 2)}`
            : "无法可靠估算";
          const upside = row.available
            ? `${signedPct(row.upside_low_pct)} 至 ${signedPct(row.upside_high_pct)}`
            : "-";
          return `
            <tr>
              <td><strong>${escapeHtml(row.scenario || "-")}</strong><small>${escapeHtml(row.trigger || "")}</small></td>
              <td><strong>${escapeHtml(probability)}</strong></td>
              <td>${escapeHtml(fundamental)}</td>
              <td>${escapeHtml(multiple)}</td>
              <td><strong>${escapeHtml(value)}</strong></td>
              <td>${escapeHtml(upside)}</td>
              <td>${escapeHtml(row.basis || row.risk || "材料不足")}</td>
            </tr>
          `;
        })
        .join("")
    : `
      <tr>
        <td><strong>待生成</strong></td>
        <td colspan="6">生成完整 AI 评分后显示悲观、基准和乐观情景下的估值区间。</td>
      </tr>
    `;
  el.scenarioValuationContent.innerHTML = `
    <div class="scenario-valuation-summary">
      <span>当前价格</span>
      <strong>${valuation.current_price ? `${prefix}${n(valuation.current_price, 2)}` : "-"}</strong>
    </div>
    <div class="scenario-valuation-table-wrap">
      <table class="scenario-valuation-table">
        <thead>
          <tr>
            <th>情景与触发条件</th>
            <th>情景概率</th>
            <th>基本面假设</th>
            <th>估值倍数</th>
            <th>推导价值区间</th>
            <th>相对现价</th>
            <th>假设依据</th>
          </tr>
        </thead>
        <tbody>${body}</tbody>
      </table>
    </div>
  `;
}

function drawRadar(data) {
  const dimensions = data.dimensions || [];
  const canvas = radarCanvas;
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  const cssWidth = Math.max(320, rect.width);
  const reportExporting = document.body.classList.contains("printing-report") || document.body.classList.contains("exporting-report-image");
  const cssHeight = reportExporting
    ? Math.max(300, rect.height)
    : Math.min(430, Math.max(340, cssWidth * 0.68));
  canvas.width = Math.floor(cssWidth * dpr);
  canvas.height = Math.floor(cssHeight * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  const width = cssWidth;
  const height = cssHeight;
  const printAccent = "#0b5f5b";
  const compact = width < 480;
  const cx = width / 2;
  const cy = height / 2 + 10;
  const radius = Math.min(width * (compact ? 0.25 : 0.31), height * (compact ? 0.28 : 0.31));
  const compactNames = {
    financial_resilience: "财务抗压",
    moat_quality: "护城河",
    growth_potential: "增长潜力",
    valuation_safety: "估值安全",
    governance_capital: "治理配置",
  };
  const count = dimensions.length || 5;
  const points = dimensions.map((item, index) => {
    const angle = -Math.PI / 2 + (Math.PI * 2 * index) / count;
    const value = Math.max(0, Math.min(10, Number(item.score || 0))) / 10;
    const style = DIMENSION_STYLES[item.id] || DIMENSION_STYLES.financial_resilience;
    const labelDistance = radius + (compact ? 34 : 45);
    const rawLabelX = cx + Math.cos(angle) * labelDistance;
    return {
      x: cx + Math.cos(angle) * radius * value,
      y: cy + Math.sin(angle) * radius * value,
      labelX: Math.max(compact ? 48 : 60, Math.min(width - (compact ? 48 : 60), rawLabelX)),
      labelY: cy + Math.sin(angle) * (radius + (compact ? 28 : 32)),
      axisX: cx + Math.cos(angle) * radius,
      axisY: cy + Math.sin(angle) * radius,
      name: compact ? compactNames[item.id] || item.name : item.name,
      score: item.score,
      color: reportExporting ? printAccent : style.color,
    };
  });

  ctx.clearRect(0, 0, width, height);
  ctx.lineWidth = 1;
  ctx.strokeStyle = reportExporting ? "#d7d9dc" : "#e1e3e8";

  for (let ring = 1; ring <= 5; ring += 1) {
    ctx.beginPath();
    points.forEach((point, index) => {
      const x = cx + (point.axisX - cx) * (ring / 5);
      const y = cy + (point.axisY - cy) * (ring / 5);
      if (index === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.closePath();
    ctx.stroke();
  }

  points.forEach((point) => {
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(point.axisX, point.axisY);
    ctx.strokeStyle = reportExporting ? "#e1e2e4" : "#e7e8ec";
    ctx.stroke();
  });

  ctx.beginPath();
  points.forEach((point, index) => {
    if (index === 0) ctx.moveTo(point.x, point.y);
    else ctx.lineTo(point.x, point.y);
  });
  ctx.closePath();
  ctx.fillStyle = "rgba(11, 95, 91, 0.10)";
  ctx.strokeStyle = printAccent;
  ctx.lineWidth = 2.2;
  ctx.fill();
  ctx.stroke();

  points.forEach((point) => {
    ctx.beginPath();
    ctx.arc(point.x, point.y, 4.5, 0, Math.PI * 2);
    ctx.fillStyle = point.color;
    ctx.fill();
    ctx.beginPath();
    ctx.arc(point.x, point.y, 7.5, 0, Math.PI * 2);
    ctx.strokeStyle = "rgba(255, 255, 255, 0.9)";
    ctx.lineWidth = 2;
    ctx.stroke();

    ctx.fillStyle = reportExporting ? "#25272b" : "#30333a";
    ctx.font = `${compact ? "600 11px" : "600 12px"} -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif`;
    ctx.textAlign = point.labelX < cx - 6 ? "right" : point.labelX > cx + 6 ? "left" : "center";
    ctx.fillText(point.name, point.labelX, point.labelY);
    ctx.fillStyle = point.color;
    ctx.font = `${compact ? "700 11px" : "700 12px"} -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif`;
    ctx.fillText(`${n(point.score, 0)} / 10`, point.labelX, point.labelY + 18);
  });
}

function render(data) {
  const quote = data.quote || {};
  const company = data.company || {};
  const companyType = data.company_type || {};
  const change = Number(quote.change_percent || 0);
  currentData = data;
  currentCode = data.code || quote.code || currentCode;

  el.stockCode.textContent = quote.code || data.code || "-";
  el.stockName.textContent = quote.name || company.name || "-";
  el.companyTypeChip.textContent = companyType.name || "";
  el.companyMeta.textContent = [company.industry, company.market || quote.market].filter(Boolean).join(" · ") || "行业分类待补充";
  const dates = data.data_dates || {};
  const freshness = [
    dates.quote_as_of ? `行情 ${shortDate(dates.quote_as_of)}` : "",
    dates.income_statement ? `年报 ${shortDate(dates.income_statement)}` : "",
    dates.latest_quarterly_statement
      ? `最新报表 ${shortDate(dates.latest_quarterly_statement)}`
      : "",
    dates.latest_announcement ? `公告 ${shortDate(dates.latest_announcement)}` : "",
  ].filter(Boolean);
  el.dataFreshness.textContent = freshness.join("  ·  ");
  el.marketCap.textContent = marketCapText(quote);
  el.stockPrice.textContent = `${quote.currency === "HKD" ? "HK$ " : ""}${n(quote.price, 2)}`;
  el.stockChange.textContent = `${n(quote.change_amount, 2)} / ${pct(quote.change_percent)}`;
  el.stockChange.className = change >= 0 ? "up" : "down";
  el.totalScore.textContent =
    data.total_score === null || data.total_score === undefined ? "-" : `${n(data.total_score, 2)}`;
  el.conclusion.textContent = data.conclusion || "-";
  el.rubricVersion.textContent = data.rubric_version || "-";
  el.printReportMeta.textContent = [
    `${quote.name || company.name || "-"}（${quote.code || data.code || "-"}）`,
    quote.market_cap_yi ? `总市值 ${marketCapText(quote)}` : "",
    dates.income_statement ? `年报 ${shortDate(dates.income_statement)}` : "",
    dates.latest_quarterly_statement
      ? `最新报表 ${shortDate(dates.latest_quarterly_statement)}`
      : "",
    `评分版本 ${data.rubric_version || "-"}`,
  ]
    .filter(Boolean)
    .join(" · ");
  el.exportImageButton.disabled = false;
  el.refreshAiButton.disabled = false;

  renderInvestmentOverview(data);
  renderBusinessModel(data);
  renderDimensions(data);
  renderRisks(data);
  renderScenarioValuation(data);
  resultBox.hidden = false;
  window.requestAnimationFrame(() => {
    drawRadar(data);
    initReportIndex();
  });
}

function stopJobPolling() {
  if (jobPollTimer) window.clearTimeout(jobPollTimer);
  jobPollTimer = null;
  jobPollCode = null;
}

function renderJobProgress(job) {
  const status = job.status || "idle";
  const active = status === "queued" || status === "running";
  const visible = status !== "idle";
  const progress = Math.max(0, Math.min(100, Number(job.progress || 0)));
  el.jobProgress.hidden = !visible;
  el.jobProgress.dataset.status = status;
  el.jobStage.textContent = job.stage_label || "准备完整评分";
  el.jobPercent.textContent = `${n(progress, 0)}%`;
  el.jobProgressBar.style.width = `${progress}%`;
  el.jobDetail.textContent = job.detail || "";
  el.aiButton.disabled = active;
  el.refreshAiButton.disabled = active;
  el.refreshAiButton.textContent = active && job.force ? "正在更新重生成" : "↻ 更新并重生成";
  if (active) {
    el.aiButton.textContent = "完整评分生成中";
  } else if (status === "completed") {
    el.aiButton.textContent = "完整评分已生成";
  } else if (status === "failed" || status === "interrupted") {
    el.aiButton.textContent = "重试完整 AI 评分";
  } else {
    el.aiButton.textContent = "生成完整 AI 评分";
  }
  if (visible) statusBox.textContent = job.stage_label || job.detail || "";
}

async function loadV2(code, { hideResult = true } = {}) {
  setStatus("正在读取公司评分", "loading");
  setLoading(true);
  if (hideResult) resultBox.hidden = true;
  try {
    const response = await fetch(`/api/v2-score/${encodeURIComponent(code)}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "读取失败");
    render(data);
    setStatus(data.ai?.score ? "完整评分已就绪" : "规则评分已读取，可生成完整 AI 评分", "success");
    return data;
  } finally {
    setLoading(false);
  }
}

async function getJobStatus(code) {
  const response = await fetch(`/api/v2-job/${encodeURIComponent(code)}`);
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "任务状态读取失败");
  return data;
}

async function pollV2Job(code) {
  jobPollCode = code;
  try {
    const job = await getJobStatus(code);
    if (jobPollCode !== code || currentCode !== code) return;
    renderJobProgress(job);
    if (job.status === "completed") {
      stopJobPolling();
      await loadV2(code, { hideResult: false });
      renderJobProgress(job);
      return;
    }
    if (job.status === "failed" || job.status === "interrupted" || job.status === "idle") {
      stopJobPolling();
      return;
    }
    jobPollTimer = window.setTimeout(() => pollV2Job(code), 2000);
  } catch (error) {
    stopJobPolling();
    el.aiButton.disabled = false;
    el.refreshAiButton.disabled = false;
    setStatus(error.message, "error");
  }
}

async function resumeV2Job(code) {
  const job = await getJobStatus(code);
  if (currentCode !== code) return;
  renderJobProgress(job);
  if (job.status === "queued" || job.status === "running") {
    pollV2Job(code);
  }
}

async function startV2Job(code, { force = false } = {}) {
  stopJobPolling();
  el.aiButton.disabled = true;
  el.refreshAiButton.disabled = true;
  const suffix = force ? "?force=true" : "";
  const response = await fetch(`/api/v2-job/${encodeURIComponent(code)}${suffix}`, { method: "POST" });
  const job = await response.json();
  if (!response.ok) throw new Error(job.detail || "完整评分任务启动失败");
  renderJobProgress(job);
  if (job.status === "completed" || job.already_completed) {
    await loadV2(code, { hideResult: false });
    renderJobProgress(job);
    return;
  }
  pollV2Job(code);
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const code = normalizeStockCode(codeInput.value);
  if (!code) {
    setStatus("请输入 6 位 A 股代码，或港股代码（如 00700）", "error");
    return;
  }
  codeInput.value = code;
  stopJobPolling();
  currentCode = code;
  window.localStorage.setItem("modernStockCode", code);
  loadV2(code)
    .then(() => resumeV2Job(code))
    .catch((error) => {
    setStatus(error.message, "error");
  });
});

el.aiButton.addEventListener("click", () => {
  startV2Job(currentCode).catch((error) => {
    el.aiButton.disabled = false;
    el.refreshAiButton.disabled = false;
    el.aiButton.textContent = "重试完整 AI 评分";
    setStatus(error.message, "error");
  });
});

el.refreshAiButton.addEventListener("click", () => {
  setStatus("正在更新基础数据并重新生成报告", "loading");
  startV2Job(currentCode, { force: true }).catch((error) => {
    el.aiButton.disabled = false;
    el.refreshAiButton.disabled = false;
    el.refreshAiButton.innerHTML = `<span aria-hidden="true">↻</span>更新并重生成`;
    setStatus(error.message, "error");
  });
});

function nextPaint() {
  return new Promise((resolve) => {
    window.requestAnimationFrame(() => window.requestAnimationFrame(resolve));
  });
}

function safeFileName(value) {
  return String(value || "")
    .trim()
    .replace(/[\\/:*?"<>|]/g, "_")
    .replace(/\s+/g, "_")
    .slice(0, 80) || "company";
}

function canvasToBlob(canvas) {
  return new Promise((resolve, reject) => {
    canvas.toBlob((blob) => {
      if (blob) resolve(blob);
      else reject(new Error("长图生成失败，浏览器没有返回图片文件"));
    }, "image/png");
  });
}

function reportImageScale() {
  const width = Math.max(1, resultBox.scrollWidth || resultBox.offsetWidth || 1200);
  const height = Math.max(1, resultBox.scrollHeight || resultBox.offsetHeight || 1800);
  const baseScale = Math.min(2, Math.max(1, window.devicePixelRatio || 1));
  const maxSide = 28000;
  const maxArea = 72000000;
  const sideScale = maxSide / Math.max(width, height);
  const areaScale = Math.sqrt(maxArea / (width * height));
  return Math.max(0.65, Math.min(baseScale, sideScale, areaScale));
}

function downloadBlob(blob, fileName) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = fileName;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1500);
}

async function exportReportImage() {
  if (!currentData || resultBox.hidden) return;
  if (typeof window.html2canvas !== "function") {
    throw new Error("长图组件没有加载成功，请刷新页面后重试");
  }

  const companyName = currentData.quote?.name || currentData.company?.name || currentCode;
  const originalText = el.exportImageButton.innerHTML;
  const originalDisabled = el.exportImageButton.disabled;
  const originalScrollY = window.scrollY;
  el.exportImageButton.disabled = true;
  el.exportImageButton.textContent = "正在生成长图";
  setStatus("正在生成长图，请稍等", "loading");
  document.body.classList.add("exporting-report-image");

  try {
    await document.fonts?.ready;
    await nextPaint();
    drawRadar(currentData);
    await nextPaint();
    const scale = reportImageScale();
    const canvas = await window.html2canvas(resultBox, {
      backgroundColor: "#eef0f3",
      scale,
      useCORS: true,
      allowTaint: false,
      logging: false,
      removeContainer: true,
      scrollX: 0,
      scrollY: -window.scrollY,
      windowWidth: Math.max(document.documentElement.scrollWidth, resultBox.scrollWidth),
      windowHeight: Math.max(document.documentElement.scrollHeight, resultBox.scrollHeight + 160),
    });
    const blob = await canvasToBlob(canvas);
    const fileName = `${safeFileName(companyName)}_${safeFileName(currentCode)}_估值研究长图.png`;
    downloadBlob(blob, fileName);
    setStatus("长图已生成", "success");
  } finally {
    document.body.classList.remove("exporting-report-image");
    el.exportImageButton.disabled = originalDisabled;
    el.exportImageButton.innerHTML = originalText;
    window.scrollTo(0, originalScrollY);
    if (currentData) drawRadar(currentData);
  }
}

el.exportImageButton.addEventListener("click", () => {
  exportReportImage().catch((error) => {
    setStatus(error.message || "长图生成失败", "error");
    el.exportImageButton.disabled = false;
    el.exportImageButton.innerHTML = `<span aria-hidden="true">↓</span>导出长图`;
    document.body.classList.remove("exporting-report-image");
    if (currentData) drawRadar(currentData);
  });
});

window.addEventListener("beforeprint", () => {
  document.body.classList.add("printing-report");
  if (currentData) drawRadar(currentData);
});

window.addEventListener("afterprint", () => {
  document.body.classList.remove("printing-report");
  if (currentData) drawRadar(currentData);
});

window.addEventListener("resize", () => {
  if (currentData && !resultBox.hidden) drawRadar(currentData);
});

loadV2(currentCode)
  .then(() => resumeV2Job(currentCode))
  .catch((error) => {
    setLoading(false);
    setStatus(error.message, "error");
  });
