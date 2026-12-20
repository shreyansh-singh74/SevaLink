import { useState } from 'react';
import './DriveReport.css';

const clock = new Intl.DateTimeFormat('en-IN', {
  timeZone:'Asia/Kolkata', dateStyle:'medium', timeStyle:'short',
});
const stamp = value => value ? clock.format(new Date(value)) : '—';
const sum = (rows, fn) => rows.reduce((total,row) => total + (fn(row) || 0), 0);
const status = {
  ASSIGNED:'Awaiting driver', CLAIMED:'Accepted', PICKED_UP:'In transit',
  DELIVERED:'Awaiting receipt', RECEIVED:'Received', RETURNED:'Returned', DECLINED:'Released',
};
const tag = t => '#' + t.id.slice(-6);
const held = t => t.received - t.distributed - (t.heldReturn || 0);
const gap = t => t.status === 'RECEIVED' ? t.quantity - t.received - (t.resolved || 0) : 0;
const returned = t => t.status === 'RETURNED' ? t.quantity : (t.returned || 0) + (t.heldReturn || 0);

// Keep free-form notes, contacts, access links and volunteer identities out of reports.
const eventTypes = ['Drive created','Drive closed','Volunteer added','Distributor added',
  'Accepted','Collected','Delivery reported','Released before collection','Help requested',
  'Incident resolved','Custody transferred','New driver link','New receiver link'];
