import base64
import hashlib
import json
import os
import subprocess
import sys
import uuid
from pathlib import Path

from django import forms
from django.conf import settings
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache

from inventory.models import Ingredient
from core.models import Store
from .founder import founder
from .models import Bill, Entry
from .receipt_parser import classify, parse
from . import vision
from urllib.error import HTTPError
from http.client import HTTPException


def image(file):
    if not file or file.size > 3*1024**2:
        raise ValueError('Pilih foto maksimal 3 MB.')
    photo = forms.ImageField().clean(file)
    if photo.image.format not in ('JPEG','PNG','WEBP') or photo.image.width*photo.image.height > 16000000:
        raise ValueError('Gunakan JPG, PNG atau WebP maksimal 16 megapiksel.')
    return photo.read(), photo.content_type


def scan(images):
    local = settings.BASE_DIR.parent / 'ocr-test' / 'Scripts' / 'python.exe'
    python = os.environ.get('OCR_PYTHON') or (str(local) if settings.DEBUG and local.exists() else sys.executable)
    payload = json.dumps([base64.b64encode(b).decode() for b in images if b])
    result = subprocess.run([python,str(Path(__file__).with_name('ocr_worker.py'))],
        input=payload.encode(),capture_output=True,check=True,timeout=90)
    return json.loads(result.stdout.splitlines()[-1])


def positive(value):
    return forms.IntegerField(min_value=1,max_value=999999999999).clean(value)


def day(value):
    value = forms.DateField().clean(value)
    if value.year < 2000 or value > timezone.localdate():
        raise ValueError('Periksa tanggal belanja dan pembayaran.')
    return value


