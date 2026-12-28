from django.shortcuts import render, redirect, get_object_or_404
from django.db.models.deletion import ProtectedError
from core.branches import branch_filter, holds_all, in_branch, picked_branch
from core.decorators import outlet_scope, management_required, staff_required
from django.db import transaction
from django.db.models import F
from .counting import in_parts
from .models import Ingredient, StockEntry, SmoothieMenu, SmoothieIngredient

from .forms import StockEntryForm, IngredientForm, SmoothieIngredientForm, SmoothieMenuForm, StockEntryEditForm
from django.contrib import messages
from django.http import HttpResponse
import csv




@staff_required
def inventory_dashboard(request):
    ingredients = in_branch(Ingredient.objects.select_related('store').order_by('name'), request)
    # low_stock = ingredients.filter(quantity_in_stock__lt=5)  # ✅ fixed threshold
    return render(request, 'inventory/dashboard.html', {
        'parts': in_parts(ingredients, lambda i: i.name),
        'role': request.user.role,
        **branch_filter(request),
    })


def with_branch(ingredient):
    return f'{ingredient.name} ({ingredient.unit}) · {ingredient.store or "Semua cabang"}'


@staff_required
def add_stock(request):
    if not request.user.store_id and not holds_all(request.user):
        return redirect('no_permission')
    form = StockEntryForm(request.POST if request.method == 'POST' else None)
    form.fields['ingredient'].queryset = in_branch(Ingredient.objects.select_related('store').order_by('name'), request)
    if holds_all(request.user):
        form.fields['ingredient'].label_from_instance = with_branch
    if request.method == 'POST':
        if form.is_valid():
            with transaction.atomic():
                entry = form.save(commit=False)
                entry.reason = 'manual_add'
                entry.save()
                ingredient = entry.ingredient
                apply_stock_deltas({ingredient.pk: entry.quantity})

            messages.success(request, f"Successfully added {entry.quantity} {ingredient.unit} to {ingredient.name}.")
            return redirect('inventory_dashboard')

    return render(request, 'inventory/add_stock.html', {'form': form, 'role': request.user.role,})




# def ingredient_list(request):
#     ingredients = Ingredient.objects.all()
#     return render(request, 'inventory/ingredient_list.html', {'ingredients': ingredients})
@management_required
def ingredient_create(request):
    founder = holds_all(request.user)
    if not request.user.store_id and not founder:
        return redirect('no_permission')
    if request.method == 'POST':
        form = IngredientForm(request.POST, choose_store=founder)
        if form.is_valid():
            ingredient = form.save(commit=False)   # don't save yet
            ingredient.store = form.cleaned_data['store'] if founder else request.user.store  # assign store
            ingredient.save()                      # now save
            return redirect('inventory_dashboard')
    else:
        form = IngredientForm(choose_store=founder)
    return render(request, 'inventory/ingredient_form.html', {'form': form, 'title': 'Bahan baru', 'role': request.user.role,})

@management_required
def ingredient_update(request, pk):
    ingredient = get_object_or_404(outlet_scope(Ingredient.objects.all(), request.user), pk=pk)
    if request.method == 'POST':
        form = IngredientForm(request.POST, instance=ingredient)
        if form.is_valid():
            form.save()
            return redirect('inventory_dashboard')
    else:
        form = IngredientForm(instance=ingredient)
    return render(request, 'inventory/ingredient_form.html', {'form': form, 'title': 'Edit Ingredient', 'role': request.user.role,})

@management_required
def ingredient_delete(request, pk):
    ingredient = get_object_or_404(outlet_scope(Ingredient.objects.all(), request.user), pk=pk)
    if request.method == 'POST':
        ingredient.delete()
        return redirect('inventory_dashboard')
    return render(request, 'inventory/ingredient_confirm_delete.html', {'ingredient': ingredient, 'role': request.user.role,})

