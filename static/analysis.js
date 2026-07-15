/**
 * Amazon BI 数据分析中心 — 客户端逻辑
 */
const ANALYSIS_CACHE_KEY = 'amazon_bi_current_analysis_v1';
const DEFAULT_RULE_WEIGHTS = { avg_days: 40, avg_sales: 30, avg_price: 20, asin_count: 10 };
const DEFAULT_RULE_TRIM = { lower: 5, upper: 95 };
const RULE_WEIGHT_META = {
  avg_days: { label: '平均上架天数', shortLabel: '上架天数', tip: '越短越好，代表新品机会更强' },
  avg_sales: { label: '平均月销量', shortLabel: '月销量', tip: '越高越好，代表需求验证更充分' },
  avg_price: { label: '平均售价', shortLabel: '售价', tip: '越高越好，代表价格空间和利润空间更好' },
  asin_count: { label: 'ASIN数量', shortLabel: 'ASIN数量', tip: '越少越好，代表竞争密度更低' }
};
const RULE_MODULE_LABELS = {
  theme_price: '主题 × 售价区间',
  function_price: '功能 × 售价区间',
  material_price: '材质 × 售价区间',
  brand_layout: '品牌 × 售价区间 × 功能'
};
const state = {
  analysisData: null,
  uploadedFile: null,
  uploadedInfo: null,
  customFields: [],
  visuals: null,
  activeDim: '',
  activeRuleModule: '',
  ruleViewMode: 'pivot',
  ruleTablePages: {},
  ruleTablePageSize: 50,
  ruleWeights: { ...DEFAULT_RULE_WEIGHTS },
  ruleTrim: { ...DEFAULT_RULE_TRIM },
  appliedRuleWeights: { ...DEFAULT_RULE_WEIGHTS },
  appliedRuleTrim: { ...DEFAULT_RULE_TRIM },
  lastAnalysisRequest: null
};

const FIELD_ROLES = [
  { key: 'asin', label: 'ASIN / 商品编码', keywords: ['asin', '产品id', '编码', '商品编码'] },
  { key: 'title', label: '商品标题', keywords: ['商品标题', '标题', 'title', 'product name', '产品名称'] },
  { key: 'sales', label: '月销量', keywords: ['月销量', '销量', '月总销量', 'sales', 'volume'] },
  { key: 'price', label: '价格', keywords: ['价格', '售价', 'price', '单价'] },
  { key: 'revenue', label: '月销售额', keywords: ['月销售额', '销售额', 'revenue'] },
  { key: 'days', label: '上架天数', keywords: ['上架天数', '上架时间天数', 'listing days'] },
  { key: 'brand', label: '品牌', keywords: ['品牌', 'brand'] },
  { key: 'delivery_method', label: '配送方式', keywords: ['配送方式', '配送', 'fulfillment'] },
  { key: 'seller_location', label: '卖家所属地', keywords: ['卖家所属地', '卖家所在地', '卖家国家', '店铺国家', 'seller country', 'country'] },
  { key: 'merchant_name', label: '商家名称', keywords: ['商家名称', '卖家名称', '店铺名称', 'seller name', 'merchant', 'seller', '店铺'] },
  { key: 'rating_count', label: '评分数', keywords: ['评分数', '评论数', 'review count', 'ratings count'] },
  { key: 'monthly_rating_count', label: '月新增评分数', keywords: ['月新增评分数', '月新增评论', '新增评分', 'new ratings'] },
  { key: 'rating', label: '评分', keywords: ['评分', 'rating', '星级'] },
  { key: 'review_rate', label: '留评率', keywords: ['留评率', '评论率', 'review rate'] },
  { key: 'fba_fee', label: 'FBA($)', keywords: ['fba($)', 'fba fee', 'fba费用', '配送费'] },
  { key: 'margin', label: '毛利率', keywords: ['毛利率', '利润率', 'margin'] },
  { key: 'main_image', label: '主图', keywords: ['主图', '图片', 'image', 'img', 'thumbnail'] },
  { key: 'tag_theme', label: '打标-主题', keywords: ['主题'] },
  { key: 'tag_function', label: '打标-功能', keywords: ['功能'] },
  { key: 'tag_material', label: '打标-材质', keywords: ['材质'] },
  { key: 'tag_age', label: '打标-年龄', keywords: ['年龄'] },
  { key: 'tag_price_bucket', label: '打标-售价区间', keywords: ['售价区间', '价格区间'] }
];

document.addEventListener('DOMContentLoaded', () => {
  bindEvents();
  const params = new URLSearchParams(window.location.search);
  const file = params.get('file');
  if (file) setupExistingAnalysisFile(file);
  else restoreCachedAnalysis();
});

async function api(url, opts = {}) {
  const res = await fetch(url, opts);
  if (!res.ok) {
    const d = await res.json().catch(() => ({ error: `请求失败 HTTP ${res.status}` }));
    throw new Error(d.error || '请求失败');
  }
  if (url.includes('/export/excel') || url.includes('/export/html')) return await res.blob();
  return await res.json();
}

function analysisCachePayload(overrides = {}) {
  return {
    analysisData: state.analysisData,
    uploadedInfo: state.uploadedInfo,
    uploadedFile: state.uploadedFile ? { name: state.uploadedFile.name || '' } : null,
    customFields: state.customFields || [],
    activeDim: state.activeDim || '',
    activeRuleModule: state.activeRuleModule || '',
    ruleViewMode: state.ruleViewMode || 'pivot',
    ruleTablePages: state.ruleTablePages || {},
    ruleTablePageSize: state.ruleTablePageSize || 50,
    ruleWeights: state.ruleWeights || { ...DEFAULT_RULE_WEIGHTS },
    ruleTrim: state.ruleTrim || { ...DEFAULT_RULE_TRIM },
    appliedRuleWeights: state.appliedRuleWeights || { ...DEFAULT_RULE_WEIGHTS },
    appliedRuleTrim: state.appliedRuleTrim || { ...DEFAULT_RULE_TRIM },
    lastAnalysisRequest: state.lastAnalysisRequest || null,
    updatedAt: new Date().toISOString(),
    ...overrides
  };
}

function saveAnalysisCache(overrides = {}) {
  if (!state.analysisData) return;
  try {
    localStorage.setItem(ANALYSIS_CACHE_KEY, JSON.stringify(analysisCachePayload(overrides)));
  } catch (e) {
    console.warn('分析缓存写入失败', e);
    showToast('分析结果较大，刷新恢复缓存未写入', 'info');
  }
}

function loadAnalysisCache() {
  try {
    const raw = localStorage.getItem(ANALYSIS_CACHE_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch (e) {
    console.warn('分析缓存读取失败', e);
    localStorage.removeItem(ANALYSIS_CACHE_KEY);
    return null;
  }
}

function clearAnalysisCache() {
  localStorage.removeItem(ANALYSIS_CACHE_KEY);
}

function renderAnalysisResult(res, preferredDim = '') {
  state.analysisData = res;
  state.ruleTablePages = {};
  if (res?.weight_config?.weights) {
    state.ruleWeights = { ...DEFAULT_RULE_WEIGHTS, ...res.weight_config.weights };
    state.appliedRuleWeights = { ...DEFAULT_RULE_WEIGHTS, ...res.weight_config.weights };
  }
  if (res?.weight_config?.trim) {
    state.ruleTrim = normalizeRuleTrim(res.weight_config.trim);
    state.appliedRuleTrim = normalizeRuleTrim(res.weight_config.trim);
  }
  resetChartControls();
  renderMarketOverview(res.market);
  renderRuleWeightPanel();
  renderAnalysisModules(res.module_insights || {});
  renderProductVisuals(res.visuals);
  renderDimensionTabs(res.dimensions);
  renderOpportunityControls(res.dimensions);
  renderOpportunityCards(res.recommendations);
  const firstDim = Object.keys(res.dimensions || {})[0] || '功能';
  switchAnalysisTab(preferredDim || state.activeDim || firstDim);
}

// ── 核心分析流程 ─────────────────────────────
async function runAnalysis(filename, fieldMapping = null, extensionFields = null) {
  const view = document.getElementById('analysis-dashboard-view');
  view.scrollIntoView({ behavior: 'smooth' });

  const tableBody = document.getElementById('analysis-table-body');
  if (tableBody) {
    tableBody.innerHTML = '<tr><td colspan="8" class="empty-cell">⏳ 正在运行多维透视算法...</td></tr>';
  }

  try {
    state.lastAnalysisRequest = {
      filename,
      fieldMapping: fieldMapping || {},
      extensionFields: extensionFields || []
    };
    const res = await api('/api/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        saved_filename: filename,
        field_mapping: fieldMapping || {},
        extension_fields: extensionFields || [],
        rule_weights: state.ruleWeights || { ...DEFAULT_RULE_WEIGHTS },
        rule_trim: state.ruleTrim || { ...DEFAULT_RULE_TRIM }
      })
    });
    const firstDim = Object.keys(res.dimensions || {})[0] || '功能';
    state.activeDim = firstDim;
    renderAnalysisResult(res, firstDim);
    saveAnalysisCache({
      savedFilename: filename,
      fieldMapping: fieldMapping || {},
      extensionFields: extensionFields || [],
      ruleWeights: state.ruleWeights || { ...DEFAULT_RULE_WEIGHTS },
      ruleTrim: state.ruleTrim || { ...DEFAULT_RULE_TRIM },
      lastAnalysisRequest: state.lastAnalysisRequest
    });
    showToast('商业数据分析完成！', 'success');
  } catch (e) {
    showToast('分析失败: ' + e.message, 'error');
    if (tableBody) {
      tableBody.innerHTML = `<tr><td colspan="8" class="empty-cell">❌ ${e.message}</td></tr>`;
    }
  }
}

function resetChartControls() {
  ['distribution-controls', 'leaderboard-controls', 'field-rank-controls', 'quadrant-controls'].forEach(id => {
    const el = document.getElementById(id);
    if (!el) return;
    delete el.dataset.ready;
    el.innerHTML = '';
  });
}

async function setupExistingAnalysisFile(filename) {
  try {
    const info = await api('/api/file_info', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ saved_filename: filename })
    });
    state.uploadedInfo = info;
    state.uploadedFile = { name: info.original_filename || filename, saved_filename: info.saved_filename || filename };
    document.getElementById('upload-area').style.display = 'none';
    const fi = document.getElementById('file-info');
    fi.style.display = 'flex';
    document.getElementById('file-name').textContent = info.original_filename || filename;
    document.getElementById('file-size').textContent = `${info.total_rows} 行 · ${info.columns.length} 列`;
    document.getElementById('btn-analyze-uploaded').textContent = '📊 开始分析';
    renderFieldMapping(info);
  } catch (e) {
    showToast('字段配置加载失败: ' + e.message, 'error');
    return;
  }
  await runAnalysis(filename, collectFieldMapping(), collectExtensionFields());
}

function restoreCachedAnalysis() {
  const cached = loadAnalysisCache();
  if (!cached?.analysisData) return;

  state.analysisData = cached.analysisData;
  state.uploadedInfo = cached.uploadedInfo || null;
  state.uploadedFile = cached.uploadedFile || null;
  state.customFields = Array.isArray(cached.customFields) ? cached.customFields : [];
  state.activeDim = cached.activeDim || '';
  state.activeRuleModule = cached.activeRuleModule || '';
  state.ruleViewMode = cached.ruleViewMode === 'detail' ? 'detail' : 'pivot';
  state.ruleTablePages = cached.ruleTablePages || {};
  state.ruleTablePageSize = Number(cached.ruleTablePageSize || 50);
  state.ruleWeights = { ...DEFAULT_RULE_WEIGHTS, ...(cached.ruleWeights || cached.analysisData?.weight_config?.weights || {}) };
  state.appliedRuleWeights = { ...DEFAULT_RULE_WEIGHTS, ...(cached.appliedRuleWeights || cached.analysisData?.weight_config?.weights || {}) };
  state.ruleTrim = normalizeRuleTrim(cached.ruleTrim || cached.analysisData?.weight_config?.trim || DEFAULT_RULE_TRIM);
  state.appliedRuleTrim = normalizeRuleTrim(cached.appliedRuleTrim || cached.analysisData?.weight_config?.trim || DEFAULT_RULE_TRIM);
  state.lastAnalysisRequest = cached.lastAnalysisRequest || null;

  if (state.uploadedInfo || state.uploadedFile) {
    const uploadArea = document.getElementById('upload-area');
    const fileInfo = document.getElementById('file-info');
    if (uploadArea) uploadArea.style.display = 'none';
    if (fileInfo) fileInfo.style.display = 'flex';
    const displayName = state.uploadedInfo?.original_filename || state.uploadedFile?.name || state.uploadedInfo?.saved_filename || '已上传文件';
    document.getElementById('file-name').textContent = displayName;
    document.getElementById('file-size').textContent = state.uploadedInfo?.total_rows
      ? `${state.uploadedInfo.total_rows} 行 · ${(state.uploadedInfo.columns || []).length} 列`
      : '已恢复上次分析';
    document.getElementById('btn-analyze-uploaded').textContent = state.uploadedInfo?.saved_filename ? '📊 重新分析' : '📊 一键分析';
    if (state.uploadedInfo?.columns?.length) renderFieldMapping(state.uploadedInfo);
  }

  renderAnalysisResult(cached.analysisData, cached.activeDim);
  showToast('已恢复上次分析页面', 'success');
}

