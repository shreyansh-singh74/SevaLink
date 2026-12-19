import json
import os
import uuid
import boto3
from decimal import Decimal

dynamodb = boto3.resource('dynamodb')
table_name = os.environ['COLLECTION_POINTS_TABLE']
table = dynamodb.Table(table_name)

def decimal_default(obj):
    """Helper to serialize Decimal types to JSON"""
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError

def handler(event, context):
    """Handle collection point CRUD operations"""
    
    http_method = event['httpMethod']
    path_params = event.get('pathParameters', {})
    
    try:
        if http_method == 'GET' and not path_params:
            # List all collection points
            response = table.scan()
            return {
                'statusCode': 200,
                'headers': {
                    'Content-Type': 'application/json',
                    'Access-Control-Allow-Origin': '*'
                },
                'body': json.dumps({
                    'collectionPoints': response.get('Items', [])
                }, default=decimal_default)
            }
        
        elif http_method == 'GET' and path_params:
            # Get specific collection point
            point_id = path_params['id']
            response = table.get_item(Key={'id': point_id})
            
            if 'Item' not in response:
                return {
                    'statusCode': 404,
                    'headers': {'Access-Control-Allow-Origin': '*'},
                    'body': json.dumps({'error': 'Collection point not found'})
                }
            
            return {
                'statusCode': 200,
                'headers': {
                    'Content-Type': 'application/json',
                    'Access-Control-Allow-Origin': '*'
                },
                'body': json.dumps(response['Item'], default=decimal_default)
            }
        
        elif http_method == 'POST':
            # Create new collection point
            body = json.loads(event['body'])
            
            point_id = str(uuid.uuid4())
            item = {
                'id': point_id,
                'name': body['name'],
                'location': body['location'],
                'inventory': body.get('inventory', 0),
                'latitude': Decimal(str(body.get('latitude', 0))),
                'longitude': Decimal(str(body.get('longitude', 0))),
                'version': 1
            }
            
            table.put_item(Item=item)
            
            return {
                'statusCode': 201,
                'headers': {
                    'Content-Type': 'application/json',
                    'Access-Control-Allow-Origin': '*'
                },
                'body': json.dumps(item, default=decimal_default)
            }
        
        elif http_method == 'PUT':
            # Update collection point
            point_id = path_params['id']
            body = json.loads(event['body'])
            
            # Get current item to increment version
            current = table.get_item(Key={'id': point_id})
            if 'Item' not in current:
                return {
                    'statusCode': 404,
                    'headers': {'Access-Control-Allow-Origin': '*'},
                    'body': json.dumps({'error': 'Collection point not found'})
                }
            
            current_version = current['Item'].get('version', 1)
            
            item = {
                'id': point_id,
                'name': body.get('name', current['Item']['name']),
                'location': body.get('location', current['Item']['location']),
                'inventory': body.get('inventory', current['Item']['inventory']),
                'latitude': Decimal(str(body.get('latitude', float(current['Item']['latitude'])))),
                'longitude': Decimal(str(body.get('longitude', float(current['Item']['longitude'])))),
                'version': current_version + 1
            }
            
            table.put_item(Item=item)
            
            return {
                'statusCode': 200,
                'headers': {
                    'Content-Type': 'application/json',
                    'Access-Control-Allow-Origin': '*'
                },
                'body': json.dumps(item, default=decimal_default)
            }
        
        else:
            return {
                'statusCode': 405,
                'headers': {'Access-Control-Allow-Origin': '*'},
                'body': json.dumps({'error': 'Method not allowed'})
            }
    
    except Exception as e:
        print(f"Error: {str(e)}")
        return {
            'statusCode': 500,
            'headers': {'Access-Control-Allow-Origin': '*'},
            'body': json.dumps({'error': str(e)})
        }
