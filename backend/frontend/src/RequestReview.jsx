import { useEffect, useRef, useState } from 'react';

export default function RequestReview({ cloud, request, assignments, onClose, onSave }) {
  const dialog = useRef(null);
  const [input, setInput] = useState(String(request.quantity));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [editingWindow, setEditingWindow] = useState(false);
  const quantity = Number(input);
  const committed = Number(request.allocatedQuantity || 0);
  const open = assignments.filter(item => item.shelterRequestId === request.id && item.status === 'OPEN');
  const released = open.reduce((total, item) => total + Number(item.quantity), 0);
  const protectedCount = committed - released;
  const valid = Number.isSafeInteger(quantity) && quantity > 0;
  const replan = valid && quantity < committed;
  const blocked = replan && quantity < protectedCount;

  useEffect(() => {
    const modal = dialog.current;
    modal.showModal();
    return () => modal.close();
  }, []);

  async function submit(event) {
    event.preventDefault();
    if (busy || (!editingWindow && (!valid || blocked || quantity === request.quantity))) return;
    setBusy(true);
    try {
      if (editingWindow) {
        const form = new FormData(event.currentTarget);
        const terms = { minimumLoad: Number(form.get('minimumLoad')) };
        for (const field of ['receivingUntil','confirmedAt']) {
          if (form.get(field)) terms[field] = new Date(form.get(field) + '+05:30').toISOString();
        }
        if (form.get('confirmedBy')?.trim()) terms.confirmedBy = form.get('confirmedBy').trim();
        await onSave(request, request.quantity, null, terms);
      } else await onSave(request, quantity, replan ? open.map(item => item.id) : null);
    } catch (failure) {
      setError(failure.message);
      setBusy(false);
    }
  }

  return (
    <dialog ref={dialog} aria-labelledby="review-title" onCancel={event => busy ? event.preventDefault() : onClose()}>
      <form onSubmit={submit}>
        <p className="eyebrow">Review request change</p>
        <h2 id="review-title">{request.name}</h2>
        <p>Currently requesting {request.quantity} blankets · {committed} accounted for</p>
        {cloud && <button type="button" disabled={busy} className="text-button" onClick={() => {setEditingWindow(!editingWindow); setError('');}}>
          {editingWindow ? 'Edit quantity instead' : 'Update receiving details'}</button>}
        {editingWindow ? <fieldset disabled={busy}>
          <legend>Receiving details · Delhi time</legend>
          <p>Applies to future and open pickups only. Leave dates blank to keep existing times. Contact assigned volunteers directly.</p>
          <label className="field">Minimum per trip<input name="minimumLoad" type="number" required min="1" max={request.quantity} defaultValue={request.minimumLoad || 1} /></label>
          <label className="field">New closing time<input name="receivingUntil" type="datetime-local" /></label>
          <label className="field">Need confirmed at<input name="confirmedAt" type="datetime-local" /></label>
          <label className="field">Confirmed by (role)<input name="confirmedBy" maxLength={60} /></label>
        </fieldset> : <>
        <label className="field">New total needed
          <input autoFocus required type="number" min="1" step="1" value={input} disabled={busy}
            onChange={event => { setInput(event.target.value); setError(''); }} />
        </label>
        <div className="review-summary" aria-live="polite">
          {blocked ? <p role="alert">Manual review needed. {protectedCount} blankets are claimed, in transit or reported delivered. Check with the volunteers first. No pickups will change.</p>
            : replan ? <>
              <strong>{protectedCount} blankets stay protected, including any in transit or reported delivered.</strong>
              <p>Cancel {open.length} open {open.length === 1 ? "pickup" : "pickups"} for this request and return {released} blankets to stock.</p>
              <p>{quantity - protectedCount} still needed here. Generate and approve a new plan separately.</p>
            </> : <p>All existing pickups stay in place.</p>}
        </div>
        </>}
        {error && <p role="alert" className="inline-error">{error}</p>}
        <div className="approval-row">
          <button type="button" className="button secondary" disabled={busy} onClick={onClose}>Cancel</button>
          <button type="submit" className="button primary" disabled={busy || (!editingWindow && (blocked || !valid || quantity === request.quantity))}>
            {busy ? 'Saving…' : editingWindow ? 'Update open pickups' : replan ? 'Confirm & release open pickups' : 'Save request'}
          </button>
        </div>
      </form>
    </dialog>
  );
}