@founder
@never_cache
def upload(request):
    from .finance import defaults, categories, recent, retire
    stores = Store.objects.order_by('pk')
    old = None
    if request.GET.get('edit'):
        old = get_object_or_404(Entry,pk=request.GET['edit'],created_by=request.user,
                                bill__isnull=False,settled=None,voided_at=None)
    if request.method != 'POST':
        selected = request.GET.get('branch') or str(stores.values_list('pk',flat=True).first())
        initial = defaults(request.user)
        edit = None
        if old:
            selected = str(old.store_id)
            initial = dict(pic=old.pic,advanced=old.advanced)
            b = old.bill
            edit = dict(name=b.name,total=b.total,paid=b.total,date=old.date,paid_on=b.paid_on,
                urls=[reverse('bill_attachment',args=[b.pk,k]) for k in
                      (['receipt','proof'] if b.proof else ['receipt'])],
                lines=[dict(name=e.name,amount=e.amount,category=e.category,
                    ingredient=e.ingredient_id or '-',qty=e.purchased_qty) for e in b.entry_set.all()])
        return render(request,'founder/upload.html',dict(page='finance',stores=stores,
            token=uuid.uuid4(),selected=selected,categories=categories()['out'],edit=edit,
            initial=initial,cloud=bool(vision.api_key()),recent=recent(request.user),
            ingredients=list(Ingredient.objects.values('pk','name','unit','store_id'))))
    data = request.POST
    try:
        branch = get_object_or_404(Store,pk=int(data['branch']))
        ingredients = Ingredient.objects.filter(Q(store=branch)|Q(store=None)).in_bulk()
        unified = 'photos' in request.FILES
        files = request.FILES.getlist('photos') if unified else [request.FILES.get('receipt')]
        if not unified and 'proof' in request.FILES:
            files.append(request.FILES['proof'])
        if len(files) > 2:
            raise ValueError('Pilih maksimal dua foto.')
        if old and not request.FILES and data.get('action')=='approve':
            b = old.bill
            images = [(bytes(b.receipt),b.receipt_type)]
            if b.proof:
                images.append((bytes(b.proof),b.proof_type))
            unified = True
        else:
            images = [image(file) for file in files]
        if unified and len(images)==2 and images[0][0]==images[1][0]:
            raise ValueError('Kedua foto identik. Pilih nota dan bukti yang berbeda.')
        if data.get('action')=='scan':
            bery = data.get('supplier') == 'bery'
            if unified and data.get('reader')=='openai':
                try:
                    key = vision.api_key()
                    if not key:
                        return JsonResponse({'error':'Atur OPENAI_API_KEY di server atau pilih OCR lokal.'},status=503)
                    return JsonResponse(vision.read(images,ingredients,key,bery))
                except HTTPError as exc:
                    return JsonResponse({'error':f'OpenAI menolak permintaan ({exc.code}). Periksa akses dan kuota API.'},status=502)
                except (OSError, HTTPException, ValueError, KeyError, TypeError):
                    return JsonResponse({'error':'Hasil OpenAI belum tersedia atau tidak lengkap. Coba OCR lokal atau isi sendiri.'},status=502)
            try:
                rows = scan([content for content,mime in images])
                if len(rows)!=len(images):
                    raise ValueError()
            except (subprocess.SubprocessError,OSError,ValueError,IndexError):
                return JsonResponse({'error':'OCR belum tersedia atau foto gagal dibaca. Coba lagi atau isi manual.'},status=503)
            if not unified:
                return JsonResponse(parse(rows[0],rows[1] if len(rows)==2 else [],ingredients.values(),bery))
            drafts = [parse(doc,rows[1-i] if len(rows)==2 else [],ingredients.values(),bery)
                      for i,doc in enumerate(rows)]
            return JsonResponse({'receipt_index':classify(rows),'drafts':drafts})
        if data.get('action')!='approve' or data.get('checked')!='on':
            raise ValueError('Periksa dan setujui nota sebelum menyimpan.')
        index = int(data.get('receipt_index',-1)) if unified else 0
        if not 0 <= index < len(images):
            raise ValueError('Tentukan foto nota sebelum menyimpan.')
        receipt,mime = images[index]
        proof,proof_type = images[1-index] if len(images)==2 else (None,'')
        total = positive(data['total'])
        if proof and positive(data['paid']) != total:
            raise ValueError('Total nota dan bukti bayar belum cocok.')
        booked = day(data['date'])
        paid_on = day(data['paid_on']) if proof else booked
        name = forms.CharField(max_length=140).clean(data['name'])
        pic = forms.CharField(max_length=100).clean(data['pic'])
        rows = json.loads(data['lines'])
        if not isinstance(rows,list) or not 1 <= len(rows) <= 100:
            raise ValueError('Isi 1 hingga 100 baris.')
        entries, used = [], set()
        for row in rows:
            if not isinstance(row,dict) or row.get('category') not in categories()['out']:
                raise ValueError('Pilih kategori pengeluaran untuk setiap baris.')
            e = Entry(store=branch,date=booked,name=forms.CharField(max_length=140).clean(row['name']),
                category=row['category'],amount=positive(row['amount']),pic=pic,
                advanced=data.get('advanced')=='on',created_by=request.user)
            if row.get('ingredient'):
                i = ingredients.get(int(row['ingredient']))
                if not i or e.category!='stock' or row.get('unit')!=i.unit:
                    raise ValueError('Periksa cabang, satuan dan kategori bahan.')
                if i.pk in used:
                    raise ValueError('Gabungkan jumlah dan nominal bahan yang sama dalam satu baris.')
                used.add(i.pk)
                qty = forms.DecimalField(max_digits=14,decimal_places=4).clean(row['qty'])
                if qty<=0:
                    raise ValueError('Jumlah bahan harus positif.')
                e.ingredient, e.purchased_qty, e.purchased_unit = i,qty,i.unit
            elif row.get('qty'):
                raise ValueError('Pilih bahan untuk jumlah tersebut.')
            entries.append(e)
        if sum(e.amount for e in entries)!=total:
            raise ValueError('Jumlah baris harus sama dengan total nota.')
        with transaction.atomic():
            if old:
                retire(request.user,old.pk)
            bill = Bill.objects.create(id=uuid.UUID(data['token']),name=name,total=total,paid_on=paid_on,
                receipt=receipt,receipt_type=mime,proof=proof,proof_type=proof_type,
                digest=hashlib.sha256(receipt).hexdigest())
            for e in entries:
                e.bill=bill
                e.replaces=old
            Entry.objects.bulk_create(entries)
        return JsonResponse({'url':reverse('finance_upload')+f'?branch={branch.pk}&saved=1'})
    except IntegrityError:
        return JsonResponse({'error':'Nota sudah tersimpan atau foto yang sama pernah dipakai. Periksa Finance.'},status=409)
    except (ValueError,KeyError,TypeError,forms.ValidationError) as error:
        message = ' '.join(error.messages) if isinstance(error,forms.ValidationError) else str(error)
        return JsonResponse({'error':message},status=400)


@founder
@never_cache
def attachment(request,pk,kind):
    if kind not in ('receipt','proof'):
        return HttpResponse(status=404)
    bill = get_object_or_404(Bill.objects.only(kind,kind+'_type'),pk=pk)
    if not getattr(bill,kind):
        return HttpResponse(status=404)
    return HttpResponse(bytes(getattr(bill,kind)),content_type=getattr(bill,kind+'_type'),
                        headers={'X-Content-Type-Options':'nosniff'})