function renderDimensionTabs(dimensions) {
  const tabs = document.getElementById('analysis-tabs');
  if (!tabs || !dimensions) return;
  const preferred = ['功能', '材质', '主题', '年龄', '售价区间', '品牌占比'];
  const labels = preferred.concat(Object.keys(dimensions).filter(k => !preferred.includes(k)));
  tabs.innerHTML = labels
    .filter(label => dimensions[label])
    .map((label, index) => `<div class="tab-item ${index === 0 ? 'active' : ''}" data-dim="${escapeHtml(label)}">${escapeHtml(label)}</div>`)
    .join('');
}

function normalizeRuleWeights(weights = {}) {
  const normalized = {};
  Object.keys(DEFAULT_RULE_WEIGHTS).forEach(key => {
    const value = Number(weights[key]);
    normalized[key] = Number.isFinite(value) ? Math.max(0, Math.min(100, Math.round(value))) : DEFAULT_RULE_WEIGHTS[key];
  });
  return normalized;
}

function ruleWeightTotal(weights = state.ruleWeights) {
  return Object.values(weights || {}).reduce((sum, value) => sum + Number(value || 0), 0);
}

function ruleWeightFormula(weights = state.ruleWeights) {
  return `机会分 = 上架天数 × ${weights.avg_days || 0}% + 月销量 × ${weights.avg_sales || 0}% + 售价 × ${weights.avg_price || 0}% + ASIN数量 × ${weights.asin_count || 0}%`;
}

function normalizeRuleTrim(trim = {}) {
  let lower = Number(trim.lower);
  let upper = Number(trim.upper);
  lower = Number.isFinite(lower) ? Math.max(0, Math.min(49, Math.round(lower))) : DEFAULT_RULE_TRIM.lower;
  upper = Number.isFinite(upper) ? Math.max(51, Math.min(100, Math.round(upper))) : DEFAULT_RULE_TRIM.upper;
  if (lower >= upper) return { ...DEFAULT_RULE_TRIM };
  return { lower, upper };
}

function ruleTrimChanged(trim = state.ruleTrim) {
  const applied = normalizeRuleTrim(state.appliedRuleTrim || DEFAULT_RULE_TRIM);
  const current = normalizeRuleTrim(trim);
  return current.lower !== applied.lower || current.upper !== applied.upper;
}

function scoringMethodText() {
  return state.analysisData?.weight_config?.scoring_method || 'P5-P95截尾 + 百分位排名 + 固定权重加权';
}

function ruleWeightsChanged(weights = state.ruleWeights) {
  const applied = normalizeRuleWeights(state.appliedRuleWeights || DEFAULT_RULE_WEIGHTS);
  const current = normalizeRuleWeights(weights);
  return Object.keys(DEFAULT_RULE_WEIGHTS).some(key => Number(current[key]) !== Number(applied[key]));
}

function ruleConfigChanged() {
  return ruleWeightsChanged(state.ruleWeights) || ruleTrimChanged(state.ruleTrim);
}

function renderRuleWeightPanel() {
  const panel = document.getElementById('rule-weight-panel');
  if (!panel) return;
  const weights = normalizeRuleWeights(state.ruleWeights);
  state.ruleWeights = weights;
  const trim = normalizeRuleTrim(state.ruleTrim);
  state.ruleTrim = trim;
  const total = ruleWeightTotal(weights);
  const valid = total === 100;
  const changed = ruleConfigChanged();
  panel.innerHTML = `
    <div class="rule-weight-head">
      <div>
        <div class="rule-weight-title">机会评分权重</div>
        <div class="rule-weight-formula" id="rule-weight-formula">${escapeHtml(ruleWeightFormula(weights))}</div>
        <div class="rule-score-method">算法：${escapeHtml(scoringMethodText())}</div>
      </div>
      <div class="rule-weight-actions">
        <span class="rule-weight-total ${valid ? 'is-valid' : 'is-invalid'}" id="rule-weight-total">合计 ${total}%</span>
        <button class="btn btn-secondary btn-sm" id="btn-apply-rule-weights" type="button" ${valid && changed ? '' : 'disabled'}>${changed ? '应用规则重新分析' : '默认规则已应用'}</button>
      </div>
    </div>
    <div class="rule-trim-panel">
      <div class="rule-trim-title">截尾设置 <span>P${trim.lower}-P${trim.upper}</span></div>
      <div class="rule-trim-hint">用于压制极端值对机会分的影响。默认 P5-P95；低位越高、或高位越低，评分越保守。</div>
      <div class="rule-trim-grid">
        <label class="rule-trim-item">
          <span>低位截尾 P</span>
          <input class="rule-trim-input" type="number" min="0" max="49" step="1" value="${trim.lower}" data-trim-key="lower" aria-label="低位截尾百分位">
        </label>
        <label class="rule-trim-item">
          <span>高位截尾 P</span>
          <input class="rule-trim-input" type="number" min="51" max="100" step="1" value="${trim.upper}" data-trim-key="upper" aria-label="高位截尾百分位">
        </label>
      </div>
    </div>
    <div class="rule-weight-grid">
      ${Object.entries(RULE_WEIGHT_META).map(([key, meta]) => `
        <label class="rule-weight-item">
          <span class="rule-weight-label">${escapeHtml(meta.label)}</span>
          <span class="rule-weight-tip">${escapeHtml(meta.tip)}</span>
          <input class="rule-weight-input" type="number" min="0" max="100" step="1" value="${weights[key]}" data-weight-key="${key}" aria-label="${escapeHtml(meta.label)}权重">
        </label>`).join('')}
    </div>
    <div class="rule-weight-error" id="rule-weight-error" style="${valid ? 'display:none' : ''}">权重合计必须等于 100%</div>`;

  panel.querySelectorAll('.rule-weight-input').forEach(input => {
    input.addEventListener('input', () => {
      const next = collectRuleWeightsFromPanel();
      state.ruleWeights = next;
      updateRuleWeightStatus();
    });
  });
  panel.querySelectorAll('.rule-trim-input').forEach(input => {
    input.addEventListener('input', () => {
      state.ruleTrim = collectRuleTrimFromPanel();
      updateRuleWeightStatus();
    });
  });
  panel.querySelector('#btn-apply-rule-weights')?.addEventListener('click', applyRuleWeights);
}

function collectRuleWeightsFromPanel() {
  const weights = { ...DEFAULT_RULE_WEIGHTS };
  document.querySelectorAll('.rule-weight-input').forEach(input => {
    const key = input.dataset.weightKey;
    const value = Number(input.value);
    weights[key] = Number.isFinite(value) ? Math.max(0, Math.min(100, Math.round(value))) : 0;
    input.value = weights[key];
  });
  return weights;
}

function collectRuleTrimFromPanel() {
  const trim = { ...DEFAULT_RULE_TRIM };
  document.querySelectorAll('.rule-trim-input').forEach(input => {
    const key = input.dataset.trimKey;
    const value = Number(input.value);
    trim[key] = Number.isFinite(value) ? Math.round(value) : DEFAULT_RULE_TRIM[key];
  });
  const normalized = normalizeRuleTrim(trim);
  document.querySelectorAll('.rule-trim-input').forEach(input => {
    input.value = normalized[input.dataset.trimKey];
  });
  return normalized;
}

function updateRuleWeightStatus() {
  const total = ruleWeightTotal(state.ruleWeights);
  const valid = total === 100;
  const totalEl = document.getElementById('rule-weight-total');
  const errorEl = document.getElementById('rule-weight-error');
  const formulaEl = document.getElementById('rule-weight-formula');
  const btn = document.getElementById('btn-apply-rule-weights');
  const changed = ruleConfigChanged();
  if (totalEl) {
    totalEl.textContent = `合计 ${total}%`;
    totalEl.classList.toggle('is-valid', valid);
    totalEl.classList.toggle('is-invalid', !valid);
  }
  if (errorEl) errorEl.style.display = valid ? 'none' : '';
  if (formulaEl) formulaEl.textContent = ruleWeightFormula(state.ruleWeights);
  if (btn) {
    btn.disabled = !valid || !changed;
    btn.textContent = changed ? '应用规则重新分析' : '默认规则已应用';
  }
}

async function applyRuleWeights() {
  state.ruleWeights = collectRuleWeightsFromPanel();
  state.ruleTrim = collectRuleTrimFromPanel();
  if (ruleWeightTotal(state.ruleWeights) !== 100) {
    showToast('权重合计必须等于 100%', 'error');
    updateRuleWeightStatus();
    return;
  }
  const req = state.lastAnalysisRequest || {};
  const filename = req.filename || state.uploadedInfo?.saved_filename;
  if (!filename) {
    showToast('请先上传并完成一次分析', 'error');
    return;
  }
  await runAnalysis(filename, req.fieldMapping || collectFieldMapping(), req.extensionFields || collectExtensionFields());
}

function renderAnalysisModules(modules) {
  const grid = document.getElementById('analysis-module-grid');
  if (!grid) return;
  const allowedKeys = ['theme_price', 'function_price', 'material_price', 'brand_layout'];
  const filteredModules = Object.fromEntries(Object.entries(modules || {}).filter(([key]) => allowedKeys.includes(key)));
  const entries = Object.entries(filteredModules);
  const orderedEntries = (state.analysisData?.module_order || allowedKeys)
    .filter(key => filteredModules?.[key])
    .map(key => [key, modules[key]])
    .concat(entries.filter(([key]) => !(state.analysisData?.module_order || allowedKeys).includes(key)));
  if (!orderedEntries.length) {
    grid.innerHTML = '<div class="empty-cell">暂无规则分析模块</div>';
    return;
  }
  const activeKey = orderedEntries.some(([key]) => key === state.activeRuleModule)
    ? state.activeRuleModule
    : orderedEntries[0][0];
  state.activeRuleModule = activeKey;
  const activeModule = modules[activeKey] || {};
  const fieldHint = (activeModule.group_fields || [])
    .filter(Boolean)
    .map(v => escapeHtml(v))
    .join(' × ');
  grid.innerHTML = `
    <div class="rule-module-tabs">
      ${orderedEntries.map(([key, module]) => `
        <button class="rule-module-tab ${key === activeKey ? 'active' : ''}" type="button" data-rule-module="${escapeHtml(key)}">
          ${escapeHtml(RULE_MODULE_LABELS[key] || module.title || key)}
        </button>`).join('')}
    </div>
    <article class="analysis-module-card is-pivot" data-module="${escapeHtml(activeKey)}">
      <div class="analysis-module-head">
        <div>
          <h3>${escapeHtml(activeModule.title || RULE_MODULE_LABELS[activeKey] || activeKey)}</h3>
          <p>${escapeHtml(activeModule.summary || '该模块已完成多维规则聚合。')}</p>
        </div>
        <div class="rule-view-switch" role="group" aria-label="规则表格视图切换">
          <button type="button" class="${state.ruleViewMode === 'pivot' ? 'active' : ''}" data-rule-view="pivot">透视矩阵</button>
          <button type="button" class="${state.ruleViewMode === 'detail' ? 'active' : ''}" data-rule-view="detail">纵向明细</button>
        </div>
      </div>
      <div class="module-meta">${fieldHint}</div>
      ${renderModuleTable(activeModule.detail_rows || activeModule.rows || [], '透视矩阵', activeKey, activeModule)}
    </article>`;
  grid.querySelectorAll('.rule-module-tab').forEach(tab => {
    tab.addEventListener('click', () => {
      state.activeRuleModule = tab.dataset.ruleModule || '';
      state.ruleTablePages[state.activeRuleModule] = state.ruleTablePages[state.activeRuleModule] || 1;
      saveAnalysisCache({ activeRuleModule: state.activeRuleModule });
      renderAnalysisModules(state.analysisData?.module_insights || {});
    });
  });
  grid.querySelectorAll('[data-rule-view]').forEach(btn => {
    btn.addEventListener('click', () => {
      state.ruleViewMode = btn.dataset.ruleView === 'detail' ? 'detail' : 'pivot';
      state.ruleTablePages[activeKey] = 1;
      saveAnalysisCache({ ruleViewMode: state.ruleViewMode, ruleTablePages: state.ruleTablePages });
      renderAnalysisModules(state.analysisData?.module_insights || {});
    });
  });
  grid.querySelectorAll('.module-page-btn').forEach(btn => {
    btn.addEventListener('click', () => {
      const page = Number(btn.dataset.page || 1);
      state.ruleTablePages[activeKey] = page;
      saveAnalysisCache({ activeRuleModule: activeKey, ruleTablePages: state.ruleTablePages });
      renderAnalysisModules(state.analysisData?.module_insights || {});
    });
  });
  const sizeSelect = grid.querySelector('.module-page-size');
  if (sizeSelect) {
    sizeSelect.addEventListener('change', () => {
      state.ruleTablePageSize = Number(sizeSelect.value || 50);
      state.ruleTablePages[activeKey] = 1;
      saveAnalysisCache({
        activeRuleModule: activeKey,
        ruleTablePages: state.ruleTablePages,
        ruleTablePageSize: state.ruleTablePageSize
      });
      renderAnalysisModules(state.analysisData?.module_insights || {});
    });
  }
}