function describeEvent({message}) {
  const ref = message.match(/^#[0-9a-f]{6} · /)?.[0] || '';
  const action = message.slice(ref.length);
  const fixed = eventTypes.find(label => action === label || action.startsWith(label+' · ' ) || action.startsWith(label+' to '));
  if (fixed) return ref + fixed;
  const quantity = action.match(/^\d+ (?:of \d+ received|handed out|returned|lost|found|damaged|physically returned|added at)\b/)?.[0];
  if (quantity) return ref + quantity.replace(/added at$/, 'donated');
  if (ref) return ref + 'Trip assigned';
  if (action.endsWith('added to stock')) return 'Pickup point added';
  if (action.endsWith('requested')) return 'Delivery requested';
  if (action.includes(' revised to ')) return 'Request updated';
  return 'Team availability updated';
}

export function reportFor(s) {
  const {points, trips, requests} = s;
  const donated = sum(points,p=>p.donated);
  const distributed = sum(trips,t=>t.distributed);
  const demand = sum(requests,r=>r.quantity);
  const unmet = sum(requests,r=>r.quantity-r.allocatedQuantity);
  const totalBy = (...keys) => sum(trips,t=>keys.includes(t.status) ? t.quantity : 0);
  const balance = [
    ['Available at hubs',sum(points,p=>p.inventory)],
    ['Reserved at hubs',totalBy('ASSIGNED','CLAIMED')],
    ['In transit',totalBy('PICKED_UP')],
    ['Awaiting receipt',totalBy('DELIVERED')],
    ['Disputed',sum(trips,gap)],
    ['Held at destinations',sum(trips,held)],
    ['Handed out',distributed],
    ['Damaged',sum(trips,t=>t.damaged)],
    ['Lost',sum(trips,t=>t.lost)],
  ];
  const difference = donated - sum(balance,row=>row[1]);
  const blockers = [];
  if (difference) blockers.push('Stock totals differ by '+Math.abs(difference)+'. Check all movements.');
  if (!distributed) blockers.push('Record at least one handout.');
  for (const r of requests) {
    if (r.quantity>r.allocatedQuantity) blockers.push(r.name+' · '+(r.quantity-r.allocatedQuantity)+' unallocated. '+
      (r.confirmed ? 'Allocate stock or revise the request.' : 'Confirm demand and receiving hours.'));
  }
  for (const t of trips) {
    const prefix = tag(t)+' · ';
    if (t.problem) blockers.push(prefix+'Resolve the reported incident.');
    if (['ASSIGNED','CLAIMED'].includes(t.status)) blockers.push(prefix+'Complete or release this pickup.');
    if (t.status==='PICKED_UP') blockers.push(prefix+'Record delivery or a physical return.');
    if (t.status==='DELIVERED') blockers.push(prefix+'Obtain the receiving count.');
    if (gap(t)) blockers.push(prefix+'Reconcile '+gap(t)+' missing blankets.');
    if (held(t)) blockers.push(prefix+'Record handout or return of '+held(t)+' held blankets.');
  }
  const summary = [
    ['Donated',donated], ['Handed out',distributed], ['Still to hand out',demand-distributed],
    ['Unallocated demand',unmet],
  ];
  const tables = [
    ['Pickup points',['Hub','Donated','Available','Reserved','Returns¹'],points.map(p=>{
      const loads = trips.filter(t=>t.collectionPointId===p.id);
      return [p.name,p.donated,p.inventory,sum(loads,t=>['ASSIGNED','CLAIMED'].includes(t.status)?t.quantity:0),sum(loads,returned)];
    })],
    ['Delivery points',['Destination','Requested','Allocated','Held','Handed out','Unallocated'],requests.map(r=>{
      const loads = trips.filter(t=>t.shelterRequestId===r.id);
      return [r.name+(r.cancelled?' (retired)':r.confirmed?'':' (draft)'),r.quantity,r.allocatedQuantity,
        sum(loads,held),sum(loads,t=>t.distributed),r.quantity-r.allocatedQuantity];
    })],
    ['Trip ledger',['Trip','Destination','Status','Load','Received','Handed out','Disputed','Returns¹'],
      trips.map(t=>[tag(t),requests.find(r=>r.id===t.shelterRequestId)?.name || '—',status[t.status],
        t.quantity,t.received,t.distributed,gap(t),returned(t)])],
    ['History',['When (IST)','Recorded by','Activity'],s.events.map(e=>[stamp(e.time),
      ['Coordinator','Receiving link'].includes(e.actor)?e.actor:'Driver',describeEvent(e)])],
  ];
  return {summary,balance,blockers,tables,difference,totalReturns:sum(trips,returned)};
}

function exportCsv(s,report) {
  const rows = [['SevaLink',s.name,s.simulated?'Simulation':'Drive',s.closed?'Closed':'In progress'],
    ['Last activity (IST)',stamp(s.events[0]?.time)],[],...report.summary,[],['Stock balance'],...report.balance,
    ['Returns (already credited)',report.totalReturns],['Difference',report.difference],
    ...report.tables.flatMap(([title,columns,records])=>[[],[title],columns,...records])];
  const cell = value => {
    const str = String(value);
    const safe = typeof value==='string' && /^\s*[=+@-]/.test(str) ? "'"+str : str;
    return '"'+safe.replaceAll('"','""')+'"';
  };
  const csv = rows.map(row=>row.map(cell).join(',')).join('\r\n');
  const url=URL.createObjectURL(new Blob(['\uFEFF',csv],{type:'text/csv;charset=utf-8'}));
  const link=document.createElement('a');
  link.href=url;
  link.download='sevalink-'+(s.closed?'final':'progress')+'.csv';
  link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
}

export default function DriveReport({state,send,busy}) {
  const [note,setNote] = useState('');
  const [error,setError] = useState('');
  const report=reportFor(state);
  const {summary,balance,tables,blockers,difference,totalReturns}=report;
  async function close(event) {
    event.preventDefault();
    if (busy || blockers.length || !note.trim() || !window.confirm('Close this drive permanently? You can still print or export the final report.')) return;
    setError('');
    try {
      if (!await send({action:'close',note:note.trim()})) setError('Could not close the drive. Check the latest records.');
    } catch {
      setError('Could not close the drive. Check your connection and refresh.');
    }
  }
  return <section className="drive-report">
    <header>
      <div>
        <p className="eyebrow">{state.simulated && 'Simulation · '}{state.closed?'Final report':'Progress report'}</p>
        <h2>{state.name}</h2>
        <p>Last activity {stamp(state.events[0]?.time)} IST · All quantities are blankets.</p>
      </div>
      <div className="dr-actions">
        <button type="button" className="button secondary" onClick={()=>window.print()}>Print / Save PDF</button>
        <button type="button" className="button primary" onClick={()=>exportCsv(state,report)}>Export CSV</button>
      </div>
    </header>
    <dl className="dr-summary">{summary.map(([key,value])=><div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>
    <div className="dr-columns">
      <article className="panel">
        <h3>Stock balance</h3>
        <dl>{balance.map(([key,value])=><div key={key}><dt>{key}</dt><dd>{value}</dd></div>)}</dl>
        <strong>{difference?'Difference of '+Math.abs(difference):'Stock totals balance'}</strong>
        <p>¹ Returns total {totalReturns}. Returned stock has already been credited to hubs and can be assigned again.</p>
      </article>
      <article className="panel">
        <h3>{state.closed?'Drive closed':blockers.length?'Before closing':'Ready to close'}</h3>
        <p>Handouts count blankets given to people. A shelter receipt alone records stock held at the destination.</p>
        {blockers.length>0 && <ul>{blockers.map((text,i)=><li key={i}>{text}</li>)}</ul>}
        {!state.closed && !blockers.length && <form onSubmit={close}>
          <label className="field">Closing note
            <textarea value={note} onChange={e=>setNote(e.target.value)} required maxLength={240} rows={3}
              placeholder="Confirm the final count and where any remaining stock is held." />
          </label>
          <p>Closing locks all changes. Contact details, private links and free-form notes are omitted from the report.</p>
          <button type="submit" className="button primary" disabled={busy||!note.trim()}>Close drive</button>
          {error && <p role="alert">{error}</p>}
        </form>}
      </article>
    </div>
    {tables.map(([title,columns,rows])=><article key={title} className="panel">
      <h3>{title}</h3>
      {rows.length ? <div className="dr-scroll"><table aria-label={title}>
        <thead><tr>{columns.map(column=><th scope="col" key={column}>{column}</th>)}</tr></thead>
        <tbody>{rows.map((row,i)=><tr key={i}>{row.map((value,j)=><td key={j}>{value}</td>)}</tr>)}</tbody>
      </table></div> : <p>No records yet.</p>}
    </article>)}
  </section>;
}
