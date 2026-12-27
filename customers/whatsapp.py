"""Inbound WhatsApp Cloud API webhook. Shooties only receives messages here and never sends any.

Docs: https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/overview
"""
import hashlib
import hmac
import json
import logging
from urllib.parse import quote

from django.conf import settings
from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_http_methods

from .password_reset import confirm_message

logger = logging.getLogger(__name__)


def valid_signature(header, body):
    if not settings.WHATSAPP_APP_SECRET:
        return False
    expected = 'sha256=' + hmac.new(settings.WHATSAPP_APP_SECRET.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), (header or '').encode())


def text_messages(payload):
    """Yield (sender, text) for messages sent to the configured Shooties number."""
    for entry in payload.get('entry', []):
        for change in entry.get('changes', []):
            value = change.get('value', {})
            if str(value.get('metadata', {}).get('phone_number_id', '')) != settings.WHATSAPP_PHONE_NUMBER_ID:
                continue
            for message in value.get('messages', []):
                if message.get('type') != 'text':
                    continue
                if not message.get('from'):
                    # WhatsApp may hide the number of someone who uses a username.
                    logger.warning('WhatsApp message without a phone number was ignored.')
                    continue
                yield str(message['from']), str(message.get('text', {}).get('body', ''))


@csrf_exempt
@require_http_methods(['GET', 'POST'])
def webhook(request):
    if request.method == 'GET':
        token = request.GET.get('hub.verify_token', '')
        if (settings.WHATSAPP_VERIFY_TOKEN and request.GET.get('hub.mode') == 'subscribe'
                and hmac.compare_digest(token.encode(), settings.WHATSAPP_VERIFY_TOKEN.encode())):
            return HttpResponse(request.GET.get('hub.challenge', ''), content_type='text/plain')
        return HttpResponse(status=403)
    body = request.body
    if not valid_signature(request.headers.get('X-Hub-Signature-256'), body):
        logger.warning('Rejected WhatsApp webhook with an invalid signature.')
        return HttpResponse(status=401)
    try:
        messages = list(text_messages(json.loads(body)))
    except (ValueError, AttributeError, TypeError):
        return HttpResponse(status=400)
    for sender, text in messages:
        confirm_message(sender, text)
    return HttpResponse('OK')


def chat_link(text):
    return f'https://wa.me/{settings.WHATSAPP_NUMBER}?text={quote(text)}'
