import { useEffect, useState } from 'react';
import './Operations.css';

const stamp = new Intl.DateTimeFormat('en-IN', {
  timeZone: 'Asia/Kolkata', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit',
});
const time = value => stamp.format(new Date(value)) + ' IST';
const sum = (items, pick = row => row.quantity) => items.reduce((n, row) => n + Number(pick(row) || 0), 0);
const priority = { CRITICAL: 0, HIGH: 1, MEDIUM: 2 };
const shortfall = request => Math.max(0, request.quantity - (request.allocatedQuantity || 0));
const unaccounted = item => item.receiptAt ? Math.max(0, item.quantity - item.receivedQuantity) : 0;

export function RequestFields() {
  return <>
    <label className="field">Minimum blankets per trip
      <input name="minimumLoad" type="number" min="1" step="1" required defaultValue="1" />
    </label>
    <label className="field">Receiving until (IST, optional)
      <input name="receivingUntil" type="datetime-local" />
    </label>
    <label className="field">Need last confirmed (IST, optional)
      <input name="confirmedAt" type="datetime-local" />
    </label>
    <label className="field">Confirmed by (optional role)
      <input name="confirmedBy" maxLength={60} placeholder="e.g. Night supervisor" />
    </label>
  </>;
}

function notice(item, now) {
  if (unaccounted(item)) return unaccounted(item) + ' outstanding after receipt. Check with the volunteer.';
  if (item.problem && item.status !== 'DELIVERED') return typeof item.problem === 'string' ? item.problem : 'Volunteer reported a problem.';
  if (item.status === 'DELIVERED') return item.receiptAt ? '' : 'Check the received quantity with the shelter.';
  if (Date.parse(item.receivingUntil) <= now) return 'Receiving window closed. Call before dispatch.';
  if (Date.parse(item.expectedArrival) > Date.parse(item.receivingUntil)) return 'Arrival falls after closing. Check the receiving time.';
  if (Date.parse(item.expectedArrival) < now) return 'Expected arrival passed. Check with the volunteer.';
  if (item.status === 'OPEN') return 'Needs a volunteer';
  return '';
}

