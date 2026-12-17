// ================= 文件视图 =================
async function loadList(path) {
  currentPath = path || '';
  uploadTarget = currentPath;   // 切换目录时，上传目标默认跟随当前目录
  updateUploadTargetText();
  renderSkeleton();
  try {
    const data = await api('/api/list?path=' + encodeURIComponent(currentPath));
    renderBreadcrumb(data.path);
    renderList(data.items);
  } catch (e) {
    renderBreadcrumb(currentPath);
    renderListError(e.message);
  }
}

// 加载中的骨架行，避免整块区域停留在纯文字「加载中...」造成白屏观感
function renderSkeleton() {
  const el = document.getElementById('fileList');
  let html = '<div class="file-item file-header">'
    + '<div class="file-check"></div><div class="file-icon"></div>'
    + '<div class="file-name">名称</div><div class="file-size">大小</div>'
    + '<div class="file-time">修改时间</div><div class="file-ops">操作</div></div>';
  const widths = ['52%', '38%', '64%', '45%', '58%'];
  for (let i = 0; i < 5; i++) {
    html += `<div class="skeleton-row">
      <div class="skeleton-bar" style="width:16px;height:16px;flex:none"></div>
      <div class="skeleton-bar" style="width:20px;flex:none"></div>
      <div class="skeleton-bar" style="width:${widths[i]}"></div>
      <div class="skeleton-bar" style="width:52px;flex:none;margin-left:auto"></div>
    </div>`;
  }
  el.innerHTML = html;
}

// 失败时给出可点击的重试入口，而不是把页面留在「加载中」
function renderListError(message) {
  const el = document.getElementById('fileList');
  el.innerHTML = `<div class="empty error-state">
    <div class="big-icon">⚠️</div>
    <div>目录加载失败</div>
    <div style="margin-top:6px;font-size:13px">${escapeHtml(message || '网络异常')}</div>
    <button class="btn btn-ghost btn-sm" onclick="loadList(currentPath)">🔄 重试</button>
    ${currentPath ? '<button class="btn btn-ghost btn-sm" onclick="loadList(\'\')" style="margin-left:8px">返回根目录</button>' : ''}
  </div>`;
}

function renderBreadcrumb(path) {
  const el = document.getElementById('breadcrumb');
  const crumb = (label, target) =>
    `<a href="#" class="crumb" data-path="${escapeAttr(target)}">${escapeHtml(label)}</a>`;
  let html = crumb('全部文件', '');
  if (path) {
    const parts = path.split('/').filter(Boolean);
    let acc = '';
    parts.forEach(p => {
      acc = acc ? acc + '/' + p : p;
      html += `<span class="sep">/</span>` + crumb(p, acc);
    });
  }
  el.innerHTML = html;
}

function renderList(items) {
  const el = document.getElementById('fileList');
  clearSelection();
  if (!items.length) {
    el.innerHTML = '<div class="empty"><div class="big-icon">📂</div>空文件夹，点上方按钮上传文件吧～</div>';
    return;
  }
  items.sort((a, b) => (a.is_dir === b.is_dir) ? a.name.localeCompare(b.name, 'zh') : (a.is_dir ? -1 : 1));

  let html = `
    <div class="file-item file-header">
      <div class="file-check"><input type="checkbox" id="selectAll" aria-label="全选"></div>
      <div class="file-icon"></div>
      <div class="file-name">名称</div>
      <div class="file-size">大小</div>
      <div class="file-time">修改时间</div>
      <div class="file-ops">操作</div>
    </div>`;

  items.forEach(item => {
    const icon = item.is_dir ? '📁' : fileIcon(item.name);
    const itemPath = currentPath ? currentPath + '/' + item.name : item.name;
    // 目录用 <a href="#"> 以获得键盘可达性；文件名与路径只走 data-*，不拼进事件属性
    const nameHtml = item.is_dir
      ? `<a href="#" class="dir-link" data-dir="${escapeAttr(item.name)}">${escapeHtml(item.name)}</a>`
      : `<a href="/api/download/${encodeURIComponent(itemPath)}" download>${escapeHtml(item.name)}</a>`;
    html += `
      <div class="file-item" data-path="${escapeAttr(itemPath)}" data-name="${escapeAttr(item.name)}" data-isdir="${item.is_dir ? '1' : '0'}">
        <div class="file-check"><input type="checkbox" value="${escapeAttr(itemPath)}" aria-label="选择 ${escapeAttr(item.name)}"></div>
        <div class="file-icon">${icon}</div>
        <div class="file-name">${nameHtml}</div>
        <div class="file-size">${escapeHtml(item.size_text)}</div>
        <div class="file-time">${escapeHtml(item.modified)}</div>
        <div class="file-ops">
          <button class="btn btn-ghost btn-sm" data-action="menu" aria-haspopup="menu" aria-label="更多操作：${escapeAttr(item.name)}" title="更多操作">⋯</button>
        </div>
      </div>`;
  });
  el.innerHTML = html;
}

