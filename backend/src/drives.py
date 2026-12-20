"""Small drives. One versioned document per drive, with scoped expiring task links."""
import hashlib
import hmac
import json
import math
import os
import re
import secrets
import time
from datetime import datetime, timezone
from pathlib import Path

from drive_plan import plan
from map_links import expand, safe_url, matches_pin


class Conflict(ValueError):
    pass


def need(condition, message):
    if not condition:
        raise ValueError(message)


def string(data, key, limit=120, required=True):
    value = data.get(key, "")
    need(isinstance(value, str) and len(value.strip()) <= limit, f"Check {key} (maximum {limit} characters).")
    need(not required or value.strip(), f"Enter {key}.")
    return value.strip()


def count(data, key='quantity', minimum=1, maximum=100000):
    value = data.get(key)
    need(type(value) is int and minimum <= value <= maximum,
         f"Enter a whole number from {minimum} to {maximum} for {key}.")
    return value


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def date(value):
    dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    need(dt.tzinfo is not None, "Include time zone.")
    return dt


def uid():
    return secrets.token_hex(8)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def find(rows, key):
    for row in rows:
        if row['id'] == key:
            return row
    raise ValueError("Record unavailable. Refresh the drive.")


def log(s, actor, message):
    s['events'].insert(0, dict(time=now(), actor=actor, message=message))


def new_drive(b):
    owner = secrets.token_urlsafe(32)
    s = dict(id=uid(), name=string(b,'name',70), coordinator=string(b,'coordinator',60),
             coordinatorContact=string(b,'coordinatorContact',100), simulated=b.get('simulated') is True,
             ownerHash=digest(owner), version=0, points=[], requests=[], people=[], trips=[], events=[], closed=False)
    log(s,'Coordinator','Drive created')
    return s, owner


def check_unique(target,p):
    duplicate = next((r for r in target if not r.get('cancelled') and (
        r['name'].casefold() == p['name'].casefold() or
        (abs(r['latitude']-p['latitude']) < .00002 and abs(r['longitude']-p['longitude']) < .00002))), None)
    need(not duplicate, 'This name or pin already exists. Update its quantity or use a distinct entrance.')


def place(s, b, is_hub):
    p = dict(id=uid(), name=string(b,'name'), location=string(b,'location',240),
             contact=string(b,'contact',100), googleUrl=string(b,'googleUrl',2048,False))
    for key,limit in [('latitude',90),('longitude',180)]:
        n=b.get(key)
        need(type(n) in (int,float) and math.isfinite(n) and abs(n)<=limit,'Select a valid map pin.')
        p[key]=n
    if p['googleUrl']:
        need(safe_url(p['googleUrl']) and matches_pin(p['googleUrl'],p['latitude'],p['longitude']),
             'Check the Google Maps link against your pin.')
    target = s['points' if is_hub else 'requests']
    check_unique(target,p)
    quantity = count(b)
    if is_hub:
        p.update(inventory=quantity, donated=quantity)
    else:
        priority = b.get('priority')
        need(priority in ['CRITICAL','HIGH','MEDIUM'], 'Choose a priority.')
        p.update(quantity=quantity,allocatedQuantity=0,priority=priority,confirmed=False,
                 minimumLoad=count(b,'minimumLoad',1,quantity),receivingUntil='',cancelled=False)
        if b.get('confirmed') is True:
            confirm(p,b)
    target.append(p)
    log(s,'Coordinator',f"{p['name']} · {quantity} " + ('added to stock' if is_hub else 'requested'))


def confirm(r,b):
    cutoff = string(b,'receivingUntil',45)
    need(date(cutoff)>datetime.now(timezone.utc),'Set a future receiving deadline.')
    r.update(confirmed=True, confirmedAt=now(), receivingUntil=cutoff,
             confirmedBy=string(b,'confirmedBy',80))


def available(s,person):
    reserved = sum(t['quantity'] for t in s['trips']
        if t['personId']==person['id'] and t['status'] in ('ASSIGNED','CLAIMED','PICKED_UP'))
    if reserved and person.get('wholeLoad'):
        return 0
    return person['capacity'] - reserved


def eligible(r):
    return r['confirmed'] and not r['cancelled'] and date(r['receivingUntil'])>datetime.now(timezone.utc)


