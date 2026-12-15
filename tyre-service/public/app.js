{
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];

/* ---------- content ---------- */
const ICON = {
  mount: '<circle cx="16" cy="16" r="12"/><circle cx="16" cy="16" r="5"/><path d="M16 4v4M16 24v4M4 16h4M24 16h4"/>',
  balance: '<circle cx="12" cy="18" r="8"/><circle cx="12" cy="18" r="2.5"/><path d="M22 6h7M25.5 2.5v7M24 18h6"/>',
  patch: '<path d="M6 22a10 10 0 0 1 20 0"/><path d="M4 22h24"/><path d="M14 8l4 4M18 8l-4 4"/>',
  rim: '<circle cx="16" cy="16" r="12"/><path d="M16 4v24M4 16h24M7.5 7.5l17 17M24.5 7.5l-17 17"/><circle cx="16" cy="16" r="3"/>',
  store: '<path d="M4 12l12-7 12 7v15H4z"/><circle cx="12" cy="21" r="3.5"/><circle cx="20" cy="21" r="3.5"/>'
};
const SERVICES = [
  { id: 'mount', name: 'Шиномонтаж', text: 'Зняття, демонтаж і монтаж шин, перевзування літо ↔ зима.' },
  { id: 'balance', name: 'Балансування', text: 'Балансування коліс, щоб кермо не било на швидкості.' },
  { id: 'patch', name: 'Ремонт проколів', text: 'Латка або джгут — відновимо колесо замість заміни.' },
  { id: 'rim', name: 'Правка дисків', text: 'Вирівнювання дисків після ям і ударів об бордюр.' },
  { id: 'store', name: 'Сезонне зберігання шин', text: 'Залиште комплект у нас до наступного сезону — не займає місце вдома.' }
];
const WHY = [
  { ic: '<circle cx="22" cy="22" r="17"/><path d="M22 12v10l7 4"/>', t: 'Без черг', p: 'Записуєтесь на конкретний час — авто беремо в роботу, щойно ви під’їхали.' },
  { ic: '<rect x="6" y="9" width="32" height="29" rx="3"/><path d="M6 17h32M14 5v8M30 5v8M14 25h4M22 25h4M30 25h0M14 31h4M22 31h4"/>', t: 'Щодня, без вихідних', p: 'Щодня 8:00–18:00, і в суботу, і в неділю. Потрібно раніше чи пізніше — домовимось.' },
  { ic: '<circle cx="22" cy="22" r="16"/><circle cx="22" cy="22" r="7"/><path d="M22 6v9M22 29v9"/>', t: 'R13–R22', p: 'Легкові авто, кросовери й позашляховики — від малолітражки до великого SUV.' },
  { ic: '<path d="M6 18l16-10 16 10v20H6z"/><path d="M15 38V26h14v12"/>', t: 'Все в одному місці', p: 'Перевзули, збалансували, а другий комплект залишили на зберігання.' }
];
const CARS = ['Toyota','Volkswagen','Skoda','Renault','Hyundai','Kia','Nissan','Ford','Chevrolet','Mazda','Honda','Mitsubishi','Peugeot','Opel','BMW','Mercedes-Benz','Audi','Lexus','Daewoo','ЗАЗ','Lada','Tesla','Subaru','Citroën','Volvo'];
const RADII = Array.from({ length: 10 }, (_, i) => 'R' + (13 + i));
const HOURS = Array.from({ length: 10 }, (_, i) => `${8 + i}:00`);
const DOW = ['нд','пн','вт','ср','чт','пт','сб'];
const MON = ['січ','лют','бер','кві','тра','чер','лип','сер','вер','жов','лис','гру'];

const svg = (inner, vb = '0 0 32 32') => `<svg viewBox="${vb}" aria-hidden="true">${inner}</svg>`;

$('#services-list').innerHTML = SERVICES.map(s => `
  <article class="svc rv">
    <div class="svc-ico">${svg(ICON[s.id])}</div>
    <h3>${s.name}</h3>
    <p>${s.text}</p>
    <div class="svc-foot">
      <button class="svc-link" type="button" data-book="${s.id}">Записатися <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h13M13 6l6 6-6 6"/></svg></button>
    </div>
  </article>`).join('');

$('#why-list').innerHTML = WHY.map(w => `
  <li class="rv">${svg(w.ic, '0 0 44 44')}<div><h3>${w.t}</h3><p>${w.p}</p></div></li>`).join('');

