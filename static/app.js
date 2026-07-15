/**
 * AI 商品打标工具 — 前端逻辑
 */

// ── 全局状态 ────────────────────────────────────────────────────────────────

const state = {
  providers: {},         // 提供商配置
  config: {},            // 服务端配置
  uploadedFile: null,    // { saved_filename, original_filename, total_rows, columns, has_images, image_columns }
  cleanStats: null,
  labelCols: [],         // 输出标签列
  currentTaskId: null,
  currentTaskTotal: 0,
  outputFile: null,
  progressSource: null,
};

const ACTIVE_TASK_KEY = 'amazon_bi_active_label_task';
const LABEL_HISTORY_KEY = 'amazon_bi_label_history';

// ── 初始化 ──────────────────────────────────────────────────────────────────

document.addEventListener('DOMContentLoaded', async () => {
  await loadProviders();
  await loadConfig();
  bindEvents();
  renderTaskHistory();
  await reconcileTaskHistory();
  await restoreActiveTask();
});

// ── API 调用 ────────────────────────────────────────────────────────────────

async function api(url, options = {}) {
  const res = await fetch(url, options);
  const data = await res.json().catch(() => ({ error: `请求失败 HTTP ${res.status}` }));
  if (!res.ok) throw new Error(data.error || '请求失败');
  return data;
}

async function loadProviders() {
  state.providers = await api('/api/providers');
  const sel = document.getElementById('sel-provider');
  sel.innerHTML = '';
  for (const [key, info] of Object.entries(state.providers)) {
    const opt = document.createElement('option');
    opt.value = key;
    opt.textContent = info.name;
    sel.appendChild(opt);
  }
  updateModelList();
}

async function loadConfig() {
  state.config = await api('/api/config');

  // 提示词模板
  const selPrompt = document.getElementById('sel-prompt');
  selPrompt.innerHTML = '';
  const prompts = state.config.prompts || {};
  for (const name of Object.keys(prompts)) {
    const opt = document.createElement('option');
    opt.value = name;
    opt.textContent = name;
    selPrompt.appendChild(opt);
  }

  // 加载默认提示词
  if (state.config.default_prompt && prompts[state.config.default_prompt]) {
    selPrompt.value = state.config.default_prompt;
    document.getElementById('txt-prompt').value = prompts[state.config.default_prompt];
  } else if (Object.keys(prompts).length > 0) {
    const first = Object.keys(prompts)[0];
    selPrompt.value = first;
    document.getElementById('txt-prompt').value = prompts[first];
  }

  // 标签列
  state.labelCols = state.config.label_cols || [];
  renderLabelCols();

  // API Key 状态（动态渲染后再更新）
  renderSettingsBody();
}

// ── 模型列表 ────────────────────────────────────────────────────────────────

function updateModelList(options = {}) {
  const provider = document.getElementById('sel-provider').value;
  const info = state.providers[provider];
  const sel = document.getElementById('sel-model');
  const preferredModel = options.preferredModel || sel.value;
  sel.innerHTML = '';
  if (info && info.models) {
    for (const m of info.models) {
      const opt = document.createElement('option');
      opt.value = m;
      opt.textContent = m;
      sel.appendChild(opt);
    }
    if (preferredModel && info.models.includes(preferredModel)) {
      sel.value = preferredModel;
    } else {
      sel.value = info.default_model || info.models[0];
    }
  }
  if (!options.keepCustom) {
    document.getElementById('input-model-custom').value = '';
  }
  // 如有提示信息则显示在自定义输入框的 placeholder
  const customInput = document.getElementById('input-model-custom');
  if (info && info.hint) {
    customInput.placeholder = info.hint;
  } else {
    customInput.placeholder = '留空则使用左侧预设模型';
  }
}

function getSelectedModel() {
  const custom = document.getElementById('input-model-custom').value.trim();
  return custom || document.getElementById('sel-model').value;
}

async function refreshProviderModels() {
  const provider = document.getElementById('sel-provider').value;
  const btn = document.getElementById('btn-refresh-models');
  const previousText = btn.textContent;
  btn.disabled = true;
  btn.textContent = '刷新中';

  try {
    const result = await api(`/api/provider_models?provider=${encodeURIComponent(provider)}`);
    const currentModel = getSelectedModel();
    state.providers[provider] = {
      ...(state.providers[provider] || {}),
      models: result.models || [],
      default_model: result.default_model || state.providers[provider]?.default_model,
    };
    updateModelList({ keepCustom: true, preferredModel: currentModel });
    if (result.warning) {
      showToast(result.warning, 'info');
    } else {
      showToast(`已从厂家接口获取 ${result.models.length} 个模型`, 'success');
    }
  } catch (e) {
    showToast(e.message, 'error');
  } finally {
    btn.disabled = false;
    btn.textContent = previousText;
  }
}

// ── 标签列管理 ──────────────────────────────────────────────────────────────

