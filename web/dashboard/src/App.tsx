import { useEffect, useMemo, useRef, useState } from 'react';
import type { Scenario } from './models/types';
import { createMockServices } from './services/mockServices';
import { Icon } from './components/common';
import { LiveFeed } from './components/LiveFeed';
import { Overview } from './pages/Overview';
import { Frames } from './pages/Frames';
import { Questions } from './pages/Questions';
import { Status } from './pages/Status';
import { RealWorkspace } from './RealWorkspace';
import { LocalWorkspace } from './LocalWorkspace';
const pages = [ ['overview', 'Overview', 'Your visual assistant, at a glance.'], ['live', 'Live feed', 'Explore the feed viewer with a local simulation.'], ['frames', 'Frame timeline', 'Browse processed evidence from the sample session.'], ['questions', 'Q&A history', 'Revisit questions, answers and their visual context.'], ['status', 'System status', 'See what is simulated and what still needs integration.'] ];
function route() { return location.hash.slice(1) || 'overview'; }
export default function App() {
  const [mode,setMode]=useState<'local'|'advanced'|'demo'>('local');
  if(mode==='local')return <LocalWorkspace advanced={()=>setMode('advanced')} demo={()=>setMode('demo')}/>;
  if(mode==='advanced')return <RealWorkspace leave={()=>setMode('local')}/>;
  return <><button onClick={()=>setMode('local')}>Return to live application</button><DemoApp/></>;
}
// Explicit export keeps fixture regression tests separate from the real default.
export function DemoWorkspace() {
  const [real, setReal] = useState(false);
  return real ? <RealWorkspace leave={() => setReal(false)}/> : <><button onClick={() => setReal(true)} style={{position:'fixed',bottom:8,right:8,zIndex:100}}>Connect authorized backend</button><DemoApp/></>;
}
function DemoApp() {
  const [path, setPath] = useState(route); const [menu, setMenu] = useState(false); const [scenario, setScenario] = useState<Scenario>('standard'); const [reset, setReset] = useState(0);
  const heading = useRef<HTMLHeadingElement>(null);
  const services = useMemo(() => createMockServices(scenario), [scenario, reset]);
  const [page, query] = path.split('?'); const info = pages.find(p => p[0] === page);
  useEffect(() => { const change = () => { setPath(route()); setMenu(false); }; window.addEventListener('hashchange', change); return () => window.removeEventListener('hashchange', change); }, []);
  useEffect(() => { document.title = `WorldOutLoud · ${info?.[1] ?? 'Page not found'}`; heading.current?.focus({ preventScroll: true }); window.scrollTo(0, 0); }, [path, info]);
  return <div className="app"><a href="#main-content" className="skip-link" onClick={e => { e.preventDefault(); heading.current?.focus(); }}>Skip to main content</a><aside className="sidebar" aria-label="Workspace sidebar"><a href="#overview" className="brand"><span><Icon name="brand"/></span><div>WorldOutLoud<small>VISUAL ASSISTANT</small></div></a><button className="menu-toggle" aria-expanded={menu} aria-controls="main-navigation" onClick={() => setMenu(!menu)}>Menu {menu ? '−' : '+'}</button><nav id="main-navigation" aria-label="Main navigation" className={menu ? 'expanded' : ''} onKeyDown={e => { if (e.key === 'Escape') { setMenu(false); (document.querySelector('.menu-toggle') as HTMLButtonElement)?.focus(); } }}><span className="nav-caption">WORKSPACE</span>{pages.map(([id, label]) => <a key={id} href={`#${id}`} aria-current={page === id ? 'page' : undefined}><Icon name={id}/>{label}<span className="nav-arrow" aria-hidden="true">›</span></a>)}</nav><div className="sidebar-bottom"><div className="demo-indicator"><span className="dot active"/>Demo workspace</div><p>Designed for understanding.<br/>Built with privacy in mind.</p><small>University engineering project<br/>Fall 2026 / 2027</small></div></aside>
    <div className="workspace"><div className="demo-banner"><span><strong>DEMO MODE</strong> Synthetic fixtures only. No camera, backend or AI connection.</span><a href="#status">Integration status ↗</a></div><header className="page-header"><div><div className="breadcrumb">Workspace <span>/</span> {info?.[1] ?? 'Not found'}</div><h1 id="main-content" tabIndex={-1} ref={heading}>{info?.[1] ?? 'Page not found'}</h1><p>{info?.[2] ?? 'This dashboard page does not exist.'}</p></div><div className="scenario"><label htmlFor="scenario">Demo scenario</label><div><select id="scenario" value={scenario} onChange={e => setScenario(e.target.value as Scenario)}><option value="standard">Standard session</option><option value="empty">Empty session</option><option value="failure">First request fails</option></select><button aria-label="Reset demo scenario" onClick={() => setReset(n => n + 1)}>↻</button></div></div></header>
    <main aria-label={info?.[1] ?? 'Not found'} key={`${scenario}-${reset}-${path}`}>
      {page === 'overview' ? <Overview services={services}/> : page === 'live' ? <><LiveFeed service={services.liveFeed}/><div className="feed-info"><section className="card"><h2>Local preview</h2><p>Vector illustrations stand in for frames. Start and stop are explicit; leaving this page or hiding the tab stops the demo.</p></section><section className="card"><h2>Network streaming</h2><p>Disabled. Transport, authentication and an authorized media contract must be agreed with Ahmad before a real feed can be connected.</p></section></div></> : page === 'frames' ? <Frames services={services} initialId={new URLSearchParams(query).get('frame') ?? undefined}/> : page === 'questions' ? <Questions services={services}/> : page === 'status' ? <Status services={services}/> : <div className="state"><h2>Page not found</h2><a href="#overview">Return to overview</a></div>}
    </main><footer className="footer"><span>WorldOutLoud · Research dashboard</span><span>Demo data · Times shown in Beirut (UTC+02:00)</span></footer></div></div>;
}
