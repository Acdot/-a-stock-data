const form = document.querySelector("#search-form");
const codeInput = document.querySelector("#stock-code");
const statusBox = document.querySelector("#status");
const resultBox = document.querySelector("#result");
let backtestRefreshTimer = null;
let currentCode = "600519";
let currentScores = [];
let aiExplanationState = null;
let documentState = null;
let aiEvidenceState = null;
let aiSubjectiveState = null;

function normalizeStockCode(value) {
  const text = String(value || "").trim().toUpperCase().replaceAll(" ", "");
  if (/^\d{6}$/.test(text)) return text;
  const match = text.match(/^(?:HK)?(\d{1,5})(?:\.HK)?$/);
  if (!match) return null;
  const digits = match[1].padStart(5, "0");
  return digits === "00000" ? null : `HK${digits}`;
}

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
  riskAlertPanel: document.querySelector("#risk-alert-panel"),
  riskAlertList: document.querySelector("#risk-alert-list"),
  aiExplainButton: document.querySelector("#ai-explain-button"),
  aiExplainMeta: document.querySelector("#ai-explain-meta"),
  aiExplainContent: document.querySelector("#ai-explain-content"),
  documentButton: document.querySelector("#document-button"),
  aiEvidenceButton: document.querySelector("#ai-evidence-button"),
  aiSubjectiveButton: document.querySelector("#ai-subjective-button"),
  documentMeta: document.querySelector("#document-meta"),
  documentList: document.querySelector("#document-list"),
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

function escapeHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#39;");
}

function aiTextList(items, limit, fallback = "-") {
  const values = Array.isArray(items) ? items.slice(0, limit).filter((item) => item !== null && item !== undefined && item !== "") : [];
  return values.length ? values.map(escapeHtml).join("；") : fallback;
}

function scoreClass(score) {
  if (score === null || score === undefined) return "pending";
  if (score >= 8) return "strong";
  if (score >= 6) return "neutral";
  return "weak";
}

function aiModuleById(id) {
  return aiExplanationState?.modulesById?.[id] || null;
}

function renderAiDetail(module) {
  if (!module) {
    return `
      <div class="card-ai pending">
        <strong>AI 解读</strong>
        <p>生成后会把这一模块的解释嵌入这里。</p>
      </div>
    `;
  }
  return `
    <div class="card-ai">
      <div class="card-ai-head">
        <strong>AI 解读</strong>
        <span>${escapeHtml(module.title || "")}</span>
      </div>
      <p>${escapeHtml(module.summary || "-")}</p>
      <div class="card-ai-grid">
        <div>
          <b>支撑</b>
          <span>${aiTextList(module.supports, 3)}</span>
        </div>
        <div>
          <b>拖累</b>
          <span>${aiTextList(module.drags, 3)}</span>
        </div>
        <div>
          <b>复核</b>
          <span>${aiTextList(module.review_points, 2)}</span>
        </div>
      </div>
    </div>
  `;
}

