const el = id => document.getElementById(id);
const catalog = new Map();
let category = '';
let cart = {};
let quoteRequest = 0;
try { cart = JSON.parse(localStorage.getItem('fansy-cart') || '{}'); } catch { /* Empty cart if storage is unavailable. */ }
const price = amount => new Intl.NumberFormat('fr-MA').format(amount) + ' DH';
const normalize = text => text.normalize('NFD').replace(/[\u0300-\u036f]/g,'').toLowerCase();

async function api(path, options) {
  const response = await fetch('/api/store/' + path, options);
  const result = await response.json();
  if (!response.ok) throw new Error(typeof result.detail === 'string' ? result.detail : 'Service momentanément indisponible.');
  return result;
}

function make(tag, className, label) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (label) node.textContent = label;
  return node;
}

function productImage(item, alt, extraClass = '') {
  const image = make('img', 'product-image ' + extraClass);
  image.src = item.image;
  image.alt = alt;
  image.width = 384;
  image.height = 288;
  image.loading = 'lazy';
  return image;
}

function prices(item) {
  const box = make('div', 'prices');
  box.append(make('strong', 'price', price(item.price)));
  if (item.reference_price > item.price) box.append(make('del', '', price(item.reference_price)));
  return box;
}

function cover(item) {
  const button = make('button', 'cover');
  button.type = 'button';
  button.setAttribute('aria-label','Voir ' + item.name);
  button.onclick = () => details(item.id);
  button.append(productImage(item, ''));
  if (item.reference_price > item.price) {
    const discount = Math.round(100 * (1 - item.price / item.reference_price));
    button.append(make('span', 'discount', '−' + discount + ' %'));
  }
  return button;
}

function drawProducts() {
  const query = normalize(el('search').value.trim());
  const items = [...catalog.values()].filter(item => (!category || item.category === category ||
    (category === 'promotions' && item.reference_price > item.price)) &&
    normalize([item.name,item.category,item.format,item.description].join(' ')).includes(query));
  if (el('sort').value === 'price') items.sort((a,b) => a.price - b.price);
  if (el('sort').value === 'name') items.sort((a,b) => a.name.localeCompare(b.name,'fr-MA'));
  el('catalogue-status').textContent = items.length ? items.length + (items.length === 1 ? ' produit' : ' produits') : 'Aucun produit trouvé.';
  el('products').replaceChildren(...items.map(item => {
    const card = make('article','product');
    const body = make('div','product-body');
    const foot = make('div','product-foot');
    const add = make('button','add','Ajouter au panier');
    add.onclick = () => {addItem(item.id);add.textContent = 'Ajouté';setTimeout(()=>{add.textContent='Ajouter au panier';},900);};
    foot.append(prices(item),add);
    body.append(make('small','',item.category),make('h3','',item.name),make('p','',item.format),foot);
    card.append(cover(item),body);
    return card;
  }));
}

function save() {
  try {localStorage.setItem('fansy-cart',JSON.stringify(cart));} catch { /* Cart remains usable in memory. */ }
  el('cart-count').textContent = Object.values(cart).reduce((sum,value)=>sum+value,0);
}

function addItem(id) {
  cart[id] = Math.min(10,(cart[id]||0)+1);
  save();
}

async function details(id) {
  const dialog = el('product-dialog');
  const body = el('product-details');
  const loading = make('h2','','Chargement…');
  loading.id = 'product-title';
  body.replaceChildren(loading);
  if (!dialog.open) dialog.showModal();
  try {
    const item = await api('products/'+encodeURIComponent(id));
    const heading = make('h2','',item.name);
    heading.id='product-title';
    const foot = make('div','detail-footer');
    const add = make('button','add','Ajouter au panier');
    add.onclick = () => {addItem(id);dialog.close();};
    foot.append(prices(item),add);
    body.replaceChildren(productImage(item, item.name, 'detail-image'),heading,
      make('p','tag',item.category+' · '+item.format),make('p','detail-copy',item.description),foot);
  } catch (error) {loading.textContent = error.message;}
}

async function drawCart() {
  const id = ++quoteRequest;
  const lines = Object.entries(cart).filter(([key])=>catalog.has(key)).map(([key,quantity])=>({id:key,quantity}));
  el('cart-lines').replaceChildren(...lines.map(line=>{
    const row = make('div','cart-line');
    const remove = make('button','','Retirer');
    remove.onclick=()=>{delete cart[line.id];save();drawCart();};
    row.append(make('b','',catalog.get(line.id).name),make('span','','×'+line.quantity),remove);
    return row;
  }));
  el('cart-total').textContent = lines.length ? '…' : '0 DH';
  el('cart-note').textContent = lines.length ? 'Panier de démonstration. Aucun paiement.' : 'Votre panier est vide.';
  if (!lines.length) return;
  try {
    const quote = await api('quote',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({lines})});
    if (id===quoteRequest) el('cart-total').textContent = price(quote.total);
  } catch(error) {if (id===quoteRequest) el('cart-note').textContent=error.message;}
}
el('search').addEventListener('input',drawProducts);
el('search-form').addEventListener('submit',event=>{event.preventDefault();drawProducts();el('catalogue').scrollIntoView();});
el('sort').addEventListener('change',drawProducts);
function selectCategory(value) {
  category = value;
  el('categories').querySelectorAll('button').forEach(item=>item.setAttribute('aria-pressed',String(item.dataset.category===value)));
  drawProducts();
}
el('categories').addEventListener('click',event=>{
  const button = event.target.closest('button[data-category]');
  if (button) selectCategory(button.dataset.category);
});
function showCollection(value) {
  el('search').value = '';
  selectCategory(value);
  el('catalogue').scrollIntoView();
}
el('show-offers').onclick = () => showCollection('promotions');
for (const button of document.querySelectorAll('[data-collection]')) {
  button.addEventListener('click', () => showCollection(button.dataset.collection));
}
for (const dialog of document.querySelectorAll('dialog')) {
  dialog.addEventListener('click', event => { if (event.target === dialog) dialog.close(); });
}
el('open-cart').onclick=()=>{el('cart-dialog').showModal();drawCart();};
api('catalog').then(data=>{
  data.items.forEach(item=>catalog.set(item.id,item));
  cart=Object.fromEntries(Object.entries(cart).filter(([id,quantity])=>catalog.has(id)&&Number.isInteger(quantity)&&quantity>0&&quantity<=10));
  save();
  drawProducts();
}).catch(error=>{el('catalogue-status').textContent=error.message;});