def assign(s,b):
    p=find(s['points'],b.get('collectionPointId'))
    r=find(s['requests'],b.get('shelterRequestId'))
    person=find(s['people'],b.get('personId'))
    need(eligible(r),'Confirm demand and current receiving hours first.')
    n=count(b)
    need(n<=p['inventory'] and n<=r['quantity']-r['allocatedQuantity'],'Stock or demand changed. Review the plan.')
    need(n>=r['minimumLoad'],'Trip below minimum load.')
    need(person['available'] and n<=available(s,person),'Select an available person with enough spare capacity.')
    need(r['quantity']-r['allocatedQuantity']-n == 0 or r['quantity']-r['allocatedQuantity']-n >= r['minimumLoad'],
         'This would leave less than the minimum. Change this load or confirm a smaller minimum.')
    p['inventory']-=n
    r['allocatedQuantity']+=n
    t=dict(id=uid(),collectionPointId=p['id'],shelterRequestId=r['id'],personId=person['id'],
           quantity=n,version=1,status='ASSIGNED',createdAt=now(),received=0,distributed=0,problem='',eta='')
    s['trips'].append(t)
    log(s,'Coordinator',f"#{t['id'][-6:]} · {person['name']} · {n} from {p['name']} to {r['name']}")


def context(s,t):
    return (find(s['points'],t['collectionPointId']),find(s['requests'],t['shelterRequestId']),
            find(s['people'],t['personId']))


def transition(s,t,b,role):
    action=b.get('action')
    p,r,person=context(s,t)
    status=t['status']
    n=t['quantity']
    actor={'driver':person['name'],'receiver':'Receiving link','owner':'Coordinator'}[role]
    message=action
    need(role=='owner' or (role=='driver' and action in ('accept','collect','deliver','decline','problem'))
         or (role=='receiver' and action in ('receive','handout')), 'Use the correct task link.')
    if action=='accept' and status=='ASSIGNED':
        eta=string(b,'eta',45)
        need(datetime.now(timezone.utc) < date(eta) <= date(r['receivingUntil']),'Arrival must be in the future before closing.')
        t.update(status='CLAIMED',eta=eta)
        message='Accepted · ETA '+eta
    elif action=='collect' and status=='CLAIMED':
        need(eligible(r),'Receiving hours have ended. Confirm new hours before collecting.')
        t.update(status='PICKED_UP',pickedUpAt=now())
        message='Collected'
    elif action=='deliver' and status=='PICKED_UP':
        t.update(status='DELIVERED',deliveredAt=now())
        message='Delivery reported'
    elif action=='decline' and status in ('ASSIGNED','CLAIMED'):
        p['inventory']+=n
        r['allocatedQuantity']-=n
        t.update(status='DECLINED',problem='')
        message='Released before collection'
    elif action=='problem' and status in ('ASSIGNED','CLAIMED','PICKED_UP'):
        t['problem']=string(b,'note',240)
        message='Help requested · '+t['problem']
    elif action=='resolve' and role=='owner' and t['problem']:
        message='Incident resolved · '+string(b,'note',240)
        t['problem']=''
    elif action=='transfer' and role=='owner' and status=='PICKED_UP':
        new=find(s['people'],b.get('personId'))
        need(new!=person and new['available'] and available(s,new)>=n,'Choose another available person with sufficient capacity.')
        message='Custody transferred to '+new['name']+' · '+string(b,'note',240)
        t.update(personId=new['id'],problem='')
        t.pop('driverKey',None)
    elif action=='receive' and status=='DELIVERED':
        got=count(b,'received',0,n)
        t.update(status='RECEIVED',received=got,receiptAt=now())
        message=f'{got} of {n} received'
    elif action=='handout' and status=='RECEIVED':
        amount=count(b,'count',1,t['received']-t['distributed']-t.get('heldReturn',0))
        t['distributed']+=amount
        message=f'{amount} handed out'
    elif action=='reconcile' and status=='RECEIVED' and role=='owner':
        gap=n-t['received']-t.get('resolved',0)
        need(gap>0,'There is no unresolved discrepancy.')
        how=b.get('how')
        need(how in ['returned','lost','damaged','found'],'Select a disposition.')
        amount=count(b,'count',1,gap)
        if how=='found':
            t['received']+=amount
        else:
            t['resolved']=t.get('resolved',0)+amount
            t[how]=t.get(how,0)+amount
            if how=='returned':
                p['inventory']+=amount
            r['allocatedQuantity']-=amount
        message=f'{amount} {how} · '+string(b,'note',240)
    elif action=='return' and role=='owner' and status in ('PICKED_UP','RECEIVED'):
        if status=='PICKED_UP':
            amount=n
            t.update(status='RETURNED',problem='')
        else:
            amount=t['received']-t['distributed']-t.get('heldReturn',0)
            need(amount>0,'Nothing held here.')
            t['heldReturn']=t.get('heldReturn',0)+amount
        p['inventory']+=amount
        r['allocatedQuantity']-=amount
        message=f'{amount} physically returned · '+string(b,'note',240)
    else:
        raise Conflict('Task changed or action unavailable. Refresh and check its status.')
    if t['status'] in ('DECLINED','RETURNED'):
        t.pop('driverKey',None)
        t.pop('receiverKey',None)
    t['version']+=1
    log(s,actor,f"#{t['id'][-6:]} · {message}")


