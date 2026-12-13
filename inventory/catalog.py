"""Signature artwork only. Branch menus and prices come from SmoothieMenu."""
from django.utils.text import slugify


SIGNATURES = {
    'berry-go': 'Berry Go!',
    'jeyas-fav': "Jeya's Fav!",
    'choco-peel': 'Choco Peel!',
    'sun-blast': 'Sun Blast!',
}


def menu_cards(menus, form):
    missing = SIGNATURES.copy()
    for menu in menus:
        key = slugify(menu.name)
        missing.pop(key, None)
        photo = f'menu/{key}.jpg' if key in SIGNATURES else None
        yield menu, form[f'menu_{menu.pk}'], photo
    for key, name in missing.items():
        yield {'name': name}, None, f'menu/{key}.jpg'
