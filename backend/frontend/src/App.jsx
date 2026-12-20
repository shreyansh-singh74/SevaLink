import { Overview, Activity, RequestFields } from './Operations';
import Home from './Home';
import DriveApp from './DriveApp';
import { useRef } from 'react';

import ShelterMap from './ShelterMap';
import SharePickup from './SharePickup';
import RequestReview from './RequestReview';
import { useEffect, useMemo, useState } from 'react';

const params = new URLSearchParams(window.location.search);
const API_BASE = params.get('mode') === 'local' ? '' : (
  window.BLANKET_RUN_API_BASE
  || params.get('api')
  || import.meta.env.VITE_API_BASE || ''
).replace(/\/$/, '');

const pickupId = params.get('pickup');
function pickupLink(id) {
  if (API_BASE) return 'https://t.me/BlanketRunIndiaBot?start=' + encodeURIComponent(id);
  const url = new URL(window.location.href);
  url.searchParams.set('pickup', id);
  url.hash = '';
  return url.href;
}

const PRIORITIES = ['CRITICAL', 'HIGH', 'MEDIUM'];

async function api(path, options = {}) {
  const response = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json' },
    ...options,
  });
  const body = await response.json().catch(() => ({}));
  if (!response.ok) {
    const error = new Error(body.error || `Request failed (${response.status})`);
    error.status = response.status;
    error.payload = body;
    throw error;
  }
  return body;
}

