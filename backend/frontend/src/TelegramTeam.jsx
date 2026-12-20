import {useState} from 'react';
import './TelegramTeam.css';

const bot = 'https://t.me/BlanketRunIndiaBot';

export function TelegramOffers({state,send,busy,go}) {
  const joined=state.people.filter(p=>p.telegram && !p.telegramStopped);
  const available=joined.filter(p=>p.available).length;
  return <section className="panel telegram-offers">
    <div>
      <h2>Telegram offers {state.broadcast && '· On'}</h2>
      <p>{state.broadcast
        ? 'The bot alerts volunteers to new loads. Pausing stops new claims and keeps current trips active.'
        : 'Publish current and future suggested loads. Volunteers can claim a pickup, mark it collected and report delivery in the bot.'}</p>
      <button className="text-button" onClick={()=>go('team')}>{joined.length
        ? available+' of '+joined.length+' Telegram volunteers available'
        : 'Invite volunteers on Telegram'}</button>
    </div>
    <button className={'button '+(state.broadcast?'secondary':'primary')} disabled={busy}
      onClick={()=>send({action:state.broadcast?'pauseOffers':'publish'})}>
      {state.broadcast?'Pause offers':'Publish to Telegram'}
    </button>
  </section>;
}

export default function TelegramTeam({state,invite,send,busy,go,time}) {
  const [copy,setCopy]=useState('');
  const joined=state.people.filter(p=>p.telegram && !p.telegramStopped).length;
  const active=state.joinUntil*1000>Date.now();
  const code=active && invite?.until===state.joinUntil && invite.code;
  const link=code && bot+'?start='+encodeURIComponent(code);
  async function copyLink() {
    try {
      await navigator.clipboard.writeText(link);
      setCopy('copied');
    } catch {setCopy('manual');}
  }
  return <section className="panel telegram-invite">
    <h2>Invite volunteers on Telegram</h2>
    <p>Share one link with your trusted group. Each volunteer opens @BlanketRunIndiaBot, taps Start and joins the drive. They can leave with /stop.</p>
    {code && <div className="telegram-code">
      <strong>Volunteer code</strong>
      <code>{code}</code>
      <p>Anyone with this code can join. It expires in 24 hours. Check names with your team.</p>
      <div className="telegram-actions">
        <button className="button primary" onClick={copyLink}>{copy==='copied'?'Invite link copied':'Copy invite link'}</button>
        <a href={link} target="_blank" rel="noreferrer">Open bot</a>
      </div>
      {copy==='manual' && <label className="field">Copy this invitation<input readOnly value={link} onFocus={e=>e.target.select()}/></label>}
    </div>}
    {active && <p>Code expires {time(state.joinUntil*1000)}. {code?'Volunteers can also paste it in the bot.':'Replace it if you need another copy.'}</p>}
    <div className="telegram-actions">
      {!code && <button className={'button '+(active?'secondary':'primary')} disabled={busy} onClick={()=>{
        if(active && !window.confirm('Replace this code? The previous invitation will stop working.'))return;
        setCopy('');
        return send({action:'joinCode'});
      }}>{active?'Replace code':'Create volunteer code'}</button>}
      {active && <button className="text-button" disabled={busy} onClick={()=>send({action:'disableCode'})}>Disable code</button>}
    </div>
    <div className="drive-line">
      <strong>{joined} joined via Telegram</strong>
      <p>{state.broadcast?'Published offers are open for claims.':'Review the suggested loads and publish them once. The bot will handle alerts and claims.'}</p>
      <button className="button secondary" onClick={()=>go('assign')}>{state.broadcast?'Manage offers':'Review & publish offers'}</button>
    </div>
  </section>;
}
