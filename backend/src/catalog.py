import json
import os
import uuid
from decimal import Decimal
import boto3

dynamodb = boto3.resource('dynamodb')
products_table = dynamodb.Table(os.environ['PRODUCTS_TABLE'])

CORS_HEADERS = {
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Headers': 'Content-Type,Authorization',
    'Content-Type': 'application/json'
}

def response(status, body):
    return {'statusCode': status, 'headers': CORS_HEADERS, 'body': json.dumps(body, default=str)}

def is_admin(event):
    claims = event.get('requestContext', {}).get('authorizer', {}).get('claims', {})
    groups = claims.get('cognito:groups', '')
    return 'Admins' in groups if isinstance(groups, str) else 'Admins' in list(groups)

def lambda_handler(event, context):
    method = event['httpMethod']
    path_params = event.get('pathParameters') or {}

    try:
        # Implements UC-03: View Product Catalog
        if method == 'GET':
            items = products_table.scan().get('Items', [])
            # Return basic catalog info (prices & history are unlocked in Watchlist)
            catalog = [
                {
                    'productId': item['productId'],
                    'name': item['name'],
                    'category': item['category'],
                    'imageUrl': item.get('imageUrl', ''),
                    'stores': list(item.get('storeUrls', {}).keys())
                }
                for item in items
            ]
            return response(200, {'products': catalog})

        # Admin-only endpoints check
        if not is_admin(event):
            return response(403, {'error': 'Forbidden: Admin privileges required'})

        body = json.loads(event.get('body') or '{}')

        # Implements UC-10: Admin Add Product to Catalog
        if method == 'POST':
            name = (body.get('name') or '').strip()
            category = (body.get('category') or '').strip()
            store_urls = body.get('storeUrls') or {}

            if not name or not category or not isinstance(store_urls, dict) or len(store_urls) == 0:
                return response(400, {'error': 'Invalid input: name, category, and at least one store URL are required'})

            product_id = str(uuid.uuid4())[:8]
            item = {
                'productId': product_id,
                'name': name,
                'category': category,
                'imageUrl': (body.get('imageUrl') or '').strip(),
                'storeUrls': store_urls,
                'currentPrices': {},
                'priceHistory': []
            }
            products_table.put_item(Item=item)
            return response(201, {'message': 'Product created', 'product': item})

        # Implements UC-11: Admin Edit Product
        if method == 'PUT':
            product_id = path_params.get('productId')
            if not product_id:
                return response(400, {'error': 'Missing productId'})

            name = (body.get('name') or '').strip()
            category = (body.get('category') or '').strip()
            store_urls = body.get('storeUrls') or {}
            if not name or not category or not store_urls:
                return response(400, {'error': 'Invalid input: name, category, and storeUrls are required'})

            products_table.update_item(
                Key={'productId': product_id},
                UpdateExpression='SET #n = :n, category = :c, imageUrl = :img, storeUrls = :urls',
                ExpressionAttributeNames={'#n': 'name'},
                ExpressionAttributeValues={
                    ':n': name,
                    ':c': category,
                    ':img': (body.get('imageUrl') or '').strip(),
                    ':urls': store_urls
                }
            )
            return response(200, {'message': 'Product updated'})

        # Implements UC-11: Admin Delete Product
        if method == 'DELETE':
            product_id = path_params.get('productId')
            if not product_id:
                return response(400, {'error': 'Missing productId'})

            products_table.delete_item(Key={'productId': product_id})
            return response(200, {'message': 'Product deleted'})

        return response(405, {'error': 'Method not allowed'})

    except Exception as e:
        return response(500, {'error': str(e)})