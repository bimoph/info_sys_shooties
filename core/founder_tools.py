from datetime import date
from io import BytesIO
from uuid import uuid4

from PIL import Image, UnidentifiedImageError
from django import forms
from django.contrib import messages
from django.core.files.base import ContentFile
from django.core.files.uploadedfile import UploadedFile
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe, require_http_methods

from core.decorators import role_required
from employee.models import Employee
from employee.views import payroll_scope
from inventory.models import SmoothieMenu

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


class EmployeeEditor(forms.ModelForm):
    class Meta:
        model=Employee
        fields=("name","daily_salary","photo")
        labels={"name":"Nama karyawan","daily_salary":"Gaji harian (Rp)","photo":"Foto karyawan"}

    def clean_photo(self):
        return normalized_photo(self.cleaned_data["photo"])


class MenuEditor(forms.ModelForm):
    class Meta:
        model=SmoothieMenu
        fields=("name","price","picture","stores")
        labels={"name":"Nama menu","price":"Harga (Rp)","picture":"Foto menu","stores":"Outlet yang menjual menu"}
        help_texts={"stores":"Kosongkan pilihan outlet untuk menghentikan penjualan tanpa menghapus riwayat."}
        widgets={"stores":forms.CheckboxSelectMultiple}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["stores"].required = False

    def clean_picture(self):
        return normalized_photo(self.cleaned_data["picture"])

    def clean_price(self):
        price=self.cleaned_data["price"]
        if price <= 0:
            raise forms.ValidationError("Harga harus lebih dari nol.")
        return price


@founder_only
@never_cache
@require_safe
def settings_index(request):
    return render(request,"founder/manage.html",{
        "page":"manage","employees":Employee.objects.order_by("name","pk"),
        "menus":SmoothieMenu.objects.prefetch_related("stores").order_by("name","pk"),
    })


def edit_form(request, model, form_class, label, pk):
    instance=get_object_or_404(model,pk=pk) if pk is not None else None
    form=form_class(request.POST if request.method=="POST" else None,
                    request.FILES if request.method=="POST" else None,instance=instance)
    if request.method=="POST" and form.is_valid():
        form.save()
        messages.success(request,f"{label} disimpan.")
        return redirect("founder_manage")
    return render(request,"founder/manage_edit.html",{"page":"manage","form":form,"label":label,"editing":instance is not None})


@founder_only
@never_cache
@require_http_methods(["GET","HEAD","POST"])
def employee_edit(request,pk=None):
    return edit_form(request,Employee,EmployeeEditor,"Karyawan",pk)


@founder_only
@never_cache
@require_http_methods(["GET","HEAD","POST"])
def menu_edit(request,pk=None):
    return edit_form(request,SmoothieMenu,MenuEditor,"Menu",pk)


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
