import { useState } from 'react';
import { LANGUAGE_NAMES, strings, type UiLanguage } from '../i18n';
import type { AppStrings } from '../appStrings';
import type { Preferences } from '../services/preferences';
import { LocalRequestError, pairingInfo } from '../services/localSession';
import { Icon } from './Icons';

export interface SettingsViewProps {
  a: AppStrings; prefs: Preferences; update: (patch: Partial<Preferences>) => void;
  selectLanguage: (language: UiLanguage) => void; switching: boolean; live: boolean; busy: boolean;
  liveSlot: (element: HTMLElement | null) => void; diagnosticsSlot: (element: HTMLElement | null) => void;
  stop: () => void; phoneAccessPossible: boolean; advanced: () => void; demo: () => void;
  headingRef?: React.Ref<HTMLHeadingElement>;
}

function Switch({ checked, onChange, label, hint, disabled, id }: { checked: boolean; onChange: (value: boolean) => void; label: string; hint?: string; disabled?: boolean; id: string }) {
  return <div className="wl-switch-row">
    <label className="wl-switch"><input type="checkbox" role="switch" checked={checked} disabled={disabled} aria-describedby={hint ? `${id}-hint` : undefined}
      onChange={e => onChange(e.target.checked)}/><span className="wl-switch-track" aria-hidden="true"/><span>{label}</span></label>
    {hint && <p id={`${id}-hint`} className="wl-muted">{hint}</p>}
  </div>;
}
function Choice<T extends string>({ legend, name, value, options, onChange, disabled, hint, hideLegend }: { legend: string; name: string; value: T; options: [T, string, string?][]; onChange: (value: T) => void; disabled?: boolean; hint?: string; hideLegend?: boolean }) {
  return <fieldset className="wl-choice" disabled={disabled} aria-describedby={hint ? `${name}-hint` : undefined}>
    <legend className={hideLegend ? 'wl-visually-hidden' : undefined}>{legend}</legend>
    {options.map(([option, label, lang]) => <label key={option} className={value === option ? 'selected' : ''}>
      <input type="radio" name={name} value={option} checked={value === option} onChange={() => onChange(option)}/><span lang={lang}>{label}</span></label>)}
    {hint && <p id={`${name}-hint`} className="wl-muted">{hint}</p>}
  </fieldset>;
}

/** Laptop only: phone address + single-use pairing code (from the running backend; nothing invented). */
function PhoneAccess({ a }: { a: AppStrings }) {
  const [info, setInfo] = useState<Awaited<ReturnType<typeof pairingInfo>>>(), [message, setMessage] = useState(''), [loading, setLoading] = useState(false);
  const load = async () => {
    setLoading(true); setMessage('');
    try { setInfo(await pairingInfo(new AbortController().signal)); }
    catch (error) { setInfo(undefined); setMessage(error instanceof LocalRequestError && error.status === 404 ? a.phoneOff : error instanceof Error ? error.message : a.phoneOff); }
    finally { setLoading(false); }
  };
  return <>
    <p>{a.phoneIntro}</p>
    <button className="wl-button" onClick={() => void load()} disabled={loading}><Icon name="phone"/>{a.phoneShow}</button>
    {message && <p className="wl-note" role="status">{message}</p>}
    {info && <dl className="wl-pairing" role="group" aria-label={a.sPhone}>
      <dt>{a.phoneAddress}</dt><dd><code>{info.url}</code></dd>
      <dt>{a.phoneCode}</dt><dd><strong className="wl-code" aria-label={info.code.split('').join(' ')}>{info.code.slice(0, 3)} {info.code.slice(3)}</strong>
        <span className="wl-muted"> {a.phoneExpires.replace('{m}', String(Math.max(1, Math.round(info.expires_in / 60))))}</span></dd>
      {info.certificate_url && <><dt>{a.phoneCert}</dt><dd><code>{info.certificate_url}</code></dd></>}
    </dl>}
  </>;
}

