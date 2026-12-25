// Menú plegable y diálogos de confirmación.
(() => {
  document.querySelectorAll("[data-ak-menu]").forEach(boton => {
    const menu = document.getElementById(boton.getAttribute("aria-controls"));
    const poner = abierto => {
      boton.setAttribute("aria-expanded", String(abierto));
      menu.toggleAttribute("data-abierto", abierto);
    };
    boton.addEventListener("click", () => poner(boton.getAttribute("aria-expanded") !== "true"));
    document.addEventListener("keydown", evento => {
      if (evento.key !== "Escape" || boton.getAttribute("aria-expanded") !== "true") return;
      poner(false);
      boton.focus();
    });
  });

  // <dialog> ya atrapa el foco, cierra con Esc y devuelve el foco al botón que lo abrió
  document.addEventListener("click", evento => {
    const abre = evento.target.closest("[data-ak-abre]");
    if (abre) document.getElementById(abre.dataset.akAbre).showModal();
    const cierra = evento.target.closest("[data-ak-cierra]");
    if (cierra) cierra.closest("dialog").close();
  });
})();