function renderLabelCols() {
  const editor = document.getElementById('label-cols-editor');
  editor.innerHTML = '';
  for (const col of state.labelCols) {
    const tag = document.createElement('span');
    tag.className = 'label-tag';
    tag.innerHTML = `${col} <button class="remove-tag" data-col="${col}">✕</button>`;
    editor.appendChild(tag);
  }
  // 绑定删除
  editor.querySelectorAll('.remove-tag').forEach(btn => {
    btn.addEventListener('click', () => {
      const col = btn.dataset.col;
      state.labelCols = state.labelCols.filter(c => c !== col);
      renderLabelCols();
    });
  });
}

function addLabelCol() {
  const input = document.getElementById('input-new-label');
  const val = input.value.trim();
  if (val && !state.labelCols.includes(val)) {
    state.labelCols.push(val);
    renderLabelCols();
    input.value = '';
    showToast(`已新增标签列「${val}」。请检查提示词输出格式/输出限制是否包含该列，否则模型可能不会稳定返回。`, 'info');
  }
}

// ── 文件上传 ────────────────────────────────────────────────────────────────

async function uploadFile(file) {
  const formData = new FormData();
  formData.append('file', file);

  try {
    showToast('正在解析文件...', 'info');
    const result = await api('/api/upload', {
      method: 'POST',
      body: formData,
    });

    state.uploadedFile = result;

    // 显示文件信息
    document.getElementById('upload-area').style.display = 'none';
    const fileInfo = document.getElementById('file-info');
    fileInfo.style.display = 'flex';
    document.getElementById('file-name').textContent = result.original_filename;
    document.getElementById('file-meta').textContent =
      `${result.total_rows} 行 · ${result.columns.length} 列` +
      (result.has_images ? ' · 含图片' : '');

    // 渲染列选择
    renderColumnSelection(result);

    // 显示数据处理、列选择区和执行区
    document.getElementById('section-processing').style.display = '';
    document.getElementById('section-columns').style.display = '';
    document.getElementById('section-run').style.display = '';
    await refreshCleanPreview();

    showToast(result.warning || '文件解析成功', result.warning ? 'info' : 'success');
  } catch (e) {
    showToast(e.message, 'error');
  }
}

function renderColumnSelection(fileInfo) {
  const grid = document.getElementById('column-grid');
  grid.innerHTML = '';

  const roles = ['自定义', '商品类目', '商品标题', '产品卖点', '价格', '图片'];
  const autoRoleMap = {
    '商品类目': '商品类目', '小类目': '商品类目', '类目': '商品类目', 'category': '商品类目',
    '商品标题': '商品标题', '标题': '商品标题', 'title': '商品标题',
    '产品卖点': '产品卖点', '卖点': '产品卖点', 'bullet': '产品卖点',
    '价格($)': '价格',
  };
  const fuzzyRoleRules = [
    { role: '商品类目', keywords: ['小类目'] },
    { role: '商品标题', keywords: ['商品标题'] },
    { role: '产品卖点', keywords: ['产品卖点'] },
  ];

  const rows = fileInfo.columns.map((col, index) => {
    const isImg = (fileInfo.image_columns || []).includes(col);

    // 自动匹配角色
    let autoRole = '自定义';
    const colLower = col.toLowerCase();
    for (const [keyword, role] of Object.entries(autoRoleMap)) {
      if (colLower === keyword.toLowerCase()) {
        autoRole = role;
        break;
      }
    }
    if (autoRole === '自定义') {
      const normalizedCol = colLower.replace(/\s+/g, '');
      for (const rule of fuzzyRoleRules) {
        if (rule.keywords.some(keyword => normalizedCol.includes(keyword.toLowerCase().replace(/\s+/g, '')))) {
          autoRole = rule.role;
          break;
        }
      }
    }
    if (isImg) autoRole = '图片';

    // 默认勾选已匹配角色的列
    const checked = autoRole !== '自定义';
    return { col, index, isImg, autoRole, checked };
  }).sort((a, b) => {
    if (a.checked !== b.checked) return a.checked ? -1 : 1;
    return a.index - b.index;
  });

  const selectedCount = rows.filter(row => row.checked).length;
  const summary = document.getElementById('column-summary');
  if (summary) {
    summary.textContent = `已自动选择 ${selectedCount} / ${fileInfo.columns.length} 列，未勾选字段不会发送给模型`;
  }

  const header = document.createElement('div');
  header.className = 'column-row column-row-head';
  header.innerHTML = `
    <span>启用</span>
    <span>字段名</span>
    <span>字段角色</span>
  `;
  grid.appendChild(header);

  for (const item of rows) {
    const row = document.createElement('div');
    row.className = 'column-row' + (item.isImg ? ' has-image' : '') + (item.checked ? ' is-selected' : '');
    const checked = item.checked ? 'checked' : '';

    row.innerHTML = `
      <input type="checkbox" class="col-check" data-col="${escapeHtml(item.col)}" ${checked}>
      <span class="col-name" title="${escapeHtml(item.col)}">${escapeHtml(item.col)}</span>
      <div class="col-role">
        <select class="col-role-select" data-col="${escapeHtml(item.col)}">
          ${roles.map(r => `<option value="${r}" ${r === item.autoRole ? 'selected' : ''}>${r}</option>`).join('')}
        </select>
      </div>
    `;
    grid.appendChild(row);
  }

  grid.querySelectorAll('.col-check').forEach(chk => {
    chk.addEventListener('change', () => {
      chk.closest('.column-row')?.classList.toggle('is-selected', chk.checked);
      const checkedNow = grid.querySelectorAll('.col-check:checked').length;
      if (summary) {
        summary.textContent = `已选择 ${checkedNow} / ${fileInfo.columns.length} 列，未勾选字段不会发送给模型`;
      }
    });
  });
}