export function SettingsView({ a, prefs, update, selectLanguage, switching, live, busy, liveSlot, diagnosticsSlot, stop, phoneAccessPossible, advanced, demo, headingRef }: SettingsViewProps) {
  const t = strings(prefs.language), u = t.ui, sr = prefs.screenReader;
  return <article className="wl-page wl-settings" aria-labelledby="wl-settings-title">
    <h1 id="wl-settings-title" tabIndex={-1} ref={headingRef}>{a.settingsTitle}</h1>
    <section className="wl-card" aria-labelledby="set-language">
      <h2 id="set-language">{a.sLanguage}</h2>
      <Choice legend={t.languageLabel} hideLegend name="wl-settings-language" value={prefs.language} disabled={switching || busy}
        options={(Object.keys(LANGUAGE_NAMES) as UiLanguage[]).map(code => [code, LANGUAGE_NAMES[code], code])} onChange={selectLanguage}/>
      <Switch id="set-auto" checked={prefs.autoDetect} onChange={value => update({ autoDetect: value })} label={t.autoDetect}/>
    </section>
    <section className="wl-card" aria-labelledby="set-speech">
      <h2 id="set-speech">{a.sSpeech}</h2>
      <Switch id="set-answers" checked={prefs.speakAnswers && !sr} disabled={sr} onChange={value => update({ speakAnswers: value })} label={u.speakAnswersToggle}/>
      <Switch id="set-natural" checked={prefs.naturalVoice && !sr} disabled={sr} onChange={value => update({ naturalVoice: value })} label={u.naturalVoiceToggle}/>
      <Switch id="set-handsfree" checked={prefs.handsFree} onChange={value => update({ handsFree: value })} label={u.handsFreeToggle}/>
      <Switch id="set-cues" checked={prefs.cues} onChange={value => update({ cues: value })} label={u.cuesToggle}/>
      <p className="wl-muted">{u.shortcuts}</p>
    </section>
    <section className="wl-card" aria-labelledby="set-warnings">
      <h2 id="set-warnings">{a.sWarnings}</h2>
      <Switch id="set-alerts" checked={prefs.alertsOn} onChange={value => update({ alertsOn: value })} label={u.alertsToggle}/>
      <Switch id="set-speak-alerts" checked={prefs.speakAlerts && !sr} disabled={!prefs.alertsOn || sr} onChange={value => update({ speakAlerts: value })} label={u.speakAlertsToggle}/>
      <Choice legend={a.directionLabel} name="wl-direction" hint={a.directionHint}
        value={prefs.facingAuto !== false ? 'auto' : prefs.facingForward ? 'forward' : 'unknown'}
        options={[['auto', a.directionAuto], ['forward', a.directionForward], ['unknown', a.directionUnknown]]}
        onChange={value => update(value === 'auto' ? { facingAuto: true } : { facingAuto: false, facingForward: value === 'forward' })}/>
    </section>
    <section className="wl-card" aria-labelledby="set-sr">
      <h2 id="set-sr">{a.sScreenReader}</h2>
      <Switch id="set-screenreader" checked={sr} onChange={value => update({ screenReader: value })} label={a.screenReaderToggle} hint={a.screenReaderHint}/>
    </section>
    <section className="wl-card" aria-labelledby="set-display">
      <h2 id="set-display">{a.sDisplay}</h2>
      <Choice legend={a.theme} name="wl-theme" value={prefs.theme} onChange={value => update({ theme: value })}
        options={[['system', a.themeSystem], ['light', a.themeLight], ['dark', a.themeDark]]}/>
      <Choice legend={a.textSize} name="wl-text" value={prefs.textSize} onChange={value => update({ textSize: value })}
        options={[['standard', a.textStandard], ['large', a.textLarge], ['xlarge', a.textXlarge]]}/>
      <Switch id="set-motion" checked={prefs.motion === 'reduce'} onChange={value => update({ motion: value ? 'reduce' : 'system' })} label={a.motion} hint={a.motionHint}/>
      <Switch id="set-lowpower" checked={prefs.lowPower} onChange={value => update({ lowPower: value })} label={a.lowPower} hint={a.lowPowerHint}/>
    </section>
    <section className="wl-card" aria-labelledby="set-camera">
      <h2 id="set-camera">{a.sCamera}</h2>
      {live ? <div ref={liveSlot}/> : <p className="wl-muted">{a.cameraLiveOnly}</p>}
    </section>
    <section className="wl-card" aria-labelledby="set-privacy">
      <h2 id="set-privacy"><Icon name="shield"/>{a.sPrivacy}</h2>
      <p>{a.privacyText}</p>
      {live ? <button className="wl-button wl-danger" onClick={stop}><Icon name="stop"/>{a.stopDelete}</button> : <p className="wl-muted">{a.notLive}</p>}
    </section>
    {phoneAccessPossible && <section className="wl-card" aria-labelledby="set-phone">
      <h2 id="set-phone"><Icon name="phone"/>{a.sPhone}</h2>
      <PhoneAccess a={a}/>
    </section>}
    <section className="wl-card" aria-labelledby="set-advanced">
      <h2 id="set-advanced">{a.sAdvanced}</h2>
      {live ? <div ref={diagnosticsSlot}/> : <p className="wl-muted">{a.diagnosticsLiveOnly}</p>}
      {!live && <details className="wl-details"><summary>{a.otherWorkspaces}</summary><p className="wl-muted">{a.otherText}</p>
        <div className="wl-actions"><button className="wl-button" onClick={advanced}>{a.operator}</button><button className="wl-button" onClick={demo}>{a.demo}</button></div></details>}
    </section>
  </article>;
}
