const byId = id => document.getElementById(id);
const dialog = byId('editor');
const pages = {
  matrix: ['视频模型接入评估', '点击矩阵中的结论，核对供应商答复与实测依据。'],
  quota: ['配额对照', '低于业务峰值的配额会阻止试接。通过供应商问卷调整可用配额。'],
  price: ['模型报价', '粘贴报价或选择样例。全部记录都能唯一匹配后，才可确认应用。'],
};
let state;
let page = 'matrix';
let filter = 'all';
let draft;
let previewed;
const VERSION_CONFLICT = '数据已变动，请刷新页面并重新预览';

function escapeText(value) {
  const span = document.createElement('span');
  span.textContent = value;
  return span.innerHTML.replaceAll('"', '&quot;').replaceAll("'", '&#39;');
}

function normalizeName(value) {
  return String(value ?? '').normalize('NFKC').trim().toLowerCase();
}

function notify(message = '', error = false) {
  byId('message').textContent = message;
  byId('message').classList.toggle('error', error);
}

function responseError(result, text, status) {
  if (result && typeof result.error === 'string' && result.error) return result.error;
  const plainText = text.trim();
  if (plainText && !plainText.startsWith('<')) return plainText.slice(0, 200);
  return `请求失败 (${status})`;
}

async function readResponse(response) {
  const text = await response.text();
  const contentType = response.headers.get('content-type') || '';
  let result = {};
  let isJson = contentType.includes('application/json');
  if (isJson && text) {
    try {
      result = JSON.parse(text);
    } catch (_) {
      isJson = false;
    }
  }
  return {result, text, isJson};
}

async function loadState() {
  const response = await fetch('/api');
  const {result, text, isJson} = await readResponse(response);
  if (!response.ok) throw new Error(responseError(result, text, response.status));
  if (!isJson || !result || typeof result !== 'object') throw new Error('服务器返回了无效响应');
  return result;
}

async function request(body) {
  const options = body ? {
    method: 'POST', headers: {'Content-Type': 'application/json'},
    body: JSON.stringify({...body, version: state.version}),
  } : {};
  const response = await fetch('/api', options);
  const {result, text, isJson} = await readResponse(response);
  if (!response.ok) {
    const message = responseError(result, text, response.status);
    if (message === VERSION_CONFLICT) {
      state = await loadState();
      const error = new Error(message);
      error.code = 'STALE_VERSION';
      throw error;
    }
    throw new Error(message);
  }
  if (!isJson || !result || typeof result !== 'object') throw new Error('服务器返回了无效响应');
  return result;
}

function card(supplier, index) {
  const tone = {'可试接': 'good', '接入受阻': 'bad', '待核验': 'wait'}[supplier.status];
  const segments = state.capabilities.filter(c => c.priority === 'P0').map(c => {
    const cls = {'通过': 'passed', '未通过': 'failed', '未验证': ''}[supplier.rows[c.key].result];
    return `<span class="${cls}"></span>`;
  }).join('');
  const name = escapeText(supplier.name);
  const avatar = escapeText(Array.from(supplier.name)[0]);
  const summary = supplier.gaps.length ? `${supplier.gaps.length} 项配额不足` : `并发 ${supplier.quotas['任务并发']}`;
  return `<li class="card">
    <div class="line"><strong class="identity"><span class="avatar" aria-hidden="true">${avatar}</span>${name}</strong>
      <span class="tag ${tone}">${supplier.status}</span></div>
    <div class="line summary">P0 核验通过 <b>${supplier.passed} / ${state.required}</b></div>
    <div class="segments" aria-hidden="true">${segments}</div>
    <div class="line small">${summary}<button class="link" data-survey="${index}" aria-label="查看问卷 · ${name}">查看问卷 ↗</button></div>
  </li>`;
}

function table(title, headers, rows) {
  const columns = headers.map(h => `<th scope="col">${escapeText(h)}</th>`).join('');
  return `<div class="scroll" role="region" tabindex="0" aria-label="${title}">
    <table><caption>${title}</caption><thead><tr>${columns}</tr></thead><tbody>${rows.join('')}</tbody></table></div>`;
}

function reviewCell(cap, supplier, index) {
  const row = supplier.rows[cap.key];
  const [tone, symbol] = {'通过': ['good', '✓'], '未通过': ['bad', '×'], '未验证': ['muted', '−']}[row.result];
  const text = row.conflict ? `${row.result} · 冲突` : row.result;
  const label = escapeText(`${text} · ${supplier.name} · ${cap.title}`);
  return `<td><button data-key="${cap.key}" data-index="${index}" aria-label="${label}" class="cell ${tone} ${row.conflict ? 'issue' : ''}">
    <span aria-hidden="true">${symbol}</span>${text}</button></td>`;
}

