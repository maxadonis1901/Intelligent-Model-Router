// imr website. Everything here is progressive: without it, every section shows, the balanced
// profile is open, the pipeline shows its last step and the try box shows its first answer.
(() => {
  'use strict';
  const doc = document.documentElement;
  doc.classList.add('js');
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const wait = (ms) => new Promise((r) => setTimeout(r, ms));
  const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
  const easeOut = (t) => 1 - Math.pow(1 - t, 4);

  // Real prompts scored by laya: text, type, sure %, score, effort.
  const SAMPLES = [
    ['what are my upcoming tasks', 'agent_tool_use', 97, 0.01, 'medium'],
    ['rename the variable usr to user in auth.py', 'backend_logic', 85, 0.04, 'medium'],
    ['write a unit test for the parse_date helper', 'testing', 99, 0.36, 'high'],
    ["Why does my React component re-render every time the parent's state changes?", 'debugging', 96, 0.43, 'high'],
    ['add rate limiting to the login endpoint so brute force attempts get blocked', 'security', 88, 0.68, 'high'],
    ['migrate our Postgres schema to support multi-tenant row level security without downtime', 'data_sql', 77, 0.84, 'high'],
    ['Design a sharded, multi-region rate limiter that stays correct under clock skew', 'architecture_planning', 70, 0.95, 'xhigh'],
    ['prove that this lock-free queue is linearizable under the C++ memory model', 'math_quant', 76, 0.91, 'xhigh'],
  ];
  // The twenty prompts from the model report: text, type, score, and where the library's balanced
  // profile sends it (Prove ... 4k+3 is unsure of its level, so the library moves it up to Fable).
  const REPORT = [
    ['hi', 'conversation', 0.0, 0],
    ['thanks, that worked!', 'conversation', 0.0, 0],
    ['what are my upcoming tasks', 'agent_tool_use', 0.01, 0],
    ['set a timer for 10 minutes', 'agent_tool_use', 0.01, 0],
    ['What is the capital of Australia?', 'general_knowledge', 0.02, 0],
    ["translate 'good morning, see you soon' into Spanish", 'translation', 0.04, 0],
    ["fix the typo in the README: it says 'recieve'", 'debugging', 0.07, 0],
    ['Write a haiku about autumn rain.', 'creative', 0.12, 0],
    ['Summarize in one sentence: the meeting moved to Thursday because two people were out sick; the budget review is unchanged.', 'summarization', 0.09, 0],
    ['Write a Python function that removes duplicates from a list and keeps the order.', 'backend_logic', 0.13, 0],
    ['Explain the difference between a process and a thread.', 'general_knowledge', 0.12, 0],
    ["Why does my React component re-render every time the parent's state changes, and how do I stop it?", 'debugging', 0.53, 1],
    ['Write a SQL query for the top 3 customers by revenue in each region, ties broken by signup date.', 'data_sql', 0.58, 1],
    ['Fix the failing test in utils/date.py: it expects UTC but gets local time.', 'debugging', 0.41, 1],
    ["Refactor this 600-line Express server into modules with dependency injection, keep every route's behaviour the same, and add tests for each route.", 'architecture_planning', 0.89, 2],
    ['Find and fix the data race in this lock-free queue; it only shows up under heavy load on ARM.', 'debugging', 0.95, 3],
    ['Prove that there are infinitely many primes of the form 4k+3.', 'math_quant', 0.73, 3],
    ['Design a sharded, multi-region rate limiter that stays correct under clock skew and network partitions, and explain its failure modes.', 'architecture_planning', 0.98, 3],
    ['Derive the evidence lower bound for a hierarchical VAE with a learned prior, and say when the bound is tight.', 'ml_data_science', 0.98, 3],
    ['Prove or refute: every bounded linear operator on a separable Hilbert space has a non-trivial closed invariant subspace. Outline where known approaches break down.', 'math_quant', 0.98, 3],
  ];
  const NAMED = [...REPORT, ...SAMPLES.map((s) => [s[0], s[1], s[3]])];

  const ORDER = ['haiku', 'sonnet', 'opus', 'fable'];
  const IDS = { haiku: 'claude-haiku-5-5', sonnet: 'claude-sonnet-5-5', opus: 'claude-opus-5-5', fable: 'claude-fable-5-2' };
  const COLOR = { haiku: '#93f1f7', sonnet: '#9ae187', opus: '#fbb65c', fable: '#b9c8ff' };
  // The shipped profiles: score cuts, type floors, the 120-prompt mix and the cost against all-Opus.
  const PROFILES = {
    'best-quality': { name: 'Best quality', cuts: [0, 0.2, 0.6], floor: { security: 2, architecture_planning: 2 }, mix: [0, 22, 50, 48], cost: 1.308 },
    balanced: { name: 'Balanced', cuts: [0.2, 0.6, 0.9], floor: { security: 1 }, mix: [23, 49, 36, 12], cost: 0.709 },
    'save-money': { name: 'Save money', cuts: [0.4, 0.85, 1], floor: {}, mix: [48, 54, 18, 0], cost: 0.385 },
    'max-savings': { name: 'Max savings', cuts: [0.6, 0.95, 1], floor: {}, mix: [72, 42, 6, 0], cost: 0.24 },
  };
  const route = (score, type, p) => {
    let m = score < p.cuts[0] ? 0 : score < p.cuts[1] ? 1 : score < p.cuts[2] ? 2 : 3;
    if (p.floor[type] !== undefined) m = Math.max(m, p.floor[type]);
    return m;
  };
  const BAL = PROFILES.balanced;
  const cap = (s) => s[0].toUpperCase() + s.slice(1);
  const fmt = (c) => c.toFixed(2);
  const setModelClass = (el, m) => { ORDER.forEach((k) => el.classList.remove('m-' + k)); el.classList.add('m-' + m); };
  const pct = (c) => Math.round(c * 100) + '%';
  const money = (n) => '$' + Math.round(n).toLocaleString('en-US');

  // Human names for the 24 types, read from the wall so they live in one place.
  const TYPE_NAME = {};
  $$('.wall li').forEach((li) => { TYPE_NAME[li.dataset.t] = $('b', li).textContent; });
  const TYPES = Object.keys(TYPE_NAME);
  const typeName = (t) => (TYPE_NAME[t] || t.replace(/_/g, ' ')).toLowerCase();

  // Number tweens.
  const tween = (from, to, ms, step) => new Promise((done) => {
    if (still) { step(to); done(); return; }
    const t0 = performance.now();
    const f = (now) => {
      const t = clamp((now - t0) / ms, 0, 1);
      step(from + (to - from) * easeOut(t));
      if (t < 1) requestAnimationFrame(f); else done();
    };
    requestAnimationFrame(f);
  });

  // Run a callback while an element is on screen and the tab is visible.
  const onScreen = (el, cb, margin = '0px') => {
    if (!('IntersectionObserver' in window)) { cb(true); return; }
    let seen = false;
    const tell = () => cb(seen && !document.hidden);
    new IntersectionObserver((e) => { seen = e[0].isIntersecting; tell(); }, { rootMargin: margin }).observe(el);
    document.addEventListener('visibilitychange', tell);
  };

  // Scroll progress.
  const bar = $('.progress');
  if (bar) {
    let queued = false;
    const paint = () => {
      queued = false;
      const max = doc.scrollHeight - innerHeight;
      bar.style.setProperty('--p', String(max > 0 ? clamp(scrollY / max, 0, 1) : 0));
    };
    addEventListener('scroll', () => { if (!queued) { queued = true; requestAnimationFrame(paint); } }, { passive: true });
    paint();
  }

  // Entrances: each batch of elements that comes into view rises in turn.
  const rising = $$('.rise, .wall, .versus');
  $$('.wall li').forEach((li, i) => li.style.setProperty('--n', String(i)));
  if (still || !('IntersectionObserver' in window)) {
    rising.forEach((el) => el.classList.add('in'));
    $$('.spread').forEach((el) => el.classList.add('in'));
  } else {
    const io = new IntersectionObserver((entries) => {
      let n = 0;
      entries.filter((e) => e.isIntersecting).forEach((e) => {
        e.target.style.setProperty('--i', String(n++));
        e.target.classList.add('in');
        io.unobserve(e.target);
      });
    }, { rootMargin: '0px 0px -8% 0px', threshold: 0.12 });
    rising.forEach((el) => io.observe(el));
    // A fast jump (a link, a restored scroll) can pass an element without it ever crossing the
    // viewport; anything above the bottom of the screen is shown anyway.
    let sweep = false;
    const catchUp = () => {
      sweep = false;
      let left = 0;
      rising.forEach((el) => {
        if (el.classList.contains('in')) return;
        if (el.getBoundingClientRect().top < innerHeight) { el.classList.add('in'); io.unobserve(el); } else left++;
      });
      if (!left) removeEventListener('scroll', onSweep);
    };
    const onSweep = () => { if (!sweep) { sweep = true; setTimeout(catchUp, 400); } };
    addEventListener('scroll', onSweep, { passive: true });
    $$('.bars .b').forEach((b, i) => b.style.setProperty('--i', String(i)));
  }

  // Hero: the shutter opens on the slot, then it cycles from easy to hard prompts, one per model.
  const slot = $('.slot');
  const slotIn = $('.slot-in');
  if (slot && slotIn) {
    requestAnimationFrame(() => requestAnimationFrame(() => slot.classList.add('open')));
    const cycle = [1, 2, 4, 6, 0, 3, 5, 7]; // Haiku, Sonnet, Opus, Fable, twice
    let k = 0;
    const show = (i) => {
      const [text, type, , score] = SAMPLES[i];
      const m = ORDER[route(score, type, BAL)];
      slotIn.dataset.p = text;
      $('.slot-s b', slotIn).textContent = fmt(score);
      $('.slot-m', slotIn).textContent = cap(m);
      setModelClass(slotIn, m);
    };
    if (!still) {
      setInterval(() => {
        if (document.hidden) return;
        slotIn.classList.add('swap');
        setTimeout(() => { k = (k + 1) % cycle.length; show(cycle[k]); slotIn.classList.remove('swap'); }, 320);
      }, 3200);
    }
  }

  // The ticker loops seamlessly: its items are repeated once, and the copy is hidden from readers.
  const track = $('.ticker-track');
  if (track && !still) {
    [...track.children].forEach((li) => { const c = li.cloneNode(true); c.setAttribute('aria-hidden', 'true'); track.appendChild(c); });
    track.classList.add('dup');
  }

  // The live router on a canvas. Dots are prompts; they pour through a funnel into laya, which
  // scores each one, and the chosen profile sends it down one of four lanes.
  const stage = $('.stage');
  const router = stage && $('canvas', stage).getContext ? (() => {
    const cv = $('canvas', stage);
    const ctx = cv.getContext('2d');
    const lanes = $$('.lane', stage);
    const laneN = lanes.map((li) => $('.lane-n', li));
    const readout = $('.readout', stage);
    let W = 0; let H = 0; let vert = false;
    let u0 = 0; let gu = 0; let c = 0; let mouth = 0; let neck = 16; let ends = [];
    let profile = BAL;
    let counts = [0, 0, 0, 0];
    const heat = [0, 0, 0, 0];
    const shown = [-1, -1, -1, -1];
    let pulse = 0;
    let flash = null;
    let pointer = null;
    const dots = [];
    const ripples = [];
    let spawnT = 0; let namedT = 0.6; let namedI = Math.floor(Math.random() * NAMED.length);

    const P = (u, v) => (vert ? { x: v, y: u } : { x: u, y: v });
    const half = (u) => {
      const t = clamp((u - u0) / (gu - u0), 0, 1);
      const s = t * t * (3 - 2 * t);
      return mouth + (neck - mouth) * s;
    };
    const layout = () => {
      const r = stage.getBoundingClientRect();
      const dpr = Math.min(2, window.devicePixelRatio || 1);
      W = r.width; H = r.height;
      cv.width = Math.round(W * dpr); cv.height = Math.round(H * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      // The lanes sit below the funnel when the CSS stacks them along the bottom (phones).
      vert = lanes[0].getBoundingClientRect().top - r.top > H * 0.5;
      ends = lanes.map((li) => {
        const b = li.getBoundingClientRect();
        return vert ? { x: b.left - r.left + b.width / 2, y: b.top - r.top - 6 } : { x: b.left - r.left - 8, y: b.top - r.top + b.height / 2 };
      });
      if (vert) {
        const ro = readout.getBoundingClientRect();
        u0 = ro.bottom - r.top + 10;
        const top = Math.min(...ends.map((e) => e.y));
        gu = u0 + (top - u0) * 0.5;
        c = W / 2; mouth = W * 0.46; neck = 14;
      } else {
        u0 = 0; gu = W * 0.42; c = H * 0.44; mouth = H * 0.36; neck = 18;
      }
    };
    const bezier = (d, t) => {
      const a = d.a; const e = d.e; const k = 1 - t;
      let p1; let p2;
      if (vert) { const dy = e.y - a.y; p1 = { x: a.x, y: a.y + dy * 0.55 }; p2 = { x: e.x, y: e.y - dy * 0.45 }; }
      else { const dx = e.x - a.x; p1 = { x: a.x + dx * 0.55, y: a.y }; p2 = { x: e.x - dx * 0.45, y: e.y }; }
      return {
        x: k * k * k * a.x + 3 * k * k * t * p1.x + 3 * k * t * t * p2.x + t * t * t * e.x,
        y: k * k * k * a.y + 3 * k * k * t * p1.y + 3 * k * t * t * p2.y + t * t * t * e.y,
      };
    };
    const spawn = (named, u) => {
      const d = {
        u: u === undefined ? u0 - 8 : u, v0: (Math.random() * 2 - 1) * (named ? 0.5 : 0.92), dv: 0,
        w: Math.random() * Math.PI * 2, sp: (vert ? 70 : 95) + Math.random() * 60, ph: 0, t: 0, trail: [], r: named ? 5 : 2.2 + Math.random() * 1.4,
      };
      if (named) {
        const [text, type, score, model] = NAMED[namedI]; namedI = (namedI + 1) % NAMED.length;
        Object.assign(d, { named: text, type, score, model });
      } else {
        Object.assign(d, { type: TYPES[Math.floor(Math.random() * TYPES.length)], score: Math.random() });
      }
      dots.push(d);
      return d;
    };
    const showRead = (d, m) => {
      $('.ro-p', readout).textContent = d.named;
      $('.ro-t', readout).textContent = typeName(d.type);
      $('.ro-s', readout).textContent = fmt(d.score);
      const k = $('.ro-k', readout);
      k.textContent = cap(ORDER[m]);
      setModelClass(k, ORDER[m]);
      readout.classList.remove('flash'); void readout.offsetWidth; readout.classList.add('flash');
    };
    const step = (dt, quiet) => {
      spawnT -= dt; namedT -= dt;
      const max = vert ? 120 : 170;
      while (spawnT <= 0) { spawnT += vert ? 0.1 : 0.065; if (dots.length < max) spawn(false); }
      if (namedT <= 0) { namedT = 1.7; spawn(true); }
      const g = P(gu, c);
      for (let i = dots.length - 1; i >= 0; i--) {
        const d = dots[i];
        let p;
        if (d.ph === 0) {
          d.u += d.sp * dt;
          d.w += dt * 2.2;
          if (pointer) {
            const q = P(d.u, c + d.v0 * half(d.u) * 0.9 + d.dv);
            const dx = q.x - pointer.x; const dy = q.y - pointer.y; const dist = Math.hypot(dx, dy);
            if (dist < 110) d.dv += Math.sign(vert ? dx : dy || 1) * (110 - dist) * 0.09;
          }
          d.dv *= Math.pow(0.08, dt);
          const h = half(d.u);
          const off = clamp(d.v0 * h * 0.9 + Math.sin(d.w) * h * 0.05 + d.dv, -h, h);
          p = P(d.u, c + off);
          if (d.u >= gu) {
            d.ph = 1; d.m = d.model !== undefined && profile === BAL ? d.model : route(d.score, d.type, profile);
            d.a = g; d.e = ends[d.m];
            d.len = Math.hypot(d.e.x - g.x, d.e.y - g.y) * 1.15 + 1;
            d.sp2 = (vert ? 150 : 210) + Math.random() * 70;
            pulse = Math.min(1, pulse + 0.12);
            if (d.named) {
              ripples.push({ x: g.x, y: g.y, r: 20, a: 1, col: COLOR[ORDER[d.m]] });
              flash = { text: fmt(d.score) + '  ' + typeName(d.type), a: 1 };
              if (!quiet) showRead(d, d.m);
            }
          }
        } else {
          d.t += (d.sp2 * dt) / d.len;
          if (d.t >= 1) {
            counts[d.m] += 1; heat[d.m] = 1;
            dots.splice(i, 1);
            continue;
          }
          p = bezier(d, d.t);
        }
        d.trail.push(p);
        if (d.trail.length > (d.named ? 14 : 8)) d.trail.shift();
      }
      for (let i = ripples.length - 1; i >= 0; i--) {
        const r = ripples[i]; r.r += 90 * dt; r.a -= 1.4 * dt;
        if (r.a <= 0) ripples.splice(i, 1);
      }
      pulse = Math.max(0, pulse - dt * 0.9);
      if (flash) { flash.a -= dt * 0.6; if (flash.a <= 0) flash = null; }
      for (let k = 0; k < 4; k++) heat[k] = Math.max(0, heat[k] - dt * 1.6);
    };
    const roundRect = (x, y, w, h, r) => {
      ctx.beginPath();
      if (ctx.roundRect) ctx.roundRect(x, y, w, h, r); else ctx.rect(x, y, w, h);
    };
    const draw = () => {
      ctx.clearRect(0, 0, W, H);
      // The funnel.
      ctx.beginPath();
      const n = 40;
      for (let i = 0; i <= n; i++) { const u = u0 + ((gu - u0) * i) / n; const q = P(u, c - half(u)); if (i) ctx.lineTo(q.x, q.y); else ctx.moveTo(q.x, q.y); }
      for (let i = n; i >= 0; i--) { const u = u0 + ((gu - u0) * i) / n; const q = P(u, c + half(u)); ctx.lineTo(q.x, q.y); }
      ctx.closePath();
      ctx.fillStyle = '#151515'; ctx.fill();
      ctx.lineWidth = 2; ctx.strokeStyle = '#2a2a2a'; ctx.stroke();
      // The four lanes out of laya.
      const g = P(gu, c);
      ctx.lineWidth = 2;
      ends.forEach((e, k) => {
        const share = profile.mix[k];
        ctx.globalAlpha = share ? 0.2 + heat[k] * 0.35 : 0.06;
        ctx.strokeStyle = COLOR[ORDER[k]];
        ctx.beginPath();
        for (let i = 0; i <= 30; i++) { const q = bezier({ a: g, e }, i / 30); if (i) ctx.lineTo(q.x, q.y); else ctx.moveTo(q.x, q.y); }
        ctx.stroke();
      });
      ctx.globalAlpha = 1;
      // Dots and their trails.
      ctx.lineCap = 'round';
      for (const d of dots) {
        const col = d.ph === 0 ? (d.named ? '#ffffff' : '#7a7a7a') : COLOR[ORDER[d.m]];
        const tr = d.trail; const p = tr[tr.length - 1];
        if (!p) continue;
        if (tr.length > 1) {
          ctx.globalAlpha = 0.35; ctx.strokeStyle = col; ctx.lineWidth = d.r * 1.2;
          ctx.beginPath(); ctx.moveTo(tr[0].x, tr[0].y);
          for (let i = 1; i < tr.length; i++) ctx.lineTo(tr[i].x, tr[i].y);
          ctx.stroke();
        }
        ctx.globalAlpha = 1; ctx.fillStyle = col;
        if (d.named) {
          ctx.globalAlpha = 0.22; ctx.beginPath(); ctx.arc(p.x, p.y, d.r * 2.6, 0, 7); ctx.fill(); ctx.globalAlpha = 1;
        }
        ctx.beginPath(); ctx.arc(p.x, p.y, d.r, 0, 7); ctx.fill();
        if (d.named && d.ph === 0 && !vert) {
          const tt = clamp((d.u - u0) / (gu - u0), 0, 1);
          // Labels fade before the neck, where the dots bunch up and their words would collide.
          const a = clamp(Math.min(tt * 6, (0.62 - tt) * 6), 0, 1);
          if (a > 0) {
            ctx.globalAlpha = a;
            ctx.font = '600 14px "Work Sans", system-ui, sans-serif';
            const label = d.named.length > 40 ? d.named.slice(0, 39) + '…' : d.named;
            const lw = ctx.measureText(label).width;
            ctx.fillStyle = 'rgba(0,0,0,0.72)';
            roundRect(p.x + 8, p.y - 30, lw + 16, 24, 6); ctx.fill();
            ctx.fillStyle = '#ffffff';
            ctx.fillText(label, p.x + 16, p.y - 13);
            ctx.globalAlpha = 1;
          }
        }
      }
      for (const r of ripples) {
        ctx.globalAlpha = Math.max(0, r.a); ctx.strokeStyle = r.col; ctx.lineWidth = 3;
        ctx.beginPath(); ctx.arc(r.x, r.y, r.r, 0, 7); ctx.stroke();
      }
      ctx.globalAlpha = 1;
      // laya.
      const cw = vert ? 150 : 200; const ch = vert ? 50 : 60;
      const grow = 1 + pulse * 0.06;
      if (pulse > 0) {
        ctx.globalAlpha = pulse * 0.5; ctx.fillStyle = '#93f1f7';
        roundRect(g.x - (cw * grow) / 2 - 6, g.y - (ch * grow) / 2 - 6, cw * grow + 12, ch * grow + 12, 18); ctx.fill();
        ctx.globalAlpha = 1;
      }
      ctx.fillStyle = '#ffffff';
      roundRect(g.x - (cw * grow) / 2, g.y - (ch * grow) / 2, cw * grow, ch * grow, 14); ctx.fill();
      ctx.fillStyle = '#000000';
      ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.font = (vert ? 26 : 32) + 'px Anton, Impact, sans-serif';
      ctx.fillText('IMR-MODEL', g.x, g.y + 1);
      ctx.font = '600 13px "Work Sans", system-ui, sans-serif';
      if (flash) {
        ctx.globalAlpha = Math.min(1, flash.a * 2); ctx.fillStyle = '#f3ea7a';
        ctx.fillText(flash.text, g.x, vert ? g.y - ch / 2 - 16 : g.y - ch / 2 - 20);
        ctx.globalAlpha = 1;
      }
      ctx.fillStyle = '#999999';
      ctx.fillText(vert ? 'the model is laya' : 'the model is laya, scoring each prompt on your machine', g.x, g.y + ch / 2 + (vert ? 16 : 22));
      ctx.textAlign = 'start'; ctx.textBaseline = 'alphabetic';
      // Lanes on the page.
      for (let k = 0; k < 4; k++) {
        lanes[k].style.setProperty('--heat', heat[k].toFixed(2));
        if (shown[k] !== counts[k]) { shown[k] = counts[k]; laneN[k].textContent = counts[k].toLocaleString('en-US'); }
      }
    };
    layout();
    // Fill the funnel before the first frame.
    for (let i = 0; i < 420; i++) step(1 / 60, true);
    counts = [0, 0, 0, 0];
    draw();
    let on = false; let last = 0; let raf = 0;
    const frame = (now) => {
      const dt = Math.min(0.05, (now - last) / 1000); last = now;
      step(dt, false); draw();
      if (on) raf = requestAnimationFrame(frame);
    };
    if (!still) {
      onScreen(stage, (vis) => {
        if (vis && !on) { on = true; last = performance.now(); raf = requestAnimationFrame(frame); }
        else if (!vis && on) { on = false; cancelAnimationFrame(raf); }
      }, '80px');
      stage.addEventListener('pointermove', (e) => { const r = stage.getBoundingClientRect(); pointer = { x: e.clientX - r.left, y: e.clientY - r.top }; });
      stage.addEventListener('pointerleave', () => { pointer = null; });
    }
    let rt = 0;
    const relayout = () => {
      cancelAnimationFrame(rt);
      rt = requestAnimationFrame(() => {
        layout();
        dots.forEach((d) => { if (d.ph === 1) { d.a = P(gu, c); d.e = ends[d.m]; } });
        draw();
      });
    };
    if ('ResizeObserver' in window) new ResizeObserver(relayout).observe(stage); else addEventListener('resize', relayout);
    if (document.fonts) document.fonts.ready.then(relayout);
    return {
      set(p) { profile = p; counts = [0, 0, 0, 0]; if (!on) draw(); },
    };
  })() : null;

  // Profiles: the hero tabs, the bands, the waffle, the bill and the router all show one profile.
  const tabs = $$('.tab');
  const bands = $$('.band');
  const waffle = $('.waffle');
  const cells = [];
  if (waffle) {
    for (let i = 0; i < 120; i++) {
      const cell = document.createElement('i');
      cell.style.setProperty('--d', String(i));
      waffle.appendChild(cell);
      cells.push(cell);
    }
  }
  const spend = $('#spend');
  let current = 'balanced';
  const meterN = $('.meter-n');
  const bbN = $('.bb-n');
  let meterV = 71;
  const calc = () => {
    if (!spend) return;
    const p = PROFILES[current];
    const v = Number(spend.value);
    const pay = v * p.cost;
    $('.calc-in').textContent = money(v);
    $('.calc-p').textContent = p.name;
    $('.calc-pay').textContent = money(pay);
    const more = pay > v;
    $('.calc-mid').textContent = more ? ', which is ' : ', and keep ';
    $('.calc-keep').textContent = money(Math.abs(v - pay));
    $('.calc-end').textContent = more ? ' more, for the strongest answers.' : '.';
  };
  const setProfile = (key, focusEl) => {
    const p = PROFILES[key];
    if (!p) return;
    current = key;
    tabs.forEach((t) => {
      const on = t.dataset.p === key;
      t.setAttribute('aria-checked', String(on));
      t.tabIndex = on ? 0 : -1;
      if (on && focusEl === 'tab') t.focus();
    });
    bands.forEach((b) => {
      const on = b.dataset.p === key;
      b.classList.toggle('on', on);
      const sw = $('.sw', b);
      sw.setAttribute('aria-checked', String(on));
      sw.tabIndex = on ? 0 : -1;
      if (on && focusEl === 'band') sw.focus();
    });
    const to = Math.round(p.cost * 100);
    tween(meterV, to, 900, (v) => { meterV = v; const s = Math.round(v) + '%'; if (meterN) meterN.textContent = s; if (bbN) bbN.textContent = s; });
    $$('.lane').forEach((li, k) => {
      li.classList.toggle('off', p.mix[k] === 0);
      $('.lane-pc', li).textContent = Math.round((p.mix[k] / 120) * 100) + '%';
    });
    let i = 0;
    p.mix.forEach((n, k) => {
      for (let j = 0; j < n; j++, i++) {
        ORDER.forEach((m) => cells[i] && cells[i].classList.remove('w-' + m));
        if (cells[i]) cells[i].classList.add('w-' + ORDER[k]);
      }
    });
    const list = $('.bb-list');
    if (list) {
      const parts = p.mix.map((n, k) => (n ? n + ' to ' + cap(ORDER[k]) : '')).filter(Boolean);
      list.textContent = parts.slice(0, -1).join(', ') + ' and ' + parts[parts.length - 1] + '.';
    }
    calc();
    if (router) router.set(p);
  };
  const arrows = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 };
  tabs.forEach((t, i) => {
    t.addEventListener('click', () => setProfile(t.dataset.p));
    t.addEventListener('keydown', (e) => {
      const s = arrows[e.key];
      if (!s) return;
      e.preventDefault();
      setProfile(tabs[(i + s + tabs.length) % tabs.length].dataset.p, 'tab');
    });
  });
  bands.forEach((band, i) => {
    band.addEventListener('click', () => setProfile(band.dataset.p));
    $('.sw', band).addEventListener('keydown', (e) => {
      const s = arrows[e.key];
      if (!s) return;
      e.preventDefault();
      setProfile(bands[(i + s + bands.length) % bands.length].dataset.p, 'band');
    });
  });
  if (spend) spend.addEventListener('input', calc);
  setProfile('balanced');

  // Try it: the eight samples give their real answer; anything else gives the command to score it.
  const input = $('#prompt');
  const answer = $('.answer');
  if (input && answer) {
    const picks = $$('.pick');
    const needle = $('.needle');
    const norm = (s) => s.trim().toLowerCase().replace(/\s+/g, ' ');
    const render = () => {
      const q = norm(input.value);
      const i = SAMPLES.findIndex((s) => norm(s[0]) === q);
      picks.forEach((p) => p.setAttribute('aria-pressed', String(Number(p.dataset.i) === i)));
      if (i < 0) {
        answer.classList.add('is-own');
        answer.dataset.m = '';
        const text = input.value.trim().replace(/"/g, '\\"') || '…';
        $('.own-cmd').textContent = 'imr route "' + text + '"';
        return;
      }
      const [, type, sure, score, effort] = SAMPLES[i];
      const m = ORDER[route(score, type, BAL)];
      answer.classList.remove('is-own');
      answer.dataset.m = m;
      $('.v-type').textContent = type.replace(/_/g, ' ');
      $('.v-sure').textContent = String(sure);
      $('.v-score').textContent = fmt(score);
      $('.v-effort').textContent = effort;
      const chip = $('.v-model');
      chip.textContent = cap(m);
      setModelClass(chip, m);
      needle.style.setProperty('--x', String(Math.round(score * 100)));
      $('.nv').textContent = fmt(score);
    };
    input.addEventListener('input', render);
    picks.forEach((p) => p.addEventListener('click', () => {
      input.value = SAMPLES[Number(p.dataset.i)][0];
      render();
      input.scrollLeft = 0;
    }));
    render();
  }

  // What happens to one prompt: the four steps play in turn for each sample, while on screen.
  const pipe = $('.pipe');
  if (pipe && !still) {
    let live = false;
    onScreen(pipe, (v) => { live = v; }, '0px 0px -10% 0px');
    const nap = async (ms) => { await wait(ms); while (!live) await wait(250); };
    const typed = $('.typed', pipe);
    const read = $('.b-read', pipe);
    const ppType = $('.pp-type', pipe); const ppSure = $('.pp-sure', pipe); const ppScore = $('.pp-score', pipe);
    const mneedle = $('.mneedle', pipe);
    const band = $('.pp-band', pipe); const pm = $('.pp-model', pipe);
    const json = $('.b-json', pipe); const now = $('.now', pipe); const was = $('.was', pipe);
    const wall = $$('.wall li');
    const light = (t) => wall.forEach((li) => li.classList.toggle('lit', li.dataset.t === t));
    const bandText = (s) => {
      const [a, b, c] = BAL.cuts;
      if (s < a) return fmt(s) + ' is below ' + fmt(a);
      if (s < b) return fmt(s) + ' is between ' + fmt(a) + ' and ' + fmt(b);
      if (s < c) return fmt(s) + ' is between ' + fmt(b) + ' and ' + fmt(c);
      return fmt(s) + ' is above ' + fmt(c);
    };
    light('debugging');
    (async () => {
      let i = 3;
      await nap(400);
      for (;;) {
        i = (i + 1) % SAMPLES.length;
        const [text, type, sure, score] = SAMPLES[i];
        const m = ORDER[route(score, type, BAL)];
        pipe.classList.remove('r2', 'r3', 'r4');
        await nap(500);
        typed.classList.add('typing');
        for (let k = 1; k <= text.length; k++) { typed.textContent = text.slice(0, k); await nap(24); }
        await nap(350);
        typed.classList.remove('typing');
        pipe.classList.add('r2');
        read.classList.remove('scanning'); void read.offsetWidth; read.classList.add('scanning');
        ppType.textContent = '…'; ppSure.textContent = '0%'; ppScore.textContent = '0.00';
        await nap(450);
        ppType.textContent = typeName(type);
        light(type);
        tween(0, sure, 700, (v) => { ppSure.textContent = Math.round(v) + '%'; });
        await tween(0, score, 900, (v) => { ppScore.textContent = fmt(v); });
        await nap(700);
        pipe.classList.add('r3');
        mneedle.style.setProperty('--x', String(Math.round(score * 100)));
        band.textContent = bandText(score);
        pm.textContent = cap(m);
        setModelClass(pm, m);
        await nap(1300);
        pipe.classList.add('r4');
        json.classList.toggle('same', m === 'opus');
        was.textContent = m === 'opus' ? '// asked for Opus, Opus it is' : '"claude-opus-5-5"';
        setModelClass(now, m);
        const id = '"' + IDS[m] + '"';
        now.classList.add('typing');
        for (let k = 1; k <= id.length; k++) { now.textContent = id.slice(0, k); await nap(30); }
        now.classList.remove('typing');
        await nap(3200);
      }
    })();
  }

  // The demo: one Claude Code conversation plays itself. Each prompt is typed, then imr's status line,
  // the ladder and the trail move to the model it was routed to. Older turns scroll off the top.
  const cc = $('.cc');
  if (cc) {
    const steps = $$('.cc-step', cc);
    const input = $('.cc-input', cc);
    const typed = $('.cc-typed', cc);
    const status = $('.cc-status', cc);
    const st = $('.cc-st', cc);
    const rungs = $$('.rung');
    const whyT = $('.why-t');
    const trail = $('.trail');
    const line = $('.trail-l');
    const LV = { fable: 0, opus: 1, sonnet: 2, haiku: 3 };
    const at = (i, m) => [4 + (steps.length > 1 ? (i / (steps.length - 1)) * 92 : 0), 10 + LV[m] * (80 / 3)];
    const pts = [];
    const dot = (i, m) => {
      const [x, y] = at(i, m);
      pts.push(x.toFixed(1) + ',' + y.toFixed(1));
      line.setAttribute('points', pts.join(' '));
      const d = document.createElement('i');
      d.className = 'dot m-' + m;
      d.style.setProperty('--x', x.toFixed(1));
      d.style.setProperty('--y', y.toFixed(1));
      trail.appendChild(d);
    };
    const light = (m) => rungs.forEach((r) => r.classList.toggle('on', r.dataset.m === m));
    if (still) {
      steps.forEach((s, i) => dot(i, s.dataset.m));
      light(steps[steps.length - 1].dataset.m);
    } else {
      let live = false;
      onScreen(cc, (v) => { live = v; }, '0px 0px -10% 0px');
      const nap = async (ms) => { await wait(ms); while (!live) await wait(250); };
      const counts = {};
      const reset = () => {
        steps.forEach((s) => s.classList.remove('shown', 'on'));
        $$('.cc-a', cc).forEach((a) => a.classList.remove('shown'));
        $$('.dot', trail).forEach((d) => d.remove());
        pts.length = 0;
        line.setAttribute('points', '');
        rungs.forEach((r) => { counts[r.dataset.m] = 0; $('.rung-n', r).textContent = '0'; r.classList.remove('on'); });
        ORDER.forEach((k) => status.classList.remove('m-' + k));
        st.textContent = 'imr · waiting for a prompt';
        whyT.textContent = 'Nothing routed yet.';
      };
      const type = async (text) => {
        input.classList.add('typing');
        for (let k = 1; k <= text.length; k++) { typed.textContent = text.slice(0, k); await nap(text.length > 60 ? 18 : 42); }
        await nap(420);
        input.classList.remove('typing');
        typed.textContent = '';
      };
      cc.classList.add('go');
      (async () => {
        for (;;) {
          reset();
          await nap(900);
          let i = 0;
          for (const s of steps) {
            await type($('.cc-u', s).textContent);
            const m = s.dataset.m;
            steps.forEach((x) => x.classList.remove('on'));
            s.classList.add('shown', 'on');
            st.textContent = s.dataset.st;
            setModelClass(status, m);
            status.classList.remove('flash'); void status.offsetWidth; status.classList.add('flash');
            light(m);
            counts[m] += 1;
            $('.rung-n', rungs.find((r) => r.dataset.m === m)).textContent = String(counts[m]);
            whyT.textContent = s.dataset.why;
            dot(i++, m);
            await nap(650);
            $('.cc-a', s).classList.add('shown');
            await nap(2200);
          }
          await nap(6000);
        }
      })();
    }
  }

  // One conversation: the messages arrive one at a time while the panel is on screen.
  const chat = $('.chat');
  if (chat && !still) {
    const items = $$('li', chat);
    let live = false;
    onScreen(chat, (v) => { live = v; }, '0px 0px -15% 0px');
    const nap = async (ms) => { await wait(ms); while (!live) await wait(250); };
    chat.classList.add('go');
    (async () => {
      for (;;) {
        await nap(300);
        for (const it of items) { it.classList.add('shown'); await nap(it.classList.contains('pause') ? 900 : 1400); }
        await nap(5000);
        items.forEach((it) => it.classList.remove('shown'));
        await nap(700);
      }
    })();
  }

  // Proof figures count up when they come into view.
  const figs = $('.figs');
  if (figs && !still && 'IntersectionObserver' in window) {
    const ints = $$('.i', figs);
    const parts = ints.map((el) => {
      const d = Number(el.dataset.d); const v = Number(el.dataset.v);
      return { el, f: el.nextElementSibling, d, v, s: el.dataset.s || '' };
    });
    const paint = (p, x) => {
      const [a, b] = x.toFixed(p.d).split('.');
      p.el.textContent = a;
      p.f.textContent = '.' + b + p.s;
    };
    parts.forEach((p) => paint(p, 0));
    const fo = new IntersectionObserver((e) => {
      if (!e[0].isIntersecting) return;
      fo.disconnect();
      parts.forEach((p, k) => setTimeout(() => tween(0, p.v, 1400, (x) => paint(p, x)), k * 180));
    }, { threshold: 0.3 });
    fo.observe(figs);
  }

  // Tools: one name in the sentence is lit at a time, with its line below.
  const names = $$('.nm');
  const uses = $$('.uses > div');
  if (names.length) {
    let n = 0;
    const lightName = () => {
      names.forEach((el, j) => el.classList.toggle('lit', j === n));
      const key = names[n].dataset.k;
      uses.forEach((u) => u.classList.toggle('lit', u.dataset.k === key));
    };
    lightName();
    if (!still) setInterval(() => { if (!document.hidden) { n = (n + 1) % names.length; lightName(); } }, 2000);
  }

  // Copy buttons.
  $$('.copy').forEach((b) => b.addEventListener('click', async () => {
    const from = b.dataset.copyFrom ? $(b.dataset.copyFrom) : null;
    const text = from ? from.textContent : b.dataset.copy;
    const was = b.textContent;
    try { await navigator.clipboard.writeText(text); b.textContent = 'Copied'; } catch { b.textContent = 'Select and copy'; }
    setTimeout(() => { b.textContent = was; }, 1600);
  }));

  // The terminal types its three commands once it is on screen.
  const term = $('.term');
  if (term && !still && 'IntersectionObserver' in window) {
    const lines = $$('.ln, .out', term);
    const play = async () => {
      lines.forEach((l) => l.classList.add('wait'));
      for (const l of lines) {
        l.classList.remove('wait');
        if (l.classList.contains('ln')) {
          const full = '$ ' + l.dataset.type;
          l.classList.add('typing');
          for (let k = 2; k <= full.length; k++) { l.textContent = full.slice(0, k); await wait(34); }
          await wait(380);
          l.classList.remove('typing');
        } else {
          await wait(260);
        }
      }
    };
    const to = new IntersectionObserver((e) => {
      if (e[0].isIntersecting) { to.disconnect(); play(); }
    }, { threshold: 0.4 });
    to.observe(term);
  }
})();
