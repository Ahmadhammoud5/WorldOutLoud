import { useId, type ReactNode } from 'react';
import type { Resource } from '../hooks/useResource';
import type { Scene } from '../models/types';
export const languages = { en: 'English', fr: 'French', ar: 'Arabic' };
export function time(timestamp: string) { return new Intl.DateTimeFormat('en-GB', { timeZone: 'Asia/Beirut', hour: '2-digit', minute: '2-digit', second: '2-digit' }).format(new Date(timestamp)); }
export function Stamp({ value }: { value: string }) { return <time dateTime={value}>{time(value)}</time>; }
export function Badge({ children, tone = '' }: { children: ReactNode; tone?: string }) { return <span className={`badge ${tone}`}>{children}</span>; }
export function Icon({ name }: { name: string }) {
  const paths: Record<string, ReactNode> = {
    overview: <><rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/></>,
    live: <><rect x="3" y="5" width="13" height="14" rx="2"/><path d="m16 10 5-3v10l-5-3"/></>,
    frames: <><rect x="4" y="3" width="16" height="15" rx="2"/><path d="m4 14 5-5 5 5 3-3 3 3M7 21h10"/></>,
    questions: <><path d="M21 11a8 8 0 0 1-8 8H7l-4 3V5a2 2 0 0 1 2-2h8a8 8 0 0 1 8 8Z"/><path d="M7 8h9M7 12h6"/></>,
    status: <><path d="M2 12h5l3-8 4 16 3-8h5"/></>,
    brand: <><circle cx="12" cy="12" r="10"/><ellipse cx="12" cy="12" rx="4" ry="10"/><path d="M2 12h20M4 6h16M4 18h16"/></>,
  };
  return <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">{paths[name] ?? paths.overview}</svg>;
}
export function ScenePreview({ scene = 'entrance', small = false }: { scene?: Scene; small?: boolean }) {
  const id = useId();
  return <svg className={`scene ${small ? 'small' : ''}`} viewBox="0 0 800 450" role="img" aria-label={`Synthetic library ${scene} illustration; not camera footage`}>
    <defs><linearGradient id={id} x2="0" y2="1"><stop stopColor="#c9d9d5"/><stop offset="1" stopColor="#e5ebe4"/></linearGradient></defs>
    <rect width="800" height="450" fill={`url(#${id})`}/><path d="M0 360 800 330v120H0" fill="#a8bcb5"/>
    <path d="M0 0h120v360L0 410M800 0H690v335l110 65" fill="#b4c9c3"/>
    <path d="M130 360h540M160 390h560M270 345 210 450M540 340l80 110" stroke="#819d93" strokeWidth="2"/>
    <rect x="275" y="75" width="250" height="288" rx="3" fill="#476b60"/>
    <rect x="289" y="90" width="222" height="270" fill="#749286"/>
    <rect x="305" y="112" width="190" height="152" fill="#afc8be"/>
    <path d="M400 112v248M305 190h190" stroke="#58796b" strokeWidth="7"/>
    <rect x="474" y="280" width="7" height="36" rx="3" fill="#e9d9af"/>
    <rect x="277" y="29" width="246" height="33" rx="4" fill="#214c42"/>
    <text lang={scene === 'sign' ? 'ar' : scene === 'notice' ? 'fr' : 'en'} x="400" y="52" textAnchor="middle" fill="#fff" fontSize="19" fontFamily="system-ui">{scene === 'sign' ? 'المكتبة' : scene === 'notice' ? 'BIBLIOTHÈQUE' : 'LIBRARY'}</text>
    <rect x="553" y="115" width="101" height="122" fill="#7c6955"/><rect x="560" y="122" width="87" height="108" fill="#f6edce"/>
    <text x="603" y="151" textAnchor="middle" fill="#3e524a" fontSize="11" fontFamily="system-ui">{scene === 'notice' ? 'Ouvert' : 'OPEN'}</text>
    <text x="603" y="173" textAnchor="middle" fill="#3e524a" fontSize="14" fontFamily="system-ui">8h – 18h</text>
    <path d="M575 190h56M575 201h42M575 212h50" stroke="#a0ab95" strokeWidth="3"/>
    <path d="M174 335h60l-8 49h-44Z" fill="#ab8869"/><path d="M204 339v-84" stroke="#456b51" strokeWidth="5"/>
    <path d="M204 301q-62-8-42-45 39 4 42 45M204 282q42-8 38-41-36 0-38 41M204 266q-30-25-5-47 25 22 5 47" fill="#5d8261"/>
    <rect x="293" y="100" width="212" height="254" rx="4" fill="none" stroke="#e9f9b0" strokeDasharray="8 6" strokeWidth="2"/>
    <rect x="293" y="337" width="115" height="22" rx="3" fill="#25463d"/><text x="302" y="353" fill="#f0f8db" fontSize="12" fontFamily="system-ui">Door · sample label</text>
  </svg>;
}
export function ResourceView<T>({ resource, retry, children }: { resource: Resource<T>; retry: () => void; children: (data: T) => ReactNode }) {
  if (resource.state === 'loading') return <div className="state" role="status"><span className="spinner"/>Loading demo data…</div>;
  if (resource.state === 'error') return <div className="state error" role="alert"><strong>Demo data unavailable</strong><p>{resource.message}</p><button onClick={retry}>Retry</button></div>;
  return children(resource.data);
}
export function Empty({ title, children }: { title: string; children: ReactNode }) { return <div className="state"><Icon name="frames"/><h2>{title}</h2><p>{children}</p></div>; }
