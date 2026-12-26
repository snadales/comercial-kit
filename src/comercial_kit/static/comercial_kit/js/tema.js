// Tema elegido: se aplica antes de pintar la página, por eso este archivo va en <head> y sin defer.
// Usa la misma clave que el administrador de Django, así pantallas y administrador comparten la elección.
(() => {
  const CLAVE = "theme";
  const TEMAS = ["auto", "light", "dark"];
  const raiz = document.documentElement;

  const leer = () => {
    try {
      const guardado = localStorage.getItem(CLAVE);
      return TEMAS.includes(guardado) ? guardado : "auto";
    } catch {
      return "auto"; // el navegador no deja guardar: manda su tema
    }
  };
  const aplicar = tema => {
    raiz.dataset.theme = tema;
    document.querySelectorAll("[data-ak-tema] select").forEach(s => { s.value = tema; });
  };

  aplicar(leer());
  raiz.dataset.akJs = "";

  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-ak-tema]").forEach(control => {
      control.hidden = false;
      control.querySelector("select").addEventListener("change", evento => {
        try { localStorage.setItem(CLAVE, evento.target.value); } catch { /* vale solo para esta página */ }
        aplicar(evento.target.value);
      });
    });
    aplicar(leer());
  });
  addEventListener("storage", evento => { if (evento.key === CLAVE) aplicar(leer()); });
})();
