from django import forms
from django.core.paginator import Paginator
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from core.decorators import role_required
from core.models import FounderPost


founder_required = role_required('admin')


class FounderPostForm(forms.ModelForm):
    class Meta:
        model = FounderPost
        fields = ('title', 'body')
        labels = {'title': 'Judul', 'body': 'Isi kabar'}
        widgets = {'body': forms.Textarea(attrs={'rows': 7})}


@founder_required
def home(request):
    posts = Paginator(FounderPost.objects.all(), 8).get_page(request.GET.get('posts'))
    return render(request, 'founder/home.html', {'page': 'home', 'posts': posts})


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