function renderGrid() {
  const isQuota = page === 'quota';
  const title = isQuota ? '供应商配额与业务峰值' : '能力核验矩阵';
  byId('matrix-title').textContent = title;
  byId('filters').hidden = isQuota;
  for (const button of document.querySelectorAll('[data-filter]')) {
    button.setAttribute('aria-pressed', button.dataset.filter === filter);
  }
  const headers = state.suppliers.map(s => s.name);
  const grid = byId('grid');
  if (isQuota) {
    const rows = Object.entries(state.quotas).map(([key, minimum]) => {
      const cells = state.suppliers.map(s => {
        const value = s.quotas[key];
        return value < minimum ? `<td class="bad">${value} · 缺 ${minimum - value}</td>` : `<td>${value}</td>`;
      });
      return `<tr><th scope="row">${key}</th><td>≥ ${minimum}</td>${cells.join('')}</tr>`;
    });
    grid.innerHTML = table(title, ['指标', '业务峰值', ...headers], rows);
    return;
  }
  const rows = state.capabilities.filter(cap => {
    if (filter === 'conflict') return state.suppliers.some(s => s.rows[cap.key].conflict);
    return filter === 'all' || cap.priority === 'P0';
  }).map(cap => {
    const cells = state.suppliers.map((s, i) => reviewCell(cap, s, i));
    return `<tr><th scope="row"><span class="priority ${cap.priority.toLowerCase()}">${cap.priority}</span>${cap.title}</th>${cells.join('')}</tr>`;
  });
  grid.innerHTML = rows.length ? table(title, ['能力项', ...headers], rows) : '<p class="empty">当前没有答复冲突</p>';
}

function render() {
  const pricing = page === 'price';
  const [title, intro] = pages[page];
  document.title = `${title} · LensOps`;
  byId('title').textContent = title;
  byId('intro').textContent = intro;
  byId('assessment').hidden = pricing;
  byId('survey-actions').hidden = pricing;
  byId('pricing').hidden = !pricing;
  for (const button of document.querySelectorAll('[data-page]')) {
    if (button.dataset.page === page) button.setAttribute('aria-current', 'page');
    else button.removeAttribute('aria-current');
  }
  if (pricing) {
    const headers = Object.keys(state.catalog[0]);
    const rows = state.catalog.map(record => {
      const cells = headers.slice(1).map(key => `<td>${escapeText(record[key])}</td>`);
      return `<tr><th scope="row">${escapeText(record[headers[0]])}</th>${cells.join('')}</tr>`;
    });
    byId('catalog').innerHTML = table('当前报价台账', headers, rows);
  } else {
    byId('cards').innerHTML = state.suppliers.map(card).join('');
    renderGrid();
  }
}

function openEditor(title, fields, action, saveLabel) {
  draft = action;
  byId('dialog-title').textContent = title;
  byId('fields').innerHTML = fields;
  byId('form-error').textContent = '';
  byId('save').textContent = saveLabel;
  dialog.showModal();
}

function editReview(index, key) {
  const supplier = state.suppliers[index];
  const cap = state.capabilities.find(c => c.key === key);
  const row = supplier.rows[key];
  openEditor(`${supplier.name} · ${cap.title}`, `
    <p>${cap.priority} ／ 供应商答复 · ${row.claimed ? '支持' : '不支持（未勾选）'}</p>
    <p>核验方法 · ${cap.check}</p>
    <label for="result">实测结论</label>
    <select id="result" name="result" autofocus><option>通过</option><option>未通过</option><option>未验证</option></select>
    <label for="evidence">实测依据</label>
    <textarea id="evidence" name="evidence" rows="4" maxlength="240">${escapeText(row.evidence)}</textarea>`,
    {action: 'review', name: supplier.name, key}, '保存核验');
  const result = byId('result');
  result.value = row.result;
  result.onchange = () => {
    const pending = result.value === '未验证';
    byId('evidence').required = !pending;
    byId('evidence').disabled = pending;
    byId('save').textContent = pending ? '清除核验记录' : '保存核验';
    if (result.value !== row.result) byId('evidence').value = '';
    else byId('evidence').value = row.evidence;
  };
  result.onchange();
}

function survey(supplier) {
  const groups = ['请求参数', '返回内容'].map(group => {
    const checks = state.capabilities.filter(c => c.group === group).map(cap => {
      const checked = supplier?.rows[cap.key].claimed ? 'checked' : '';
      return `<label for="${cap.key}"><input type="checkbox" id="${cap.key}" name="claims" value="${cap.key}" ${checked}>${cap.title}</label>`;
    });
    return `<fieldset><legend>${group}</legend><div class="fields">${checks.join('')}</div></fieldset>`;
  });
  const quotas = Object.keys(state.quotas).map((key, i) => `
    <label for="q${i}">${key}<input type="number" id="q${i}" name="${key}" min="0" max="1000000000" required value="${supplier?.quotas[key] ?? ''}"></label>`);
  openEditor(supplier ? '修改供应商问卷' : '录入供应商问卷', `
    <label for="supplier">供应商名称</label>
    <input id="supplier" name="name" value="${escapeText(supplier?.name ?? '')}" maxlength="24" required ${supplier ? 'readonly' : 'autofocus'}>
    <p>勾选支持的能力。未勾选视为答复不支持，实测结论由核验人员单独维护。</p>
    ${groups.join('')}<fieldset><legend>可用配额</legend><div class="fields">${quotas.join('')}</div></fieldset>`,
    {action: 'survey', create: !supplier}, '保存问卷');
}

