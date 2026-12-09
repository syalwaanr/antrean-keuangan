document.querySelectorAll('[data-toggle-password]').forEach(button => {
  button.addEventListener('click', () => {
    const input = document.getElementById(button.dataset.togglePassword);
    if (!input) return;
    input.type = input.type === 'password' ? 'text' : 'password';
    button.setAttribute('aria-label', input.type === 'password' ? 'Lihat password' : 'Sembunyikan password');
    button.classList.toggle('visible', input.type === 'text');
  });
});


// Keep POST forms synchronized with the current Django CSRF cookie.
// CSRF protection remains enabled server-side; this only refreshes stale hidden tokens.
(function syncDjangoCsrfTokens() {
  function getCookie(name) {
    const prefix = name + '=';
    const row = document.cookie.split(';').map(part => part.trim()).find(part => part.startsWith(prefix));
    return row ? decodeURIComponent(row.slice(prefix.length)) : '';
  }
  document.addEventListener('submit', function (event) {
    const form = event.target;
    if (!(form instanceof HTMLFormElement) || (form.method || 'get').toLowerCase() !== 'post') return;
    const token = getCookie('csrftoken');
    const input = form.querySelector('input[name="csrfmiddlewaretoken"]');
    if (token && input) input.value = token;
  }, true);
})();
