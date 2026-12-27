from django import forms
from math import isfinite
from core.models import Store
from .models import StockEntry, Ingredient, SmoothieMenu, SmoothieIngredient
from django.forms import inlineformset_factory


def validate_movement(value, *, deduction=False):
    if not isfinite(value) or (value >= 0 if deduction else value <= 0):
        raise forms.ValidationError(
            'Masukkan jumlah negatif untuk pengurangan stok.' if deduction
            else 'Masukkan jumlah lebih dari nol.'
        )
    return value


class StockEntryForm(forms.ModelForm):
    def clean_quantity(self):
        return validate_movement(self.cleaned_data['quantity'])

    class Meta:
        model = StockEntry
        fields = ['ingredient', 'quantity']
        widgets = {
            'ingredient': forms.Select(attrs={'class': 'form-control'}),
            'quantity': forms.NumberInput(attrs={'class': 'form-control', 'min': 0}),
        }
        labels = {
            'ingredient': 'Select Ingredient',
            'quantity': 'Quantity to Add',
        }

class IngredientForm(forms.ModelForm):
    def __init__(self, *args, choose_store=False, **kwargs):
        super().__init__(*args, **kwargs)
        if choose_store:
            self.fields['store'] = forms.ModelChoiceField(Store.objects.order_by('name'), label='Cabang', empty_label='–')
            self.order_fields(['store'])

    class Meta:
        model = Ingredient
        fields = ['name', 'unit', 'quantity_in_stock', 'low_stock_threshold']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'unit': forms.TextInput(attrs={'class': 'form-control'}),
            'quantity_in_stock': forms.NumberInput(attrs={'class': 'form-control'}),
            'low_stock_threshold': forms.NumberInput(attrs={'class': 'form-control'}),
        }

class SmoothieMenuForm(forms.ModelForm):
    class Meta:
        model = SmoothieMenu
        fields = ['name', 'price']
        widgets = {
            'name': forms.TextInput(attrs={'class': 'form-control'}),
            'price': forms.NumberInput(attrs={'class': 'form-control'}),
        }

class SmoothieIngredientForm(forms.ModelForm):
    class Meta:
        model = SmoothieIngredient
        fields = ['ingredient', 'amount']



class StockEntryEditForm(forms.ModelForm):
    def clean_quantity(self):
        return validate_movement(
            self.cleaned_data['quantity'], deduction=self.instance.reason == 'manual_deduct',
        )

    def clean_ingredient(self):
        ingredient = self.cleaned_data['ingredient']
        if ingredient.pk != self.instance.ingredient_id and ingredient.unit != self.instance.ingredient.unit:
            raise forms.ValidationError('Bahan pengganti harus memakai satuan yang sama.')
        return ingredient

    class Meta:
        model = StockEntry
        fields = ['ingredient', 'quantity']
        widgets = {
            'ingredient': forms.Select(attrs={'class': 'form-control'}),
            'quantity': forms.NumberInput(attrs={'class': 'form-control', 'step': '0.01'}),
            'reason': forms.Select(attrs={'class': 'form-control'}),
        }