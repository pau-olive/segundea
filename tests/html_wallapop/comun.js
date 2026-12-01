// Página falsa de Wallapop para pruebas: banner de cookies y cabecera con o sin sesión.
function conSesion() { return document.cookie.includes("accessToken="); }
function cabecera() {
  const h = document.createElement("header");
  h.innerHTML = conSesion()
    ? '<a href="/app/chat" aria-label="Buzón">Buzón</a> <img data-testid="user-avatar" alt="tú" src="data:,">'
    : '<button id="btn-login" onclick="location.href=\'/login\'">Regístrate o inicia sesión</button>';
  document.body.prepend(h);
  const b = document.createElement("div");
  b.id = "banner";
  b.innerHTML = '<p>Privacidad? Tú eliges</p><button id="onetrust-accept-btn-handler">Aceptar todo</button>';
  b.querySelector("button").onclick = () => b.remove();
  document.body.append(b);
}
document.addEventListener("DOMContentLoaded", cabecera);