def edit(s,b):
    action=b.get('action')
    if action in ('point','request'):
        place(s,b,action=='point')
    elif action=='person':
        name=string(b,'name',60)
        need(all(p['name'].casefold()!=name.casefold() for p in s['people']),'Use a distinct display name.')
        kind=b.get('kind')
        need(kind in ('Volunteer','Distributor'),'Choose a role.')
        s['people'].append(dict(id=uid(),name=name,kind=kind,contact=string(b,'contact',100),
                                capacity=count(b,'capacity'),available=True))
        log(s,'Coordinator',kind+' added · '+name)
    elif action=='availability':
        person=find(s['people'],b.get('personId'))
        need(not person.get('telegramStopped'),'Ask this volunteer to rejoin the bot first.')
        person['available']=not person['available']
        log(s,'Coordinator',person['name']+(' available' if person['available'] else ' unavailable'))
    elif action=='donate':
        p=find(s['points'],b.get('pointId'))
        n=count(b)
        p['inventory']+=n
        p['donated']+=n
        log(s,'Coordinator',f"{n} added at {p['name']} · "+string(b,'note',120))
    elif action=='restore':
        r=find(s['requests'],b.get('id'))
        need(r.get('archived'),'This shelter is already active.')
        check_unique(s['requests'],r)
        r.update(quantity=r.pop('previousQuantity'),cancelled=False,archived=False)
        log(s,'Coordinator',r['name']+' restored')
    elif action in ('update','archive'):
        r=find(s['requests'],b.get('id' if action=='archive' else 'requestId'))
        need(not r['cancelled'],'Request already retired.')
        n=0 if action=='archive' else count(b,'quantity',0)
        need(n>=r['allocatedQuantity'],'Release uncollected trips first. Protected stock exceeds this new total.')
        if n:
            r['minimumLoad']=count(b,'minimumLoad',1,n)
            confirm(r,b)
            r['quantity']=n
            log(s,'Coordinator',f"{r['name']} revised to {n}")
        else:
            r.update(previousQuantity=r['quantity'],quantity=0,cancelled=True,archived=True)
            log(s,'Coordinator',r['name']+' removed from drive')
    elif action=='assign':
        assign(s,b)
    elif action=='close':
        need(s['requests'] and any(t['distributed'] for t in s['trips']),'Record a handout before completing the drive.')
        for t in s['trips']:
            need(not t['problem'] and (t['status'] in ('DECLINED','RETURNED') or
                (t['status']=='RECEIVED' and t['quantity']==t['received']+t.get('resolved',0)
                 and t['received']==t['distributed']+t.get('heldReturn',0))), 'Resolve open trips, discrepancies and held stock first.')
        need(all(r['allocatedQuantity']==r['quantity'] for r in s['requests']),'Resolve remaining requests before closing.')
        s['closed']=True
        log(s,'Coordinator','Drive closed · '+string(b,'note',240))
    else:
        transition(s,find(s['trips'],b.get('tripId')),b,'owner')


def public_view(s,t,role):
    p,r,person=context(s,t)
    location=('name','location','contact','googleUrl','latitude','longitude','receivingUntil')
    def fields(row,keys):
        return {k:row[k] for k in keys if k in row}
    return dict(driveName=s['name'],coordinatorContact=s['coordinatorContact'],simulated=s['simulated'],
                trip=fields(t,['id','version','quantity','status','received','distributed','problem','eta','heldReturn','resolved']),
                request=fields(r,location),point=fields(p,location if role=='driver' else ['name']),
                person=fields(person,['name']))


def owner_view(s,base):
    return {**{k:v for k,v in s.items() if k not in ('ownerHash','trips','joinHash','people')},
            'people':[{k:v for k,v in p.items() if k!='telegramId'} for p in s['people']],
            'tripBase':base,'plan':[] if s['closed'] else plan(s),
            'trips':[{k:v for k,v in t.items() if not k.endswith('Key')} for t in s['trips']]}


