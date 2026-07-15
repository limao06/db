const PG_CONFIG_KEY = 'amazon_bi_postgres_connection';

document.addEventListener('DOMContentLoaded', () => {
  loadSavedConnection();
  bindEvents();
});

async function api(url, options = {}) {
  const res = await fetch(url, options);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || '请求失败');
  return data;
}

function getConnection() {
  return {
    host: document.getElementById('pg-host').value.trim(),
    port: document.getElementById('pg-port').value.trim() || '5432',
    database: document.getElementById('pg-database').value.trim(),
    user: document.getElementById('pg-user').value.trim(),
    password: document.getElementById('pg-password').value,
    sslmode: document.getElementById('pg-sslmode').value,
  };
}

function getSqlPayload() {
  return {
    connection: getConnection(),
    sql: document.getElementById('pg-sql').value.trim(),
    max_rows: Number(document.getElementById('pg-max-rows').value || 500),
    allow_write: document.getElementById('pg-allow-write').checked,
  };
}

function saveConnection() {
  const conn = getConnection();
  localStorage.setItem(PG_CONFIG_KEY, JSON.stringify({
    ...conn,
    password: '',
  }));
  showToast('连接信息已保存到浏览器，密码不会保存', 'success');
}

function loadSavedConnection() {
  try {
    const conn = JSON.parse(localStorage.getItem(PG_CONFIG_KEY) || '{}');
    document.getElementById('pg-host').value = conn.host || '';
    document.getElementById('pg-port').value = conn.port || '5432';
    document.getElementById('pg-database').value = conn.database || '';
    document.getElementById('pg-user').value = conn.user || '';
    document.getElementById('pg-sslmode').value = conn.sslmode || 'prefer';
  } catch {
    document.getElementById('pg-port').value = '5432';
  }
}

async function testConnection() {
  const btn = document.getElementById('btn-pg-test');
  btn.disabled = true;
  btn.textContent = '测试中...';
  try {
    const res = await api('/api/postgres/test', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ connection: getConnection() }),
    });
    const row = res.result?.rows?.[0] || {};
    document.getElementById('pg-status').textContent = `已连接：${row.database || '-'} / ${row.user || '-'}`;
    showToast('PostgreSQL 连接成功', 'success');
  } catch (e) {
    document.getElementById('pg-status').textContent = '连接失败';
    showToast(e.message, 'error');
  } finally {
    btn.disabled = false;
    btn.textContent = '测试连接';
  }
}

async function runSql() {
  const btn = document.getElementById('btn-pg-run');
  btn.disabled = true;
  btn.textContent = '执行中...';
  try {
    const res = await api('/api/postgres/query', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(getSqlPayload()),
    });
    renderResult(res);
    showToast(res.has_result ? 'SQL 查询完成' : `SQL 执行完成：${res.status}`, 'success');
  } catch (e) {
    showToast(e.message, 'error');
  } finally {
    btn.disabled = false;
    btn.textContent = '执行 SQL';
  }
}

async function sendToAnalysis() {
  const btn = document.getElementById('btn-pg-analyze');
  btn.disabled = true;
  btn.textContent = '生成分析数据...';
  try {
    const payload = getSqlPayload();
    const res = await api('/api/postgres/analyze', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    showToast(`已生成 ${res.total_rows} 行分析数据`, 'success');
    window.location.href = `/analysis?file=${encodeURIComponent(res.saved_filename)}`;
  } catch (e) {
    showToast(e.message, 'error');
  } finally {
    btn.disabled = false;
    btn.textContent = '发送到 BI 分析';
  }
}

function escapeHtml(value) {
  return String(value ?? '').replace(/[&<>"']/g, m => ({
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
  }[m]));
}

function renderResult(result) {
  const table = document.getElementById('pg-result-table');
  const thead = table.querySelector('thead');
  const tbody = table.querySelector('tbody');
  const columns = result.columns || [];
  const rows = result.rows || [];
  document.getElementById('pg-result-meta').textContent = result.has_result
    ? `${rows.length} 行 · ${columns.length} 列 · ${result.status || ''}`
    : result.status || '执行完成';

  if (!result.has_result) {
    thead.innerHTML = '';
    tbody.innerHTML = '<tr><td class="empty-cell">SQL 已执行，无结果集</td></tr>';
    return;
  }
  thead.innerHTML = `<tr>${columns.map(col => `<th>${escapeHtml(col)}</th>`).join('')}</tr>`;
  tbody.innerHTML = rows.map(row => `
    <tr>${columns.map(col => `<td>${escapeHtml(row[col])}</td>`).join('')}</tr>
  `).join('');
}

function showToast(msg, type = 'info') {
  const toast = document.getElementById('toast');
  toast.textContent = msg;
  toast.className = 'toast show ' + (type === 'error' ? 'error' : type === 'success' ? 'success' : '');
  setTimeout(() => toast.classList.remove('show'), 3000);
}

function bindEvents() {
  document.getElementById('btn-pg-save').addEventListener('click', saveConnection);
  document.getElementById('btn-pg-test').addEventListener('click', testConnection);
  document.getElementById('btn-pg-run').addEventListener('click', runSql);
  document.getElementById('btn-pg-analyze').addEventListener('click', sendToAnalysis);
}
