import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import axe from 'axe-core';
import { DemoWorkspace as App } from '../App';
import { createMockServices } from '../services/mockServices';
import { LiveFeed } from '../components/LiveFeed';
import { Frames } from '../pages/Frames';
import { Questions } from '../pages/Questions';
import { Status } from '../pages/Status';
beforeEach(() => { history.replaceState(null, '', '/'); });
afterEach(() => { vi.useRealTimers(); });
async function navigate(label: string) { fireEvent.click(screen.getByRole('link', { name: label })); fireEvent(window, new HashChangeEvent('hashchange')); }
describe('dashboard shell', () => {
  it('renders honest demo overview, navigation and frame links', async () => {
    render(<App/>); expect(screen.getByRole('heading', {level:1})).toHaveTextContent('Overview');
    expect(screen.getByText('DEMO MODE')).toBeVisible(); expect(await screen.findByText('DEMO-006')).toBeVisible();
    expect(screen.getByText('00')).toBeVisible(); expect(screen.getByRole('link', { name:'Overview' })).toHaveAttribute('aria-current','page');
    await navigate('Q&A history'); expect(await screen.findByText('What is in front of me?')).toBeVisible();
    await navigate('Frame timeline'); expect(await screen.findByRole('button', {name:'Select DEMO-006'})).toBeVisible();
    await navigate('System status'); expect(await screen.findByRole('heading', {name:'FastAPI backend'})).toBeVisible();
  });
  it('supports keyboard skip and menu Escape', async () => {
    const user = userEvent.setup(); render(<App/>);
    screen.getByRole('link', {name:'Skip to main content'}).focus(); await user.keyboard('{Enter}'); expect(screen.getByRole('heading',{level:1})).toHaveFocus();
    fireEvent.click(screen.getByRole('button',{name:'Menu +'})); expect(screen.getByRole('button',{name:'Menu −'})).toHaveAttribute('aria-expanded','true');
    fireEvent.keyDown(screen.getByRole('navigation'),{key:'Escape'}); expect(screen.getByRole('button',{name:'Menu +'})).toHaveFocus();
  });
  it('changes scenarios, resets data and exposes retry for failures', async () => {
    render(<App/>); fireEvent.change(screen.getByLabelText('Demo scenario'), {target:{value:'empty'}}); expect(await screen.findByText('No frames in this demo scenario.')).toBeVisible();
    fireEvent.change(screen.getByLabelText('Demo scenario'), {target:{value:'failure'}}); expect((await screen.findAllByText('Demo data unavailable')).length).toBe(2);
    fireEvent.click(screen.getAllByRole('button',{name:'Retry'})[0]); expect(await screen.findByText('DEMO-006')).toBeVisible();
  });
  it('handles unknown routes', () => { history.replaceState(null,'','/#missing'); render(<App/>); expect(screen.getByRole('heading',{level:1})).toHaveTextContent('Page not found'); });
  it('does not access network, hardware or sensitive storage', async () => {
    const fetchSpy = vi.spyOn(globalThis,'fetch'); const storage = vi.spyOn(Storage.prototype,'setItem');
    render(<App/>); await screen.findByText('DEMO-006'); await navigate('Live feed');
    fireEvent.click(screen.getByRole('button',{name:'Start demo feed'})); await screen.findByRole('button',{name:'Stop demo feed'});
    expect(fetchSpy).not.toHaveBeenCalled(); expect(storage).not.toHaveBeenCalled();
  });
});
describe('feed controls and lifecycle', () => {
  it('requires action, connects, fails, retries and stops', async () => {
    render(<LiveFeed service={createMockServices('standard',1).liveFeed}/>);
    expect(screen.queryByRole('img')).not.toBeInTheDocument(); fireEvent.click(screen.getByRole('button',{name:'Start demo feed'}));
    expect(screen.getAllByText('Connecting to simulator').length).toBeGreaterThan(0);
    expect(await screen.findByRole('img')).toHaveAccessibleName(/Synthetic/);
    fireEvent.click(screen.getByRole('button',{name:'Simulate failure'})); expect(screen.getByRole('alert')).toHaveTextContent('Simulated connection lost');
    expect(screen.getByRole('button',{name:'Retry demo feed'})).toHaveFocus();
    fireEvent.click(screen.getByRole('button',{name:'Retry demo feed'})); await screen.findByRole('img');
    fireEvent.click(screen.getByRole('button',{name:'Stop demo feed'})); expect(screen.queryByRole('img')).not.toBeInTheDocument();
  });
  it('cleans up on unmount and pagehide', async () => {
    vi.useFakeTimers(); const {unmount} = render(<LiveFeed service={createMockServices('standard',10).liveFeed}/>);
    fireEvent.click(screen.getByRole('button',{name:'Start demo feed'})); act(() => vi.advanceTimersByTime(20));
    fireEvent(window,new Event('pagehide')); expect(screen.getByRole('button',{name:'Start demo feed'})).toBeVisible(); expect(vi.getTimerCount()).toBe(0);
    fireEvent.click(screen.getByRole('button',{name:'Start demo feed'})); unmount(); expect(vi.getTimerCount()).toBe(0);
  });
  it('stops when the document becomes hidden', () => {
    vi.useFakeTimers(); render(<LiveFeed service={createMockServices().liveFeed}/>); fireEvent.click(screen.getByRole('button',{name:'Start demo feed'}));
    const hidden = vi.spyOn(document,'hidden','get').mockReturnValue(true); fireEvent(document,new Event('visibilitychange')); expect(screen.getByRole('button',{name:'Start demo feed'})).toBeVisible(); expect(vi.getTimerCount()).toBe(0); hidden.mockRestore();
  });
});
describe('evidence and history pages', () => {
  it('selects frame details, supports missing previews and filters', async () => {
    render(<Frames services={createMockServices('standard',0)}/>);
    const button = await screen.findByRole('button',{name:'Select DEMO-006'}); fireEvent.click(button); expect(button).toHaveAttribute('aria-pressed','true');
    expect(await screen.findByText('المكتبة', {selector:'p'})).toHaveAttribute('lang','ar'); expect(screen.getByText('94%')).toBeVisible();
    fireEvent.click(screen.getByRole('button',{name:'Select DEMO-003'})); expect(await screen.findByText('No preview available')).toBeVisible();
    fireEvent.change(screen.getByLabelText('Search frames'),{target:{value:'nothing'}}); expect(screen.getByText('No matching frames')).toBeVisible();
    fireEvent.click(screen.getByRole('button',{name:'Clear filters'})); expect(screen.getAllByRole('button',{name:/Select DEMO/})).toHaveLength(6);
  });
  it('loads frame associations directly and retries detail failures', async () => {
    render(<Frames services={createMockServices('failure',0)} initialId="DEMO-005"/>);
    fireEvent.click(await screen.findByRole('button',{name:'Retry'}));
    const aside = await screen.findByRole('complementary',{name:'Selected frame details'});
    fireEvent.click(await within(aside).findByRole('button',{name:'Retry'})); expect(await within(aside).findByText('Bibliothèque · Ouvert de 8h à 18h')).toBeVisible();
  });
  it('renders multilingual questions, metadata and associations', async () => {
    render(<Questions services={createMockServices('standard',0)}/>); expect(await screen.findByText('ماذا كُتب على اللافتة؟')).toBeVisible();
    expect(screen.getByRole('link',{name:/View evidence · DEMO-006/})).toHaveAttribute('href','#frames?frame=DEMO-006');
    expect(screen.getByText('No associated frame')).toBeVisible(); fireEvent.change(screen.getByLabelText('Language'),{target:{value:'fr'}});
    expect(screen.getByText('Quels sont les horaires de la bibliothèque ?')).toBeVisible(); expect(screen.queryByText('What is in front of me?')).not.toBeInTheDocument();
    fireEvent.click(screen.getByText('Model information')); expect(screen.getByText(/Whisper Base/)).toBeVisible();
  });
  it('renders simulated status without live health claims', async () => {
    render(<Status services={createMockServices('standard',0)}/>); expect(await screen.findByRole('heading',{name:'FastAPI backend'})).toBeVisible();
    expect(screen.getAllByText('Unknown · not checked')).toHaveLength(5); expect(screen.getByText(/No request sent/)).toBeVisible();
  });
  it('renders empty frame, question and status states', async () => {
    const services = createMockServices('empty',0); const {unmount} = render(<Frames services={services}/>); expect(await screen.findByText('No frames yet')).toBeVisible(); unmount();
    const q = render(<Questions services={services}/>); expect(await screen.findByText('No conversations yet')).toBeVisible(); q.unmount();
    render(<Status services={services}/>); expect(await screen.findByText('No simulated status records')).toBeVisible();
  });
});
describe('automated accessibility', () => {
  it.each(['overview','live','frames','questions','status'])('has no axe violations on %s', async page => {
    history.replaceState(null,'',`/#${page}`); const {container} = render(<App/>);
    await waitFor(() => expect(container.querySelector('.spinner')).not.toBeInTheDocument());
    const result = await axe.run(container,{rules:{'color-contrast':{enabled:false}}});
    expect(result.violations.map(v => `${v.id}: ${v.help}`)).toEqual([]);
  });
});