function removeFile() {
  state.uploadedFile = null;
  state.cleanStats = null;
  document.getElementById('upload-area').style.display = '';
  document.getElementById('file-info').style.display = 'none';
  document.getElementById('section-processing').style.display = 'none';
  document.getElementById('section-columns').style.display = 'none';
  document.getElementById('section-run').style.display = 'none';
  document.getElementById('file-input').value = '';
  renderCleanStats(null);
  clearActiveTask();

  // 重置进度和结果
  resetProgress();
}

// ── 数据处理 ────────────────────────────────────────────────────────────────

function collectProcessingOptions() {
  const threshold = parseInt(document.getElementById('input-bsr-threshold').value, 10);
  return {
    dedupe_asin: document.getElementById('chk-clean-dedupe-asin').checked,
    filter_bsr: document.getElementById('chk-clean-bsr').checked,
    bsr_threshold: Number.isFinite(threshold) ? threshold : 100000,
  };
}

function renderCleanStats(stats) {
  const empty = !stats;
  document.getElementById('clean-original').textContent = empty ? '-' : stats.original_rows;
  document.getElementById('clean-duplicates').textContent = empty ? '-' : `-${stats.duplicate_removed || 0}`;
  document.getElementById('clean-bsr').textContent = empty ? '-' : `-${stats.bsr_removed || 0}`;
  document.getElementById('clean-final').textContent = empty ? '-' : stats.final_rows;

  const note = document.getElementById('clean-note');
  if (empty) {
    note.textContent = '';
    return;
  }
  const pieces = [];
  if (stats.asin_col) pieces.push(`ASIN 列：${stats.asin_col}`);
  if (stats.bsr_col) pieces.push(`大类 BSR 列：${stats.bsr_col}，阈值 ${stats.bsr_threshold}`);
  if (stats.warnings?.length) pieces.push(stats.warnings.join('；'));
  pieces.push(`共清洗 ${stats.removed_total || 0} 条，${stats.final_rows || 0} 条符合要求`);
  note.textContent = pieces.join('；');
}

async function refreshCleanPreview() {
  if (!state.uploadedFile?.saved_filename) return;
  try {
    renderCleanStats(null);
    const stats = await api('/api/clean_preview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        saved_filename: state.uploadedFile.saved_filename,
        processing_options: collectProcessingOptions(),
      }),
    });
    state.cleanStats = stats;
    renderCleanStats(stats);
  } catch (e) {
    state.cleanStats = null;
    renderCleanStats(null);
    document.getElementById('clean-note').textContent = e.message;
  }
}

// ── 打标执行 ────────────────────────────────────────────────────────────────

