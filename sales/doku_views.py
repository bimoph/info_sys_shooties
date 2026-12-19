import json
import logging

from django.http import HttpResponse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import doku
from .services import settle_gateway_payment

logger = logging.getLogger(__name__)


@csrf_exempt
@require_POST
def notification(request):
    """DOKU HTTP Notification. Configure this URL in DOKU Back Office."""
    body = request.body
    if not doku.valid_notification(request.headers, request.path, body):
        logger.warning('Rejected DOKU notification with an invalid signature (Request-Id %s).',
                       request.headers.get('Request-Id', '-'))
        return HttpResponse(status=401)
    try:
        payment = doku.parse_payment(json.loads(body))
    except (ValueError, AttributeError):
        return HttpResponse(status=400)
    # DOKU Checkout may report FAILED while the customer can still retry, so only SUCCESS settles.
    if payment['status'] == 'SUCCESS':
        if settle_gateway_payment(payment['invoice'], payment['amount'], payment['paid_at']) is None:
            logger.warning('DOKU notification for unknown invoice %s.', payment['invoice'])
    return HttpResponse('OK')
