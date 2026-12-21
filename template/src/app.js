/* Local AI Wrapped 2026 renderer. One canvas, one design, any agent.
   Draws only from wrapped.json fields and fixed copy. Loads nothing from the network. */
(function () {
  'use strict';

  var C = {
    bg: '#0C0F0E', track: '#161B1A', ink: '#ECF1EE', dim: '#8C9895',
    acqua: '#18E3C1', acquaDim: 'rgba(24,227,193,0.45)', grey: '#5C6865', swamp: '#305048'
  };
  var FORMATS = { '9x16': [1080, 1920], '4x5': [1080, 1350], '1x1': [1080, 1080] };
  var TOOL_NAMES = { opencode: 'OpenCode', codex: 'Codex', 'claude-code': 'Claude Code', ollama: 'Ollama', 'lm-studio': 'LM Studio' };
  var MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
    'September', 'October', 'November', 'December'];
  var PERSONA = {
    'fabric-builder': ['Fabric Builder', 'You built on QVAC Fabric engines.'],
    'token-keeper': ['Token Keeper', 'Over a million tokens never left your machine.'],
    'local-native': ['Local Native', 'Your AI runs on your own hardware.'],
    'family-loyalist': ['Loyalist', 'You know which models you like.'],
    'runtime-hopper': ['Runtime Hopper', 'You run models wherever they run best.'],
    'night-runner': ['Night Runner', 'Your local AI comes alive after dark.'],
    'model-collector': ['Model Collector', 'You keep a whole model library on disk.'],
    'local-curious': ['Local Curious', 'Your local AI story starts here.']
  };
  // Title and line for the end card. Two personas name what they found: a family, a runtime count.
  function personaOf(d) {
    var p = PERSONA[d.persona], f = d.models.families[0];
    if (d.persona === 'family-loyalist' && f) return [f.name + ' Loyalist', 'Most of your models are ' + f.name + '.'];
    if (d.persona === 'runtime-hopper' && d.models.runtimes.length >= 3) return [p[0], 'You run models on ' + d.models.runtimes.length + ' runtimes.'];
    if (d.persona === 'family-loyalist') return PERSONA['local-curious'];
    return p;
  }
  var REPO = 'github.com/tetherto/qvac-examples';
  var ENGINES = ['LLM', 'Speech and audio', 'Image and video', 'Translation', 'OCR', 'Embeddings', 'Vision'];
  var NAME_RX = /^[A-Za-z0-9\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff][A-Za-z0-9\u00c0-\u00d6\u00d8-\u00f6\u00f8-\u00ff ._'+-]{0,23}$/;
  var SLIDE = 4.0;                 // seconds each stat card stays on screen
  var M = 72;                      // side margin
  var CW = 1080 - 2 * M;           // content width

  // ---------- data ----------
  function num(x) { return (typeof x === 'number' && isFinite(x) && x >= 0) ? x : 0; }
  function obj(x) { return (x && typeof x === 'object' && !Array.isArray(x)) ? x : {}; }
  function arr(x) { return Array.isArray(x) ? x : []; }

  function cleanName(s) { s = typeof s === 'string' ? s.trim() : ''; return (s && NAME_RX.test(s)) ? s : null; }

  function normalize(raw) {
    if (!raw || raw.schema !== 'local-ai-wrapped/2') return null;
    var lm = obj(raw.local_models), li = obj(raw.local_inference), kl = obj(raw.kept_local), rh = obj(raw.rhythm);
    var weekly = arr(rh.weekly).slice(0, 53).map(function (v) { return Math.min(7, num(v)); });
    while (weekly.length < 53) weekly.push(0);
    return {
      year: 2026,
      name: null,  // typed in the page or passed on the command line; never part of wrapped.json
      persona: PERSONA[raw.persona] ? raw.persona : 'local-curious',
      models: { on: lm.measured === true, count: num(lm.count), gb: num(lm.gb),
        families: arr(lm.families).filter(function (f) { return f && typeof f.name === 'string' && f.name.length < 24; }).slice(0, 3)
          .map(function (f) { return { name: f.name, count: num(f.count) }; }),
        runtimes: arr(lm.runtimes).filter(function (s) { return typeof s === 'string' && s.length < 24; }).slice(0, 7) },
      local: { on: li.measured === true, sessions: num(li.sessions), requests: num(li.requests), tokens: num(li.tokens),
        tools: arr(li.tools).filter(function (t) { return TOOL_NAMES[t]; }).map(function (t) { return TOOL_NAMES[t]; }) },
      kept: { on: kl.measured === true, tokens: num(kl.tokens) },
      qvac: (function (q) {
        q = obj(q);
        return { on: q.measured === true, projects: num(q.projects), fabric: q.fabric === true, cli: q.cli === true,
          engines: arr(q.engines).filter(function (e) { return ENGINES.indexOf(e) >= 0; }) };
      })(raw.qvac),
      rhythm: { on: rh.measured === true, days: num(rh.active_days), streak: num(rh.longest_streak),
        peak: (typeof rh.peak_hour === 'number') ? rh.peak_hour : null,
        month: (typeof rh.busiest_month === 'number' && rh.busiest_month >= 1 && rh.busiest_month <= 12) ? rh.busiest_month : null,
        weekly: weekly }
    };
  }

  function plan(d) {
    var s = [{ id: 'intro', dur: 3.0 }];
    if (d.models.on && d.models.count > 0) s.push({ id: 'models', dur: SLIDE });
    if (d.models.on && d.models.families.length > 0) s.push({ id: 'families', dur: SLIDE });
    if (localStat(d)) s.push({ id: 'local', dur: SLIDE });
    if (d.qvac.on && (d.qvac.projects > 0 || d.qvac.engines.length > 0)) s.push({ id: 'qvac', dur: SLIDE });
    if (d.rhythm.on && d.rhythm.days > 0) s.push({ id: 'rhythm', dur: SLIDE });
    s.push({ id: 'outro', dur: 5.0 });
    var t = 0;
    s.forEach(function (x) { x.start = t; t += x.dur; });
    return { scenes: s, total: t };
  }

  function localStat(d) {
    if (d.kept.on && d.kept.tokens > 0) return { value: d.kept.tokens, label: 'tokens processed on your own hardware', kind: 'tokens' };
    if (d.local.on && d.local.requests > 0) return { value: d.local.requests, label: 'requests answered by local models', kind: 'requests' };
    if (d.local.on && d.local.sessions > 0) return { value: d.local.sessions, label: 'AI sessions on a local model', kind: 'sessions' };
    return null;
  }

  // ---------- helpers ----------
  function hash(n) { var x = Math.sin(n * 12.9898 + 78.233) * 43758.5453; return x - Math.floor(x); }
  function clamp01(x) { return x < 0 ? 0 : x > 1 ? 1 : x; }
  function ease(x) { x = clamp01(x); return 1 - Math.pow(1 - x, 3); }
  function fmt(n) {
    n = Math.round(n);
    if (n >= 1e9) return (n / 1e9).toFixed(n >= 1e10 ? 0 : 1).replace(/\.0$/, '') + 'B';
    if (n >= 1e6) return (n / 1e6).toFixed(n >= 1e7 ? 0 : 1).replace(/\.0$/, '') + 'M';
    if (n >= 1e5) return Math.round(n / 1e3) + 'K';
    return n.toLocaleString('en-US');
  }
  function fmtGB(g) { return g >= 100 ? Math.round(g).toLocaleString('en-US') : (Math.round(g * 10) / 10).toString(); }
  function bytesLabel(tokens) {
    var b = tokens * 4;
    if (b >= 1e9) return (b / 1e9).toFixed(1) + ' GB';
    if (b >= 1e6) return (b / 1e6).toFixed(1) + ' MB';
    return Math.max(1, Math.round(b / 1e3)) + ' KB';
  }
  function plural(n, one, many) { return n === 1 ? one : many; }
  function possessive(name) { return /s$/i.test(name) ? name + "'" : name + "'s"; }
  function joinList(a) { return a.length < 2 ? a.join('') : a.slice(0, -1).join(', ') + ' and ' + a[a.length - 1]; }

  function font(w, px) { return w + ' ' + Math.round(px) + 'px Geist, system-ui, sans-serif'; }
  function text(ctx, s, x, y, w, px, color, align) {
    ctx.font = font(w, px); ctx.fillStyle = color; ctx.textAlign = align || 'left'; ctx.fillText(s, x, y);
  }
  function fitPx(ctx, s, w, px, maxW) {
    ctx.font = font(w, px);
    var m = ctx.measureText(s).width;
    return m > maxW ? px * maxW / m : px;
  }
  function spaced(ctx, s, x, y, px, color, spacing, align) {
    ctx.font = font(500, px); ctx.fillStyle = color; ctx.textAlign = 'left';
    var total = 0, i;
    for (i = 0; i < s.length; i++) total += ctx.measureText(s[i]).width + (i < s.length - 1 ? spacing : 0);
    var cx = align === 'right' ? x - total : align === 'center' ? x - total / 2 : x;
    for (i = 0; i < s.length; i++) { ctx.fillText(s[i], cx, y); cx += ctx.measureText(s[i]).width + spacing; }
  }
  function rrect(ctx, x, y, w, h, r) {
    r = Math.min(r, h / 2, w / 2);
    ctx.beginPath(); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r); ctx.arcTo(x + w, y + h, x, y + h, r);
    ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath();
  }
  function wrapWords(ctx, s, w, px, maxW) {
    ctx.font = font(w, px);
    var words = s.split(' '), lines = [], cur = '';
    words.forEach(function (wd) {
      var t = cur ? cur + ' ' + wd : wd;
      if (ctx.measureText(t).width > maxW && cur) { lines.push(cur); cur = wd; } else cur = t;
    });
    if (cur) lines.push(cur);
    return lines;
  }

  // Seeded noise for film grain (brand constant), generated once.
  var grain = null;
  function grainCanvas() {
    if (grain) return grain;
    grain = document.createElement('canvas'); grain.width = grain.height = 256;
    var g = grain.getContext('2d'), img = g.createImageData(256, 256), s = 1234567;
    for (var i = 0; i < img.data.length; i += 4) {
      s = (s * 1103515245 + 12345) & 0x7fffffff;
      var v = s % 255; img.data[i] = img.data[i + 1] = img.data[i + 2] = v; img.data[i + 3] = 255;
    }
    g.putImageData(img, 0, 0);
    return grain;
  }

  // ---------- scene layout ----------
  // Each scene returns blocks {h, draw(y, s, a)}; heights shrink to fit square formats.
  function place(ctx, blocks, top, bottom, lt, exitA) {
    var gap = 0, total = 0, gaps = 0;
    blocks.forEach(function (b) { total += b.h + (b.gap || 0); gaps += (b.gap || 0); });
    var avail = bottom - top, s = Math.min(1, avail / total);
    // Tall formats: spend part of the spare room on air between groups, not on empty bands.
    var gs = gaps > 0 && avail > total ? Math.min(1.7, 1 + (avail - total) / (gaps * 4)) : 1;
    total += gaps * (gs - 1);
    var y = top + (avail - total * s) / 2;
    blocks.forEach(function (b, i) {
      y += (b.gap || 0) * s * gs;
      var p = ease((lt - (b.delay != null ? b.delay : 0.12 + i * 0.09)) / 0.42);
      ctx.save();
      ctx.globalAlpha = p * exitA;
      ctx.translate(0, (1 - p) * 28);
      b.draw(y, s, lt);
      ctx.restore();
      y += b.h * s;
    });
    return gap;
  }

  function eyebrow(ctx, label) {
    return { h: 34, draw: function (y, s) { spaced(ctx, label, M, y + 26 * s, 28 * s, C.acqua, 5); } };
  }
  function bigNumber(ctx, value, fmtFn, color) {
    return {
      h: 250, gap: 20, draw: function (y, s, lt) {
        var p = ease((lt - 0.2) / 1.0);
        var str = fmtFn(value * p);
        var px = fitPx(ctx, fmtFn(value), 500, 270 * s, CW);
        text(ctx, str, M - 6 * s, y + 214 * s, 500, px, color || C.acqua);
      }
    };
  }
  function line(ctx, str, px, color, w, gap, h) {
    return { h: h || px * 1.25, gap: gap || 0, draw: function (y, s) {
      var size = fitPx(ctx, str, w || 500, px * s, CW);
      text(ctx, str, M, y + size * 0.95, w || 500, size, color);
    } };
  }
  function chips(ctx, items, gap) {
    return { h: 64, gap: gap || 32, draw: function (y, s) {
      var x = M, px = 28 * s, hh = 56 * s;
      items.forEach(function (it) {
        ctx.font = font(500, px);
        var w = ctx.measureText(it).width + 48;
        if (x + w > M + CW) return;
        rrect(ctx, x, y, w, hh, 12); ctx.fillStyle = C.track; ctx.fill();
        ctx.strokeStyle = 'rgba(236,241,238,0.12)'; ctx.lineWidth = 2; ctx.stroke();
        text(ctx, it, x + 24, y + hh / 2 + px * 0.36, 500, px, C.ink);
        x += w + 12;
      });
    } };
  }

  function scIntro(ctx, d, H) {
    var who = d.name ? possessive(d.name) + ' 2026' : 'Your 2026';
    return [
      eyebrow(ctx, who.toUpperCase() + ' IN'),
      { h: 360, gap: 24, draw: function (y, s) {
        var px = 172 * s;
        text(ctx, 'Local AI', M - 6, y + px * 0.92, 500, px, C.ink);
        text(ctx, 'Wrapped', M - 6, y + px * 0.92 + px * 1.02, 500, px, C.acqua);
      } },
      line(ctx, 'What ran on your own machine this year.', 40, C.dim, 400, 28)
    ];
  }

  function scModels(ctx, d) {
    var gb = d.models.gb, unit = 1;
    while (Math.ceil(gb / unit) > 480) unit *= 10;
    var n = Math.max(1, Math.ceil(gb / unit));
    var cols = Math.max(24, Math.ceil(n / 7)), cell = CW / cols, rows = Math.ceil(n / cols);
    var blocks = [
      eyebrow(ctx, 'ON YOUR MACHINE'),
      bigNumber(ctx, d.models.count, fmt),
      line(ctx, d.models.count === 1 ? 'local model' : 'local models', 56, C.ink, 500, 0),
      line(ctx, fmtGB(gb) + ' GB of weights on disk', 38, C.dim, 400, 16),
      { h: rows * cell, gap: 40, draw: function (y, s, lt) {
        var p = ease((lt - 0.3) / 1.1), shown = Math.round(n * p), c = cell * s;
        for (var i = 0; i < n; i++) {
          var x = M + (i % cols) * cell, yy = y + Math.floor(i / cols) * c;
          rrect(ctx, x, yy, cell - Math.max(3, cell * 0.16), c - Math.max(3, c * 0.16), Math.min(6, cell * 0.18));
          ctx.fillStyle = i < shown ? C.acqua : C.track; ctx.fill();
        }
      } },
      line(ctx, '1 square = ' + unit + ' GB', 26, C.dim, 400, 14)
    ];
    if (d.models.runtimes.length) blocks.push(chips(ctx, d.models.runtimes, 36));
    return blocks;
  }

  function scFamilies(ctx, d) {
    var fams = d.models.families, top = fams[0], total = Math.max(1, d.models.count);
    var share = Math.min(1, top.count / total);
    var blocks = [
      eyebrow(ctx, 'YOUR TOP FAMILIES'),
      { h: 240, gap: 20, draw: function (y, s) {
        text(ctx, '#1', M, y + 40 * s, 500, 40 * s, C.dim);
        var px = fitPx(ctx, top.name, 500, 176 * s, CW);
        text(ctx, top.name, M - 6 * s, y + 56 * s + px * 0.92, 500, px, C.acqua);
      } },
      line(ctx, fmt(top.count) + ' ' + plural(top.count, 'model', 'models') + ', ' + Math.round(share * 100) + '% of your library', 38, C.ink, 400, 8),
      { h: 40, gap: 20, draw: function (y, s, lt) {
        var p = ease((lt - 0.3) / 1.0), bh = 22 * s;
        rrect(ctx, M, y + 8 * s, CW, bh, bh / 2); ctx.fillStyle = C.track; ctx.fill();
        var bw = CW * share * p;
        if (bw > 0) { rrect(ctx, M, y + 8 * s, Math.max(bw, bh), bh, bh / 2); ctx.fillStyle = C.acqua; ctx.fill(); }
      } }
    ];
    fams.slice(1).forEach(function (f, i) {
      blocks.push({ h: 112, gap: i === 0 ? 56 : 0, draw: function (y, s) {
        ctx.fillStyle = 'rgba(236,241,238,0.08)'; ctx.fillRect(M, y, CW, 2);
        text(ctx, '#' + (i + 2), M, y + 74 * s, 500, 40 * s, C.dim);
        var right = fmt(f.count) + ' ' + plural(f.count, 'model', 'models');
        ctx.font = font(400, 34 * s);
        var rw = ctx.measureText(right).width;
        text(ctx, f.name, M + 96 * s, y + 76 * s, 500, fitPx(ctx, f.name, 500, 64 * s, CW - 96 * s - rw - 32 * s), C.ink);
        text(ctx, right, M + CW, y + 74 * s, 400, 34 * s, C.dim, 'right');
      } });
    });
    return blocks;
  }

  function scLocal(ctx, d) {
    var st = localStat(d);
    var blocks = [eyebrow(ctx, 'KEPT LOCAL'), bigNumber(ctx, st.value, fmt), line(ctx, st.label, 46, C.ink, 500, 0, 64)];
    blocks.push({ h: 300, gap: 40, draw: function (y, s, lt) {
      var h = 280 * s, w = CW;
      rrect(ctx, M, y, w, h, 24); ctx.strokeStyle = 'rgba(24,227,193,0.55)'; ctx.lineWidth = 3; ctx.stroke();
      spaced(ctx, 'THIS MACHINE', M + 28, y + 48, 22, C.dim, 4);
      var count = Math.min(140, 24 + Math.round(Math.log10(st.value + 1) * 24));
      for (var i = 0; i < count; i++) {
        var sx = hash(i * 3 + 1), sy = hash(i * 3 + 2);
        var vx = (0.05 + hash(i * 3 + 3) * 0.12) * (i % 2 ? 1 : -1) + 2, vy = (0.04 + hash(i * 5 + 7) * 0.1) * (i % 3 ? 1 : -1) + 2;
        var px = (sx + vx * lt) % 2, py = (sy + vy * lt) % 2;
        px = px > 1 ? 2 - px : px; py = py > 1 ? 2 - py : py;
        var on = (i / count) < ease((lt - 0.2) / 1.0);
        ctx.fillStyle = on ? C.acqua : C.track;
        rrect(ctx, M + 28 + px * (w - 68), y + 72 + py * (h - 108), 12, 12, 3); ctx.fill();
      }
    } });
    if (st.kind === 'tokens') {
      blocks.push(line(ctx, 'About ' + bytesLabel(st.value) + ' of text processed without leaving this machine', 34, C.dim, 400, 8));
      blocks.push(line(ctx, 'Estimate: 4 bytes per token', 26, C.dim, 400, 4));
    } else if (d.local.sessions > 0 && st.kind !== 'sessions') {
      blocks.push(line(ctx, fmt(d.local.sessions) + ' ' + plural(d.local.sessions, 'session', 'sessions') + ' on a local model', 34, C.dim, 400, 8));
    }
    if (d.local.tools.length) blocks.push(line(ctx, 'Via ' + joinList(d.local.tools), 30, C.dim, 400, 8));
    return blocks;
  }

  function scQvac(ctx, d) {
    var q = d.qvac, used = {};
    q.engines.forEach(function (e) { used[e] = true; });
    var big = q.projects > 0 ? q.projects : q.engines.length;
    var label = q.projects > 0 ? (q.projects === 1 ? 'project on the QVAC SDK' : 'projects on the QVAC SDK')
      : (q.engines.length === 1 ? 'QVAC Fabric engine installed' : 'QVAC Fabric engines installed');
    var blocks = [eyebrow(ctx, 'BUILT ON QVAC'), bigNumber(ctx, big, fmt), line(ctx, label, 52, C.ink, 500, 0)];
    var sub = q.fabric ? 'Running on ' + q.engines.length + ' of ' + ENGINES.length + ' QVAC Fabric engines'
      : (q.cli ? 'With the QVAC CLI' : '');
    if (sub) blocks.push(line(ctx, sub, 36, C.dim, 400, 16));
    var rows = Math.ceil(ENGINES.length / 2);
    blocks.push({ h: rows * 84, gap: 40, draw: function (y, s, lt) {
      var cw = (CW - 16) / 2, ch = 68 * s, step = 84 * s;
      ENGINES.forEach(function (e, i) {
        var x = M + (i % 2) * (cw + 16), yy = y + Math.floor(i / 2) * step;
        var on = used[e] && ease((lt - 0.35 - i * 0.08) / 0.4) > 0.5;
        rrect(ctx, x, yy, cw, ch, 12);
        ctx.fillStyle = on ? 'rgba(24,227,193,0.10)' : C.track; ctx.fill();
        ctx.strokeStyle = on ? C.acqua : 'rgba(236,241,238,0.10)'; ctx.lineWidth = 2; ctx.stroke();
        rrect(ctx, x + 24 * s, yy + ch / 2 - 7 * s, 14 * s, 14 * s, 4); ctx.fillStyle = on ? C.acqua : C.grey; ctx.fill();
        text(ctx, e, x + 54 * s, yy + ch / 2 + 11 * s, 500, 30 * s, on ? C.ink : C.dim);
      });
    } });
    return blocks;
  }

  function scRhythm(ctx, d) {
    var r = d.rhythm;
    var facts = [];
    if (r.streak > 1) facts.push(['Longest streak', r.streak + ' days']);
    if (r.peak != null) facts.push(['Peak hour', (r.peak < 10 ? '0' : '') + r.peak + ':00']);
    if (r.month) facts.push(['Busiest month', MONTHS[r.month - 1]]);
    var blocks = [
      eyebrow(ctx, 'YOUR YEAR'),
      bigNumber(ctx, r.days, fmt),
      line(ctx, r.days === 1 ? 'day with local AI' : 'days with local AI', 56, C.ink, 500, 0),
      line(ctx, 'A model ran or landed on this machine', 30, C.dim, 400, 12),
      { h: 250, gap: 48, draw: function (y, s, lt) {
        var h = 200 * s, bw = CW / 53;
        for (var i = 0; i < 53; i++) {
          var p = ease((lt - 0.3 - i * 0.012) / 0.5), v = r.weekly[i] / 7;
          var bh = Math.max(6, h * v * p), x = M + i * bw;
          rrect(ctx, x, y + h - bh, bw - 5, bh, 3);
          ctx.fillStyle = v > 0 ? C.acqua : C.track; ctx.fill();
        }
        'JFMAMJJASOND'.split('').forEach(function (m, k) {
          var day = Math.round(k * 30.42), x = M + (day / 7) * bw;
          text(ctx, m, x, y + h + 36 * s, 400, 24, C.dim);
        });
      } }
    ];
    facts.forEach(function (f, i) {
      blocks.push({ h: 56, gap: i === 0 ? 32 : 4, draw: function (y, s) {
        text(ctx, f[0], M, y + 40 * s, 400, 34 * s, C.dim);
        text(ctx, f[1], M + CW, y + 40 * s, 500, 34 * s, C.ink, 'right');
        ctx.fillStyle = 'rgba(236,241,238,0.08)'; ctx.fillRect(M, y + 54 * s, CW, 2);
      } });
    });
    return blocks;
  }

  function outroStats(d) {
    var st = [];
    if (d.models.on && d.models.count) st.push([fmt(d.models.count), plural(d.models.count, 'local model', 'local models')]);
    if (d.kept.on && d.kept.tokens) st.push([fmt(d.kept.tokens), 'tokens kept local']);
    else if (d.local.on && d.local.requests) st.push([fmt(d.local.requests), plural(d.local.requests, 'local request', 'local requests')]);
    else if (d.local.on && d.local.sessions) st.push([fmt(d.local.sessions), plural(d.local.sessions, 'local AI session', 'local AI sessions')]);
    if (d.qvac.on && d.qvac.projects) st.push([fmt(d.qvac.projects), plural(d.qvac.projects, 'project on QVAC', 'projects on QVAC')]);
    if (d.rhythm.on && d.rhythm.days) st.push([fmt(d.rhythm.days), plural(d.rhythm.days, 'day with local AI', 'days with local AI')]);
    if (d.models.on && d.models.gb) st.push([fmtGB(d.models.gb), 'GB of weights']);
    if (d.models.families.length) st.push([d.models.families[0].name, 'top family']);
    return st.slice(0, 4);
  }

  function scOutro(ctx, d) {
    var p = personaOf(d);
    var who = d.name ? possessive(d.name).toUpperCase() + ' 2026' : 'YOUR 2026';
    var stats = outroStats(d);
    var blocks = [
      eyebrow(ctx, who),
      { h: 150 * wrapWords(ctx, p[0], 500, 132, CW).slice(0, 2).length, gap: 16, draw: function (y, s) {
        var lines = wrapWords(ctx, p[0], 500, 132, CW);  // same wrap as the reserved height
        var px = 132 * s;
        lines.slice(0, 2).forEach(function (ln, i) { text(ctx, ln, M - 4, y + px * 0.9 + i * px * 1.02, 500, fitPx(ctx, ln, 500, px, CW), C.acqua); });
      } },
      line(ctx, p[1], 40, C.dim, 400, 0)
    ];
    var rows = Math.ceil(stats.length / 2);
    if (stats.length) blocks.push({ h: rows * 176, gap: 48, draw: function (y, s) {
      stats.forEach(function (st, i) {
        var col = i % 2, row = Math.floor(i / 2), x = M + col * (CW / 2), yy = y + row * 176 * s;
        ctx.fillStyle = 'rgba(236,241,238,0.08)'; ctx.fillRect(x, yy, CW / 2 - 24, 2);
        text(ctx, st[0], x, yy + 100 * s, 500, fitPx(ctx, st[0], 500, 92 * s, CW / 2 - 32), C.ink);
        text(ctx, st[1], x, yy + 146 * s, 400, 30 * s, C.dim);
      });
    } });
    return blocks;
  }

  var SCENES = { intro: scIntro, models: scModels, families: scFamilies, local: scLocal, qvac: scQvac, rhythm: scRhythm, outro: scOutro };

  // ---------- frame ----------
  var assets = { logo: null, badge: null };

  function drawFrame(ctx, W, H, t, d, pl) {
    ctx.save();
    ctx.fillStyle = C.bg; ctx.fillRect(0, 0, W, H);
    var gx = W * (0.88 - 0.05 * Math.sin(t * 0.25)), gy = H * 0.1;
    var g = ctx.createRadialGradient(gx, gy, 0, gx, gy, W * 1.05);
    g.addColorStop(0, 'rgba(48,80,72,0.55)'); g.addColorStop(0.55, 'rgba(48,80,72,0.12)'); g.addColorStop(1, 'rgba(48,80,72,0)');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);

    var idx = pl.scenes.length - 1;
    for (var i = 0; i < pl.scenes.length; i++) {
      if (t < pl.scenes[i].start + pl.scenes[i].dur) { idx = i; break; }
    }
    var sc = pl.scenes[idx], lt = Math.max(0, t - sc.start);
    var last = idx === pl.scenes.length - 1;
    var exitA = last ? 1 : 1 - ease((lt - (sc.dur - 0.28)) / 0.28);

    // story progress
    var n = pl.scenes.length, gap = 8, sw = (CW - gap * (n - 1)) / n;
    for (i = 0; i < n; i++) {
      var x = M + i * (sw + gap), f = i < idx ? 1 : i > idx ? 0 : clamp01(lt / (last ? sc.dur - 1 : sc.dur));
      rrect(ctx, x, 44, sw, 6, 3); ctx.fillStyle = 'rgba(236,241,238,0.18)'; ctx.fill();
      if (f > 0) { rrect(ctx, x, 44, Math.max(6, sw * f), 6, 3); ctx.fillStyle = C.ink; ctx.fill(); }
    }
    // header
    if (assets.logo) ctx.drawImage(assets.logo, M, 96, 30 * 1128 / 123, 30);
    spaced(ctx, 'WRAPPED ' + d.year, M + CW, 122, 24, C.dim, 4, 'right');

    var top = 190, bottom = last ? H - 230 : H - 120;
    var blocks = SCENES[sc.id](ctx, d, H);
    place(ctx, blocks, top, bottom, lt, exitA);

    if (last) {
      var a = ease((lt - 0.5) / 0.5);
      ctx.globalAlpha = a;
      if (assets.badge) { var bw = 300, bh = bw * 200 / 675; ctx.drawImage(assets.badge, M - bw * 0.06, H - 196, bw, bh); }
      spaced(ctx, 'MAKE YOURS', M + CW, H - 152, 22, C.dim, 4, 'right');
      text(ctx, REPO, M + CW, H - 112, 400, 28, C.ink, 'right');
      ctx.globalAlpha = 1;
    }
    // grain
    ctx.globalAlpha = 0.045; ctx.globalCompositeOperation = 'overlay';
    var gc = grainCanvas();
    for (var yy = 0; yy < H; yy += 256) for (var xx = 0; xx < W; xx += 256) ctx.drawImage(gc, xx, yy);
    ctx.restore();
  }

  // ---------- MP4: WebCodecs H.264, muxed here (ISO BMFF, moov first, constant 30 fps) ----------
  function concat(parts) {
    var n = 0, o = 0, out;
    parts.forEach(function (x) { n += x.length; });
    out = new Uint8Array(n);
    parts.forEach(function (x) { out.set(x, o); o += x.length; });
    return out;
  }
  function u32(v) { return new Uint8Array([(v >>> 24) & 255, (v >>> 16) & 255, (v >>> 8) & 255, v & 255]); }
  function u16(v) { return new Uint8Array([(v >>> 8) & 255, v & 255]); }
  function bytes(a) { return new Uint8Array(a); }
  function str4(t) { return bytes(t.split('').map(function (c) { return c.charCodeAt(0); })); }
  function box(type) {
    var body = concat(Array.prototype.slice.call(arguments, 1));
    return concat([u32(body.length + 8), str4(type), body]);
  }
  function fbox(type, version, flags) {
    var rest = Array.prototype.slice.call(arguments, 3);
    return box.apply(null, [type, bytes([version, (flags >> 16) & 255, (flags >> 8) & 255, flags & 255])].concat(rest));
  }
  var MATRIX = concat([u32(0x00010000), u32(0), u32(0), u32(0), u32(0x00010000), u32(0), u32(0), u32(0), u32(0x40000000)]);
  var CS = { primaries: { bt709: 1, bt470bg: 5, smpte170m: 6 }, transfer: { bt709: 1, smpte170m: 6, 'iec61966-2-1': 13 },
    matrix: { rgb: 0, bt709: 1, bt470bg: 5, smpte170m: 6 } };

  function muxMp4(o) {
    var n = o.samples.length, timescale = o.fps * 1000, durMs = Math.round(n * 1000 / o.fps);
    var sizes = o.samples.map(function (x) { return u32(x.data.length); });
    var keys = [];
    o.samples.forEach(function (x, i) { if (x.key) keys.push(u32(i + 1)); });
    function moov(offset) {
      var avc1 = box('avc1', bytes([0, 0, 0, 0, 0, 0]), u16(1), u16(0), u16(0), u32(0), u32(0), u32(0),
        u16(o.width), u16(o.height), u32(0x00480000), u32(0x00480000), u32(0), u16(1), new Uint8Array(32),
        u16(0x0018), u16(0xffff), box('avcC', o.avcC),
        box('colr', str4('nclx'), u16(o.colr.p), u16(o.colr.t), u16(o.colr.m), bytes([o.colr.full ? 0x80 : 0])),
        box('pasp', u32(1), u32(1)));
      var stbl = box('stbl', fbox('stsd', 0, 0, u32(1), avc1), fbox('stts', 0, 0, u32(1), u32(n), u32(1000)),
        fbox('stss', 0, 0, u32(keys.length), concat(keys)), fbox('stsc', 0, 0, u32(1), u32(1), u32(n), u32(1)),
        fbox('stsz', 0, 0, u32(0), u32(n), concat(sizes)), fbox('stco', 0, 0, u32(1), u32(offset)));
      var minf = box('minf', fbox('vmhd', 0, 1, u16(0), u16(0), u16(0), u16(0)),
        box('dinf', fbox('dref', 0, 0, u32(1), fbox('url ', 0, 1))), stbl);
      var mdia = box('mdia', fbox('mdhd', 0, 0, u32(0), u32(0), u32(timescale), u32(n * 1000), u16(0x55c4), u16(0)),
        fbox('hdlr', 0, 0, u32(0), str4('vide'), u32(0), u32(0), u32(0), str4('Vide'), str4('oHan'), str4('dler'), bytes([0])),
        minf);
      var tkhd = fbox('tkhd', 0, 3, u32(0), u32(0), u32(1), u32(0), u32(durMs), u32(0), u32(0), u16(0), u16(0),
        u16(0), u16(0), MATRIX, u32(o.width * 65536), u32(o.height * 65536));
      var mvhd = fbox('mvhd', 0, 0, u32(0), u32(0), u32(1000), u32(durMs), u32(0x00010000), u16(0x0100), u16(0),
        u32(0), u32(0), MATRIX, u32(0), u32(0), u32(0), u32(0), u32(0), u32(0), u32(2));
      return box('moov', mvhd, box('trak', tkhd, mdia));
    }
    var ftyp = box('ftyp', str4('isom'), u32(512), str4('isom'), str4('iso2'), str4('avc1'), str4('mp41'));
    var offset = ftyp.length + moov(0).length + 8;
    var data = concat(o.samples.map(function (x) { return x.data; }));
    return concat([ftyp, moov(offset), u32(data.length + 8), str4('mdat'), data]);
  }

  function encodeMp4(fmt, onProgress) {
    mp4Error = '';
    if (!window.VideoEncoder || !window.VideoFrame) { mp4Error = 'no WebCodecs'; return Promise.resolve(null); }
    var f = FORMATS[fmt], W = f[0], H = f[1], fps = 30, codecs = ['avc1.640028', 'avc1.4d0028', 'avc1.42e028'];
    function pick(i) {
      if (i >= codecs.length) return Promise.resolve(null);
      var c = { codec: codecs[i], width: W, height: H, bitrate: 6000000, framerate: fps, avc: { format: 'avc' },
        latencyMode: 'quality' };
      return VideoEncoder.isConfigSupported(c).then(function (r) { return r.supported ? c : pick(i + 1); },
        function () { return pick(i + 1); });
    }
    return pick(0).then(function (cfg) {
      if (!cfg) { mp4Error = 'no supported H.264 config'; return null; }
      var samples = [], desc = null, cs = null, failed = null;
      var enc = new VideoEncoder({
        output: function (chunk, meta) {
          var b = new Uint8Array(chunk.byteLength); chunk.copyTo(b);
          samples.push({ data: b, key: chunk.type === 'key', ts: chunk.timestamp });
          if (meta && meta.decoderConfig) {
            var d = meta.decoderConfig.description;
            if (d) desc = d instanceof ArrayBuffer ? new Uint8Array(d.slice(0)) : new Uint8Array(d.buffer.slice(d.byteOffset, d.byteOffset + d.byteLength));
            if (meta.decoderConfig.colorSpace) cs = meta.decoderConfig.colorSpace;
          }
        },
        error: function (e) { failed = e; }
      });
      enc.configure(cfg);
      var cv = document.createElement('canvas'); cv.width = W; cv.height = H;
      var ctx = cv.getContext('2d'), total = Math.round((state.pl.total + 1) * fps), i = 0;
      function step() {
        if (failed) return Promise.reject(failed);
        while (i < total && enc.encodeQueueSize < 6) {
          drawFrame(ctx, W, H, Math.min(state.pl.total, i / fps), state.d, state.pl);
          var vf = new VideoFrame(cv, { timestamp: Math.round(i * 1e6 / fps), duration: Math.round(1e6 / fps) });
          enc.encode(vf, { keyFrame: i % (fps * 2) === 0 });
          vf.close();
          i++;
        }
        if (onProgress) onProgress(i / total);
        if (i < total) return new Promise(function (r) { setTimeout(r, 0); }).then(step);
        return enc.flush();
      }
      return step().then(function () {
        enc.close();
        if (failed) { mp4Error = 'encoder error: ' + failed; return null; }
        if (!desc) { mp4Error = 'no avcC description'; return null; }
        if (samples.length !== total) { mp4Error = 'frames ' + samples.length + ' of ' + total; return null; }
        for (var k = 1; k < samples.length; k++) if (samples[k].ts <= samples[k - 1].ts) { mp4Error = 'reordered frames'; return null; }
        var c = cs || {};
        return muxMp4({ width: W, height: H, fps: fps, samples: samples, avcC: desc,
          // canvas pixels are gamma-encoded already: label the transfer BT.709, the video convention
          colr: { p: CS.primaries[c.primaries] || 1, t: (CS.transfer[c.transfer] === 13 ? 1 : CS.transfer[c.transfer]) || 1,
            m: CS.matrix[c.matrix] != null ? CS.matrix[c.matrix] : 1, full: !!c.fullRange } });
      });
    });
  }

  var mp4Error = '';
  function toBase64(u8) {
    var s = '', CH = 0x8000;
    for (var i = 0; i < u8.length; i += CH) s += String.fromCharCode.apply(null, u8.subarray(i, i + CH));
    return btoa(s);
  }

  // ---------- page ----------
  function loadImage(src) {
    return new Promise(function (res) {
      if (!src || src.indexOf('%%') === 0) return res(null);
      var im = new Image(); im.onload = function () { res(im); }; im.onerror = function () { res(null); }; im.src = src;
    });
  }

  function ready() {
    var tasks = [loadImage(window.WRAPPED_ASSETS.logo), loadImage(window.WRAPPED_ASSETS.badge)];
    var fontReady = Promise.resolve();
    if (window.FontFace && window.WRAPPED_ASSETS.font && window.WRAPPED_ASSETS.font.indexOf('%%') !== 0) {
      var ff = new FontFace('Geist', 'url(' + window.WRAPPED_ASSETS.font + ')', { weight: '100 900' });
      document.fonts.add(ff);
      fontReady = Promise.all([document.fonts.load('400 40px Geist'), document.fonts.load('500 40px Geist')]);
    }
    return Promise.all(tasks.concat([fontReady])).then(function (r) { assets.logo = r[0]; assets.badge = r[1]; });
  }

  var state = { fmt: '9x16', d: null, pl: null, t0: 0, playing: false, rec: null, raf: 0 };

  function canvasFor(fmt) {
    var c = document.getElementById('stage');
    c.width = FORMATS[fmt][0]; c.height = FORMATS[fmt][1];
    document.documentElement.style.setProperty('--ratio', FORMATS[fmt][0] + '/' + FORMATS[fmt][1]);
    return c;
  }

  function drawAt(t) {
    var c = document.getElementById('stage');
    drawFrame(c.getContext('2d'), c.width, c.height, t, state.d, state.pl);
  }

  function loop() {
    if (!state.playing) return;
    var t = (performance.now() - state.t0) / 1000;
    if (t >= state.pl.total) { drawAt(state.pl.total); state.playing = false; onEnd(); return; }
    drawAt(t);
    state.raf = requestAnimationFrame(loop);
  }

  function play() {
    cancelAnimationFrame(state.raf);
    state.t0 = performance.now(); state.playing = true; loop();
  }
  var onEnd = function () {};

  function setFormat(fmt) {
    state.fmt = fmt; canvasFor(fmt);
    document.querySelectorAll('[data-fmt]').forEach(function (b) { b.setAttribute('aria-pressed', b.dataset.fmt === fmt ? 'true' : 'false'); });
    if (!state.playing) drawAt(state.pl.total);
  }

  function download(blob, name) {
    var a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name;
    document.body.appendChild(a); a.click(); setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 2000);
  }

  function saveCard() {
    var c = document.createElement('canvas'), f = FORMATS[state.fmt];
    c.width = f[0]; c.height = f[1];
    drawFrame(c.getContext('2d'), f[0], f[1], state.pl.total, state.d, state.pl);
    c.toBlob(function (b) { download(b, 'local-ai-wrapped-2026-' + state.fmt + '.png'); }, 'image/png');
  }

  function pickMime() {
    var list = ['video/mp4;codecs=avc1.640028', 'video/mp4;codecs=avc1', 'video/mp4', 'video/webm;codecs=vp9', 'video/webm'];
    for (var i = 0; i < list.length; i++) if (window.MediaRecorder && MediaRecorder.isTypeSupported(list[i])) return list[i];
    return null;
  }

  function saveVideo() {
    busy(true); status('Encoding MP4');
    encodeMp4(state.fmt, function (p) { status('Encoding MP4 ' + Math.round(p * 100) + '%'); }).then(function (mp4) {
      if (mp4) {
        download(new Blob([mp4], { type: 'video/mp4' }), 'local-ai-wrapped-2026-' + state.fmt + '.mp4');
        busy(false); status('Video saved.');
        return;
      }
      busy(false); recordVideo();
    }, function () { busy(false); recordVideo(); });
  }

  function recordVideo() {
    var mime = pickMime(), btn = document.getElementById('save-video');
    if (!mime) { status('This browser cannot record video. Try Chrome or Safari.'); return; }
    var c = document.getElementById('stage');
    var stream = c.captureStream(30), chunks = [];
    var rec = new MediaRecorder(stream, { mimeType: mime, videoBitsPerSecond: 10000000 });
    rec.ondataavailable = function (e) { if (e.data && e.data.size) chunks.push(e.data); };
    rec.onstop = function () {
      var ext = mime.indexOf('mp4') >= 0 ? 'mp4' : 'webm';
      download(new Blob(chunks, { type: mime.split(';')[0] }), 'local-ai-wrapped-2026-' + state.fmt + '.' + ext);
      busy(false); status(ext === 'webm' ? 'Saved as WebM. X needs MP4: use Chrome 126+ or Safari.' : 'Video saved.');
    };
    busy(true); status('Recording, keep this tab open');
    rec.start(250);
    onEnd = function () { setTimeout(function () { rec.stop(); onEnd = function () {}; }, 600); };
    play();
  }

  function busy(on) {
    document.querySelectorAll('button').forEach(function (b) {
      b.disabled = on; if (on) b.title = 'Recording in progress'; else b.removeAttribute('title');
    });
  }
  function status(msg) { var s = document.getElementById('status'); if (s) s.textContent = msg; }

  function start(raw) {
    var d = normalize(raw);
    var empty = document.getElementById('empty');
    if (!d) { document.body.classList.add('is-empty'); return; }
    document.body.classList.remove('is-empty');
    state.d = d; state.pl = plan(d);
    var params = new URLSearchParams(location.hash.slice(1));
    var field = document.getElementById('name');
    d.name = cleanName(params.get('name')) || (field ? cleanName(field.value) : null);
    var exp = params.get('export');
    if (exp && FORMATS[exp]) {
      document.body.classList.add('is-export');
      canvasFor(exp);
      var at = params.get('t'), sc = params.get('scene');
      var t = state.pl.total;
      if (sc) { var s = state.pl.scenes.filter(function (x) { return x.id === sc; })[0]; if (s) t = s.start + s.dur - 0.35; }
      if (at) t = Math.min(state.pl.total, Math.max(0, parseFloat(at)));
      drawAt(t);
      document.title = 'ready';
      return;
    }
    canvasFor(state.fmt);
    var reduce = window.matchMedia && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    if (reduce) drawAt(state.pl.total); else play();
  }

  // API for frame-exact export tools.
  var readyResolve;
  window.WRAPPED = {
    ready: new Promise(function (r) { readyResolve = r; }),
    mp4Base64: function (fmt) {
      return encodeMp4(FORMATS[fmt] ? fmt : '9x16').then(function (u8) { return u8 ? toBase64(u8) : null; },
        function (e) { mp4Error = 'error: ' + e; return null; });
    },
    mp4Error: function () { return mp4Error; },
    duration: function () { return state.pl ? state.pl.total : 0; },
    scenes: function () { return state.pl ? state.pl.scenes.map(function (s) { return { id: s.id, start: s.start, dur: s.dur }; }) : []; },
    setFormat: function (f) { if (FORMATS[f]) { state.fmt = f; canvasFor(f); } },
    setName: function (n) { if (state.d) { state.d.name = cleanName(n); if (!state.playing) drawAt(state.pl.total); } },
    drawAt: drawAt
  };

  document.addEventListener('DOMContentLoaded', function () {
    var raw = null;
    try { raw = JSON.parse(document.getElementById('wrapped-data').textContent); } catch (e) { raw = null; }
    ready().then(function () {
      start(raw);
      readyResolve();
      document.querySelectorAll('[data-fmt]').forEach(function (b) { b.addEventListener('click', function () { setFormat(b.dataset.fmt); play(); }); });
      var r = document.getElementById('replay'); if (r) r.addEventListener('click', play);
      var sc = document.getElementById('save-card'); if (sc) sc.addEventListener('click', saveCard);
      var sv = document.getElementById('save-video'); if (sv) sv.addEventListener('click', saveVideo);
      var nm = document.getElementById('name');
      if (nm) nm.addEventListener('input', function () {
        var v = nm.value.trim(), ok = !v || NAME_RX.test(v);
        nm.setAttribute('aria-invalid', ok ? 'false' : 'true');
        status(ok ? 'Made on this machine. Nothing was uploaded.' : 'Letters, digits, spaces and . _ \' + - only.');
        if (ok && state.d) { state.d.name = v || null; if (!state.playing) drawAt(state.pl.total); }
      });
      var input = document.getElementById('file');
      if (input) input.addEventListener('change', function () {
        var f = input.files && input.files[0]; if (!f) return;
        var fr = new FileReader();
        fr.onload = function () { try { start(JSON.parse(fr.result)); } catch (e) { status('That file is not a wrapped.json.'); } };
        fr.readAsText(f);
      });
    });
  });
})();