function moduleProductMeta(product = {}) {
  const parts = [];
  if (product.brand) parts.push(product.brand);
  if (product.asin) parts.push('ASIN ' + product.asin);
  if (product.price) parts.push('$' + Number(product.price || 0).toFixed(2));
  if (product.sales) parts.push('月销 ' + Number(product.sales || 0).toLocaleString());
  return parts.join(' · ');
}

function formatScoreBreakdown(text = '') {
  return String(text || '-').replace(/^百分位贡献[:：]\s*/, '') || '-';
}

function openImagePreview(src, title = '', meta = '') {
  const modal = document.getElementById('image-preview-modal');
  const img = document.getElementById('image-preview-img');
  const info = document.getElementById('image-preview-info');
  if (!modal || !img || !src) return;
  img.src = src;
  img.alt = title || '商品图片预览';
  if (info) {
    info.innerHTML = `
      <div class="image-preview-title">${escapeHtml(title || '代表商品')}</div>
      <div class="image-preview-meta">${escapeHtml(meta || '')}</div>`;
  }
  modal.classList.add('show');
  modal.setAttribute('aria-hidden', 'false');
}

function closeImagePreview() {
  const modal = document.getElementById('image-preview-modal');
  const img = document.getElementById('image-preview-img');
  if (!modal) return;
  modal.classList.remove('show');
  modal.setAttribute('aria-hidden', 'true');
  if (img) img.removeAttribute('src');
}

function renderModuleTable(rows, title, moduleKey = '', module = {}) {
  const rankedRows = markOpportunityTopRows(rows || []);
  if (state.ruleViewMode === 'detail') {
    return renderModuleDetailTable(rankedRows, '交叉明细', moduleKey);
  }
  const groupFields = moduleGroupFields(module);
  const pivotColumns = buildModulePivotColumns(rankedRows, groupFields);
  const pageSize = Math.max(20, Number(state.ruleTablePageSize || 50));
  const totalRows = pivotColumns.length;
  const totalPages = Math.max(1, Math.ceil(totalRows / pageSize));
  const page = Math.min(Math.max(1, Number(state.ruleTablePages[moduleKey] || 1)), totalPages);
  const start = (page - 1) * pageSize;
  const pageColumns = pivotColumns.slice(start, start + pageSize);
  state.ruleTablePages[moduleKey] = page;
  const body = pageColumns.length ? renderModulePivotBody(pageColumns) : '<tr><td class="empty-cell">暂无明细</td></tr>';
  const header = pageColumns.length ? renderModulePivotHeader(pageColumns, groupFields) : '';
  const tableMinWidth = Math.max(1060, 118 + pageColumns.length * 128);
  const pageControls = totalRows > pageSize ? `
    <div class="module-table-toolbar">
      <span>共 ${totalRows.toLocaleString()} 列组合 · 第 ${page} / ${totalPages} 页</span>
      <label>每页
        <select class="module-page-size">
          ${[20, 50, 100, 200].map(size => `<option value="${size}" ${size === pageSize ? 'selected' : ''}>${size}</option>`).join('')}
        </select>
      </label>
      <button type="button" class="module-page-btn" data-page="${Math.max(1, page - 1)}" ${page <= 1 ? 'disabled' : ''}>上一页</button>
      <button type="button" class="module-page-btn" data-page="${Math.min(totalPages, page + 1)}" ${page >= totalPages ? 'disabled' : ''}>下一页</button>
    </div>` : `<div class="module-table-toolbar"><span>共 ${totalRows.toLocaleString()} 列组合</span></div>`;
  return `
    <div class="module-pivot-block">
      <div class="module-pivot-title">${escapeHtml(title)}</div>
      ${pageControls}
      <div class="module-pivot-scroll" tabindex="0" aria-label="${escapeHtml(title)}可横向滚动表格">
        <table class="module-pivot-table" style="min-width:${tableMinWidth}px">
          ${header}
          <tbody>${body}</tbody>
        </table>
      </div>
    </div>`;
}

function renderModuleDetailTable(rows, title, moduleKey = '') {
  const pageSize = Math.max(20, Number(state.ruleTablePageSize || 50));
  const totalRows = rows.length;
  const totalPages = Math.max(1, Math.ceil(totalRows / pageSize));
  const page = Math.min(Math.max(1, Number(state.ruleTablePages[moduleKey] || 1)), totalPages);
  const start = (page - 1) * pageSize;
  const pageRows = rows.slice(start, start + pageSize);
  state.ruleTablePages[moduleKey] = page;
  const body = pageRows.length ? pageRows.map((r, i) => {
    const product = r.representative_product || {};
    const img = product.image_url
      ? `<button class="module-image-btn" type="button" data-img="${escapeHtml(product.image_url)}" data-title="${escapeHtml(product.name || r.name || '')}" data-meta="${escapeHtml(moduleProductMeta(product))}"><img class="module-table-img" src="${escapeHtml(product.image_url)}" alt="${escapeHtml(product.name || r.name || '')}" loading="lazy"></button>`
      : '<div class="module-table-img is-empty">主图</div>';
    const nameParts = [r.group_1, r.group_2, r.group_3].filter(Boolean);
    const nameTitle = nameParts.join(' / ') || r.name || '-';
    const nameHtml = `<div class="module-combo-cell">${nameParts.length ? nameParts.map(part => `<span>${escapeHtml(part)}</span>`).join('') : escapeHtml(nameTitle)}</div>`;
    const breakdownText = formatScoreBreakdown(r.score_breakdown?.text);
    return `
      <tr class="${(start + i) % 2 ? 'is-alt' : ''} ${r.is_highlight ? 'is-highlight' : ''} ${r.__isOpportunityTop ? 'is-opportunity-top' : ''}">
        <td title="${escapeHtml(nameTitle)}">${nameHtml}${r.__isOpportunityTop ? '<span class="opportunity-top-badge">🔥 重点机会</span>' : ''}</td>
        <td>${Number(r.opportunity_score || 0).toFixed(1)}</td>
        <td title="${escapeHtml(breakdownText)}">${escapeHtml(breakdownText)}</td>
        <td>${Number(r.asin_count || 0).toLocaleString()}</td>
        <td>${Number(r.total_sales || 0).toLocaleString()}</td>
        <td>${Number(r.sales_ratio || 0).toFixed(1)}%</td>
        <td>${Number(r.avg_sales || 0).toLocaleString()}</td>
        <td>$${Number(r.total_revenue || 0).toLocaleString()}</td>
        <td>$${Number(r.avg_price || 0).toFixed(2)}</td>
        <td>${Number(r.avg_days || 0).toFixed(0)}天</td>
        <td>${img}</td>
      </tr>`;
  }).join('') : '<tr><td colspan="11" class="empty-cell">暂无明细</td></tr>';
  const pageControls = renderModulePageControls(totalRows, page, totalPages, pageSize, '行');
  return `
    <div class="module-pivot-block">
      <div class="module-pivot-title">${escapeHtml(title)}</div>
      ${pageControls}
      <div class="module-pivot-scroll">
        <table class="module-pivot-table is-detail">
          <thead>
            <tr>
              <th>组合</th>
              <th>机会分</th>
              <th>权重贡献说明</th>
              <th>ASIN数量</th>
              <th>月总销量</th>
              <th>月销量占比</th>
              <th>平均销量/款</th>
              <th>月总销售额</th>
              <th>平均售价</th>
              <th>平均上架天数</th>
              <th>代表图</th>
            </tr>
          </thead>
          <tbody>${body}</tbody>
        </table>
      </div>
    </div>`;
}

function renderModulePageControls(totalRows, page, totalPages, pageSize, unit = '列组合') {
  if (totalRows <= pageSize) return `<div class="module-table-toolbar"><span>共 ${totalRows.toLocaleString()} ${unit}</span></div>`;
  return `
    <div class="module-table-toolbar">
      <span>共 ${totalRows.toLocaleString()} ${unit} · 第 ${page} / ${totalPages} 页</span>
      <label>每页
        <select class="module-page-size">
          ${[20, 50, 100, 200].map(size => `<option value="${size}" ${size === pageSize ? 'selected' : ''}>${size}</option>`).join('')}
        </select>
      </label>
      <button type="button" class="module-page-btn" data-page="${Math.max(1, page - 1)}" ${page <= 1 ? 'disabled' : ''}>上一页</button>
      <button type="button" class="module-page-btn" data-page="${Math.min(totalPages, page + 1)}" ${page >= totalPages ? 'disabled' : ''}>下一页</button>
    </div>`;
}

function markOpportunityTopRows(rows = []) {
  const topKeys = new Set(
    rows
      .map((row, index) => ({ index, score: moduleNumeric(row, 'opportunity_score') }))
      .filter(item => item.score > 0)
      .sort((a, b) => b.score - a.score)
      .slice(0, 5)
      .map(item => item.index)
  );
  return rows.map((row, index) => ({ ...row, __isOpportunityTop: topKeys.has(index) }));
}

function moduleOpportunityClass(row = {}) {
  const classes = [];
  if (row.isSubtotal) classes.push('is-subtotal');
  if (row.__isOpportunityTop) classes.push('is-opportunity-top');
  return classes.join(' ');
}

function moduleGroupFields(module = {}) {
  const fields = (module.group_fields || []).filter(Boolean).slice(0, 3);
  if (fields.length) return fields;
  const titleParts = String(module.title || '').replace('布局', '').split('×').map(v => v.trim()).filter(Boolean);
  return titleParts.slice(0, 3).length ? titleParts.slice(0, 3) : ['分组'];
}

function moduleGroupValue(row = {}, depth = 1) {
  return String(row[`group_${depth}`] || '-').trim() || '-';
}

function moduleNumeric(row = {}, key) {
  const value = Number(row[key] || 0);
  return Number.isFinite(value) ? value : 0;
}

