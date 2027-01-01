(() => {
  const input = document.getElementById('library-search');
  const counter = document.getElementById('library-count');
  if (!input || !counter) return;
  const rows = [...document.querySelectorAll('.library-item')];
  const normalize = value => value.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
  const termsFor = value => [...new Set(normalize(value).match(/[a-z0-9]{2,}/g) || [])];
  const shards = new Map();
  function shard(prefix) {
    if (!shards.has(prefix)) {
      const request = fetch('/search-index/' + prefix + '.json').then(response => {
        if (response.status === 404) return {};
        if (!response.ok) throw new Error('Search index unavailable');
        return response.json();
      }).catch(error => { shards.delete(prefix); throw error; });
      shards.set(prefix, request);
    }
    return shards.get(prefix);
  }
  function display(predicate) {
    let count = 0;
    for (const row of rows) {
      const visible = predicate(row);
      row.hidden = !visible;
      if (visible) count++;
    }
    counter.textContent = count + (count === 1 ? ' entry' : ' entries');
  }
  let revision = 0, timer;
  async function search() {
    const current = ++revision;
    const query = normalize(input.value);
    if (!query) { display(() => true); return; }
    const titleMatch = row => normalize(row.dataset.search || '').includes(query);
    display(titleMatch);
    const terms = termsFor(query);
    if (!terms.length) return;
    try {
      const parts = await Promise.all(terms.map(term => shard(term.slice(0, 2))));
      if (current !== revision) return;
      const matches = terms.map((term, i) => new Set(Array.isArray(parts[i][term]) ? parts[i][term] : []));
      display(row => titleMatch(row) || ((row.dataset.kind === 'report' || row.dataset.kind === 'reference') && matches.every(set => set.has(row.dataset.id))));
    } catch (_) {
      if (current === revision) counter.textContent += ' · Full-text search unavailable';
    }
  }
  input.addEventListener('input', () => {
    revision++;
    clearTimeout(timer);
    timer = setTimeout(search, 200);
  });
  for (const row of rows) {
    const details = row.querySelector('details');
    const target = row.querySelector('[data-text-url]');
    if (!target) continue;
    let loaded = false, loading = false;
    details.addEventListener('toggle', async () => {
      if (!details.open || loaded || loading) return;
      loading = true;
      target.textContent = 'Loading transcript…';
      try {
        const response = await fetch(target.dataset.textUrl);
        if (!response.ok) throw new Error('Transcript unavailable');
        const text = await response.text();
        const separator = target.dataset.textUrl.startsWith('/reference-text/') ? '--- REFERENCE TEXT ---\n' : '--- TRANSCRIPT TEXT ---\n';
        const position = text.indexOf(separator);
        const pre = document.createElement('pre');
        pre.className = 'inline-text';
        pre.textContent = position < 0 ? text : text.slice(position + separator.length);
        target.replaceChildren(pre);
        loaded = true;
      } catch (_) {
        target.textContent = 'Could not load the transcript. Close and reopen to retry.';
      } finally { loading = false; }
    });
  }
  function openLinkedReport() {
    const id = location.hash.match(/^#report-(\d{4})$/)?.[1];
    if (!id) return;
    const row = document.getElementById('report-' + id);
    const details = row?.querySelector('details');
    if (details) {
      details.open = true;
      row.scrollIntoView({ block: 'start' });
    }
  }
  window.addEventListener('hashchange', openLinkedReport);
  openLinkedReport();
})();
