import {useRef, useState} from 'react';
import {ArrowRight, ClipboardCheck, Send, PackageCheck, RotateCcw} from 'lucide-react';
import {Button} from '@/components/ui/button';
import {Card} from '@/components/ui/card';
import RunRoute from "./RunRoute";
import './Home.css';

export function BlanketHandoff() {
  return (
    <svg className="handoff" viewBox="0 0 560 470" aria-hidden="true">
      <defs>
        <pattern id="threads" width="5" height="5" patternUnits="userSpaceOnUse">
          <path d="M0 0h5M0 2.5h5" stroke="#ffffff" strokeOpacity=".26" strokeWidth=".7"/>
          <path d="M1 0v5M4 0v5" stroke="#182246" strokeOpacity=".2" strokeWidth=".65"/>
        </pattern>
        <pattern id="checks" width="64" height="64" patternUnits="userSpaceOnUse">
          <rect width="64" height="64" fill="#415dde"/>
          <path d="M11 0v64M0 11h64" stroke="#162978" strokeWidth="20" strokeOpacity=".58"/>
          <path d="M37 0v64M0 37h64" stroke="#9ef5e6" strokeWidth="6"/>
          <path d="M45 0v64M0 45h64M7 0v64M0 7h64" stroke="#9ef5e6" strokeWidth="1.5"/>
        </pattern>
        <pattern id="diamonds" width="36" height="26" patternUnits="userSpaceOnUse">
          <rect width="36" height="26" fill="#e5eaff"/>
          <path d="M0 13L18 0l18 13-18 13Z" fill="none" stroke="#4555c9" strokeWidth="3"/>
          <path d="M11 13l7-6 7 6-7 6Z" fill="#11756e"/>
        </pattern>
        <pattern id="cuff" width="9" height="9" patternUnits="userSpaceOnUse">
          <path d="M4 0v9" stroke="#13194a" strokeOpacity=".36" strokeWidth="3"/>
        </pattern>
        <g id="blanket">
          <rect width="312" height="62" rx="23" fill="url(#threads)" />
          <path d="M18 6h275q13 0 13 17v16q0 17-13 17H18" stroke="#e8faff" strokeWidth="2" strokeDasharray="3 5" fill="none" opacity=".8"/>
          <path d="M0 35Q6 52 28 51H285Q307 52 312 35Q312 62 288 62H24Q0 62 0 35" fill="#112357" opacity=".26" />
        </g>
      </defs>
      <circle cx="280" cy="237" r="211" fill="#e1ecff"/>
      <circle cx="345" cy="132" r="72" fill="#ffcc57"/>
      <path d="M100 128h184m-160-16h96m195 47h110m-161-12h130" stroke="#f6f8fc" strokeWidth="4"/>
      <path d="M197 63q12 0 18 10 4-12 17-15m-91 27q10 0 16 8 3-9 13-10m277 20q10-1 15 7 5-10 15-12" fill="none" stroke="#192b61" strokeWidth="3" strokeLinecap="round"/>
      <g transform="translate(125 248) rotate(-4 156 31)">
        <rect width="312" height="62" rx="23" fill="#076d70"/>
        <path d="M51 0v62M259 0v62" stroke="#56dec6" strokeWidth="19"/>
        <path d="M33 0v62M69 0v62M241 0v62M277 0v62" stroke="#c2fff6" strokeWidth="4"/>
        <use href="#blanket"/>
      </g>
      <g transform="translate(114 188) rotate(-2 156 31)">
        <rect width="312" height="62" rx="23" fill="#f9fbff"/>
        <rect y="17" width="312" height="26" fill="url(#diamonds)"/>
        <use href="#blanket"/>
      </g>
      <g transform="translate(129 131) rotate(1 156 31)">
        <rect width="312" height="62" rx="23" fill="url(#checks)"/>
        <use href="#blanket"/>
        <path d="M18 31h76q12-1 12 10" fill="none" stroke="#192b61" strokeWidth="4" strokeLinecap="round"/>
      </g>
      <path fill="#a85932" d="M68 315l59-45q9-6 21-3l30 16q9 9-2 13l-30-5 21 22 70-5q19 0 18 10l-22 16-62 25q-18 8-51 8l-34 21Z"/>
      <path d="M174 330l59-14m-52 24 47-13" stroke="#733f2b" strokeWidth="2" fill="none"/>
      <path fill="#d68b53" d="M500 302l-63-58q-9-6-21 0l-39 18q-9 13 7 14l31-6-21 26-72 7q-20 2-16 14l36 14 61 12 39 4 42 24Z"/>
      <path d="M387 312l-64-3m62 13-48-5" stroke="#9d5737" strokeWidth="2" fill="none"/>
      <g transform="translate(109 341) rotate(-37)">
        <path fill="#192b61" d="M-160-57H0V53H-100Z"/>
        <rect x="-19" y="-54" width="36" height="105" rx="7" fill="#4164bd"/>
        <rect x="-19" y="-54" width="36" height="105" rx="7" fill="url(#cuff)"/>
      </g>
      <g transform="translate(457 320) rotate(38)">
        <path fill="#0a8079" d="M140-57H0V53H110Z"/>
        <rect x="-18" y="-51" width="36" height="102" rx="7" fill="#48c9b6"/>
        <rect x="-18" y="-51" width="36" height="102" rx="7" fill="url(#cuff)"/>
      </g>
    </svg>
  );
}

