/* Pure bass-onset detector for Party mode beat haptics.

   Audio levels arrive about 20 times a second. A short haptic should mark a new bass hit,
   not every loud frame, so compare the incoming bass energy with a slow moving baseline,
   require a real rise above the minimum level, and enforce a cooldown between pulses.
   No DOM or WebAudio access lives here, which makes the detector easy to test. */
export function createBeatDetector({
  threshold = 0.16,
  rise = 1.45,
  minLevel = 0.18,
  cooldownMs = 280,
  decay = 0.06,
} = {}) {
  let average = 0;
  let lastBeatAt = -Infinity;
  let seeded = false;

  return {
    reset() {
      average = 0;
      lastBeatAt = -Infinity;
      seeded = false;
    },
    push(level, now = performance.now()) {
      const value = Math.max(0, Math.min(1, Number(level) || 0));
      if (value < minLevel) {
        average *= 1 - decay;
        return false;
      }
      if (!seeded) {
        seeded = true;
        average = value;
        return false;
      }
      const baseline = average;
      let beat = false;
      if (now - lastBeatAt >= cooldownMs
          && baseline > 0.05
          && value >= baseline * rise
          && value - baseline >= threshold) {
        lastBeatAt = now;
        beat = true;
      }
      average = average * (1 - decay) + value * decay;
      return beat;
    },
  };
}
