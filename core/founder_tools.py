from datetime import date
from io import BytesIO
from uuid import uuid4

from PIL import Image, UnidentifiedImageError
from django import forms
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from django.http import Http404
from django.shortcuts import render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from core.decorators import role_required
from employee.workforce import payroll_scope

founder_only = role_required("admin")


def normalized_photo(photo):
    if not isinstance(photo, UploadedFile):
        return photo
    if photo.size > 5 * 1024 * 1024:
        raise forms.ValidationError("Maksimal 5 MB.")
    photo.seek(0)
    try:
        with Image.open(photo) as raw:
            if raw.format not in {"JPEG", "PNG", "WEBP"} or raw.width * raw.height > 12_000_000:
                raise forms.ValidationError("Pilih JPG, PNG, atau WebP maksimal 12 megapiksel.")
            raw.thumbnail((1400, 1400))
            normalized=raw.convert("RGB")
            data=BytesIO()
            normalized.save(data,format="JPEG",quality=87)
    except (OSError,ValueError,UnidentifiedImageError,Image.DecompressionBombError) as exc:
        raise forms.ValidationError("File foto tidak bisa dibuka.") from exc
    return ContentFile(data.getvalue(),name=f"{uuid4().hex}.jpg")


@founder_only
@never_cache
@require_safe
def legacy_index(request):
    return render(request,"founder/legacy.html",{"page":"legacy"})


@founder_only
@never_cache
@require_safe
def legacy_home(request):
    return render(request,"core/home.html",{"role":request.user.role,"legacy_screen":True})


@founder_only
@never_cache
@require_safe
def legacy_payroll(request):
    return render(request,"legacy/payroll_list.html",{
        "role":request.user.role,
        "payrolls":payroll_scope(request.user).select_related("employee").order_by("-period_start","-pk")[:200],
    })


@founder_only
@never_cache
@require_safe
def legacy_member_view(request,screen):
    if screen not in {"lookup","profile","register"}:
        raise Http404
    ctx={
        "customer":{"name":"Member Contoh","phone":"DEMO-ONLY","joined_at":date(2026,1,10)},
        "total_orders":7,"total_cups":12,"total_spent_formatted":"285.000",
        "active_passport":{"stamps":3,"can_claim":False},"passport_goal":10,
        "weekly_cups":4,"favorite_drink":"Berry Demo","favorite_drink_count":5,
        "passports_redeemed":1,"member_url":"","orders":[],"history":[],
    }
    response=render(request,f"legacy/member_{screen}.html",ctx)
    response["Content-Security-Policy"]=(
        "default-src 'none'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
        "form-action 'none'; frame-ancestors 'none'; base-uri 'none'"
    )
    return response