async function startLabeling() {
  if (!state.uploadedFile) {
    showToast('请先上传文件', 'error');
    return;
  }

  const systemPrompt = document.getElementById('txt-prompt').value.trim();
  if (!systemPrompt) {
    showToast('请输入提示词', 'error');
    return;
  }

  if (state.labelCols.length === 0) {
    showToast('请至少添加一个输出标签列', 'error');
    return;
  }

  // 收集列映射
  const columnMapping = {};
  const imageColumns = [];
  const grid = document.getElementById('column-grid');
  const rows = grid.querySelectorAll('.column-row');

  for (const row of rows) {
    const chk = row.querySelector('.col-check');
    if (!chk) continue;
    if (!chk.checked) continue;

    const colName = chk.dataset.col;
    const roleSel = row.querySelector('.col-role-select');
    if (!roleSel) continue;
    const role = roleSel.value;

    if (role === '图片') {
      imageColumns.push(colName);
    } else if (role === '自定义') {
      columnMapping[colName] = colName;
    } else {
      columnMapping[role] = colName;
    }
  }

  if (Object.keys(columnMapping).length === 0 && imageColumns.length === 0) {
    showToast('请至少选择一列参与分析', 'error');
    return;
  }

  const enableVision = document.getElementById('chk-vision').checked;
  if (Object.keys(columnMapping).length === 0 && imageColumns.length > 0 && !enableVision) {
    showToast('只选择图片列时必须开启图片识别，或额外选择商品标题/卖点等文本列', 'error');
    return;
  }
  const workers = parseInt(document.getElementById('input-workers').value) || 3;

  // 禁用按钮
  const btnStart = document.getElementById('btn-start');
  btnStart.disabled = true;
  btnStart.textContent = '🔎 校验模型...';

  // 显示进度
  resetProgress();
  const progressSection = document.getElementById('progress-section');
  progressSection.classList.add('active');
  document.getElementById('section-columns').style.display = 'none';
  document.getElementById('section-processing').style.display = 'none';

  try {
    const result = await api('/api/label', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        provider: document.getElementById('sel-provider').value,
        model: getSelectedModel(),
        prompt_name: document.getElementById('sel-prompt').value,
        custom_prompt: systemPrompt,
        saved_filename: state.uploadedFile.saved_filename,
        column_mapping: columnMapping,
        enable_vision: enableVision,
        image_columns: imageColumns,
        workers: workers,
        label_cols: state.labelCols,
        processing_options: collectProcessingOptions(),
      }),
    });

    state.currentTaskId = result.task_id;
    state.outputFile = result.output_file;
    state.cleanStats = result.clean_stats || state.cleanStats;
    state.currentTaskTotal = result.input_rows || result.clean_stats?.final_rows || state.uploadedFile?.total_rows || 0;
    btnStart.textContent = '⏳ 执行中...';
    const activeTask = {
      task_id: result.task_id,
      output_file: result.output_file,
      uploaded_file: state.uploadedFile,
      original_filename: state.uploadedFile?.original_filename || '',
      total: state.currentTaskTotal,
      done: 0,
      status: 'running',
      clean_stats: state.cleanStats,
    };
    saveActiveTask(activeTask);
    upsertTaskHistory(activeTask);

    // 开启 SSE 监听进度
    listenProgress(result.task_id);

  } catch (e) {
    showToast(e.message, 'error');
    btnStart.disabled = false;
    btnStart.textContent = '🚀 开始打标';
    progressSection.classList.remove('active');
    document.getElementById('section-columns').style.display = '';
    document.getElementById('section-processing').style.display = '';
  }
}

function listenProgress(taskId) {
  if (state.progressSource) {
    state.progressSource.close();
  }
  const evtSource = new EventSource(`/api/progress/${taskId}`);
  state.progressSource = evtSource;

  evtSource.onmessage = (event) => {
    const data = JSON.parse(event.data);

    if (data.heartbeat) return;

    if (data.done !== undefined && data.total !== undefined) {
      updateProgress(data.done, data.total, data.eta_seconds);
    }

    if (data.status === 'done') {
      evtSource.close();
      state.progressSource = null;
      state.outputFile = data.output_file || state.outputFile;
      saveActiveTask({
        task_id: taskId,
        output_file: state.outputFile,
        uploaded_file: state.uploadedFile,
        status: 'done',
      });
      onTaskDone();
    }

    if (data.status === 'error') {
      evtSource.close();
      state.progressSource = null;
      state.outputFile = data.output_file || state.outputFile;
      onTaskError(data.error || '未知错误');
    }
  };

  evtSource.onerror = () => {
    evtSource.close();
    state.progressSource = null;
    setTimeout(async () => {
      const stillRunning = await refreshTaskStatus(taskId, { silent: true });
      if (stillRunning) {
        listenProgress(taskId);
      }
    }, 1500);
  };
}

function updateProgress(done, total, etaSeconds = null) {
  const pct = total > 0 ? Math.round((done / total) * 100) : 0;
  state.currentTaskTotal = total || state.currentTaskTotal;
  document.getElementById('progress-fill').style.width = `${pct}%`;
  document.getElementById('progress-label').textContent = `${done} / ${total}`;
  document.getElementById('progress-pct').textContent = `${pct}%`;
  document.getElementById('progress-eta').textContent = `预计剩余：${formatEta(etaSeconds)}`;
  if (state.currentTaskId) {
    upsertTaskHistory({
      task_id: state.currentTaskId,
      output_file: state.outputFile,
      uploaded_file: state.uploadedFile,
      original_filename: state.uploadedFile?.original_filename || '',
      done,
      total,
      status: pct >= 100 ? 'done' : 'running',
    });
  }
}

function onTaskDone() {
  const resultSection = document.getElementById('result-section');
  resultSection.classList.add('active');
  document.getElementById('result-success').style.display = 'flex';
  document.getElementById('result-error').style.display = 'none';
  const total = state.currentTaskTotal || state.uploadedFile?.total_rows || 0;
  document.getElementById('result-detail').textContent =
    total ? `已处理 ${total} 条数据` : '任务已完成';
  document.getElementById('progress-eta').textContent = '预计剩余：已完成';

  resetButton();
  if (state.currentTaskId) {
    upsertTaskHistory({
      task_id: state.currentTaskId,
      output_file: state.outputFile,
      uploaded_file: state.uploadedFile,
      original_filename: state.uploadedFile?.original_filename || '',
      done: state.currentTaskTotal,
      total: state.currentTaskTotal,
      status: 'done',
    });
  }
  showToast('打标完成！您可以前往商业分析大盘进行深度多维透视。', 'success');
}

