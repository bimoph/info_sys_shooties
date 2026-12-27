import uuid
from django import forms
from django.utils import timezone
from .models import Entry


class EntryForm(forms.ModelForm):
    supplemental = forms.BooleanField(required=False, label='Biaya ini belum termasuk HPP otomatis Sales')
    price_source = forms.BooleanField(required=False, label='Use this purchase as the HPP price')
    token = forms.UUIDField(initial=uuid.uuid4, widget=forms.HiddenInput)
    kind = forms.ChoiceField(label='Type', choices=[
        ('out','Cash out'), ('in','Cash in'), ('usage','Ingredients used · non-cash')])
    photo = forms.ImageField(label='Proof photo (optional)', required=False,
        help_text='JPG, PNG atau WebP, maksimal 3 MB.')
    amount = forms.IntegerField(label='Amount (Rp)', min_value=1, max_value=999999999999,
        widget=forms.NumberInput(attrs={'inputmode':'numeric','placeholder':'Contoh 75000'}))

    class Meta:
        model = Entry
        fields = ['kind','category','store','date','name','amount','price_source','ingredient','purchased_qty','supplemental','pic','advanced','photo','token']
        labels = {'category':'Category', 'store':'Branch', 'date':'Transaction date',
                  'name':'Description', 'pic':'PIC / paid by', 'advanced':'Paid with personal money, to be reimbursed',
                  'ingredient':'Ingredient', 'purchased_qty':'Quantity bought, in Stock units'}
        widgets = {'date': forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        field = self.fields['ingredient']
        field.queryset = field.queryset.select_related('store').order_by('name')
        field.label_from_instance = lambda i: f"{i.name} ({i.unit}) · {i.store or 'Semua cabang'}"
        self.fields['purchased_qty'].help_text = 'Contoh 1 kg ditulis 1000 jika satuannya gram. Pisahkan catatan untuk tiap bahan.'

    def clean_date(self):
        value = self.cleaned_data['date']
        if not 2000 <= value.year or value > timezone.localdate():
            raise forms.ValidationError('Pilih tanggal sejak tahun 2000 hingga hari ini.')
        return value

    def clean_photo(self):
        photo = self.cleaned_data['photo']
        if photo and (photo.size > 3*1024**2 or photo.image.format not in ('JPEG','PNG','WEBP')):
            raise forms.ValidationError('Gunakan JPG, PNG atau WebP maksimal 3 MB.')
        return photo

    def clean(self):
        data = super().clean()
        if data.get('category') == 'cogs' and not data.get('supplemental'):
            self.add_error('supplemental','Pastikan biaya ini belum dihitung dari Sales.')
        ingredient = data.get('ingredient')
        if data.get('price_source'):
            if data.get('category') != 'stock':
                self.add_error('category', 'Harga HPP hanya dari pembelian stok.')
            if not ingredient or (ingredient.store_id and ingredient.store != data.get('store')):
                self.add_error('ingredient','Pilih bahan milik cabang ini atau bahan bersama.')
            if not data.get('purchased_qty') or data['purchased_qty'] <= 0:
                self.add_error('purchased_qty','Jumlah harus lebih dari nol.')
        elif ingredient or data.get('purchased_qty') is not None:
            self.add_error('price_source','Centang sumber harga HPP untuk mencatat bahan.')
        if data.get('category') == 'history':
            self.add_error('category','Kategori ini hanya untuk impor catatan lama.')
        if data.get('category') not in Entry.CATEGORIES.get(data.get('kind'), {}):
            self.add_error('category','Kategori tidak sesuai jenis catatan.')
        if data.get('advanced') and data.get('kind') != 'out':
            self.add_error('advanced','Talangan hanya untuk uang keluar.')
        return data
