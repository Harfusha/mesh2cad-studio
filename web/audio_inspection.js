(() => {
  'use strict';

  // Multi-Modal Real-Time Audio Sonification for 3D Metrology Inspection.
  // Generates pitch-modulated auditory feedback based on surface deviations.

  let audioCtx = null;
  let oscillator = null;
  let gainNode = null;
  let filterNode = null;
  let isRunning = false;
  let lastPulseTime = 0;

  function initAudio() {
    if (audioCtx) return true;
    try {
      const AudioContextClass = window.AudioContext || window.webkitAudioContext;
      if (!AudioContextClass) return false;
      audioCtx = new AudioContextClass();

      oscillator = audioCtx.createOscillator();
      oscillator.type = 'sine';
      oscillator.frequency.setValueAtTime(440, audioCtx.currentTime); // Concert A4

      filterNode = audioCtx.createBiquadFilter();
      filterNode.type = 'lowpass';
      filterNode.frequency.setValueAtTime(1200, audioCtx.currentTime);

      gainNode = audioCtx.createGain();
      gainNode.gain.setValueAtTime(0.0, audioCtx.currentTime);

      oscillator.connect(filterNode);
      filterNode.connect(gainNode);
      gainNode.connect(audioCtx.destination);

      oscillator.start();
      return true;
    } catch (_) {
      audioCtx = null;
      return false;
    }
  }

  function start() {
    if (!initAudio()) return false;
    if (audioCtx.state === 'suspended') {
      audioCtx.resume();
    }
    isRunning = true;
    if (gainNode) {
      gainNode.gain.cancelScheduledValues(audioCtx.currentTime);
      gainNode.gain.linearRampToValueAtTime(0.04, audioCtx.currentTime + 0.05);
    }
    return true;
  }

  function stop() {
    isRunning = false;
    if (gainNode && audioCtx) {
      gainNode.gain.cancelScheduledValues(audioCtx.currentTime);
      gainNode.gain.linearRampToValueAtTime(0.0, audioCtx.currentTime + 0.05);
    }
  }

  function updateDeviation(devMm, tolMm) {
    if (!isRunning || !audioCtx || !oscillator || !gainNode) return;

    if (devMm === null || devMm === undefined || !Number.isFinite(devMm)) {
      gainNode.gain.cancelScheduledValues(audioCtx.currentTime);
      gainNode.gain.linearRampToValueAtTime(0.0, audioCtx.currentTime + 0.05);
      return;
    }

    const tol = Math.max(0.005, Number(tolMm) || 0.05);
    const now = audioCtx.currentTime;

    // Base pitch: 440 Hz (nominal zero deviation)
    let targetFreq = 440.0;
    const absDev = Math.abs(devMm);

    if (absDev <= tol) {
      // Nominal zone: soothing pure 440 Hz
      targetFreq = 440.0;
      gainNode.gain.cancelScheduledValues(now);
      gainNode.gain.linearRampToValueAtTime(0.035, now + 0.03);
    } else if (devMm > tol) {
      // Positive deviation: extra material -> higher frequency (440 to 880 Hz)
      const excess = devMm - tol;
      targetFreq = Math.min(880.0, 440.0 + excess * 300.0);
      gainNode.gain.cancelScheduledValues(now);
      gainNode.gain.linearRampToValueAtTime(0.05, now + 0.03);
    } else {
      // Negative deviation: undercut / missing material -> lower bass frequency (440 down to 180 Hz)
      const deficit = absDev - tol;
      targetFreq = Math.max(180.0, 440.0 - deficit * 200.0);
      gainNode.gain.cancelScheduledValues(now);
      gainNode.gain.linearRampToValueAtTime(0.05, now + 0.03);
    }

    // Critical out-of-tolerance pulse effect
    if (absDev > tol * 2.5) {
      if (now - lastPulseTime > 0.15) {
        lastPulseTime = now;
        gainNode.gain.setValueAtTime(0.08, now);
        gainNode.gain.exponentialRampToValueAtTime(0.01, now + 0.12);
      }
    }

    oscillator.frequency.cancelScheduledValues(now);
    oscillator.frequency.exponentialRampToValueAtTime(Math.max(100.0, targetFreq), now + 0.04);
  }

  const api = {
    start,
    stop,
    isActive() { return isRunning; },
    toggle() {
      if (isRunning) {
        stop();
        return false;
      }
      return start();
    },
    updateDeviation,
  };

  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  if (typeof window !== 'undefined') window.Scan2CADAuditoryInspection = api;
})();