@staff_required
def stockentry_list(request):
    user = request.user

    entries = in_branch(outlet_scope(StockEntry.objects.select_related('ingredient__store'), user, 'ingredient__store_id'), request, 'ingredient__store').order_by('-timestamp')
    if user.role == 'cashier':
        entries = entries.filter(reason='manual_add')
        if 'export' in request.GET:
            return redirect('no_permission')


    if 'export' in request.GET:
        # CSV export
        response = HttpResponse(content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="stock_entries.csv"'

        writer = csv.writer(response)
        writer.writerow(['Ingredient', 'Quantity', 'Unit', 'Timestamp', 'Reason'])

        for entry in entries:
            writer.writerow([
                entry.ingredient.name,
                entry.quantity,
                entry.ingredient.unit,
                entry.timestamp.strftime('%Y-%m-%d %H:%M:%S'),
                entry.get_reason_display()
            ])
        return response

    from .counting import daily_counts
    return render(request, 'inventory/stockentry_list.html', {'entries': entries, 'counts': daily_counts(request), 'role': request.user.role, **branch_filter(request)})

def apply_stock_deltas(deltas):
    # Update in stable PK order and let the database do the addition to avoid stale writes.
    for ingredient_id, delta in sorted(deltas.items()):
        if delta:
            Ingredient.objects.filter(pk=ingredient_id).update(quantity_in_stock=F('quantity_in_stock') + delta)


def manual_stock_entries(request):
    entries = outlet_scope(StockEntry.objects.all(), request.user, 'ingredient__store_id')
    return entries.filter(reason__in=StockEntry.MANUAL_REASONS)


@management_required
@transaction.atomic
def stockentry_edit(request, pk):
    entries = manual_stock_entries(request)
    if request.method == 'POST':
        entries = entries.select_for_update(of=('self',))
    entry = get_object_or_404(entries, pk=pk)
    old_id, old_quantity = entry.ingredient_id, entry.quantity
    form = StockEntryEditForm(request.POST if request.method == 'POST' else None, instance=entry)
    form.fields['ingredient'].queryset = Ingredient.objects.filter(store_id=entry.ingredient.store_id)
    if request.method == 'POST' and form.is_valid():
        corrected = form.save()
        deltas = {old_id: -old_quantity}
        deltas[corrected.ingredient_id] = deltas.get(corrected.ingredient_id, 0) + corrected.quantity
        apply_stock_deltas(deltas)
        messages.success(request, 'Catatan dan saldo stok diperbarui.')
        return redirect('stockentry_list')

    return render(request, 'inventory/stockentry_edit.html', {'form': form, 'entry': entry, 'role': request.user.role,})


@management_required
@transaction.atomic
def stockentry_delete(request, pk):
    entries = manual_stock_entries(request)
    if request.method == 'POST':
        entries = entries.select_for_update(of=('self',))
    entry = get_object_or_404(entries, pk=pk)
    if request.method == 'POST':
        apply_stock_deltas({entry.ingredient_id: -entry.quantity})
        entry.delete()
        messages.success(request, 'Catatan dihapus dan saldo stok dikoreksi.')
        return redirect('stockentry_list')

    return render(request, 'inventory/stockentry_delete_confirm.html', {'entry': entry, 'role': request.user.role,})


# Smoothie Menu Views
@management_required
def smoothie_menu_list(request):
    smoothies = in_branch(SmoothieMenu.objects.prefetch_related('stores').order_by('name'), request, 'stores')
    return render(request, 'inventory/smoothie_menu_list.html', {'smoothies': smoothies, 'role': request.user.role, **branch_filter(request)})

@management_required
def smoothie_menu_delete(request, pk):
    smoothie = get_object_or_404(outlet_scope(SmoothieMenu.objects.all(), request.user, 'stores__id'), pk=pk)
    if request.method == 'POST' and request.user.role != 'admin' and smoothie.stores.exclude(pk=request.user.store_id).exists():
        return redirect('no_permission')
    if request.method == 'POST':
        try:
            smoothie.delete()
        except ProtectedError:
            return render(request, 'inventory/smoothie_menu_confirm_delete.html', {
                'smoothie': smoothie, 'role': request.user.role,
                'error': 'Menu terhubung dengan pesanan member. Lepas menu dari outlet lewat Django Admin untuk menghentikan penjualan.',
            }, status=409)
        return redirect('smoothie_menu_list')
    return render(request, 'inventory/smoothie_menu_confirm_delete.html', {'smoothie': smoothie, 'role': request.user.role,})

# menu & ingredient creation/editing views
@management_required
def create_smoothie_menu(request):
    if holds_all(request.user):
        return redirect('founder_menu_create')
    if not request.user.store_id:
        return redirect('no_permission')
    if request.method == 'POST':
        form = SmoothieMenuForm(request.POST)
        if form.is_valid():
            smoothie = form.save(commit=False)   # create object but don't save M2M yet
            smoothie.save()                      # save first (required before adding M2M)
            
            # Automatically assign the store of the logged in user
            smoothie.stores.add(request.user.store)
            
            return redirect('smoothie_menu_list')
    else:
        form = SmoothieMenuForm()

    return render(
        request,
        'inventory/smoothie_menu_form.html',
        {'form': form, 'role': request.user.role}
    )

@management_required
def smoothie_detail(request, pk):
    smoothie = get_object_or_404(outlet_scope(SmoothieMenu.objects.all(), request.user, 'stores__id'), pk=pk)
    if request.method == 'POST' and request.user.role != 'admin' and smoothie.stores.exclude(pk=request.user.store_id).exists():
        return redirect('no_permission')
    ingredients = outlet_scope(SmoothieIngredient.objects.filter(smoothie=smoothie), request.user, 'ingredient__store_id')

    if request.method == 'POST':
        form = SmoothieMenuForm(request.POST, instance=smoothie)
        if form.is_valid():
            form.save()
    else:
        form = SmoothieMenuForm(instance=smoothie)

    return render(request, 'inventory/smoothie_detail.html', {
        'smoothie': smoothie,
        'form': form,
        'ingredients': ingredients,
        'role': request.user.role,
    })

@management_required
def add_smoothie_ingredient(request, pk):
    smoothie = get_object_or_404(outlet_scope(SmoothieMenu.objects.all(), request.user, 'stores__id'), pk=pk)

    form = SmoothieIngredientForm(request.POST if request.method == 'POST' else None)
    if holds_all(request.user):
        form.fields['ingredient'].queryset = Ingredient.objects.filter(store__in=smoothie.stores.all()).select_related('store')
        form.fields['ingredient'].label_from_instance = with_branch
    else:
        form.fields['ingredient'].queryset = Ingredient.objects.filter(store_id=request.user.store_id)
    if request.method == 'POST':
        if form.is_valid():
            smoothie_ingredient = form.save(commit=False)
            smoothie_ingredient.smoothie = smoothie
            smoothie_ingredient.save()
            return redirect('smoothie_detail', pk=smoothie.pk)

    return render(request, 'inventory/smoothie_ingredient_form.html', {
        'form': form,
        'smoothie': smoothie,
        'role': request.user.role,
    })

@management_required
def edit_smoothie_ingredient(request, pk):
    ingredient = get_object_or_404(outlet_scope(SmoothieIngredient.objects.all(), request.user, 'ingredient__store_id'), pk=pk)
    form = SmoothieIngredientForm(request.POST if request.method == 'POST' else None, instance=ingredient)
    form.fields['ingredient'].queryset = Ingredient.objects.filter(store_id=ingredient.ingredient.store_id)
    if request.method == 'POST' and form.is_valid():
        form.save()
        return redirect('smoothie_detail', pk=ingredient.smoothie.pk)

    return render(request, 'inventory/smoothie_ingredient_form.html', {
        'form': form,
        'smoothie': ingredient.smoothie,
        'edit': True,
        'role': request.user.role,
    })

@management_required
def delete_smoothie_ingredient(request, pk):
    ingredient = get_object_or_404(outlet_scope(SmoothieIngredient.objects.all(), request.user, 'ingredient__store_id'), pk=pk)
    smoothie_pk = ingredient.smoothie.pk
    if request.method == 'POST':
        ingredient.delete()
        messages.success(request, 'Ingredient deleted successfully.')
        return redirect('smoothie_detail', pk=smoothie_pk)

    return render(request, 'inventory/smoothie_ingredient_confirm_delete.html', {
        'ingredient': ingredient,
        'role': request.user.role,
    })