export function Overview({ points, requests, assignments, loading, onSelect }) {
  const [now, setNow] = useState(Date.now);
  useEffect(() => {
    const interval = setInterval(() => setNow(Date.now()), 30000);
    return () => clearInterval(interval);
  }, []);
  const active = assignments.filter(item => item.status !== 'CANCELLED');
  const pending = active.filter(item => item.status === 'OPEN');
  const waiting = sum(pending);
  const criticalWaiting = sum(pending.filter(item => item.priority === "CRITICAL"));
  const missing = sum(requests, shortfall);
  const available = sum(points, point => point.usableInventory ?? point.inventory);
  const outstanding = sum(active, unaccounted);
  const confirmed = sum(active, item => item.receiptAt ? item.receivedQuantity : 0);
  const unresolved = active.filter(item => notice(item, now)).sort((a,b) =>
    Number(!!(b.problem || unaccounted(b))) - Number(!!(a.problem || unaccounted(a))) ||
    priority[a.priority] - priority[b.priority] ||
    (Date.parse(a.receivingUntil) || Infinity) - (Date.parse(b.receivingUntil) || Infinity));
  const needs = requests.filter(shortfall).sort((a,b) => priority[a.priority] - priority[b.priority]);
  const title = outstanding ? `${outstanding} blankets need a count check`
    : waiting ? `${waiting} blankets still need a volunteer`
    : missing ? `${missing} blankets still need stock` : 'Drive overview';
  return <section className="ops">
    <h1>{loading ? 'Checking the drive…' : title}</h1>
    <div className="ops-grid">
      <article className="panel">
        <h2>Needs attention</h2>
        {!loading && criticalWaiting > 0 && <p className="op-alert">{criticalWaiting} blankets for critical requests still need a driver.</p>}
        {unresolved.map(item => <div className="op-row" key={item.id}>
          <div><strong>{item.shelterName} · {item.quantity} blankets</strong>
            <p>#{item.id.slice(-6)} · {item.collectionPointName} · {item.priority?.toLowerCase()} priority</p>
            <p className="op-alert">{notice(item, now)}</p>
            {item.expectedArrival && <p>Expected arrival {time(item.expectedArrival)}</p>}
            {item.receivingUntil && <p>Receiving until {time(item.receivingUntil)}</p>}
            {item.minimumLoad > 1 && <p>At least {item.minimumLoad} per trip</p>}
          </div>
          {item.status === 'DELIVERED' || item.receiptAt
            ? <a href="#activity" onClick={() => onSelect(item.id)}>Review receipt</a> : <a href="#pickups" onClick={() => onSelect(item.id)}>View pickup</a>}
        </div>)}
        {!unresolved.length && !loading && <p>No pickups waiting for attention.</p>}
      </article>
      <aside>
        <article className="panel">
          <h2>Blanket counts</h2>
          <dl>{[
            ['Available at hubs', available],
            ['Waiting for volunteers', waiting],
            ['Claimed', sum(active.filter(a => a.status === 'CLAIMED'))],
            ['In transit', sum(active.filter(a => a.status === 'PICKED_UP'))],
            ['Awaiting receipt', sum(active.filter(a => a.status === 'DELIVERED' && !a.receiptAt))],
            ['Received', confirmed],
            ['Disputed quantity', outstanding],
          ].map(([label,n]) => <div className="op-row" key={label}><dt>{label}</dt><dd>{loading ? '…' : n}</dd></div>)}</dl>
          <a href="#activity">View activity</a>
        </article>
        <article className="panel">
          <h2>Unallocated demand</h2>
          {needs.map(r => <div className="op-row" key={r.id}><div><strong>{r.name}</strong>
            <p>{r.priority.toLowerCase()} priority · {r.confirmedAt ? 'Confirmed ' + time(r.confirmedAt) : 'Confirmation unknown'}</p>
            {r.receivingUntil && <p>Receiving until {time(r.receivingUntil)}</p>}
          </div><b>{shortfall(r)}</b></div>)}
          {!needs.length && !loading && <p>No unallocated requests.</p>}
          <div className="op-actions"><a href="#dispatch">Stock &amp; requests</a><a href="#plan">Plan allocation</a><a href="#shelters">Shelter map</a></div>
        </article>
      </aside>
    </div>
  </section>;
}

function ReceiverLink({ base, item, code }) {
  const [copy, setCopy] = useState('');
  const url = base + '#' + encodeURIComponent(item.id) + '/' + encodeURIComponent(code);
  async function copyLink() {
    try {
      await navigator.clipboard.writeText(url);
      setCopy('copied');
    } catch {
      setCopy('manual');
    }
  }
  return <div>
    <button className="button secondary" type="button" onClick={copyLink}>Copy shelter receipt link</button>
    <p role="status">{copy === 'copied' && 'Link copied. '}Send privately to the receiving shelter. Anyone with this link can submit the count once.</p>
    {copy === 'manual' && <input aria-label="Copy this private link" readOnly value={url} onFocus={event => event.target.select()} />}
  </div>;
}

