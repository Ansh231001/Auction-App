"use client";

class SoundEngine {
  private ctx: AudioContext | null = null;
  public enabled = true;

  private getContext(): AudioContext | null {
    if (!this.enabled || typeof window === "undefined") return null;
    if (!this.ctx) {
      const AC = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
      if (AC) this.ctx = new AC();
    }
    if (this.ctx && this.ctx.state === "suspended") {
      this.ctx.resume().catch(() => {});
    }
    return this.ctx;
  }

  private tone(freq: number, duration: number, type: OscillatorType = "sine", gainVal = 0.08, delay = 0) {
    const ctx = this.getContext();
    if (!ctx) return;
    const now = ctx.currentTime + delay;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();
    osc.type = type;
    osc.frequency.setValueAtTime(freq, now);
    gain.gain.setValueAtTime(gainVal, now);
    gain.gain.exponentialRampToValueAtTime(0.001, now + duration);
    osc.connect(gain);
    gain.connect(ctx.destination);
    osc.start(now);
    osc.stop(now + duration);
  }

  playBid() {
    this.tone(660, 0.11, "triangle", 0.09, 0);
    this.tone(880, 0.14, "triangle", 0.07, 0.06);
  }

  playOutbid() {
    this.tone(420, 0.14, "sawtooth", 0.05, 0);
    this.tone(310, 0.18, "sawtooth", 0.05, 0.09);
  }

  playTick() {
    this.tone(980, 0.06, "sine", 0.04, 0);
  }

  playSold() {
    this.tone(523.25, 0.16, "triangle", 0.1, 0);
    this.tone(659.25, 0.16, "triangle", 0.1, 0.1);
    this.tone(783.99, 0.35, "triangle", 0.12, 0.2);
  }

  playUnsold() {
    this.tone(240, 0.25, "sine", 0.09, 0);
    this.tone(180, 0.32, "sine", 0.08, 0.12);
  }
}

export const soundEngine = new SoundEngine();
