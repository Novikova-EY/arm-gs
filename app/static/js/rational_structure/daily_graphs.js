(() => {
  const config = window.dailyGraphsConfig;
  const table = document.getElementById('dailyGraphsTable');
  const status = document.getElementById('dailyGraphSaveStatus');
  if (!config || !table || !status) return;

  const setStatus = (message, state) => {
    status.textContent = message;
    status.className = `daily-graphs-save-status${state ? ` is-${state}` : ''}`;
  };

  table.addEventListener('keydown', (event) => {
    if (event.target.matches('.daily-graphs-value') && event.key === 'Enter') {
      event.preventDefault();
      event.target.blur();
    }
  });

  table.addEventListener('focusout', async (event) => {
    const input = event.target;
    if (!input.matches('.daily-graphs-value')) return;
    const original = input.dataset.originalValue;
    const value = input.value.trim();
    if (value === original) return;
    if (!value || !Number.isFinite(Number(value.replace(',', '.'))) || Number(value.replace(',', '.')) < 0) {
      input.value = original;
      input.classList.add('is-error');
      setStatus('Введите неотрицательное число.', 'error');
      window.setTimeout(() => input.classList.remove('is-error'), 1800);
      return;
    }

    input.classList.add('is-saving');
    setStatus('Сохранение…', 'saving');
    try {
      const response = await fetch(config.saveUrl, {
        method: 'PATCH',
        headers: {
          'Content-Type': 'application/json',
          'X-CSRFToken': config.csrfToken || '',
        },
        body: JSON.stringify({
          zone_number: input.dataset.zoneNumber,
          month_number: input.dataset.monthNumber,
          hour_number: input.dataset.hourNumber,
          value,
        }),
      });
      const result = await response.json();
      if (!response.ok || !result.ok) throw new Error(result.error || 'Не удалось сохранить значение.');
      input.value = value.replace(',', '.');
      input.dataset.originalValue = input.value;
      input.classList.remove('is-saving');
      input.classList.add('is-saved');
      setStatus('Значение сохранено.', 'saved');
      window.setTimeout(() => input.classList.remove('is-saved'), 1200);
    } catch (error) {
      input.value = original;
      input.classList.remove('is-saving');
      input.classList.add('is-error');
      setStatus(error.message || 'Ошибка при сохранении.', 'error');
      window.setTimeout(() => input.classList.remove('is-error'), 1800);
    }
  });
})();
