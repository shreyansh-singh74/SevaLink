"""Versioned drive storage shared by the web app and Telegram webhook."""
import json
import os
import boto3
from botocore.exceptions import ClientError
from drives import Conflict, need


def table():
    return boto3.resource('dynamodb').Table(os.environ['DRIVES_TABLE'])


def read(db, key):
    return db.get_item(Key={'id':key},ConsistentRead=True).get('Item')


def load(db, key):
    row=read(db,key)
    return json.loads(row['data']) if row else None


def save(db, state, extra=()):
    previous=state['version']
    state['version']+=1
    data=json.dumps(state,ensure_ascii=False,separators=(',',':'))
    need(len(data.encode())<390000,'This small drive has reached its storage limit. Export the report.')
    guard={'ConditionExpression':'attribute_not_exists(id)'} if previous==0 else {
        'ConditionExpression':'#v = :previous','ExpressionAttributeNames':{'#v':'version'},
        'ExpressionAttributeValues':{':previous':previous}}
    item={'id':state['id'],'version':state['version'],'data':data}
    try:
        if extra:
            puts=[dict(Item=item,**guard),*extra]
            db.meta.client.transact_write_items(TransactItems=[
                {'Put':dict(TableName=db.name,**put)} for put in puts])
        else:
            db.put_item(Item=item,**guard)
    except ClientError as exc:
        if exc.response['Error']['Code'] in ('ConditionalCheckFailedException','TransactionCanceledException'):
            raise Conflict('Another update just arrived. Refresh the drive.') from exc
        raise
