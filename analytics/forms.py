import uuid
from django import forms
from django.utils import timezone
from .models import Entry


class EntryForm(forms.ModelForm):
    token = forms.UUIDField(initial=uuid.uuid4, widget=forms.HiddenInput)
    kind = forms.ChoiceField(label='Jenis catatan', choices=[
        ('out','Uang keluar'), ('in','Uang masuk'), ('usage','Bahan terpakai · tanpa arus kas')])
    photo = forms.ImageField(label='Foto bukti (opsional)', required=False,
        help_text='JPG, PNG atau WebP, maksimal 3 MB.')
    amount = forms.IntegerField(label='Nominal (Rp)', min_value=1, max_value=999999999999,
        widget=forms.NumberInput(attrs={'inputmode':'numeric','placeholder':'Contoh 75000'}))

    class Meta:
        model = Entry
        fields = ['kind','category','store','date','name','amount','pic','advanced','photo','token']
        labels = {'category':'Kategori', 'store':'Cabang', 'date':'Tanggal transaksi',
                  'name':'Keterangan', 'pic':'Penanggung jawab', 'advanced':'Ditalangi pribadi, perlu diganti'}
        widgets = {'date': forms.DateInput(format='%Y-%m-%d',attrs={'type':'date'})}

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
        if data.get('category') not in Entry.CATEGORIES.get(data.get('kind'), {}):
            self.add_error('category','Kategori tidak sesuai jenis catatan.')
        if data.get('advanced') and data.get('kind') != 'out':
            self.add_error('advanced','Talangan hanya untuk uang keluar.')
        return data