function onTaskError(error) {
  const resultSection = document.getElementById('result-section');
  resultSection.classList.add('active');
  document.getElementById('result-success').style.display = 'none';
  const errEl = document.getElementById('result-error');
  errEl.style.display = 'block';
  document.getElementById('result-error-msg').textContent = `打标失败: ${error}`;
  document.getElementById('progress-eta').textContent = '预计剩余：已停止';

  resetButton();
  if (state.currentTaskId) {
    upsertTaskHistory({
      task_id: state.currentTaskId,
      output_file: state.outputFile,
      uploaded_file: state.uploadedFile,
      original_filename: state.uploadedFile?.original_filename || '',
      done: Number(document.getElementById('progress-label').textContent.split('/')[0].trim()) || 0,
      total: state.currentTaskTotal,
      status: 'error',
      error,
    });
  }
  showToast('打标发生错误，您仍可在此下载或透视已成功处理的部分商品。', 'error');
}

function resetProgress() {
  document.getElementById('progress-fill').style.width = '0%';
  document.getElementById('progress-label').textContent = '准备中...';
  document.getElementById('progress-pct').textContent = '0%';
  document.getElementById('progress-eta').textContent = '预计剩余：计算中';
  document.getElementById('progress-section').classList.remove('active');
  document.getElementById('result-section').classList.remove('active');
  document.getElementById('result-success').style.display = 'none';
  document.getElementById('result-error').style.display = 'none';
}

function resetButton() {
  const btn = document.getElementById('btn-start');
  btn.disabled = false;
  btn.textContent = '🚀 开始打标';
}

function downloadResult() {
  if (state.outputFile) {
    window.open(`/api/download/${state.outputFile}`, '_blank');
  }
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, m => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[m]));
}

function getTaskHistory() {
  try {
    const rows = JSON.parse(localStorage.getItem(LABEL_HISTORY_KEY) || '[]');
    return Array.isArray(rows) ? rows : [];
  } catch {
    return [];
  }
}

function saveTaskHistory(rows) {
  localStorage.setItem(LABEL_HISTORY_KEY, JSON.stringify(rows.slice(0, 50)));
}

function upsertTaskHistory(task) {
  const rows = getTaskHistory();
  const now = Date.now();
  const existingIndex = rows.findIndex(row => row.task_id === task.task_id);
  const existing = existingIndex >= 0 ? rows[existingIndex] : {};
  const next = {
    ...existing,
    ...task,
    updated_at: now,
    created_at: existing.created_at || task.created_at || now,
  };
  if (existingIndex >= 0) {
    rows.splice(existingIndex, 1);
  }
  rows.unshift(next);
  saveTaskHistory(rows);
  renderTaskHistory();
}

async function reconcileTaskHistory() {
  const rows = getTaskHistory();
  const runningRows = rows.filter(row => row.status === 'running' && row.task_id);
  if (!runningRows.length) return;

  const snapshots = await Promise.all(runningRows.map(async row => {
    try {
      return [row.task_id, await api(`/api/task/${row.task_id}`)];
    } catch {
      return [row.task_id, null];
    }
  }));
  const snapshotsByTaskId = new Map(snapshots);
  let changed = false;

  const reconciledRows = rows.map(row => {
    const snapshot = snapshotsByTaskId.get(row.task_id);
    if (!snapshot) return row;

    const next = {
      ...row,
      status: snapshot.status || row.status,
      done: Number.isFinite(Number(snapshot.done)) ? Number(snapshot.done) : row.done,
      total: Number.isFinite(Number(snapshot.total)) ? Number(snapshot.total) : row.total,
      output_file: snapshot.output_file || row.output_file,
      error: snapshot.error || row.error,
    };
    const hasChanged = next.status !== row.status
      || next.done !== row.done
      || next.total !== row.total
      || next.output_file !== row.output_file
      || next.error !== row.error;
    if (!hasChanged) return row;

    changed = true;
    return next;
  });

  if (changed) {
    saveTaskHistory(reconciledRows);
    renderTaskHistory();
  }
}

function formatHistoryTime(ts) {
  if (!ts) return '-';
  const date = new Date(ts);
  return `${date.getMonth() + 1}/${date.getDate()} ${String(date.getHours()).padStart(2, '0')}:${String(date.getMinutes()).padStart(2, '0')}`;
}

function historyStatusText(row) {
  if (row.status === 'done') return '已完成';
  if (row.status === 'error') return '失败';
  if (row.status === 'running') return '执行中';
  return '准备中';
}

