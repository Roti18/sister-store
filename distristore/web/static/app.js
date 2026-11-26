/* DistriStore UI. Vanilla JS, satu namespace DS. Semua teks server lewat textContent. */
(function () {
  'use strict';
  var DS = window.DS = {};
  var API = '/api/v1';
  var MAX_UPLOAD = 10 * 1024 * 1024;
  var MAX_LINES = 500;
  var $ = function (id) { return document.getElementById(id); };

  function el(tag, text, cls) {
    var n = document.createElement(tag);
    if (text != null) n.textContent = text;
    if (cls) n.className = cls;
    return n;
  }
  function clear(n) { while (n.firstChild) n.removeChild(n.firstChild); }

  // ---------- util ----------
  DS.util = {
    fmtBytes: function (n) {
      if (n == null) return '-';
      var u = ['B', 'KiB', 'MiB', 'GiB'], i = 0;
      while (n >= 1024 && i < u.length - 1) { n /= 1024; i++; }
      return (i ? n.toFixed(1) : String(n)) + ' ' + u[i];
    },
    sha256Hex: function (buf) {
      if (!window.crypto || !crypto.subtle) return Promise.reject(new Error('crypto.subtle tidak tersedia'));
      return crypto.subtle.digest('SHA-256', buf).then(function (h) {
        return Array.prototype.map.call(new Uint8Array(h), function (b) { return ('0' + b.toString(16)).slice(-2); }).join('');
      });
    },
    // Mengembalikan {res, data, ms}. Lempar Error: .timeout=true bila lewat batas, .status bila HTTP bukan 2xx.
    fetchJson: function (url, opts, timeoutMs) {
      var ctl = new AbortController(), t0 = performance.now();
      var timer = setTimeout(function () { ctl.abort(); }, timeoutMs || 10000);
      opts = Object.assign({}, opts, { signal: ctl.signal });
      return fetch(url, opts).then(function (res) {
        return res.json().catch(function () { return null; }).then(function (data) {
          clearTimeout(timer);
          if (!res.ok) { var e = new Error((data && data.detail) || ('HTTP ' + res.status)); e.status = res.status; e.data = data; throw e; }
          return { res: res, data: data, ms: performance.now() - t0 };
        });
      }, function (err) {
        clearTimeout(timer);
        if (err.name === 'AbortError') { var e = new Error('timeout'); e.timeout = true; throw e; }
        throw err;
      });
    }
  };
  var U = DS.util;

  // ---------- telemetry ----------
  DS.telemetry = {
    poll: function () {
      U.fetchJson(API + '/telemetry', null, 2000).then(function (r) {
        var d = r.data;
        setState($('t-master'), true, 'Online', 'Offline');
        $('t-ping').textContent = r.ms.toFixed(1) + ' ms';
        var nodes = d.nodes || [];
        $('t-nodes').textContent = d.nodes_up + '/' + nodes.length;
        var cs = d.cache || {};
        $('t-cache').textContent = cs.size + '/' + cs.capacity;
        $('t-cache-bar').style.width = (cs.capacity ? Math.min(100, 100 * cs.size / cs.capacity) : 0) + '%';
        setState($('t-mpi'), d.coordinator === 'up', 'up', 'down');
        var box = $('t-chips'); clear(box);
        nodes.forEach(function (n) {
          box.appendChild(el('li', 'node ' + n.id + ' :' + n.port + ' ' + (n.up ? 'up' : 'down'), 'chip ' + (n.up ? 'up' : 'down')));
        });
      }, function () {
        setState($('t-master'), false, 'Online', 'Offline');
        $('t-ping').textContent = '-';
      });
    },
    metrics: function () {
      U.fetchJson(API + '/metrics', null, 2000).then(function (r) {
        var h = r.data.cache && r.data.cache.hit_ratio;
        $('t-hit').textContent = h == null ? '-' : (h * 100).toFixed(1) + '%';
      }, function () { $('t-hit').textContent = '-'; });
    },
    init: function () {
      DS.telemetry.poll(); DS.telemetry.metrics();
      setInterval(DS.telemetry.poll, 2000);
      setInterval(DS.telemetry.metrics, 5000);
    }
  };
  function setState(n, up, upTxt, downTxt) {
    n.textContent = up ? upTxt : downTxt;
    n.className = 'st ' + (up ? 'st-up' : 'st-down');
  }

  // ---------- files ----------
  function card(rows, extra) {
    var c = el('div', null, 'card'), dl = el('dl');
    rows.forEach(function (r) {
      dl.appendChild(el('dt', r[0]));
      var dd = el('dd');
      if (r[1] instanceof Node) dd.appendChild(r[1]); else dd.textContent = r[1] == null ? '-' : String(r[1]);
      dl.appendChild(dd);
    });
    c.appendChild(dl);
    return c;
  }
  function badge(source) {
    var hit = source === 'cache-hit';
    return el('span', hit ? 'CACHE HIT' : 'NETWORK LOOKUP', 'badge' + (hit ? '' : ' net'));
  }
  function nodeText(n) { return n ? n.id + ' / :' + n.port : '-'; }
  function showError(msg) { var p = $('dl-error'); p.textContent = msg; p.hidden = !msg; }

  DS.files = {
    upload: function (e) {
      e.preventDefault();
      var f = $('up-file').files[0], st = $('up-status'), out = $('up-result');
      out.hidden = true;
      if (!f) { st.textContent = 'Pilih berkas dulu.'; return; }
      if (f.size > MAX_UPLOAD) { st.textContent = 'Berkas ' + U.fmtBytes(f.size) + ' melebihi batas 10 MiB.'; return; }
      var fd = new FormData(); fd.append('file', f);
      var xhr = new XMLHttpRequest(), btn = e.target.querySelector('button');
      btn.disabled = true; st.textContent = 'Mengirim 0%…';
      xhr.open('POST', API + '/files');
      xhr.timeout = 30000;
      xhr.upload.onprogress = function (p) { if (p.lengthComputable) st.textContent = 'Mengirim ' + Math.round(100 * p.loaded / p.total) + '%…'; };
      xhr.onload = function () {
        btn.disabled = false;
        var d = null; try { d = JSON.parse(xhr.responseText); } catch (x) { /* bukan JSON */ }
        if (xhr.status !== 200 || !d) {
          st.textContent = xhr.status === 503 ? 'Layanan tidak tersedia' + (d && d.node != null ? ' (node ' + d.node + ' tidak merespons)' : '') + '.' : 'Upload gagal: ' + ((d && d.detail) || 'HTTP ' + xhr.status);
          return;
        }
        st.textContent = 'Berhasil diunggah.';
        out.replaceChildren(card([
          ['file_id', d.file_id], ['key (K)', d.key], ['node pemilik', nodeText(d.node)],
          ['hops', d.hops], ['resolve_source', d.resolve_source], ['resolve_ms', d.resolve_ms]
        ]));
        out.hidden = false;
        $('dl-id').value = d.file_id;
        DS.files.refresh();
      };
      xhr.onerror = function () { btn.disabled = false; st.textContent = 'Tidak bisa terhubung ke Master.'; };
      xhr.ontimeout = function () { btn.disabled = false; st.textContent = 'Upload melewati batas waktu 30 detik.'; };
      xhr.send(fd);
    },

    download: function (e) {
      e.preventDefault();
      var id = $('dl-id').value.trim().toLowerCase(), st = $('dl-status'), out = $('dl-result');
      out.hidden = true; showError('');
      if (!/^[0-9a-f]{40}$/.test(id)) { st.textContent = 'File ID harus 40 karakter hex.'; return; }
      st.textContent = 'Mengunduh…';
      var ctl = new AbortController(), t0 = performance.now();
      var timer = setTimeout(function () { ctl.abort(); }, 10000);
      fetch(API + '/files/' + id, { signal: ctl.signal }).then(function (res) {
        if (!res.ok) {
          return res.json().catch(function () { return null; }).then(function (d) {
            var msg = res.status === 503 ? 'Layanan tidak tersedia' + (d && d.node != null ? ' (node ' + d.node + ' tidak merespons)' : '') + '.'
              : res.status === 404 ? 'Berkas tidak ditemukan.' : 'Gagal (' + res.status + '): ' + ((d && d.detail) || res.statusText);
            throw new Error(msg);
          });
        }
        return res.arrayBuffer().then(function (buf) { return { res: res, buf: buf }; });
      }).then(function (r) {
        clearTimeout(timer);
        var h = function (k) { return r.res.headers.get(k); };
        var name = filenameFrom(h('Content-Disposition')) || id;
        var url = URL.createObjectURL(new Blob([r.buf])), a = document.createElement('a');
        a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
        setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
        var verdict = el('span', 'memeriksa…');
        out.replaceChildren(card([
          ['nama', name], ['sumber', badge(h('X-Resolve-Source'))],
          ['resolve (ms)', h('X-Resolve-Time-Ms')], ['hops', h('X-DHT-Hops')],
          ['node', h('X-Served-By-Node')], ['checksum klien', verdict]
        ]));
        out.hidden = false; st.textContent = 'Selesai (' + (performance.now() - t0).toFixed(0) + ' ms total).';
        var want = (h('X-Checksum-SHA256') || '').toLowerCase();
        U.sha256Hex(r.buf).then(function (got) {
          var ok = got === want;
          verdict.textContent = ok ? 'OK, SHA-256 cocok' : 'GAGAL, SHA-256 tidak cocok';
          verdict.className = ok ? 'verdict-ok' : 'verdict-bad';
        }, function (err) { verdict.textContent = 'tidak bisa diperiksa: ' + err.message; });
      }).catch(function (err) {
        clearTimeout(timer);
        st.textContent = '';
        showError(err.name === 'AbortError' ? 'Permintaan melewati batas waktu 10 detik. Master atau node tidak merespons.' : err.message);
      });
    },

    refresh: function () {
      var body = $('idx-body'), note = $('idx-note');
      note.textContent = 'Memuat…';
      U.fetchJson(API + '/files', null, 10000).then(function (r) {
        var files = r.data.files || [];
        clear(body);
        if (!files.length) {
          var tr = el('tr'), td = el('td', 'Belum ada berkas. Unggah berkas pertama di atas.', 'empty');
          td.colSpan = 5; tr.appendChild(td); body.appendChild(tr);
        }
        files.forEach(function (f) {
          var tr = el('tr'), name = el('td'), idc = el('td'), b = el('button', f.filename, 'link');
          b.type = 'button'; name.appendChild(b);
          idc.appendChild(el('span', f.file_id.slice(0, 8) + ' '));
          var cp = el('button', 'salin', 'btn'); cp.type = 'button'; cp.setAttribute('aria-label', 'Salin file ID ' + f.filename);
          cp.onclick = function (ev) { ev.stopPropagation(); copyText(f.file_id, cp); };
          idc.appendChild(cp);
          tr.appendChild(name); tr.appendChild(idc);
          tr.appendChild(el('td', f.key));
          tr.appendChild(el('td', f.node ? f.node.id + ' / :' + f.node.port : '-'));
          tr.appendChild(el('td', U.fmtBytes(f.size)));
          var pick = function () { $('dl-id').value = f.file_id; $('dl-id').focus(); };
          b.onclick = function (ev) { ev.stopPropagation(); pick(); };
          tr.onclick = pick;
          body.appendChild(tr);
        });
        var failed = r.data.nodes_failed;
        var nf = Array.isArray(failed) ? failed.length : (failed || 0);
        note.textContent = files.length + ' berkas' + (nf ? ' | ' + nf + ' node tidak merespons' : '');
      }, function (err) {
        clear(body);
        var tr = el('tr'), td = el('td', 'Gagal memuat indeks: ' + (err.timeout ? 'timeout' : err.message), 'empty');
        td.colSpan = 5; tr.appendChild(td); body.appendChild(tr);
        note.textContent = '';
      });
    }
  };
  function filenameFrom(cd) {
    if (!cd) return null;
    var m = /filename\*=UTF-8''([^;]+)/i.exec(cd);
    if (m) { try { return decodeURIComponent(m[1]); } catch (x) { /* lanjut */ } }
    m = /filename="?([^";]+)"?/i.exec(cd);
    return m ? m[1] : null;
  }
  function copyText(text, btn) {
    var done = function (ok) { var o = btn.textContent; btn.textContent = ok ? 'tersalin' : 'gagal'; setTimeout(function () { btn.textContent = o; }, 1200); };
    if (navigator.clipboard) navigator.clipboard.writeText(text).then(function () { done(true); }, function () { done(false); });
    else done(false);
  }

  // ---------- jobs ----------
  DS.jobs = {
    timer: null,
    start: function (type) {
      var box = $('job-box'), line = $('job-line');
      clearInterval(DS.jobs.timer);
      box.hidden = false; $('job-bar').value = 0; $('job-result').textContent = '';
      line.textContent = 'Mengirim job…';
      U.fetchJson(API + '/jobs', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ type: type }) }, 10000).then(function (r) {
        var id = r.data.job_id;
        line.textContent = 'Job ' + id + ' (mode ' + r.data.mode + ') berjalan…';
        DS.jobs.timer = setInterval(function () { DS.jobs.check(id); }, 1000);
      }, function (err) {
        line.textContent = err.status === 503 ? 'Layanan tidak tersedia.' : 'Gagal mengirim job: ' + (err.timeout ? 'timeout' : err.message);
      });
    },
    check: function (id) {
      U.fetchJson(API + '/jobs/' + id, null, 5000).then(function (r) {
        var d = r.data;
        $('job-bar').value = Math.round((d.progress || 0) * (d.progress <= 1 ? 100 : 1));
        $('job-line').textContent = 'Job ' + id + ' (mode ' + d.mode + '): ' + d.status;
        if (d.status === 'done' || d.status === 'failed') {
          clearInterval(DS.jobs.timer);
          $('job-result').textContent = d.status === 'failed' ? String(d.error || 'gagal') : JSON.stringify(d.result, null, 2);
        }
      }, function (err) {
        clearInterval(DS.jobs.timer);
        $('job-line').textContent = 'Gagal membaca status job: ' + (err.timeout ? 'timeout' : err.message);
      });
    }
  };

  // ---------- monitor ----------
  var TYPES = ['rpc.call', 'rpc.retry', 'rpc.timeout', 'rpc.duplicate_filtered', 'dht.lookup', 'dht.hop', 'cache.hit', 'cache.miss',
    'cache.evict_lru', 'cache.lease_expired', 'cache.invalidate_node', 'node.down', 'node.up', 'file.stored', 'file.retrieved',
    'job.submitted', 'job.dispatched_mpi', 'job.local', 'job.progress', 'job.done', 'job.failed'];
  DS.monitor = {
    es: null, paused: false, queue: [], stick: true, lastSeq: -1, retry: 1000,
    init: function () {
      var view = $('mon-view');
      view.addEventListener('scroll', function () { DS.monitor.stick = view.scrollTop + view.clientHeight >= view.scrollHeight - 8; });
      $('mon-pause').onclick = function () {
        var m = DS.monitor; m.paused = !m.paused;
        this.setAttribute('aria-pressed', String(m.paused)); this.textContent = m.paused ? 'Resume' : 'Pause';
        if (!m.paused) { m.queue.splice(0).forEach(m.render); }
      };
      $('mon-clear').onclick = function () { clear(view); DS.monitor.queue = []; };
      Array.prototype.forEach.call(document.querySelectorAll('[data-fam]'), function (c) {
        c.onchange = function () { view.classList.toggle('hide-' + c.dataset.fam, !c.checked); };
      });
      DS.monitor.connect();
    },
    connect: function () {
      var m = DS.monitor;
      if (m.es) m.es.close();
      var es = m.es = new EventSource(API + '/events');
      var handler = function (msg) { try { m.push(JSON.parse(msg.data)); } catch (x) { /* abaikan frame rusak */ } };
      es.onmessage = handler;
      TYPES.forEach(function (t) { es.addEventListener(t, handler); });
      es.onopen = function () { m.retry = 1000; setState($('mon-state'), true, 'stream tersambung', 'stream terputus'); };
      es.onerror = function () {
        setState($('mon-state'), false, 'stream tersambung', 'stream terputus');
        es.close();
        setTimeout(m.connect, m.retry);
        m.retry = Math.min(5000, m.retry + 1000);
      };
    },
    push: function (ev) {
      var m = DS.monitor;
      if (typeof ev.seq === 'number') { if (ev.seq <= m.lastSeq) return; m.lastSeq = ev.seq; }
      if (m.paused) { m.queue.push(ev); if (m.queue.length > MAX_LINES) m.queue.shift(); } else m.render(ev);
    },
    render: function (ev) {
      var m = DS.monitor, view = $('mon-view'), type = String(ev.type || ''), fam = type.split('.')[0];
      var cls = 'ev ev-' + fam;
      if (type === 'node.down' || type === 'rpc.timeout' || type === 'job.failed') cls += ' ev-bad';
      else if (type === 'cache.lease_expired' || type === 'cache.evict_lru' || type === 'rpc.retry') cls += ' ev-warn';
      if (type === 'rpc.duplicate_filtered') cls += ' ev-dup';
      var row = el('div', null, cls), d = new Date(ev.ts);
      var ts = isNaN(d) ? String(ev.ts || '') : d.toTimeString().slice(0, 8) + '.' + ('00' + d.getMilliseconds()).slice(-3);
      row.appendChild(el('span', ts, 'ts'));
      row.appendChild(el('span', '[' + type + ']', 'ty'));
      row.appendChild(el('span', ev.msg || '', 'msg'));
      view.appendChild(row);
      while (view.childNodes.length > MAX_LINES) view.removeChild(view.firstChild);
      if (m.stick) view.scrollTop = view.scrollHeight;
    }
  };

  // ---------- init ----------
  DS.init = function () {
    $('up-form').addEventListener('submit', DS.files.upload);
    $('dl-form').addEventListener('submit', DS.files.download);
    $('idx-refresh').addEventListener('click', DS.files.refresh);
    Array.prototype.forEach.call(document.querySelectorAll('[data-job]'), function (b) {
      b.addEventListener('click', function () { DS.jobs.start(b.dataset.job); });
    });
    DS.telemetry.init(); DS.files.refresh(); DS.monitor.init();
  };
  DS.init();
})();
