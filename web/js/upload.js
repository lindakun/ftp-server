// ---- 上传 ----
let uploadTarget = '';                       // 上传目标目录（相对共享根），默认跟随当前浏览目录
let uploading = false;                      // 同一页面只运行一组上传任务
let fileItemCache = [];                     // 最近一次上传的 {file, rel} 列表，供失败重试复用
const BATCH_MAX_FILES = 20;                  // 单批最多文件数
const BATCH_MAX_BYTES = 32 * 1024 * 1024;    // 单批最大字节数

document.getElementById('fileInput').addEventListener('change', function(e) {
  uploadItems(filesToItems(e.target.files));
  e.target.value = '';
});

document.getElementById('dirInput').addEventListener('change', function(e) {
  uploadItems(filesToItems(e.target.files));
  e.target.value = '';
});

// FileList -> [{file, rel}]，文件夹上传时用 webkitRelativePath 保留目录结构
function filesToItems(fileList) {
  const out = [];
  for (const f of fileList) {
    const rel = f.webkitRelativePath || f.relativePath || '';
    out.push({ file: f, rel: rel || f.name });
  }
  return out;
}

function updateUploadTargetText() {
  const el = document.getElementById('uploadPathText');
  if (el) el.textContent = uploadTarget ? '/' + uploadTarget : '/ （根目录）';
}

function editUploadTarget() {
  const v = prompt('上传到哪个目录？\n（相对于共享根目录，留空表示根目录）', uploadTarget || '');
  if (v === null) return;
  uploadTarget = String(v).replace(/\\/g, '/').replace(/^\/+|\/+$/g, '').trim();
  updateUploadTargetText();
  toast(uploadTarget ? `上传目标已改为 /${uploadTarget}` : '上传目标已改为根目录');
}

// 按文件数与总字节数分批，避免一次请求塞进整个大文件夹
function makeBatches(items) {
  const batches = [];
  let cur = [], bytes = 0;
  for (const it of items) {
    const sz = it.file.size || 0;
    if (cur.length && (cur.length >= BATCH_MAX_FILES || bytes + sz > BATCH_MAX_BYTES)) {
      batches.push(cur);
      cur = [];
      bytes = 0;
    }
    cur.push(it);
    bytes += sz;
  }
  if (cur.length) batches.push(cur);
  return batches;
}

function uploadBatch(batch, target, onProgress, registerXhr) {
  return new Promise((resolve, reject) => {
    const fd = new FormData();
    fd.append('dir', target);
    for (const it of batch) fd.append('files', it.file, it.rel);
    const xhr = new XMLHttpRequest();
    if (registerXhr) registerXhr(xhr);
    xhr.upload.addEventListener('progress', e => {
      if (e.lengthComputable && onProgress) onProgress(e.loaded);
    });
    xhr.addEventListener('load', () => {
      let data = {};
      try { data = JSON.parse(xhr.responseText); } catch (err) { /* 非 JSON 响应 */ }
      if (xhr.status === 200) resolve(data);
      else {
        const error = new Error(data.error || `上传失败（HTTP ${xhr.status}）`);
        error.retryable = xhr.status === 408 || xhr.status === 503;
        reject(error);
      }
    });
    xhr.addEventListener('error', () => {
      const error = new Error('网络中断');
      error.retryable = true;
      reject(error);
    });
    xhr.addEventListener('abort', () => {
      const error = new Error('已取消');
      error.aborted = true;
      reject(error);
    });
    xhr.open('POST', '/api/upload');
    xhr.timeout = 0;                         // 不限制总时长，由服务端检测连续无数据超时
    xhr.send(fd);
  });
}

function setUploadProgress(pct, text) {
  document.getElementById('progressFill').style.width = pct + '%';
  document.getElementById('uploadText').textContent = text;
}

// 上传控制：取消信号 + 当前请求句柄
const uploadCtl = { cancelled: false, xhr: null };

function cancelUpload() {
  if (!uploading) return;
  uploadCtl.cancelled = true;
  if (uploadCtl.xhr) { try { uploadCtl.xhr.abort(); } catch (e) {} }
  setUploadProgress(0, '正在取消...');
}

// 上传结果面板：成功数 + 失败清单（可展开），失败项支持一键重试
let lastFailedItems = [];
let lastUploadTarget = '';

