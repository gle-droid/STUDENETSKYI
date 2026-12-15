{
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

const SERVICES = [
  { id: 'mount', name: 'Шиномонтаж' },
  { id: 'balance', name: 'Балансування' },
  { id: 'patch', name: 'Ремонт проколів' },
  { id: 'rim', name: 'Правка дисків' },
  { id: 'store', name: 'Сезонне зберігання шин' }
];
const CARS = ['Toyota','Volkswagen','Skoda','Renault','Hyundai','Kia','Nissan','Ford','Chevrolet','Mazda','Honda','Mitsubishi','Peugeot','Opel','BMW','Mercedes-Benz','Audi','Lexus','Daewoo','ЗАЗ','Lada','Tesla','Subaru','Citroën','Volvo'];
const RADII = Array.from({ length: 10 }, (_, i) => 'R' + (13 + i));
const HOURS = Array.from({ length: 10 }, (_, i) => `${8 + i}:00`);
const DOW = ['нд','пн','вт','ср','чт','пт','сб'];
const MON = ['січ','лют','бер','кві','тра','чер','лип','сер','вер','жов','лис','гру'];

$('#services-list').innerHTML = SERVICES.map(s =>
  `<li><button type="button" data-book="${s.id}"><span class="n">${s.name}</span><span class="go">Записатися</span></button></li>`).join('');
$('#cars').innerHTML = CARS.map(c => `<option value="${c}">`).join('');
$('#f-service').innerHTML = SERVICES.map(s => `<option value="${s.id}">${s.name}</option>`).join('') + '<option value="other">Інше</option>';
$('#radii').innerHTML = RADII.map((r, i) => `<label class="opt"><input type="radio" name="radius" value="${r}"${i === 3 ? ' checked' : ''}><span>${r}</span></label>`).join('');

/* Kyiv time */
const kyivNow = () => {
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Kyiv', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', hourCycle: 'h23' }).formatToParts(new Date()).map(x => [x.type, x.value]));
  return { y: +p.year, m: +p.month - 1, d: +p.day, h: +p.hour };
};
$('#year').textContent = kyivNow().y;

/* dates & slots */
const days = [];
{
  const n = kyivNow();
  const start = n.h >= 17 ? 1 : 0;
  for (let i = start; i < start + 14; i++) {
    const d = new Date(Date.UTC(n.y, n.m, n.d + i, 12));
    days.push({ key: d.toISOString().slice(0, 10), dow: d.getUTCDay(), day: d.getUTCDate(), mon: d.getUTCMonth(), today: i === 0, tomorrow: i === 1 });
  }
}
$('#days').innerHTML = days.map((d, i) => `
  <label class="opt"><input type="radio" name="date" value="${d.key}"${i === 0 ? ' checked' : ''}>
  <span><small>${d.today ? 'сьогодні' : d.tomorrow ? 'завтра' : DOW[d.dow]}</small><b>${d.day}</b><small>${MON[d.mon]}</small></span></label>`).join('');

/* demo: a few slots look taken, stable per date */
const busy = (key, idx) => { let h = 0; for (const c of key + idx) h = (h * 31 + c.charCodeAt(0)) >>> 0; return h % 4 === 0; };
const renderSlots = () => {
  const key = $('input[name=date]:checked').value;
  const isToday = days[0].today && key === days[0].key;
  const nowH = kyivNow().h;
  $('#slots').innerHTML = HOURS.map((t, i) => {
    const off = (isToday && 8 + i <= nowH) || busy(key, i);
    return `<label class="opt"><input type="radio" name="time" value="${t}"${off ? ' disabled' : ''}><span>${t}</span></label>`;
  }).join('') + '<label class="opt opt-wide"><input type="radio" name="time" value="інший час (за домовленістю)"><span>Інший час — за домовленістю</span></label>';
};
$('#days').addEventListener('change', () => { renderSlots(); $('#slots').closest('.f').classList.remove('bad'); });
$('#slots').addEventListener('change', () => $('#slots').closest('.f').classList.remove('bad'));
renderSlots();

