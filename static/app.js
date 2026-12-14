// Interactions de la page Point du matin (filtres, etats, sous-taches, sources, Kanban).
let currentItemHash = null;

function showToast(msg, kind) {
  const c = document.getElementById('toast-container');
  const t = document.createElement('div');
  const bg = kind === 'error' ? 'bg-urgent-500' : (kind === 'warn' ? 'bg-action-500' : 'bg-ink-900');
  t.className = `toast ${bg} text-white px-4 py-2 rounded-md shadow-lg text-sm font-medium max-w-sm`;
  t.textContent = msg;
  c.appendChild(t);
  setTimeout(() => t.remove(), 3500);
}

function getItemData(btn) {
  const article = btn.closest('article');
  const script = article.querySelector('script.item-data');
  return { article, data: JSON.parse(script.textContent), hash: article.dataset.itemHash };
}

async function markDone(btn) {
  const { article, data, hash } = getItemData(btn);
  if (!hash) { showToast('Mode statique : actions interactives via le serveur.', 'warn'); return; }
  try {
    const r = await fetch(`/api/items/${hash}/done`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: data.title, category: data.category }),
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    article.classList.add('item-done');
    btn.outerHTML = `<span class="text-xs text-ink-500 font-medium">Marque fait</span><button onclick="reopenItem(this)" class="text-xs text-greg-600 hover:text-greg-700 font-medium">Rouvrir</button>`;
    showToast('Marque fait', 'info');
  } catch (e) { showToast(`Erreur : ${e.message}`, 'error'); }
}

async function reopenItem(btn) {
  const { hash } = getItemData(btn);
  if (!hash) return;
  try {
    const r = await fetch(`/api/items/${hash}/reopen`, { method: 'POST' });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    await softReload();
  } catch (e) { showToast(`Erreur : ${e.message}`, 'error'); }
}

async function setState(btn, newState) {
  const article = btn.closest('article');
  const script = article.querySelector('script.item-data');
  const data = JSON.parse(script.textContent);
  const hash = article.dataset.itemHash;
  if (!hash) { showToast('Mode statique : actions via le serveur.', 'warn'); return; }
  try {
    const r = await fetch(`/api/items/${hash}/transition`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ state: newState, title: data.title, category: data.category }),
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const labels = { doing: 'En cours', pending_validation: 'Fini, en revue', done: 'Fait', open: 'En attente' };
    showToast(`Etat : ${labels[newState]}`, 'info');
    await softReload();
  } catch (e) { showToast(`Erreur : ${e.message}`, 'error'); }
}

async function dropCard(event, col) {
  event.preventDefault();
  col.classList.remove('over');
  const hash = event.dataTransfer.getData('text/plain');
  const card = document.querySelector(`.kcard[data-item-hash="${hash}"]`);
  if (!card || card.parentNode === col) return;
  if (card.classList.contains('kcard-said') && !['pending_validation', 'done'].includes(col.dataset.state)) {
    showToast('Une déclaration de l\'équipe se valide (Closes) ou reste en revue.', 'warn');
    return;
  }
  await setState(card.querySelector('.item-title, button'), col.dataset.state);
}

async function changeCategory(el, newCategory) {
  const article = el.closest('article');
  const data = JSON.parse(article.querySelector('script.item-data').textContent);
  const hash = article.dataset.itemHash;
  if (!hash) { showToast('Ouvrez la page via le serveur pour modifier.', 'warn'); return; }
  try {
    const r = await fetch(`/api/items/${hash}/recategorize`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: data.title, from: data.category, to: newCategory }),
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    showToast('Priorité modifiée', 'info');
    await softReload();
  } catch (e) { showToast(`Erreur : ${e.message}`, 'error'); }
}

async function flagHallucination(btn) {
  const article = btn.closest('article');
  const script = article.querySelector('script.item-data');
  const data = JSON.parse(script.textContent);
  const hash = article.dataset.itemHash;
  let box = article.querySelector('.flag-box');
  if (!box) {
    box = document.createElement('div');
    box.className = 'flag-box pl-4 mt-2 flex items-center gap-2';
    box.innerHTML = '<input type="text" placeholder="Pourquoi l\'IA se trompe ? (optionnel)" class="flex-1 text-xs px-2 py-1 border border-ink-200 rounded" /><button class="flag-send text-xs px-2.5 py-1 rounded bg-urgent-500 text-white font-medium">Envoyer</button>';
    article.querySelector('.row-body').appendChild(box);
    box.querySelector('.flag-send').onclick = () => flagHallucination(btn);
    box.querySelector('input').focus();
    return;
  }
  const note = box.querySelector('input').value;
  box.remove();
  try {
    const r = await fetch(`/api/items/${hash}/flag-ai`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ title: data.title, category: data.category, feedback_type: 'hallucination', note }),
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    btn.outerHTML = '<span class="text-xs text-urgent-700 font-medium">Flag IA enregistre</span>';
    showToast('Feedback enregistre dans action_log', 'warn');
  } catch (e) { showToast(`Erreur : ${e.message}`, 'error'); }
}

