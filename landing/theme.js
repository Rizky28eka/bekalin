/* Tema landing: Otomatis (ikuti sistem), Terang, Gelap. Pilihan disimpan di perangkat dan dipakai juga oleh panel. */
(function () {
  var KEY = 'bekalin-theme', ORDER = ['auto', 'light', 'dark'], LABEL = { auto: 'Otomatis', light: 'Terang', dark: 'Gelap' };
  function read() { try { var v = localStorage.getItem(KEY); return v === 'light' || v === 'dark' ? v : 'auto'; } catch (e) { return 'auto'; } }
  function apply(t) { var r = document.documentElement; if (t === 'auto') r.removeAttribute('data-theme'); else r.setAttribute('data-theme', t); }
  var current = read();
  apply(current); // sebelum cat pertama, agar tidak berkedip
  document.addEventListener('DOMContentLoaded', function () {
    var btn = document.getElementById('theme-btn');
    if (!btn) return;
    function paint() {
      var next = ORDER[(ORDER.indexOf(current) + 1) % ORDER.length];
      btn.textContent = 'Tema: ' + LABEL[current];
      btn.setAttribute('aria-label', 'Tema: ' + LABEL[current] + '. Ketuk untuk ganti ke ' + LABEL[next]);
    }
    btn.addEventListener('click', function () {
      current = ORDER[(ORDER.indexOf(current) + 1) % ORDER.length];
      try { if (current === 'auto') localStorage.removeItem(KEY); else localStorage.setItem(KEY, current); } catch (e) {}
      apply(current); paint();
    });
    paint();
  });
})();