function renderTaskHistory() {
  const list = document.getElementById('history-list');
  if (!list) return;
  const rows = getTaskHistory();
  if (!rows.length) {
    list.innerHTML = '<div class="empty-cell">暂无历史记录</div>';
    return;
  }

  list.innerHTML = rows.map(row => {
    const total = Number(row.total || row.uploaded_file?.total_rows || 0);
    const done = Number(row.done || 0);
    const pct = total > 0 ? Math.min(100, Math.round((done / total) * 100)) : (row.status === 'done' ? 100 : 0);
    const fileName = escapeHtml(row.uploaded_file?.original_filename || row.original_filename || '未命名文件');
    const canDownload = row.output_file && (row.status === 'done' || row.status === 'error');
    const canAnalyze = canDownload;
    return `
      <div class="history-item ${row.status === 'running' ? 'is-running' : ''}">
        <div class="history-main">
          <div class="history-title">${fileName}</div>
          <div class="history-meta">
            <span>${historyStatusText(row)}</span>
            <span>${done || 0}/${total || 0}</span>
            <span>${formatHistoryTime(row.created_at)}</span>
          </div>
          <div class="history-progress">
            <div style="width:${pct}%;"></div>
          </div>
        </div>
        <div class="history-actions">
          ${canDownload ? `<button class="btn btn-secondary btn-sm history-download" data-file="${row.output_file}">下载</button>` : ''}
          ${canAnalyze ? `<button class="btn btn-secondary btn-sm history-analysis" data-file="${row.output_file}">分析</button>` : ''}
        </div>
      </div>`;
  }).join('');

  list.querySelectorAll('.history-download').forEach(btn => {
    btn.addEventListener('click', () => {
      window.open(`/api/download/${btn.dataset.file}`, '_blank');
    });
  });
  list.querySelectorAll('.history-analysis').forEach(btn => {
    btn.addEventListener('click', () => {
      window.location.href = `/analysis?file=${encodeURIComponent(btn.dataset.file)}`;
    });
  });
}

function saveActiveTask(task) {
  localStorage.setItem(ACTIVE_TASK_KEY, JSON.stringify({
    ...task,
    saved_at: Date.now(),
  }));
}

function clearActiveTask() {
  localStorage.removeItem(ACTIVE_TASK_KEY);
}

function refreshLabelingPage() {
  if (state.progressSource) {
    state.progressSource.close();
    state.progressSource = null;
  }
  state.uploadedFile = null;
  state.cleanStats = null;
  state.currentTaskId = null;
  state.currentTaskTotal = 0;
  state.outputFile = null;
  clearActiveTask();
  sessionStorage.removeItem(ACTIVE_TASK_KEY);
  window.location.href = '/';
}

function getActiveTask() {
  try {
    return JSON.parse(localStorage.getItem(ACTIVE_TASK_KEY) || 'null');
  } catch {
    return null;
  }
}

async function restoreActiveTask() {
  const task = getActiveTask();
  if (!task?.task_id) return;

  state.currentTaskId = task.task_id;
  state.outputFile = task.output_file || null;
  if (task.uploaded_file) {
    state.uploadedFile = task.uploaded_file;
    state.currentTaskTotal = task.uploaded_file.total_rows || 0;
  }
  if (task.clean_stats) {
    state.cleanStats = task.clean_stats;
    state.currentTaskTotal = task.clean_stats.final_rows || state.currentTaskTotal;
  }

  const found = await refreshTaskStatus(task.task_id, { silent: true });
  if (found) {
    document.getElementById('section-run').style.display = '';
  }
}

async function refreshTaskStatus(taskId, { silent = false } = {}) {
  try {
    const data = await api(`/api/task/${taskId}`);
    state.currentTaskId = taskId;
    state.outputFile = data.output_file || state.outputFile;
    state.cleanStats = data.clean_stats || state.cleanStats;
    state.currentTaskTotal = data.total || state.currentTaskTotal;

    document.getElementById('section-run').style.display = '';
    document.getElementById('progress-section').classList.add('active');
    updateProgress(data.done || 0, data.total || 0, data.eta_seconds);

    if (data.status === 'running') {
      const btnStart = document.getElementById('btn-start');
      btnStart.disabled = true;
      btnStart.textContent = '⏳ 后台执行中...';
      document.getElementById('section-columns').style.display = 'none';
      saveActiveTask({
        task_id: taskId,
        output_file: state.outputFile,
        uploaded_file: state.uploadedFile,
        clean_stats: state.cleanStats,
        status: 'running',
      });
      if (!state.progressSource) {
        listenProgress(taskId);
      }
      return true;
    }

    if (data.status === 'done') {
      saveActiveTask({
        task_id: taskId,
        output_file: state.outputFile,
        uploaded_file: state.uploadedFile,
        clean_stats: state.cleanStats,
        status: 'done',
      });
      onTaskDone();
      return false;
    }

    if (data.status === 'error') {
      onTaskError(data.error || '未知错误');
      return false;
    }
  } catch (e) {
    clearActiveTask();
    if (!silent) showToast(e.message, 'error');
  }
  return false;
}

function formatEta(seconds) {
  if (seconds === null || seconds === undefined) return '计算中';
  if (seconds <= 0) return '已完成';
  const minutes = Math.ceil(seconds / 60);
  if (minutes <= 1) return '不到 1 分钟';
  return `约 ${minutes} 分钟`;
}