def process(b,remote,load,save,base):
    need(type(b) is dict,'Invalid command.')
    action=string(b,'action',20)
    if action=='create' and not remote:
        s,owner=new_drive(b)
        save(s)
        return dict(state=owner_view(s,base),owner=owner)
    if action=='expand' and not remote:
        return dict(url=expand(string(b,'url',2048)))
    key=string(b,'driveId',16)
    need(re.fullmatch('[a-f0-9]{16}',key),'Invalid drive ID.')
    s=load(key)
    token=string(b,'token',64)
    need(s,'Drive unavailable. Check your access key.')
    if remote:
        need(not s['closed'],'Drive closed.')
        role=b.get('role')
        need(role in ('driver','receiver'),'Invalid role.')
        t=find(s['trips'],b.get('tripId'))
        access=t.get(role+'Key',{})
        need(access.get('until',0)>time.time() and hmac.compare_digest(access.get('hash',''),digest(token)),
             'Link expired or replaced. Ask the coordinator for a new link.')
        if action!='view':
            need(not s['closed'],'Drive closed.')
            if b.get('version')!=t['version']:
                raise Conflict('Trip changed. Refresh before continuing.')
            transition(s,t,b,role)
            save(s)
        return public_view(s,t,role)
    need(hmac.compare_digest(s['ownerHash'],digest(token)),'Incorrect coordinator key.')
    result={}
    if action!='view':
        need(not s['closed'],'Drive closed.')
        if b.get('version')!=s['version']:
            raise Conflict('Drive changed. Review the updated quantities and try again.')
        if action=='joinCode':
            code='BR'+''.join(secrets.choice('ABCDEFGHJKLMNPQRSTUVWXYZ23456789') for _ in range(12))
            s.update(joinHash=digest(code),joinUntil=int(time.time())+86400)
            result['code']=code
            log(s,'Coordinator','Telegram team code created for 24 hours')
        elif action=='disableCode':
            s.pop('joinHash',None)
            s['joinUntil']=0
            log(s,'Coordinator','Telegram team code disabled')
        elif action in ('publish','pauseOffers'):
            s['broadcast']=action=='publish'
            log(s,'Coordinator','Telegram offers enabled' if s['broadcast'] else 'Telegram offers paused')
        elif action=='link':
            t=find(s['trips'],b.get('tripId'))
            role=b.get('role')
            need(role in ('driver','receiver') and t['status'] not in ('RETURNED','DECLINED'),'Inactive trip.')
            token=secrets.token_urlsafe(32)
            t[role+'Key']=dict(hash=digest(token),until=int(time.time())+86400)
            result['link']=f"{base}#{key}/{t['id']}/{role}/{token}"
            log(s,'Coordinator',f"#{t['id'][-6:]} · New {role} link")
        else:
            edit(s,b)
        save(s)
    return dict(state=owner_view(s,base),**result)


def reply(status, data):
    return {'statusCode':status, 'headers':{'Content-Type':'application/json','Cache-Control':'no-store',
            'Access-Control-Allow-Origin':'*'},'body':json.dumps(data)}


def execute(body,remote,load,save,base):
    try:
        return reply(200,process(body,remote,load,save,base))
    except Conflict as error:
        return reply(409,{'error':str(error)})
    except ValueError as error:
        return reply(400,{'error':str(error)[:220]})


def handler(event,context_):
    http=event.get('requestContext',{}).get('http',{})
    remote=bool(http) or os.getenv('TRIP_ONLY')=='true'
    if remote and http.get('method')=='GET':
        return {'statusCode':200,'body':Path(__file__).with_name('trip.html').read_text(),
                'headers':{'Content-Type':'text/html; charset=utf-8','Cache-Control':'no-store','Referrer-Policy':'no-referrer',
                 'Content-Security-Policy':"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'"}}
    try:
        body=json.loads(event.get('body') or '{}')
    except ValueError:
        return reply(400,{'error':'Invalid JSON.'})
    import drive_store
    db=drive_store.table()
    def save(state):
        extra=[]
        if body.get('action')=='joinCode' and not remote:
            extra.append(dict(Item={'id':'join/'+state['joinHash'],'driveId':state['id'],
                                    'expiresAt':state['joinUntil']},ConditionExpression='attribute_not_exists(id)'))
        drive_store.save(db,state,extra)
    return execute(body,remote,lambda key:drive_store.load(db,key),save,os.getenv('TRIP_BASE',''))
