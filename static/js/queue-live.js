(() => {
  const lists = Array.from(document.querySelectorAll('[data-live-waiting-list]'));
  if (!lists.length) return;

  const endpoint = lists[0].dataset.liveUrl;
  if (!endpoint) return;

  function makeWaitingRow(ticket) {
    const row = document.createElement('div');
    row.className = 'waiting-row';

    const number = document.createElement('b');
    number.className = 'waiting-number';
    number.textContent = ticket.ticket_number;

    const details = document.createElement('div');
    const name = document.createElement('b');
    name.textContent = ticket.visitor_name;
    const meta = document.createElement('small');
    meta.textContent = `${ticket.registered_at} · ${ticket.category}`;

    details.append(name, meta);
    row.append(number, details);
    return row;
  }

  async function refreshWaitingList() {
    if (document.visibilityState !== 'visible') return;
    try {
      const response = await fetch(endpoint, {
        method: 'GET',
        credentials: 'same-origin',
        cache: 'no-store',
        headers: { 'X-Requested-With': 'XMLHttpRequest' }
      });
      if (!response.ok) return;
      const data = await response.json();

      document.querySelectorAll('[data-live-waiting-count]').forEach((element) => {
        element.textContent = data.count;
      });
      document.querySelectorAll('[data-live-total-waiting]').forEach((element) => {
        element.textContent = data.count;
      });

      lists.forEach((list) => {
        const fragment = document.createDocumentFragment();
        if (!data.tickets.length) {
          const empty = document.createElement('div');
          empty.className = 'empty-state';
          empty.textContent = 'Belum ada antrean yang menunggu.';
          fragment.appendChild(empty);
        } else {
          data.tickets.forEach((ticket) => fragment.appendChild(makeWaitingRow(ticket)));
        }
        list.replaceChildren(fragment);
      });
    } catch (error) {
      // Keep the last successful list visible if the network briefly disconnects.
    }
  }

  refreshWaitingList();
  window.setInterval(refreshWaitingList, 3000);
  document.addEventListener('visibilitychange', () => {
    if (document.visibilityState === 'visible') refreshWaitingList();
  });
})();
