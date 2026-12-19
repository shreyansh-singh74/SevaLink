import { useEffect, useRef, useState } from 'react';

export default function RequestReview({ request, assignments, onClose, onSave }) {
  const dialog = useRef(null);
  const [input, setInput] = useState(String(request.quantity));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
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
    if (!valid || busy || blocked || quantity === request.quantity) return;
    setBusy(true);
    try {
      await onSave(request, quantity, replan ? open.map(item => item.id) : null);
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
        <p>Currently requesting {request.quantity} blankets · {committed} reserved</p>
        <label className="field">New total needed
          <input autoFocus required type="number" min="1" step="1" value={input} disabled={busy}
            onChange={event => { setInput(event.target.value); setError(''); }} />
        </label>
        <div className="review-summary" aria-live="polite">
          {blocked ? <p role="alert">Manual review needed. Volunteers already claimed {protectedCount} blankets. Contact them before reducing this request. No pickups will change.</p>
            : replan ? <>
              <strong>{protectedCount} claimed blankets stay with their volunteers.</strong>
              <p>Cancel {open.length} open {open.length === 1 ? "pickup" : "pickups"} for this request and return {released} blankets to stock.</p>
              <p>{quantity - protectedCount} still needed here. Generate and approve a new plan separately.</p>
            </> : <p>All existing pickups stay in place.</p>}
        </div>
        {error && <p role="alert" className="inline-error">{error}</p>}
        <div className="approval-row">
          <button type="button" className="button secondary" disabled={busy} onClick={onClose}>Cancel</button>
          <button type="submit" className="button primary" disabled={busy || blocked || !valid || quantity === request.quantity}>
            {busy ? 'Saving…' : replan ? 'Confirm & release open pickups' : 'Save request'}
          </button>
        </div>
      </form>
    </dialog>
  );
}
