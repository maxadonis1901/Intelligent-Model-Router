// imr's landing page. No library and nothing from the network. Every number shown comes from the
// shipped profiles, the model report, or a real `imr route` run with the balanced profile.
(() => {
  'use strict';
  const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const COLORS = { haiku: '#2ee6ff', sonnet: '#b6ff3b', opus: '#ff7a1a', fable: '#ff2e63' };
  const MODELS = ['haiku', 'sonnet', 'opus', 'fable'];
  // The balanced profile's score lines: Haiku below 0.2, Sonnet to 0.6, Opus to 0.9, Fable above.
  const modelFor = (c) => (c < 0.2 ? 'haiku' : c < 0.6 ? 'sonnet' : c < 0.9 ? 'opus' : 'fable');

  // ---------------------------------------------------------------- headline, word by word
  const h1 = $('h1.split');
  if (h1) {
    let i = 0;
    const walk = (node) => {
      for (const child of [...node.childNodes]) {
        if (child.nodeType === 3) {
          const parts = child.textContent.split(/(\s+)/);
          const frag = document.createDocumentFragment();
          for (const p of parts) {
            if (!p) continue;
            if (/^\s+$/.test(p)) { frag.append(p); continue; }
            const w = document.createElement('span');
            w.className = 'w';
            w.style.setProperty('--i', i++);
            w.textContent = p;
            frag.append(w);
          }
          child.replaceWith(frag);
        } else if (child.classList && child.classList.contains('typo')) {
          child.classList.add('w');
          child.style.setProperty('--i', i++);
        } else {
          walk(child);
        }
      }
    };
    walk(h1);
  }

  // ---------------------------------------------------------------- scroll progress
  const bar = $('.heatbar');
  const onScroll = () => {
    const max = document.documentElement.scrollHeight - innerHeight;
    bar.style.setProperty('--progress', max > 0 ? (scrollY / max).toFixed(4) : 0);
  };
  addEventListener('scroll', onScroll, { passive: true });
  onScroll();

  // ---------------------------------------------------------------- the router, in the hero
  const canvas = $('.router');
  if (canvas) router(canvas);

  function router(cv) {
    const ctx = cv.getContext('2d');
    const hero = cv.parentElement;
    // Labelled prompts carry the score the real model gives them (imr route, and the model report)
    const words = [['what are my upcoming tasks', 0.01], ['hi', 0.0], ['capital of Australia?', 0.02],
      ['rename usr to user', 0.04], ['unit test for parse_date', 0.36], ['why does it re-render?', 0.43],
      ['rate-limit the login', 0.68], ['multi-tenant RLS migration', 0.84], ['prove the queue linearizable', 0.91],
      ['sharded rate limiter', 0.95]];
    let w = 0, h = 0, dpr = 1, gateX = 0, lanes = [], dots = [], running = true, last = 0, spawn = 0;
    const mouse = { x: -9999, y: -9999 };

    const layout = () => {
      dpr = Math.min(devicePixelRatio || 1, 2);
      w = hero.clientWidth; h = hero.clientHeight;
      cv.width = w * dpr; cv.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
      const narrow = w < 960;
      gateX = narrow ? w * 0.42 : w * 0.62;
      const legend = $$('.lanes-legend span');
      const top = hero.getBoundingClientRect().top;
      lanes = MODELS.map((m, k) => {
        const el = legend[k];
        const r = el && el.offsetParent ? el.getBoundingClientRect() : null;
        const y = r ? r.top - top + r.height / 2 : h * (0.3 + k * 0.14);
        const endX = r ? r.left - 16 : w;
        return { m, y, endX };
      });
    };

    const make = (x) => {
      const named = Math.random() < 0.09 ? words[(Math.random() * words.length) | 0] : null;
      const c = named ? named[1] : Math.random();
      const y0 = h * (0.12 + Math.random() * 0.76);
      return {
        x: x ?? -20 - Math.random() * 80,
        y: y0, y0, off: (Math.random() - 0.5) * 16,
        c, m: modelFor(c), v: 1.4 + Math.random() * 1.6,
        r: 2 + Math.random() * 2.2,
        label: named && named[0],
        trail: [],
      };
    };

    const step = (dt) => {
      spawn += dt;
      const rate = w < 960 ? 90 : 55;
      while (spawn > rate) { spawn -= rate; if (dots.length < 140) dots.push(make()); }
      const mid = h / 2;
      for (const d of dots) {
        const lane = lanes[MODELS.indexOf(d.m)];
        d.x += d.v * dt / 16;
        if (d.x > gateX) {
          // after the gate: ride the lane's curve, faster as it leaves
          const t = Math.min(1, (d.x - gateX) / (lane.endX - gateX));
          d.y = mid + (lane.y - mid) * (3 * t * t * (1 - t) + t * t * t) + d.off * (1 - t);
          d.v = Math.min(d.v + 0.03 * dt / 16, 5);
        } else {
          // before it: drift in from anywhere and funnel into the gate
          const t = Math.max(0, d.x / gateX);
          const target = mid + d.off;
          d.y = d.y0 + (target - d.y0) * (t * t * (3 - 2 * t)) + Math.sin((d.x + d.c * 500) / 70) * 6 * (1 - t);
          const dx = d.x - mouse.x, dy = d.y - mouse.y, dist = Math.hypot(dx, dy);
          if (dist < 120) d.y0 += (dy / (dist || 1)) * (120 - dist) * 0.05;
        }
        d.trail.push(d.x, d.y);
        if (d.trail.length > 28) d.trail.splice(0, 2);
      }
      dots = dots.filter((d) => d.x < (lanes[MODELS.indexOf(d.m)]?.endX ?? w) + 4);
    };

    const draw = (t) => {
      ctx.clearRect(0, 0, w, h);
      // lanes
      for (const l of lanes) {
        const g = ctx.createLinearGradient(gateX, 0, l.endX, 0);
        g.addColorStop(0, 'rgba(255,255,255,0)');
        g.addColorStop(1, COLORS[l.m] + '55');
        ctx.strokeStyle = g; ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(gateX, h / 2);
        ctx.bezierCurveTo(gateX + (l.endX - gateX) * 0.4, h / 2, gateX + (l.endX - gateX) * 0.5, l.y, l.endX, l.y);
        ctx.stroke();
      }
      // the gate: laya
      const pulse = 0.55 + 0.45 * Math.sin(t / 380);
      const gg = ctx.createLinearGradient(0, h * 0.1, 0, h * 0.9);
      gg.addColorStop(0, 'rgba(46,230,255,0)');
      gg.addColorStop(0.5, `rgba(182,255,59,${0.35 + 0.4 * pulse})`);
      gg.addColorStop(1, 'rgba(255,46,99,0)');
      ctx.fillStyle = gg; ctx.fillRect(gateX - 1, h * 0.1, 2, h * 0.8);
      ctx.fillStyle = `rgba(182,255,59,${0.05 + 0.05 * pulse})`;
      ctx.fillRect(gateX - 26, h * 0.1, 52, h * 0.8);
      ctx.font = '600 11px "JetBrains Mono", monospace';
      ctx.fillStyle = 'rgba(182,255,59,.9)';
      ctx.fillText('scores each prompt on your machine', gateX, h * 0.1 - 8);
      // prompts
      for (const d of dots) {
        const hot = d.x > gateX;
        const col = hot ? COLORS[d.m] : '#9aa4d6';
        if (d.trail.length > 4) {
          ctx.beginPath(); ctx.moveTo(d.trail[0], d.trail[1]);
          for (let i = 2; i < d.trail.length; i += 2) ctx.lineTo(d.trail[i], d.trail[i + 1]);
          ctx.strokeStyle = col + (hot ? '66' : '22'); ctx.lineWidth = d.r * 0.9; ctx.lineCap = 'round'; ctx.stroke();
        }
        ctx.beginPath(); ctx.arc(d.x, d.y, d.r * (hot ? 1.25 : 1), 0, Math.PI * 2);
        ctx.fillStyle = col; ctx.shadowColor = col; ctx.shadowBlur = hot ? 14 : 0; ctx.fill(); ctx.shadowBlur = 0;
        // a prompt's words and score show once laya has scored it, clear of the chip and the lane tags
        if (d.label && d.x > gateX + 60 && d.x < lanes[MODELS.indexOf(d.m)].endX - 190) {
          ctx.font = '500 11px "JetBrains Mono", monospace'; ctx.textAlign = 'left';
          ctx.fillStyle = col;
          ctx.fillText(`${d.label} · ${d.c.toFixed(2)}`, d.x + 8, d.y - 8);
        }
      }
      // the chip every prompt passes through
      const cy = h / 2;
      ctx.save();
      ctx.shadowColor = '#b6ff3b'; ctx.shadowBlur = 30 + 20 * pulse;
      ctx.fillStyle = '#0e1433'; ctx.strokeStyle = `rgba(182,255,59,${0.6 + 0.4 * pulse})`; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.roundRect(gateX - 34, cy - 20, 68, 40, 10); ctx.fill(); ctx.stroke();
      ctx.restore();
      ctx.font = '700 13px "JetBrains Mono", monospace';
      ctx.fillStyle = '#eaf0ff'; ctx.textAlign = 'center'; ctx.textBaseline = 'middle';
      ctx.fillText('laya', gateX, cy + 1);
      ctx.textBaseline = 'alphabetic';
    };

    const loop = (t) => {
      if (!running) return;
      const dt = Math.min(48, t - (last || t)); last = t;
      step(dt); draw(t);
      requestAnimationFrame(loop);
    };

    layout();
    for (let i = 0; i < 70; i++) { const d = make(Math.random() * w * 0.95); dots.push(d); }
    if (still) {
      for (let i = 0; i < 40; i++) step(16);
      draw(0);
    } else {
      requestAnimationFrame(loop);
      new IntersectionObserver(([e]) => {
        const was = running; running = e.isIntersecting && !document.hidden;
        if (running && !was) { last = 0; requestAnimationFrame(loop); }
      }).observe(hero);
      document.addEventListener('visibilitychange', () => {
        const was = running; running = !document.hidden;
        if (running && !was) { last = 0; requestAnimationFrame(loop); }
      });
      hero.addEventListener('pointermove', (e) => { const r = hero.getBoundingClientRect(); mouse.x = e.clientX - r.left; mouse.y = e.clientY - r.top; });
      hero.addEventListener('pointerleave', () => { mouse.x = mouse.y = -9999; });
    }
    let rt;
    addEventListener('resize', () => { clearTimeout(rt); rt = setTimeout(() => { layout(); if (still) draw(0); }, 120); });
    document.fonts?.ready.then(layout);
  }

  // ---------------------------------------------------------------- ticker: twice, for a seamless loop
  const track = $('.ticker-track');
  if (track && !still) track.append(...[...track.children].map((n) => { const c = n.cloneNode(true); c.setAttribute('aria-hidden', 'true'); return c; }));

  // ---------------------------------------------------------------- count up
  const countUp = (el) => {
    const to = parseFloat(el.dataset.count), dec = +(el.dataset.dec || 0), suf = el.dataset.suffix || '';
    if (still) { el.textContent = to.toFixed(dec) + suf; return; }
    const t0 = performance.now(), dur = 1400;
    const tick = (t) => {
      const p = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - p, 4);
      el.textContent = (to * e).toFixed(dec) + suf;
      if (p < 1) requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  };

  // ---------------------------------------------------------------- reveal on scroll
  const reveals = $$('.sec-head, .console, .profiles, .mixer, .step, .stat, .chart, .tool, .private, .term, .faq details, .final h2');
  reveals.forEach((el) => el.classList.add('reveal'));
  const grow = (root) => {
    $$('.bar, .hbar', root).forEach((b, k) => {
      b.style.setProperty('--d', `${k * 0.12}s`);
      // spread bars sit on a 0–30% axis; the routing bars on 0–60%
      b.style.setProperty('--h', b.classList.contains('bar') ? (+b.dataset.v / 30) * 100 : (+b.dataset.v / 60) * 100);
    });
  };
  const io = new IntersectionObserver((entries) => {
    for (const e of entries) {
      if (!e.isIntersecting) continue;
      const el = e.target;
      el.classList.add('in');
      $$('[data-count]', el).forEach(countUp);
      if (el.matches('.chart')) grow(el);
      if (el.matches('.term')) typeTerminal(el);
      io.unobserve(el);
    }
  }, { threshold: 0.18, rootMargin: '0px 0px -6% 0px' });
  reveals.forEach((el, k) => { el.style.transitionDelay = `${(k % 3) * 90}ms`; io.observe(el); });
  $$('.hero-facts [data-count]').forEach((el) => setTimeout(() => countUp(el), 900));

  // ---------------------------------------------------------------- try a prompt
  const SAMPLES = [
    ['what are my upcoming tasks', 'agent tool use', 97, 0.01, 'medium'],
    ['rename the variable usr to user in auth.py', 'backend logic', 85, 0.04, 'medium'],
    ['write a unit test for the parse_date helper', 'testing', 99, 0.36, 'high'],
    ["Why does my React component re-render every time the parent's state changes?", 'debugging', 96, 0.43, 'high'],
    ['add rate limiting to the login endpoint so brute force attempts get blocked', 'security', 88, 0.68, 'high'],
    ['migrate our Postgres schema to support multi-tenant row level security without downtime', 'data sql', 77, 0.84, 'high'],
    ['Design a sharded, multi-region rate limiter that stays correct under clock skew', 'architecture planning', 70, 0.95, 'xhigh'],
    ['prove that this lock-free queue is linearizable under the C++ memory model', 'math quant', 76, 0.91, 'xhigh'],
  ];
  const BANDS = { haiku: 'below 0.2', sonnet: '0.2 to 0.6', opus: '0.6 to 0.9', fable: 'above 0.9' };
  const NAMES = { haiku: 'Haiku', sonnet: 'Sonnet', opus: 'Opus', fable: 'Fable' };
  const picks = $('.picks');
  if (picks) {
    const readout = $('.readout');
    const gauge = $('.gauge');
    let typer;
    const show = (k, focus) => {
      const [text, type, sure, c, effort] = SAMPLES[k];
      const m = modelFor(c);
      $$('.pick', picks).forEach((b, j) => { b.setAttribute('aria-checked', String(j === k)); b.tabIndex = j === k ? 0 : -1; });
      if (focus) picks.children[k].focus();
      // on a phone the prompts are one sideways strip: keep the chosen one in view, without moving the page
      if (picks.scrollWidth > picks.clientWidth) {
        const left = picks.children[k].getBoundingClientRect().left - picks.getBoundingClientRect().left;
        picks.scrollTo({ left: picks.scrollLeft + left - 12, behavior: still ? 'auto' : 'smooth' });
      }
      const typed = $('.typed', readout);
      clearInterval(typer);
      if (still) typed.textContent = text;
      else {
        typed.textContent = ''; let i = 0;
        typer = setInterval(() => { typed.textContent = text.slice(0, ++i); if (i >= text.length) clearInterval(typer); }, Math.max(8, 500 / text.length));
      }
      gauge.style.setProperty('--g', c);
      const val = $('.needle-val', gauge);
      const from = parseFloat(val.textContent) || 0, t0 = performance.now();
      const run = (t) => { const p = Math.min(1, (t - t0) / 1100), e = 1 - Math.pow(1 - p, 3); val.textContent = (from + (c - from) * e).toFixed(2); if (p < 1) requestAnimationFrame(run); };
      still ? (val.textContent = c.toFixed(2)) : requestAnimationFrame(run);
      $$('.zone', gauge).forEach((z) => z.classList.toggle('on', z.classList.contains(`z-${m}`)));
      const set = (sel, v) => { const el = $(sel, readout); el.textContent = v; el.classList.remove('flash'); void el.offsetWidth; el.classList.add('flash'); };
      set('.v-type', type);
      set('.v-sure', `${sure}%`);
      set('.v-model', NAMES[m]);
      set('.v-effort', effort);
      readout.style.setProperty('--c', COLORS[m]);
      $('.v-model', readout).style.setProperty('--c', COLORS[m]);
      $('.why', readout).textContent = `Scored ${c.toFixed(2)}: in the ${NAMES[m]} band (${BANDS[m]}) of the balanced profile, so ${NAMES[m]} answers.`;
    };
    SAMPLES.forEach(([text, , , c], k) => {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'pick'; b.setAttribute('role', 'radio');
      b.style.setProperty('--c', COLORS[modelFor(c)]);
      b.textContent = text;
      b.title = text;
      b.addEventListener('click', () => { stopAuto(); show(k); });
      picks.append(b);
    });
    picks.addEventListener('keydown', (e) => {
      const k = $$('.pick', picks).findIndex((b) => b.getAttribute('aria-checked') === 'true');
      const d = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[e.key];
      if (d) { e.preventDefault(); stopAuto(); show((k + d + SAMPLES.length) % SAMPLES.length, true); }
    });
    // Cycles through the prompts until someone picks one
    let auto, at = 3;
    const stopAuto = () => clearInterval(auto);
    show(at);
    if (!still) {
      new IntersectionObserver(([e]) => {
        stopAuto();
        if (e.isIntersecting && !picks.dataset.touched) auto = setInterval(() => { at = (at + 1) % SAMPLES.length; show(at); }, 3600);
      }, { threshold: 0.4 }).observe($('.console'));
      picks.addEventListener('pointerdown', () => { picks.dataset.touched = '1'; }, { once: true });
      picks.addEventListener('keydown', () => { picks.dataset.touched = '1'; }, { once: true });
    }
  }

  // ---------------------------------------------------------------- profiles
  // From the shipped profiles: share of a balanced mix of prompts per model, and its cost against
  // sending every prompt to Opus (3 input tokens per output token, list prices).
  const PROFILES = {
    'best-quality': { cost: 1.3083, mix: { haiku: 0, sonnet: 0.1833, opus: 0.4167, fable: 0.4 }, say: 'No Haiku. The hardest 40% go to Fable. Security and architecture never below Opus. It costs more than all-Opus, and buys the strongest answers.' },
    balanced: { cost: 0.7089, mix: { haiku: 0.1917, sonnet: 0.4083, opus: 0.3, fable: 0.1 }, say: 'Easy prompts to Haiku, most to Sonnet and Opus, and the hardest 10% to Fable, which is stronger than Opus. Still cheaper than all-Opus.' },
    'save-money': { cost: 0.385, mix: { haiku: 0.4, sonnet: 0.45, opus: 0.15, fable: 0 }, say: 'The easiest 40% to Haiku, the hardest 15% to Opus, no Fable.' },
    'max-savings': { cost: 0.24, mix: { haiku: 0.6, sonnet: 0.35, opus: 0.05, fable: 0 }, say: 'The easiest 60% to Haiku, only the hardest 5% to Opus, no Fable.' },
  };
  const tabs = $$('.profiles button');
  if (tabs.length) {
    const num = $('.cost-num'), body = $('.mix-table tbody'), say = $('.mix-summary');
    let shown = 71;
    const pick = (name, focus) => {
      const p = PROFILES[name];
      tabs.forEach((t) => { const on = t.dataset.p === name; t.setAttribute('aria-selected', String(on)); t.tabIndex = on ? 0 : -1; if (on && focus) t.focus(); });
      MODELS.forEach((m) => {
        const seg = $(`.s-${m}`), share = p.mix[m];
        seg.style.setProperty('--w', Math.max(share, 0.0001));
        seg.toggleAttribute('data-zero', share === 0);
        $('span', seg).textContent = share >= 0.08 ? `${NAMES[m]} ${Math.round(share * 100)}%` : '';
      });
      body.replaceChildren(...MODELS.filter((m) => p.mix[m] > 0).map((m) => {
        const tr = document.createElement('tr'), a = document.createElement('td'), b = document.createElement('td');
        a.textContent = NAMES[m]; a.style.setProperty('--c', COLORS[m]); b.textContent = `${(p.mix[m] * 100).toFixed(1)}%`;
        tr.append(a, b); return tr;
      }));
      say.textContent = p.say;
      const to = Math.round(p.cost * 100), from = shown, t0 = performance.now();
      shown = to;
      if (still) { num.textContent = to; return; }
      const run = (t) => { const q = Math.min(1, (t - t0) / 900), e = 1 - Math.pow(1 - q, 3); num.textContent = Math.round(from + (to - from) * e); if (q < 1) requestAnimationFrame(run); };
      requestAnimationFrame(run);
    };
    tabs.forEach((t) => t.addEventListener('click', () => pick(t.dataset.p)));
    $('.profiles').addEventListener('keydown', (e) => {
      const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
      if (!d) return;
      const k = tabs.findIndex((t) => t.getAttribute('aria-selected') === 'true');
      pick(tabs[(k + d + tabs.length) % tabs.length].dataset.p, true);
    });
    pick('balanced');
  }

  // ---------------------------------------------------------------- terminal
  function typeTerminal(term) {
    const lines = $$('.ln, .out', term);
    if (still) { lines.forEach((l) => { if (l.classList.contains('ln')) l.textContent = l.dataset.type; l.classList.add('show'); }); return; }
    let k = 0;
    const next = () => {
      const l = lines[k++];
      if (!l) return;
      if (l.classList.contains('out')) { l.classList.add('show'); setTimeout(next, 380); return; }
      const text = l.dataset.type; let i = 0;
      l.classList.add('typing');
      const iv = setInterval(() => {
        l.textContent = text.slice(0, ++i);
        if (i >= text.length) { clearInterval(iv); l.classList.remove('typing'); setTimeout(next, 420); }
      }, 38);
    };
    setTimeout(next, 300);
  }

  // ---------------------------------------------------------------- copy buttons
  $$('[data-copy]').forEach((b) => b.addEventListener('click', async () => {
    const label = $('.copied', b);
    try { await navigator.clipboard.writeText(b.dataset.copy); label.textContent = 'Copied'; }
    catch { label.textContent = 'Select and copy'; }
    b.classList.add('done');
    setTimeout(() => { b.classList.remove('done'); label.textContent = 'Copy'; }, 1800);
  }));

  if (still || !matchMedia('(hover: hover)').matches) return;

  // ---------------------------------------------------------------- pointer effects
  $$('.magnetic').forEach((el) => {
    el.addEventListener('pointermove', (e) => {
      const r = el.getBoundingClientRect();
      el.style.setProperty('--mx', `${(e.clientX - r.left - r.width / 2) * 0.12}px`);
      el.style.setProperty('--my', `${(e.clientY - r.top - r.height / 2) * 0.25}px`);
    });
    el.addEventListener('pointerleave', () => { el.style.setProperty('--mx', '0px'); el.style.setProperty('--my', '0px'); });
  });
  $$('.tilt').forEach((el) => {
    el.addEventListener('pointermove', (e) => {
      const r = el.getBoundingClientRect();
      el.style.setProperty('--ry', `${((e.clientX - r.left) / r.width - 0.5) * 10}deg`);
      el.style.setProperty('--rx', `${-((e.clientY - r.top) / r.height - 0.5) * 10}deg`);
    });
    el.addEventListener('pointerleave', () => { el.style.setProperty('--rx', '0deg'); el.style.setProperty('--ry', '0deg'); });
  });
  $$('.glow').forEach((el) => el.addEventListener('pointermove', (e) => {
    const r = el.getBoundingClientRect();
    el.style.setProperty('--x', `${e.clientX - r.left}px`);
    el.style.setProperty('--y', `${e.clientY - r.top}px`);
  }));
})();
