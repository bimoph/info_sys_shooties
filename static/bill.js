(() => {
const byId = id => document.getElementById(id);
const form = byId('bill'), fields = form.elements, lines = byId('lines');
const source = byId('source'), draft = byId('draft'), status = byId('status');
const ingredients = JSON.parse(byId('ingredients').textContent);
const money = n => 'Rp ' + n.toLocaleString('id-ID',{maximumFractionDigits:4});
let proof, busy = false;

async function send(action, rows) {
  const body = new FormData(form);
  body.set('action',action);
  if (rows) body.set('lines',JSON.stringify(rows));
  busy = true;
  form.inert = true;
  try {
    const response = await fetch(location.href,{method:'POST',body});
    if (!response.headers.get('content-type')?.includes('application/json'))
      throw new Error('Periksa koneksi dan sesi login. Cek Finance sebelum mencoba lagi.');
    const data = await response.json();
    if (!response.ok) throw new Error(data.error);
    return data;
  } finally {busy=false; form.inert=false;}
}

function update() {
  const rows = [...lines.children].map((card,index)=>{
    const get = cls=>card.querySelector('.'+cls);
    get('number').textContent='Baris '+(index+1);
    const category=get('category').value, stock=category==='stock';
    const select=get('ingredient'), qty=get('qty');
    const item=stock && ingredients.find(i=>String(i.pk)===select.value);
    select.required=stock;
    select.disabled=select.closest('label').hidden=!stock;
    qty.required=!!item;
    qty.disabled=qty.closest('label').hidden=!item;
    const grams=item && ['g','gr','gram'].includes(item.unit.toLowerCase().trim());
    get('unit').textContent=item ? '('+(grams?'kg':item.unit)+')' : '';
    const amount=Number(get('price').value);
    const quantity=item && qty.value ? (grams ? Number((Number(qty.value)*1000).toPrecision(15)) : Number(qty.value)) : '';
    get('rate').textContent=item ? (quantity>0 ? quantity.toLocaleString('id-ID',{maximumFractionDigits:4})+' '+item.unit+' · '+money(amount/quantity)+' / '+item.unit : 'Periksa jumlah bahan di nota.') :
      category==='delivery' ? 'Biaya pengiriman terpisah dari HPP.' : '';
    qty.classList.toggle('incomplete',!!item && !quantity);
    return {name:get('name').value,category,amount,ingredient:item?.pk||'',unit:item?.unit||'',qty:quantity};
  });
  const sum=rows.reduce((a,r)=>a+r.amount,0), total=Number(fields.total.value);
  byId('sum').textContent=money(sum);
  const problem=!rows.length?'Tambahkan minimal satu baris.':!total?'Isi total nota.':
    total!==sum?'Selisih dengan nota '+money(Math.abs(total-sum))+'. Periksa nominal tiap baris.':
    proof && Number(fields.paid.value)!==total?'Nominal bukti bayar belum cocok.':'';
  byId('difference').textContent=problem || 'Total cocok.';
  byId('difference').classList.toggle('mismatch',!!problem);
  return {rows,problem};
}

function add(row={}) {
  const card=byId('line').content.firstElementChild.cloneNode(true);
  const get=cls=>card.querySelector('.'+cls);
  const options=ingredients.filter(i=>!i.store_id || String(i.store_id)===fields.branch.value);
  for(const i of options) get('ingredient').add(new Option(i.name+' · '+i.unit,i.pk));
  get('name').value=row.name||'';
  get('category').value=row.category||'';
  get('price').value=row.amount||'';
  get('ingredient').value=row.ingredient||'';
  const match=options.find(i=>i.pk===row.ingredient);
  if(match && row.qty) get('qty').value=['g','gr','gram'].includes(match.unit.toLowerCase().trim()) ? Number(row.qty)/1000 : row.qty;
  get('ingredient').onchange=()=>{get('qty').value='';update()};
  get('remove').onclick=()=>{card.remove();changed()};
  if(row.suggestion) {
    const button=get('suggest');
    button.hidden=false;
    button.textContent='Pakai '+money(row.suggestion)+' sesuai selisih';
    button.onclick=()=>{get('price').value=row.suggestion;button.hidden=true;changed()};
  }
  lines.append(card);
}
function changed(){fields.checked.checked=false;byId('error').textContent='';update()}
draft.oninput=e=>{if(e.target!==fields.checked)changed()};
byId('add').onclick=()=>{add();changed();lines.lastChild.querySelector('.name').focus()};
byId('same').onclick=()=>{fields.date.value=fields.paid_on.value;changed()};
byId('restart').onclick=()=>{
  if(confirm('Buang draf ini dan pilih ulang foto atau cabang?')){
    source.hidden=false;draft.hidden=true;fields.advanced.checked=false;
  }
};
for(const button of form.querySelectorAll('[data-view]')) button.onclick=()=>{
  const dialog=byId('viewer'),url=URL.createObjectURL(fields[button.dataset.view].files[0]);
  dialog.querySelector('img').src=url;
  dialog.onclose=()=>URL.revokeObjectURL(url);
  dialog.showModal();
};
async function start(auto) {
  if(busy || !fields.branch.reportValidity() || !fields.receipt.reportValidity())return;
  proof=!!fields.proof.files.length;
  try {
    status.textContent=auto?'Membaca foto di server Shooties…':'';
    const data=auto ? await send('scan') : {};
    for(const k of ['date','name','total','paid','paid_on']) fields[k].value=data[k]||'';
    for(const k of ['paid','paid_on']){
      fields[k].required=proof;
      fields[k].closest('label').hidden=!proof;
    }
    byId('same').hidden=form.querySelector('[data-view=proof]').hidden=!proof;
    byId('branch-title').textContent=fields.branch.selectedOptions[0].text;
    const warnings=data.warnings||[];
    if(auto&&!data.date)warnings.push('Tanggal belanja belum terbaca. Cek nota sebelum memakai tanggal pembayaran.');
    if(auto&&!data.lines.length)warnings.push('Barang belum terbaca. Tambahkan baris manual atau coba foto lain.');
    byId('warnings').replaceChildren();
    for(const warning of warnings){
      const p=document.createElement('p');p.className='notice';p.textContent=warning;byId('warnings').append(p);
    }
    lines.replaceChildren();
    (data.lines?.length?data.lines:[{}]).forEach(add);
    source.hidden=true;draft.hidden=false;status.textContent='';
    changed();
  }catch(e){status.textContent=e.message}
}
byId('scan').onclick=()=>start(true);
byId('manual').onclick=()=>start(false);
form.onsubmit=async e=>{
  e.preventDefault();
  if(busy||draft.hidden)return;
  const {rows,problem}=update();
  if(problem){byId('error').textContent=problem;return}
  try{
    const data=await send('approve',rows);
    location.assign(data.url);
  }catch(error){byId('error').textContent=error.message}
};
})();