function buildModuleSubtotal(rows = [], primary = '', depth = 2) {
  const asinCount = rows.reduce((sum, row) => sum + moduleNumeric(row, 'asin_count'), 0);
  const totalSales = rows.reduce((sum, row) => sum + moduleNumeric(row, 'total_sales'), 0);
  const totalRevenue = rows.reduce((sum, row) => sum + moduleNumeric(row, 'total_revenue'), 0);
  const weightedBase = rows.reduce((sum, row) => sum + Math.max(moduleNumeric(row, 'asin_count'), 1), 0) || 1;
  const subtotal = {
    group_1: primary,
    asin_count: asinCount,
    total_sales: totalSales,
    avg_sales: asinCount ? totalSales / asinCount : 0,
    sales_ratio: rows.reduce((sum, row) => sum + moduleNumeric(row, 'sales_ratio'), 0),
    total_revenue: totalRevenue,
    avg_price: rows.reduce((sum, row) => sum + moduleNumeric(row, 'avg_price') * Math.max(moduleNumeric(row, 'asin_count'), 1), 0) / weightedBase,
    avg_days: rows.reduce((sum, row) => sum + moduleNumeric(row, 'avg_days') * Math.max(moduleNumeric(row, 'asin_count'), 1), 0) / weightedBase,
    opportunity_score: rows.reduce((sum, row) => sum + moduleNumeric(row, 'opportunity_score'), 0) / Math.max(rows.length, 1),
    isSubtotal: true
  };
  subtotal[`group_${depth}`] = `${primary} 汇总`;
  return subtotal;
}

function buildModulePivotColumns(rows = [], groupFields = []) {
  const depth = Math.min(Math.max(groupFields.length, 1), 3);
  return [...rows].sort((a, b) => {
    const left = [1, 2, 3].slice(0, depth).map(index => moduleGroupValue(a, index)).join('\u0000');
    const right = [1, 2, 3].slice(0, depth).map(index => moduleGroupValue(b, index)).join('\u0000');
    return left.localeCompare(right, 'zh-Hans-CN');
  });
}

function renderModulePivotHeader(columns = [], groupFields = []) {
  const depth = Math.min(Math.max(groupFields.length, 1), 3);
  const fieldRow = `<tr class="module-pivot-field-row"><th></th>${columns.map((_, index) => `<th>${index < depth ? escapeHtml(groupFields[index] || '') : ''}</th>`).join('')}</tr>`;
  const valueRows = [];
  for (let level = 1; level <= depth; level += 1) {
    valueRows.push(`
      <tr class="module-pivot-header-row">
        <th>${level === depth ? '值' : ''}</th>
        ${columns.map(row => `<th class="${moduleOpportunityClass(row)}">${escapeHtml(moduleGroupValue(row, level))}${level === depth && row.__isOpportunityTop ? '<span class="opportunity-top-badge">🔥 重点机会</span>' : ''}</th>`).join('')}
      </tr>`);
  }
  return `<thead>${fieldRow}${valueRows.join('')}</thead>`;
}

function renderModulePivotBody(columns = []) {
  const metrics = [
    ['ASIN数量', 'asin_count', value => Number(value || 0).toLocaleString()],
    ['月总销量', 'total_sales', value => Number(value || 0).toLocaleString()],
    ['平均月销量', 'avg_sales', value => Number(value || 0).toLocaleString(undefined, { maximumFractionDigits: 1 })],
    ['月销量占比', 'sales_ratio', value => `${Number(value || 0).toFixed(2)}%`],
    ['月销售额($)', 'total_revenue', value => `$${Number(value || 0).toLocaleString(undefined, { maximumFractionDigits: 0 })}`],
    ['平均价格($)', 'avg_price', value => `$${Number(value || 0).toFixed(1)}`],
    ['平均上架天数', 'avg_days', value => Number(value || 0).toFixed(1)],
    ['机会分', 'opportunity_score', value => Number(value || 0).toFixed(1)]
  ];
  const metricRows = metrics.map(([label, key, formatter]) => `
    <tr>
      <th>${escapeHtml(label)}</th>
      ${columns.map(row => `<td class="${moduleOpportunityClass(row)}">${escapeHtml(formatter(moduleNumeric(row, key)))}</td>`).join('')}
    </tr>`).join('');
  const imageRow = columns.map(row => {
    const product = row.representative_product || {};
    const img = product.image_url
      ? `<button class="module-image-btn" type="button" data-img="${escapeHtml(product.image_url)}" data-title="${escapeHtml(product.name || row.name || '')}" data-meta="${escapeHtml(moduleProductMeta(product))}"><img class="module-table-img" src="${escapeHtml(product.image_url)}" alt="${escapeHtml(product.name || row.name || '')}" loading="lazy"></button>`
      : '<div class="module-table-img is-empty">主图</div>';
    return `<td class="${moduleOpportunityClass(row)}">${img}</td>`;
  }).join('');
  return `${metricRows}
    <tr>
      <th>代表图</th>
      ${imageRow}
    </tr>`;
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, m => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[m]));
}

function autoPickColumn(columns, role) {
  const lowered = columns.map(c => ({ raw: c, lower: c.toLowerCase().trim() }));
  for (const kw of role.keywords) {
    const hit = lowered.find(c => c.lower.includes(kw.toLowerCase()));
    if (hit) return hit.raw;
  }
  return '';
}

function renderFieldMapping(info) {
  const panel = document.getElementById('field-map-panel');
  const grid = document.getElementById('field-map-grid');
  const columns = info?.columns || [];
  if (!columns.length) {
    panel.style.display = 'none';
    return;
  }
  panel.style.display = '';
  grid.innerHTML = FIELD_ROLES.map(role => {
    const selected = autoPickColumn(columns, role);
    const options = [''].concat(columns).map(col => (
      `<option value="${escapeHtml(col)}" ${col === selected ? 'selected' : ''}>${col ? escapeHtml(col) : '不使用'}</option>`
    )).join('');
    return `
      <label class="field-map-item">
        <span>${escapeHtml(role.label)}</span>
        <select class="field-map-select" data-key="${role.key}">${options}</select>
      </label>`;
  }).join('');
  renderCustomFieldRows(columns);
}

function collectFieldMapping() {
  const mapping = {};
  document.querySelectorAll('.field-map-select[data-key]').forEach(sel => {
    if (sel.value) mapping[sel.dataset.key] = sel.value;
  });
  return mapping;
}

function renderCustomFieldRows(columns = state.uploadedInfo?.columns || []) {
  const box = document.getElementById('custom-field-list');
  if (!box) return;
  box.innerHTML = state.customFields.map((field, index) => {
    const options = [''].concat(columns).map(col => (
      `<option value="${escapeHtml(col)}" ${col === field.column ? 'selected' : ''}>${col ? escapeHtml(col) : '选择字段'}</option>`
    )).join('');
    return `
      <div class="custom-field-row" data-index="${index}">
        <input class="form-input custom-field-label" value="${escapeHtml(field.label)}" placeholder="分析名称，如：卖家类型">
        <select class="field-map-select custom-field-column">${options}</select>
        <button class="btn btn-secondary btn-sm custom-field-remove" type="button">删除</button>
      </div>`;
  }).join('');

  box.querySelectorAll('.custom-field-row').forEach(row => {
    const index = Number(row.dataset.index);
    row.querySelector('.custom-field-label').addEventListener('input', e => {
      state.customFields[index].label = e.target.value.trim();
    });
    row.querySelector('.custom-field-column').addEventListener('change', e => {
      state.customFields[index].column = e.target.value;
    });
    row.querySelector('.custom-field-remove').addEventListener('click', () => {
      state.customFields.splice(index, 1);
      renderCustomFieldRows(columns);
    });
  });
}

function addCustomField() {
  state.customFields.push({ label: '', column: '' });
  renderCustomFieldRows();
}

function collectExtensionFields() {
  return state.customFields
    .map(f => ({ label: (f.label || f.column || '').trim(), column: f.column || '' }))
    .filter(f => f.label && f.column);
}

// ── 01 市场大盘 KPI ──────────────────────────
function renderMarketOverview(m) {
  if (!m) return;
  document.getElementById('kpi-listings').textContent = m.total_listings.toLocaleString();
  document.getElementById('kpi-total-sales').textContent = Number(m.total_sales || 0).toLocaleString();
  document.getElementById('kpi-avg-sales').textContent = Number(m.avg_sales_per_sku || 0).toLocaleString();
  document.getElementById('kpi-avg-price').textContent = '$' + m.avg_price.toFixed(2);
  document.getElementById('kpi-avg-days').textContent = m.avg_listing_days != null ? `${Number(m.avg_listing_days).toLocaleString()}天` : '-';
  document.getElementById('kpi-avg-rating').textContent = m.avg_rating != null ? `${Number(m.avg_rating).toFixed(2)}★` : '-';
  document.getElementById('kpi-new-activity').textContent = m.new_product_activity_ratio != null
    ? `${Number(m.new_product_activity_ratio).toFixed(1)}% (${Number(m.new_product_count || 0).toLocaleString()}/${Number(m.sku_count || 0).toLocaleString()})`
    : '-';
  document.getElementById('kpi-new-price').textContent = m.new_product_avg_price != null ? '$' + Number(m.new_product_avg_price).toFixed(2) : '-';
  document.getElementById('kpi-new-rating').textContent = m.new_product_avg_rating != null ? `${Number(m.new_product_avg_rating).toFixed(2)}★` : '-';
  if (m.fba_ratio !== null) {
    document.getElementById('kpi-fba-card').style.display = '';
    document.getElementById('kpi-fba').textContent = m.fba_ratio + '%';
  }
  if (m.cn_seller_ratio !== null) {
    document.getElementById('kpi-cn-card').style.display = '';
    document.getElementById('kpi-cn').textContent = m.cn_seller_ratio + '%';
  }
}

function resetMarketOverview() {
  [
    'kpi-listings',
    'kpi-total-sales',
    'kpi-avg-sales',
    'kpi-avg-price',
    'kpi-avg-days',
    'kpi-avg-rating',
    'kpi-new-activity',
    'kpi-new-price',
    'kpi-new-rating',
    'kpi-fba',
    'kpi-cn'
  ].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.textContent = '-';
  });
  ['kpi-fba-card', 'kpi-cn-card'].forEach(id => {
    const el = document.getElementById(id);
    if (el) el.style.display = 'none';
  });
}

// ── 02 竞争格局 ─────────────────────────────
function renderCompetitiveLandscape(bands, market) {
  const chart = document.getElementById('price-band-chart');
  const insights = document.getElementById('insight-cards');
  chart.innerHTML = '';
  insights.innerHTML = '';
  renderDistributionControls();
  renderDistributionChart();
  renderLeaderboardControls();
  renderLeaderboard(state.analysisData?.visuals?.bubbles || []);
}

function renderDistributionControls() {
  const controls = document.getElementById('distribution-controls');
  if (!controls || controls.dataset.ready === '1') return;
  const labels = distributionGroupFields();
  const metrics = [
    { key: '__count', label: 'SKU 数' },
    ...chartNumericFields()
  ];
  const defaultGroup = preferredGroupField(labels);
  controls.innerHTML = `
    <label class="bubble-control-item">分组字段
      <select id="distribution-group-field" class="field-map-select">
        ${labels.map(m => `<option value="${m.key}" ${m.key === defaultGroup ? 'selected' : ''}>${m.label}</option>`).join('')}
      </select>
    </label>
    <label class="bubble-control-item">指标
      <select id="distribution-metric-field" class="field-map-select">
        ${metrics.map(m => `<option value="${m.key}" ${m.key === '__count' ? 'selected' : ''}>${m.label}</option>`).join('')}
      </select>
    </label>
    <label class="bubble-control-item">展示数量
      <select id="distribution-limit" class="field-map-select">
        <option value="6">Top 6</option>
        <option value="10" selected>Top 10</option>
        <option value="15">Top 15</option>
      </select>
    </label>`;
  controls.dataset.ready = '1';
  controls.querySelectorAll('select').forEach(sel => {
    sel.addEventListener('change', () => renderDistributionChart());
  });
}

function formatMetricValue(value, metricField) {
  if (metricField === '__count') return Number(value || 0).toLocaleString();
  const label = metricLabel(metricField);
  if (['价格', '月销售额', 'FBA($)', '新品平均售价'].includes(label)) return '$' + Number(value || 0).toLocaleString();
  if (['留评率', '毛利率', '新品活跃度'].includes(label)) return Number(value || 0).toFixed(1) + '%';
  if (['评分', '平均星级', '新品平均星级'].includes(label)) return Number(value || 0).toFixed(2) + '★';
  return formatAxisValue(Number(value || 0));
}

function metricAggregationMode(metricField) {
  if (metricField === '__count') return 'count';
  const avgFields = new Set(['price', 'rating', 'review_rate', 'fba_fee', 'margin', 'days']);
  return avgFields.has(metricField) ? 'avg' : 'sum';
}