function Receipt({ item, api, onRefresh, receiptBase }) {
  const [issued, setIssued] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [amount, setAmount] = useState('');
  const [saved, setSaved] = useState(false);
  useEffect(() => {
    if (!issued) return;
    const id = setTimeout(() => setIssued(null), Math.max(0, issued.expiresAt * 1000 - Date.now()));
    return () => clearTimeout(id);
  }, [issued]);
  const difference = item.quantity - Number(amount);

  async function post(code) {
    if (busy) return;
    setBusy(true);
    setError('');
    try {
      const result = await api('/assignments/' + encodeURIComponent(item.id) + (code ? '/receipt' : '/receipt-code'), {
        method: 'POST',
        body: JSON.stringify(code ? { expectedVersion: issued?.version ?? item.version, code, receivedQuantity: Number(amount) } : {}),
      });
      if (!code) setIssued(result);
      else {
        setIssued(null);
        setSaved(true);
        await onRefresh();
      }
    } catch (failure) {
      setError(failure.message || 'Unable to update receipt. Refresh and try again.');
    } finally {
      setBusy(false);
    }
  }

  if (saved) return <p role="status">Receipt recorded. Refresh for the updated totals.</p>;
  return <div className="op-confirm">
    <p>Confirm the count with the receiving shelter. Keep the one-time code private.</p>
    {issued ? <p role="status">Receipt code <code>{issued.code}</code> · Expires {time(issued.expiresAt * 1000)}
      <button className="text-button" onClick={() => setIssued(null)}>Hide code</button></p>
      : <button className="text-button" disabled={busy} onClick={() => post()}>Generate receipt code</button>}
    {issued && receiptBase && <ReceiverLink key={issued.code} base={receiptBase} item={item} code={issued.code} />}
    <details><summary>Enter the shelter’s reply manually</summary>
    <form onSubmit={e => {
      e.preventDefault();
      const code = new FormData(e.currentTarget).get('code').trim();
      if (!code) return setError('Enter the receipt code.');
      post(code);
    }}>
      <label className="field">Received out of {item.quantity}
        <input type="number" min="0" max={item.quantity} step="1" required value={amount} onChange={e => setAmount(e.target.value)} />
      </label>
      <label className="field">Receipt code<input name="code" required autoComplete="off" /></label>
      <button className="button primary" disabled={busy}>{busy ? 'Working…' : 'Record receipt'}</button>
    </form></details>
    {amount && difference > 0 && <p className="op-alert" aria-live="polite">{difference} outstanding. Check with the volunteer before returning any stock.</p>}
    {error && <p className="op-alert" role="alert">{error}</p>}
  </div>;
}

export function Activity({ assignments, api, onRefresh, loading, cloud, receiptBase }) {
  const reports = assignments.filter(item => item.status === 'DELIVERED' && !item.receiptAt);
  const events = assignments.flatMap(item => [
    ['createdAt', 'Reserved'], ['claimedAt', 'Claimed'], ['pickedUpAt', 'Collected'],
    ['deliveredAt', 'Volunteer reported delivery'], ['receiptAt', 'Receipt recorded'],
    ['cancelledAt', 'Cancelled'], ['releasedAt', 'Released'], ['reopenedAt','Reopened'], ['problemAt', 'Problem reported'],
  ].filter(([field]) => Number.isFinite(Date.parse(item[field]))).map(([field, label]) => ({
    item, label, field, date: item[field],
  }))).sort((a,b) => Date.parse(b.date) - Date.parse(a.date));
  return <section className="ops">
    <h1>Pickup activity</h1>
    {reports.map(item => <article className="panel op-report" id={'task-' + item.id} tabIndex={-1} key={item.id}>
      <h2>{item.shelterName} · {item.quantity} reported delivered</h2>
      <p>{item.collectionPointName} · {item.volunteerId || item.volunteerName} · {item.id}</p>
      {cloud ? <Receipt item={item} api={api} onRefresh={onRefresh} receiptBase={receiptBase} /> : <p>Connect to AWS to record a receipt.</p>}
    </article>)}
    <article className="panel">
      <h2>Recorded milestones</h2>
      <p>Current pickup records, newest first. Times shown in Delhi.</p>
      {events.map(({item,label,field,date}) => <div className="op-row" key={item.id+field} id={field === 'receiptAt' ? 'task-' + item.id : undefined} tabIndex={field === 'receiptAt' ? -1 : undefined}>
        <div><strong>{label} · {field === 'receiptAt' ? item.receivedQuantity : item.quantity} blankets</strong>
          <p>{item.collectionPointName} → {item.shelterName}</p>
          <p>{item.id}{field !== 'createdAt' && item.volunteerId && ' · ' + item.volunteerId}</p>
           {field === 'cancelledAt' && item.releaseReason && <p>{item.releaseReason}</p>}
          {field === 'receiptAt' && <p>{item.receiptSource === 'LINK' ? 'Submitted by receipt link' : 'Entered by the coordinator'}</p>}
          {field === 'receiptAt' && unaccounted(item) > 0 && <p className="op-alert">{notice(item, Date.now())}</p>}
        </div>
        <time dateTime={date}>{time(date)}</time>
      </div>)}
      {!events.length && <p>{loading ? 'Checking pickup records…' : 'Approve a plan to see pickup activity.'}</p>}
    </article>
  </section>;
}