function clearPlan() {
  previewed = null;
  byId('plan').replaceChildren();
  byId('apply').disabled = true;
}

function loadSample(sample) {
  byId('csv').value = state.samples[sample];
  clearPlan();
  notify();
}

async function preview() {
  clearPlan();
  notify();
  const csv = byId('csv').value;
  const version = state.version;
  try {
    const plan = await request({action: 'preview', csv});
    if (csv !== byId('csv').value || version !== state.version) return;
    const items = plan.items.map(item => {
      const summary = item.error || (item.changed ? `${item.old} → ${item.new}` : `${item.old} · 无变化`);
      const record = state.catalog[item.target] || item.row;
      const label = [record['供应商'], record['模型编号'], record['资源类别'], record['模型映射id']].filter(Boolean).join(' / ');
      return `<li class="${item.error ? 'bad' : 'good'}">${escapeText(label)} · ${escapeText(summary)}</li>`;
    });
    const title = plan.blocked ? '整批已阻止，请修正后重新预览' : `共 ${items.length} 行，拟更新 ${plan.changes} 行`;
    byId('plan').innerHTML = `<strong>${title}</strong><ol>${items.join('')}</ol>`;
    if (!plan.blocked && plan.changes) {
      previewed = {csv, ticket: plan.ticket};
      byId('apply').disabled = false;
    }
  } catch (error) {
    notify(error.message, true);
  }
}

byId('edit').onsubmit = async event => {
  if (event.submitter?.value === 'cancel') return;
  event.preventDefault();
  const data = new FormData(event.target);
  const body = {...draft};
  if (body.action === 'survey') {
    body.name = data.get('name');
    body.claims = data.getAll('claims');
    body.quotas = Object.fromEntries(Object.keys(state.quotas).map(key => [key, Number(data.get(key))]));
  } else if (body.action === 'review') {
    body.result = data.get('result');
    body.evidence = data.get('evidence') || '';
  }
  byId('save').disabled = true;
  try {
    state = await request(body);
    dialog.close();
    clearPlan();
    if (body.action === 'reset') {
      loadSample('valid');
      filter = 'all';
    }
    render();
    notify(body.action === 'reset' ? '已恢复初始样例' : '已更新接入评估');
  } catch (error) {
    byId('form-error').textContent = error.message;
  } finally {
    byId('save').disabled = false;
  }
};

byId('apply').onclick = async () => {
  if (!previewed || previewed.csv !== byId('csv').value) return;
  byId('apply').disabled = true;
  try {
    state = await request({action: 'apply', ...previewed});
    clearPlan();
    render();
    notify('已更新演示台账，可再次预览核对折扣。');
  } catch (error) {
    notify(error.message, true);
    if (error.code === 'STALE_VERSION') clearPlan();
  }
};

byId('reset').onclick = () => openEditor('恢复初始样例？',
  '<p>本次服务中的问卷、核验和折扣修改都将清空。</p>', {action: 'reset'}, '确认重置');
byId('cancel').onclick = () => dialog.close();
byId('add').onclick = () => survey();
byId('upload').onclick = () => byId('import').click();
byId('import').onchange = async event => {
  const file = event.target.files[0];
  if (!file) return;
  event.target.value = '';
  try {
    if (file.size > 120 * 1024) throw new Error('问卷文件须小于 120 KiB');
    const data = await request({action: 'import', csv: await file.text()});
    const existing = state.suppliers.find(s => normalizeName(s.name) === normalizeName(data.name));
    survey(existing);
    byId('dialog-title').textContent = existing ? '预览更新已有问卷' : '预览导入问卷';
    byId('supplier').value = existing ? existing.name : data.name;
    for (const cap of state.capabilities) byId(cap.key).checked = data.claims.includes(cap.key);
    for (const [name, value] of Object.entries(data.quotas)) {
      byId('edit').elements.namedItem(name).value = value ?? '';
    }
    if (Object.values(data.quotas).includes(null)) {
      byId('form-error').textContent = '部分配额无法唯一识别，请补全空白项。';
    }
  } catch (error) {
    notify(error.message, true);
  }
};
byId('csv').oninput = clearPlan;
byId('preview').onclick = preview;
byId('valid').onclick = () => loadSample('valid');
byId('conflict').onclick = () => loadSample('conflict');
document.addEventListener('click', event => {
  const button = event.target.closest('button');
  if (!button || !state) return;
  const data = button.dataset;
  if (data.page) {
    page = data.page;
    notify();
    render();
  }
  if (data.filter) {
    filter = data.filter;
    renderGrid();
  }
  if (data.survey) survey(state.suppliers[data.survey]);
  if (data.key) editReview(data.index, data.key);
});

request().then(initial => {
  state = initial;
  loadSample('valid');
  render();
}).catch(error => notify(error.message, true));