function preferredGroupField(labels) {
  const preferred = [
    'tag_theme',
    'tag_function',
    'tag_category',
    'tag_material',
    'tag_age',
    'tag_price_bucket',
    'brand'
  ];
  return preferred.map(key => labels.find(f => f.key === key)).find(Boolean)?.key
    || labels.find(f => f.key.startsWith('tag_'))?.key
    || labels[0]?.key
    || '';
}

function shouldSplitGroupField(fieldKey) {
  return !new Set(['tag_theme', 'tag_function', 'tag_material', 'tag_age', 'tag_price_bucket']).has(fieldKey);
}

function groupFieldValues(row, fieldKey) {
  const raw = row[fieldKey] || '未填写';
  if (!shouldSplitGroupField(fieldKey)) {
    const value = String(raw).trim();
    return [value || '未填写'];
  }
  return String(raw)
    .split(/[、,，\+/；;]+/)
    .map(part => part.trim() || '未填写')
    .filter(Boolean);
}

function buildDistributionRows() {
  const rows = state.analysisData?.visuals?.distribution_rows || state.analysisData?.visuals?.bubbles || [];
  const groupField = document.getElementById('distribution-group-field')?.value || '';
  const metricField = document.getElementById('distribution-metric-field')?.value || '__count';
  const limit = Number(document.getElementById('distribution-limit')?.value || 10);
  if (!groupField || !rows.length) return [];

  const groups = {};
  const mode = metricAggregationMode(metricField);
  rows.forEach(row => {
    groupFieldValues(row, groupField).forEach(name => {
      if (!groups[name]) groups[name] = { band: name, value: 0, rawValue: 0, count: 0 };
      groups[name].count += 1;
      groups[name].rawValue += mode === 'count' ? 1 : Number(row[metricField]) || 0;
    });
  });
  const prepared = Object.values(groups).map(g => ({
    ...g,
    value: mode === 'avg' ? g.rawValue / Math.max(g.count, 1) : g.rawValue
  })).sort((a, b) => b.value - a.value);

  if (prepared.length <= limit) return prepared;
  const head = prepared.slice(0, Math.max(limit - 1, 1));
  const tail = prepared.slice(Math.max(limit - 1, 1));
  const tailCount = tail.reduce((sum, g) => sum + g.count, 0);
  const tailRaw = tail.reduce((sum, g) => sum + g.rawValue, 0);
  const other = {
    band: `其他 ${tail.length} 项`,
    value: mode === 'avg' ? tailRaw / Math.max(tailCount, 1) : tailRaw,
    rawValue: tailRaw,
    count: tailCount,
    is_other: true
  };
  return head.concat(other);
}

function renderDistributionChart() {
  const chart = document.getElementById('price-band-chart');
  if (!chart) return;
  chart.innerHTML = '';
  const metricField = document.getElementById('distribution-metric-field')?.value || '__count';
  const rows = buildDistributionRows();
  if (!rows.length) {
    chart.innerHTML = '<div class="empty-cell">暂无可分布分析的数据</div>';
    return;
  }
  const values = rows.map(r => Number(r.value) || 0);
  const maxValue = Math.max(...values, 1);
  const totalValue = values.reduce((sum, v) => sum + v, 0) || 1;
  const positiveValues = values.filter(v => v > 0);
  const minPositive = positiveValues.length ? Math.min(...positiveValues) : 0;
  const maxPositive = positiveValues.length ? Math.max(...positiveValues) : 0;
  const rangeRatio = minPositive > 0 ? maxPositive / minPositive : 1;
  const useSqrtScale = rangeRatio > 18;
  const scaledMax = useSqrtScale ? Math.sqrt(maxValue) : maxValue;
  const ticks = [1, 0.75, 0.5, 0.25, 0].map(rate => ({
    value: Math.round(maxValue * rate),
    pos: rate * 100
  }));
  let cumulative = 0;
  const barsHtml = rows.map((row, index) => {
    const value = Number(row.value) || 0;
    const scaled = useSqrtScale ? Math.sqrt(value) : value;
    const pct = value <= 0 ? 0 : (scaled / Math.max(scaledMax, 1)) * 100;
    cumulative += value;
    const share = metricAggregationMode(metricField) === 'avg' ? null : (value / totalValue) * 100;
    const isOpportunity = value > 0 && value === minPositive;
    const shapeClass = `shape-${index % 4}`;
    return `
      <div class="price-band-item ${value <= 0 ? 'is-empty' : ''} ${row.is_other ? 'is-other' : ''}" title="${escapeHtml(row.band)}\n${metricLabel(metricField)}: ${formatMetricValue(value, metricField)}\nSKU: ${Number(row.count || 0).toLocaleString()}${share == null ? '' : `\n占比: ${share.toFixed(1)}%`}">
        <div class="price-band-plot">
          <span class="price-band-count ${isOpportunity ? 'is-opportunity' : ''}" style="bottom:${Math.min(100, Math.max(0, pct))}%">${formatMetricValue(value, metricField)}</span>
          <div class="price-band-bar ${shapeClass} ${isOpportunity ? 'is-opportunity' : ''} ${value <= 0 ? 'is-empty' : ''}" style="height:${pct}%;"></div>
          ${share == null ? '' : `<span class="distribution-share" style="bottom:${Math.min(96, Math.max(8, (cumulative / totalValue) * 100))}%">${share.toFixed(0)}%</span>`}
        </div>
        <div class="price-band-caption">
          <span class="price-band-label" title="${escapeHtml(row.band)}">${escapeHtml(row.band)}</span>
          <span class="price-band-sub">${Number(row.count || 0).toLocaleString()} SKU${share == null ? '' : ` · ${share.toFixed(1)}%`}</span>
        </div>
      </div>`;
  }).join('');
  chart.innerHTML = `
    <div class="distribution-title">${escapeHtml(metricLabel(metricField))} 按 ${escapeHtml(metricLabel(document.getElementById('distribution-group-field')?.value || ''))} 分布${useSqrtScale ? ' · 已启用视觉压缩' : ''}</div>
    <div class="distribution-axis">
      ${ticks.map(tick => `
        <span style="bottom:${tick.pos}%">${formatMetricValue(tick.value, metricField)}</span>
      `).join('')}
    </div>
    <div class="distribution-grid">
      ${ticks.map(tick => `<i style="bottom:${tick.pos}%"></i>`).join('')}
    </div>
    <div class="price-band-bars">${barsHtml}</div>`;
  renderDistributionInsights(rows, metricField);
}

function renderDistributionInsights(rows, metricField) {
  const insights = document.getElementById('insight-cards');
  if (!insights) return;
  insights.innerHTML = '';
  if (!rows.length) return;
  const groupField = document.getElementById('distribution-group-field')?.value || '';
  const metricName = metricLabel(metricField);
  const groupName = metricLabel(groupField);
  const top = rows.reduce((a, b) => Number(a.value || 0) > Number(b.value || 0) ? a : b, rows[0]);
  const positives = rows.filter(r => Number(r.value) > 0 && !r.is_other);
  const opp = positives.length ? positives.reduce((a, b) => Number(a.value || 0) < Number(b.value || 0) ? a : b, positives[0]) : null;
  const total = rows.reduce((sum, r) => sum + Number(r.value || 0), 0) || 1;
  const topShare = metricAggregationMode(metricField) === 'avg' ? null : Number(top.value || 0) / total * 100;
  const concentration = topShare == null ? '用于对比不同分组的均值水平' : (topShare >= 50 ? '集中度高' : topShare >= 30 ? '集中度中等' : '分布较分散');

  insights.innerHTML += `
    <div class="insight-card is-primary">
      <div class="insight-title">${escapeHtml(groupName)}头部组：${escapeHtml(top.band)}</div>
      <div class="insight-body">${escapeHtml(top.band)} 的 ${escapeHtml(metricName)} 为 ${formatMetricValue(top.value, metricField)}${topShare == null ? '' : `，占当前展示分组 ${topShare.toFixed(1)}%`}。</div>
    </div>`;
  if (opp) {
    insights.innerHTML += `
      <div class="insight-card is-warning">
        <div class="insight-title">低竞争观察组：${escapeHtml(opp.band)}</div>
        <div class="insight-body">${escapeHtml(opp.band)} 当前 ${escapeHtml(metricName)} 为 ${formatMetricValue(opp.value, metricField)}，SKU ${Number(opp.count || 0).toLocaleString()} 个，可结合销量、价格和上架天数继续判断是否切入。</div>
      </div>`;
  }
  insights.innerHTML += `
    <div class="insight-card">
      <div class="insight-title">分布形态：${concentration}</div>
      <div class="insight-body">当前按「${escapeHtml(groupName)}」拆分，共展示 ${rows.length} 个分组；长尾分组会自动合并，适配不同产品类目的字段数量。</div>
    </div>`;
}

function renderLeaderboardControls() {
  const controls = document.getElementById('leaderboard-controls');
  if (!controls || controls.dataset.ready === '1') return;
  const metrics = chartNumericFields();
  const defaultMetric = metrics.find(m => m.key === 'sales')?.key || metrics.find(m => m.key === 'revenue')?.key || metrics[0]?.key || 'sales';
  controls.innerHTML = `
    <label class="bubble-control-item">排序指标
      <select id="leaderboard-metric-field" class="field-map-select">
        ${metrics.map(m => `<option value="${m.key}" ${m.key === defaultMetric ? 'selected' : ''}>${m.label}</option>`).join('')}
      </select>
    </label>
    <label class="bubble-control-item">展示数量
      <select id="leaderboard-limit" class="field-map-select">
        <option value="5">Top 5</option>
        <option value="10" selected>Top 10</option>
        <option value="15">Top 15</option>
        <option value="20">Top 20</option>
      </select>
    </label>`;
  controls.dataset.ready = '1';
  controls.querySelectorAll('select').forEach(sel => {
    sel.addEventListener('change', () => {
      renderLeaderboard(state.analysisData?.visuals?.bubbles || []);
      renderDistributionChart();
    });
  });
}

function renderLeaderboard(rows) {
  const board = document.getElementById('competition-leaderboard');
  if (!board) return;
  board.innerHTML = '';
  if (!rows.length) {
    board.innerHTML = '<div class="empty-cell">暂无竞品数据</div>';
    return;
  }
  const metricField = document.getElementById('leaderboard-metric-field')?.value || 'sales';
  const limit = Number(document.getElementById('leaderboard-limit')?.value || 10);

  const ranked = rows
    .filter(r => Number(r[metricField]) > 0)
    .sort((a, b) => (Number(b[metricField]) || 0) - (Number(a[metricField]) || 0))
    .slice(0, limit);

  if (!ranked.length) {
    board.innerHTML = '<div class="empty-cell">当前指标下无可用数据</div>';
    return;
  }

  const maxValue = Math.max(...ranked.map(r => Number(r[metricField]) || 0), 1);
  const medals = ['🥇', '🥈', '🥉'];

  board.innerHTML = ranked.map((r, i) => {
    const value = Number(r[metricField]) || 0;
    const barPct = Math.max(6, (value / maxValue) * 100);
    const rankBadge = i < 3
      ? `<span class="lb-medal">${medals[i]}</span>`
      : `<span class="lb-rank">${i + 1}</span>`;
    const price = r.price ? `$${Number(r.price).toFixed(2)}` : '';
    const sales = r.sales ? `月销 ${Number(r.sales).toLocaleString()}` : '';
    const rating = r.rating ? `${r.rating}★` : '';

    return `
      <div class="lb-row ${i < 3 ? 'is-podium' : ''}">
        <div class="lb-badge">${rankBadge}</div>
        <div class="lb-info">
          <div class="lb-name" title="${escapeHtml(r.name)}">${escapeHtml(r.name)}</div>
          <div class="lb-meta">
            ${r.brand ? `<span>${escapeHtml(r.brand)}</span>` : ''}
            ${r.asin ? `<span>${escapeHtml(r.asin)}</span>` : ''}
          </div>
        </div>
        <div class="lb-bar-wrap">
          <div class="lb-bar" style="width:${barPct}%"></div>
        </div>
        <div class="lb-value">${formatAxisValue(value)}</div>
        <div class="lb-tags">
          ${price ? `<span>${price}</span>` : ''}
          ${sales ? `<span>${sales}</span>` : ''}
          ${rating ? `<span>${rating}</span>` : ''}
        </div>
      </div>`;
  }).join('');

  board.insertAdjacentHTML('beforeend', `
    <div class="lb-footer">
      按「${metricLabel(metricField)}」降序排列 · 共 ${ranked.length} 个头部竞品
    </div>`);
}

