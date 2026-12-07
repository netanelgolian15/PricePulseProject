import json
import os
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal
import boto3

dynamodb = boto3.resource('dynamodb')
ses = boto3.client('ses', region_name='us-east-1')

products_table = dynamodb.Table(os.environ['PRODUCTS_TABLE'])
watchlist_table = dynamodb.Table(os.environ['WATCHLIST_TABLE'])
SENDER_EMAIL = os.environ.get('SENDER_EMAIL', 'netanelgolian@gmail.com')

CORS_HEADERS = {
    'Access-Control-Allow-Origin': '*',
    'Access-Control-Allow-Headers': 'Content-Type,Authorization',
    'Content-Type': 'application/json'
}

STORE_API_SOURCES = {
    'KSP': 'https://dummyjson.com/products/{idx}',
    'Ivory': 'https://fakestoreapi.com/products/{idx}',
    'Bug': 'https://api.escuelajs.co/api/v1/products/{idx}',
    'Amazon': 'https://dummyjson.com/products/{alt_idx}'
}

def fetch_real_api_price(store_name, product_seed):
    idx = (abs(hash(product_seed)) % 18) + 1
    alt_idx = ((idx + 5) % 25) + 1

    url_template = STORE_API_SOURCES.get(store_name, STORE_API_SOURCES['KSP'])
    api_url = url_template.format(idx=idx, alt_idx=alt_idx)

    req = urllib.request.Request(api_url, headers={'User-Agent': 'PricePulse-Scraper/1.0'})
    with urllib.request.urlopen(req, timeout=6) as resp:
        data = json.loads(resp.read().decode('utf-8'))
        raw_price = float(data.get('price', 100.0))

        store_factor = {'KSP': 3.7, 'Ivory': 3.85, 'Bug': 3.95, 'Amazon': 3.65}.get(store_name, 3.8)
        ils_price = round(raw_price * store_factor, 2)
        return max(ils_price, 49.0)

def is_admin(event):
    claims = event.get('requestContext', {}).get('authorizer', {}).get('claims', {})
    groups = claims.get('cognito:groups', '')
    return 'Admins' in groups if isinstance(groups, str) else 'Admins' in list(groups)

# Implements UC-09: Send Email Alert via Amazon SES when price drops below target
def send_price_drop_email(recipient_email, product_name, best_store, best_price, target_price, store_url):
    subject = f"PricePulse Alert: ירידת מחיר עבור {product_name}!"
    body_text = (
        f"שלום,\n\n"
        f"המוצר '{product_name}' שבמעקב שלך ירד מתחת למחיר היעד שהגדרת!\n\n"
        f"• המחיר הנמוך ביותר כעת: ₪{best_price} (ברשת {best_store})\n"
        f"• מחיר היעד שלך: ₪{target_price}\n"
        f"• קישור לרכישה: {store_url}\n\n"
        f"צוות PricePulse"
    )
    ses.send_email(
        Source=SENDER_EMAIL,
        Destination={'ToAddresses': [recipient_email]},
        Message={
            'Subject': {'Data': subject, 'Charset': 'UTF-8'},
            'Body': {'Text': {'Data': body_text, 'Charset': 'UTF-8'}}
        }
    )

# Implements UC-08 (Scheduled Scraper) & UC-12 (Admin Manual Force Scrape)
def lambda_handler(event, context):
    is_http_call = 'httpMethod' in event

    if is_http_call and not is_admin(event):
        return {
            'statusCode': 403,
            'headers': CORS_HEADERS,
            'body': json.dumps({'error': 'Forbidden: Admin privileges required to trigger manual scrape'})
        }

    try:
        try:
            ses.verify_email_identity(EmailAddress=SENDER_EMAIL)
        except Exception as ses_init_err:
            print(f"SES verify check: {ses_init_err}")

        products = products_table.scan().get('Items', [])
        watchlist_items = watchlist_table.scan().get('Items', [])
        timestamp = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')

        updated_count = 0
        alerts_sent = 0

        for prod in products:
            product_id = prod['productId']
            store_urls = prod.get('storeUrls', {})
            if not store_urls:
                continue

            new_prices = {}
            for store_name in store_urls.keys():
                try:
                    price = fetch_real_api_price(store_name, f"{product_id}-{store_name}")
                    new_prices[store_name] = Decimal(str(price))
                except Exception:
                    prev = prod.get('currentPrices', {}).get(store_name)
                    if prev is not None:
                        new_prices[store_name] = Decimal(str(prev))

            if not new_prices:
                continue

            history = prod.get('priceHistory', [])
            history.append({'date': timestamp, 'prices': new_prices})
            history = history[-30:]

            products_table.update_item(
                Key={'productId': product_id},
                UpdateExpression='SET currentPrices = :cp, priceHistory = :ph',
                ExpressionAttributeValues={
                    ':cp': new_prices,
                    ':ph': history
                }
            )
            updated_count += 1

            best_store = min(new_prices, key=lambda s: float(new_prices[s]))
            best_price = float(new_prices[best_store])
            best_url = store_urls.get(best_store, '')

            for watch in watchlist_items:
                if watch['productId'] == product_id:
                    target = float(watch['targetPrice'])
                    recipient = watch.get('userEmail')
                    if best_price <= target and recipient:
                        try:
                            send_price_drop_email(
                                recipient_email=recipient,
                                product_name=prod['name'],
                                best_store=best_store,
                                best_price=best_price,
                                target_price=target,
                                store_url=best_url
                            )
                            alerts_sent += 1
                        except Exception as mail_err:
                            print(f"SES send warning for {recipient}: {mail_err}")

        result = {
            'message': 'Price scraping completed successfully',
            'productsUpdated': updated_count,
            'alertsSent': alerts_sent,
            'timestamp': timestamp
        }

        if is_http_call:
            return {'statusCode': 200, 'headers': CORS_HEADERS, 'body': json.dumps(result)}
        return result

    except Exception as e:
        if is_http_call:
            return {'statusCode': 500, 'headers': CORS_HEADERS, 'body': json.dumps({'error': str(e)})}
        raise e