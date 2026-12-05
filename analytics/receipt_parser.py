"""Conservative suggestions for receipt rows. Never posts transactions."""
import re
from datetime import datetime
from decimal import Decimal

ALIASES = {'stroberi':r'strawberry|stroberi|berry|bery', 'pisang':'pisang',
           'mangga':'mangga', 'gula':'gulaku|gula', 'ongkir':r'ongkir|cngkur|delivery|ongkur'}


def key(text):
    value = text.lower().strip()
    return next((name for name,pattern in ALIASES.items() if re.search(pattern,value)),value)


def money(text):
    value = re.sub(r'^(?:-?rp|idr)\s*','',text.strip(),flags=re.I)
    if not re.fullmatch(r'\d+(?:[.,]\d{3})*(?:[.,]00)?',value):
        return None
    return int(re.sub(r'\D','',re.sub(r'[.,]00$','',value)))


def read_date(rows):
    for _,_,_,text,_ in rows:
        match = re.search(r'(\d{2})[\s/-]*([A-Za-z]{3}|\d{2})[\s/-]*(20\d{2})',text)
        if match:
            try:
                return datetime.strptime('-'.join(match.groups()),
                    '%d-%b-%Y' if match[2].isalpha() else '%d-%m-%Y').date().isoformat()
            except ValueError:
                pass
    return ''


def grouped(rows):
    group = []
    for cell in sorted(rows,key=lambda c:c[1]):
        if group and cell[1]-group[0][1] > max(4,min(cell[2],group[0][2])*.52):
            yield sorted(group)
            group = []
        group.append(cell)
    if group:
        yield sorted(group)


def document_kind(rows):
    text = re.sub('[^a-z0-9]', '', ' '.join(row[3] for row in rows).lower())
    payment = any(k in text for k in (
        'transfersuccessful','transferberhasil','beneficiaryaccount','transferamount',
        'rincianpembayaran','pembayaranberhasil','transaksiberhasil','buktitransfer'))
    shopping = any(k in text for k in ('subtotalproduk','subtotalpengiriman','totalbelanja'))
    if payment and shopping:
        return 'mixed'
    if payment:
        return 'proof'
    if shopping or len({key(row[3]) for row in rows} & ALIASES.keys()) >= 2:
        return 'receipt'
    return 'unknown'


def classify(documents):
    kinds = [document_kind(rows) for rows in documents]
    if len(kinds)==1:
        return None if kinds[0] in ('proof','mixed') else 0
    if 'mixed' in kinds or kinds[0]==kinds[1]:
        return None
    return 1-kinds.index('proof') if 'proof' in kinds else kinds.index('receipt')