function debounce(fn, wait = 300) {
  let timer = null;
  return (...args) => {
    clearTimeout(timer);
    timer = setTimeout(() => fn(...args), wait);
  };
}

// ── 设置弹窗 ────────────────────────────────────────────────────────────────

function renderSettingsBody() {
  const body = document.getElementById('settings-body');
  body.innerHTML = '';
  const masked = state.config.api_keys_masked || {};
  for (const [key, info] of Object.entries(state.providers)) {
    const group = document.createElement('div');
    group.className = 'form-group';
    const status = masked[key] || '';
    group.innerHTML = `
      <label class="form-label">${info.name} API Key</label>
      <input class="form-input" id="key-${key}" type="password" placeholder="输入 ${info.name} API Key">
      <div class="toggle-hint" id="key-${key}-status">${status ? '当前: ' + status : '未配置'}</div>
    `;
    body.appendChild(group);
  }
}

function openSettings() {
  renderSettingsBody();
  document.getElementById('modal-settings').classList.add('active');
}

function closeSettings() {
  document.getElementById('modal-settings').classList.remove('active');
}

async function saveSettings() {
  const keys = {};
  for (const key of Object.keys(state.providers)) {
    const input = document.getElementById(`key-${key}`);
    if (input) {
      const val = input.value.trim();
      if (val) keys[key] = val;
    }
  }

  if (Object.keys(keys).length === 0) {
    showToast('未输入任何 API Key', 'error');
    return;
  }

  try {
    await api('/api/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ api_keys: keys }),
    });
    showToast('API Key 已保存', 'success');
    closeSettings();
    await loadConfig();
  } catch (e) {
    showToast(e.message, 'error');
  }
}

// ── 提示词模板管理 ──────────────────────────────────────────────────────────

function onPromptSelect() {
  const name = document.getElementById('sel-prompt').value;
  const prompts = state.config.prompts || {};
  if (prompts[name]) {
    document.getElementById('txt-prompt').value = prompts[name];
  }
}

function openPromptNameModal() {
  document.getElementById('modal-prompt-name').classList.add('active');
  document.getElementById('input-prompt-name').value = '';
  document.getElementById('input-prompt-name').focus();
}

function closePromptNameModal() {
  document.getElementById('modal-prompt-name').classList.remove('active');
}

async function createPromptTemplate() {
  const name = document.getElementById('input-prompt-name').value.trim();
  if (!name) {
    showToast('请输入模板名称', 'error');
    return;
  }

  const prompts = { ...(state.config.prompts || {}) };
  prompts[name] = document.getElementById('txt-prompt').value || '';

  try {
    await api('/api/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompts, default_prompt: name }),
    });
    showToast('模板已创建', 'success');
    closePromptNameModal();
    await loadConfig();
    document.getElementById('sel-prompt').value = name;
  } catch (e) {
    showToast(e.message, 'error');
  }
}

async function saveCurrentPrompt() {
  const name = document.getElementById('sel-prompt').value;
  if (!name) {
    showToast('请先选择或新建模板', 'error');
    return;
  }

  const prompts = { ...(state.config.prompts || {}) };
  prompts[name] = document.getElementById('txt-prompt').value;

  try {
    await api('/api/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        prompts,
        label_cols: state.labelCols,
      }),
    });
    showToast('模板已保存', 'success');
    state.config.prompts = prompts;
  } catch (e) {
    showToast(e.message, 'error');
  }
}

async function deleteCurrentPrompt() {
  const name = document.getElementById('sel-prompt').value;
  if (!name) return;
  if (!confirm(`确定删除模板「${name}」？`)) return;

  const prompts = { ...(state.config.prompts || {}) };
  delete prompts[name];

  try {
    await api('/api/config', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ prompts }),
    });
    showToast('模板已删除', 'success');
    await loadConfig();
  } catch (e) {
    showToast(e.message, 'error');
  }
}

async function generatePrompt() {
  const descInput = document.getElementById('input-prompt-desc');
  const desc = descInput.value.trim();
  if (!desc) {
    showToast('请输入打标任务要求（例如：亚马逊美妆商品打标）', 'error');
    descInput.focus();
    return;
  }

  const provider = document.getElementById('sel-provider').value;
  const model = getSelectedModel();
  
  // 获取当前标签列列表
  const labelCols = state.labelCols || [];

  const btn = document.getElementById('btn-prompt-generate');
  btn.disabled = true;
  const originalText = btn.innerHTML;
  btn.innerHTML = '<span>⏳ 正在生成...</span>';

  try {
    showToast('正在通过所选 AI 模型自动生成提示词...', 'info');
    const result = await api('/api/generate_prompt', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        provider,
        model,
        description: desc,
        label_cols: labelCols,
      }),
    });

    if (result.prompt) {
      document.getElementById('txt-prompt').value = result.prompt;
      showToast('提示词自动生成成功！已回填至下方编辑器，请及时新增/保存为模板。', 'success');
    } else {
      showToast('生成结果为空，请重试', 'error');
    }
  } catch (e) {
    showToast(e.message, 'error');
  } finally {
    btn.disabled = false;
    btn.innerHTML = originalText;
  }
}