function renderProductVisuals(visuals) {
  state.visuals = visuals || {};
}

const BUBBLE_METRICS = [
  { key: 'rating', label: '评分' },
  { key: 'review_rate', label: '留评率' },
  { key: 'rating_count', label: '评分数' },
  { key: 'monthly_rating_count', label: '月新增评分数' },
  { key: 'sales', label: '月销量' },
  { key: 'revenue', label: '月销售额' },
  { key: 'price', label: '价格' },
  { key: 'fba_fee', label: 'FBA($)' },
  { key: 'margin', label: '毛利率' }
];

const CHART_LABEL_FIELDS = [
  { key: 'merchant_name', label: '商家名称' },
  { key: 'name', label: '商品标题' },
  { key: 'asin', label: 'ASIN' }
];

function metricLabel(key) {
  return chartNumericFields().find(m => m.key === key)?.label
    || chartLabelFields().find(m => m.key === key)?.label
    || BUBBLE_METRICS.find(m => m.key === key)?.label
    || CHART_LABEL_FIELDS.find(m => m.key === key)?.label
    || key;
}

function chartNumericFields() {
  const fields = state.analysisData?.visuals?.field_options?.numeric || [];
  return fields.length ? fields : BUBBLE_METRICS;
}

function chartLabelFields() {
  const base = state.analysisData?.visuals?.field_options?.label || [];
  const ext = state.analysisData?.visuals?.field_options?.extension || [];
  const merged = [...base, ...ext];
  return merged.length ? merged : CHART_LABEL_FIELDS;
}

function distributionGroupFields() {
  const excluded = new Set(['merchant_name', 'name', 'asin', 'delivery_method', 'seller_location', 'price_bucket_auto']);
  return chartLabelFields().filter(f => !excluded.has(f.key));
}

function formatAxisValue(value) {
  if (typeof value === 'number') {
    return Number.isInteger(value) ? value.toLocaleString() : value.toFixed(2);
  }
  const text = String(value ?? '-');
  return text.length > 18 ? text.slice(0, 18) + '…' : text;
}

function renderFieldRankControls() {
  const controls = document.getElementById('field-rank-controls');
  if (!controls || controls.dataset.ready === '1') return;
  const labels = chartLabelFields();
  const metrics = chartNumericFields();
  const defaultDim = labels.find(f => f.key === 'brand')?.key || labels.find(f => f.key.startsWith('tag_'))?.key || labels[0]?.key || 'merchant_name';
  const defaultMetric = metrics.find(f => f.key === 'sales')?.key || metrics.find(f => f.key === 'revenue')?.key || metrics[0]?.key || 'sales';
  controls.innerHTML = `
    <label class="bubble-control-item">分析字段
      <select id="rank-dim-field" class="field-map-select">
        ${labels.map(m => `<option value="${m.key}" ${m.key === defaultDim ? 'selected' : ''}>${m.label}</option>`).join('')}
      </select>
    </label>
    <label class="bubble-control-item">指标
      <select id="rank-metric-field" class="field-map-select">
        ${metrics.map(m => `<option value="${m.key}" ${m.key === defaultMetric ? 'selected' : ''}>${m.label}</option>`).join('')}
      </select>
    </label>
    <label class="bubble-control-item">数量
      <select id="rank-limit" class="field-map-select">
        <option value="6">Top 6</option>
        <option value="10" selected>Top 10</option>
        <option value="15">Top 15</option>
      </select>
    </label>`;
  controls.dataset.ready = '1';
  controls.querySelectorAll('select').forEach(sel => {
    sel.addEventListener('change', renderFieldRankChart);
  });
}

function renderQuadrantControls() {
  const controls = document.getElementById('quadrant-controls');
  if (!controls || controls.dataset.ready === '1') return;
  const metrics = chartNumericFields();
  const labels = chartLabelFields();
  const defaultX = metrics.find(m => m.key === 'price')?.key || metrics[0]?.key || 'price';
  const defaultY = metrics.find(m => m.key === 'sales')?.key || metrics[1]?.key || 'sales';
  const defaultSize = metrics.find(m => m.key === 'sales')?.key || metrics.find(m => m.key === 'revenue')?.key || metrics[2]?.key || defaultY;
  const defaultLegend = labels.find(f => f.key.startsWith('tag_'))?.key || labels[0]?.key || '';
  controls.innerHTML = `
    <label class="bubble-control-item">X轴
      <select id="quadrant-x-field" class="field-map-select">
        ${metrics.map(m => `<option value="${m.key}" ${m.key === defaultX ? 'selected' : ''}>${m.label}</option>`).join('')}
      </select>
    </label>
    <label class="bubble-control-item">Y轴
      <select id="quadrant-y-field" class="field-map-select">
        ${metrics.map(m => `<option value="${m.key}" ${m.key === defaultY ? 'selected' : ''}>${m.label}</option>`).join('')}
      </select>
    </label>
    <label class="bubble-control-item">大小
      <select id="quadrant-size-field" class="field-map-select">
        ${metrics.map(m => `<option value="${m.key}" ${m.key === defaultSize ? 'selected' : ''}>${m.label}</option>`).join('')}
      </select>
    </label>
    <label class="bubble-control-item">图例
      <select id="quadrant-legend-field" class="field-map-select">
        ${labels.map(m => `<option value="${m.key}" ${m.key === defaultLegend ? 'selected' : ''}>${m.label}</option>`).join('')}
      </select>
    </label>
    <label class="bubble-control-item">数量
      <select id="quadrant-limit" class="field-map-select">
        <option value="30">Top 30</option>
        <option value="50" selected>Top 50</option>
        <option value="100">Top 100</option>
      </select>
    </label>`;
  controls.dataset.ready = '1';
  controls.querySelectorAll('select').forEach(sel => {
    sel.addEventListener('change', () => renderQuadrantChart(state.visuals?.bubbles || []));
  });
}

function renderQuadrantChart(rows) {
  const chart = document.getElementById('quadrant-chart');
  const legend = document.getElementById('quadrant-legend');
  if (!chart) return;
  chart.innerHTML = '';
  if (legend) legend.innerHTML = '';
  if (!rows.length) {
    chart.innerHTML = '<div class="empty-cell">暂无数据</div>';
    return;
  }
  const xField = document.getElementById('quadrant-x-field')?.value || 'price';
  const yField = document.getElementById('quadrant-y-field')?.value || 'sales';
  const sizeField = document.getElementById('quadrant-size-field')?.value || 'revenue';
  const legendField = document.getElementById('quadrant-legend-field')?.value || '';
  const limit = Number(document.getElementById('quadrant-limit')?.value || 50);

  const source = rows
    .filter(r => Number(r[xField]) && Number(r[yField]))
    .sort((a, b) => (Number(b[sizeField]) || 0) - (Number(a[sizeField]) || 0))
    .slice(0, limit);

  if (!source.length) {
    chart.innerHTML = '<div class="empty-cell">当前 X/Y 字段没有可用数值</div>';
    return;
  }

  const xValues = source.map(r => Number(r[xField]) || 0);
  const yValues = source.map(r => Number(r[yField]) || 0);
  const sizeValues = source.map(r => Number(r[sizeField]) || 1);
  const minX = Math.min(...xValues);
  const maxX = Math.max(...xValues, 1);
  const minY = Math.min(...yValues);
  const maxY = Math.max(...yValues, 1);
  const maxSize = Math.max(...sizeValues, 1);

  const xSorted = [...xValues].sort((a, b) => a - b);
  const ySorted = [...yValues].sort((a, b) => a - b);
  const medianX = xSorted[Math.floor(xSorted.length / 2)];
  const medianY = ySorted[Math.floor(ySorted.length / 2)];

  const palette = ['#4A6CF7', '#12b76a', '#f79009', '#7a5cff', '#d92d20', '#0e9384', '#667085', '#b42318'];
  const legendNames = legendField
    ? [...new Set(source.map(r => r[legendField] || '未知'))].slice(0, palette.length)
    : [];
  const colorByLegend = Object.fromEntries(legendNames.map((name, i) => [name, palette[i % palette.length]]));

  // quadrant backgrounds
  const medianXPct = maxX > minX ? ((medianX - minX) / (maxX - minX)) * 100 : 50;
  const medianYPct = maxY > minY ? ((medianY - minY) / (maxY - minY)) * 100 : 50;

  chart.style.setProperty('--median-x', medianXPct + '%');
  chart.style.setProperty('--median-y', medianYPct + '%');

  // render dots
  source.forEach(r => {
    const xVal = Number(r[xField]) || minX;
    const yVal = Number(r[yField]) || minY;
    const sizeVal = Number(r[sizeField]) || 1;
    const legendName = legendField ? (r[legendField] || '未知') : '';
    const x = ((xVal - minX) / Math.max(maxX - minX, 0.1)) * 86 + 7;
    const y = 92 - ((yVal - minY) / Math.max(maxY - minY, 0.1)) * 82;
    const size = Math.max(8, Math.min(28, 6 + Math.sqrt(sizeVal / maxSize) * 24));
    const baseColor = legendName ? (colorByLegend[legendName] || palette[0]) : palette[0];
    const title = [
      r.name || '',
      legendName ? `【${legendName}】` : '',
      `${metricLabel(xField)}: ${formatAxisValue(xVal)}`,
      `${metricLabel(yField)}: ${formatAxisValue(yVal)}`,
      `${metricLabel(sizeField)}: ${formatAxisValue(sizeVal)}`
    ].filter(Boolean).join('\n');
    const dot = document.createElement('div');
    dot.className = 'quadrant-dot';
    dot.style.left = `${x}%`;
    dot.style.top = `${y}%`;
    dot.style.width = `${size}px`;
    dot.style.height = `${size}px`;
    dot.style.background = baseColor;
    dot.title = title;
    chart.appendChild(dot);
  });

  // quadrant labels
  const qTop = medianYPct > 50 ? '高' : '低';
  const qBottom = medianYPct > 50 ? '低' : '高';
  chart.insertAdjacentHTML('beforeend', `
    <div class="quadrant-zone q-zone-tl"><span>潜力产品</span></div>
    <div class="quadrant-zone q-zone-tr"><span>明星产品</span></div>
    <div class="quadrant-zone q-zone-bl"><span>长尾产品</span></div>
    <div class="quadrant-zone q-zone-br"><span>走量产品</span></div>
    <div class="quadrant-median-line q-median-x" style="left:${medianXPct}%"><span>中位 ${metricLabel(xField)} ${formatAxisValue(medianX)}</span></div>
    <div class="quadrant-median-line q-median-y" style="top:${medianYPct}%"><span>中位 ${metricLabel(yField)} ${formatAxisValue(medianY)}</span></div>
    <div class="chart-axis-label x-axis-label">${metricLabel(xField)} · ${formatAxisValue(minX)} - ${formatAxisValue(maxX)}</div>
    <div class="chart-axis-label y-axis-label">${metricLabel(yField)} · ${formatAxisValue(minY)} - ${formatAxisValue(maxY)}</div>
    <div class="chart-range-label x-min">${formatAxisValue(minX)}</div>
    <div class="chart-range-label x-max">${formatAxisValue(maxX)}</div>
    <div class="chart-range-label y-min">${formatAxisValue(minY)}</div>
    <div class="chart-range-label y-max">${formatAxisValue(maxY)}</div>
  `);

  if (legend && legendNames.length) {
    legend.innerHTML = legendNames.map(name => `
      <span class="bubble-legend-item">
        <i style="background:${colorByLegend[name]}"></i>${escapeHtml(name)}
      </span>`).join('');
  }
}

