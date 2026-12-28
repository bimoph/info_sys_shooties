"""Stock is kept in gram and ml, like the recipes, and shown to people in kg and liter."""
BASE = {'gram': 'g', 'gr': 'g', 'g': 'g', 'ml': 'ml', 'pcs': 'pcs', 'pc': 'pcs', 'pieces': 'pcs'}
SHOWN = {'g': ('kg', 1000), 'ml': ('liter', 1000)}


def shown_unit(unit):
    """The unit people read, and how many stored units go into one of it."""
    unit = (unit or '').strip()
    return SHOWN.get(BASE.get(unit.lower()), (unit, 1))


def shown_number(value, unit, thousands=True):
    """5300 gram is 5,3. Three decimals keep a single gram visible."""
    text = f'{value / shown_unit(unit)[1]:,.3f}'.rstrip('0').rstrip('.')
    text = '0' if text == '-0' else text.translate(str.maketrans(',.', '.,'))
    return text if thousands else text.replace('.', '')
