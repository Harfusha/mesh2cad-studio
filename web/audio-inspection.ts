interface AuditoryInspectionApi {
  start(): boolean;
  stop(): void;
  isActive(): boolean;
  toggle(): boolean;
  updateDeviation(deviationMm: number | null | undefined, toleranceMm: number | null | undefined): void;
}

type AudioInspectionWindow = Window & {
  webkitAudioContext?: typeof AudioContext;
  Scan2CADAuditoryInspection?: AuditoryInspectionApi;
};

(() => {
  // Multi-Modal Real-Time Audio Sonification for 3D Metrology Inspection.
  // Generates pitch-modulated auditory feedback based on surface deviations.

  const browserWindow = window as AudioInspectionWindow;
  let audioContext: AudioContext | null = null;
  let oscillator: OscillatorNode | null = null;
  let gainNode: GainNode | null = null;
  let isRunning = false;
  let lastPulseTime = 0;

  function initAudio(): boolean {
    if (audioContext) return true;
    try {
      const AudioContextClass = browserWindow["AudioContext"] || browserWindow.webkitAudioContext;
      if (!AudioContextClass) return false;
      const context = new AudioContextClass();
      audioContext = context;

      const nextOscillator = context.createOscillator();
      oscillator = nextOscillator;
      nextOscillator.type = 'sine';
      nextOscillator.frequency.setValueAtTime(440, context.currentTime); // Concert A4

      const nextFilter = context.createBiquadFilter();
      nextFilter.type = 'lowpass';
      nextFilter.frequency.setValueAtTime(1200, context.currentTime);

      const nextGain = context.createGain();
      gainNode = nextGain;
      nextGain.gain.setValueAtTime(0, context.currentTime);

      nextOscillator.connect(nextFilter);
      nextFilter.connect(nextGain);
      nextGain.connect(context.destination);

      nextOscillator.start();
      return true;
    } catch {
      audioContext = null;
      return false;
    }
  }

  function start(): boolean {
    if (!initAudio() || !audioContext) return false;
    const context = audioContext;
    if (context.state === 'suspended') void context.resume();
    isRunning = true;
    if (gainNode) {
      gainNode.gain.cancelScheduledValues(context.currentTime);
      gainNode.gain.linearRampToValueAtTime(0.04, context.currentTime + 0.05);
    }
    return true;
  }

  function stop(): void {
    isRunning = false;
    if (gainNode && audioContext) {
      gainNode.gain.cancelScheduledValues(audioContext.currentTime);
      gainNode.gain.linearRampToValueAtTime(0, audioContext.currentTime + 0.05);
    }
  }

  function updateDeviation(deviationMm: number | null | undefined, toleranceMm: number | null | undefined): void {
    if (!isRunning || !audioContext || !oscillator || !gainNode) return;
    if (deviationMm === null || deviationMm === undefined || !Number.isFinite(deviationMm)) {
      gainNode.gain.cancelScheduledValues(audioContext.currentTime);
      gainNode.gain.linearRampToValueAtTime(0, audioContext.currentTime + 0.05);
      return;
    }

    const tolerance = Math.max(0.005, Number(toleranceMm) || 0.05);
    const now = audioContext.currentTime;
    const absoluteDeviation = Math.abs(deviationMm);

    // Base pitch: 440 Hz (nominal zero deviation)
    let targetFrequency = 440;

    if (absoluteDeviation <= tolerance) {
      // Nominal zone: soothing pure 440 Hz
      gainNode.gain.cancelScheduledValues(now);
      gainNode.gain.linearRampToValueAtTime(0.035, now + 0.03);
    } else if (deviationMm > tolerance) {
      // Positive deviation: extra material -> higher frequency (440 to 880 Hz)
      targetFrequency = Math.min(880, 440 + (deviationMm - tolerance) * 300);
      gainNode.gain.cancelScheduledValues(now);
      gainNode.gain.linearRampToValueAtTime(0.05, now + 0.03);
    } else {
      // Negative deviation: undercut / missing material -> lower bass frequency (440 down to 180 Hz)
      targetFrequency = Math.max(180, 440 - (absoluteDeviation - tolerance) * 200);
      gainNode.gain.cancelScheduledValues(now);
      gainNode.gain.linearRampToValueAtTime(0.05, now + 0.03);
    }

    // Critical out-of-tolerance pulse effect
    if (absoluteDeviation > tolerance * 2.5 && now - lastPulseTime > 0.15) {
      lastPulseTime = now;
      gainNode.gain.setValueAtTime(0.08, now);
      gainNode.gain.exponentialRampToValueAtTime(0.01, now + 0.12);
    }

    oscillator.frequency.cancelScheduledValues(now);
    oscillator.frequency.exponentialRampToValueAtTime(Math.max(100, targetFrequency), now + 0.04);
  }

  browserWindow.Scan2CADAuditoryInspection = {
    start,
    stop,
    isActive: () => isRunning,
    toggle: () => {
      if (isRunning) {
        stop();
        return false;
      }
      return start();
    },
    updateDeviation,
  };
})();