function renderFieldRankChart() {
  const box = document.getElementById('field-rank-chart');
  const summary = document.getElementById('field-rank-summary');
  if (!box) return;
  const rows = state.visuals?.bubbles || [];
  const dimField = document.getElementById('rank-dim-field')?.value || 'merchant_name';
  const metricField = document.getElementById('rank-metric-field')?.value || 'sales';
  const limit = Number(document.getElementById('rank-limit')?.value || 10);
  const groups = {};
  const mode = metricAggregationMode(metricField);
  rows.forEach(row => {
    groupFieldValues(row, dimField).forEach(name => {
      if (!groups[name]) groups[name] = { name, value: 0, rawValue: 0, count: 0 };
      groups[name].rawValue += Number(row[metricField]) || 0;
      groups[name].count += 1;
    });
  });
  const allGroups = Object.values(groups).map(g => ({
    ...g,
    value: mode === 'avg' ? g.rawValue / Math.max(g.count, 1) : g.rawValue
  }));
  const ranked = allGroups
    .sort((a, b) => b.value - a.value)
    .slice(0, limit);
  if (!ranked.length) {
    box.innerHTML = '<div class="empty-cell">当前字段暂无可聚合数据</div>';
    if (summary) summary.innerHTML = '';
    return;
  }
  const maxValue = Math.max(...ranked.map(r => r.value), 1);
  const totalValue = allGroups.reduce((sum, r) => sum + r.value, 0);
  box.innerHTML = ranked.map((r, index) => {
    const pct = Math.max(6, (r.value / maxValue) * 100);
    const share = mode === 'avg' ? '' : `${totalValue ? (r.value / totalValue * 100).toFixed(1) : '0.0'}%`;
    return `
      <div class="rank-row">
        <div class="rank-meta">
          <span class="rank-index">${index + 1}</span>
          <strong>${escapeHtml(r.name)}</strong>
          <em>${r.count} 个 SKU${share ? ` · ${share}` : ' · 均值指标'}</em>
        </div>
        <div class="rank-track">
          <span style="width:${pct}%"></span>
        </div>
        <div class="rank-value">${formatMetricValue(r.value, metricField)}</div>
      </div>`;
  }).join('');
  if (summary) {
    const top = ranked[0];
    summary.innerHTML = `当前按「${metricLabel(dimField)}」聚合「${metricLabel(metricField)}」，头部字段为「${escapeHtml(top.name)}」，${mode === 'avg' ? '均值' : '贡献'} ${formatMetricValue(top.value, metricField)}。`;
  }
}

function renderHeroProducts(rows) {
  const grid = document.getElementById('hero-product-grid');
  if (!grid) return;
  grid.innerHTML = '';
  if (!rows.length) {
    grid.innerHTML = '<div class="empty-cell">暂无主图或商品级指标数据</div>';
    return;
  }
  grid.innerHTML = rows.map((r, i) => {
    const tagHtml = Object.entries(r.tags || {})
      .filter(([, value]) => String(value || '').trim())
      .map(([label, value]) => `<div class="hero-detail-item"><span class="hero-detail-label">${escapeHtml(label)}</span><strong>${escapeHtml(value)}</strong></div>`)
      .join('');
    return `
    <div class="hero-product-card" data-index="${i}">
      <div class="hero-card-main">
        ${r.display_image_url || r.image_url ? `<img src="${escapeHtml(r.display_image_url || r.image_url)}" alt="${escapeHtml(r.name)}" loading="lazy">` : '<div class="hero-image-placeholder">主图</div>'}
        <div class="hero-product-body">
          <div class="hero-product-title">${escapeHtml(r.name)}</div>
          <div class="hero-product-meta">${escapeHtml(r.brand || '')} ${r.asin ? '· ' + escapeHtml(r.asin) : ''}</div>
          <div class="hero-product-metrics">
            <span>售价 $${Number(r.price || 0).toFixed(2)}</span>
            <span>月销 ${Number(r.sales || 0).toLocaleString()}</span>
            <span>月销售额 $${Number(r.revenue || 0).toLocaleString()}</span>
            <span>评分 ${r.rating || '-'}★</span>
          </div>
        </div>
        <button class="hero-expand-btn" aria-label="展开详情">▸</button>
      </div>
      <div class="hero-card-detail">
        <div class="hero-detail-grid">
          <div class="hero-detail-item"><span class="hero-detail-label">月销售额</span><strong>$${Number(r.revenue || 0).toLocaleString()}</strong></div>
          <div class="hero-detail-item"><span class="hero-detail-label">月销量</span><strong>${Number(r.sales || 0).toLocaleString()} 件</strong></div>
          <div class="hero-detail-item"><span class="hero-detail-label">售价</span><strong>$${Number(r.price || 0).toFixed(2)}</strong></div>
          <div class="hero-detail-item"><span class="hero-detail-label">评分</span><strong>${r.rating || '-'} ★</strong></div>
          <div class="hero-detail-item"><span class="hero-detail-label">评分数</span><strong>${Number(r.rating_count || 0).toLocaleString()}</strong></div>
          <div class="hero-detail-item"><span class="hero-detail-label">月新增评分</span><strong>${Number(r.monthly_rating_count || 0).toLocaleString()}</strong></div>
          <div class="hero-detail-item"><span class="hero-detail-label">留评率</span><strong>${r.review_rate || 0}%</strong></div>
          <div class="hero-detail-item"><span class="hero-detail-label">毛利率</span><strong>${r.margin || 0}%</strong></div>
          <div class="hero-detail-item"><span class="hero-detail-label">FBA 配送费</span><strong>$${Number(r.fba_fee || 0).toFixed(2)}</strong></div>
          <div class="hero-detail-item"><span class="hero-detail-label">商家</span><strong class="hero-detail-ellipsis">${escapeHtml(r.merchant_name || '-')}</strong></div>
          <div class="hero-detail-item"><span class="hero-detail-label">配送方式</span><strong>${escapeHtml(r.delivery_method || '-')}</strong></div>
          <div class="hero-detail-item"><span class="hero-detail-label">卖家所在地</span><strong>${escapeHtml(r.seller_location || '-')}</strong></div>
          ${tagHtml}
        </div>
      </div>
    </div>`;
  }).join('');

  grid.querySelectorAll('.hero-product-card').forEach(card => {
    card.addEventListener('click', function (e) {
      if (e.target.closest('a')) return;
      const wasOpen = this.classList.contains('is-open');
      grid.querySelectorAll('.hero-product-card.is-open').forEach(c => c.classList.remove('is-open'));
      if (!wasOpen) this.classList.add('is-open');
    });
  });
}

// ── 03 选品卡片 ──────────────────────────────
function renderOpportunityControls(dimensions) {
  const controls = document.getElementById('opportunity-controls');
  if (!controls) return;
  const currentCount = document.getElementById('opportunity-count')?.value || '3';
  const totalDirections = Math.max(
    3,
    state.analysisData?.opportunity_directions?.length || 0,
    state.analysisData?.recommendations?.length || 0
  );
  const countSizes = Array.from(new Set([3, 6, 9, totalDirections]))
    .filter(size => size <= totalDirections || size === 3)
    .sort((a, b) => a - b);
  const countOptions = countSizes
    .map(size => `<option value="${Math.min(size, totalDirections)}" ${currentCount === String(Math.min(size, totalDirections)) ? 'selected' : ''}>${Math.min(size, totalDirections)} 个方向</option>`)
    .join('');
  controls.innerHTML = `
    <div class="bubble-control-item opportunity-scope-display">
      <span>分析字段</span>
      <strong>全部字段综合</strong>
    </div>
    <label class="bubble-control-item">展示数量
      <select id="opportunity-count" class="field-map-select">${countOptions}</select>
    </label>`;
  controls.querySelectorAll('select').forEach(sel => {
    sel.addEventListener('change', () => renderOpportunityCards(state.analysisData?.recommendations || []));
  });
}

function buildOpportunityRows(recs) {
  const count = Number(document.getElementById('opportunity-count')?.value || 3);
  if (state.analysisData?.opportunity_directions?.length) {
    return state.analysisData.opportunity_directions.slice(0, count);
  }
  return (recs || [])
    .sort((a, b) => (b.score || 0) - (a.score || 0))
    .slice(0, count);
}

function renderOpportunityCards(recs) {
  const deck = document.getElementById('opportunity-deck');
  deck.innerHTML = '';
  const rows = buildOpportunityRows(recs || []);
  if (!rows.length) {
    deck.innerHTML = '<div class="empty-cell" style="grid-column:1/-1;">暂无推荐</div>';
    return;
  }
  if (rows.some(r => r.theme || r.price_bucket || r.functions)) {
    deck.innerHTML = renderOpportunityMatrix(rows);
    return;
  }
  const signals = {
    '极佳': { label: '信号最强', stars: '★★★★★', badgeClass: 'is-strong' },
    '优秀': { label: '信号较强', stars: '★★★★', badgeClass: 'is-medium' },
    '中等': { label: '稳健入场', stars: '★★★', badgeClass: 'is-steady' }
  };
  rows.forEach(r => {
    const s = signals[r.level] || signals['中等'];
    const rev = r.total_revenue ? '$' + Number(r.total_revenue).toLocaleString() : '-';
    const priceLow = Math.max(0, Math.floor((r.avg_price || 0) * 0.88));
    const priceHigh = Math.ceil((r.avg_price || 0) * 1.15);
    const competition = r.asin_count <= 5 ? '低竞争密度' : r.asin_count <= 15 ? '中等竞争密度' : '竞争较拥挤';
    const skuSignal = r.asin_count <= 5 ? '在售 SKU 少，验证成本低' : '需要进一步筛选差异化入口';
    deck.innerHTML += `
      <div class="opportunity-card-v2 ${s.badgeClass}">
        <div class="opportunity-signal">${s.stars} ${s.label}</div>
        <h3>${escapeHtml(r.name)}</h3>
        <p class="opportunity-persona">${escapeHtml(r.dimension)} / 价格带建议 / ${competition}</p>
        <div class="opportunity-price">$${priceLow} - $${priceHigh}</div>
        <div class="opportunity-feature-box">
          <ul>
            <li>需求规模：月销量 ${Number(r.total_sales || 0).toLocaleString()}，GMV ${rev}</li>
            <li>竞争判断：${skuSignal}，当前在售 ${r.asin_count || 0} 个</li>
            <li>切入建议：围绕「${escapeHtml(r.name)}」做功能组合、材质或人群定位差异化</li>
          </ul>
        </div>
        <div class="opportunity-metric-table">
          <div><span>月销售额</span><strong>${rev}</strong></div>
          <div><span>月销量</span><strong>${Number(r.total_sales || 0).toLocaleString()} 件</strong></div>
          <div><span>均价</span><strong>$${Number(r.avg_price || 0).toFixed(2)}</strong></div>
          <div><span>均上架天数</span><strong>${Number(r.avg_days || 0).toFixed(0)} 天</strong></div>
        </div>
        <div class="opportunity-note is-good">可行信号：${escapeHtml(r.reason || '需求存在且竞争密度可继续验证。')}</div>
      </div>`;
  });
}

function renderOpportunityMatrix(rows) {
  const labels = ['机会点一', '机会点二', '机会点三', '机会点四', '机会点五', '机会点六', '机会点七', '机会点八', '机会点九'];
  const cell = (value) => escapeHtml(Array.isArray(value) ? value.slice(0, 3).join('+') : (value || '-'));
  const functionCell = (value) => {
    const parts = Array.isArray(value)
      ? value
      : String(value || '').split(/[、,，+/；;]+/);
    const clean = parts.map(part => part.trim()).filter(Boolean).slice(0, 3);
    if (!clean.length) return '-';
    return clean.map(part => `<span>${escapeHtml(part)}</span>`).join('');
  };
  const imageRow = rows.map(r => {
    const p = r.representative_product || {};
    return `
      <td>
        <div class="opportunity-matrix-product">
          ${p.image_url ? `<img src="${escapeHtml(p.image_url)}" alt="${escapeHtml(p.name || r.theme || '')}" loading="lazy">` : '<div class="opportunity-matrix-placeholder">代表图</div>'}
          <span title="${escapeHtml(p.name || '')}">${escapeHtml(p.name || r.theme || '-')}</span>
        </div>
      </td>`;
  }).join('');
  const metricRow = rows.map(r => {
    const m = r.metrics || {};
    return `<td>
      ASIN ${Number(m.theme_asins || r.asin_count || 0).toLocaleString()} · 
      均销 ${Number(m.avg_sales || r.avg_sales || 0).toLocaleString()} ·
      均价 $${Number(m.avg_price || r.avg_price || 0).toFixed(2)} ·
      上架 ${Number(m.avg_days || r.avg_days || 0).toFixed(0)}天
    </td>`;
  }).join('');
  const reasonRow = rows.map(r => `<td>${escapeHtml(r.reason || '该方向具备继续验证价值。')}</td>`).join('');
  return `
    <div class="opportunity-matrix-wrap">
      <table class="opportunity-matrix">
        <thead>
          <tr><th>初步机会点判断</th>${rows.map((_, i) => `<th>${labels[i] || `机会点${i + 1}`}</th>`).join('')}</tr>
        </thead>
        <tbody>
          <tr><th>代表商品</th>${imageRow}</tr>
          <tr><th>主题</th>${rows.map(r => `<td>${cell(r.theme)}</td>`).join('')}</tr>
          <tr><th>材质</th>${rows.map(r => `<td>${cell(r.material)}</td>`).join('')}</tr>
          <tr><th>售价区间</th>${rows.map(r => `<td>${cell(r.price_bucket)}</td>`).join('')}</tr>
          <tr><th>功能定义</th>${rows.map(r => `<td class="is-long opportunity-function-cell">${functionCell(r.functions)}</td>`).join('')}</tr>
          <tr><th>人群定位</th>${rows.map(r => `<td>${cell(r.age)}</td>`).join('')}</tr>
          <tr><th>核心指标</th>${metricRow}</tr>
          <tr><th>推荐理由</th>${reasonRow}</tr>
        </tbody>
      </table>
    </div>`;
}

