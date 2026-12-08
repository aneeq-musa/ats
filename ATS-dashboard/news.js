/* News tab: read-only feed of stored news records, latest-received first. */
let newsRows = [];
let newsPage = 0;
const NEWS_PAGE_SIZE = 50;

function newsRelated(list) {
 const arr = (list || []).filter(Boolean);
 if (!arr.length) return '<span class="muted">None</span>';
 const shown = arr.slice(0, 4).map(esc).join(', ');
 return arr.length > 4 ? `${shown} <small>+${arr.length - 4} more</small>` : shown;
}
function easternDayKey(d) {
 return new Intl.DateTimeFormat('en-CA', {timeZone: 'America/Toronto', year: 'numeric', month: '2-digit', day: '2-digit'}).format(d);
}
function newsRangeKeys(range) {
 if (range === 'all') return null;
 const now = new Date(), daysBack = n => new Date(now.getTime() - n * 86400000);
 if (range === 'today') return new Set([easternDayKey(now)]);
 if (range === 'yesterday') return new Set([easternDayKey(daysBack(1))]);
 const weekday = {Mon: 0, Tue: 1, Wed: 2, Thu: 3, Fri: 4, Sat: 5, Sun: 6}[
  new Intl.DateTimeFormat('en-US', {timeZone: 'America/Toronto', weekday: 'short'}).format(now)];
 if (range === 'week') return new Set(Array.from({length: weekday + 1}, (_, i) => easternDayKey(daysBack(i))));
 if (range === 'lastweek') return new Set(Array.from({length: 7}, (_, i) => easternDayKey(daysBack(weekday + 1 + i))));
 return null;
}
function renderNews() {
 const q = byId('news-search').value.trim().toLowerCase();
 const rangeKeys = newsRangeKeys(byId('news-range').value);
 const filtered = newsRows.filter(n =>
   (rangeKeys === null || rangeKeys.has(easternDayKey(new Date(n.ingested_at)))) &&
   (!q || (n.ticker || '').toLowerCase().includes(q) ||
    (n.provider_id || '').toLowerCase().includes(q) ||
    (n.headline || '').toLowerCase().includes(q) ||
    (n.related_symbols || []).some(s => (s || '').toLowerCase().includes(q))));
 const pages = Math.max(1, Math.ceil(filtered.length / NEWS_PAGE_SIZE));
 newsPage = Math.min(newsPage, pages - 1);
 const page = filtered.slice(newsPage * NEWS_PAGE_SIZE, (newsPage + 1) * NEWS_PAGE_SIZE);
 byId('news-status').textContent = `${filtered.length} of ${newsRows.length} news record${newsRows.length === 1 ? '' : 's'} shown`;
 byId('news-rows').innerHTML = page.map((n, i) => `<tr class="ticker-row news-row" data-detail="news-${i}"><td>${esc(pretty(n.ingested_at))}<small>${relativeAgo(n.ingested_at)}</small></td><td>${esc(val(n.provider_id))}</td><td><strong>${esc(val(n.ticker))}</strong></td><td>${esc(n.headline || 'Unknown')}</td><td>${newsRelated(n.related_symbols)}</td></tr><tr class="news-detail" id="news-${i}" hidden><td colspan="5">${n.summary ? esc(n.summary) + '<br>' : ''}Published ${esc(pretty(n.published_at))}${n.publisher ? ` · Publisher: ${esc(n.publisher)}` : ''}${n.url ? ` · <a href="${esc(n.url)}" target="_blank" rel="noopener">Source</a>` : ''}</td></tr>`).join('') ||
   `<tr><td colspan="5" class="empty">${newsRows.length ? 'No news records match that search.' : 'No news records stored yet.'}</td></tr>`;
 byId('news-pager').innerHTML = filtered.length ? `<button type="button" id="news-prev" ${newsPage === 0 ? 'disabled' : ''}>Previous</button><span>Page ${newsPage + 1} of ${pages}</span><button type="button" id="news-next" ${newsPage + 1 >= pages ? 'disabled' : ''}>Next</button>` : '';
 const prev = byId('news-prev'), next = byId('news-next');
 if (prev) prev.addEventListener('click', () => { newsPage--; renderNews(); });
 if (next) next.addEventListener('click', () => { newsPage++; renderNews(); });
}
async function loadNews() {
 if (loaded.news) return;
 const s = byId('news-status'); s.className = 'status'; s.textContent = 'Reading stored news…';
 try {
  const d = await getData('/api/news');
  newsRows = d.news || [];
  loaded.news = true;
  s.className = 'status';
  renderNews();
 } catch (e) { s.className = 'status error'; s.textContent = `Unable to load news: ${e.message}`; }
}
byId('news-search').addEventListener('input', () => { newsPage = 0; renderNews(); });
byId('news-range').addEventListener('change', () => { newsPage = 0; renderNews(); });
byId('news-rows').addEventListener('click', e => {
 const row = e.target.closest('.news-row'); if (!row) return;
 const panel = byId(row.dataset.detail); panel.hidden = !panel.hidden;
});
document.querySelectorAll('[role=tab]').forEach(button => button.addEventListener('click', () => {
 if (button.dataset.tab === 'news') loadNews();
}));