function fileIcon(name) {
  const ext = name.split('.').pop().toLowerCase();
  const map = { mp3:'🎵', wav:'🎵', mp4:'🎬', avi:'🎬', mov:'🎬', mkv:'🎬',
    jpg:'🖼', jpeg:'🖼', png:'🖼', gif:'🖼', bmp:'🖼', svg:'🖼',
    pdf:'📄', doc:'📄', docx:'📄', xls:'📊', xlsx:'📊', ppt:'📊', pptx:'📊',
    zip:'📦', rar:'📦', '7z':'📦', gz:'📦', tar:'📦',
    txt:'📝', md:'📝', py:'🐍', js:'📜', html:'🌐', css:'🎨', json:'⚙️', exe:'⚙️' };
  return map[ext] || '📄';
}

function enterDir(name) {
  loadList(currentPath ? currentPath + '/' + name : name);
}

// ---- 多选与批量操作 ----
function toggleSelect(checkbox) {
  if (checkbox.checked) selectedItems.add(checkbox.value);
  else selectedItems.delete(checkbox.value);
  updateBatchBar();
}

function toggleAll(checked) {
  document.querySelectorAll('.file-item:not(.file-header) .file-check input[type=checkbox]').forEach(cb => {
    cb.checked = checked;
    if (checked) selectedItems.add(cb.value);
    else selectedItems.delete(cb.value);
  });
  updateBatchBar();
}

function clearSelection() {
  selectedItems.clear();
  document.querySelectorAll('.file-item .file-check input[type=checkbox]').forEach(cb => { cb.checked = false; });
  updateBatchBar();
}

function updateBatchBar() {
  const bar = document.getElementById('batchBar');
  const count = document.getElementById('batchCount');
  if (selectedItems.size > 0) {
    bar.classList.add('show');
    count.textContent = `已选 ${selectedItems.size} 项`;
  } else {
    bar.classList.remove('show');
  }
  const selectAll = document.getElementById('selectAll');
  if (selectAll) {
    const cbs = [...document.querySelectorAll('.file-item:not(.file-header) .file-check input[type=checkbox]')];
    const checked = cbs.filter(cb => cb.checked).length;
    selectAll.checked = cbs.length > 0 && checked === cbs.length;
    selectAll.indeterminate = checked > 0 && checked < cbs.length;
  }
}

// 批量删除前把实际条目列出来，避免只看到「3 项」就误删
function batchDeleteSummary() {
  const names = [...selectedItems].map(p => p.split('/').pop());
  const head = names.slice(0, 5).map(n => `「${n}」`).join('、');
  return names.length > 5 ? `${head} 等 ${names.length} 项` : head;
}

async function batchDownload() {
  if (selectedItems.size === 0) return;
  const paths = [...selectedItems];
  toast(`正在打包 ${paths.length} 项...`);
  try {
    const res = await fetch('/api/download-zip', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ paths })
    });
    if (!res.ok) {
      const data = await res.json().catch(() => ({}));
      throw new Error(data.error || '打包失败');
    }
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = 'files.zip';
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
    toast(`已下载 ${paths.length} 项`, 'success');
  } catch (e) {
    toast(e.message, 'error');
  }
}

async function batchDelete() {
  if (selectedItems.size === 0) return;
  if (!confirm(`确定删除以下内容吗？此操作不可恢复！\n\n${batchDeleteSummary()}`)) return;
  const paths = [...selectedItems];
  const failed = [];
  for (const p of paths) {
    try {
      await api('/api/delete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path: p })
      });
      selectedItems.delete(p);
    } catch (e) { failed.push(p); }
  }
  const ok = paths.length - failed.length;
  if (failed.length) {
    toast(`已删除 ${ok} 项，${failed.length} 项失败：${failed.slice(0, 3).map(p => p.split('/').pop()).join('、')}${failed.length > 3 ? ' 等' : ''}`, 'error');
  } else {
    toast(`已删除 ${ok} 项`, 'success');
  }
  loadList(currentPath);
}


// ---- 行操作菜单 ----
// 用事件委托统一处理列表里的点击/键盘事件：文件名、目录、菜单按钮都只带 data-*，
// 不再把名称拼进内联 onclick，避免反斜杠/引号破坏脚本，也顺带获得键盘可达性。
const rowMenu = document.getElementById('rowMenu');
let menuOwnerPath = '';

function closeRowMenu() {
  rowMenu.hidden = true;
  rowMenu.innerHTML = '';
  menuOwnerPath = '';
}