$('#cars').innerHTML = CARS.map(c => `<option value="${c}">`).join('');
$('#f-service').innerHTML = SERVICES.map(s => `<option value="${s.id}">${s.name}</option>`).join('') + '<option value="other">Інше / консультація</option>';
$('#radii').innerHTML = RADII.map((r, i) => `<label class="opt"><input type="radio" name="radius" value="${r}"${i === 3 ? ' checked' : ''}><span>${r}</span></label>`).join('');

/* ---------- Kyiv time ---------- */
const kyivNow = () => {
  const p = Object.fromEntries(new Intl.DateTimeFormat('en-GB', { timeZone: 'Europe/Kyiv', year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23' }).formatToParts(new Date()).map(x => [x.type, x.value]));
  return { y: +p.year, m: +p.month - 1, d: +p.day, h: +p.hour, min: +p.minute };
};
{
  const n = kyivNow();
  const open = n.h >= 8 && n.h < 18;
  $('#status').classList.toggle('open', open);
  $('#status-text').textContent = open ? 'Зараз відчинено · до 18:00' : 'Зараз поза графіком · в інший час — за домовленістю';
  $('#year').textContent = n.y;
}

/* ---------- dates & slots ---------- */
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
  const n = kyivNow();
  const isToday = days[0].today && key === days[0].key;
  $('#slots').innerHTML = HOURS.map((t, i) => {
    const past = isToday && 8 + i <= n.h;
    const off = past || busy(key, i);
    return `<label class="opt"><input type="radio" name="time" value="${t}"${off ? ' disabled' : ''}><span>${t}</span></label>`;
  }).join('') + '<label class="opt opt-wide"><input type="radio" name="time" value="інший час (за домовленістю)"><span>Інший час — за домовленістю</span></label>';
  const free = $$('#slots input:not(:disabled)').length - 1;
  $('#slot-hint').textContent = free ? `· вільно ${free}` : '· у графіку все зайнято';
};
$('#days').addEventListener('change', () => { renderSlots(); $('#slots').closest('.f').classList.remove('bad'); });
$('#slots').addEventListener('change', () => $('#slots').closest('.f').classList.remove('bad'));
renderSlots();

/* ---------- phone mask ---------- */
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

/* ---------- demo toast ---------- */
const toastEl = $('#toast');
let toastT;
const toast = msg => { toastEl.textContent = msg; toastEl.classList.add('show'); clearTimeout(toastT); toastT = setTimeout(() => toastEl.classList.remove('show'), 2600); };

/* ---------- modal ---------- */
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
  const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const finish = () => { modal.classList.remove('closing'); modal.close(); };
  if (reduce) finish(); else { modal.classList.add('closing'); setTimeout(finish, 190); }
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
  const ph = e.target.closest('[data-placeholder]');
  if (ph) { e.preventDefault(); toast('Демо: месенджери підключимо пізніше'); }
  if (e.target.closest('[data-demo-call]')) { e.preventDefault(); toast('Демо: дзвінки поки вимкнені. Скористайтеся кнопкою «Записатися»'); }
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
  // restart animation
  done.querySelectorAll('.d-ring,.d-check').forEach(el => { el.style.animation = 'none'; el.getBoundingClientRect(); el.style.animation = ''; });
  $('#done-title').focus({ preventScroll: true });
});

/* ---------- header, dock, tyre, reveal ---------- */
const top = $('.top'), dock = $('#dock'), tyre = $('#tyre'), heroCta = $('.hero-cta');
const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
let ticking = false;
const onScroll = () => {
  ticking = false;
  const y = scrollY;
  top.classList.toggle('scrolled', y > 8);
  if (!reduce && tyre) tyre.style.transform = `rotate(${y * 0.18}deg)`;
};
addEventListener('scroll', () => { if (!ticking) { ticking = true; requestAnimationFrame(onScroll); } }, { passive: true });
onScroll();

const dockObs = new IntersectionObserver(([en]) => dock.classList.toggle('show', !en.isIntersecting), { threshold: 0 });
dockObs.observe(heroCta);

const rvObs = new IntersectionObserver(ents => ents.forEach(en => { if (en.isIntersecting) { en.target.classList.add('in'); rvObs.unobserve(en.target); } }), { rootMargin: '0px 0px -8% 0px' });
$$('.rv').forEach((el, i) => { el.style.transitionDelay = `${(i % 5) * 60}ms`; rvObs.observe(el); });
}