function showScoreHelp() {
  const modal = document.getElementById('score-help-modal');
  if (modal) modal.classList.remove('hidden');
}
function closeScoreHelp() {
  const modal = document.getElementById('score-help-modal');
  if (modal) modal.classList.add('hidden');
}

function openSourcesDrawer(btn) {
  const article = btn.closest('article');
  const script = article.querySelector('script.item-data');
  const data = JSON.parse(script.textContent);
  const payload = article.querySelector('.sources-payload');

  document.getElementById('sources-title').textContent = data.title || 'Sources';
  const body = document.getElementById('sources-body');
  body.innerHTML = '';

  // Resume de l'item
  const summary = document.createElement('div');
  summary.className = 'mb-5 pb-4 border-b border-ink-100';
  summary.innerHTML = `
    <div class="flex items-center gap-2 mb-2">
      <span class="inline-flex items-center px-2 py-0.5 rounded bg-ink-100 text-ink-700 text-xs font-bold uppercase">${data.category || ''}</span>
      <span class="inline-flex items-center px-2 py-0.5 rounded bg-urgent-50 text-urgent-700 text-xs font-bold border border-urgent-100">${data.urgency_score ?? '-'}/100</span>
      ${data.logement ? `<span class="inline-flex items-center px-2 py-0.5 rounded bg-ink-100 text-ink-700 text-xs">${data.logement}</span>` : ''}
    </div>
    ${data.description ? `<p class="text-sm text-ink-700 leading-relaxed mb-2">${data.description}</p>` : ''}
    ${data.action_needed ? `<div class="bg-ink-50 border-l-2 border-greg-500 px-3 py-2 rounded-r text-sm text-ink-900"><span class="font-semibold text-greg-700">À faire :</span> ${data.action_needed}</div>` : ''}
    ${data.assignee ? `<p class="text-xs text-ink-500 mt-2"><span class="font-medium text-ink-700">À contacter :</span> ${data.assignee}</p>` : ''}
  `;
  body.appendChild(summary);

  // Sources depuis le payload (contient images, audios, PDFs, textes)

  if (payload) {
    const clone = payload.cloneNode(true);
    clone.classList.remove('hidden');
    body.appendChild(clone);
  } else {
    // Page servie : les sources (photos, mails, PDF) ne sont chargees qu'a l'ouverture du panneau.
    const holder = document.createElement('div');
    holder.innerHTML = '<p class="text-sm text-ink-500">Chargement des sources…</p>';
    body.appendChild(holder);
    fetch(`/api/items/${article.dataset.itemHash}/sources`)
      .then(r => { if (!r.ok) throw new Error(`HTTP ${r.status}`); return r.text(); })
      .then(html => { holder.innerHTML = html; })
      .catch(e => { holder.innerHTML = `<p class="text-sm text-urgent-700">Sources indisponibles : ${e.message}</p>`; });
  }

  document.getElementById('sources-overlay').classList.remove('hidden');
  document.body.style.overflow = 'hidden';
}

function closeSourcesDrawer(ev) {
  if (ev && ev.target && ev.target.closest && ev.target.closest('aside') && !ev.target.closest('button[onclick*="closeSourcesDrawer"]')) {
    return;
  }
  document.getElementById('sources-overlay').classList.add('hidden');
  document.body.style.overflow = '';
}

document.addEventListener('keydown', e => { if (e.key === 'Escape') closeSourcesDrawer(); });

