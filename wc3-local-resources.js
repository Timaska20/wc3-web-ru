'use strict';

// Store the user's prepared mirror only in the browser's local IndexedDB.
// No resource file is sent to the host or included in the deployed client.
(function () {
  // GitHub Pages projects share an origin, so isolate storage by site path.
  const DB_NAME = 'wc3-local-resources:' + new URL('./', location.href).pathname;
  const DB_VERSION = 1;
  const BATCH_SIZE = 32;
  const folder = document.getElementById('resource-folder');
  const choose = document.getElementById('resource-choose');
  const start = document.getElementById('resource-start');
  const clear = document.getElementById('resource-clear');
  const status = document.getElementById('resource-status');
  const progress = document.getElementById('resource-progress');
  const panel = document.getElementById('resources');
  let db;
  let ready = false;
  let stored = false;
  let busy = false;
  const blobUrls = new Map();
  const dataBase = new URL('gamedata/', location.href);

  function setStatus(message) { status.textContent = message; }
  function setButtons() {
    choose.disabled = busy || !db;
    start.disabled = busy || !ready;
    clear.disabled = busy || !db || !stored;
  }
  function openDatabase() {
    return new Promise((resolve, reject) => {
      const request = indexedDB.open(DB_NAME, DB_VERSION);
      request.onupgradeneeded = () => {
        if (!request.result.objectStoreNames.contains('files')) request.result.createObjectStore('files');
        if (!request.result.objectStoreNames.contains('meta')) request.result.createObjectStore('meta');
      };
      request.onsuccess = () => resolve(request.result);
      request.onerror = () => reject(request.error);
    });
  }
  function transaction(stores, mode, work) {
    return new Promise((resolve, reject) => {
      const tx = db.transaction(stores, mode);
      tx.oncomplete = () => resolve();
      tx.onerror = () => reject(tx.error || new Error('Ошибка хранилища'));
      tx.onabort = () => reject(tx.error || new Error('Операция прервана'));
      try { work(tx); } catch (error) { tx.abort(); reject(error); }
    });
  }
  function readMeta(key) {
    return new Promise((resolve, reject) => {
      const req = db.transaction('meta', 'readonly').objectStore('meta').get(key);
      req.onsuccess = () => resolve(req.result);
      req.onerror = () => reject(req.error);
    });
  }
  async function resetStorage() {
    await transaction(['files', 'meta'], 'readwrite', tx => {
      tx.objectStore('files').clear();
      tx.objectStore('meta').clear();
    });
    ready = false;
    stored = false;
  }
  function fileKey(file) {
    const parts = file.webkitRelativePath.split('/');
    if (parts.length < 2) return null;
    parts.shift(); // The selected directory name is not part of the mirror.
    if (parts.some(part => !part || part === '.' || part === '..' || part.includes('\\'))) return null;
    if (parts[0].toLowerCase() === '.stage') return null;
    return parts.join('/').toLowerCase();
  }
  function indexStoredFiles() {
    // Blob URLs retain lazy browser-managed blob references.  The contents are
    // not read into JS arrays up front; the game fetches each file as needed.
    return new Promise((resolve, reject) => {
      const tx = db.transaction('files', 'readonly');
      const request = tx.objectStore('files').openCursor();
      let count = 0;
      request.onsuccess = () => {
        const cursor = request.result;
        if (!cursor) return;
        if (!(cursor.value instanceof Blob)) { tx.abort(); reject(new Error('Повреждён локальный ресурс: ' + cursor.key)); return; }
        blobUrls.set(cursor.key, URL.createObjectURL(cursor.value));
        count++;
        if (count % 250 === 0) setStatus(`Подготовка файлов: ${count}…`);
        cursor.continue();
      };
      request.onerror = () => reject(request.error);
      tx.oncomplete = () => resolve(count);
      tx.onabort = () => reject(tx.error || new Error('Ошибка чтения ресурсов'));
    });
  }
  function localUrl(url) {
    const parsed = new URL(String(url), location.href);
    if (parsed.origin !== dataBase.origin || !parsed.pathname.startsWith(dataBase.pathname)) return undefined;
    let path;
    try { path = decodeURIComponent(parsed.pathname.slice(dataBase.pathname.length)).toLowerCase(); }
    catch (_) { return null; }
    return blobUrls.get(path) || null;
  }
  function installLocalTransport() {
    const originalOpen = XMLHttpRequest.prototype.open;
    const originalSend = XMLHttpRequest.prototype.send;
    const emptyBlob = URL.createObjectURL(new Blob());
    const missing = Symbol('wc3Missing');
    XMLHttpRequest.prototype.open = function (method, url, ...args) {
      // Missing resources must look like 404, without leaking paths to the
      // network. The engine relies on 404 to try .dds and other fallbacks.
      delete this.status;
      delete this.responseText;
      delete this.readyState;
      const resolved = localUrl(url);
      this[missing] = resolved === null;
      this._wc3Async = args.length === 0 || args[0] !== false;
      return originalOpen.call(this, method, resolved === null ? emptyBlob : (resolved === undefined ? url : resolved), ...args);
    };
    XMLHttpRequest.prototype.send = function (...args) {
      if (!this[missing]) return originalSend.apply(this, args);
      Object.defineProperties(this, {
        status: { configurable: true, value: 404 },
        responseText: { configurable: true, value: '' },
        readyState: { configurable: true, value: 4 },
      });
      if (this._wc3Async) queueMicrotask(() => {
        this.dispatchEvent(new Event('readystatechange'));
        this.dispatchEvent(new Event('load'));
        this.dispatchEvent(new Event('loadend'));
      });
    };
    const originalFetch = window.fetch;
    window.fetch = function (input, init) {
      if (typeof input === 'string' || input instanceof URL) {
        const resolved = localUrl(input);
        if (resolved === null) return Promise.resolve(new Response('Not found', { status: 404 }));
        if (resolved !== undefined) return originalFetch.call(this, resolved, init);
      }
      return originalFetch.call(this, input, init);
    };
  }

  choose.addEventListener('click', () => folder.click());
  folder.addEventListener('change', async () => {
    if (!folder.files || !folder.files.length) return;
    const files = [];
    const seen = new Set();
    let size = 0;
    try {
      for (const file of folder.files) {
        const key = fileKey(file);
        if (key === null) continue;
        if (seen.has(key)) throw new Error('Повторяющийся путь в папке: ' + key);
        seen.add(key);
        files.push({ key, file });
        size += file.size;
      }
      // A valid prepared mirror contains this index; a raw game installation does not.
      if (!seen.has('b64.index.txt')) throw new Error('Это не подготовленная папка ресурсов: отсутствует b64.index.txt.');
      if (ready && !window.confirm('Заменить ранее импортированные ресурсы? Предыдущая копия будет удалена из браузера.')) return;
      if (navigator.storage && navigator.storage.estimate) {
        const estimate = await navigator.storage.estimate();
        if (!ready && estimate.quota && estimate.usage != null && estimate.quota - estimate.usage < size) {
          throw new Error('В хранилище браузера недостаточно места для выбранных файлов.');
        }
      }
      busy = true;
      setButtons();
      progress.hidden = false;
      progress.max = files.length;
      progress.value = 0;
      setStatus('Очищаем предыдущее хранилище…');
      await resetStorage();
      await transaction('meta', 'readwrite', tx => tx.objectStore('meta').put(true, 'importing'));
      stored = true;
      if (navigator.storage && navigator.storage.persist) await navigator.storage.persist().catch(() => false);
      for (let i = 0; i < files.length; i += BATCH_SIZE) {
        const batch = files.slice(i, i + BATCH_SIZE);
        await transaction('files', 'readwrite', tx => {
          const store = tx.objectStore('files');
          for (const entry of batch) store.put(entry.file, entry.key);
        });
        progress.value = Math.min(i + batch.length, files.length);
        setStatus(`Копирование в браузер: ${progress.value} из ${files.length} файлов…`);
      }
      await transaction('meta', 'readwrite', tx => {
        const meta = tx.objectStore('meta');
        meta.put({ count: files.length, size }, 'ready');
        meta.delete('importing');
      });
      ready = true;
      progress.hidden = true;
      setStatus(`Готово: ${files.length} файлов. Можно начать игру.`);
    } catch (error) {
      progress.hidden = true;
      if (busy) ready = false; // A partially imported mirror must never be used.
      setStatus('Не удалось импортировать ресурсы: ' + (error.message || error));
    } finally {
      busy = false;
      folder.value = '';
      setButtons();
    }
  });
  clear.addEventListener('click', async () => {
    if (!window.confirm('Удалить импортированные ресурсы из хранилища браузера? Исходная папка на компьютере сохранится.')) return;
    busy = true;
    setButtons();
    try { await resetStorage(); setStatus('Ресурсы удалены из браузера. Выберите папку для новой установки.'); }
    catch (error) { setStatus('Не удалось удалить ресурсы: ' + (error.message || error)); }
    finally { busy = false; setButtons(); }
  });
  start.addEventListener('click', async () => {
    if (!ready || busy) return;
    busy = true;
    setButtons();
    try {
      setStatus('Подготовка локальных файлов…');
      await indexStoredFiles();
      installLocalTransport();
      panel.hidden = true;
      window.wc3StartEngine();
    } catch (error) {
      for (const url of blobUrls.values()) URL.revokeObjectURL(url);
      blobUrls.clear();
      busy = false;
      setButtons();
      setStatus('Не удалось прочитать ресурсы: ' + (error.message || error));
    }
  });

  (async () => {
    if (!window.isSecureContext || !('indexedDB' in window) || !('webkitdirectory' in folder)) {
      throw new Error('Нужен браузер с поддержкой выбора папки. Откройте сайт по HTTPS в Chrome или Edge.');
    }
    db = await openDatabase();
    db.onversionchange = () => db.close();
    const meta = await readMeta('ready');
    const interrupted = await readMeta('importing');
    ready = !!(meta && meta.count);
    stored = ready || !!interrupted;
    setStatus(ready ? `Ресурсы готовы: ${meta.count} файлов. Можно начать игру.` :
      interrupted ? 'Предыдущий импорт не завершён. Выберите папку снова или удалите его остатки.' :
        'Выберите подготовленную папку ресурсов.');
    setButtons();
  })().catch(error => {
    setStatus('Не удалось подготовить игру: ' + (error.message || error));
    busy = true;
    setButtons();
  });
})();