// ── Toast 通知 ──────────────────────────────────────────────────────────────

let toastTimer = null;

function showToast(msg, type = 'info') {
  const toast = document.getElementById('toast');
  toast.textContent = msg;
  toast.className = 'toast show ' + (type === 'error' ? 'error' : type === 'success' ? 'success' : '');

  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    toast.classList.remove('show');
  }, 3000);
}

// ── 事件绑定 ────────────────────────────────────────────────────────────────

function bindEvents() {
  // 模型切换
  document.getElementById('sel-provider').addEventListener('change', updateModelList);
  document.getElementById('btn-refresh-models').addEventListener('click', refreshProviderModels);

  // 提示词
  document.getElementById('sel-prompt').addEventListener('change', onPromptSelect);
  document.getElementById('btn-prompt-new').addEventListener('click', openPromptNameModal);
  document.getElementById('btn-prompt-save').addEventListener('click', saveCurrentPrompt);
  document.getElementById('btn-prompt-delete').addEventListener('click', deleteCurrentPrompt);

  // 标签列
  document.getElementById('btn-add-label').addEventListener('click', addLabelCol);
  document.getElementById('input-new-label').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); addLabelCol(); }
  });

  // 文件上传
  const uploadArea = document.getElementById('upload-area');
  const fileInput = document.getElementById('file-input');

  uploadArea.addEventListener('click', () => fileInput.click());

  fileInput.addEventListener('change', (e) => {
    if (e.target.files[0]) uploadFile(e.target.files[0]);
  });

  uploadArea.addEventListener('dragover', (e) => {
    e.preventDefault();
    uploadArea.classList.add('dragover');
  });
  uploadArea.addEventListener('dragleave', () => {
    uploadArea.classList.remove('dragover');
  });
  uploadArea.addEventListener('drop', (e) => {
    e.preventDefault();
    uploadArea.classList.remove('dragover');
    if (e.dataTransfer.files[0]) uploadFile(e.dataTransfer.files[0]);
  });

  document.getElementById('file-remove').addEventListener('click', removeFile);

  // 数据处理预览
  const refreshProcessing = debounce(refreshCleanPreview, 300);
  document.getElementById('chk-clean-dedupe-asin').addEventListener('change', refreshCleanPreview);
  document.getElementById('chk-clean-bsr').addEventListener('change', refreshCleanPreview);
  document.getElementById('input-bsr-threshold').addEventListener('input', refreshProcessing);

  // 执行
  document.getElementById('btn-start').addEventListener('click', startLabeling);
  document.getElementById('btn-download').addEventListener('click', downloadResult);
  document.getElementById('btn-download-failed').addEventListener('click', downloadResult);

  // AI 提示词助手生成
  document.getElementById('btn-prompt-generate').addEventListener('click', generatePrompt);
  document.getElementById('input-prompt-desc').addEventListener('keydown', (e) => {
    if (e.key === 'Enter') { e.preventDefault(); generatePrompt(); }
  });

  // 设置弹窗
  document.getElementById('btn-refresh-labeling').addEventListener('click', refreshLabelingPage);
  document.getElementById('btn-settings').addEventListener('click', openSettings);
  document.getElementById('modal-settings-close').addEventListener('click', closeSettings);
  document.getElementById('modal-settings-cancel').addEventListener('click', closeSettings);
  document.getElementById('modal-settings-save').addEventListener('click', saveSettings);

  // 提示词命名弹窗
  document.getElementById('modal-prompt-close').addEventListener('click', closePromptNameModal);
  document.getElementById('modal-prompt-cancel').addEventListener('click', closePromptNameModal);
  document.getElementById('modal-prompt-confirm').addEventListener('click', createPromptTemplate);

  // 一键前往数据透视分析
  document.getElementById('btn-goto-analysis').addEventListener('click', () => {
    if (state.outputFile) {
      window.location.href = `/analysis?file=${encodeURIComponent(state.outputFile)}`;
    } else {
      showToast('未生成输出数据文件', 'error');
    }
  });

  document.getElementById('btn-goto-analysis-failed').addEventListener('click', () => {
    if (state.outputFile) {
      window.location.href = `/analysis?file=${encodeURIComponent(state.outputFile)}`;
    } else {
      showToast('未生成已保存的部分数据文件', 'error');
    }
  });

  // 点击遮罩关闭弹窗
  document.getElementById('modal-settings').addEventListener('click', (e) => {
    if (e.target === e.currentTarget) closeSettings();
  });
  document.getElementById('modal-prompt-name').addEventListener('click', (e) => {
    if (e.target === e.currentTarget) closePromptNameModal();
  });
}