function renderScoreCards(scores) {
  const visibleScores = (scores || []).filter((card) => card.id !== "ai_subjective" && card.id !== "risk");
  currentScores = visibleScores;
  el.scoreGrid.innerHTML = visibleScores
    .map((card) => {
      const score = card.display_score ?? card.score ?? "待评";
      const classScore = card.id === "risk" ? card.risk_score : card.score;
      const moduleAi = aiModuleById(card.id);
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
            <div class="metric-pill">
              <span>${escapeHtml(key)}${metricSource(value)}</span>
              <strong>${escapeHtml(metricValue(value))}</strong>
            </div>
          `
        )
        .join("");
      const evidence = visibleEvidence.map((item) => `<p>${escapeHtml(item)}</p>`).join("");
      return `
        <article class="score-card ${scoreClass(classScore)}">
          <div class="score-head">
            <div>
              <h3>${escapeHtml(card.name)}</h3>
              <span>${escapeHtml(card.method)} · 置信度 ${escapeHtml(card.confidence)}</span>
            </div>
            <strong>${escapeHtml(score)}</strong>
          </div>
          <div class="metric-grid">${metrics}</div>
          <div class="evidence">${evidence}</div>
          ${renderAiDetail(moduleAi)}
        </article>
      `;
    })
    .join("");
}

function riskMetricNumber(metric) {
  if (!metric || typeof metric !== "object") return null;
  const value = metric.value;
  if (value === null || value === undefined || value === "" || Number.isNaN(Number(value))) return null;
  return Number(value);
}

function metricRawSource(metric) {
  return metric && typeof metric === "object" && metric.source ? String(metric.source) : "";
}

function renderRiskAlertPanel(data) {
  if (!el.riskAlertPanel || !el.riskAlertList) return;
  const riskCard = (data.scores || []).find((card) => card.id === "risk") || {};
  const riskAlert = data.risk_alert || {};
  const metrics = riskCard.metrics || {};
  const qualitativeItems = data.qualitative_evidence?.items || [];
  const alerts = [];

  (riskAlert.reasons || []).slice(0, 4).forEach((reason) => {
    alerts.push({ level: "risk", title: reason, meta: "规则红线" });
  });

  const lockup = metrics["未来解禁批次"];
  const lockupCount = riskMetricNumber(lockup);
  if (lockupCount && lockupCount > 0) {
    alerts.push({ level: "risk", title: `未来 120 天有 ${n(lockupCount, 0)} 批解禁`, meta: metricRawSource(lockup) || "解禁事件" });
  }

  const holders = metrics["股东户数环比"];
  const holderChange = riskMetricNumber(holders);
  if (holderChange !== null && holderChange >= 10) {
    alerts.push({ level: "risk", title: `股东户数环比上升 ${pct(holderChange)}`, meta: metricRawSource(holders) || "股东户数" });
  }

  qualitativeItems
    .filter((item) => item.sentiment === "risk")
    .slice(0, 2)
    .forEach((item) => {
      alerts.push({
        level: "watch",
        title: item.title || "定性风险线索",
        meta: [item.date, item.category, item.source].filter(Boolean).join(" · "),
      });
    });

  const uniqueAlerts = [];
  const seen = new Set();
  alerts.forEach((item) => {
    const key = `${item.level}:${item.title}`;
    if (seen.has(key)) return;
    seen.add(key);
    uniqueAlerts.push(item);
  });

  const level = riskAlert.level || "待确认";
  const hasRisk = uniqueAlerts.length > 0 && level !== "暂无明显红线";
  el.riskAlertPanel.className = `panel risk-alert-panel ${hasRisk ? "has-risk" : "clear"}`;
  el.riskAlertList.innerHTML = hasRisk
    ? uniqueAlerts
        .slice(0, 6)
        .map(
          (item) => `
            <div class="risk-alert-item ${item.level}">
              <strong>${escapeHtml(item.title)}</strong>
              <span>${escapeHtml(item.meta || "待复核")}</span>
            </div>
          `
        )
        .join("")
    : `<div class="risk-alert-item clear"><strong>暂无明显红线</strong><span>未发现需要单独提示的解禁、股东户数或规则红线信号</span></div>`;
}

function renderList(target, items, renderer, emptyText) {
  target.innerHTML = items && items.length ? items.slice(0, 6).map(renderer).join("") : empty(emptyText);
}

function renderAiExplanation(data) {
  if (!el.aiExplainContent || !el.aiExplainMeta) return;
  if (!data.configured) {
    aiExplanationState = null;
    el.aiExplainMeta.textContent = "需要配置 AI_API_KEY 后才能生成";
    el.aiExplainContent.innerHTML = `
      <p class="empty">${escapeHtml(data.message || "未配置 AI 接口")}</p>
      <dl class="kv ai-config">
        ${rows([
          ["必填", "AI_API_KEY"],
          ["可选", "AI_BASE_URL、AI_MODEL"],
          ["当前模型", escapeHtml(data.model || "-")],
        ])}
      </dl>
    `;
    renderScoreCards(currentScores);
    return;
  }
  const explanation = data.explanation || {};
  const modules = Array.isArray(explanation.module_explanations) ? explanation.module_explanations : [];
  const watchPoints = Array.isArray(explanation.watch_points) ? explanation.watch_points : [];
  aiExplanationState = {
    overall: explanation.overall || "",
    watchPoints,
    modulesById: Object.fromEntries(modules.map((item) => [item.id, item])),
  };
  el.aiExplainMeta.textContent = `${data.cached ? "缓存" : "新生成"} · ${data.model || "-"}${data.as_of ? ` · ${data.as_of}` : ""}`;
  el.aiExplainContent.innerHTML = `
    <div class="ai-overall">${escapeHtml(explanation.overall || "暂无总解读")}</div>
    <div class="ai-watch">
      <strong>后续关注</strong>
      <div>${watchPoints.length ? watchPoints.slice(0, 4).map((item) => `<span>${escapeHtml(item)}</span>`).join("") : "<span>暂无</span>"}</div>
    </div>
  `;
  renderScoreCards(currentScores);
}

async function generateAiExplanation() {
  if (!currentCode || !el.aiExplainButton) return;
  el.aiExplainButton.disabled = true;
  el.aiExplainButton.textContent = "生成中";
  if (el.aiExplainMeta) el.aiExplainMeta.textContent = "正在生成 AI 解读";
  try {
    const response = await fetch(`/api/ai-explain/${currentCode}`, { method: "POST" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "AI 解读生成失败");
    renderAiExplanation(data);
  } catch (error) {
    if (el.aiExplainMeta) el.aiExplainMeta.textContent = "AI 解读失败";
    if (el.aiExplainContent) el.aiExplainContent.innerHTML = `<p class="empty">${escapeHtml(error.message)}</p>`;
  } finally {
    el.aiExplainButton.disabled = false;
    el.aiExplainButton.textContent = "生成 AI 解读";
  }
}

function documentKindLabel(kind) {
  if (kind === "annual_report") return "年报";
  if (kind === "research_report") return "研报";
  if (kind === "announcement") return "公告";
  return "材料";
}

function renderEvidencePreview(data) {
  const summary = data.evidence_summary || {};
  const labels = summary.labels || {};
  const counts = summary.counts || {};
  const examples = summary.examples || {};
  const coverage = summary.coverage || {};
  const entries = Object.entries(labels);
  if (!entries.length) return "";
  return `
    <section class="material-subsection">
      <div class="material-subhead">
        <strong>候选证据覆盖</strong>
        <span>供正式五类框架调用</span>
      </div>
      <div class="document-evidence-grid">
      ${entries
        .map(([id, label]) => {
          const sample = (examples[id] || [])[0];
          const coverageItem = coverage[id] || {};
          const sampleText = sample?.snippet || "暂未抽到可用证据";
          const sampleMeta = sample
            ? `${documentKindLabel(sample.document_kind)} · ${sample.section_name || sample.document_title || "-"}`
            : "等待更多原文材料";
          return `
            <article class="document-evidence-card">
              <div>
                <strong>${escapeHtml(label)}</strong>
                <span>${n(counts[id] || 0, 0)} 条 · ${escapeHtml(coverageItem.level || "不足")}</span>
              </div>
              <p>${escapeHtml(sampleText)}</p>
              <small>${escapeHtml(sampleMeta)}</small>
            </article>
          `;
        })
        .join("")}
      </div>
    </section>
  `;
}

function renderAnnualTopicPreview(data) {
  const annualDoc = (data.documents || []).find((doc) => doc.kind === "annual_report" && (doc.annual_topics || []).length);
  if (!annualDoc) return "";
  const topics = annualDoc.annual_topics || [];
  const summary = annualDoc.annual_topic_summary || {};
  return `
    <section class="annual-topic-review material-subsection">
      <div class="annual-topic-head">
        <strong>年报专题扫描</strong>
        <span>${escapeHtml(summary.coverage || "待确认")} · 覆盖 ${n(summary.covered || 0, 0)}/${n(summary.total || topics.length, 0)} · 有效 ${n(summary.strong || 0, 0)}</span>
      </div>
      <div class="annual-topic-grid">
        ${topics
          .map((topic) => {
            const first = (topic.snippets || [])[0];
            return `
              <article class="${topic.coverage === "缺失" ? "weak" : ""}">
                <div>
                  <strong>${escapeHtml(topic.name || "-")}</strong>
                  <span>${escapeHtml(topic.coverage || "缺失")} · ${n(topic.hit_count || 0, 0)} 条</span>
                </div>
                <p>${escapeHtml(first?.snippet || "暂未在年报中定位到有效片段")}</p>
              </article>
            `;
          })
          .join("")}
      </div>
    </section>
  `;
}

function renderResearchTopicPreview(data) {
  const summary = data.research_topic_summary || {};
  const topics = summary.topics || [];
  if (!topics.length) return "";
  return `
    <section class="annual-topic-review material-subsection">
      <div class="annual-topic-head">
        <strong>研报专题扫描</strong>
        <span>${escapeHtml(summary.coverage || "待确认")} · 覆盖 ${n(summary.covered || 0, 0)}/${n(summary.total || topics.length, 0)} · 共识 ${n(summary.strong || 0, 0)}</span>
      </div>
      <div class="annual-topic-grid">
        ${topics
          .map((topic) => {
            const first = (topic.examples || [])[0];
            return `
              <article class="${topic.document_count ? "" : "weak"}">
                <div>
                  <strong>${escapeHtml(topic.name || "-")}</strong>
                  <span>${n(topic.document_count || 0, 0)} 篇 · ${n(topic.hit_count || 0, 0)} 条</span>
                </div>
                <p>${escapeHtml(first?.snippet || "近期研报暂未定位到有效片段")}</p>
              </article>
            `;
          })
          .join("")}
      </div>
    </section>
  `;
}

function evidenceDirectionLabel(direction) {
  if (direction === "positive") return "正面";
  if (direction === "negative") return "负面";
  if (direction === "noise") return "噪音";
  return "中性";
}

function sentimentLabelShort(sentiment) {
  if (sentiment === "risk") return "风险";
  if (sentiment === "positive") return "正向";
  return "观察";
}

function renderEventMaterials(data) {
  const materials = data.event_materials || {};
  const items = materials.items || [];
  if (!items.length) return "";
  const counts = materials.counts || {};
  return `
    <section class="event-materials">
      <div class="ai-evidence-head">
        <strong>公告/事件材料</strong>
        <span>风险 ${n(counts.risk || 0, 0)} · 观察 ${n(counts.watch || 0, 0)} · 正向 ${n(counts.positive || 0, 0)}</span>
      </div>
      <div class="event-material-list">
        ${items
          .slice(0, 8)
          .map(
            (item) => `
              <article>
                <b class="${item.sentiment || "watch"}">${sentimentLabelShort(item.sentiment)}</b>
                <div>
                  <strong>${escapeHtml(item.title || "-")}</strong>
                  <span>${escapeHtml(`${item.date || "-"} · ${item.category || "-"} · ${item.source || "-"}`)}</span>
                </div>
              </article>
            `
          )
          .join("")}
      </div>
    </section>
  `;
}

function renderAiEvidenceReview(data) {
  if (!data) return "";
  if (data.configured === false) {
    return `<div class="ai-evidence-review"><p class="empty">${escapeHtml(data.message || "未配置 AI，无法精筛证据。")}</p></div>`;
  }
  const review = data.review || {};
  const categories = review.categories || [];
  if (!categories.length) {
    return `<div class="ai-evidence-review"><p class="empty">${escapeHtml(review.overall || data.message || "暂无 AI 精筛结果。")}</p></div>`;
  }
  return `
    <section class="ai-evidence-review">
      <div class="ai-evidence-head">
        <strong>正式 AI 主观框架</strong>
        <span>${data.cached ? "缓存" : "新生成"} · ${data.model || "-"}${data.as_of ? ` · ${data.as_of}` : ""}</span>
      </div>
      <p>${escapeHtml(review.overall || "AI 已完成候选证据清洗。")}</p>
      ${renderEventMaterials(data)}
      <div class="ai-evidence-grid">
        ${categories
          .map((item) => {
            const selected = item.selected_evidence || [];
            const coverage = item.coverage || {};
            const eventPart = coverage.event ? ` · 事件 ${n(coverage.event || 0, 0)}` : "";
            const coverageText = `材料覆盖 ${coverage.level || "不足"} · 候选 ${n(coverage.total || 0, 0)} · 来源 ${n(coverage.source_count || 0, 0)}${eventPart}`;
            const evidenceLines = selected.length
              ? selected
                  .slice(0, 2)
                  .map(
                    (ev) => `
                      <li>
                        <b class="${ev.direction || "neutral"}">${evidenceDirectionLabel(ev.direction)}</b>
                        <span>${escapeHtml(ev.reason || ev.snippet || "-")}</span>
                      </li>
                    `
                  )
                  .join("")
              : `<li><span>暂无高质量证据，需要人工补充核验。</span></li>`;
            return `
              <article>
                <div>
                  <strong>${escapeHtml(item.name || "-")}</strong>
                  <span>证据强度 ${n(item.evidence_strength, 0)}/5</span>
                </div>
                <small>${escapeHtml(coverageText)}</small>
                <p>${escapeHtml(item.conclusion || "-")}</p>
                <ul>${evidenceLines}</ul>
              </article>
            `;
          })
          .join("")}
      </div>
      ${
        (review.watch_points || []).length
          ? `<div class="ai-evidence-watch"><strong>待核验</strong><span>${(review.watch_points || []).map(escapeHtml).join("；")}</span></div>`
          : ""
      }
    </section>
  `;
}

function confidenceClass(confidence) {
  if (confidence === "高") return "high";
  if (confidence === "低") return "low";
  return "mid";
}

function renderSubjectiveScore(data) {
  if (!data) return "";
  if (data.configured === false) {
    return `<section class="subjective-score"><p class="empty">${escapeHtml(data.message || "未配置 AI，无法生成主观评分。")}</p></section>`;
  }
  const score = data.score || {};
  const categories = score.categories || [];
  if (!categories.length) {
    return `<section class="subjective-score"><p class="empty">${escapeHtml(data.message || "暂无 AI 主观评分。")}</p></section>`;
  }
  return `
    <section class="subjective-score">
      <div class="subjective-score-head">
        <div>
          <strong>AI 主观评分</strong>
          <span>${data.cached ? "缓存" : "新生成"} · ${data.model || "-"}${data.as_of ? ` · ${data.as_of}` : ""}</span>
        </div>
        <div class="subjective-total">
          <b>${n(score.overall_score, 1)}</b>
          <span>${escapeHtml(score.rating || "待评分")}</span>
        </div>
      </div>
      <p>${escapeHtml(score.summary || "AI 已基于主观材料完成五类评分。")}</p>
      <div class="subjective-grid">
        ${categories
          .map((item) => {
            const negative = (item.negative || []).length ? `<li>${(item.negative || []).map(escapeHtml).join("；")}</li>` : "";
            const missing = (item.missing || []).length ? `<li>${(item.missing || []).map(escapeHtml).join("；")}</li>` : "";
            return `
              <article>
                <div>
                  <strong>${escapeHtml(item.name || "-")}</strong>
                  <span>${n(item.score, 0)}/10</span>
                </div>
                <small>
                  权重 ${n((item.weight || 0) * 100, 0)}% · 
                  置信度 <b class="${confidenceClass(item.confidence)}">${escapeHtml(item.confidence || "中")}</b> · 
                  证据强度 ${n(item.evidence_strength, 0)}/5
                </small>
                <p>${escapeHtml(item.reason || "-")}</p>
                ${(negative || missing) ? `<ul>${negative}${missing}</ul>` : ""}
              </article>
            `;
          })
          .join("")}
      </div>
      ${
        (score.watch_points || []).length
          ? `<div class="ai-evidence-watch"><strong>后续跟踪</strong><span>${(score.watch_points || []).map(escapeHtml).join("；")}</span></div>`
          : ""
      }
    </section>
  `;
}

function renderDocuments(data, persist = true) {
  if (!el.documentMeta || !el.documentList) return;
  if (persist) documentState = data;
  const summary = data.summary || {};
  const docs = data.documents || [];
  el.documentMeta.textContent = `${data.cached ? "缓存" : "新提取"} · 原文 ${summary.text_ready || 0}/${summary.total || 0} · 年报 ${summary.annual_reports || 0} · 研报 ${summary.research_reports || 0} · 公告 ${summary.announcement_reports || 0} · 证据 ${summary.evidence || 0}${data.as_of ? ` · ${data.as_of}` : ""}`;
  const evidenceHtml = renderEvidencePreview(data);
  const annualTopicHtml = renderAnnualTopicPreview(data);
  const researchTopicHtml = renderResearchTopicPreview(data);
  const aiEvidenceHtml = aiEvidenceState?.code === data.code ? renderAiEvidenceReview(aiEvidenceState) : "";
  const aiSubjectiveHtml = aiSubjectiveState?.code === data.code ? renderSubjectiveScore(aiSubjectiveState) : "";
  const docsHtml = docs.length
    ? `
      <div class="document-source-list">
        ${docs
          .map((doc) => {
            const status = doc.ok ? `已提取 ${n(doc.text_length, 0)} 字` : doc.downloaded ? "下载成功，文本提取失败" : "下载失败";
            const kind = documentKindLabel(doc.kind);
            const sectionCount = (doc.sections || []).length;
            const evidenceCount = (doc.evidence || []).length;
            const meta = `${kind} · ${doc.date || "-"} · ${doc.source || "-"} · ${status} · 章节 ${sectionCount} · 证据 ${evidenceCount}`;
            const body = `
              <strong>${escapeHtml(doc.title || "-")}</strong>
              <span>${escapeHtml(meta)}</span>
            `;
            return doc.pdf_url
              ? `<a class="list-item" href="${escapeHtml(doc.pdf_url)}" target="_blank" rel="noreferrer">${body}</a>`
              : `<div class="list-item">${body}</div>`;
          })
          .join("")}
      </div>
    `
    : empty("暂无可用原文材料");
  const materialLayerHtml = `
    <details class="material-layer" open>
      <summary>
        <strong>材料扫描层</strong>
        <span>年报/研报/公告原文只负责找材料，正式判断以上方五类框架为准</span>
      </summary>
      <div class="material-layer-body">
        ${annualTopicHtml}${researchTopicHtml}${evidenceHtml}${docsHtml}
      </div>
    </details>
  `;
  el.documentList.innerHTML = `${aiSubjectiveHtml}${aiEvidenceHtml}${materialLayerHtml}`;
}

async function loadDocuments() {
  if (!currentCode || !el.documentButton) return;
  el.documentButton.disabled = true;
  el.documentButton.textContent = "准备中";
  if (el.documentMeta) el.documentMeta.textContent = "正在下载并提取年报/研报/重要公告原文";
  try {
    const response = await fetch(`/api/documents/${currentCode}`);
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "原文材料准备失败");
    renderDocuments(data);
  } catch (error) {
    if (el.documentMeta) el.documentMeta.textContent = "原文材料准备失败";
    if (el.documentList) el.documentList.innerHTML = `<p class="empty">${escapeHtml(error.message)}</p>`;
  } finally {
    el.documentButton.disabled = false;
    el.documentButton.textContent = "准备原文材料";
  }
}

async function loadAiEvidenceReview() {
  if (!currentCode || !el.aiEvidenceButton) return;
  el.aiEvidenceButton.disabled = true;
  el.aiEvidenceButton.textContent = "精筛中";
  if (el.documentMeta) el.documentMeta.textContent = "正在让 AI 清洗并分级候选证据";
  try {
    const response = await fetch(`/api/ai-evidence/${currentCode}`, { method: "POST" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "AI 证据精筛失败");
    aiEvidenceState = data;
    if (!documentState || documentState.code !== currentCode) {
      const documentResponse = await fetch(`/api/documents/${currentCode}`);
      const documentData = await documentResponse.json();
      if (!documentResponse.ok) throw new Error(documentData.detail || "原文材料准备失败");
      renderDocuments(documentData);
    } else {
      renderDocuments(documentState, false);
    }
  } catch (error) {
    if (el.documentMeta) el.documentMeta.textContent = "AI 证据精筛失败";
    if (el.documentList) {
      const currentHtml = documentState?.code === currentCode ? el.documentList.innerHTML : "";
      el.documentList.innerHTML = `${currentHtml}<p class="empty">${escapeHtml(error.message)}</p>`;
    }
  } finally {
    el.aiEvidenceButton.disabled = false;
    el.aiEvidenceButton.textContent = "AI 精筛证据";
  }
}

async function loadAiSubjectiveScore() {
  if (!currentCode || !el.aiSubjectiveButton) return;
  el.aiSubjectiveButton.disabled = true;
  el.aiSubjectiveButton.textContent = "评分中";
  if (el.documentMeta) el.documentMeta.textContent = "正在生成 AI 主观评分";
  try {
    const response = await fetch(`/api/ai-subjective/${currentCode}`, { method: "POST" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "AI 主观评分失败");
    aiSubjectiveState = data;
    if (!documentState || documentState.code !== currentCode) {
      const documentResponse = await fetch(`/api/documents/${currentCode}`);
      const documentData = await documentResponse.json();
      if (!documentResponse.ok) throw new Error(documentData.detail || "原文材料准备失败");
      renderDocuments(documentData);
    } else {
      renderDocuments(documentState, false);
    }
  } catch (error) {
    if (el.documentMeta) el.documentMeta.textContent = "AI 主观评分失败";
    if (el.documentList) {
      const currentHtml = documentState?.code === currentCode ? el.documentList.innerHTML : "";
      el.documentList.innerHTML = `${currentHtml}<p class="empty">${escapeHtml(error.message)}</p>`;
    }
  } finally {
    el.aiSubjectiveButton.disabled = false;
    el.aiSubjectiveButton.textContent = "AI 主观评分";
  }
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
  const previousCode = currentCode;
  currentCode = data.code || quote.canonical_code || quote.code;
  aiExplanationState = null;
  if (previousCode !== currentCode) aiEvidenceState = null;
  if (previousCode !== currentCode) aiSubjectiveState = null;

  el.stockCode.textContent = quote.code;
  el.stockName.textContent = quote.name;
  el.companyMeta.textContent = [
    company.industry,
    company.market || quote.market,
    companyType.name ? `类型 ${companyType.name}` : "",
    company.list_date ? `上市 ${company.list_date}` : "",
  ]
    .filter(Boolean)
    .join(" · ");
  el.stockPrice.textContent = `${quote.currency === "HKD" ? "HK$ " : ""}${n(quote.price)}`;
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
  renderRiskAlertPanel(data);
  if (el.aiExplainMeta) el.aiExplainMeta.textContent = "生成后嵌入每个评分模块，不修改分数";
  if (el.aiExplainContent) el.aiExplainContent.innerHTML = `<p class="empty">尚未生成 AI 解读。点击后会把解释合并到各评分卡中。</p>`;
  if (documentState?.code === quote.code) {
    renderDocuments(documentState, false);
  } else {
    documentState = null;
    if (el.documentMeta) el.documentMeta.textContent = "年报、研报和重要公告原文按需下载，不参与当前规则分";
    if (el.documentList) el.documentList.innerHTML = `<p class="empty">尚未准备。点击后会下载最新年报、近期研报和重要公告，并提取正文。</p>`;
  }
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
  const blocks = (external.block_trades || []).slice(0, 2).map((item) => ({
    title: `大宗交易 ${pct(item.premium_pct)}`,
    meta: `日期 ${item.date || "-"} · 买方 ${item.buyer || "-"}`,
  }));
  const margin = (external.margin || []).slice(0, 1).map((item) => ({
    title: `融资余额 ${n((item.margin_balance || 0) / 100000000)} 亿`,
    meta: `日期 ${item.date || "-"} · 融券余额 ${n((item.short_balance || 0) / 100000000)} 亿`,
  }));
  const news = (external.news || [])
    .filter((item) => !quote.name || (item.title || "").includes(quote.name))
    .slice(0, 2)
    .map((item) => ({
    title: item.title || "新闻线索",
    meta: `${item.date || "-"} · ${item.source || "-"}`,
  }));
  renderList(
    el.eventList,
    [...lockups, ...blocks, ...margin, ...holders, ...dividends, ...news],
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
  const code = normalizeStockCode(codeInput.value);
  if (!code) {
    showStatus("请输入 6 位 A 股代码，或港股代码（如 00700）");
    return;
  }
  codeInput.value = code;
  try {
    await loadResearch(code);
  } catch (error) {
    showStatus(error.message);
  }
});

if (el.aiExplainButton) {
  el.aiExplainButton.addEventListener("click", () => {
    generateAiExplanation();
  });
}

if (el.documentButton) {
  el.documentButton.addEventListener("click", () => {
    loadDocuments();
  });
}

if (el.aiEvidenceButton) {
  el.aiEvidenceButton.addEventListener("click", () => {
    loadAiEvidenceReview();
  });
}

if (el.aiSubjectiveButton) {
  el.aiSubjectiveButton.addEventListener("click", () => {
    loadAiSubjectiveScore();
  });
}

loadResearch(codeInput.value).catch((error) => showStatus(error.message));
if (el.backtestSummary && el.backtestTable) {
  loadBacktest().catch((error) => {
    if (el.backtestSummary) el.backtestSummary.textContent = error.message;
  });
}
