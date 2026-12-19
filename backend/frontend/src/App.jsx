import RequestReview from './RequestReview';
import { useEffect, useMemo, useState } from 'react';

const API_BASE = (
  window.BLANKET_RUN_API_BASE
  || new URLSearchParams(window.location.search).get('api')
  || ''
).replace(/\/$/, '');

const pickupId = new URLSearchParams(window.location.search).get('pickup');
function pickupLink(id) {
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

function App() {
  const [review, setReview] = useState(null);
  const [changeResult, setChangeResult] = useState('');
  const [claimResult, setClaimResult] = useState(null);
  const [points, setPoints] = useState([]);
  const [requests, setRequests] = useState([]);
  const [assignments, setAssignments] = useState([]);
  const [connected, setConnected] = useState(false);
  const [loading, setLoading] = useState(true);
  const [dataError, setDataError] = useState('');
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
      const [pointData, requestData] = await Promise.all([
        api('/collection-points'),
        api('/shelter-requests'),
      ]);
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

  async function refreshAssignments() {
    setAssignmentLoading(true);
    setAssignmentError('');
    try {
      const result = await api('/assignments');
      setAssignments(Array.isArray(result) ? result : result.assignments || []);
      return true;
    } catch (error) {
      setAssignmentError(error.message);
      setAssignments([]);
    } finally {
      setAssignmentLoading(false);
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
      await api('/collection-points', {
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
      await api('/shelter-requests', {
        method: 'POST',
        body: JSON.stringify({
          name: form.get('name'),
          location: form.get('location'),
          quantity: Number(form.get('quantity')),
          priority: form.get('priority'),
          latitude: Number(form.get('latitude')),
          longitude: Number(form.get('longitude')),
        }),
      });
      element.reset();
      invalidateProposal('Request added. Generate a fresh plan to include it.');
      await refreshData();
    } catch (error) {
      setNotice({ message: error.message, error: true });
    } finally {
      setRequestBusy(false);
    }
  }

  async function editPoint(point) {
    const current = Number(point.usableInventory ?? point.inventory ?? 0);
    const entered = window.prompt(`New usable blanket count for ${point.name}:`, String(current));
    if (entered === null) return;
    const inventory = Number(entered);
    if (!Number.isInteger(inventory) || inventory < 0) {
      setNotice({ message: 'Enter a whole number of zero or more.', error: true });
      return;
    }
    try {
      await api(`/collection-points/${encodeURIComponent(point.id)}`, {
        method: 'PUT',
        body: JSON.stringify({ inventory }),
      });
      invalidateProposal('Stock updated. Generate a fresh plan to include it.');
      await refreshData();
    } catch (error) {
      setNotice({ message: error.message, error: true });
    }
  }

  async function saveRequest(request, quantity, openAssignmentIds) {
    const path = `/shelter-requests/${encodeURIComponent(request.id)}`;
    try {
      const result = openAssignmentIds
        ? await api(`${path}/replan`, {
          method: 'POST',
          body: JSON.stringify({ quantity, expectedVersion: request.version, openAssignmentIds }),
        })
        : await api(path, { method: 'PUT', body: JSON.stringify({ quantity, expectedVersion: request.version }) });
      setChangeResult(`${request.name} · ${request.quantity} → ${quantity} needed. ` +
        (openAssignmentIds
          ? `${result.releasedQuantity} released to stock. ${result.protectedQuantity} claimed blankets protected. Generate a new plan to reallocate stock.`
          : 'Existing pickups unchanged.'));
    } catch (error) {
      if (error.status !== 409) throw error;
      setChangeResult('Pickup or request changed during review. Check the latest quantities and edit again.');
    }
    setReview(null);
    invalidateProposal('Review the updated records before generating a new plan.');
    await Promise.all([refreshData(), refreshAssignments()]);
  }

  async function generateProposal() {
    document.getElementById('plan').scrollIntoView();
    setProposalBusy(true);
    setProposalError('');
    setProposal(null);
    setApprovalDone(false);
    setApprovalMessage('');
    setProposalKey('');
    setProposalStatus('Reading current stock and requests…');
    try {
      const result = await api('/allocation-proposals', {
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
      const result = await api('/allocation-approvals', {
        method: 'POST',
        body: JSON.stringify({ proposal, idempotencyKey: proposalKey }),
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

  const visibleAssignments = pickupId ? assignments.filter(item => item.id === pickupId) : assignments;
  const reserved = requests.reduce((sum, request) => sum + Number(request.allocatedQuantity || 0), 0);
  const proposalAssignments = proposal?.assignments || [];
  const proposalUnfilled = proposal?.unfilledRequests || [];

  return (
    <main className={pickupId ? "shell volunteer" : "shell"}>
      <header className="topbar">
        <div className="brand">
          <div className="brand-mark" aria-hidden="true">▧</div>
          <div><div className="brand-name">Blanket Run</div><div className="brand-sub">Winter relief desk</div></div>
        </div>
        <div className="top-actions">
          <span className="sim-badge">SIMULATED DATA</span>
          {!pickupId && <span className={`connection ${connected ? '' : 'offline'}`} role="status">{loading ? 'Connecting…' : connected ? 'API connected' : 'API unavailable'}</span>}
          {!API_BASE && !pickupId && <button className="button secondary" type="button" onClick={resetDemo}>Reset demo</button>}
        </div>
      </header>

      {!pickupId && <>
      <section className="intro">
        <div>
          <p className="eyebrow">Coordinator desk · Delhi demo</p>
          <h1>{loading || dataError ? 'Winter blanket drive' : demandGap ? `${formatCount(demandGap)} blankets short` : openDemand ? 'Enough stock for every request' : 'All requests covered'}</h1>
          <p className="intro-copy">{openCritical ? `${openCritical} critical ${openCritical === 1 ? 'request needs' : 'requests need'} stock first.` : 'Review requests and reserved pickups.'} All locations and quantities are simulated.</p>
        </div>
        <button className="button primary" type="button" onClick={generateProposal} disabled={proposalBusy || approvalBusy || loading || !connected}>{proposalBusy ? 'Calculating…' : 'Generate allocation plan →'}</button>
      </section>
      <section className="metrics" aria-label="Drive summary">
        <Metric label="Ready to allocate" value={loading || dataError ? '—' : formatCount(stockTotal)} note="Usable blankets across hubs" />
        <Metric label="Still needed" value={loading || dataError ? '—' : formatCount(openDemand)} note="Blankets yet to be reserved" />
        <Metric label="Already reserved" value={loading || dataError ? '—' : formatCount(reserved)} note="Open and claimed pickups" />
        <Metric label="Critical requests" value={loading || dataError ? '—' : formatCount(openCritical)} note="Waiting for stock" />
      </section>
      {changeResult && <div className="change-result" role="status">{changeResult}</div>}
      {review && <RequestReview request={review} assignments={assignments} onClose={() => setReview(null)} onSave={saveRequest} />}

      <section className="data-grid" aria-label="Stock and shelter requests">
        <article className="panel">
          <div className="panel-heading"><div><h2>Collection points</h2><p>Counts are entered as usable blankets.</p></div><span className="count-pill">{points.length} {points.length === 1 ? 'hub' : 'hubs'}</span></div>
          {points.length ? <div className="points-list">{points.map(point => {
            const count = Number(point.usableInventory ?? point.inventory ?? 0);
            return <div className="point-row" key={point.id}>
              <div className="point-copy"><strong>{point.name}</strong><span>{point.location}</span></div>
              <div className="point-actions"><strong>{formatCount(count)}<small>blankets</small></strong><button className="text-button" type="button" onClick={() => editPoint(point)}>Edit stock</button></div>
              <div className="stock-bar" aria-label={`${formatCount(count)} usable blankets`}><span style={{ width: `${Math.max(0, Math.min(100, count / maxStock * 100))}%` }} /></div>
            </div>;
          })}</div> : <div className={`empty-state ${dataError ? 'error-state' : ''}`}>{loading ? 'Loading collection points…' : dataError ? `Could not load collection points: ${dataError}` : 'No collection points yet. Add one below.'}</div>}
        </article>

        <article className="panel">
          <div className="panel-heading"><div><h2>Shelter requests</h2><p>Remaining is original need minus committed quantity. Priority is coordinator-entered, not verified need.</p></div><span className="count-pill">{requests.length} {requests.length === 1 ? 'request' : 'requests'}</span></div>
          <div className="table-scroll"><table className="request-table"><thead><tr><th>Request</th><th>Priority</th><th>Remaining</th><th>Committed</th><th><span className="sr-only">Actions</span></th></tr></thead>
            <tbody>{requests.length ? requests.map(request => <tr key={request.id}>
              <td><strong>{request.name}</strong><span className="table-location">{request.location}</span></td>
              <td><Priority value={request.priority} /></td>
              <td><strong>{formatCount(remainingFor(request))}</strong></td>
              <td>{formatCount(request.allocatedQuantity)}</td>
              <td><button className="text-button" type="button" disabled={assignmentLoading || !!assignmentError} onClick={async () => { if (await refreshAssignments()) setReview(request); }}>Edit</button></td>
            </tr>) : <tr><td colSpan="5" className="empty-cell">{loading ? 'Loading requests…' : dataError ? `Could not load requests: ${dataError}` : 'No shelter requests yet. Add one below.'}</td></tr>}</tbody>
          </table></div>
        </article>
      </section>

      <section id="plan" className="panel allocation-panel" aria-labelledby="allocation-title">
        <div className="panel-heading allocation-heading">
          <div><p className="eyebrow">Coordinator planning</p><h2 id="allocation-title">Propose a blanket run</h2><p>Cover urgent requests first, then minimize the weighted distance within each priority tier.</p></div>
          <div className="plan-controls"><span className="state-label" role="status">{proposalStatus}</span><button className="button primary" type="button" onClick={generateProposal} disabled={proposalBusy || approvalBusy || loading || !connected}>{proposalBusy ? 'Calculating…' : 'Recalculate plan'}</button></div>
        </div>
        <div className="estimate-note"><strong>Simulated estimate:</strong> the weighted blanket-distance is quantity × straight-line kilometres, measured in blanket-km. It is not road distance or travel time. Review every proposal before coordinating a real delivery.</div>

        {proposalBusy && <div className="empty-state" aria-live="polite">Calculating a priority-aware plan from the latest records…</div>}
        {!proposal && !proposalBusy && <div className={`empty-state ${proposalError ? 'error-state' : ''}`} aria-live="polite">{proposalError ? `Allocation unavailable: ${proposalError}` : 'Generate a plan to see how current stock could be shared across shelter requests.'}</div>}
        {proposal && <div className="proposal-results">
          <div className="proposal-metrics">
            <div><span>Usable stock</span><strong>{formatCount(proposal.inputs?.usableStock)}</strong></div>
            <div><span>Requested</span><strong>{formatCount(proposal.inputs?.requested)}</strong></div>
            <div><span>Allocated</span><strong>{formatCount(proposal.inputs?.allocated)}</strong></div>
            <div><span>Unfilled</span><strong>{formatCount(proposal.inputs?.unfilled)}</strong></div>
            <div><span>Weighted blanket-distance</span><strong>{formatDistance(proposal.summary?.approxDistanceKm, 'blanket-km')}</strong></div>
          </div>
          <div className="priority-grid" aria-label="Allocation by priority">{PRIORITIES.map(priority => {
            const totals = proposal.summary?.byPriority?.[priority] || {};
            return <article className="priority-card" key={priority}><Priority value={priority} /><p>{formatCount(totals.allocated)} / {formatCount(totals.requested)} blankets allocated</p><span>{formatCount(totals.unfilled)} unfilled</span></article>;
          })}</div>
          <h3>Proposed pickups and deliveries <span>({proposalAssignments.length})</span></h3>
          {proposalAssignments.length ? <div className="table-scroll"><table className="allocation-table"><thead><tr><th>Collection point</th><th>Shelter request</th><th>Qty</th><th>Priority</th><th>Approx. distance</th><th>Why this match</th></tr></thead><tbody>
            {proposalAssignments.map(row => <tr key={row.id}>
              <td>{row.collectionPointName}</td><td>{row.shelterName}</td><td><strong>{formatCount(row.quantity)}</strong></td><td><Priority value={row.priority} /></td><td>{formatDistance(row.distanceKm)}</td><td className="reason-cell">{row.reason}</td>
            </tr>)}
          </tbody></table></div> : <div className="empty-state">No usable stock could be matched to an open request.</div>}

          <h3>Still unfilled <span>({proposalUnfilled.length})</span></h3>
          {proposalUnfilled.length ? <div className="unfilled-list">{proposalUnfilled.map((row, index) => <div className="unfilled-row" key={`${row.shelterRequestId}-${index}`}>
            <span><Priority value={row.priority} /> {row.shelterName}</span><strong>{formatCount(row.quantity)} blankets not covered</strong>
          </div>)}</div> : <p className="quiet-text">Every open request is covered by this proposal.</p>}
          <p className="proposal-foot">{proposal.algorithm} · Data origin: {proposal.dataOrigin || 'SIMULATED'} · {approvalDone ? 'Approved: stock reserved and pickup assignments opened.' : 'Proposal only: stock has not been reserved.'}</p>
          <div className="approval-row"><button className="button primary" type="button" onClick={approveProposal} disabled={approvalBusy || approvalDone || proposalAssignments.length === 0}>{approvalBusy ? 'Reserving stock…' : approvalDone ? 'Stock reserved' : 'Approve & reserve stock'}</button>
            <span>{approvalMessage || 'Approval reserves the proposed quantities and opens pickup assignments.'}</span></div>
          {proposalError && <p className="inline-error" role="alert">{proposalError}</p>}
        </div>}
      </section>

      </>}
      <section className="panel assignments-panel" aria-labelledby="assignments-title">
        <div className="panel-heading"><div><h2 id="assignments-title">{pickupId ? 'Your pickup' : 'Pickup assignments'}</h2><p>{pickupId ? 'Check the route and quantity before claiming.' : 'Open a volunteer link to share one pickup.'}</p></div><button className="button secondary" type="button" onClick={refreshAssignments} disabled={assignmentLoading}>Refresh</button></div>
        {visibleAssignments.some(item => item.status === "OPEN") && <><div className="volunteer-entry"><label htmlFor="volunteerName">Volunteer name <span>(demo-only; there is no login)</span></label><input required id="volunteerName" value={volunteerName} onChange={event => setVolunteerName(event.target.value)} maxLength={80} autoComplete="off" placeholder="e.g. Asha Demo" /></div>
        <p className="quiet-text">Use a fictional name for this demo. The first successful claim changes a pickup from OPEN to CLAIMED.</p></>}
        <div className="state-label" role="status">{assignmentLoading ? 'Loading assignments…' : assignmentError ? 'Assignments unavailable' : `${visibleAssignments.length} simulated ${visibleAssignments.length === 1 ? 'pickup' : 'pickups'}`}</div>
        {assignmentError ? <div className="empty-state error-state" role="alert">Could not load assignments: {assignmentError}</div> : assignmentLoading ? <div className="empty-state">Loading simulated pickup assignments…</div> : visibleAssignments.length ? <div className="assignment-list">
          {visibleAssignments.map(item => {
            const status = String(item.status || 'OPEN').toUpperCase();
            const statusClass = status === 'CLAIMED' ? 'claimed' : status === 'OPEN' ? 'open' : 'other';
            return <article className="assignment-card" key={item.id}>
              <div className="assignment-main">
                {claimResult?.id === item.id && <strong role="status">{claimResult.message}</strong>}<strong>{item.collectionPointName || 'Collection point'} <span aria-hidden="true">→</span> {item.shelterName || 'Shelter request'}</strong>
                <span>{formatCount(item.quantity)} blankets · {item.priority || '—'} priority{item.distanceKm == null ? '' : ` · ${formatDistance(item.distanceKm)} straight-line estimate`}</span>
                {status === 'CLAIMED' && <span>Claimed by {item.volunteerName || 'Demo volunteer'}</span>}
              </div>
              <div className="assignment-actions">
                {!pickupId && status !== 'CANCELLED' && <a className="text-button" href={pickupLink(item.id)} target="_blank" rel="noopener noreferrer">Volunteer link ↗</a>}<span className={`status-pill ${statusClass}`}>{status}</span>
                {status === 'OPEN' && <button className="button primary small" type="button" onClick={() => claimAssignment(item)} disabled={claimingId === item.id}>{claimingId === item.id ? 'Claiming…' : 'Claim pickup'}</button>}
              </div>
            </article>;
          })}
        </div> : <div className="empty-state">{pickupId ? 'This pickup is unavailable. Contact your coordinator.' : 'No pickups yet. Generate and approve an allocation plan to reserve stock and open pickups.'}</div>}
      </section>

      {!pickupId && <section className="forms-grid" aria-label="Add simulated records">
        <article className="panel">
          <div className="panel-heading"><div><h2>Add collection point</h2><p>Add a simulated usable-stock location.</p></div></div>
          <form className="form-grid" onSubmit={handleCreatePoint}>
            <div className="field"><label htmlFor="pointName">Name</label><input id="pointName" name="name" required maxLength={80} placeholder="East demo hub" /></div>
            <div className="field"><label htmlFor="pointInventory">Usable blankets</label><input id="pointInventory" name="inventory" type="number" min="0" step="1" required defaultValue="0" /></div>
            <div className="field full"><label htmlFor="pointLocation">Approximate area</label><input id="pointLocation" name="location" required maxLength={120} placeholder="East Delhi area · simulated" /></div>
            <div className="field"><label htmlFor="pointLatitude">Approximate demo latitude</label><input id="pointLatitude" name="latitude" type="number" min="-90" max="90" step="any" required placeholder="28.6139" /></div>
            <div className="field"><label htmlFor="pointLongitude">Approximate demo longitude</label><input id="pointLongitude" name="longitude" type="number" min="-180" max="180" step="any" required placeholder="77.2090" /></div>
            <div className="form-actions"><button className="button primary" type="submit" disabled={pointBusy}>{pointBusy ? 'Adding…' : 'Add point'}</button></div>
          </form>
        </article>
        <article className="panel">
          <div className="panel-heading"><div><h2>Add shelter request</h2><p>Add a simulated request for blankets.</p></div></div>
          <form className="form-grid" onSubmit={handleCreateRequest}>
            <div className="field"><label htmlFor="requestName">Name</label><input id="requestName" name="name" required maxLength={80} placeholder="South shelter request" /></div>
            <div className="field"><label htmlFor="requestQuantity">Blankets requested</label><input id="requestQuantity" name="quantity" type="number" min="1" step="1" required defaultValue="10" /></div>
            <div className="field full"><label htmlFor="requestLocation">Approximate area</label><input id="requestLocation" name="location" required maxLength={120} placeholder="South Delhi area · simulated" /></div>
            <div className="field"><label htmlFor="requestPriority">Priority</label><select id="requestPriority" name="priority" defaultValue="MEDIUM"><option>CRITICAL</option><option>HIGH</option><option>MEDIUM</option></select></div>
            <div className="field"><label htmlFor="requestLatitude">Approximate demo latitude</label><input id="requestLatitude" name="latitude" type="number" min="-90" max="90" step="any" required placeholder="28.6139" /></div>
            <div className="field"><label htmlFor="requestLongitude">Approximate demo longitude</label><input id="requestLongitude" name="longitude" type="number" min="-180" max="180" step="any" required placeholder="77.2090" /></div>
            <div className="form-actions"><button className="button primary" type="submit" disabled={requestBusy}>{requestBusy ? 'Adding…' : 'Add request'}</button></div>
          </form>
        </article>
      </section>}

      <footer className="page-foot">Demo only · All records are simulated</footer>
      {notice && <div className={`toast ${notice.error ? 'toast-error' : ''}`} role="status" aria-live="polite">{notice.message}</div>}
    </main>
  );
}

export default App;
