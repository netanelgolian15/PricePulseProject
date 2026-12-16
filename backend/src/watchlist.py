import json
import os
import boto3
from decimal import Decimal
from datetime import datetime, timezone

dynamodb = boto3.resource('dynamodb')
sns = boto3.client('sns')

products_table = dynamodb.Table(os.environ['PRODUCTS_TABLE'])
watchlist_table = dynamodb.Table(os.environ['WATCHLIST_TABLE'])
ALERTS_TOPIC_ARN = os.environ.get('ALERTS_TOPIC_ARN', '')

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


def ensure_sns_email_subscription(email):
    """Subscribe user email to SNS Topic with a user-specific FilterPolicy if not yet subscribed."""
    if not ALERTS_TOPIC_ARN or not email:
        return
    try:
        paginator = sns.get_paginator('list_subscriptions_by_topic')
        for page in paginator.paginate(TopicArn=ALERTS_TOPIC_ARN):
            for sub in page.get('Subscriptions', []):
                if sub.get('Protocol') == 'email' and sub.get('Endpoint', '').lower() == email.lower():
                    return

        sns.subscribe(
            TopicArn=ALERTS_TOPIC_ARN,
            Protocol='email',
            Endpoint=email,
            Attributes={
                'FilterPolicy': json.dumps({'userEmail': [email]})
            }
        )
    except Exception as e:
        print(f"SNS subscribe warning for {email}: {str(e)}")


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

                all_store_urls = prod.get('storeUrls', {})
                all_stores = list(all_store_urls.keys())
                # If user hasn't customized trackedStores yet, default to all available stores
                tracked_stores = w_item.get('trackedStores')
                if tracked_stores is None:
                    tracked_stores = all_stores
                else:
                    tracked_stores = [s for s in tracked_stores if s in all_store_urls]

                filtered_prices = {
                    s: p for s, p in prod.get('currentPrices', {}).items() if s in tracked_stores
                }

                enriched.append({
                    'productId': pid,
                    'name': prod.get('name', ''),
                    'category': prod.get('category', ''),
                    'imageUrl': prod.get('imageUrl', ''),
                    'allStoreUrls': all_store_urls,
                    'trackedStores': tracked_stores,
                    'storeUrls': {s: u for s, u in all_store_urls.items() if s in tracked_stores},
                    'currentPrices': filtered_prices,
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

            prod = products_table.get_item(Key={'productId': pid}).get('Item') or {}
            default_stores = list(prod.get('storeUrls', {}).keys())
            tracked_stores = body.get('trackedStores') if isinstance(body.get('trackedStores'), list) else default_stores

            ensure_sns_email_subscription(email)

            watchlist_table.put_item(Item={
                'userId': user_id,
                'userEmail': email,
                'productId': pid,
                'targetPrice': Decimal(str(target_price)),
                'trackedStores': tracked_stores,
                'alertSent': False,
                'createdAt': datetime.now(timezone.utc).isoformat()
            })
            return response(201, {'message': 'Added to watchlist'})

        # PUT /watchlist/{productId} - Update target price and/or trackedStores (UC-05)
        if method == 'PUT' and product_id:
            body = json.loads(event.get('body') or '{}')
            target_price = body.get('targetPrice')
            tracked_stores = body.get('trackedStores')

            if target_price is None and tracked_stores is None:
                return response(400, {'error': 'targetPrice or trackedStores is required'})

            ensure_sns_email_subscription(email)

            update_parts = ['alertSent = :as']
            expr_values = {':as': False}

            if target_price is not None:
                update_parts.append('targetPrice = :tp')
                expr_values[':tp'] = Decimal(str(target_price))

            if isinstance(tracked_stores, list):
                if len(tracked_stores) == 0:
                    return response(400, {'error': 'חובה להשאיר לפחות חנות אחת במעקב'})
                update_parts.append('trackedStores = :ts')
                expr_values[':ts'] = tracked_stores

            watchlist_table.update_item(
                Key={'userId': user_id, 'productId': product_id},
                UpdateExpression='SET ' + ', '.join(update_parts),
                ExpressionAttributeValues=expr_values
            )
            return response(200, {'message': 'Watchlist item updated'})

        # DELETE /watchlist/{productId} - Remove product from watchlist (UC-05)
        if method == 'DELETE' and product_id:
            watchlist_table.delete_item(Key={'userId': user_id, 'productId': product_id})
            return response(200, {'message': 'Removed from watchlist'})

        return response(400, {'error': 'Unsupported route'})

    except Exception as e:
        print(f"Error in watchlist handler: {str(e)}")
        return response(500, {'error': str(e)})