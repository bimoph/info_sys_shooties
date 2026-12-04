from django import template

register = template.Library()

@register.filter
def rupiah(value):
    try:
        value = int(value)
        return f"Rp {value:,}".replace(",", ".")
    except:
        return value


@register.filter
def unit_rupiah(value):
    if value is None:
        return '—'
    digits = format(value, ',.6f').rstrip('0').rstrip('.')
    return 'Rp ' + digits.translate(str.maketrans(',.', '.,'))
