import json
import os
import boto3
from decimal import Decimal
from datetime import datetime, timezone

dynamodb = boto3.resource('dynamodb')
products_table = dynamodb.Table(os.environ['PRODUCTS_TABLE'])
watchlist_table = dynamodb.Table(os.environ['WATCHLIST_TABLE'])

CORS_HEADERS = {
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Headers': 'Content-Type,Authorization',
    'Access-Control-Allow-Methods': 'GET,POST,PUT,DELETE,OPTIONS'
}


class DecimalEncoder(json.JSONEncoder):
    def default(self, obj):
        if isinstance(obj, Decimal):
            return float(obj)
        return super().default(obj)


def response(status_code, body):
    return {
        'statusCode': status_code,
        'headers': CORS_HEADERS,
        'body': json.dumps(body, cls=DecimalEncoder, ensure_ascii=False)
    }


def get_user_info(event):
    claims = event.get('requestContext', {}).get('authorizer', {}).get('claims', {})
    user_id = claims.get('sub')
    email = claims.get('email', '')
    return user_id, email


def lambda_handler(event, context):
    method = event.get('httpMethod', '')
    if method == 'OPTIONS':
        return response(200, {'message': 'OK'})

    user_id, email = get_user_info(event)
    if not user_id:
        return response(401, {'error': 'Unauthorized'})

    path_params = event.get('pathParameters') or {}
    product_id = path_params.get('productId')

    try:
        # GET /watchlist - Fetch user's watchlist joined with product prices & history
        if method == 'GET':
            res = watchlist_table.query(
                KeyConditionExpression=boto3.dynamodb.conditions.Key('userId').eq(user_id)
            )
            items = res.get('Items', [])
            enriched = []

            for w_item in items:
                pid = w_item['productId']
                prod_res = products_table.get_item(Key={'productId': pid})
                prod = prod_res.get('Item')
                if not prod:
                    continue
                enriched.append({
                    'productId': pid,
                    'name': prod.get('name', ''),
                    'category': prod.get('category', ''),
                    'imageUrl': prod.get('imageUrl', ''),
                    'storeUrls': prod.get('storeUrls', {}),
                    'currentPrices': prod.get('currentPrices', {}),
                    'priceHistory': prod.get('priceHistory', []),
                    'targetPrice': w_item.get('targetPrice', 0),
                    'alertSent': w_item.get('alertSent', False)
                })

            return response(200, {'watchlist': enriched})

        # POST /watchlist - Add product to user's watchlist (UC-04)
        if method == 'POST':
            body = json.loads(event.get('body') or '{}')
            pid = body.get('productId')
            target_price = body.get('targetPrice')

            if not pid or target_price is None:
                return response(400, {'error': 'productId and targetPrice are required'})

            watchlist_table.put_item(Item={
                'userId': user_id,
                'userEmail': email,
                'productId': pid,
                'targetPrice': Decimal(str(target_price)),
                'alertSent': False,
                'createdAt': datetime.now(timezone.utc).isoformat()
            })
            return response(201, {'message': 'Added to watchlist'})

        # PUT /watchlist/{productId} - Update target price (UC-05)
        if method == 'PUT' and product_id:
            body = json.loads(event.get('body') or '{}')
            target_price = body.get('targetPrice')
            if target_price is None:
                return response(400, {'error': 'targetPrice is required'})

            watchlist_table.update_item(
                Key={'userId': user_id, 'productId': product_id},
                UpdateExpression='SET targetPrice = :tp, alertSent = :as',
                ExpressionAttributeValues={
                    ':tp': Decimal(str(target_price)),
                    ':as': False
                }
            )
            return response(200, {'message': 'Target price updated'})

        # DELETE /watchlist/{productId} - Remove product from watchlist (UC-05)
        if method == 'DELETE' and product_id:
            watchlist_table.delete_item(Key={'userId': user_id, 'productId': product_id})
            return response(200, {'message': 'Removed from watchlist'})

        return response(400, {'error': 'Unsupported route'})

    except Exception as e:
        print(f"Error in watchlist handler: {str(e)}")
        return response(500, {'error': str(e)})