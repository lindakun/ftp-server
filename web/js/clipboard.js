// ================= 共享剪切板 =================
async function publishClip() {
  const ta = document.getElementById('clipInput');
  const text = ta.value;
  if (!text.trim()) { toast('内容不能为空', 'error'); return; }
  try {
    await api('/api/clipboard', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text })
    });
    ta.value = '';
    toast('已发布到共享剪切板', 'success');
    loadClipboard();
  } catch (e) { toast(e.message, 'error'); }
}

document.getElementById('clipFileInput').addEventListener('change', function(e) {
  if (e.target.files.length) uploadClipImage(e.target.files[0]);
  e.target.value = '';
});

function uploadClipImage(file) {
  if (!file || !file.type.startsWith('image/')) { toast('请选择图片', 'error'); return; }
  const fd = new FormData();
  fd.append('file', file, file.name || 'image.png');
  toast('正在发布图片...');
  fetch('/api/clipboard/image', { method: 'POST', body: fd })
    .then(r => r.json())
    .then(d => {
      if (d.error) toast(d.error, 'error');
      else { toast('图片已发布', 'success'); loadClipboard(); }
    })
    .catch(() => toast('图片发布失败', 'error'));
}

// Ctrl+V 直接粘贴截图发布（仅剪切板视图）
document.addEventListener('paste', e => {
  if (currentView !== 'clip') return;
  const items = (e.clipboardData || window.clipboardData || {}).items;
  if (!items) return;
  for (const it of items) {
    if (it.kind === 'file' && it.type.startsWith('image/')) {
      e.preventDefault();
      const blob = it.getAsFile();
      if (blob) uploadClipImage(blob);
      return;
    }
  }
});

// 复制文字到剪贴板（兼容 http 非安全上下文）
async function copyText(text) {
  try {
    if (navigator.clipboard && window.isSecureContext) {
      await navigator.clipboard.writeText(text);
    } else {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.position = 'fixed';
      ta.style.top = '-9999px';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.focus();
      ta.select();
      document.execCommand('copy');
      ta.remove();
    }
    toast('已复制到剪贴板', 'success');
  } catch (e) {
    toast('复制失败，请手动选择文本复制', 'error');
  }
}

function copyClip(id) {
  const t = clipTexts[id];
  if (t !== undefined) copyText(t);
}

async function deleteClip(id) {
  if (!confirm('确定删除这条共享内容吗？')) return;
  try {
    await api('/api/clipboard/' + id, { method: 'DELETE' });
    if (editingClipId === id) editingClipId = null;
    toast('已删除', 'success');
    loadClipboard();
  } catch (e) { toast(e.message, 'error'); }
}

async function clearClip() {
  if (!confirm('确定清空全部共享内容吗？此操作不可恢复！')) return;
  try {
    await api('/api/clipboard/clear', { method: 'POST' });
    editingClipId = null;
    toast('已清空', 'success');
    loadClipboard();
  } catch (e) { toast(e.message, 'error'); }
}

let clipLoading = false;
async function loadClipboard(automatic = false) {
  if (clipLoading || (automatic && editingClipId)) return;
  clipLoading = true;
  try {
    const data = await api('/api/clipboard');
    document.getElementById('clipSyncStatus').textContent = data.sync
      ? (data.sync.peers
          ? `当前节点：${data.sync.node} · ${data.sync.peers.map(p => `${p.node === 'peer' ? '对端' : p.node} ${p.online ? '在线' : '离线或连接中'}`).join(' · ')} · 本机可独立读写`
          : (data.sync.peer_online ? '对端在线，剪切板同步中' : '对端暂时离线，本机仍可读写剪切板'))
      : '';
    // 请求期间开始编辑时，保留用户尚未保存的输入。
    if (editingClipId) return;
    const changed = JSON.stringify(data.items || []) !== JSON.stringify(allClipItems);
    allClipItems = data.items || [];
    if (!automatic || changed) renderClipboard();
  } catch (e) {
    if (!automatic) toast(e.message, 'error');
  } finally { clipLoading = false; }
}

// 只在剪切板页面可见时轮询，编辑过程中暂停。
setInterval(() => {
  if (currentView === 'clip' && !document.hidden) loadClipboard(true);
}, 2000);
document.addEventListener('visibilitychange', () => {
  if (currentView === 'clip' && !document.hidden) loadClipboard(true);
});

// ---- 搜索 ----
function clipSearchQuery() {
  const el = document.getElementById('clipSearch');
  return el ? el.value.trim() : '';
}

// 搜索输入做 200ms 防抖：避免每个按键都重渲染整个列表和高亮
let clipSearchTimer = null;
function filterClipboard() {
  clearTimeout(clipSearchTimer);
  clipSearchTimer = setTimeout(() => {
    renderClipboard();
    updateSearchSummary(clipSearchQuery());
  }, 200);
}

function updateSearchSummary(q) {
  const el = document.getElementById('clipSearchSummary');
  if (!el) return;
  if (!q) { el.textContent = ''; return; }
  const matched = allClipItems.filter(it => it.type === 'text' && (it.text || '').toLowerCase().includes(q.toLowerCase())).length;
  const images = allClipItems.filter(it => it.type === 'image').length;
  el.textContent = `匹配 ${matched} 条文字${images ? ` · ${images} 张图片不参与搜索` : ''}`;
}

