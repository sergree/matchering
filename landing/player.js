// The audio clock drives both loops. Drawing a frame never schedules a sample.
(() => {
  if (!window.AudioContext) return;

  const auto = document.querySelector('#auto');
  const interval = 6;
  document.querySelector('.settings').hidden = false;

  // Only the active pair needs decoded audio in memory
  let context;
  let active;
  let cached;
  let nextStart = 0;

  function clock(time) {
    return Math.floor(time / 60) + ':' + String(Math.floor(time % 60)).padStart(2, '0');
  }

  function setup(panel) {
    const files = panel.querySelector('.files');
    const urls = [...files.querySelectorAll('a')].map(a => a.href);
    const title = panel.querySelector('h2').textContent;
    files.hidden = true;
    panel.append(document.querySelector('#player').content.cloneNode(true));
    const versions = [...panel.querySelectorAll('.versions button')];
    const play = panel.querySelector('.play');
    const status = panel.querySelector('.status');
    const announce = panel.querySelector('.announcement');
    const timeline = panel.querySelector('.timeline');
    const seek = panel.querySelector('.seek');
    const canvas = panel.querySelector('.waveform');
    const elapsed = panel.querySelector('.elapsed');
    const peaks = atob(panel.dataset.peaks);
    // Apply the same headroom to both tracks to preserve their difference in level
    const headroom = 10 ** (-Number(panel.dataset.margin) / 20);
    let duration = Number(panel.dataset.seconds);
    let version = 1;
    let switchAt;
    let position = 0;
    let loading;
    let playback;
    let frame;
    let gesture;

    function draw() {
      const time = gesture?.preview ?? position;
      const label = clock(time);
      if (elapsed.textContent !== label || !seek.hasAttribute('aria-valuetext')) {
        elapsed.textContent = label;
        seek.setAttribute('aria-valuetext', label + ' of ' + clock(Math.round(duration)));
      }
      seek.value = Math.round(1000 * time / duration);

      const width = canvas.clientWidth;
      const height = canvas.clientHeight;
      const scale = window.devicePixelRatio || 1;
      const ctx = canvas.getContext('2d');
      if (canvas.width !== Math.round(width * scale) || canvas.height !== Math.round(height * scale)) {
        canvas.width = Math.round(width * scale);
        canvas.height = Math.round(height * scale);
      }
      ctx.setTransform(scale, 0, 0, scale, 0, 0);
      ctx.clearRect(0, 0, width, height);
      const cursor = width * time / duration;
      const accent = version ? '#fed535' : '#d3deec';
      const count = Math.min(peaks.length, Math.max(1, Math.floor(width / 4)));
      const step = width / count;
      for (let i = 0; i < count; i++) {
        const first = Math.floor(i * peaks.length / count);
        const end = Math.floor((i + 1) * peaks.length / count);
        let peak = 0;
        for (let j = first; j < end; j++) peak = Math.max(peak, peaks.charCodeAt(j));
        const size = 2 + (height - 10) * Math.pow(peak / 255, 0.74);
        const x = step * (i + 0.5);
        ctx.fillStyle = x < cursor ? accent : '#9da9b7';
        ctx.fillRect(x - step * 0.32, (height - size) / 2, step * 0.64, size);
      }
      ctx.fillStyle = accent;
      ctx.fillRect(Math.min(cursor, width - 2), 0, 2, height);
    }

    function update() {
      if (playback) {
        if (auto.checked && context.currentTime >= switchAt) {
          version = 1 - version;
          switchAt = context.currentTime + interval;
          balance();
        }
        position = (playback.offset + Math.max(0, context.currentTime - playback.start)) % duration;
        frame = requestAnimationFrame(update);
      }
      draw();
    }

    function controls() {
      const action = loading ? 'Cancel loading' : playback ? 'Pause' : 'Play';
      play.setAttribute('aria-label', action + ' ' + title);
      play.title = action;
      play.classList.toggle('loading', !!loading);
      play.classList.toggle('playing', !!playback);
      status.textContent = loading ? 'Loading audio...' : '';
    }

    function balance() {
      panel.classList.toggle('mastered', version === 1);
      versions.forEach((button, i) => button.setAttribute('aria-pressed', i === version));
      if (!playback) return;
      const now = context.currentTime;
      playback.channels.forEach(({ volume }, i) => {
        // Hold the instantaneous level even if the previous crossfade is still in flight
        const value = volume.value;
        volume.cancelScheduledValues(now);
        volume.setValueAtTime(value, now);
        volume.linearRampToValueAtTime(i === version ? 1 : 0, now + 0.04);
      });
    }

    function start(fade = 0.1) {
      // Start on a sample boundary so the browser won't blend adjacent samples after a seek
      const when = Math.max(context.currentTime + 0.01, nextStart);
      const start = Math.ceil(when * context.sampleRate) / context.sampleRate;
      const bus = context.createGain();
      // Separate envelopes keep a quick pause from cancelling the fade-in
      const attack = context.createGain();
      attack.gain.value = 0;
      attack.gain.setValueAtTime(0, start);
      attack.gain.linearRampToValueAtTime(headroom, start + fade);
      attack.connect(bus).connect(context.destination);
      const channels = cached.pair.map((buffer, i) => {
        const source = context.createBufferSource();
        source.buffer = buffer;
        source.loop = true;
        source.loopEnd = duration;
        const volume = context.createGain();
        volume.gain.value = i === version ? 1 : 0;
        source.connect(volume).connect(attack);
        source.start(start, position);
        return { source, volume: volume.gain };
      });
      active = stop;
      switchAt = start + interval;
      playback = { channels, bus, start, offset: position };
      controls();
      update();
    }

    function stop() {
      if (active === stop) active = null;
      loading?.abort();
      loading = null;
      if (playback) {
        const { bus, channels, start, offset } = playback;
        const now = context.currentTime;
        const end = now < start ? now : now + 0.016;
        position = (offset + Math.max(0, now - start)) % duration;
        bus.gain.setValueAtTime(1, now);
        bus.gain.linearRampToValueAtTime(0, end);
        nextStart = Math.max(nextStart, end);
        channels.forEach(({ source }) => source.stop(end));
        channels[0].source.onended = () => bus.disconnect();
        playback = null;
        cancelAnimationFrame(frame);
        update();
      }
      controls();
      announce.textContent = '';
    }

    async function listen() {
      active?.();
      active = stop;
      const request = new AbortController();
      const { signal } = request;
      loading = request;
      files.hidden = true;
      controls();
      try {
        context ??= new AudioContext();
        await context.resume();
        if (signal.aborted) return;
        if (cached?.panel !== panel) {
          cached = null;
          announce.textContent = 'Loading audio';
          const pair = await Promise.all(urls.map(async url => {
            const response = await fetch(url, { signal });
            if (!response.ok) throw new Error('Audio unavailable');
            return context.decodeAudioData(await response.arrayBuffer());
          }));
          if (signal.aborted) return;
          duration = Math.min(pair[0].duration, pair[1].duration);
          cached = { panel, pair };
        }
        loading = null;
        start();
        announce.textContent = 'Playing ' + title;
      } catch {
        if (signal.aborted) return;
        stop();
        files.hidden = false;
        status.textContent = 'Try again';
        announce.textContent = "Audio unavailable. Try again or open each MP3 separately.";
      }
    }

    play.addEventListener('click', () => {
      if (playback || loading) {
        const message = loading ? 'Loading canceled' : 'Paused';
        stop();
        announce.textContent = message;
      } else {
        listen();
      }
    });
    versions.forEach((button, i) => button.addEventListener('click', () => {
      auto.checked = false;
      version = i;
      balance();
      draw();
    }));
    auto.addEventListener('change', () => {
      if (playback) switchAt = context.currentTime + interval;
    });

    function seekTo(time) {
      const playing = !!playback;
      if (playing) stop();
      position = Math.min(duration - 0.001, time);
      if (playing) start(0.03);
      else update();
    }
    seek.addEventListener('input', () => seekTo(duration * seek.valueAsNumber / 1000));

    // A native range can jump on touchstart, before the browser decides to scroll.
    // Keep it for keyboard and assistive input. Handle pointers on the timeline.
    function timeAt(event) {
      const { left, width } = timeline.getBoundingClientRect();
      return duration * Math.max(0, Math.min(1, (event.clientX - left) / width));
    }

    timeline.addEventListener('pointerdown', event => {
      if (!event.isPrimary || event.button !== 0) return;
      timeline.setPointerCapture(event.pointerId);
      gesture = { id: event.pointerId, x: event.clientX, y: event.clientY };
      if (event.pointerType !== 'touch') {
        event.preventDefault();
        seek.focus({ preventScroll: true });
        seekTo(timeAt(event));
      }
    });
    timeline.addEventListener('pointermove', event => {
      if (event.pointerId !== gesture?.id) return;
      if (event.pointerType !== 'touch') {
        if (event.clientX !== gesture.x) seekTo(timeAt(event));
        gesture.x = event.clientX;
        return;
      }
      if (gesture.preview === undefined) {
        const dx = Math.abs(event.clientX - gesture.x);
        const dy = Math.abs(event.clientY - gesture.y);
        if (Math.max(dx, dy) < 16) return;
        if (dy >= dx) {
          gesture = null;
          return;
        }
      }
      gesture.preview = timeAt(event);
      draw();
    });
    // Scrolling cancels the pointer without a pointerup. Only commit a completed touch.
    timeline.addEventListener('pointerup', event => {
      if (event.pointerId !== gesture?.id || event.pointerType !== 'touch') return;
      gesture = null;
      seekTo(timeAt(event));
    });
    timeline.addEventListener('lostpointercapture', event => {
      if (event.pointerId !== gesture?.id) return;
      gesture = null;
      draw();
    });

    balance();
    panel.querySelector('.duration').textContent = clock(Math.round(duration));
    update();
    controls();
    new ResizeObserver(draw).observe(canvas);
  }

  document.querySelectorAll('.track').forEach(setup);
  document.addEventListener('visibilitychange', () => {
    if (document.hidden) active?.();
  });
  window.addEventListener('pagehide', () => {
    active?.();
    // A cached page can resume mid-fade when the listener goes back.
    context?.close();
    context = null;
    nextStart = 0;
  });
})();
