"""Verify team invitations in Telegram DMs, then route to the linked drive."""
import re
import time
import unicodedata

import drives
import drive_store as store
import drive_chat

CODE = r'BR[A-Z2-9]{12}'
JOIN = re.compile(rf'br:join:({CODE}):(all|5|10|20|30|50|100)')
HELP = 'Open the team invitation or paste the BR code from your coordinator here.'
INVALID = 'That team code is invalid, expired or disabled. Ask for a new one.'
MENU = [('Available pickups','br:offers'),('My trips','br:mine')]


def member(s,user):
    return next((p for p in s['people'] if p.get('telegramId')==user),None)


def join(db,s,user,name,capacity,previous):
    person=member(s,user)
    if person and not person.get('telegramStopped'):
        return 'Already joined '+s['name']+'.', MENU
    if not person:
        clean=''.join(c for c in name if unicodedata.category(c)[0]!='C').strip()[:36]
        key=drives.uid()
        person=dict(id=key,name=(clean or 'Volunteer')+' · '+key[-6:].upper(),
                    kind='Volunteer',contact='Telegram bot',telegramId=user,telegram=True)
        s['people'].append(person)
    # Older invitation messages offered a numeric carrying limit.
    whole_load = capacity == 'all'
    person.update(capacity=100000 if whole_load else int(capacity),
                  wholeLoad=whole_load, available=True, telegramStopped=False)
    drives.log(s,person['name'],'Joined via Telegram')
    binding=dict(Item={'id':'chat/'+user,'driveId':s['id']})
    if previous:
        binding.update(ConditionExpression='driveId = :old',ExpressionAttributeValues={':old':previous})
    else:
        binding.update(ConditionExpression='attribute_not_exists(id)')
    store.save(db,s,[binding])
    text,buttons,_=drive_chat.respond(s,user,'/offers',name)
    return f"Joined as {person['name']}. Send /stop to leave.\n"+text,buttons


def route(user,action,name):
    db=store.table()
    match=JOIN.fullmatch(action)
    code=match[1] if match else action.removeprefix('/start ').upper()
    binding=store.read(db,'chat/'+user)
    previous=binding and binding['driveId']
    if re.fullmatch(CODE,code):
        signature=drives.digest(code)
        invite=store.read(db,'join/'+signature)
        s=invite and store.load(db,invite['driveId'])
        if not s or s['closed'] or s.get('joinHash')!=signature or s.get('joinUntil',0)<=time.time():
            return INVALID,[]
        if previous and previous!=s['id']:
            old=store.load(db,previous)
            person=old and member(old,user)
            if person and not old['closed'] and not person.get('telegramStopped'):
                return 'You are in another drive. Send /stop there first, then reopen this invite.',MENU
        if not match:
            prefix='Practice only. Do not travel.\n' if s['simulated'] else ''
            return (prefix+s['name']+'\nJoin to deliver blankets from the pickup point to the shelter. Your first name will appear on the team. Choose a trip you can carry. Send /stop to leave.',
                    [('Join delivery team',f'br:join:{code}:all')])
        return join(db,s,user,name,match[2],previous)
    if not previous:
        return (HELP,[]) if action.startswith('br:') or action=='/stop' else None
    s=store.load(db,previous)
    person=s and member(s,user)
    if not person or person.get('telegramStopped') or s['closed']:
        return ('Drive closed or membership ended. '+HELP,[]) if action.startswith('br:') else None
    if action=='/stop':
        if drives.available(s,person)<person['capacity']:
            return 'Release uncollected trips or finish delivery before leaving.', MENU
        person.update(available=False,telegramStopped=True)
        drives.log(s,person['name'],'Left Telegram team')
        store.save(db,s)
        return 'You left the drive. Telegram pickup alerts are off.',[]
    if action.startswith('/start '):
        return 'Already linked to '+s['name']+'. Send /stop to change drives.',MENU
    text,buttons,changed=drive_chat.respond(s,user,action,name)
    if changed:
        store.save(db,s)
    return text,buttons


def process(user,action,name):
    try:
        return route(user,action,name)
    except drives.Conflict:
        if action.startswith('br:join:'):
            return 'The team changed while you joined. Open the invitation again.', []
        if action.startswith('br:claim:'):
            return 'This pickup changed or another volunteer claimed it. Check My trips or refresh Open pickups.', MENU
        return 'Someone updated the drive. Check available pickups or your trips again.',MENU
    except ValueError as error:
        return str(error)[:180],MENU
