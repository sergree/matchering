// Static line art. Redraw only when the header changes size.
function drawWaves(canvas) {
  const scale = Math.min(2, window.devicePixelRatio || 1);
  const w = canvas.clientWidth;
  const h = canvas.clientHeight;
  canvas.width = Math.round(w * scale);
  canvas.height = Math.round(h * scale);
  const ctx = canvas.getContext('2d');
  ctx.scale(scale, scale);
  let seed = 231;
  function random() {
    seed = seed * 16807 % 2147483647;
    return seed / 2147483647;
  }
  const mobile = !window.matchMedia('(min-width: 580px)').matches;
  const length = mobile ? w * 0.49 : w / 2 - Math.min(w * 0.345, 238) + Math.min(w * 0.15, 110);
  const wave = mobile ? Math.min(0.6, 0.24 * w / h) : Math.min(1, w / 870 + 0.1);
  const lines = mobile ? 52 : 80;
  const dots = mobile ? 12 : 21;
  const step = mobile ? 1 : 2;
  ctx.globalCompositeOperation = 'lighter';
  for (const right of [false, true]) {
    ctx.save();
    if (right) {
      ctx.translate(w, 0);
      ctx.scale(-1, 1);
    }
    const gradient = ctx.createLinearGradient(0, 0, length, 0);
    const color = right ? '161,192,226' : '255,191,34';
    for (const [stop, alpha] of [[0, 0.65], [0.35, 1], [0.6, 0.48], [0.81, 0.08], [1, 0]]) {
      gradient.addColorStop(stop, 'rgba(' + color + ',' + alpha + ')');
    }
    ctx.strokeStyle = ctx.fillStyle = gradient;
    for (let i = 0; i < lines; i++) {
      const t = i / (lines - 1);
      const amp = (0.62 + 0.38 * Math.sin(t * Math.PI)) * wave;
      const twist = (right ? -0.5 : 0) + 2.45 * t;
      const y = x => h * (right ? 0.48 : 0.46) + h * amp * (
        0.23 * Math.sin(7 * x + twist) * Math.cos(2.2 * x) +
        0.15 * Math.sin(13 * x - twist * 1.65 + 0.8) * (1 - 0.7 * x) +
        (t - 0.5) * 0.29 * Math.sin(10 * x - 1.5)
      ) * (right ? -1 : 1);
      ctx.lineWidth = i % 11 === 0 ? 1.1 : 0.65;
      ctx.globalAlpha = i % 11 === 0 ? 0.52 : 0.24;
      ctx.beginPath();
      for (let x = 0; x <= length; x += step) ctx.lineTo(x, y(x / length));
      ctx.stroke();
      for (let n = 0; n < dots; n++) {
        const x = random();
        const radius = random() ** 3 * 1.5 + 0.25;
        ctx.globalAlpha = random() * 0.68;
        ctx.fillRect(x * length, y(x) + (random() - 0.5) * h * random(), radius, radius);
      }
    }
    ctx.restore();
  }
}

const waves = document.querySelector('#waves');
new ResizeObserver(() => drawWaves(waves)).observe(waves);

const notice = document.querySelector('#notice');
let clearNotice;
for (const button of document.querySelectorAll('[data-copy]')) {
  button.hidden = !navigator.clipboard;
  const target = document.getElementById(button.dataset.copy);
  button.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(target.href || target.textContent);
      button.classList.add('copied');
      notice.textContent = target.href ? 'Link copied' : 'Command copied';
      setTimeout(() => button.classList.remove('copied'), 1800);
    } catch {
      notice.textContent = 'Copy unavailable. Select the text or copy the link manually.';
    }
    clearTimeout(clearNotice);
    clearNotice = setTimeout(() => { notice.textContent = ''; }, 2500);
  });
}

function setupDemo() {
  const terminal = document.querySelector('.terminal object');
  const svg = terminal.contentDocument?.documentElement;
  const button = document.querySelector('#replay');
  const position = document.querySelector('#demo-position');
  const label = button.querySelector('span');
  const icon = button.querySelector('use');
  if (!svg || svg.nodeName !== 'svg' || !svg.getAnimations) return;
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)');
  let animations = [];
  let visible = false;
  let auto = true;
  let frame;
  let duration;

  function progress() {
    const clock = animations[0];
    position.value = clock.currentTime / duration * 100;
    if (clock.playState === 'running') frame = requestAnimationFrame(progress);
  }

  function show(text, symbol) {
    label.textContent = text;
    icon.setAttribute('href', '#i-' + symbol);
  }

  function play() {
    animations.forEach(animation => animation.play());
    show('Pause demo', 'pause');
    cancelAnimationFrame(frame);
    progress();
  }

  function pause() {
    cancelAnimationFrame(frame);
    animations.forEach(animation => animation.pause());
    show('Resume demo', 'play');
  }

  function reset() {
    cancelAnimationFrame(frame);
    animations = svg.getAnimations({ subtree: true });
    button.hidden = position.hidden = reduced.matches || !animations.length;
    if (button.hidden) return;
    duration = animations[0].effect.getTiming().duration;
    position.value = 0;
    animations[0].onfinish = () => {
      auto = false;
      position.value = 100;
      show('Replay demo', 'play');
    };
    show('Play demo', 'play');
    if (visible && auto) play();
  }

  reset();
  reduced.addEventListener('change', reset);
  button.addEventListener('click', () => {
    auto = false;
    if (animations[0].playState === 'running') pause();
    else play();
  });
  position.addEventListener('input', () => {
    auto = false;
    pause();
    const time = duration * position.valueAsNumber / 100;
    for (const animation of animations) {
      if (time === duration) animation.finish();
      else animation.currentTime = time;
    }
  });
  new IntersectionObserver(([entry]) => {
    visible = entry.intersectionRatio >= 0.6;
    if (button.hidden) return;
    if (visible && auto) play();
    if (!visible && animations[0].playState === 'running') {
      pause();
      auto = true;
    }
  }, { threshold: 0.6 }).observe(terminal);
}

window.addEventListener('load', setupDemo);