async function draftMail(btn) {
  const { data, hash } = getItemData(btn);
  if (!hash) { showToast('Mode statique : brancher le serveur pour la génération.', 'warn'); return; }
  currentItemHash = hash;
  document.getElementById('mail-modal').classList.remove('hidden');
  document.getElementById('mail-modal').classList.add('flex');
  document.getElementById('mail-loading').classList.remove('hidden');
  document.getElementById('mail-content').classList.add('hidden');
  try {
    const r = await fetch(`/api/items/${hash}/draft-mail`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ item: data }),
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const draft = await r.json();
    document.getElementById('mail-to').value = draft.to_suggested || '';
    document.getElementById('mail-subject').value = draft.subject || '';
    document.getElementById('mail-body').value = draft.body || '';
    document.getElementById('mail-confirm-warning').classList.toggle('hidden', !draft.requires_confirmation);
    document.getElementById('mail-loading').classList.add('hidden');
    document.getElementById('mail-content').classList.remove('hidden');
  } catch (e) {
    showToast(`Erreur génération : ${e.message}`, 'error');
    closeMailModal();
  }
}

// Relance d'une demande restee sans reponse : message compose par regle (aucun appel IA), enregistre dans l'historique.
async function relancer(btn) {
  const { hash, to, text, since } = btn.dataset;
  const first = to.split(' ')[0];
  const when = since ? `${since.slice(8, 10)}/${since.slice(5, 7)} à ${since.slice(11, 16).replace(':', 'h')}` : '';
  const body = `Bonjour ${first},\n\nJe reviens vers toi sur ma demande du ${when} :\n« ${text.trim()} »\n\nPeux-tu me répondre aujourd'hui ? Merci.\n\nSabrina`;
  currentItemHash = hash || null;
  const modal = document.getElementById('mail-modal');
  modal.classList.remove('hidden'); modal.classList.add('flex');
  document.getElementById('mail-loading').classList.add('hidden');
  document.getElementById('mail-content').classList.remove('hidden');
  document.getElementById('mail-confirm-warning').classList.add('hidden');
  document.getElementById('mail-to').value = `${to} (WhatsApp)`;
  document.getElementById('mail-subject').value = `Relance : ${text.trim().slice(0, 60)}`;
  document.getElementById('mail-body').value = body;
  try {
    const r = await fetch('/api/relances', {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ item_hash: hash || '', to, subject: `Relance : ${text.trim().slice(0, 60)}`, body }),
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    showToast(`Relance pour ${first} préparée et gardée dans l'historique`, 'ok');
  } catch (e) {
    showToast(`Relance non enregistrée : ${e.message}`, 'error');
  }
}

async function copyRelance() {
  try {
    await navigator.clipboard.writeText(document.getElementById('mail-body').value);
    showToast('Message copié, prêt à coller dans WhatsApp', 'ok');
  } catch (e) {
    document.getElementById('mail-body').select();
    showToast('Copie impossible : le texte est sélectionné, faites Cmd+C', 'warn');
  }
}

function closeMailModal() {
  document.getElementById('mail-modal').classList.add('hidden');
  document.getElementById('mail-modal').classList.remove('flex');
  currentItemHash = null;
}

function openInMailClient() {
  const to = encodeURIComponent(document.getElementById('mail-to').value);
  const subject = encodeURIComponent(document.getElementById('mail-subject').value);
  const body = encodeURIComponent(document.getElementById('mail-body').value);
  if (currentItemHash) {
    fetch(`/api/items/${currentItemHash}/confirm-send`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ subject: decodeURIComponent(subject), body: decodeURIComponent(body), recipient: decodeURIComponent(to) }),
    }).catch(() => {});
  }
  window.location.href = `mailto:${to}?subject=${subject}&body=${body}`;
  showToast('Draft ouvert dans ton client mail. Révise avant envoi.', 'info');
  closeMailModal();
}

function switchTab(event, tabName) {
  if (event) event.preventDefault();
  document.querySelectorAll('.tab-pane').forEach(el => el.classList.remove('actif'));
  document.querySelectorAll('.nav-item[data-tab]').forEach(el => el.classList.remove('actif'));
  const pane = document.getElementById('tab-' + tabName);
  if (pane) pane.classList.add('actif');
  document.querySelectorAll(`.nav-item[data-tab="${tabName}"]`).forEach(el => el.classList.add('actif'));
  if (history.replaceState) history.replaceState(null, '', '#' + tabName);
  window.scrollTo({ top: 0, behavior: 'auto' });
}

