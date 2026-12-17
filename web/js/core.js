let currentPath = '';
let currentView = 'file';
let selectedItems = new Set();
let clipTexts = {};        // 文字条目 id -> 文本（供复制按钮读取，避免 HTML 注入）
let allClipItems = [];     // 全部剪贴板条目缓存（搜索过滤用）
let editingClipId = null;  // 正在行内编辑的条目 id

// ---- 工具函数 ----
// 多条提示按顺序排队展示，避免上传结束时的「成功/超限/失败」互相覆盖
const toastQueue = [];
let toastRunning = false;

function toast(msg, type) {
  toastQueue.push({ msg, type: type || '' });
  if (!toastRunning) runToastQueue();
}

async function runToastQueue() {
  toastRunning = true;
  const stack = document.getElementById('toastStack');
  while (toastQueue.length) {
    const { msg, type } = toastQueue.shift();
    const el = document.createElement('div');
    el.className = 'toast ' + type;
    el.setAttribute('role', type === 'error' ? 'alert' : 'status');
    el.textContent = msg;
    stack.appendChild(el);
    requestAnimationFrame(() => el.classList.add('show'));
    await new Promise(r => setTimeout(r, 2600));
    el.classList.remove('show');
    setTimeout(() => el.remove(), 300);
  }
  toastRunning = false;
}

async function api(url, opts) {
  const res = await fetch(url, opts);
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || '请求失败');
  return data;
}

function escapeHtml(s) { return s.replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c])); }
// 文件名只写进 data-* 属性，不再拼进 onclick；这里仍做完整属性转义以防万一
function escapeAttr(s) { return escapeHtml(String(s)); }
function escapeRegex(s) { return s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'); }

function linkifyEscaped(esc) {
  return esc.replace(/(https?:\/\/[^\s<]+)/g, '<a href="$1" target="_blank" rel="noopener">$1</a>');
}

function linkify(text) { return linkifyEscaped(escapeHtml(text)); }

// 渲染剪贴板文本：带搜索词时按大小写不敏感匹配分段并高亮
const HIGHLIGHT_MAX = 50;   // 单条内容最多高亮 50 处，避免长文本整段拼 DOM 卡顿
function renderText(text, q) {
  if (!q) return linkify(text);
  const esc = escapeHtml(text);
  const qEsc = escapeRegex(escapeHtml(q));
  const parts = esc.split(new RegExp('(' + qEsc + ')', 'gi'));
  // 带捕获组的 split：奇数下标必是匹配段
  let marks = 0;
  return parts.map((p, i) => {
    if (i % 2 === 1 && marks < HIGHLIGHT_MAX) { marks++; return '<mark>' + p + '</mark>'; }
    return linkifyEscaped(p);
  }).join('');
}

// ================= 视图切换 =================
function switchView(v) {
  currentView = v;
  document.getElementById('fileView').style.display = v === 'file' ? 'block' : 'none';
  document.getElementById('clipView').style.display = v === 'clip' ? 'block' : 'none';
  document.querySelectorAll('.tab').forEach(t => t.classList.toggle('active', t.dataset.view === v));
  if (v === 'clip') loadClipboard();
}

