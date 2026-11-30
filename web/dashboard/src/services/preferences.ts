import type { UiLanguage } from '../i18n';

/** Settings that change how the live assistant behaves. All are wired to real behaviour in LiveAssistant. */
export interface LivePrefs {
  /** Obstacle warnings from the backend risk layer (off: none are shown or spoken). */
  alertsOn: boolean;
  /** Speak warnings with the app voice (off: warning tone only). */
  speakAlerts: boolean;
  /** The camera points where the user walks: enables named obstacle warnings, not only "very close". */
  facingForward: boolean;
  /** Decide the camera direction automatically: a phone's back camera ('environment') is taken to point where the user
   *  walks; any other camera is "unknown". When false, ``facingForward`` is the user's explicit choice. */
  facingAuto: boolean;
  /** Voice-activity listening: just talk, no button. */
  handsFree: boolean;
  /** Microphone capture allowed. Off: the microphone is released (not merely paused); the camera keeps streaming. */
  micOn: boolean;
  /** Speak answers and status with the app voice. */
  speakAnswers: boolean;
  /** Answers in the natural voice made on the laptop (Kokoro: English, French). Off: this device's
   *  own voice, as before (Piper when the device has none for the language). Warnings keep the fastest voice. */
  naturalVoice: boolean;
  /** Short tones when listening starts again and when a question was heard. */
  cues: boolean;
  /** Screen-reader mode: the app voice is silent; answers, warnings and status go to the screen reader. */
  screenReader: boolean;
  /** Low Power Mode: no on-device smooth preview (server-redacted frames only), 960x540 capture at 10 frames/s.
   *  Obstacle sampling, warnings, voice, text memory and face privacy are unchanged. */
  lowPower: boolean;
}
export const DEFAULT_LIVE_PREFS: LivePrefs = {
  alertsOn: true, speakAlerts: true, facingForward: false, facingAuto: true, handsFree: true, micOn: true, speakAnswers: true, naturalVoice: true, cues: true, screenReader: false, lowPower: false,
};

export interface Preferences extends LivePrefs {
  language: UiLanguage;
  /** Let Whisper detect the spoken language instead of using the chosen one. */
  autoDetect: boolean;
  theme: 'system' | 'light' | 'dark';
  textSize: 'standard' | 'large' | 'xlarge';
  motion: 'system' | 'reduce';
}
export const DEFAULT_PREFERENCES: Preferences = {
  ...DEFAULT_LIVE_PREFS, language: 'en', autoDetect: false, theme: 'system', textSize: 'standard', motion: 'system',
};

const KEY = 'worldoutloud.preferences';
const CHOICES: { [K in keyof Preferences]?: readonly unknown[] } = {
  language: ['en', 'fr', 'ar'], theme: ['system', 'light', 'dark'], textSize: ['standard', 'large', 'xlarge'], motion: ['system', 'reduce'],
};

/** Per-browser convenience only (never media, transcripts or credentials). Invalid or missing values fall back to defaults. */
export function loadPreferences(): Preferences {
  let stored: Record<string, unknown> = {};
  try { stored = JSON.parse(localStorage.getItem(KEY) ?? '{}') ?? {}; } catch { stored = {}; }
  const result: Preferences = { ...DEFAULT_PREFERENCES };
  for (const key of Object.keys(DEFAULT_PREFERENCES) as (keyof Preferences)[]) {
    const value = stored[key], fallback = DEFAULT_PREFERENCES[key];
    const valid = typeof fallback === 'boolean' ? typeof value === 'boolean' : (CHOICES[key] ?? []).includes(value);
    if (valid) (result as unknown as Record<string, unknown>)[key] = value;
  }
  return result;
}
export function savePreferences(value: Preferences) {
  try { localStorage.setItem(KEY, JSON.stringify(value)); } catch { /* private mode: settings last for this visit */ }
}
export function livePrefs(value: Preferences): LivePrefs {
  const { alertsOn, speakAlerts, facingForward, facingAuto, handsFree, micOn, speakAnswers, naturalVoice, cues, screenReader, lowPower } = value;
  return { alertsOn, speakAlerts, facingForward, facingAuto, handsFree, micOn, speakAnswers, naturalVoice, cues, screenReader, lowPower };
}