function newIdempotencyKey() {
  const nonce = window.crypto?.randomUUID?.()
    || `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
  return `blanket-run-${nonce}`;
}

function formatCount(value) {
  return Number(value || 0).toLocaleString();
}

function formatDistance(value, unit = 'km') {
  const distance = Number(value);
  return Number.isFinite(distance) ? `${distance.toFixed(1)} ${unit}` : '—';
}

function remainingFor(request) {
  return Math.max(0, Number(request.quantity || 0) - Number(request.allocatedQuantity || 0));
}

function Priority({ value }) {
  const priority = String(value || 'MEDIUM').toUpperCase();
  const safe = PRIORITIES.includes(priority) ? priority.toLowerCase() : 'medium';
  return <span className={`priority ${safe}`}>{priority}</span>;
}

function Metric({ label, value, note }) {
  return (
    <article className="metric">
      <div className="metric-label">{label}</div>
      <div className="metric-value">{value}</div>
      <div className="metric-note">{note}</div>
    </article>
  );
}

const pickupLabels = {
  ALL: 'All', OPEN: 'Open', CLAIMED: 'Claimed', PICKED_UP: 'In transit',
  DELIVERED: 'Delivered', CANCELLED: 'Cancelled',
};

const timeInDelhi = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', year: 'numeric',
  hour: '2-digit', minute: '2-digit', second: '2-digit',
});

function VolunteerInvite() {
  const [copyStatus, setCopyStatus] = useState('');
  const [invite, setInvite] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');

  useEffect(() => {
    if (!invite) return;
    const timer = window.setTimeout(() => {
      setInvite(null);
      setError('The invitation expired. Create another if needed.');
    }, Math.max(0, invite.expiresAt * 1000 - Date.now()));
    return () => window.clearTimeout(timer);
  }, [invite]);

  async function createInvite() {
    if (busy) return;
    setBusy(true);
    setError('');
    setCopyStatus('');
    try {
      const response = await api('/volunteer-invites', { method: 'POST', body: '{}' });
      if (!response.code || !response.volunteerId || !Number.isFinite(response.expiresAt)) {
        throw new Error('Could not read the volunteer invitation.');
      }
      setInvite(response);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  const privateLink = invite && 'https://t.me/BlanketRunIndiaBot?start=' + encodeURIComponent(invite.code);
  async function copyInvitation() {
    try {
      await navigator.clipboard.writeText(privateLink);
      setCopyStatus('copied');
    } catch {
      setCopyStatus('manual');
    }
  }
  return <div className="review-summary">
    {invite ? <>
      <strong>Volunteer ID · {invite.volunteerId}</strong>
      <p>Send the private link to one volunteer. They open it in Telegram and tap Start. Keep it out of group chats and recordings.</p>
      <button className="button secondary" type="button" onClick={copyInvitation}>Copy private invitation</button>
      <span role="status">{copyStatus === 'copied' && ' Invitation copied.'}</span>
      {copyStatus === 'manual' && <label className="field">Copy this link<input readOnly value={privateLink} onFocus={e => e.target.select()} /></label>}
      <details><summary>Use a code instead</summary>
        Send this command privately to <a href="https://t.me/BlanketRunIndiaBot" target="_blank" rel="noreferrer">@BlanketRunIndiaBot</a>
        <p><code style={{ userSelect:'all', overflowWrap:'anywhere' }}>/start {invite.code}</code></p>
      </details>
      <p>Valid for 15 minutes, until {timeInDelhi.format(new Date(invite.expiresAt * 1000))} IST. Clearing hides the code without revoking it.</p>
      <button type="button" className="button secondary" onClick={() => setInvite(null)}>Clear code</button>
    </> : <button type="button" className="button primary" onClick={createInvite} disabled={busy}>
      {busy ? 'Creating invitation…' : 'Invite volunteer'}
    </button>}
    {error && <p role="alert">{error}</p>}
  </div>;
}

function PickupHistory({ item }) {
  const events = [
    ['Claimed', item.claimedAt],
    ['Collected', item.pickedUpAt],
    ['Reported delivered', item.deliveredAt],
  ].filter(([, date]) => date && Number.isFinite(Date.parse(date)));
  return <>
    {(item.volunteerId || item.volunteerName) && <span>
      Volunteer · {[...new Set([item.volunteerName, item.volunteerId].filter(Boolean))].join(' · ')}
    </span>}
    {item.problem && item.status !== 'DELIVERED' && <strong role="status">{item.problem}</strong>}
    {item.receivingUntil && ['OPEN','CLAIMED','PICKED_UP'].includes(item.status) && <span>Receive by {timeInDelhi.format(new Date(item.receivingUntil))} IST</span>}
    {item.expectedArrival && ['CLAIMED','PICKED_UP'].includes(item.status) && <span>Expected arrival {timeInDelhi.format(new Date(item.expectedArrival))} IST</span>}
    {events.length > 0 && <ol className="pickup-history" aria-label="Pickup history">
      {events.map(([label, date]) => <li key={label}>
        <strong>{label}</strong>
        <time dateTime={date}>{timeInDelhi.format(new Date(date))} IST</time>
      </li>)}
    </ol>}
    {item.status === 'DELIVERED' && <span>{item.receiptAt ? item.receivedQuantity + ' received · ' + (item.quantity-item.receivedQuantity) + ' outstanding' : 'Awaiting shelter receipt.'}</span>}
  </>;
}

const pages = { home:'Home', overview:'Overview', shelters:'City map', dispatch:'Stock & requests', plan:'Allocation', pickups:'Pickups', activity:'Activity' };
function currentPage() {
  const key = window.location.hash.slice(1);
  return pickupId ? 'volunteer' : Object.hasOwn(pages, key) ? key : 'home';
}

function StockEditor({ point, onSave, close }) {
  const ref = useRef(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const current = Number(point.usableInventory ?? point.inventory);
  const [amount, setAmount] = useState(String(current));
  useEffect(() => { ref.current.showModal(); }, []);
  return <dialog ref={ref} aria-labelledby="stock-title" onCancel={e => busy ? e.preventDefault() : close()}>
    <form onSubmit={async e => {
      e.preventDefault();
      setBusy(true);
      try { await onSave(point, Number(amount)); close(); }
      catch (err) { setError(err.message); setBusy(false); }
    }}>
      <h2 id="stock-title">{point.name}</h2>
      <label className="field">Usable blankets available<input autoFocus required min="0" type="number" value={amount} onChange={e => setAmount(e.target.value)} /></label>
      <p className="review-summary">{current} available now. {amount && Number(amount) - current} change to available stock. Existing reservations stay in place.</p>
      {error && <p role="alert">{error}</p>}
      <div className="approval-row"><button type="button" className="button secondary" disabled={busy} onClick={close}>Cancel</button>
      <button className="button primary" disabled={busy || Number(amount) === current}>Save stock</button></div>
    </form>
  </dialog>;
}

function App() {
  const [own,setOwn]=useState(location.hash==='#drives');
  useEffect(()=>{
    const route=()=>{setOwn(location.hash==='#drives');window.scrollTo(0,0);};
    window.addEventListener('hashchange',route);
    return ()=>window.removeEventListener('hashchange',route);
  },[]);
  if (own) return <DriveApp/>;
  if (import.meta.env.VITE_PUBLIC_SITE === 'true') return <main className="shell">
    <header className="topbar">
      <a className="brand" href="#home">SevaLink</a>
      <a href="#drives" className="button primary">My drives</a>
    </header>
    <Home/>
  </main>;
  return <DemoApp/>;
}

function DemoApp() {
  const [page, setPage] = useState(currentPage);
  const [reason, setReason] = useState('');
  const [receiptBase, setReceiptBase] = useState('');
  const [focusTask, setFocusTask] = useState('');
  const [lastCheck, setLastCheck] = useState(null);
  const [mode, setMode] = useState('');
  const [stockEdit, setStockEdit] = useState(null);
  const [filter, setFilter] = useState('ALL');
  const [mapFocus,setMapFocus] = useState(null);
  const [mapDraft, setMapDraft] = useState(null);
  const [entry, setEntry] = useState('');
  useEffect(() => {
    function changePage() {
      const next = currentPage();
      setPage(next);
      if (next !== 'shelters') setMapFocus(null);
      if (next !== 'dispatch') {
        setEntry('');
        setMapDraft(null);
      }
      setReview(null);
      setStockEdit(null);
      window.scrollTo(0, 0);
    }
    window.addEventListener('hashchange', changePage);
    return () => window.removeEventListener('hashchange', changePage);
  }, []);
  useEffect(() => {
    document.title = (pages[page] || 'Volunteer pickup') + ' · SevaLink';
    if (page === 'dispatch' && entry) document.getElementById(entry === 'request' ? (mapDraft?.name ? 'requestQuantity' : 'requestName') : 'pointName')?.focus();
    else document.getElementById('workspace')?.focus({preventScroll: true});
  }, [page, entry, mapDraft]);

  function startMapEntry(kind, location) {
    // An empty draft represents manual entry launched from the map.
    setMapDraft(location || {});
    setEntry(kind);
    window.location.hash = 'dispatch';
  }

  function finishEntry() {
    setEntry('');
    setMapDraft(null);
    if (mapDraft && currentPage() === 'dispatch') window.location.hash = 'shelters';
  }

  const draftName = [mapDraft?.id, mapDraft?.name].filter(Boolean).join(' · ').slice(0, 80);
  const draftArea = (mapDraft?.address || mapDraft?.name || '').slice(0, 120);

  const [review, setReview] = useState(null);
  const [changeResult, setChangeResult] = useState('');
  const [claimResult, setClaimResult] = useState(null);
  const [points, setPoints] = useState([]);
  const [records, setRequests] = useState([]);
  const requests = useMemo(() => records.filter(row => row.status !== 'ARCHIVED'), [records]);
  async function archiveShelter(row, archived) {
    try {
      const saved = await api('/shelter-requests/' + encodeURIComponent(row.id), {
        method:'PUT', body:JSON.stringify({expectedVersion:row.version, archived})
      });
      setRequests(rows => rows.map(r => r.id === row.id ? saved : r));
      invalidateProposal('Shelters changed. Generate a fresh plan.');
      return true;
    } catch (error) {
      if (error.status === 409) await refreshData();
      setNotice({message:error.message, error:true});
      return false;
    }
  }
  const [assignments, setAssignments] = useState([]);
  const [connected, setConnected] = useState(false);
  const [loading, setLoading] = useState(true);
  const [dataError, setDataError] = useState('');
  const refreshSequence = useRef(0);
  const [refreshFailed, setRefreshFailed] = useState(false);
  const [assignmentLoading, setAssignmentLoading] = useState(true);
  const [assignmentError, setAssignmentError] = useState('');
  const [proposal, setProposal] = useState(null);
  const [proposalKey, setProposalKey] = useState('');
  const [proposalStatus, setProposalStatus] = useState('No plan generated yet');
  const [proposalError, setProposalError] = useState('');
  const [proposalBusy, setProposalBusy] = useState(false);
  const [approvalBusy, setApprovalBusy] = useState(false);
  const [approvalDone, setApprovalDone] = useState(false);
  const [approvalMessage, setApprovalMessage] = useState('');
  const [claimingId, setClaimingId] = useState('');
  const [volunteerName, setVolunteerName] = useState('');
  const [notice, setNotice] = useState(null);
  const [pointBusy, setPointBusy] = useState(false);
  const [requestBusy, setRequestBusy] = useState(false);

  const stockTotal = useMemo(
    () => points.reduce((sum, point) => sum + Number(point.usableInventory ?? point.inventory ?? 0), 0),
    [points],
  );
  const openDemand = useMemo(
    () => requests.reduce((sum, request) => sum + remainingFor(request), 0),
    [requests],
  );
  const openCritical = useMemo(
    () => requests.filter(request => request.priority === 'CRITICAL' && remainingFor(request) > 0).length,
    [requests],
  );
  const demandGap = Math.max(0, openDemand - stockTotal);
  const maxStock = Math.max(1, ...points.map(point => Number(point.usableInventory ?? point.inventory ?? 0)));

  useEffect(() => {
    if (!pickupId) refreshData();
    refreshAssignments();
  }, []);

  useEffect(() => {
    if (!notice) return undefined;
    const timeout = window.setTimeout(() => setNotice(null), 3600);
    return () => window.clearTimeout(timeout);
  }, [notice]);

  async function refreshData() {
    setLoading(true);
    setDataError('');
    try {
      const [pointData, requestData, health] = await Promise.all([
        api('/collection-points'),
        api('/shelter-requests'), api('/health'),
      ]);
      setMode(health.mode);
      setReceiptBase(health.receiptBase);
      setPoints(pointData.collectionPoints || []);
      setRequests(requestData.shelterRequests || []);
      setConnected(true);
    } catch (error) {
      setConnected(false);
      setDataError(error.message);
      setNotice({ message: error.message, error: true });
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    if (!['pickups','overview','activity','dispatch','shelters'].includes(page) || assignmentLoading) return;
    let pending = false;
    const timer = window.setInterval(async () => {
      if (pending || document.hidden || review) return;
      pending = true;
      try { await refreshAssignments({ background: true }); }
      finally { pending = false; }
    }, 12000);
    return () => window.clearInterval(timer);
  }, [page, assignmentLoading, review]);

  async function refreshAssignments({ background = false } = {}) {
    const sequence = ++refreshSequence.current;
    if (!background) {
      setAssignmentLoading(true);
      setAssignmentError('');
    }
    try {
      const result = await api('/assignments');
      if (sequence !== refreshSequence.current) return false;
      setLastCheck(new Date());
      setRefreshFailed(false);
      setAssignmentError('');
      setAssignments(Array.isArray(result) ? result : result.assignments || []);
      return true;
    } catch (error) {
      if (sequence !== refreshSequence.current) return false;
      if (background) {
        setRefreshFailed(true);
        return false;
      }
      setAssignmentError(error.message);
      setAssignments([]);
    } finally {
      if (!background && sequence === refreshSequence.current) setAssignmentLoading(false);
    }
  }

  function invalidateProposal(message = 'Records changed — generate a fresh plan.') {
    setProposal(null);
    setProposalKey('');
    setApprovalDone(false);
    setApprovalMessage('');
    setProposalError('');
    setProposalStatus('Plan needs refresh');
    setNotice({ message });
  }

  async function handleCreatePoint(event) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    setPointBusy(true);
    try {
      const created = await api('/collection-points', {
        method: 'POST',
        body: JSON.stringify({
          name: form.get('name'),
          location: form.get('location'),
          inventory: Number(form.get('inventory')),
          latitude: Number(form.get('latitude')),
          longitude: Number(form.get('longitude')),
        }),
      });
      element.reset();
      if (mapDraft && created?.id) {
        setMapFocus('point/'+created.id);
        setPoints(rows=>[...rows,created]);
      }
      finishEntry();
      invalidateProposal('Collection point added. Generate a fresh plan to include it.');
      await refreshData();
    } catch (error) {
      setNotice({ message: error.message, error: true });
    } finally {
      setPointBusy(false);
    }
  }

  async function handleCreateRequest(event) {
    event.preventDefault();
    const element = event.currentTarget;
    const form = new FormData(element);
    setRequestBusy(true);
    try {
      const created = await api('/shelter-requests', {
        method: 'POST',
        body: JSON.stringify({
          name: form.get('name'),
          location: form.get('location'),
          quantity: Number(form.get('quantity')),
          priority: form.get('priority'),
          ...(form.has('minimumLoad') && { minimumLoad: Number(form.get('minimumLoad')) }),
          ...(form.get('confirmedBy')?.trim() && { confirmedBy: form.get('confirmedBy').trim() }),
          ...Object.fromEntries(['receivingUntil','confirmedAt'].filter(k => form.get(k))
            .map(k => [k, new Date(form.get(k) + '+05:30').toISOString()])),
          latitude: Number(form.get('latitude')),
          longitude: Number(form.get('longitude')),
        }),
      });
      element.reset();
      if (mapDraft && created?.id) {
        setMapFocus('request/'+created.id);
        setRequests(rows=>[...rows,created]);
      }
      finishEntry();
      invalidateProposal('Request added. Generate a fresh plan to include it.');
      await refreshData();
    } catch (error) {
      setNotice({ message: error.message, error: true });
    } finally {
      setRequestBusy(false);
    }
  }

  async function editPoint(point, inventory) {
    try {
      await api(`/collection-points/${encodeURIComponent(point.id)}`, {
        method:'PUT', body: JSON.stringify({inventory, expectedVersion:point.version}),
      });
      invalidateProposal('Stock changed. Generate a fresh plan.');
      await refreshData();
    } catch (error) {
      if (error.status === 409) await refreshData();
      throw error;
    }
  }

  async function saveRequest(request, quantity, openAssignmentIds, terms) {
    const openVersions = Object.fromEntries(assignments.filter(a => a.status === 'OPEN' && a.shelterRequestId === request.id)
      .map(a => [a.id, a.version]));
    const path = `/shelter-requests/${encodeURIComponent(request.id)}`;
    try {
      const result = openAssignmentIds || terms
        ? await api(`${path}/replan`, {
          method: 'POST',
          body: JSON.stringify({
            expectedVersion: request.version, ...(mode === 'aws' && {openVersions}),
            ...(terms ? {updateWindow:true, ...terms} : {quantity, openAssignmentIds}),
          }),
        })
        : await api(path, { method: 'PUT', body: JSON.stringify({ quantity, expectedVersion: request.version }) });
      setChangeResult(terms ? 'Receiving details updated for future and open pickups. Claimed loads were kept unchanged.' : `${request.name} · ${request.quantity} → ${quantity} needed. ` +
        (openAssignmentIds
          ? `${result.releasedQuantity} released to stock. ${result.protectedQuantity} blankets protected. Generate a new plan to reallocate stock.`
          : 'Existing pickups unchanged.'));
    } catch (error) {
      if (error.status !== 409) throw error;
      setChangeResult('Pickup or request changed during review. Check the latest quantities and edit again.');
    }
    setReview(null);
    invalidateProposal('Review the updated records before generating a new plan.');
    await Promise.all([refreshData(), refreshAssignments()]);
  }

  async function reopenLegacy(item) {
    if (!window.confirm('Reopen this name-only claim? The blankets will remain reserved.')) return;
    try {
      await api('/assignments/' + encodeURIComponent(item.id) + '/reopen', {
        method:'POST', body:JSON.stringify({expectedVersion:item.version}),
      });
      setFilter('OPEN');
      await refreshAssignments();
    } catch (error) { setNotice({ message:error.message, error:true }); }
  }

  async function generateProposal(urgent = false) {
    setReason('');
    window.location.hash = 'plan';
    setFilter("ALL");
    setProposalBusy(true);
    setProposalError('');
    setProposal(null);
    setApprovalDone(false);
    setApprovalMessage('');
    setProposalKey('');
    setProposalStatus('Reading current stock and requests…');
    try {
      const result = await api(urgent === true ? '/emergency-preview' : '/allocation-proposals', {
        method: 'POST',
        body: '{}',
      });
      setProposal(result);
      setProposalKey(newIdempotencyKey());
      setProposalStatus('Plan generated from current records');
    } catch (error) {
      setProposalError(error.message);
      setProposalStatus('Could not generate plan');
    } finally {
      setProposalBusy(false);
    }
  }

  async function approveProposal() {
    if (!proposal || !proposalKey) return;
    setApprovalBusy(true);
    setProposalError('');
    setProposalStatus('Checking current stock and reserving…');
    try {
      const result = await api(emergency ? '/emergency-approvals' : '/allocation-approvals', {
        method: 'POST',
        body: JSON.stringify({ proposal, idempotencyKey: proposalKey, ...(emergency && {reason:reason.trim()}) }),
      });
      setApprovalDone(true);
      setChangeResult('');
      setApprovalMessage(result.message || 'Stock was reserved; pickup assignments are open.');
      setProposalStatus('Approved · stock reserved');
      setNotice({ message: 'Stock reserved. Pickup assignments are open.' });
      await Promise.all([refreshAssignments(), refreshData()]);
    } catch (error) {
      if (error.status === 409) {
        invalidateProposal('This plan is stale because stock or a request changed. Generate a fresh plan before approving.');
        setProposalStatus('Plan is stale');
        setProposalError('Stock or demand changed. Review the latest totals and regenerate.');
        await Promise.all([refreshData(), refreshAssignments()]);
      } else {
        setProposalStatus('Approval failed');
        setProposalError(error.message);
      }
      setNotice({ message: error.message, error: true });
    } finally {
      setApprovalBusy(false);
    }
  }

  async function claimAssignment(assignment) {
    const name = volunteerName.trim();
    if (!name) {
      document.getElementById('volunteerName')?.reportValidity();
      setNotice({ message: 'Enter a demo volunteer name to claim this pickup.', error: true });
      return;
    }
    setClaimingId(assignment.id);
    try {
      await api(`/assignments/${encodeURIComponent(assignment.id)}/claim`, {
        method: 'POST',
        body: JSON.stringify({ volunteerName: name }),
      });
      setClaimResult({ id: assignment.id, message: `Pickup confirmed for ${name}.` });
      await refreshAssignments();
    } catch (error) {
      setClaimResult({ id: assignment.id, message: error.status === 409 ? 'Pickup no longer available. Your claim was declined.' : error.message });
      await refreshAssignments();
    } finally {
      setClaimingId('');
    }
  }

  async function resetDemo() {
    if (!window.confirm('Reset the simulated demo records and pickup assignments?')) return;
    try {
      await api('/seed-data', { method: 'POST', body: '{}' });
      setClaimResult(null);
      setChangeResult('');
      invalidateProposal('Demo records reset. Generate a fresh plan to begin again.');
      setNotice({ message: 'Simulated demo records reset.' });
      await Promise.all([refreshData(), refreshAssignments()]);
    } catch (error) {
      setNotice({ message: error.message, error: true });
    }
  }

  useEffect(() => {
    if (!focusTask || assignmentLoading || !['pickups','activity'].includes(page)) return;
    const card = document.getElementById('task-' + focusTask);
    if (card) {
      card.focus({ preventScroll: true });
      card.scrollIntoView({ block: 'center' });
    }
    setFocusTask('');
  }, [focusTask, page, assignmentLoading]);

  const visibleAssignments = assignments.filter(item => pickupId ? item.id === pickupId : filter === 'ALL' || item.status === filter);
  const desk = page === 'dispatch';
  const accounted = requests.reduce((sum, request) => sum + Number(request.allocatedQuantity || 0), 0);
  const countStatus = status => assignments.reduce(
    (total, item) => total + (item.status === status ? Number(item.quantity) : 0), 0);
  const received = assignments.reduce((n,a) => n + Number(a.receivedQuantity || 0), 0);
  const reserved = countStatus('OPEN') + countStatus('CLAIMED');
  const inTransit = countStatus('PICKED_UP');
  const delivered = countStatus('DELIVERED');
  const proposalAssignments = proposal?.assignments || [];
  const emergency = Array.isArray(proposal?.releasedIds);
  const blocked = proposalAssignments.filter(job => {
    const request = requests.find(r => r.id === job.shelterRequestId);
    return job.quantity < request?.minimumLoad || Date.parse(request?.receivingUntil) <= Date.now();
  });
  const proposalUnfilled = proposal?.unfilledRequests || [];

  return (
    <main className={pickupId ? "shell volunteer" : page === 'shelters' ? "shell map-page" : "shell"}>
      <header className="topbar">
        <a className="brand" href={pickupId ? '?' : '#home'}>SevaLink</a>
        {!pickupId && page !== 'home' && <a className="text-button" href="#drives">My drives</a>}
        {!pickupId && page === 'home' && <>
          <a href="#drives" className="button primary">My drives</a>
        </>}
        {!pickupId && page !== 'home' && <nav className="work-nav" aria-label="Main">{Object.entries(pages).map(([key,label]) =>
          <a key={key} aria-current={page === key ? 'page' : undefined} href={'#'+key}>{label}</a>)}</nav>}
        {!pickupId && page !== 'home' && <span className={`connection ${connected ? '' : 'offline'}`} role="status">{loading ? 'Connecting…' : connected ? (mode === 'aws' ? 'AWS demo' : 'Local storage') : 'API unavailable'}</span>}
      </header>
      <div id="workspace" tabIndex={-1}>
      {page === 'home' && <Home />}
      {page === 'shelters' && <ShelterMap initialNode={mapFocus} points={points} requests={requests} assignments={assignments}
        archived={records.filter(row => row.status === 'ARCHIVED')}
        onRemove={row=>archiveShelter(row,true)} onRestore={row=>archiveShelter(row,false)}
        connected={connected} onAdd={startMapEntry} onSelectShelter={shelter => startMapEntry('request', shelter)} />}
      {!['home','shelters'].includes(page) && <div className="workspace-note">
        <span>Shared Delhi demo · Simulated records · <a href="#drives">Run your own drive</a>{lastCheck && <> · Pickups checked {timeInDelhi.format(lastCheck)} IST</>}</span>
        {!pickupId && <button className="text-button" onClick={() => {refreshData();refreshAssignments();}}>Refresh data</button>}
        {!API_BASE && desk && <button className="text-button" onClick={resetDemo}>Reset demo</button>}
      </div>}
      {dataError && !['home','shelters'].includes(page) && <p role="alert">Could not load the drive. Check the API connection and refresh.</p>}
      {['overview','activity','dispatch','shelters'].includes(page) && (refreshFailed || assignmentError) && <p role="alert">Pickup data unavailable or out of date. Refresh before dispatch.</p>}
      {page === 'overview' && !dataError && !assignmentError && <Overview onSelect={id => {setFilter('ALL'); setFocusTask(id);}} points={points} requests={requests} assignments={assignments} loading={loading || assignmentLoading} />}
      {page === 'activity' && !assignmentError && <Activity assignments={assignments} loading={loading || assignmentLoading} api={api}
        cloud={mode === 'aws'} receiptBase={receiptBase} onRefresh={() => Promise.all([refreshData(), refreshAssignments()])} />}
      {desk && !entry && <>
      <section className="intro">
        <div>
          <p className="eyebrow">Coordinator desk · Delhi demo</p>
          <h1>{loading || dataError ? 'Winter blanket drive' : demandGap ? `${formatCount(demandGap)} blankets short` : openDemand ? 'Enough stock for every request' : requests.length ? 'All requests allocated' : 'Start a blanket drive'}</h1>
          <p className="intro-copy">{openCritical ? `${openCritical} critical ${openCritical === 1 ? 'request needs' : 'requests need'} stock first.` : 'Review requests and pickup progress.'} </p>
        </div>
        <button className="button primary" type="button" onClick={generateProposal} disabled={proposalBusy || approvalBusy || loading || !connected}>{proposalBusy ? 'Calculating…' : 'Generate allocation plan'}</button>
      </section>
      <section className="metrics" aria-label="Drive summary">
        <Metric label="Ready to allocate" value={loading || dataError ? '—' : formatCount(stockTotal)} note="Usable blankets across hubs" />
        <Metric label="Still needed" value={loading || dataError ? '—' : formatCount(openDemand)} note="Blankets yet to be reserved" />
        <Metric label="Accounted for" value={loading || dataError ? '—' : formatCount(accounted)} note="Includes reported deliveries" />
        <Metric label="Critical requests" value={loading || dataError ? '—' : formatCount(openCritical)} note="Waiting for stock" />
      </section>
      {changeResult && <div className="change-result" role="status">{changeResult}</div>}
      {accounted > 0 && !loading && !dataError && <div className="balance" role="status">
        {assignmentLoading ? <span>Loading pickup totals…</span>
          : assignmentError || reserved + inTransit + delivered !== accounted
            ? <span>Pickup totals are unavailable or out of sync. Refresh data to reconcile.</span>
            : <>
              <strong>{formatCount(countStatus('OPEN'))} need drivers</strong>
              <span>{formatCount(countStatus('CLAIMED'))} claimed</span>
              <span>{formatCount(inTransit)} in transit</span>
              <span>{formatCount(delivered)} reported delivered · {formatCount(received)} received</span>
            </>}
        <a href="#pickups">Review pickups</a>
      </div>}
      {review && <RequestReview cloud={mode === 'aws'} request={review} assignments={assignments} onClose={() => setReview(null)} onSave={saveRequest} />}

      {stockEdit && <StockEditor point={stockEdit} close={() => setStockEdit(null)} onSave={editPoint} />}
      {!mapDraft && <div className="desk-tools">
        <button className="button secondary" onClick={() => setEntry('point')}>Add collection point</button>
        <button className="button secondary" onClick={() => {setMapDraft(null); setEntry('request');}}>Add shelter request</button>
        <a href="#shelters">Choose from map</a>
      </div>}
      </>}
      {desk && entry && <section className="entry-form" aria-label="Add simulated records">
        <button type="button" className="text-button" disabled={requestBusy || pointBusy} onClick={finishEntry}>{mapDraft ? 'Cancel and return to map' : 'Cancel entry'}</button>
        {entry === 'point' ? <article className="panel">
          <div className="panel-heading"><div><h2>{mapDraft ? 'Add pickup point' : 'Add collection point'}</h2><p>How many blankets are ready for pickup?</p></div></div>
          <form className="form-grid" onSubmit={handleCreatePoint}>
            <div className="field"><label htmlFor="pointName">Name</label><input id="pointName" defaultValue={draftName} name="name" required maxLength={80} placeholder="East demo hub" /></div>
            <div className="field"><label htmlFor="pointInventory">Usable blankets</label><input id="pointInventory" name="inventory" type="number" min="0" step="1" required defaultValue="0" /></div>
            <div className="field full"><label htmlFor="pointLocation">Building, gate or nearby landmark</label><input id="pointLocation" defaultValue={draftArea} name="location" required maxLength={120} placeholder="Building, street, gate and floor" /></div>
            <div className="field"><label htmlFor="pointLatitude">Latitude</label><input id="pointLatitude" defaultValue={mapDraft?.latitude ?? ''} name="latitude" type="number" min="-90" max="90" step="any" required placeholder="28.6139" /></div>
            <div className="field"><label htmlFor="pointLongitude">Longitude</label><input id="pointLongitude" defaultValue={mapDraft?.longitude ?? ''} name="longitude" type="number" min="-180" max="180" step="any" required placeholder="77.2090" /></div>
            <div className="form-actions"><button className="button primary" type="submit" disabled={pointBusy}>{pointBusy ? 'Adding…' : 'Add point'}</button></div>
          </form>
        </article> : <article className="panel">
          <div className="panel-heading"><div><h2>{mapDraft ? 'Add delivery point' : 'Add shelter request'}</h2><p>How many blankets did the shelter request?</p></div></div>
          <form className="form-grid" key={mapDraft?.id || "manual"} onSubmit={handleCreateRequest}>
            {mapDraft?.id && <p className="field full">Directory location only. Confirm current need and receiving hours with the shelter.</p>}
            <div className="field"><label htmlFor="requestName">Name</label><input id="requestName" defaultValue={draftName} name="name" required maxLength={80} placeholder="South shelter request" /></div>
            <div className="field"><label htmlFor="requestQuantity">Blankets requested</label><input id="requestQuantity" name="quantity" type="number" min="1" step="1" required placeholder="Enter quantity" /></div>
            <div className="field full"><label htmlFor="requestLocation">Building, gate or nearby landmark</label><input id="requestLocation" defaultValue={draftArea} name="location" required maxLength={120} placeholder="Building, street, gate and floor" /></div>
            <div className="field"><label htmlFor="requestPriority">Priority</label><select id="requestPriority" name="priority" defaultValue="MEDIUM"><option>CRITICAL</option><option>HIGH</option><option>MEDIUM</option></select></div>
            <div className="field"><label htmlFor="requestLatitude">Latitude</label><input id="requestLatitude" defaultValue={mapDraft?.latitude ?? ''} name="latitude" type="number" min="-90" max="90" step="any" required placeholder="28.6139" /></div>
            <div className="field"><label htmlFor="requestLongitude">Longitude</label><input id="requestLongitude" defaultValue={mapDraft?.longitude ?? ''} name="longitude" type="number" min="-180" max="180" step="any" required placeholder="77.2090" /></div>
            {mode === 'aws' && <RequestFields />}
            <div className="form-actions"><button className="button primary" type="submit" disabled={requestBusy}>{requestBusy ? 'Adding…' : 'Add request'}</button></div>
          </form>
        </article>}
      </section>}
      {desk && !entry && <>
      <section className="data-grid" aria-label="Stock and shelter requests">
        <article className="panel">
          <div className="panel-heading"><div><h2>Collection points</h2><p>Counts are entered as usable blankets.</p></div><span className="count-pill">{points.length} {points.length === 1 ? 'hub' : 'hubs'}</span></div>
          {points.length ? <div className="points-list">{points.map(point => {
            const count = Number(point.usableInventory ?? point.inventory ?? 0);
            return <div className="point-row" key={point.id}>
              <div className="point-copy"><strong>{point.name}</strong><span>{point.location}</span></div>
              <div className="point-actions"><strong>{formatCount(count)}<small>blankets</small></strong><button className="text-button" type="button" onClick={() => setStockEdit(point)}>Edit stock</button></div>
              <div className="stock-bar" aria-label={`${formatCount(count)} usable blankets`}><span style={{ width: `${Math.max(0, Math.min(100, count / maxStock * 100))}%` }} /></div>
            </div>;
          })}</div> : <div className={`empty-state ${dataError ? 'error-state' : ''}`}>{loading ? 'Loading collection points…' : dataError ? `Could not load collection points: ${dataError}` : 'No collection points yet. Add one below.'}</div>}
        </article>

        <article className="panel">
          <div className="panel-heading"><div><h2>Shelter requests</h2><p>Accounted quantities include reservations, stock in transit and reported deliveries.</p></div><span className="count-pill">{requests.length} {requests.length === 1 ? 'request' : 'requests'}</span></div>
          <div className="table-scroll"><table className="request-table"><thead><tr><th>Request</th><th>Priority</th><th>Remaining</th><th>Accounted</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>{requests.length ? requests.map(request => <tr key={request.id}>
              <td><strong>{request.name}</strong><span className="table-location">{request.location}</span>
                {request.confirmedAt && <span className="table-location">Confirmed {timeInDelhi.format(new Date(request.confirmedAt))} IST {request.confirmedBy}</span>}
                {request.receivingUntil && <span className="table-location">Closes {timeInDelhi.format(new Date(request.receivingUntil))} IST</span>}</td>
              <td><Priority value={request.priority} /></td>
              <td><strong>{formatCount(remainingFor(request))}</strong></td>
              <td>{formatCount(request.allocatedQuantity)}</td>
              <td><button className="text-button" type="button" disabled={assignmentLoading || !!assignmentError} onClick={async () => { if (await refreshAssignments()) setReview(request); }}>Edit</button></td>
            </tr>) : <tr><td colSpan="5" className="empty-cell">{loading ? 'Loading requests…' : dataError ? `Could not load requests: ${dataError}` : 'No shelter requests yet. Add one below.'}</td></tr>}</tbody>
          </table></div>
        </article>
      </section>

      </>}
      {page === 'plan' && <>
      <section id="plan" className="panel allocation-panel" aria-labelledby="allocation-title">
        <div className="panel-heading allocation-heading">
          <div><p className="eyebrow">Coordinator planning</p><h2 id="allocation-title">Propose a blanket run</h2><p>Cover urgent requests first, then minimize the weighted distance within each priority tier.</p></div>
          <div className="plan-controls"><span className="state-label" role="status">{proposalStatus}</span><button className="button primary" type="button" onClick={generateProposal} disabled={proposalBusy || approvalBusy || loading || !connected}>{proposalBusy ? 'Calculating…' : proposal ? 'Recalculate plan' : 'Generate plan'}</button></div>
        </div>
        {mode === 'aws' && <div className="review-summary">
          <button className="button secondary" onClick={() => generateProposal(true)} disabled={proposalBusy || approvalBusy || loading || !connected}>Review urgent changes</button>
          <p>Compare using free stock with moving lower-priority open pickups. Claimed loads stay with their volunteers.</p>
        </div>}
        <details className="estimate-note"><summary>How distance is calculated</summary><strong>Simulated estimate:</strong> the weighted blanket-distance is quantity × straight-line kilometres, measured in blanket-km. It is not road distance or travel time. Review every proposal before coordinating a real delivery.</details>

        {proposalBusy && <div className="empty-state" aria-live="polite">Calculating a priority-aware plan from the latest records…</div>}
        {!proposal && !proposalBusy && <div className={`empty-state ${proposalError ? 'error-state' : ''}`} aria-live="polite">{proposalError ? `Allocation unavailable: ${proposalError}` : 'Generate a plan to see how current stock could be shared across shelter requests.'}</div>}
        {proposal && <div className="proposal-results">
          {emergency && <section className="review-summary">
            <h3>{proposal.releasedIds.length ? 'Urgent reallocation' : 'No open pickups need to move'}</h3>
            {proposal.releasedIds.length ? <>
              <p>{proposal.releasedIds.length} open pickups to replace. Allocated blankets before and after approval</p>
              {proposal.changes.map(change => <div className="unfilled-row" key={change.shelterRequestId}>
                <span><Priority value={change.priority} /> {change.shelterName}</span>
                <strong>{change.before} → {change.after} ({change.after > change.before ? '+' : ''}{change.after-change.before})</strong>
              </div>)}
              <label className="field">Reason for moving stock
                <input value={reason} maxLength={300} onChange={e=>setReason(e.target.value)} required disabled={approvalBusy || approvalDone} /></label>
            </> : <p>Use Generate plan to allocate any free stock.</p>}
          </section>}
          {!approvalDone && blocked.map(job => <p key={job.id} role="alert">{job.shelterName} · Check the minimum load and receiving window before reserving {job.quantity} blankets.</p>)}
          <div className="proposal-metrics">
            <div><span>Usable stock</span><strong>{formatCount(proposal.inputs?.usableStock)}</strong></div>
            <div><span>Requested</span><strong>{formatCount(proposal.inputs?.requested)}</strong></div>
            <div><span>Allocated</span><strong>{formatCount(proposal.inputs?.allocated)}</strong></div>
            <div><span>Unfilled</span><strong>{formatCount(proposal.inputs?.unfilled)}</strong></div>
            <div><span>Weighted blanket-distance</span><strong>{formatDistance(proposal.summary?.approxDistanceKm, 'blanket-km')}</strong></div>
          </div>
          <div className="priority-grid" aria-label="Allocation by priority">{PRIORITIES.map(priority => {
            const totals = proposal.summary?.byPriority?.[priority] || {};
            return <article className="priority-card" key={priority}><Priority value={priority} /><p>{formatCount(totals.allocated)} / {formatCount(totals.requested)} blankets allocated</p><span>{formatCount(totals.unfilled)} unfilled{emergency && <> · {proposal.ordinaryShortfall[priority]} without moving stock</>}</span></article>;
          })}</div>
          <h3>Proposed pickups <span>({proposalAssignments.length})</span></h3>
          {proposalAssignments.length ? <div className="table-scroll"><table className="allocation-table"><thead><tr><th>Collection point</th><th>Shelter request</th><th>Qty</th><th>Priority</th><th>Approx. distance</th><th>Why this match</th></tr></thead><tbody>
            {proposalAssignments.map(row => <tr key={row.id}>
              <td>{row.collectionPointName}</td><td>{row.shelterName}</td><td><strong>{formatCount(row.quantity)}</strong></td><td><Priority value={row.priority} /></td><td>{formatDistance(row.distanceKm)}</td><td className="reason-cell">{row.reason}</td>
            </tr>)}
          </tbody></table></div> : <div className="empty-state">No usable stock could be matched to an open request.</div>}

          <h3>Still unfilled <span>({proposalUnfilled.length})</span></h3>
          {proposalUnfilled.length ? <div className="unfilled-list">{proposalUnfilled.map((row, index) => <div className="unfilled-row" key={`${row.shelterRequestId}-${index}`}>
            <span><Priority value={row.priority} /> {row.shelterName}</span><strong>{formatCount(row.quantity)} blankets not covered</strong>
          </div>)}</div> : <p className="quiet-text">Every open request is covered by this proposal.</p>}
          <p className="proposal-foot">{approvalDone ? 'Approved: stock reserved and pickup assignments opened.' : 'Proposal only: stock has not been reserved.'}</p>
          <div className="approval-row">{approvalDone ? <a className="button primary" href="#pickups">Open pickups</a> : <button className="button primary" type="button" onClick={approveProposal} disabled={approvalBusy || approvalDone || blocked.length > 0 || (emergency && (!reason.trim() || !proposal.releasedIds.length)) || proposalAssignments.length === 0}>{approvalBusy ? 'Reserving stock…' : emergency ? 'Approve urgent changes' : 'Approve & reserve stock'}</button>}
            <span>{approvalMessage || 'Approval reserves the proposed quantities and opens pickup assignments.'}</span></div>
          {proposalError && <p className="inline-error" role="alert">{proposalError}</p>}
        </div>}
      </section>

      </>}
      {(page === 'pickups' || pickupId) && <section className="panel assignments-panel" aria-labelledby="assignments-title">
        <div className="panel-heading"><div><h2 id="assignments-title">{pickupId ? 'Your pickup' : 'Pickup assignments'}</h2><p>{pickupId ? 'Check the route and refresh for updates.' : 'This shared demo uses individual invitations. For automatic Telegram dispatch, open My drives and choose Team.'}</p></div><button className="button secondary" type="button" onClick={refreshAssignments} disabled={assignmentLoading}>Refresh</button></div>
        {!pickupId && connected && mode === 'aws' && <>
          <a className="button primary" href="#drives">Open My drives for automatic dispatch</a>
          <details><summary>Individual demo invitation</summary><VolunteerInvite /></details>
        </>}
        {!pickupId && refreshFailed && <p role="alert">Automatic refresh failed. Pickup statuses may be out of date.</p>}
        {!pickupId && <div className="pickup-tabs">{Object.keys(pickupLabels).map(key => <button key={key} aria-pressed={filter===key} onClick={()=>setFilter(key)}>{pickupLabels[key]} · {assignments.filter(item=>key==='ALL'||item.status===key).length}</button>)}</div>}
        {!API_BASE && visibleAssignments.some(item => item.status === "OPEN") && <><div className="volunteer-entry"><label htmlFor="volunteerName">Volunteer name <span>(demo-only; there is no login)</span></label><input required id="volunteerName" value={volunteerName} onChange={event => setVolunteerName(event.target.value)} maxLength={80} autoComplete="off" placeholder="e.g. Asha Demo" /></div>
        <p className="quiet-text">Use a fictional name for this demo. The first successful claim changes a pickup from OPEN to CLAIMED.</p></>}
        <div className="state-label" role="status">{assignmentLoading ? 'Loading assignments…' : assignmentError ? 'Assignments unavailable' : `${visibleAssignments.length} simulated ${visibleAssignments.length === 1 ? 'pickup' : 'pickups'}`}</div>
        {assignmentError ? <div className="empty-state error-state" role="alert">Could not load assignments: {assignmentError}</div> : assignmentLoading ? <div className="empty-state">Loading simulated pickup assignments…</div> : visibleAssignments.length ? <div className="assignment-list">
          {visibleAssignments.map(item => {
            const status = String(item.status || 'OPEN').toUpperCase();
            const active = status === 'OPEN' || status === 'CLAIMED';
            return <article className="assignment-card" id={'task-' + item.id} tabIndex={-1} key={item.id}>
              <div className="assignment-main">
                {claimResult?.id === item.id && <strong role="status">{claimResult.message}</strong>}<strong>{item.collectionPointName || 'Collection point'} <span aria-hidden="true">→</span> {item.shelterName || 'Shelter request'}</strong>
                {!pickupId && active && <SharePickup item={item} offer={API_BASE && pickupLink(item.id)}
                  point={points.find(p => p.id === item.collectionPointId)}
                  destination={requests.find(r => r.id === item.shelterRequestId)} />}
                <span>#{item.id.slice(-6)} · {formatCount(item.quantity)} blankets · {item.priority || '—'} priority{item.distanceKm == null ? '' : ` · ${formatDistance(item.distanceKm)} straight-line estimate`}</span>
                <PickupHistory item={item} />
              </div>
              <div className="assignment-actions">
                {((API_BASE && status === 'OPEN') || (!API_BASE && !pickupId && active)) && <a className="text-button" href={pickupLink(item.id)} target="_blank" rel="noopener noreferrer">{API_BASE ? 'Open in Telegram ↗' : 'Volunteer link ↗'}</a>}<span className={`status-pill ${status.toLowerCase()}`}>{pickupLabels[status] || status}</span>
                {mode === 'aws' && status === 'CLAIMED' && !item.volunteerId && <button className="text-button" onClick={() => reopenLegacy(item)}>Reopen name-only claim</button>}
                {!API_BASE && status === 'OPEN' && <button className="button primary small" type="button" onClick={() => claimAssignment(item)} disabled={claimingId === item.id}>{claimingId === item.id ? 'Claiming…' : 'Claim pickup'}</button>}
              </div>
            </article>;
          })}
        </div> : <div className="empty-state">{pickupId ? 'This pickup is unavailable. Contact your coordinator.' : filter === 'ALL' ? <a href="#plan">Generate and approve a plan to open pickups</a> : 'No pickups with this status.'}</div>}
      </section>}
      </div>
      {page !== 'home' && <footer className="page-foot">Public shelter directory · Stock, requests and pickup assignments are simulated</footer>}
      {notice && <div className={`toast ${notice.error ? 'toast-error' : ''}`} role="status" aria-live="polite">{notice.message}</div>}
    </main>
  );
}

export default App;