function showUploadResult(okCount, failed, oversize, target, cancelled) {
  const box = document.getElementById('uploadResult');
  lastFailedItems = failed;
  lastUploadTarget = target;
  if (!failed.length && !oversize.length && !cancelled) {
    box.hidden = true;
    box.innerHTML = '';
    return;
  }
  const parts = [];
  if (okCount) parts.push(`成功 ${okCount} 个`);
  if (cancelled) parts.push('已取消');
  if (oversize.length) parts.push(`${oversize.length} 个超出大小上限`);
  if (failed.length) parts.push(`${failed.length} 个失败`);

  let html = `<div class="ur-head">
      <span class="ur-title">${cancelled ? '🚫 上传已取消' : '⚠️ 上传未全部完成'}</span>
      <span style="color:var(--text-3)">${parts.join(' · ')}${target ? ` → /${escapeHtml(target)}` : ' → 根目录'}</span>
    </div>`;

  if (oversize.length) {
    html += `<div style="margin-top:6px;color:var(--text-2)">超过服务端大小上限的文件已跳过：</div>
      <ul>${oversize.slice(0, 20).map(n => `<li>${escapeHtml(n)}</li>`).join('')}</ul>`;
  }
  if (failed.length) {
    html += `<div style="margin-top:6px;color:var(--text-2)">失败的文件：</div>
      <ul>${failed.slice(0, 50).map(n => `<li>${escapeHtml(n)}</li>`).join('')}</ul>`;
    if (failed.length > 50) html += `<div style="color:var(--text-3)">…另有 ${failed.length - 50} 项未列出</div>`;
  }
  html += `<div class="ur-actions">
      ${failed.length ? '<button class="btn btn-primary btn-sm" onclick="retryFailedUpload()">🔄 重试失败项</button>' : ''}
      <button class="btn btn-ghost btn-sm" onclick="hideUploadResult()">关闭</button>
    </div>`;
  box.innerHTML = html;
  box.hidden = false;
}

function hideUploadResult() {
  const box = document.getElementById('uploadResult');
  box.hidden = true;
  box.innerHTML = '';
  lastFailedItems = [];
}

function retryFailedUpload() {
  if (!lastFailedItems.length) return;
  const names = new Set(lastFailedItems);
  // 失败项以相对路径记录，这里按路径末段与当前目录项匹配后重新排队
  const items = [...fileItemCache].filter(it => names.has(it.rel) || names.has(it.file.name));
  hideUploadResult();
  if (!items.length) { toast('原文件已不在选择中，请重新选择后上传', 'error'); return; }
  uploadTarget = lastUploadTarget;
  updateUploadTargetText();
  uploadItems(items);
}

async function uploadItems(items) {
  if (!items || !items.length) return;
  if (uploading) { toast('已有上传任务，请等待完成', 'error'); return; }
  uploading = true;
  uploadCtl.cancelled = false;
  uploadCtl.xhr = null;
  hideUploadResult();
  fileItemCache = items;
  const target = uploadTarget || '';
  const batches = makeBatches(items);
  const totalBytes = items.reduce((s, x) => s + (x.file.size || 0), 0);
  const bar = document.getElementById('uploadBar');
  bar.style.display = 'block';
  document.getElementById('uploadCancel').disabled = false;
  setUploadProgress(0, `准备上传 ${items.length} 个文件...`);

  let okCount = 0, doneFiles = 0, doneBytes = 0;
  const failed = [], oversize = [];
  let cancelled = false;

  for (let i = 0; i < batches.length; i++) {
    if (uploadCtl.cancelled) { cancelled = true; break; }
    const batch = batches[i];
    const range = `${doneFiles + 1}-${doneFiles + batch.length}`;
    const baseText = `上传中 ${range}/${items.length} 个文件（第 ${i + 1}/${batches.length} 批）`;
    setUploadProgress(totalBytes ? Math.round(doneBytes / totalBytes * 100) : 0, baseText);
    try {
      let data;
      for (let attempt = 0; ; attempt++) {
        if (uploadCtl.cancelled) { cancelled = true; break; }
        try {
          data = await uploadBatch(batch, target, loaded => {
            const pct = totalBytes ? Math.round((doneBytes + loaded) / totalBytes * 100) : 0;
            setUploadProgress(pct, `${baseText} · ${pct}%`);
          }, xhr => { uploadCtl.xhr = xhr; });
          break;
        } catch (error) {
          if (error.aborted) throw error;
          // 仅对单文件网络故障重试，避免多文件批次部分成功后重复发布。
          if (batch.length !== 1 || !error.retryable || attempt >= 2) throw error;
          const wait = (attempt + 1) * 5000;
          setUploadProgress(totalBytes ? Math.round(doneBytes / totalBytes * 100) : 0,
            `${baseText} · 连接中断，${wait / 1000} 秒后重新上传（重试 ${attempt + 1}/2）`);
          // 等待期间可被「取消」立即打断
          await new Promise(resolve => {
            const t = setTimeout(resolve, wait);
            const tick = setInterval(() => {
              if (uploadCtl.cancelled) { clearTimeout(t); clearInterval(tick); resolve(); }
            }, 200);
            setTimeout(() => clearInterval(tick), wait + 50);
          });
          if (uploadCtl.cancelled) { cancelled = true; break; }
        }
      }
      if (cancelled) break;
      okCount += data.count || 0;
      if (data.oversize) oversize.push(...data.oversize);
      if (data.skipped) failed.push(...data.skipped);
    } catch (e) {
      if (e.aborted) { cancelled = true; break; }
      failed.push(...batch.map(x => x.rel));
      if (batches.length === 1) toast(e.message, 'error');
    }
    doneFiles += batch.length;
    doneBytes += batch.reduce((s, x) => s + (x.file.size || 0), 0);
  }

  bar.style.display = 'none';
  uploading = false;
  uploadCtl.xhr = null;
  setUploadProgress(0, '上传中...');

  if (okCount) {
    toast(`已上传 ${okCount} 个文件到 ${target ? '/' + target : '根目录'}`, 'success');
    loadList(currentPath);
  }
  if (cancelled) toast('上传已取消', 'error');
  if (oversize.length) toast(`${oversize.length} 个文件超过大小上限，已跳过`, 'error');
  if (failed.length) toast(`${failed.length} 个文件上传失败`, 'error');
  if (!okCount && !oversize.length && !failed.length && !cancelled) toast('没有可上传的文件', 'error');
  showUploadResult(okCount, failed, oversize, target, cancelled);
}