const stages = [
  ['Ready for pickup', 'Claim pickup', 'Lahori Gate needs 20 blankets. Can you collect them from Karol Bagh?', 'The bot offers this load to volunteers who joined the drive.'],
  ['Claimed', 'Mark picked up', 'This trip is yours. Check the count at Karol Bagh before you leave.', 'The first claim reserves all 20 blankets. Other volunteers can take the next load.'],
  ['In transit', 'Mark delivered', 'Take the 20 blankets to Lahori Gate. Tap below once the shelter takes them.', 'The coordinator can see which blankets are on the road.'],
  ['Delivered', 'Confirm 20 received', 'The volunteer has finished the trip. The shelter lead confirms all 20 arrived by phone.', 'The trip leaves the active list. The coordinator records the shelter’s count.'],
  ['Received', 'Record 20 handed out', 'The shelter team reports handing out the full batch. Add that count to the drive report.', 'All 20 are at the shelter. Handouts are counted separately.'],
  ['Handed out', 'Try again', 'All 20 blankets reached people at Lahori Gate. This request is complete.', 'The drive report shows 20 collected, 20 received and 20 handed out.'],
];

export default function Home() {
  const [stage,setStage] = useState(0);
  const demo = useRef(null);
  const [status,action,message,update] = stages[stage];
  const volunteer = stage < 3;
  const done = stage === stages.length - 1;
  function showDemo() {
    demo.current.focus({preventScroll:true});
    demo.current.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
  }
  return <>
    <section className="run-opening">
      <div>
        <h1>Run a winter<br/>blanket drive.</h1>
        <p>Match donated blankets to shelter requests. Volunteers claim trips on Telegram, and you can follow every delivery from one dashboard.</p>
        <div className="run-actions">
          <Button className="run-action" onClick={showDemo}>Try a delivery <ArrowRight size={18}/></Button>
          <a href="#drives">Start a drive</a>
        </div>
      </div>
      <BlanketHandoff/>
    </section>
    <section className="delivery-demo" aria-labelledby="demo-title" ref={demo} tabIndex={-1}>
      <div className="demo-heading">
        <h2 id="demo-title">Follow 20 blankets across Delhi</h2>
        <span>Interactive demo · Sample data</span>
      </div>
      <div className="run-bento">
        <Card className="run-tile run-chat">
          <div className="tile-label">
            {volunteer ? <><Send size={19}/> Telegram · Volunteer</> : <><ClipboardCheck size={19}/> Coordinator</>}
            <span>{stage+1} / {stages.length}</span>
          </div>
          <div aria-live="polite" aria-atomic="true">
            <h3>{status}</h3>
            <p>{message}</p>
          </div>
          <Button className="run-action" onClick={()=>setStage(done?0:stage+1)}>
            {action}{done?<RotateCcw size={17}/>:<ArrowRight size={17}/>}
          </Button>
        </Card>
        <Card className="run-tile route-window">
          <RunRoute stage={stage}/>
        </Card>
        <Card className="run-tile run-progress">
          <div className="tile-label"><PackageCheck size={20}/> Coordinator dashboard</div>
          <div className="route-progress" aria-hidden="true">{stages.map(([label],i)=><span key={label} data-lit={i<=stage}/>)}</div>
          <p>{update}</p>
        </Card>
        <Card className="run-tile run-ledger">
          {['At pickup','In transit',stage===3?'To confirm':'At shelter','Handed out'].map((label,i)=>
            <div key={label}><strong>{[0,0,1,2,2,3][stage]===i?20:0}</strong>{label}</div>)}
        </Card>
      </div>
    </section>
    <section className="drive-intro">
      <div><h2>Set up your own drive</h2>
        <p>Add a pickup pin from Google Maps, choose a Delhi shelter or add your own, then invite volunteers with one Telegram link.</p>
      </div>
      <Button asChild className="run-action"><a href="#drives">My drives <ArrowRight size={18}/></a></Button>
    </section>
  </>;
}
