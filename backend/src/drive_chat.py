"""Telegram controls for one verified member of an independent drive.

The caller persists the entire updated drive with its normal version guard.
No network calls or Telegram identifiers in replies.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import re

import drives
from drive_plan import plan

IST = timezone(timedelta(hours=5, minutes=30))
MENU = [('My trips', 'br:mine'), ('Open pickups', 'br:offers')]
ETA = (5, 15, 30, 45, 60, 90, 120)
ACTIVE = ('ASSIGNED', 'CLAIMED', 'PICKED_UP')
LABEL = dict(ASSIGNED='Awaiting acceptance', CLAIMED='Claimed', PICKED_UP='In transit',
             DELIVERED='Delivery reported', RECEIVED='Received')
STALE = 'This pickup has changed. Check My trips or choose a new offer.'


def offers(s, person):
    """Only show loads a volunteer can take without stranding a small remainder."""
    if s['closed'] or not s.get('broadcast') or not person['available']:
        return []
    room = drives.available(s, person)
    if person.get('wholeLoad') and room < person['capacity']:
        return []
    if room <= 0:
        return []
    jobs = []
    soonest = datetime.now(timezone.utc) + timedelta(minutes=min(ETA))
    for job in plan(s):
        r = drives.find(s['requests'], job['shelterRequestId'])
        if drives.date(r['receivingUntil']) <= soonest:
            continue
        minimum = r['minimumLoad']
        remaining = r['quantity'] - r['allocatedQuantity']
        amount = min(job['quantity'], room)
        if 0 < remaining - amount < minimum:
            amount = remaining - minimum
        if amount >= minimum:
            jobs.append(dict(job, quantity=amount))
    return jobs


def endpoints(s, job):
    return (drives.find(s['points'], job['collectionPointId']),
            drives.find(s['requests'], job['shelterRequestId']))


def ticket(s, person, job):
    # A list position can refer to a different offer after another claim. Bind
    # actions to the exact load. Include prior trips so releasing a load cannot
    # reactivate an old claim button, even if the inventory is identical.
    p, r = endpoints(s, job)
    history = sum(t['shelterRequestId'] == r['id'] for t in s['trips'])
    fields = (s['id'], person['id'], p['id'], r['id'], job['quantity'], p['inventory'],
              r['quantity'], r['allocatedQuantity'], r['receivingUntil'], history)
    return drives.digest(repr(fields))[:24]


def local_time(value):
    return drives.date(value).astimezone(IST).strftime('%d %b, %H:%M IST')


def pin(place):
    url = place.get('googleUrl')
    if url and len(url) <= 600:
        return url
    return f"https://www.google.com/maps/search/?api=1&query={place['latitude']}%2C{place['longitude']}"


def route(s, job, private=False):
    p, r = endpoints(s, job)
    lines = [f"{job['quantity']} blankets · {r['priority'].lower()} priority",
             'Receive by ' + local_time(r['receivingUntil'])]
    if 'id' not in job and job['quantity'] < r['quantity'] - r['allocatedQuantity']:
        left = r['quantity'] - r['allocatedQuantity'] - job['quantity']
        lines.append(f"Partial delivery · {left} blankets will still need a volunteer.")
    for label, place in [('Pickup', p), ('Delivery', r)]:
        lines.append(f"\n{label} · {place['name']}")
        if private:
            lines.extend([place['location'], place['contact'], pin(place)])
    return '\n'.join(lines)


def eta_buttons(s, job, callback):
    r = drives.find(s['requests'], job['shelterRequestId'])
    left = drives.date(r['receivingUntil']) - datetime.now(timezone.utc)
    return [(f"Claim · arrive in {m} min", f"{callback}:{m}")
            for m in ETA if timedelta(minutes=m) < left]


def trip_card(s, trip):
    status = trip['status']
    text = f"#{trip['id'][-6:]} · {LABEL[status]}\n" + route(s, trip, status in ('CLAIMED', 'PICKED_UP'))
    actions = []
    suffix = f":{trip['id']}:{trip['version']}"
    if status == 'ASSIGNED':
        actions = eta_buttons(s, trip, 'br:accept' + suffix)
        text += '\n\nChoose your arrival time at the shelter.' if actions else '\nAsk the coordinator to check closing time.'
    elif status == 'CLAIMED':
        text += '\n\nArrival · ' + local_time(trip['eta'])
        actions.append(('Picked up', 'br:collect' + suffix))
    elif status == 'PICKED_UP':
        text += '\n\nTap Delivered after handing the blankets to the receiving team.'
        actions.append(('Delivered', 'br:deliver' + suffix))
    elif status == 'DELIVERED':
        text += '\nDelivery complete. The coordinator has your update.'
        _, shelter = endpoints(s, trip)
        remaining = shelter['quantity'] - shelter['allocatedQuantity']
        if remaining > 0:
            text += f"\n{remaining} more blankets are still needed here. Any new pickup is a separate trip."
    elif status == 'RECEIVED':
        text += f"\n{trip['received']} received · {trip['distributed']} handed out."
    if status in ('ASSIGNED', 'CLAIMED'):
        actions.append(('Release pickup', 'br:decline' + suffix))
    if status in ACTIVE:
        if trip['problem']:
            text += '\nHelp requested. Contact the coordinator directly if urgent.'
        else:
            actions.append(('Request help', 'br:problem' + suffix))
        text += '\nCoordinator · ' + s['coordinatorContact']
    return text, actions + MENU


def listing(s, person, mine, page):
    if mine:
        rows = [t for t in reversed(s['trips']) if t['personId'] == person['id'] and t['status'] in ACTIVE]
        text = 'My trips' if rows else 'No active trips.'
        key = 'mine'
    else:
        rows = offers(s, person)
        text = 'Choose a pickup to see the route and claim it.'
        if not s.get('broadcast'):
            text = 'Pickups have not been published. Check My trips for direct assignments.'
        elif not person['available']:
            text = 'The coordinator has marked you unavailable.'
        elif person.get('wholeLoad') and drives.available(s, person) < person['capacity']:
            text = 'Finish your current delivery first. Tap My trips for directions.'
        elif not rows:
            text = 'No open pickups fit your remaining capacity and the shelter hours.'
        key = 'offers'
    page = min(page, max(0, (len(rows)-1)//6))
    buttons = []
    for job in rows[page*6:page*6+6]:
        p, r = endpoints(s, job)
        if mine:
            label = f"{LABEL[job['status']]} · {job['quantity']} → {r['name'][:24]}"
            data = f"br:trip:{job['id']}:{job['version']}"
        else:
            amount = str(job['quantity'])
            if job['quantity'] < r['quantity'] - r['allocatedQuantity']:
                amount += ' of ' + str(r['quantity'] - r['allocatedQuantity'])
            label = f"{amount} · {p['name'][:20]} → {r['name'][:20]}"
            data = 'br:offer:' + ticket(s, person, job)
        buttons.append((label, data))
    if page:
        buttons.append(('Previous', f'br:{key}:{page-1}'))
    if len(rows) > (page+1)*6:
        buttons.append(('Next', f'br:{key}:{page+1}'))
    return text, buttons + MENU, False


def handle(s, person, action):
    if action == '/start':
        return f"Welcome, {person['name']}. Choose a pickup you can deliver.", MENU, False
    match = re.fullmatch(r'(?:/|br:)(mine|offers)(?::(\d{1,5}))?', action)
    if match:
        return listing(s, person, match[1]=='mine', int(match[2] or 0))
    match = re.fullmatch(r'br:(offer|claim):([0-9a-f]{24})(?::(\d{1,3}))?', action)
    if match:
        job = next((j for j in offers(s, person) if ticket(s, person, j) == match[2]), None)
        drives.need(job, 'This pickup changed or was claimed. Check My trips or refresh Open pickups.')
        if match[1] == 'offer':
            text = route(s, job) + '\n\nChoose your arrival time at the shelter to claim. Directions follow.'
            return text, eta_buttons(s, job, 'br:claim:' + match[2]) + MENU, False
        minutes = int(match[3] or 0)
        drives.need(minutes in ETA, STALE)
        # Validate both operations on staged state before committing either.
        staged = deepcopy(s)
        drives.assign(staged, dict(job, personId=person['id']))
        trip = staged['trips'][-1]
        staged['events'][0]['actor'] = person['name']
        accept(staged, trip, minutes)
        s.update(staged)
        return *trip_card(s, trip), True

    match = re.fullmatch(r'br:(trip|accept|decline|collect|deliver|problem):([0-9a-f]{16}):(\d{1,10})(?::(\d{1,3}))?', action)
    drives.need(match, STALE)
    op, key, version, minutes = match.groups()
    trip = next((t for t in s['trips'] if t['id']==key and t['personId']==person['id']), None)
    drives.need(trip and trip['status'] in LABEL, STALE)
    if op == 'trip':
        return *trip_card(s, trip), False
    if trip['version'] != int(version):
        text, buttons = trip_card(s, trip)
        return 'Already updated.\n' + text, buttons, False
    if op == 'accept':
        accept(s, trip, int(minutes or 0))
    else:
        drives.transition(s, trip, dict(action=op, note='Volunteer requested a call through Telegram.'), 'driver')
    if op == 'decline':
        return 'Pickup released. The blankets are back in stock.', MENU, True
    return *trip_card(s, trip), True


def accept(s, trip, minutes):
    drives.need(minutes in ETA, STALE)
    eta = datetime.now(timezone.utc) + timedelta(minutes=minutes)
    drives.transition(s, trip, dict(action='accept', eta=eta.isoformat()), 'driver')


def respond(s, user, action, name):
    person = next((p for p in s['people'] if p.get('telegramId') == user and p.get('telegram')), None)
    if not person or person.get('telegramStopped') or s['closed']:
        return 'Drive unavailable. Ask your coordinator for a current invitation.', [], False
    try:
        text, buttons, changed = handle(s, person, action)
    except ValueError as error:
        text, buttons, changed = str(error), MENU, False
    prefix = 'Practice only · ' if s['simulated'] else ''
    return prefix + s['name'] + '\n' + text, buttons, changed