def bery_amounts(total, paid, lines, warnings):
    """Only expand shorthand when the independent proof corroborates it."""
    if not paid or (total is not None and (total <= 0 or paid not in (total, total*1000))):
        warnings.append('Ribuan Mas Bery belum bisa diverifikasi. Cek total nota dan bukti bayar.')
        return total
    amounts = [row['amount'] for row in lines]
    changed = total is not None and paid != total
    if total is None:
        warnings.append('Total nota tidak terbaca. Periksa jumlah baris dengan bukti bayar.')
        if not amounts or not all(a and a > 0 for a in amounts):
            return None
    if amounts and all(a and a > 0 for a in amounts) and sum(amounts) != paid:
        expanded = [a*1000 if a <= paid//1000 else a for a in amounts]
        if sum(expanded) == paid:
            for row, amount in zip(lines, expanded):
                row['amount'] = amount
            changed = True
        else:
            warnings.append('Rincian belum cocok dengan transfer. Cek setiap nominal dalam rupiah.')
            if total is None:
                return None
    if changed:
        warnings.append('Mas Bery · Nominal singkat dikonversi dari ribuan berdasarkan bukti bayar. Cek rincian.')
    return paid


def parse(rows,proof,ingredients,bery=False):
    warnings = []
    paid = next((money(t) for _,_,_,t,_ in proof if re.match(r'^(IDR|-?Rp)',t,re.I) and money(t)),None)
    if proof and not paid:
        warnings.append('Nominal bukti bayar belum terbaca. Cocokkan dengan foto.')
    lines = []
    def add(name,amount,qty=None,unit='',confidence=1):
        matches = [i for i in ingredients if key(i.name)==key(name)]
        ingredient = matches[0] if len(matches)==1 else None
        if qty and ingredient:
            target = ingredient.unit.lower().strip()
            if unit=='kg' and target in ('g','gr','gram'):
                qty *= 1000
            elif unit=='liter' and target=='ml':
                qty *= 1000
            elif unit != target:
                qty = None
        lines.append(dict(name=name,amount=amount,category='delivery' if key(name)=='ongkir' else
            'stock' if ingredient or key(name) in ALIASES else '',
            ingredient=ingredient.pk if ingredient else '',qty=str(qty) if qty else '',
            confidence=confidence))

    texts = [r[3] for r in rows]
    total = None
    for group in grouped(rows):
        line = ' '.join(c[3] for c in group)
        if re.search(r'(?<!sub)total',line,re.I) and 'subtotal' not in line.lower().replace(' ',''):
            match = re.search(r'([\d.,]+)\s*$',line)
            if match:
                total = money(match[1])
    packs = [t for t in texts if re.search(r'\d+\s*kg\b',t,re.I)]
    counts = [int(t[1:]) for t in texts if re.fullmatch(r'[x×]\d+',t,re.I)]
    if len(packs)==len(counts)==1 and total and any('subtotalproduk' in t.lower().replace(' ','') for t in texts):
        size = re.search(r'(\d+(?:[.,]\d+)?)\s*kg',packs[0],re.I)
        qty = Decimal(size[1].replace(',','.'))*counts[0]
        add(key(packs[0]).capitalize(),total,qty,'kg')
        warnings.append('Draf satu produk memakai total akhir setelah diskon dan biaya. Cek jumlah produk dan pisahkan ongkir bila ada.')
    else:
        standalone = []
        for group in grouped(rows):
            if len(group)==1:
                value = money(group[0][3])
                if value:
                    standalone.append(value)
                continue
            amount = money(group[-1][3])
            label = ' '.join(c[3] for c in group[:-1])
            if not amount or not re.search('[a-z]',label,re.I) or re.search('total|tunai|kembali|diskon|voucher',label,re.I):
                continue
            name = key(label)
            weight = re.search(r'(\d+(?:[.,]\d+)?)\s*(kg|gram|ml|liter|pcs)\b',label,re.I)
            number = re.match(r'^\s*(\d+(?:[.,]\d+)?)\b',label) if name in ('pisang','stroberi','mangga') else None
            qty = Decimal((weight or number)[1].replace(',','.')) if weight or number else None
            add(name.capitalize(),amount,qty,weight[2].lower() if weight else 'kg',group[-1][4])
            if number and not weight:
                warnings.append('Jumlah buah tanpa satuan diasumsikan kg. Cek berat sebelum menyimpan.')
        if not total and standalone:
            total = standalone[-1]
        if total and total < 1000 and not paid:
            warnings.append('Cek apakah angka ditulis dalam ribuan. Isi nominal penuh dalam rupiah.')
        if bery:
            total = bery_amounts(total,paid,lines,warnings)
        doubtful = [l for l in lines if l['confidence'] < .93]
        if total and paid==total and len(doubtful)==1 and len(lines)>1:
            candidate = doubtful[0]
            remainder = total-sum(l['amount'] for l in lines if l is not candidate)
            if remainder>0 and remainder!=candidate['amount']:
                candidate['suggestion'] = remainder
                warnings.append(f"Periksa {candidate['name']}. OCR membaca {candidate['amount']}. Sisa dari total adalah {remainder}. Koreksi bila sesuai foto.")
    return dict(lines=lines,total=total,paid=paid,date=read_date(rows),paid_on=read_date(proof),
                warnings=list(dict.fromkeys(warnings)),name='Belanja '+', '.join(l['name'] for l in lines)[:125])