function filterByAssignee(name) {
  switchTab(null, 'taches');
  const cards = document.querySelectorAll('#tab-taches .greg-card');
  let shown = 0;
  cards.forEach(card => {
    const title = card.querySelector('h3')?.textContent || '';
    const match = title.toLowerCase().includes(name.toLowerCase());
    card.style.display = match ? '' : 'none';
    if (match) shown++;
  });
  showToast(`${shown} groupe(s) de taches pour ${name}`, 'info');
  // Ajouter un bouton reset en haut si pas déjà present
  let banner = document.getElementById('taches-filter-banner');
  if (!banner) {
    banner = document.createElement('div');
    banner.id = 'taches-filter-banner';
    banner.className = 'bg-greg-50 border border-greg-200 rounded-lg p-3 mb-4 flex items-center justify-between';
    document.querySelector('#tab-taches .mb-8').after(banner);
  }
  banner.innerHTML = `<span class="text-sm text-greg-700">Filtre actif : <strong>${name}</strong></span>
    <button onclick="clearAssigneeFilter()" class="text-xs px-2.5 py-1 rounded bg-white border border-greg-200 text-greg-700 hover:bg-greg-100 font-medium">Voir tous les équipiers</button>`;
}

function clearAssigneeFilter() {
  document.querySelectorAll('#tab-taches .greg-card').forEach(c => c.style.display = '');
  const b = document.getElementById('taches-filter-banner');
  if (b) b.remove();
}

let currentCat = 'all';
// Periode : tout, 48 dernieres heures, ou intervalle de dates. Le meme reglage vaut pour la liste et le Kanban.
const period = { mode: 'all', from: '', to: '' };

function inPeriod(el) {
  if (period.mode === '48') return el.dataset.recent === '1';
  if (period.mode === 'range') {
    const d = el.dataset.date || '';
    if (!d) return false;
    return (!period.from || d >= period.from) && (!period.to || d <= period.to);
  }
  return true;
}

function syncPeriodControls() {
  document.querySelectorAll('.period').forEach(p => {
    p.querySelector('.period-mode').value = period.mode;
    p.querySelector('.period-range').classList.toggle('on', period.mode === 'range');
    p.querySelector('.period-from').value = period.from;
    p.querySelector('.period-to').value = period.to;
  });
}

function setPeriod(mode) {
  period.mode = mode;
  if (mode === 'range' && !period.from) {
    period.from = document.querySelector('.period')?.dataset.since || '';
  }
  syncPeriodControls();
  refreshList();
  refreshKanban();
}

function setPeriodRange() {
  const src = event.target.closest('.period');
  period.from = src.querySelector('.period-from').value;
  period.to = src.querySelector('.period-to').value;
  syncPeriodControls();
  refreshList();
  refreshKanban();
}

function refreshKanban() {
  const q = (document.getElementById('k-search')?.value || '').toLowerCase().trim();
  const person = document.getElementById('k-person')?.value || '';
  let shown = 0, total = 0;
  document.querySelectorAll('.kcol').forEach(col => {
    let n = 0;
    col.querySelectorAll('.kcard').forEach(card => {
      const text = card.dataset.search || '';
      const ok = inPeriod(card) && (!q || text.includes(q)) && (!person || text.includes(person));
      card.style.display = ok ? '' : 'none';
      total++;
      if (ok) { n++; shown++; }
    });
    const badge = col.querySelector('.kcol-head span');
    if (badge) badge.textContent = n;
  });
  const c = document.getElementById('k-count');
  if (c) c.textContent = shown === total ? `${total} cartes` : `${shown} cartes sur ${total}`;
}

function setCat(cat) {
  currentCat = cat;
  document.querySelectorAll('.tile').forEach(t => t.classList.toggle('active', t.dataset.cat === cat));
  const sel = document.getElementById('f-cat'); if (sel) sel.value = cat;
  refreshList();
  document.getElementById('list-top')?.scrollIntoView({ behavior: 'auto', block: 'start' });
}

function refreshList() {
  const q = (document.getElementById('search')?.value || '').toLowerCase().trim();
  const person = document.getElementById('f-person')?.value || '';
  let shown = 0;
  document.querySelectorAll('.section-block').forEach(sec => {
    let any = false;
    sec.querySelectorAll('article').forEach(art => {
      const done = art.classList.contains('item-done');
      let ok = true;
      if (currentCat === 'done') ok = done;
      else if (currentCat !== 'all') ok = !done && art.dataset.cat === currentCat;
      if (ok && q) ok = art.dataset.search.includes(q);
      if (ok) ok = inPeriod(art);
      if (ok && person) ok = art.dataset.search.includes(person);
      art.style.display = ok ? '' : 'none';
      if (ok) { any = true; shown++; }
    });
    sec.style.display = any ? '' : 'none';
    if (currentCat !== 'all' || q || period.mode !== 'all' || person) sec.classList.remove('folded');
  });
  const c = document.getElementById('list-count');
  if (c) c.textContent = shown + (shown > 1 ? ' tâches affichées' : ' tâche affichée');
}

