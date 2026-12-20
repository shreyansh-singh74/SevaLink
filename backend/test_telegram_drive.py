"""Exercise coordinator and authenticated bot handlers with isolated DynamoDB."""
import json
import os
from pathlib import Path
import sys
from unittest.mock import patch
from datetime import datetime, timedelta, timezone

import boto3
from moto import mock_aws

sys.path.insert(0,str(Path(__file__).parent/'src'))


@mock_aws
def run():
    os.environ.update(AWS_DEFAULT_REGION='ap-south-1',VOLUNTEERS_TABLE='people',
                      ASSIGNMENTS_TABLE='tasks',DRIVES_TABLE='drives')
    import drives
    import telegram_bot as bot
    import drive_alerts
    import drive_store
    db=boto3.resource('dynamodb')
    table=db.create_table(TableName='drives',BillingMode='PAY_PER_REQUEST',
        KeySchema=[dict(AttributeName='id',KeyType='HASH')],
        AttributeDefinitions=[dict(AttributeName='id',AttributeType='S')])
    bot.ssm.put_parameter(Name=bot.PARAMETER,Type='SecureString',
                          Value=json.dumps(dict(token='mock',secret='local')))
    auth={}
    def owner(action,**values):
        if auth:
            auth['version']=drive_store.load(table,auth['driveId'])['version']
        reply=drives.handler({'body':json.dumps(dict(action=action,**values,**auth))},None)
        assert reply['statusCode']==200, reply['body']
        data=json.loads(reply['body'])
        assert 'telegramId' not in reply['body'] and 'joinHash' not in reply['body']
        return data
    data=owner('create',name='Winter',coordinator='Desk',coordinatorContact='Practice',simulated=True)
    auth.update(driveId=data['state']['id'],token=data['owner'])
    owner('point',name='Pickup',location='Gate 1',quantity=20,latitude=28.6,longitude=77.2,contact='Desk')
    owner('request',name='Shelter',location='Gate 2',quantity=20,latitude=28.7,longitude=77.3,
          contact='Receiver',priority='HIGH',minimumLoad=1,confirmed=True,confirmedBy='Lead',
          receivingUntil=(datetime.now(timezone.utc)+timedelta(hours=2)).isoformat())
    sent=[]
    def outgoing(token,method,payload):
        if method=='sendMessage':
            sent.append(payload)
    def dm(user,action):
        msg={'chat':{'id':user,'type':'private'},'from':{'id':user,'first_name':'Test'}}
        event={'update_id':len(sent)+1}
        if action.startswith('br:'):
            event['callback_query']={'id':'cb','from':msg['from'],'message':msg,'data':action}
        else:
            event['message']=dict(msg,text=action)
        result=bot.handler({'headers':{'x-telegram-bot-api-secret-token':'local'},
            'requestContext':{'http':{'method':'POST'}},'body':json.dumps(event)},None)
        assert result['statusCode']==200
        return sent[-1]['text']
    def button(prefix):
        return next(row[0]['callback_data'] for row in sent[-1]['reply_markup']['inline_keyboard']
                    if row[0]['callback_data'].startswith('br:'+prefix))
    def raw():
        return table.get_item(Key={'id':auth['driveId']})['Item']['data']
    with patch.object(bot,'_telegram',outgoing):
        old=owner('joinCode')['code']
        code=owner('joinCode')['code']
        assert 'invalid' in dm(1,old)
        for user in (1,2):
            dm(user,code if user==1 else '/start '+code)
            join=button('join').rsplit(':',1)[0]+':20'
            assert 'Joined' in dm(user,join)
            assert 'Already' in dm(user,join)
        owner('disableCode')
        assert 'invalid' in dm(3,join)
        before=raw()
        owner('publish')
        event={'Records':[{'eventName':'MODIFY','dynamodb':dict(SequenceNumber='1',
               OldImage={'data':{'S':before}},NewImage={'data':{'S':raw()}})}]}
        sent.clear()
        for _ in range(2):
            assert not drive_alerts.handler(event,None)['batchItemFailures']
        assert {x['chat_id'] for x in sent}=={1,2} and len(sent)==2
        claims=[]
        for user in (1,2):
            dm(user,'br:offers')
            dm(user,button('offer:'))
            claims.append(button('claim:'))
        assert 'google.com/maps' in dm(1,claims[0])
        collect=button('collect:')
        assert 'changed' in dm(2,claims[1])
        dm(2,collect)
        assert owner('view')['state']['trips'][0]['status']=='CLAIMED'
        dm(1,collect)
        deliver=button('deliver:')
        assert owner('view')['state']['trips'][0]['status']=='PICKED_UP'
        assert 'before leaving' in dm(1,'/stop')
        dm(1,deliver)
        dm(1,deliver)
        view=owner('view')['state']
        assert len(view['trips'])==1 and view['trips'][0]['status']=='DELIVERED'
        assert view['points'][0]['inventory']==0
        assert 'left' in dm(1,'/stop')
        print('PASS code rotation, private join, publish, two alerts, competing claims, pickup, delivery, replay, leave')


if __name__=='__main__':
    run()
