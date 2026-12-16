import json
import os
import re
import gzip
import urllib.request
import urllib.parse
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
    'Access-Control-Allow-Methods': 'GET,POST,OPTIONS'
}

BROWSER_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36',
    'Accept': 'text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,*/*;q=0.8',
    'Accept-Language': 'he-IL,he;q=0.9,en-US;q=0.8,en;q=0.7',
    'Accept-Encoding': 'gzip',
    'Cache-Control': 'no-cache',
    'Sec-Fetch-Dest': 'document',
    'Sec-Fetch-Mode': 'navigate',
    'Sec-Fetch-Site': 'none'
}


def fetch_raw(url, extra_headers=None):
    headers = dict(BROWSER_HEADERS)
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=12) as resp:
        raw = resp.read()
        if resp.info().get('Content-Encoding') == 'gzip':
            raw = gzip.decompress(raw)
        return raw.decode('utf-8', errors='ignore')


def clean_num(val):
    if val is None:
        return None
    s = re.sub(r'[^\d.]', '', str(val).replace(',', ''))
    try:
        num = float(s)
        return round(num, 2) if 1 <= num <= 100000 else None
    except ValueError:
        return None


def extract_json_ld_price(html):
    blocks = re.findall(r'<script[^>]*type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', html, re.DOTALL | re.IGNORECASE)
    for block in blocks:
        try:
            data = json.loads(block.strip())
            items = data if isinstance(data, list) else [data]
            for item in items:
                if '@graph' in item and isinstance(item['@graph'], list):
                    items.extend(item['@graph'])
                offers = item.get('offers')
                if isinstance(offers, dict):
                    p = clean_num(offers.get('price') or offers.get('lowPrice'))
                    if p:
                        return p
                elif isinstance(offers, list) and offers:
                    p = clean_num(offers[0].get('price') or offers[0].get('lowPrice'))
                    if p:
                        return p
        except Exception:
            continue
    return None


def extract_ivory(url):
    html = fetch_raw(url, {'Referer': 'https://www.ivory.co.il/'})
    patterns = [
        r'מחיר במבצע:.*?<[^>]*class=["\'][^"\']*price[^"\']*["\'][^>]*>\s*([\d,]+(?:\.\d+)?)',
        r'class=["\'][^"\']*print-price[^"\']*["\'][^>]*>\s*([\d,]+(?:\.\d+)?)',
        r'id=["\']main_price["\'][^>]*>\s*([\d,]+(?:\.\d+)?)',
        r'itemprop=["\']price["\'][^>]*content=["\']([\d.,]+)["\']',
        r'data-price=["\']([\d.,]+)["\']',
    ]
    for pat in patterns:
        m = re.search(pat, html, re.DOTALL | re.IGNORECASE)
        if m:
            p = clean_num(m.group(1))
            if p:
                return p
    return extract_json_ld_price(html)


def extract_tms(url):
    html = fetch_raw(url, {'Referer': 'https://tms.co.il/'})
    patterns = [
        r'property=["\']product:price:amount["\'][^>]*content=["\']([\d.,]+)["\']',
        r'content=["\']([\d.,]+)["\'][^>]*property=["\']product:price:amount["\']',
        r'itemprop=["\']price["\'][^>]*content=["\']([\d.,]+)["\']',
        r'class=["\'][^"\']*price-new[^"\']*["\'][^>]*>[^<]*?([\d,]+(?:\.\d+)?)',
        r'id=["\']price-old["\'][^>]*>.*?<[^>]*>[^<]*?([\d,]+(?:\.\d+)?)',
        r'class=["\'][^"\']*product-price[^"\']*["\'][^>]*>[^<]*?([\d,]+(?:\.\d+)?)'
    ]
    for pat in patterns:
        m = re.search(pat, html, re.DOTALL | re.IGNORECASE)
        if m:
            p = clean_num(m.group(1))
            if p:
                return p
    return extract_json_ld_price(html)


def extract_bug(url):
    html = fetch_raw(url, {'Referer': 'https://www.bug.co.il/'})
    p = extract_json_ld_price(html)
    if p:
        return p
    patterns = [
        r'property=["\']product:price:amount["\'][^>]*content=["\']([\d.,]+)["\']',
        r'itemprop=["\']price["\'][^>]*content=["\']([\d.,]+)["\']',
        r'class=["\'][^"\']*(?:product-price|final-price|price-value)[^"\']*["\'][^>]*>[^<]*?([\d,]+(?:\.\d+)?)',
        r'"price"\s*:\s*([\d.]+)'
    ]
    for pat in patterns:
        m = re.search(pat, html, re.IGNORECASE)
        if m:
            p = clean_num(m.group(1))
            if p:
                return p
    return None


def extract_amazon(url):
    html = fetch_raw(url, {'Referer': 'https://www.amazon.com/'})
    m_whole = re.search(r'id=["\']corePriceDisplay_desktop_feature_div["\'].*?class=["\']a-price-whole["\'][^>]*>([\d,]+)', html, re.DOTALL)
    if m_whole:
        whole = m_whole.group(1).replace(',', '')
        m_frac = re.search(r'id=["\']corePriceDisplay_desktop_feature_div["\'].*?class=["\']a-price-fraction["\'][^>]*>(\d+)', html, re.DOTALL)
        frac = m_frac.group(1) if m_frac else '00'
        p = clean_num(f"{whole}.{frac}")
        if p:
            return p

    for pat in [
        r'class=["\']a-offscreen["\'][^>]*>\s*[\$₪€£]?\s*([\d,]+(?:\.\d+)?)',
        r'"priceAmount"\s*:\s*([\d.]+)',
        r'id=["\']priceblock_ourprice["\'][^>]*>\s*[\$₪€£]?\s*([\d,]+(?:\.\d+)?)'
    ]:
        m = re.search(pat, html, re.IGNORECASE)
        if m:
            p = clean_num(m.group(1))
            if p:
                return p
    return extract_json_ld_price(html)