// ---- 拖拽上传（支持拖文件夹）----
async function itemsFromDataTransfer(dt) {
  const items = dt.items;
  if (!items || !items.length || !items[0].webkitGetAsEntry) {
    return filesToItems(dt.files);   // 浏览器不支持目录遍历时降级为普通文件
  }
  // webkitGetAsEntry 必须同步调用，异步之后 items 会失效
  const entries = [];
  for (const it of items) {
    if (it.kind !== 'file') continue;
    const en = it.webkitGetAsEntry();
    if (en) entries.push(en);
  }
  const out = [];
  for (const en of entries) await walkEntry(en, '', out);
  return out;
}

function walkEntry(entry, prefix, out) {
  return new Promise(resolve => {
    if (entry.isFile) {
      entry.file(f => {
        out.push({ file: f, rel: prefix ? prefix + '/' + f.name : f.name });
        resolve();
      }, () => resolve());
    } else if (entry.isDirectory) {
      const dirPrefix = prefix ? prefix + '/' + entry.name : entry.name;
      const reader = entry.createReader();
      // readEntries 每次最多返回 100 项，必须反复读到空数组为止
      const readMore = () => {
        reader.readEntries(async batch => {
          if (!batch.length) { resolve(); return; }
          for (const e of batch) await walkEntry(e, dirPrefix, out);
          readMore();
        }, () => resolve());
      };
      readMore();
    } else {
      resolve();
    }
  });
}

let dragCounter = 0;
window.addEventListener('dragenter', e => {
  e.preventDefault();
  dragCounter++;
  const dz = document.getElementById('dropZone');
  dz.style.display = 'block';
  dz.textContent = currentView === 'clip'
    ? '松开鼠标即可上传图片到剪切板'
    : '松开鼠标即可上传文件或文件夹';
  setTimeout(() => dz.classList.add('active'), 0);
});
window.addEventListener('dragleave', e => {
  e.preventDefault();
  dragCounter--;
  if (dragCounter <= 0) {
    document.getElementById('dropZone').classList.remove('active');
    setTimeout(() => { if (dragCounter <= 0) document.getElementById('dropZone').style.display = 'none'; }, 100);
  }
});
window.addEventListener('dragover', e => e.preventDefault());
window.addEventListener('drop', async e => {
  e.preventDefault();
  dragCounter = 0;
  document.getElementById('dropZone').classList.remove('active');
  document.getElementById('dropZone').style.display = 'none';
  if (currentView === 'clip') {
    for (const f of e.dataTransfer.files) {
      if (f.type.startsWith('image/')) uploadClipImage(f);
    }
    return;
  }
  const items = await itemsFromDataTransfer(e.dataTransfer);
  if (items.length) uploadItems(items);
});

