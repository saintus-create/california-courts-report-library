(() => {
  const normalize = (value) => value.normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase().trim();
  const tokens = (value) => [...new Set(normalize(value).match(/[a-z0-9]{2,}/g) || [])];
  const cache = new Map();
  function shard(prefix) {
    if (!cache.has(prefix)) {
      const request = fetch('/search-index/' + prefix + '.json').then(response => {
        if (response.status === 404) return {};
        if (!response.ok) throw new Error('Search index unavailable');
        return response.json();
      }).catch(error => { cache.delete(prefix); throw error; });
      cache.set(prefix, request);
    }
    return cache.get(prefix);
  }

  const input = document.getElementById('report-search');
  const mode = document.getElementById('search-mode');
  const counter = document.getElementById('result-count');
  const rows = [...document.querySelectorAll('.report-row')];
  let revision = 0, timer;
  function show(matches) {
    let shown = 0;
    for (const row of rows) {
      const id = row.querySelector('.report-title a')?.getAttribute('href')?.match(/\/(\d{4})\.html$/)?.[1];
      const visible = matches(row, id);
      row.hidden = !visible;
      if (visible) shown++;
    }
    counter.textContent = shown + (shown === 1 ? ' report' : ' reports');
  }
  async function search() {
    const current = ++revision;
    const query = normalize(input.value);
    if (!query || !mode || mode.value === 'title') {
      show(row => !query || normalize(row.dataset.search || '').includes(query));
      return;
    }
    const terms = tokens(query);
    if (!terms.length) {
      counter.textContent = 'Enter at least two letters or digits';
      return;
    }
    counter.textContent = 'Searching full text…';
    try {
      const parts = await Promise.all(terms.map(term => shard(term.slice(0, 2))));
      if (current !== revision) return;
      const lists = terms.map((term, i) => new Set(Array.isArray(parts[i][term]) ? parts[i][term] : []));
      show((row, id) => lists.every(list => list.has(id)));
    } catch (_) {
      if (current === revision) counter.textContent = 'Full-text search could not load. Try again.';
    }
  }
  function schedule() {
    revision++;
    clearTimeout(timer);
    timer = setTimeout(search, 200);
  }
  if (input && counter) {
    input.addEventListener('input', schedule);
    mode?.addEventListener('change', schedule);
  }
  const cplInput = document.getElementById('cpl-search');
  const cplCounter = document.getElementById('cpl-result-count');
  if (cplInput && cplCounter) {
    const resources = [...document.querySelectorAll('.cpl-resource')];
    cplInput.addEventListener('input', () => {
      const query = normalize(cplInput.value);
      let shown = 0;
      for (const row of resources) {
        const match = !query || normalize(row.dataset.search || '').includes(query);
        row.hidden = !match;
        if (match) shown++;
      }
      cplCounter.textContent = shown + (shown === 1 ? ' resource' : ' resources');
    });
  }
})();