// 输入、清空（search 事件）、以及边框复位都走同一套渲染
document.getElementById('clipSearch').addEventListener('input', filterClipboard);
document.getElementById('clipSearch').addEventListener('search', function() {
  clearTimeout(clipSearchTimer);
  renderClipboard();
  updateSearchSummary(this.value.trim());
});

function renderClipboard() {
  const q = clipSearchQuery();
  const el = document.getElementById('clipList');
  clipTexts = {};
  let items = allClipItems;
  if (q) items = items.filter(it => it.type === 'text' && (it.text || '').toLowerCase().includes(q.toLowerCase()));
  if (!items.length) {
    el.innerHTML = q
      ? `<div class="empty"><div class="big-icon">🔍</div>没有匹配「${escapeHtml(q)}」的共享内容</div>`
      : '<div class="empty"><div class="big-icon">📋</div>还没有共享内容，发布一条试试～</div>';
    return;
  }
  let html = '';
  items.forEach(it => {
    const syncTag = typeof it.replicas === 'number'
      ? ` · 已确认保存 ${it.replicas}/${it.replica_total} 台${it.pending_nodes.length ? '，等待 ' + escapeHtml(it.pending_nodes.map(n => n === 'peer' ? '对端' : n).join('、')) : ''}`
      : (typeof it.synced === 'boolean' ? (it.synced ? ' · 已同步到两台' : ' · 本机已保存，等待同步') : '');
    if (it.type === 'image') {
      html += `
        <div class="clip-item" data-clip-id="${it.id}">
          <div class="meta">
            <span>🖼 图片 · ${it.created_at}${syncTag}</span>
            <div class="ops">
              <a class="btn btn-ghost btn-sm" href="/api/clipboard/file/${it.id}" download target="_blank">⬇️ 保存</a>
              <button class="btn btn-danger btn-sm" onclick="deleteClip('${it.id}')">🗑</button>
            </div>
          </div>
          <div class="clip-img-box"><img class="clip-img" src="/api/clipboard/file/${it.id}" loading="lazy" decoding="async" alt="共享图片" onclick="window.open(this.src)" title="点击放大 · 右键可复制图片"></div>
          <div class="clip-hint" style="margin-top:6px">右键图片 → 复制图片；或点「保存」下载</div>
        </div>`;
    } else if (it.id === editingClipId) {
      // 行内编辑态：textarea 显示原文，保存/取消走下方按钮或快捷键
      clipTexts[it.id] = it.text;
      html += `
        <div class="clip-item" data-clip-id="${it.id}">
          <div class="meta">
            <span>📝 文字 · ${it.created_at} · <span class="clip-edited">正在编辑</span></span>
            <div class="ops">
              <button class="btn btn-success btn-sm" onclick="saveClipEdit('${it.id}')">✅ 保存</button>
              <button class="btn btn-ghost btn-sm" onclick="cancelClipEdit()">取消</button>
            </div>
          </div>
          <textarea id="clipEditTa" class="clip-edit-ta">${escapeHtml(it.text)}</textarea>
          <div class="clip-hint" style="margin-top:6px">Ctrl+Enter 保存 · Esc 取消</div>
        </div>`;
    } else {
      clipTexts[it.id] = it.text;
      const editedTag = it.updated_at ? ' · <span class="clip-edited">✏️ 已编辑</span>' : '';
      html += `
        <div class="clip-item" data-clip-id="${it.id}">
          <div class="meta">
            <span>📝 文字 · ${it.created_at}${editedTag}${syncTag}</span>
            <div class="ops">
              <button class="btn btn-ghost btn-sm" onclick="copyClip('${it.id}')">📋 复制</button>
              <button class="btn btn-ghost btn-sm" onclick="editClip('${it.id}')">✏️ 编辑</button>
              <button class="btn btn-danger btn-sm" onclick="deleteClip('${it.id}')">🗑</button>
            </div>
          </div>
          <div class="clip-text">${renderText(it.text, q)}</div>
        </div>`;
    }
  });
  el.innerHTML = html;
  const ta = document.getElementById('clipEditTa');
  if (ta) {
    ta.focus();
    ta.setSelectionRange(ta.value.length, ta.value.length);
    ta.style.height = Math.max(90, ta.scrollHeight + 4) + 'px';
  }
}

// ---- 行内编辑 ----
function editClip(id) {
  editingClipId = id;
  renderClipboard();
}

function cancelClipEdit() {
  editingClipId = null;
  renderClipboard();
}

async function saveClipEdit(id) {
  const ta = document.getElementById('clipEditTa');
  if (!ta || !id) return;
  const text = ta.value;
  if (!text.trim()) { toast('内容不能为空', 'error'); return; }
  try {
    await api('/api/clipboard/edit', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ id, text })
    });
    editingClipId = null;
    toast('已保存修改', 'success');
    loadClipboard();
  } catch (e) { toast(e.message, 'error'); }
}

// 编辑框快捷键：Esc 取消，Ctrl/Cmd+Enter 保存
document.addEventListener('keydown', e => {
  if (!editingClipId || !e.target || e.target.id !== 'clipEditTa') return;
  if (e.key === 'Escape') { e.preventDefault(); cancelClipEdit(); }
  else if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) { e.preventDefault(); saveClipEdit(editingClipId); }
});

