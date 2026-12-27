from django import forms
from .models import Attendance


class PhotoRequired:
    """The columns stay optional for old records, but every new punch needs its photo."""
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields[self.photo].required = True
        self.fields[self.photo].error_messages['required'] = 'Ambil foto dulu.'


class AttendanceCheckInForm(PhotoRequired, forms.ModelForm):
    photo = 'check_in_photo'

    class Meta:
        model = Attendance
        fields = ['employee', 'check_in_photo']


class AttendanceCheckOutForm(PhotoRequired, forms.ModelForm):
    photo = 'check_out_photo'

    class Meta:
        model = Attendance
        fields = ['check_out_photo']

from .models import LeaveRequest


class LeaveRequestForm(forms.ModelForm):
    class Meta:
        model = LeaveRequest
        fields = ("kind", "start_date", "end_date", "reason")
        labels = {"kind":"Jenis izin", "start_date":"Tanggal mulai", "end_date":"Tanggal selesai", "reason":"Catatan (opsional)"}
        widgets = {
            "start_date":forms.DateInput(attrs={"type":"date"}),
            "end_date":forms.DateInput(attrs={"type":"date"}),
            "reason":forms.Textarea(attrs={"rows":3,"placeholder":"Cukup info yang dibutuhkan tim. Tidak perlu diagnosis atau dokumen medis."}),
        }
