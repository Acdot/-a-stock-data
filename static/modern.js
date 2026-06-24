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
  stockPrice: document.querySelector("#stock-price"),
  stockChange: document.querySelector("#stock-change"),
  totalScore: document.querySelector("#total-score"),
  conclusion: document.querySelector("#conclusion"),
  rubricVersion: document.querySelector("#rubric-version"),
  aiButton: document.querySelector("#ai-button"),
  aiMeta: document.querySelector("#ai-meta"),
  jobProgress: document.querySelector("#job-progress"),
  jobStage: document.querySelector("#job-stage"),
  jobPercent: document.querySelector("#job-percent"),
  jobProgressBar: document.querySelector("#job-progress-bar"),
  jobDetail: document.querySelector("#job-detail"),
  scorePolicy: document.querySelector("#score-policy"),
  dimensionList: document.querySelector("#dimension-list"),
  riskContent: document.querySelector("#risk-content"),
};

const savedCode = window.localStorage.getItem("modernStockCode");
if (/^\d{6}$/.test(savedCode || "")) codeInput.value = savedCode;

let currentCode = codeInput.value;
let currentData = null;
let jobPollTimer = null;
let jobPollCode = null;

const DIMENSION_STYLES = {
  financial_resilience: { color: "#246bfd", open: "#edf3ff" },
  moat_quality: { color: "#0f766e", open: "#edf8f6" },
  growth_potential: { color: "#b45309", open: "#fff5e9" },
  valuation_safety: { color: "#6d4aff", open: "#f2efff" },
  governance_capital: { color: "#4b5563", open: "#f0f2f5" },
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

function metricValue(metric) {
  if (!metric || typeof metric !== "object") return "-";
  const value = metric.value;
  if (value === null || value === undefined || value === "") return "-";
  if (typeof value === "string") return `${value}${metric.unit || ""}`;
  return `${n(value, 2)}${metric.unit || ""}`;
}

function renderPolicy(data) {
  const ai = data.ai || {};
  const dimensions = new Map((data.dimensions || []).map((item) => [item.id, item]));
  const generated = ai.score ? "已合成 AI 证据分" : "规则底座";
  el.aiMeta.textContent = ai.score
    ? `${generated} · ${ai.model || "-"}${ai.as_of ? ` · ${ai.as_of}` : ""}`
    : "默认展示规则底座，点击按钮后合成 AI 证据分";
  el.scorePolicy.innerHTML = [
    ["financial_resilience", "财务抗压性", "类型化规则评分"],
    ["moat_quality", "护城河质量", "护城河代理 50% + AI 证据 50%"],
    ["growth_potential", "增长潜力", "历史增长 40% + AI 证据 60%"],
    ["valuation_safety", "估值安全垫", "类型化估值规则 + AI 解释"],
    ["governance_capital", "治理与资本配置", "客观规则 60% + AI 证据 40%"],
  ]
    .map(([id, name, text]) => {
      const item = dimensions.get(id) || {};
      const style = DIMENSION_STYLES[id] || DIMENSION_STYLES.financial_resilience;
      return `
        <div class="policy-item" style="--dimension-color:${style.color}">
          <span class="policy-swatch" aria-hidden="true"></span>
          <div class="policy-copy">
            <strong>${name}</strong>
            <span>${text}</span>
          </div>
          <strong class="policy-score">${n(item.score, 0)}</strong>
        </div>
      `;
    })
    .join("");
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
          <p>${escapeHtml(item.method || "")}</p>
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

  return `
    <article id="dimension-growth-potential" class="dimension-card growth-card ${scoreTone(item.score)}">
      <div class="dimension-head">
        <div>
          <span class="dimension-kicker">${DIMENSION_KICKERS.growth_potential}</span>
          <h4>${escapeHtml(item.name)}</h4>
          <p>${escapeHtml(item.method || "")}</p>
        </div>
        <strong>${n(item.score, 0)}</strong>
      </div>
      <div class="growth-table-block">
        <div class="table-title">
          <strong>历史产品/业务拆解</strong>
          <span>优先使用年报披露；产品级净利润未披露时以毛利额/利润贡献线索替代</span>
        </div>
        <div class="resilience-table-wrap">
          <table class="resilience-table growth-table">
            <thead>
              <tr>
                <th>产品/业务</th>
                <th>营收表现</th>
                <th>毛利率表现</th>
                <th>毛利/利润线索</th>
                <th>占比/规模</th>
                <th>AI点评</th>
              </tr>
            </thead>
            <tbody>${historicalRows}</tbody>
          </table>
        </div>
      </div>
      <div class="growth-table-block">
        <div class="table-title">
          <strong>未来 1-3 年增长判断</strong>
          <span>只做方向和区间判断，不做确定性单点预测</span>
        </div>
        <div class="resilience-table-wrap">
          <table class="resilience-table growth-table">
            <thead>
              <tr>
                <th>产品/业务</th>
                <th>收入判断</th>
                <th>毛利率判断</th>
                <th>依据</th>
                <th>风险</th>
                <th>置信度</th>
              </tr>
            </thead>
            <tbody>${forecastRows}</tbody>
          </table>
        </div>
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
          <p>${escapeHtml(item.method || "")}</p>
        </div>
        <strong>${n(item.score, 0)}</strong>
      </div>
      <div class="valuation-table-block">
        <div class="table-title">
          <strong>核心估值判断</strong>
          <span>只评价当前价格是否划算，不重复评价公司质量</span>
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
          <span>围绕未来盈利是否兑现判断安全垫，不提供买卖建议</span>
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
          <p>${escapeHtml(item.method || "")}</p>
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
              <p>${escapeHtml(item.method || "")}</p>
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
  el.riskContent.innerHTML = risks.length
    ? risks.map((item) => `<article class="risk-item"><strong>${escapeHtml(item)}</strong><span>需要复核</span></article>`).join("")
    : `<article class="risk-item clear"><strong>暂无明显风险提示</strong><span>当前没有规则红线或 AI 风险提示。</span></article>`;
}

function drawRadar(data) {
  const dimensions = data.dimensions || [];
  const canvas = radarCanvas;
  const ctx = canvas.getContext("2d");
  const dpr = window.devicePixelRatio || 1;
  const rect = canvas.getBoundingClientRect();
  const cssWidth = Math.max(320, rect.width);
  const cssHeight = Math.min(430, Math.max(340, cssWidth * 0.68));
  canvas.width = Math.floor(cssWidth * dpr);
  canvas.height = Math.floor(cssHeight * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  const width = cssWidth;
  const height = cssHeight;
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
      color: style.color,
    };
  });

  ctx.clearRect(0, 0, width, height);
  ctx.lineWidth = 1;
  ctx.strokeStyle = "#e1e3e8";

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
    ctx.strokeStyle = "#e7e8ec";
    ctx.stroke();
  });

  ctx.beginPath();
  points.forEach((point, index) => {
    if (index === 0) ctx.moveTo(point.x, point.y);
    else ctx.lineTo(point.x, point.y);
  });
  ctx.closePath();
  ctx.fillStyle = "rgba(36, 107, 253, 0.12)";
  ctx.strokeStyle = "#246bfd";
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

    ctx.fillStyle = "#30333a";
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
  el.companyMeta.textContent = company.industry || "行业分类待补充";
  const dates = data.data_dates || {};
  const freshness = [
    dates.quote_as_of ? `行情 ${shortDate(dates.quote_as_of)}` : "",
    dates.income_statement ? `财报 ${shortDate(dates.income_statement)}` : "",
    dates.latest_announcement ? `公告 ${shortDate(dates.latest_announcement)}` : "",
  ].filter(Boolean);
  el.dataFreshness.textContent = freshness.join("  ·  ");
  el.stockPrice.textContent = n(quote.price, 2);
  el.stockChange.textContent = `${n(quote.change_amount, 2)} / ${pct(quote.change_percent)}`;
  el.stockChange.className = change >= 0 ? "up" : "down";
  el.totalScore.textContent =
    data.total_score === null || data.total_score === undefined ? "-" : `${n(data.total_score, 2)}`;
  el.conclusion.textContent = data.conclusion || "-";
  el.rubricVersion.textContent = data.rubric_version || "-";

  renderPolicy(data);
  renderDimensions(data);
  renderRisks(data);
  resultBox.hidden = false;
  window.requestAnimationFrame(() => drawRadar(data));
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
  statusBox.textContent = "正在读取 V2 评分";
  if (hideResult) resultBox.hidden = true;
  const response = await fetch(`/api/v2-score/${code}`);
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "读取失败");
  render(data);
  statusBox.textContent = data.ai?.score ? "完整评分已就绪" : "规则评分已读取，可生成完整 AI 评分";
  return data;
}

async function getJobStatus(code) {
  const response = await fetch(`/api/v2-job/${code}`);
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
    statusBox.textContent = error.message;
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

async function startV2Job(code) {
  stopJobPolling();
  el.aiButton.disabled = true;
  const response = await fetch(`/api/v2-job/${code}`, { method: "POST" });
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
  const code = codeInput.value.trim();
  if (!/^\d{6}$/.test(code)) {
    statusBox.textContent = "请输入 6 位股票代码";
    return;
  }
  stopJobPolling();
  currentCode = code;
  window.localStorage.setItem("modernStockCode", code);
  loadV2(code)
    .then(() => resumeV2Job(code))
    .catch((error) => {
    statusBox.textContent = error.message;
  });
});

el.aiButton.addEventListener("click", () => {
  startV2Job(currentCode).catch((error) => {
    el.aiButton.disabled = false;
    el.aiButton.textContent = "重试完整 AI 评分";
    statusBox.textContent = error.message;
  });
});

window.addEventListener("resize", () => {
  if (currentData && !resultBox.hidden) drawRadar(currentData);
});

loadV2(currentCode)
  .then(() => resumeV2Job(currentCode))
  .catch((error) => {
    statusBox.textContent = error.message;
  });
