const form = document.querySelector("#search-form");
const codeInput = document.querySelector("#stock-code");
const statusBox = document.querySelector("#status");
const resultBox = document.querySelector("#result");
const radarCanvas = document.querySelector("#radar-canvas");

const el = {
  stockCode: document.querySelector("#stock-code-label"),
  stockName: document.querySelector("#stock-name"),
  companyMeta: document.querySelector("#company-meta"),
  stockPrice: document.querySelector("#stock-price"),
  stockChange: document.querySelector("#stock-change"),
  totalScore: document.querySelector("#total-score"),
  conclusion: document.querySelector("#conclusion"),
  rubricVersion: document.querySelector("#rubric-version"),
  aiButton: document.querySelector("#ai-button"),
  aiMeta: document.querySelector("#ai-meta"),
  scorePolicy: document.querySelector("#score-policy"),
  dimensionList: document.querySelector("#dimension-list"),
  riskContent: document.querySelector("#risk-content"),
};

let currentCode = codeInput.value;
let currentData = null;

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
  const generated = ai.score ? "已合成 AI 证据分" : "规则底座";
  el.aiMeta.textContent = ai.score
    ? `${generated} · ${ai.model || "-"}${ai.as_of ? ` · ${ai.as_of}` : ""}`
    : "默认展示规则底座，点击按钮后合成 AI 证据分";
  el.scorePolicy.innerHTML = [
    ["财务抗压性", "类型化规则评分"],
    ["护城河质量", "护城河代理指标 50% + AI 证据 50%"],
    ["增长潜力", "历史增长规则 40% + AI 增长证据 60%"],
    ["估值安全垫", "类型化估值规则评分"],
    ["投资稳健性", "客观风险 50% + AI 风险稳健性 50%"],
  ]
    .map(([name, text]) => `<div><strong>${name}</strong><span>${text}</span></div>`)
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
    <article class="dimension-card financial-card ${scoreTone(item.score)}">
      <div class="dimension-head">
        <div>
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
    <article class="dimension-card moat-card ${scoreTone(item.score)}">
      <div class="dimension-head">
        <div>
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
    <article class="dimension-card growth-card ${scoreTone(item.score)}">
      <div class="dimension-head">
        <div>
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

function renderDimensions(data) {
  el.dimensionList.innerHTML = (data.dimensions || [])
    .map((item) => {
      if (item.id === "financial_resilience") return renderFinancialResilience(item);
      if (item.id === "moat_quality") return renderMoatQuality(item);
      if (item.id === "growth_potential") return renderGrowthPotential(item);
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
  canvas.width = Math.max(320, Math.floor(rect.width * dpr));
  canvas.height = Math.floor(Math.min(420, Math.max(320, rect.width * 0.72)) * dpr);
  ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

  const width = canvas.width / dpr;
  const height = canvas.height / dpr;
  const cx = width / 2;
  const cy = height / 2 + 8;
  const radius = Math.min(width, height) * 0.32;
  const count = dimensions.length || 5;
  const points = dimensions.map((item, index) => {
    const angle = -Math.PI / 2 + (Math.PI * 2 * index) / count;
    const value = Math.max(0, Math.min(10, Number(item.score || 0))) / 10;
    return {
      x: cx + Math.cos(angle) * radius * value,
      y: cy + Math.sin(angle) * radius * value,
      labelX: cx + Math.cos(angle) * (radius + 46),
      labelY: cy + Math.sin(angle) * (radius + 34),
      axisX: cx + Math.cos(angle) * radius,
      axisY: cy + Math.sin(angle) * radius,
      name: item.name,
      score: item.score,
    };
  });

  ctx.clearRect(0, 0, width, height);
  ctx.lineWidth = 1;
  ctx.strokeStyle = "#e5e5ea";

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
    ctx.stroke();
  });

  ctx.beginPath();
  points.forEach((point, index) => {
    if (index === 0) ctx.moveTo(point.x, point.y);
    else ctx.lineTo(point.x, point.y);
  });
  ctx.closePath();
  ctx.fillStyle = "rgba(10, 132, 255, 0.14)";
  ctx.strokeStyle = "#0a84ff";
  ctx.lineWidth = 2;
  ctx.fill();
  ctx.stroke();

  points.forEach((point) => {
    ctx.beginPath();
    ctx.arc(point.x, point.y, 4, 0, Math.PI * 2);
    ctx.fillStyle = "#0a84ff";
    ctx.fill();
    ctx.fillStyle = "#1d1d1f";
    ctx.font = "13px -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif";
    ctx.textAlign = point.labelX < cx - 6 ? "right" : point.labelX > cx + 6 ? "left" : "center";
    ctx.fillText(point.name, point.labelX, point.labelY);
    ctx.fillStyle = "#6e6e73";
    ctx.fillText(`${n(point.score, 0)}/10`, point.labelX, point.labelY + 18);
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
  el.companyMeta.textContent = [company.industry, companyType.name].filter(Boolean).join(" · ");
  el.stockPrice.textContent = n(quote.price, 2);
  el.stockChange.textContent = `${n(quote.change_amount, 2)} / ${pct(quote.change_percent)}`;
  el.stockChange.className = change >= 0 ? "up" : "down";
  el.totalScore.textContent = data.total_score ? `${n(data.total_score, 2)}` : "-";
  el.conclusion.textContent = data.conclusion || "-";
  el.rubricVersion.textContent = data.rubric_version || "-";

  renderPolicy(data);
  renderDimensions(data);
  renderRisks(data);
  drawRadar(data);
  resultBox.hidden = false;
}

async function loadV2(code, { generateAi = false } = {}) {
  statusBox.textContent = generateAi ? "正在生成 V2 AI 评分" : "正在读取 V2 评分";
  if (!generateAi) resultBox.hidden = true;
  const response = await fetch(`/api/v2-score/${code}`, { method: generateAi ? "POST" : "GET" });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "读取失败");
  render(data);
  statusBox.textContent = data.refresh?.message || (generateAi ? "V2 AI 评分已生成" : "V2 评分已更新");
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  const code = codeInput.value.trim();
  if (!/^\d{6}$/.test(code)) {
    statusBox.textContent = "请输入 6 位股票代码";
    return;
  }
  loadV2(code).catch((error) => {
    statusBox.textContent = error.message;
  });
});

el.aiButton.addEventListener("click", () => {
  loadV2(currentCode, { generateAi: true }).catch((error) => {
    statusBox.textContent = error.message;
  });
});

window.addEventListener("resize", () => {
  if (currentData && !resultBox.hidden) drawRadar(currentData);
});

loadV2(currentCode).catch((error) => {
  statusBox.textContent = error.message;
});