function openRowMenu(btn, itemPath, itemName, isDir) {
  const rect = btn.getBoundingClientRect();
  menuOwnerPath = itemPath;
  const actions = [];
  if (!isDir) actions.push({ action: 'download', icon: '⬇️', label: '下载' });
  actions.push({ action: 'rename', icon: '✏️', label: '重命名' });
  actions.push({ action: 'delete', icon: '🗑', label: '删除', danger: true });
  rowMenu.innerHTML = actions.map(a =>
    `<button type="button" role="menuitem" data-action="${a.action}" class="${a.danger ? 'danger' : ''}">
      <span>${a.icon}</span><span>${escapeHtml(a.label)}</span>
    </button>`).join('');
  rowMenu.dataset.name = itemName;
  rowMenu.dataset.dir = isDir ? '1' : '0';
  rowMenu.hidden = false;
  // 贴边时向内收，避免菜单超出视口
  const w = rowMenu.offsetWidth, h = rowMenu.offsetHeight;
  let left = Math.min(rect.right - w, window.innerWidth - w - 8);
  let top = rect.bottom + 4;
  if (top + h > window.innerHeight - 8) top = Math.max(8, rect.top - h - 4);
  rowMenu.style.left = Math.max(8, left) + 'px';
  rowMenu.style.top = top + 'px';
  const first = rowMenu.querySelector('button');
  if (first) first.focus();
}

rowMenu.addEventListener('click', e => {
  const btn = e.target.closest('button[data-action]');
  if (!btn) return;
  const name = rowMenu.dataset.name;
  const isDir = rowMenu.dataset.dir === '1';
  const path = menuOwnerPath;
  closeRowMenu();
  if (btn.dataset.action === 'download') {
    window.location.href = '/api/download/' + encodeURIComponent(path);
  } else if (btn.dataset.action === 'rename') {
    renameItem(name);
  } else if (btn.dataset.action === 'delete') {
    deleteItem(name, isDir);
  }
});

document.addEventListener('click', e => {
  if (!rowMenu.hidden && !rowMenu.contains(e.target) && !e.target.closest('[data-action="menu"]')) closeRowMenu();
});
document.addEventListener('keydown', e => {
  if (e.key === 'Escape' && !rowMenu.hidden) { closeRowMenu(); }
});
window.addEventListener('resize', closeRowMenu);
window.addEventListener('scroll', closeRowMenu, true);

document.getElementById('fileList').addEventListener('click', e => {
  const menuBtn = e.target.closest('[data-action="menu"]');
  if (menuBtn) {
    e.preventDefault();
    const row = menuBtn.closest('.file-item');
    if (row) openRowMenu(menuBtn, row.dataset.path, row.dataset.name, row.dataset.isdir === '1');
    return;
  }
  // 目录链接单独用 data-dir 存目录名；行的 data-isdir 只表示是否为目录
  const dirLink = e.target.closest('.dir-link');
  if (dirLink && dirLink.dataset.dir !== undefined) {
    e.preventDefault();
    enterDir(dirLink.dataset.dir);
  }
});

// 面包屑在 #fileList 之外，单独绑定
document.getElementById('breadcrumb').addEventListener('click', e => {
  const crumb = e.target.closest('.crumb');
  if (!crumb) return;
  e.preventDefault();
  loadList(crumb.dataset.path);
});

document.getElementById('fileList').addEventListener('change', e => {
  const t = e.target;
  if (t.id === 'selectAll') { toggleAll(t.checked); return; }
  if (t.matches('.file-check input[type=checkbox]')) toggleSelect(t);
});

// 目录名可用 Enter/Space 进入（<a href="#"> 本身已可聚焦）
document.getElementById('fileList').addEventListener('keydown', e => {
  if (e.key !== 'Enter' && e.key !== ' ') return;
  const dirLink = e.target.closest('.dir-link');
  if (dirLink) { e.preventDefault(); enterDir(dirLink.dataset.dir); }
});

// ---- 新建文件夹 ----
async function mkdir() {
  const name = prompt('请输入文件夹名称：');
  if (!name) return;
  try {
    await api('/api/mkdir', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path: currentPath, name })
    });
    toast('文件夹已创建', 'success');
    loadList(currentPath);
  } catch (e) { toast(e.message, 'error'); }
}

// ---- 删除 ----
async function deleteItem(name, isDir) {
  const tip = isDir
    ? `确定删除文件夹「${name}」吗？\n\n若文件夹内还有内容，可能无法删除或会一并删除，此操作不可恢复！`
    : `确定删除「${name}」吗？此操作不可恢复！`;
  if (!confirm(tip)) return;
  const path = currentPath ? currentPath + '/' + name : name;
  try {
    await api('/api/delete', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path })
    });
    toast('已删除', 'success');
    loadList(currentPath);
  } catch (e) { toast(e.message, 'error'); }
}

// ---- 重命名 ----
async function renameItem(name) {
  const newName = prompt(`重命名「${name}」为：`, name);
  if (!newName || newName === name) return;
  const path = currentPath ? currentPath + '/' + name : name;
  try {
    await api('/api/rename', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ path, name: newName })
    });
    toast('已重命名', 'success');
    loadList(currentPath);
  } catch (e) { toast(e.message, 'error'); }
}

