"""DOKU Checkout (non-SNAP) client for member QRIS payments.

Docs: https://developers.doku.com/accept-payments/doku-checkout/integration-guide
Signature: base64(HMAC-SHA256(secret, component lines)) prefixed with "HMACSHA256=".
"""
import base64
import binascii
import hashlib
import hmac
import json
import logging
import urllib.error
import urllib.request
from datetime import datetime, timezone as dt_timezone
from decimal import Decimal, InvalidOperation
from uuid import uuid4

from django.conf import settings
from django.utils.dateparse import parse_datetime

logger = logging.getLogger(__name__)

BASE_URLS = {
    'sandbox': 'https://api-sandbox.doku.com',
    'production': 'https://api.doku.com',
}
CREATE_PATH = '/checkout/v1/payment'
STATUS_PATH = '/orders/v1/status/{invoice}'
NOTIFICATION_PATH = '/payments/doku/notify/'


class DokuError(Exception):
    """DOKU could not be reached or rejected the request."""


def enabled():
    return bool(settings.DOKU_CLIENT_ID and settings.DOKU_SECRET_KEY)


def is_sandbox():
    return settings.DOKU_ENV != 'production'


def base_url():
    return BASE_URLS['sandbox' if is_sandbox() else 'production']


def timestamp():
    return datetime.now(dt_timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')


def digest(body):
    return base64.b64encode(hashlib.sha256(body).digest()).decode()


def signature(client_id, request_id, request_timestamp, target, body=None, secret=None):
    lines = [f'Client-Id:{client_id}', f'Request-Id:{request_id}',
             f'Request-Timestamp:{request_timestamp}', f'Request-Target:{target}']
    if body is not None:
        lines.append(f'Digest:{digest(body)}')
    key = (secret or settings.DOKU_SECRET_KEY).encode()
    mac = hmac.new(key, '\n'.join(lines).encode(), hashlib.sha256).digest()
    return 'HMACSHA256=' + base64.b64encode(mac).decode()


def _decode(value):
    value = value.removeprefix('HMACSHA256=')
    try:
        # Some DOKU samples drop the base64 padding, so restore it before comparing bytes.
        return base64.b64decode(value + '=' * (-len(value) % 4), validate=True)
    except (binascii.Error, ValueError):
        return None


def valid_notification(headers, path, body):
    """Check a DOKU HTTP notification. `path` is the Request-Target DOKU signed."""
    client_id = headers.get('Client-Id', '')
    request_id = headers.get('Request-Id', '')
    request_timestamp = headers.get('Request-Timestamp', '')
    given = _decode(headers.get('Signature', ''))
    if not (enabled() and given and request_id and request_timestamp):
        return False
    if not hmac.compare_digest(client_id, settings.DOKU_CLIENT_ID):
        return False
    expected = _decode(signature(client_id, request_id, request_timestamp, path, body))
    return hmac.compare_digest(given, expected)


def _send(method, target, payload=None):
    body = None if payload is None else json.dumps(payload, separators=(',', ':')).encode()
    request_id = str(uuid4())
    request_timestamp = timestamp()
    headers = {
        'Client-Id': settings.DOKU_CLIENT_ID,
        'Request-Id': request_id,
        'Request-Timestamp': request_timestamp,
        'Signature': signature(settings.DOKU_CLIENT_ID, request_id, request_timestamp, target, body),
        'Accept': 'application/json',
    }
    if body is not None:
        headers['Content-Type'] = 'application/json'
    request = urllib.request.Request(base_url() + target, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=settings.DOKU_TIMEOUT) as response:
            return json.loads(response.read().decode() or '{}')
    except urllib.error.HTTPError as error:
        detail = error.read().decode(errors='replace')[:500]
        logger.warning('DOKU %s %s returned %s: %s', method, target, error.code, detail)
        if error.code == 404:
            return None
        raise DokuError(f'DOKU menolak permintaan ({error.code}).') from error
    except (urllib.error.URLError, TimeoutError, ValueError) as error:
        logger.warning('DOKU %s %s failed: %s', method, target, error)
        raise DokuError('DOKU tidak dapat dihubungi.') from error


def new_invoice():
    # 30 alphanumeric characters keeps it valid even if card payments (max 30) or KKI (no symbols) are active.
    return 'SHT' + uuid4().hex[:27].upper()


def create_payment(checkout, callback_url, invoice):
    """Create a QRIS-only DOKU Checkout link. Returns the hosted payment URL."""
    payload = {
        'order': {
            'amount': checkout.total_price,
            'invoice_number': invoice,
            'currency': 'IDR',
            'callback_url': callback_url,
            'callback_url_result': callback_url,
            'auto_redirect': True,
        },
        'payment': {
            'payment_due_date': settings.DOKU_PAYMENT_MINUTES,
            'payment_method_types': ['QRIS'],
        },
        'customer': {'id': str(checkout.member_id), 'name': checkout.member.member_profile.name[:255]},
    }
    data = _send('POST', CREATE_PATH, payload) or {}
    url = (data.get('response') or {}).get('payment', {}).get('url')
    if not url or not url.startswith('https://'):
        logger.warning('DOKU create payment response without URL: %s', str(data)[:500])
        raise DokuError('DOKU tidak mengembalikan tautan pembayaran.')
    return url


def check_status(invoice):
    """Return the transaction dict (status, date) DOKU has for an invoice, or None if unknown."""
    data = _send('GET', STATUS_PATH.format(invoice=invoice))
    return parse_payment(data) if data else None


def parse_payment(data):
    """Read invoice, amount, status and paid time from a notification or status body."""
    order = data.get('order') or {}
    transaction = data.get('transaction') or {}
    try:
        amount = Decimal(str(order.get('amount')))
        amount = int(amount) if amount == amount.to_integral_value() else None
    except (InvalidOperation, TypeError, ValueError):
        amount = None
    paid_at = parse_datetime(str(transaction.get('date') or ''))
    if paid_at and paid_at.tzinfo is None:
        paid_at = paid_at.replace(tzinfo=dt_timezone.utc)
    return {
        'invoice': str(order.get('invoice_number') or ''),
        'amount': amount,
        'status': str(transaction.get('status') or '').upper(),
        'paid_at': paid_at,
    }