def scrape_store_price(store_name, url):
    if not url:
        return None
    s_lower = store_name.strip().lower()
    u_lower = url.strip().lower()
    try:
        if 'ivory' in s_lower or 'ivory.co.il' in u_lower:
            return extract_ivory(url)
        if 'tms' in s_lower or 'tms.co.il' in u_lower:
            return extract_tms(url)
        if 'bug' in s_lower or 'bug.co.il' in u_lower:
            return extract_bug(url)
        if 'amazon' in s_lower or 'amazon.' in u_lower:
            return extract_amazon(url)
        html = fetch_raw(url)
        return extract_json_ld_price(html)
    except Exception as e:
        print(f"Scrape failed for {store_name} ({url}): {str(e)}")
        return None


def send_price_alert(to_email, product_name, best_store, best_price, target_price, store_url):
    if not ALERTS_TOPIC_ARN or not to_email:
        return False, "Missing ALERTS_TOPIC_ARN or recipient email"
    subject = f"PricePulse Alert: {product_name} dropped to ₪{best_price}!"
    body_text = (
        f"היי,\n\n"
        f"המוצר '{product_name}' שבמעקב שלך ירד מתחת למחיר היעד שהגדרת (₪{target_price})!\n"
        f"המחיר הזול ביותר כעת: ₪{best_price} ברשת {best_store}.\n"
        f"למעבר לרכישה: {store_url}\n\n"
        f"צוות PricePulse"
    )
    try:
        sns.publish(
            TopicArn=ALERTS_TOPIC_ARN,
            Subject=subject[:100],
            Message=body_text,
            MessageAttributes={
                'userEmail': {
                    'DataType': 'String',
                    'StringValue': to_email
                }
            }
        )
        return True, None
    except Exception as e:
        err_msg = str(e)
        print(f"SNS publish error for {to_email}: {err_msg}")
        return False, err_msg


def lambda_handler(event, context):
    if isinstance(event, dict) and event.get('httpMethod') == 'OPTIONS':
        return {'statusCode': 200, 'headers': CORS_HEADERS, 'body': json.dumps({'message': 'OK'})}

    try:
        products = products_table.scan().get('Items', [])
        timestamp = datetime.now(timezone.utc).strftime('%Y-%m-%d %H:%M')
        updated_count = 0
        alerts_sent = 0
        email_errors = []

        for prod in products:
            pid = prod['productId']
            store_urls = prod.get('storeUrls', {})
            prev_prices = prod.get('currentPrices', {})
            new_prices = {}

            for store, url in store_urls.items():
                price = scrape_store_price(store, url)
                if price is not None:
                    new_prices[store] = Decimal(str(price))
                elif store in prev_prices:
                    new_prices[store] = prev_prices[store]

            if not new_prices:
                continue

            history = prod.get('priceHistory', [])
            history_entry = {'date': timestamp, 'prices': new_prices}
            history.append(history_entry)
            history = history[-30:]

            products_table.update_item(
                Key={'productId': pid},
                UpdateExpression='SET currentPrices = :cp, priceHistory = :ph, lastUpdated = :lu',
                ExpressionAttributeValues={
                    ':cp': new_prices,
                    ':ph': history,
                    ':lu': timestamp
                }
            )
            updated_count += 1

            w_res = watchlist_table.scan(
                FilterExpression=boto3.dynamodb.conditions.Attr('productId').eq(pid)
            )
            for w_item in w_res.get('Items', []):
                tracked_stores = w_item.get('trackedStores')
                if tracked_stores is None:
                    user_prices = new_prices
                else:
                    user_prices = {s: p for s, p in new_prices.items() if s in tracked_stores}

                if not user_prices:
                    continue

                best_store = min(user_prices, key=lambda k: float(user_prices[k]))
                best_price = float(user_prices[best_store])
                best_url = store_urls.get(best_store, '')

                target = float(w_item.get('targetPrice', 0))
                already_sent = w_item.get('alertSent', False)
                if best_price <= target and not already_sent:
                    sent, err_msg = send_price_alert(
                        w_item.get('userEmail', ''),
                        prod.get('name', ''),
                        best_store,
                        best_price,
                        target,
                        best_url
                    )
                    if sent:
                        watchlist_table.update_item(
                            Key={'userId': w_item['userId'], 'productId': pid},
                            UpdateExpression='SET alertSent = :true',
                            ExpressionAttributeValues={':true': True}
                        )
                        alerts_sent += 1
                    elif err_msg:
                        email_errors.append(f"{w_item.get('userEmail', '')}: {err_msg}")

        result = {
            'message': 'Scraping completed',
            'productsUpdated': updated_count,
            'alertsSent': alerts_sent,
            'emailErrors': email_errors
        }
        return {
            'statusCode': 200,
            'headers': CORS_HEADERS,
            'body': json.dumps(result, ensure_ascii=False)
        }

    except Exception as e:
        print(f"Scraper error: {str(e)}")
        return {
            'statusCode': 500,
            'headers': CORS_HEADERS,
            'body': json.dumps({'error': str(e)})
        }