function clearFilters() {
  const search = document.getElementById('search'); if (search) search.value = '';
  const person = document.getElementById('f-person'); if (person) person.value = '';
  period.mode = 'all';
  syncPeriodControls();
  setCatQuiet('all');
  refreshKanban();
}

// Surbrillance de ce vers quoi un clic vient d'amener : l'oeil trouve tout de suite la cible.
function highlight(...els) {
  els.filter(Boolean).forEach(el => {
    el.classList.remove('flash');
    void el.offsetWidth;  // relance l'animation si l'element etait deja en surbrillance
    el.classList.add('flash');
    setTimeout(() => el.classList.remove('flash'), 2500);
  });
}

function highlightResults(control) {
  const rows = [...document.querySelectorAll('.section-block article')].filter(a => a.style.display !== 'none');
  rows.forEach(a => a.closest('.section-block').classList.remove('folded'));
  highlight(control, ...rows);
  return rows.length;
}

function revealTask(art) {
  if (!art) { showToast('Tâche introuvable dans la liste', 'warn'); return; }
  switchTab(null, 'dashboard');
  clearFilters();
  art.style.display = '';
  const block = art.closest('.section-block');
  block.style.display = '';
  block.classList.remove('folded');
  art.classList.add('open');
  setTimeout(() => art.scrollIntoView({ behavior: 'auto', block: 'center' }), 60);
  highlight(art);
}

function focusHash(hash) {
  revealTask(document.querySelector(`.section-block article[data-item-hash="${hash}"]`));
}

function focusItem(...words) {
  // Recherche tolerante : la tache qui partage le plus de mots avec le mot-cle.
  const tokens = words.join(' ').toLowerCase().split(/[^\p{L}\p{N}]+/u).filter(w => w.length >= 3);
  let best = null, bestScore = 0;
  document.querySelectorAll('.section-block article').forEach(a => {
    const text = a.querySelector('.item-title').textContent.toLowerCase() + ' ' + a.dataset.search;
    const score = tokens.filter(t => text.includes(t)).length;
    if (score > bestScore) { best = a; bestScore = score; }
  });
  revealTask(best);
}

// Coche ou decoche une sous-tache. Les cases d'une meme sous-tache (liste et bloc "A vous de faire") restent synchronisees.
async function toggleStep(box, index, hashArg) {
  const hash = hashArg || box.closest('article')?.dataset.itemHash;
  if (!hash) { box.checked = !box.checked; showToast('Ouvrez la page via le serveur pour cocher.', 'warn'); return; }
  try {
    const r = await fetch(`/api/items/${hash}/steps/${index}`, {
      method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ done: box.checked }),
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    document.querySelectorAll(`input[data-step="${hash}-${index}"]`).forEach(i => { i.checked = box.checked; });
    const article = document.querySelector(`.section-block article[data-item-hash="${hash}"]`);
    if (article) {
      const all = article.querySelectorAll('.checks input');
      const counter = article.querySelector('.step-count');
      if (counter) counter.textContent = `${[...all].filter(i => i.checked).length}/${all.length}`;
    }
    const mine = document.querySelectorAll('#my-actions li');
    mine.forEach(li => li.classList.toggle('mine-done', li.querySelector('input').checked));
    const left = [...mine].filter(li => !li.querySelector('input').checked).length;
    const n = document.getElementById('my-count'); if (n) n.textContent = left;
  } catch (e) { box.checked = !box.checked; showToast(`Non enregistré : ${e.message}`, 'error'); }
}

function filterText(text) {
  switchTab(null, 'dashboard');
  document.getElementById('f-person').value = '';
  document.getElementById('search').value = text;
  setCat('all');
  const n = highlightResults(document.getElementById('search'));
  showToast(n ? `${n} tâche(s) liée(s) à « ${text} »` : `Aucune tâche liée à « ${text} »`, 'info');
}

function filterPerson(name) {
  switchTab(null, 'dashboard');
  const first = name.trim().split(/\s+/)[0];
  const sel = document.getElementById('f-person');
  const opt = [...sel.options].find(o => o.value === first.toLowerCase());
  sel.value = opt ? opt.value : '';
  if (!opt) document.getElementById('search').value = first;
  setCat('all');
  const n = highlightResults(opt ? sel : document.getElementById('search'));
  showToast(n ? `${n} tâche(s) pour ${first}` : `Aucune tâche pour ${first}`, 'info');
}

