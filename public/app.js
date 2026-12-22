(() => {
  const normalize = (value) => value.normalize('NFKD').toLocaleLowerCase().trim();
  function attachSearch(inputId, rowSelector, counterId, noun) {
    const input = document.getElementById(inputId);
    const rows = Array.from(document.querySelectorAll(rowSelector));
    const counter = document.getElementById(counterId);
    if (!input || !counter) return;
    input.addEventListener('input', () => {
      const query = normalize(input.value);
      let shown = 0;
      for (const row of rows) {
        const match = !query || normalize(row.dataset.search || '').includes(query);
        row.hidden = !match;
        if (match) shown++;
      }
      counter.textContent = `${shown} ${shown === 1 ? noun : noun + 's'}`;
    });
  }
  attachSearch('report-search', '.report-row', 'result-count', 'report');
  attachSearch('cpl-search', '.cpl-resource', 'cpl-result-count', 'resource');
})();
