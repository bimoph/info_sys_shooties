from io import BytesIO

from django import forms
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Count, Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods, require_POST
from PIL import Image, ImageOps

from core.decorators import role_required
from analytics.models import Entry
from core.models import FounderPost, GalleryPhoto, Store
from employee.models import Attendance, LeaveRequest
from sales.member_payments import gateway_followups
from sales.models import Order


founder_required = role_required('admin')


class FounderPostForm(forms.ModelForm):
    class Meta:
        model = FounderPost
        fields = ('title', 'body')
        labels = {'title': 'Judul', 'body': 'Isi kabar'}
        widgets = {'body': forms.Textarea(attrs={'rows': 7})}


def today_summary(user):
    """Today per outlet, plus what is waiting for a founder. Same sales rules as the cash page."""
    today = timezone.localdate()
    sold = Order.objects.filter(created_at__date=today).exclude(member_checkout__is_simulated=True)
    money = dict(sold.exclude(member_checkout__passport__isnull=False).exclude(
        payment_method__name__iexact='shooties passport').order_by().values_list('store').annotate(Sum('total_price')))
    cups = dict(sold.order_by().values_list('store').annotate(Sum('orderitem__quantity')))
    waiting = dict(sold.filter(is_ready=False, is_served=False).order_by().values_list('store').annotate(Count('pk')))
    present = {}
    for store, name in Attendance.objects.filter(check_in__date=today).values_list('store', 'employee__name'):
        present.setdefault(store, []).append(name)
    outlets = [dict(store=s, sales=money.get(s.pk) or 0, cups=cups.get(s.pk) or 0, waiting=waiting.get(s.pk) or 0,
                    present=', '.join(sorted(set(present.get(s.pk, []))))) for s in Store.objects.order_by('pk')]
    todo = [(count, text, url) for count, text, url in (
        (gateway_followups(user).count(), 'pembayaran DOKU perlu ditindaklanjuti', reverse('member_payment_queue')),
        (Attendance.objects.filter(note_status='pending').exclude(note='').count(), 'notes lupa absen pulang', reverse('payroll_list')),
        (LeaveRequest.objects.filter(status='pending').count(), 'pengajuan izin', reverse('leave_dashboard')),
        (Entry.objects.filter(advanced=True, settled=None, voided_at=None).count(), 'talangan belum diganti', reverse('transfers')),
    ) if count]
    return dict(outlets=outlets, todo=todo, sales=sum(o['sales'] for o in outlets), cups=sum(o['cups'] for o in outlets),
                orders=sold.count(), today=today)


@never_cache  # The clock starts from the time in this page.
@founder_required
def home(request):
    posts = Paginator(FounderPost.objects.all(), 8).get_page(request.GET.get('posts'))
    photos = Paginator(GalleryPhoto.objects.defer('image'), 9).get_page(request.GET.get('photos'))
    return render(request, 'founder/home.html', {'page': 'home', 'posts': posts, 'photos': photos, 'now': timezone.now(), **today_summary(request.user)})


@founder_required
@require_http_methods(['GET', 'POST'])
def edit(request, pk=None):
    post = get_object_or_404(FounderPost, pk=pk) if pk is not None else None
    form = FounderPostForm(request.POST if request.method == 'POST' else None, instance=post)
    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect(reverse('home') + '#shooties-update')
    return render(request, 'founder/post_form.html', {
        'page': 'home', 'form': form, 'post': post,
    })


@founder_required
@require_http_methods(['GET', 'POST'])
def delete(request, pk):
    post = get_object_or_404(FounderPost, pk=pk)
    if request.method == 'POST':
        post.delete()
        return redirect(reverse('home') + '#shooties-update')
    return render(request, 'founder/post_delete.html', {'page': 'home', 'post': post})


GALLERY_LIMIT = 8  # Photos per upload.


def gallery_jpeg(upload):
    """Check the photo, then keep a small copy without its location data."""
    if upload.size > 10 * 1024 * 1024:
        raise forms.ValidationError('too large')
    forms.ImageField().clean(upload)
    upload.seek(0)
    try:
        picture = ImageOps.exif_transpose(Image.open(upload)).convert('RGB')
        picture.thumbnail((1280, 1280))
    except (OSError, ValueError, Image.DecompressionBombError):
        raise forms.ValidationError('unreadable')
    data = BytesIO()
    picture.save(data, 'JPEG', quality=85)
    return data.getvalue()


@founder_required
@require_POST
def gallery_add(request):
    files, failed = request.FILES.getlist('photos'), 0
    for upload in files[:GALLERY_LIMIT]:
        try:
            GalleryPhoto.objects.create(image=gallery_jpeg(upload), created_by=request.user)
        except forms.ValidationError:
            failed += 1
    if not files:
        messages.error(request, 'Pilih foto dulu.')
    if failed:
        messages.error(request, f'{failed} foto tidak bisa dibaca. Pakai JPG, PNG, atau WebP di bawah 10 MB.')
    if len(files) > GALLERY_LIMIT:
        messages.error(request, f'Maksimal {GALLERY_LIMIT} foto sekali upload. Sisanya belum tersimpan.')
    return redirect(reverse('home') + '#gallery')


@founder_required
def gallery_photo(request, pk):
    photo = get_object_or_404(GalleryPhoto, pk=pk)
    return HttpResponse(bytes(photo.image), content_type='image/jpeg',
                        headers={'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'private, max-age=86400'})


@founder_required
@require_POST
def gallery_delete(request, pk):
    get_object_or_404(GalleryPhoto, pk=pk).delete(by=request.user)
    return redirect(reverse('home') + '#gallery')