async function softReload() {
  // Mise a jour en place : on recupere la page a jour et on remplace le contenu, sans rechargement.
  const keep = {
    ksearch: document.getElementById('k-search')?.value || '',
    kperson: document.getElementById('k-person')?.value || '',
    open: [...document.querySelectorAll('.section-block article.open')].map(a => a.dataset.itemHash),
    unfolded: [...document.querySelectorAll('.section-block:not(.folded)')].map(b => b.dataset.sectionKey),
    tab: (document.querySelector('.tab-pane.actif') || {}).id,
    search: document.getElementById('search')?.value || '',
    person: document.getElementById('f-person')?.value || '',
    y: window.scrollY,
  };
  const html = await (await fetch('/', { credentials: 'same-origin' })).text();
  const doc = new DOMParser().parseFromString(html, 'text/html');
  document.querySelector('main').innerHTML = doc.querySelector('main').innerHTML;
  document.querySelector('.right-aside').innerHTML = doc.querySelector('.right-aside').innerHTML;
  document.querySelectorAll('.tab-pane').forEach(el => el.classList.toggle('actif', el.id === keep.tab));
  document.querySelectorAll('.section-block').forEach(b => b.classList.toggle('folded', !keep.unfolded.includes(b.dataset.sectionKey)));
  keep.open.forEach(h => document.querySelector(`.section-block article[data-item-hash="${h}"]`)?.classList.add('open'));
  document.getElementById('search').value = keep.search;
  document.getElementById('f-person').value = keep.person;
  const ks = document.getElementById('k-search'); if (ks) ks.value = keep.ksearch || '';
  const kp = document.getElementById('k-person'); if (kp) kp.value = keep.kperson || '';
  syncPeriodControls();
  setCatQuiet(currentCat);
  refreshKanban();
  window.scrollTo(0, keep.y);
}

function setCatQuiet(cat) {
  currentCat = cat;
  document.querySelectorAll('.tile').forEach(t => t.classList.toggle('active', t.dataset.cat === cat));
  const sel = document.getElementById('f-cat'); if (sel) sel.value = cat;
  refreshList();
}

function toggleRow(head) { head.closest('article').classList.toggle('open'); }

function toggleExpandAll(btn) {
  const open = btn.dataset.open !== '1';
  btn.dataset.open = open ? '1' : '0';
  btn.title = open ? 'Tout replier' : 'Tout déplier';
  document.querySelectorAll('.section-block article').forEach(a => a.classList.toggle('open', open));
}

function toggleSort(btn) {
  const dir = btn.dataset.dir === 'desc' ? 'asc' : 'desc';
  btn.dataset.dir = dir;
  btn.title = dir === 'desc' ? "Plus urgent d'abord" : "Moins urgent d'abord";
  document.querySelectorAll('.section-block .rows').forEach(container => {
    const items = Array.from(container.querySelectorAll('article'));
    items.sort((a, b) => (dir === 'desc' ? 1 : -1) * (Number(b.dataset.score) - Number(a.dataset.score)));
    items.forEach(it => container.appendChild(it));
  });
  const order = ['urgent', 'action_jour', 'suivi', 'info'];
  if (dir === 'asc') order.reverse();
  const blocks = [...document.querySelectorAll('.section-block')];
  const parent = blocks[0]?.parentNode;
  const anchor = blocks[blocks.length - 1]?.nextSibling;
  order.forEach(key => {
    const b = blocks.find(x => x.dataset.sectionKey === key);
    if (b) parent.insertBefore(b, anchor);
  });
}

document.addEventListener('DOMContentLoaded', () => {
  refreshList();
});

document.addEventListener('click', e => {
  document.querySelectorAll('details.more[open]').forEach(d => {
    if (!d.contains(e.target) || e.target.closest('.more-menu button')) d.removeAttribute('open');
  });
});

window.addEventListener('hashchange', () => {
  const h = (location.hash || '').replace('#', '');
  if (h && document.getElementById('tab-' + h)) switchTab(null, h);
});

(function initTabFromHash() {
  const h = (location.hash || '').replace('#', '');
  if (h && document.getElementById('tab-' + h)) switchTab(null, h);
})();

refreshKanban();