// ── 04 Tab 透视切换 ──────────────────────────
function switchAnalysisTab(dimName) {
  state.activeDim = dimName;
  document.querySelectorAll('#analysis-tabs .tab-item').forEach(t => {
    const active = t.getAttribute('data-dim') === dimName;
    t.classList.toggle('active', active);
  });
  const th = document.getElementById('th-dim-name');
  const body = document.getElementById('analysis-table-body');
  if (th && body) {
    th.textContent = dimName === '品牌占比' ? '品牌' : dimName + '类别';
    body.innerHTML = '';
    if (!state.analysisData?.dimensions?.[dimName]) {
      body.innerHTML = '<tr><td colspan="8" class="empty-cell">无数据</td></tr>';
    } else {
      const rows = state.analysisData.dimensions[dimName];
      if (!rows.length) {
        body.innerHTML = '<tr><td colspan="8" class="empty-cell">暂无</td></tr>';
      } else {
        rows.forEach((r, i) => {
          const badge = dimName !== '品牌占比' && r.asin_count <= 5 && r.avg_days < 730 && r.avg_price > 15
            ? '<span class="potential-badge">高潜力</span>'
            : '';
          body.innerHTML += `
            <tr class="${i % 2 ? 'is-alt' : ''}">
              <td>${escapeHtml(r.name)}${badge}</td>
              <td>${r.asin_count}</td>
              <td>${Number(r.total_sales || 0).toLocaleString()}</td>
              <td>${r.sales_ratio}%</td>
              <td>${Number(r.avg_sales || 0).toLocaleString()}</td>
              <td>$${Number(r.total_revenue || 0).toLocaleString()}</td>
              <td>$${Number(r.avg_price || 0).toFixed(2)}</td>
              <td>${Number(r.avg_days || 0).toFixed(0)} 天</td>
            </tr>`;
        });
      }
    }
  }
  const fieldByDim = {
    '主题': 'tag_theme',
    '功能': 'tag_function',
    '材质': 'tag_material',
    '年龄': 'tag_age',
    '售价区间': 'tag_price_bucket',
    '品牌占比': 'brand'
  };
  const targetField = fieldByDim[dimName];
  const rankSelect = document.getElementById('rank-dim-field');
  if (targetField && rankSelect && [...rankSelect.options].some(opt => opt.value === targetField)) {
    rankSelect.value = targetField;
    renderFieldRankChart();
  }
  saveAnalysisCache({ activeDim: dimName });
}

// ── Excel/PDF 导出 ───────────────────────────
async function exportExcel() {
  if (!state.analysisData) { showToast('无数据', 'error'); return; }
  const btn = document.getElementById('btn-export-excel');
  btn.disabled = true; btn.textContent = '⏳ 生成中...';
  try {
    const blob = await api('/api/export/excel', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(state.analysisData)
    });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `BI_Report_${Date.now()}.xlsx`;
    a.click(); URL.revokeObjectURL(a.href);
    showToast('Excel 导出成功', 'success');
  } catch (e) { showToast('导出失败: ' + e.message, 'error'); }
  finally { btn.disabled = false; btn.innerHTML = '📥 导出 Excel'; }
}

function exportPDF() {
  if (!state.analysisData) { showToast('无数据', 'error'); return; }
  window.print();
}

async function exportHTML() {
  if (!state.analysisData) { showToast('无数据', 'error'); return; }
  const btn = document.getElementById('btn-export-html');
  btn.disabled = true; btn.textContent = '⏳ 生成中...';
  try {
    const blob = await api('/api/export/html', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(state.analysisData)
    });
    const a = document.createElement('a');
    a.href = URL.createObjectURL(blob);
    a.download = `BI_Interactive_Report_${Date.now()}.html`;
    a.click(); URL.revokeObjectURL(a.href);
    showToast('HTML 报告导出成功', 'success');
  } catch (e) { showToast('HTML 导出失败: ' + e.message, 'error'); }
  finally { btn.disabled = false; btn.innerHTML = '🌐 下载 HTML 报告'; }
}

// ── 文件上传 ─────────────────────────────────
function handleFile(file) {
  state.uploadedFile = file;
  state.uploadedInfo = null;
  document.getElementById('upload-area').style.display = 'none';
  const fi = document.getElementById('file-info');
  fi.style.display = 'flex';
  document.getElementById('file-name').textContent = file.name;
  document.getElementById('file-size').textContent = (file.size / 1024).toFixed(1) + ' KB';
  document.getElementById('field-map-panel').style.display = 'none';
  document.getElementById('btn-analyze-uploaded').textContent = '📊 一键分析';
}
function removeFile() {
  state.uploadedFile = null;
  state.uploadedInfo = null;
  document.getElementById('file-info').style.display = 'none';
  document.getElementById('upload-area').style.display = '';
  document.getElementById('file-input').value = '';
  document.getElementById('field-map-panel').style.display = 'none';
  document.getElementById('btn-analyze-uploaded').textContent = '📊 一键分析';
}

function clearCurrentAnalysis() {
  clearAnalysisCache();
  state.analysisData = null;
  state.uploadedFile = null;
  state.uploadedInfo = null;
  state.customFields = [];
  state.visuals = null;
  state.activeDim = '';
  state.activeRuleModule = '';
  state.ruleWeights = { ...DEFAULT_RULE_WEIGHTS };
  state.ruleTrim = { ...DEFAULT_RULE_TRIM };
  state.appliedRuleWeights = { ...DEFAULT_RULE_WEIGHTS };
  state.appliedRuleTrim = { ...DEFAULT_RULE_TRIM };
  state.lastAnalysisRequest = null;

  const uploadArea = document.getElementById('upload-area');
  const fileInfo = document.getElementById('file-info');
  const fileInput = document.getElementById('file-input');
  const fieldPanel = document.getElementById('field-map-panel');
  if (uploadArea) uploadArea.style.display = '';
  if (fileInfo) fileInfo.style.display = 'none';
  if (fileInput) fileInput.value = '';
  if (fieldPanel) fieldPanel.style.display = 'none';
  document.getElementById('btn-analyze-uploaded').textContent = '📊 一键分析';

  resetMarketOverview();
  resetChartControls();

  const modules = document.getElementById('analysis-module-grid');
  if (modules) modules.innerHTML = '<div class="empty-cell">暂无规则分析模块</div>';
  const ruleWeightPanel = document.getElementById('rule-weight-panel');
  if (ruleWeightPanel) ruleWeightPanel.innerHTML = '';

  const opportunityControls = document.getElementById('opportunity-controls');
  if (opportunityControls) opportunityControls.innerHTML = '';
  const opportunityDeck = document.getElementById('opportunity-deck');
  if (opportunityDeck) opportunityDeck.innerHTML = '<div class="empty-cell" style="grid-column:1/-1;">暂无推荐</div>';

  const tableBody = document.getElementById('analysis-table-body');
  if (tableBody) tableBody.innerHTML = '<tr><td colspan="8" class="empty-cell">暂无数据透视，请先上传文件并开始分析</td></tr>';

  document.querySelectorAll('#analysis-tabs .tab-item').forEach((tab, index) => {
    tab.classList.toggle('active', index === 0);
  });
  const th = document.getElementById('th-dim-name');
  if (th) th.textContent = '功能类别';

  if (window.location.search) {
    window.history.replaceState(null, '', window.location.pathname);
  }
  showToast('已清空当前分析页面', 'success');
}
async function analyzeUploaded() {
  if (!state.uploadedFile) { showToast('请先选择文件', 'error'); return; }
  const btn = document.getElementById('btn-analyze-uploaded');
  btn.disabled = true;
  try {
    if (!state.uploadedInfo?.saved_filename) {
      btn.textContent = '⏳ 解析中...';
      const fd = new FormData(); fd.append('file', state.uploadedFile);
      const res = await api('/api/upload', { method: 'POST', body: fd });
      state.uploadedInfo = res;
      renderFieldMapping(res);
      showToast(res.warning || '字段已识别，请确认字段配置后开始分析', res.warning ? 'info' : 'success');
      return;
    }
    btn.textContent = '⏳ 分析中...';
    await runAnalysis(state.uploadedInfo.saved_filename, collectFieldMapping(), collectExtensionFields());
  } catch (e) { showToast('上传失败: ' + e.message, 'error'); }
  finally { btn.disabled = false; btn.textContent = state.uploadedInfo?.saved_filename ? '📊 开始分析' : '📊 一键分析'; }
}

// ── Toast ────────────────────────────────────
let tt = null;
function showToast(msg, type = 'info') {
  const t = document.getElementById('toast');
  t.textContent = msg;
  t.className = 'toast show ' + (type === 'error' ? 'error' : type === 'success' ? 'success' : '');
  if (tt) clearTimeout(tt);
  tt = setTimeout(() => t.classList.remove('show'), 3000);
}

// ── 事件绑定 ─────────────────────────────────
function bindEvents() {
  const ua = document.getElementById('upload-area'), fi = document.getElementById('file-input');
  ua.addEventListener('click', () => fi.click());
  fi.addEventListener('change', e => { if (e.target.files[0]) handleFile(e.target.files[0]); });
  ua.addEventListener('dragover', e => { e.preventDefault(); ua.style.borderColor = 'var(--primary)'; ua.style.background = 'var(--primary-light)'; });
  ua.addEventListener('dragleave', () => { ua.style.borderColor = 'var(--hairline)'; ua.style.background = 'var(--canvas)'; });
  ua.addEventListener('drop', e => { e.preventDefault(); ua.style.borderColor = 'var(--hairline)'; ua.style.background = 'var(--canvas)'; if (e.dataTransfer.files[0]) handleFile(e.dataTransfer.files[0]); });
  document.getElementById('file-remove').addEventListener('click', removeFile);
  document.getElementById('btn-analyze-uploaded').addEventListener('click', analyzeUploaded);
  document.getElementById('analysis-tabs').addEventListener('click', e => {
    const tab = e.target.closest('.tab-item');
    if (tab) { const dim = tab.getAttribute('data-dim'); if (dim) switchAnalysisTab(dim); }
  });
  document.getElementById('btn-export-excel').addEventListener('click', exportExcel);
  document.getElementById('btn-export-html').addEventListener('click', exportHTML);
  document.getElementById('btn-export-pdf')?.addEventListener('click', exportPDF);
  document.getElementById('btn-clear-analysis')?.addEventListener('click', clearCurrentAnalysis);
  document.getElementById('btn-add-custom-field')?.addEventListener('click', addCustomField);
  document.getElementById('analysis-module-grid')?.addEventListener('click', e => {
    const btn = e.target.closest('.module-image-btn');
    if (btn) openImagePreview(btn.dataset.img, btn.dataset.title, btn.dataset.meta);
  });
  document.getElementById('image-preview-close')?.addEventListener('click', closeImagePreview);
  document.getElementById('image-preview-backdrop')?.addEventListener('click', closeImagePreview);
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') closeImagePreview();
  });
}
