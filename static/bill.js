(() => {
const byId = id => document.getElementById(id);
const form = byId('bill'), fields = form.elements, lines = byId('lines');
const source = byId('source'), draft = byId('draft'), status = byId('status');
const ingredients = JSON.parse(byId('ingredients').textContent);
const money = n => 'Rp ' + n.toLocaleString('id-ID',{maximumFractionDigits:4});
let proof, busy = false;
let receiptIndex=null, drafts=null, urls=[];
const feedback=byId('feedback'), progress=byId('progress');
function notify(message,state=''){
  feedback.hidden=false;
  feedback.className=state;
  status.textContent=message;
  progress.hidden=!!state;
}
function scanPhotos(body){
  return new Promise((resolve,reject)=>{
    const xhr=new XMLHttpRequest();
    xhr.open('POST',location.href);
    xhr.responseType='json';
    xhr.timeout=120000;
    xhr.upload.onprogress=e=>{
      if(e.lengthComputable)progress.value=100*e.loaded/e.total;
    };
    xhr.upload.onload=()=>{
      progress.removeAttribute('value');
      notify('✓ Foto terkirim · Sedang membaca barang, berat dan nominal…');
    };
    xhr.onerror=xhr.ontimeout=xhr.onabort=()=>reject(new Error('Koneksi terputus atau waktu habis. Foto tetap dipilih.'));
    xhr.onload=()=>xhr.status===200 && xhr.response?.drafts ?
      resolve(xhr.response):reject(new Error(xhr.response?.error||'Scan gagal. Periksa sesi login atau isi sendiri.'));
    xhr.send(body);
  });
}

let autoTitle=false;
function titleFromRows(){
  if(!autoTitle)return;
  const items=[...lines.children].filter(c=>c.querySelector('.category').value!=='delivery');
  const stock=items.filter(c=>c.querySelector('.category').value==='stock');
  const names=[...new Set((stock.length?stock:items).map(c=>{
    const item=ingredients.find(i=>String(i.pk)===c.querySelector('.ingredient').value);
    return item?.name||c.querySelector('.name').value.trim();
  }).filter(Boolean))];
  const fruit=names.length>1 && names.every(n=>/pisang|mangga|stroberi|strawberry|berry|bery/i.test(n));
  const label=fruit?'Buah-buahan':names.join(', ')||'Belanja';
  const [y,m,d]=fields.date.value.split('-');
  const months='Jan Feb Mar Apr Mei Jun Jul Agu Sep Okt Nov Des'.split(' ');
  fields.name.value=label.slice(0,125)+(d?' '+Number(d)+' '+months[Number(m)-1]+' '+y.slice(-2):'');
}
fields.name.oninput=()=>{autoTitle=false};

async function send(action, rows) {
  const body = new FormData(form);
  if(!fields.photos.files.length)body.delete('photos');
  body.set('action',action);
  if(action==='approve') body.set('receipt_index',receiptIndex);
  if (rows) body.set('lines',JSON.stringify(rows));
  busy = true;
  form.inert = action!=='scan';
  try {
    if(action==='scan')return await scanPhotos(body);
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
    const weight=Number(card.dataset.kg);
    const size=item ? Number(qty.value) : weight;
    const unit=!item||grams?'kg':item.unit;
    const rate=size>0 ? size.toLocaleString('id-ID',{maximumFractionDigits:7})+' '+unit+
      (amount>0?' · '+money(amount/size)+' / '+unit:'') : '';
    get('rate').textContent=item ? rate||'Periksa jumlah bahan di nota.' :
      category==='delivery' ? 'Biaya pengiriman terpisah dari HPP.' :
      (rate?rate+' · ':'')+(stock?'Belum terhubung ke HPP.':'');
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
  card.dataset.kg=row.weight_kg||'';
  get('ingredient').onchange=()=>{
    const target=options.find(i=>String(i.pk)===get('ingredient').value);
    get('qty').value=target && /^(g|gr|gram|kg|kilogram)$/i.test(target.unit.trim())?card.dataset.kg:'';
    changed();
  };
  get('qty').oninput=()=>{
    const target=options.find(i=>String(i.pk)===get('ingredient').value);
    card.dataset.kg=target && /^(g|gr|gram|kg|kilogram)$/i.test(target.unit.trim())?get('qty').value:'';
  };
  get('remove').onclick=()=>{card.remove();changed()};
  if(row.suggestion) {
    const button=get('suggest');
    button.hidden=false;
    button.textContent='Pakai '+money(row.suggestion)+' sesuai selisih';
    button.onclick=()=>{get('price').value=row.suggestion;button.hidden=true;changed()};
  }
  lines.append(card);
}
function changed(){fields.checked.checked=false;byId('error').textContent='';update();titleFromRows()}
draft.oninput=e=>{if(e.target!==fields.checked)changed()};
byId('add').onclick=()=>{add();changed();lines.lastChild.querySelector('.name').focus()};
byId('same').onclick=()=>{fields.date.value=fields.paid_on.value;changed()};
byId('restart').onclick=()=>{
  if(confirm('Buang draf ini dan pilih ulang foto atau cabang?')){
    source.hidden=false;draft.hidden=byId('assignment').hidden=true;
    fields.photos.required=true;
    selectFiles([]);
    urls.forEach(url=>URL.revokeObjectURL(url));
  }
};
function view(index){
  const dialog=byId('viewer');
  dialog.querySelector('img').src=urls[index];
  dialog.showModal();
}
for(const button of form.querySelectorAll('[data-view]')) button.onclick=()=>
  view(button.dataset.view==='receipt'?receiptIndex:1-receiptIndex);
byId('swap').onclick=()=>{
  if(!drafts || confirm('Tukar foto dan isi ulang draf? Koreksi sebelumnya akan diganti.'))
    assign(1-receiptIndex,!drafts);
};
async function start(auto) {
  if(busy || !fields.branch.reportValidity() || !fields.photos.reportValidity())return;
  const files=[...fields.photos.files];
  if(files.length>2 || files.some(f=>f.size>3*1024*1024)){
    notify('Pilih maksimal dua foto, masing-masing maksimal 3 MB.','failed');
    return;
  }
  proof=files.length===2;
  try {
    source.hidden=true;
    if(auto){
      progress.value=0;
      notify('Mengunggah '+files.length+' foto…');
      feedback.scrollIntoView({block:'start'});
    }
    const result=auto ? await send('scan') : {receipt_index:proof?null:0};
    drafts=result.drafts;
    urls=files.map(file=>URL.createObjectURL(file));
    byId('branch-title').textContent=fields.branch.selectedOptions[0].text;
    byId('assignment').hidden=false;
    assign(result.receipt_index);
  }catch(e){
    source.hidden=false;
    byId('scan').hidden=byId('manual').hidden=false;
    byId('scan').textContent='Coba scan lagi';
    notify(e.message,'failed');
    feedback.scrollIntoView({block:'center'});
  }
}
function assign(index,preserve=false){
    receiptIndex=index;
    const undecided=index===null;
    byId('assignment-help').textContent=undecided ?
      (proof?'Ketuk foto nota belanja. Foto lainnya akan menjadi bukti bayar.':'Foto ini terlihat seperti bukti bayar. Ganti foto atau konfirmasi jika ini nota.') :
      'Periksa label foto. Ketuk untuk memperbesar.';
    byId('swap').hidden=!proof || undecided;
    byId('photo-list').replaceChildren();
    urls.forEach((url,i)=>{
      const button=document.createElement('button'), img=new Image();
      img.src=url;img.alt='Foto '+(i+1);button.type='button';
      button.append(img,undecided?'Pilih sebagai nota':i===index?'Nota belanja':'Bukti bayar');
      button.onclick=()=>undecided?assign(i):view(i);
      byId('photo-list').append(button);
    });
    if(undecided){notify('Pilih foto nota untuk membuka draf.','review');return}
    if(preserve){changed();return}
    const auto=!!drafts, data=auto?drafts[index]:{};
    for(const k of ['date','name','total','paid','paid_on']) fields[k].value=data[k]||'';
    for(const k of ['paid','paid_on']){
      fields[k].required=proof;
      fields[k].closest('label').hidden=!proof;
    }
    byId('same').hidden=form.querySelector('[data-view=proof]').hidden=!proof;
    byId('branch-title').textContent=fields.branch.selectedOptions[0].text;
    const warnings=[...(data.warnings||[])];
    if(auto&&!data.date)warnings.push('Tanggal belanja belum terbaca. Cek nota sebelum memakai tanggal pembayaran.');
    if(auto&&!data.lines.length)warnings.push('Barang belum terbaca. Tambahkan baris manual atau coba foto lain.');
    byId('warnings').replaceChildren();
    byId('notes').hidden=!warnings.length;
    byId('notes').open=false;
    byId('note-count').textContent=warnings.length;
    for(const warning of warnings){
      const p=document.createElement('p');p.className='notice';p.textContent=warning;byId('warnings').append(p);
    }
    lines.replaceChildren();
    (data.lines?.length?data.lines:[{}]).forEach(add);
    source.hidden=true;draft.hidden=false;
    autoTitle=data!==edit;
    if(auto&&data!==edit)notify(data.lines.length?'✓ Draf siap · Cek rincian sebelum menyimpan.':'Foto terbaca sebagian · Isi barang yang belum terbaca.',data.lines.length?'done':'review');
    else feedback.hidden=true;
    changed();
}
let chosen=[];
function selectFiles(files){
  chosen=files.length===1 && chosen.length===1 ? [...chosen,...files] : files;
  const list=new DataTransfer();
  chosen.forEach(file=>list.items.add(file));
  fields.photos.files=list.files;
  byId('clearfiles').hidden=!chosen.length;
  feedback.hidden=true;
  fields.reader.onchange();
  byId('picker').textContent=chosen.length===1?'1 foto · ＋ Tambah foto kedua':chosen.length?chosen.length+' foto · Ganti':'＋ Pilih atau seret foto';
  byId('scan').textContent=chosen.length===1?'Baca nota saja':'Baca & isi otomatis';
  feedback.hidden=true;
  if(chosen.length>=2 || (chosen.length===1 && byId('single').checked)) start(fields.reader.value!=='manual');
  else if(chosen.length) notify('✓ Foto pertama dipilih · Tambahkan foto kedua atau centang Hanya nota.','review');
}
byId('single').onchange=e=>{if(e.target.checked&&chosen.length===1)start(fields.reader.value!=='manual')};
fields.photos.onchange=()=>selectFiles([...fields.photos.files]);
byId('camera').onchange=e=>{selectFiles([...e.target.files]);e.target.value=''};
byId('snap').onclick=()=>byId('camera').click();
byId('clearfiles').onclick=()=>selectFiles([]);
fields.branch.onchange=()=>{
  byId('noPhoto').href='/finance/?new=manual&branch='+fields.branch.value;
  const n=ingredients.filter(i=>!i.store_id||String(i.store_id)===fields.branch.value).length;
  byId('catalog-note').textContent=n?n+' bahan tersedia untuk HPP.':'Belum ada bahan HPP. Tambahkan bahan di Stock atau pilih cabang lain.';
};
fields.branch.onchange();
fields.reader.onchange=()=>{
  const retry=chosen.length && !feedback.hidden && feedback.className==='failed';
  byId('scan').hidden=!retry||fields.reader.value==='manual';
  byId('manual').hidden=!retry;
  byId('noPhoto').hidden=!!chosen.length;
};
const edit=JSON.parse(byId('edit-data').textContent);
if(edit){
  fields.photos.required=false;
  urls=edit.urls;proof=urls.length===2;drafts=[edit,edit];
  byId('assignment').hidden=false;
  byId('branch-title').textContent=fields.branch.selectedOptions[0].text;
  assign(0);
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