/* phone mask */
const phone = $('#f-phone');
const fmt = v => {
  let d = v.replace(/\D/g, '');
  if (d.startsWith('380')) d = d.slice(3); else if (d.startsWith('80')) d = d.slice(2); else if (d.startsWith('0')) d = d.slice(1);
  d = d.slice(0, 9);
  const parts = [d.slice(0, 2), d.slice(2, 5), d.slice(5, 7), d.slice(7, 9)].filter(Boolean);
  return d ? '+380 ' + parts.join(' ') : '';
};
phone.addEventListener('input', () => { phone.value = fmt(phone.value); phone.closest('.f').classList.remove('bad'); });
phone.addEventListener('focus', () => { if (!phone.value) phone.value = '+380 '; });
phone.addEventListener('blur', () => { if (phone.value.trim() === '+380') phone.value = ''; });
$('#f-name').addEventListener('input', e => e.target.closest('.f').classList.remove('bad'));

/* demo toast */
const toastEl = $('#toast');
let toastT;
const toast = msg => { toastEl.textContent = msg; toastEl.classList.add('show'); clearTimeout(toastT); toastT = setTimeout(() => toastEl.classList.remove('show'), 2400); };

/* modal */
const modal = $('#modal'), form = $('#form'), done = $('#done');
let opener = null;
const openModal = (svc, btn) => {
  opener = btn;
  form.hidden = false; done.hidden = true;
  if (svc && SERVICES.some(s => s.id === svc)) $('#f-service').value = svc;
  modal.showModal();
  document.documentElement.style.overflow = 'hidden';
  setTimeout(() => $('#f-name').focus({ preventScroll: true }), 60);
};
const closeModal = () => {
  if (!modal.open) return;
  const finish = () => { modal.classList.remove('closing'); modal.close(); };
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) finish();
  else { modal.classList.add('closing'); setTimeout(finish, 170); }
};
modal.addEventListener('close', () => {
  document.documentElement.style.overflow = '';
  if (!done.hidden) { form.reset(); renderSlots(); }
  opener?.focus?.();
});
modal.addEventListener('cancel', e => { e.preventDefault(); closeModal(); });
modal.addEventListener('click', e => { if (e.target === modal) closeModal(); });
document.addEventListener('click', e => {
  const b = e.target.closest('[data-book]');
  if (b) { e.preventDefault(); openModal(b.dataset.book, b); return; }
  if (e.target.closest('[data-close]')) closeModal();
  if (e.target.closest('[data-placeholder]')) { e.preventDefault(); toast('Демо: месенджери вимкнені'); }
  if (e.target.closest('[data-demo-call]')) { e.preventDefault(); toast('Демо: дзвінки вимкнені'); }
});

form.addEventListener('submit', e => {
  e.preventDefault();
  const name = $('#f-name'), digits = phone.value.replace(/\D/g, ''), time = $('input[name=time]:checked');
  const checks = [
    [name.closest('.f'), name.value.trim().length >= 2],
    [phone.closest('.f'), digits.length === 12],
    [$('#slots').closest('.f'), !!time]
  ];
  checks.forEach(([el, ok]) => el.classList.toggle('bad', !ok));
  const firstBad = checks.find(([, ok]) => !ok);
  if (firstBad) { (firstBad[0].querySelector('input:not(:disabled)') || firstBad[0]).focus(); return; }

  const d = days.find(x => x.key === $('input[name=date]:checked').value);
  const svc = $('#f-service').selectedOptions[0].textContent;
  const r = $('input[name=radius]:checked')?.value || '';
  $('#done-sum').textContent = `${svc} · ${r} · ${d.day} ${MON[d.mon]}, ${time.value}`;
  form.hidden = true; done.hidden = false;
  $('.m-box').scrollTop = 0;
  done.querySelectorAll('.d-ring,.d-check').forEach(el => { el.style.animation = 'none'; el.getBoundingClientRect(); el.style.animation = ''; });
  $('#done-title').focus({ preventScroll: true });
});

/* mobile dock appears once the hero button scrolls away */
const dock = $('#dock');
const dockObs = new IntersectionObserver(([en]) => dock.classList.toggle('show', !en.isIntersecting));
dockObs.observe($('#hero-book'));
}
