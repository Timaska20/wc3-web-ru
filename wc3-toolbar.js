/* Browser controls are installed before the engine's window event listeners. */
(function () {
  'use strict';
  var canvas = document.getElementById('canvas');
  var bar = document.getElementById('browser-controls');
  var fullscreen = document.getElementById('fullscreen-toggle');
  var keyboard = document.getElementById('keyboard-toggle');
  var status = document.getElementById('browser-controls-status');
  var active = true;
  var pressed = new Map();

  function announce(message) { status.textContent = message || ''; }
  function releaseKeys() {
    var keys = Array.from(pressed.values());
    pressed.clear();
    keys.forEach(function (key) {
      window.dispatchEvent(new KeyboardEvent('keyup', {
        bubbles: true, cancelable: true, key: key.key, code: key.code,
        location: key.location, keyCode: key.keyCode, which: key.which
      }));
    });
  }
  function isToolbar(event) { return event.target instanceof Node && bar.contains(event.target); }
  function gate(event) {
    if (!active || isToolbar(event)) {
      // Keep browser default behavior, including shortcuts and button focus.
      event.stopImmediatePropagation();
      return;
    }
    var id = event.code || event.key;
    if (event.type === 'keydown') {
      if (!pressed.has(id)) pressed.set(id, {
        key: event.key, code: event.code, location: event.location,
        keyCode: event.keyCode, which: event.which
      });
    } else if (event.type === 'keyup') {
      pressed.delete(id);
    }
  }
  ['keydown', 'keyup', 'keypress'].forEach(function (type) {
    window.addEventListener(type, gate);
  });
  window.addEventListener('blur', releaseKeys);
  keyboard.addEventListener('click', function () {
    if (active) {
      releaseKeys();
      active = false;
      if (document.pointerLockElement && document.exitPointerLock) document.exitPointerLock();
      keyboard.textContent = 'Вернуть управление игре';
      keyboard.setAttribute('aria-pressed', 'false');
      announce('Клавиатура передана браузеру');
    } else {
      active = true;
      keyboard.textContent = 'Отпустить клавиатуру';
      keyboard.setAttribute('aria-pressed', 'true');
      announce('Клавиатура передана игре');
      canvas.focus();
    }
  });
  var overlayNodes = [bar, document.getElementById('movie'), document.getElementById('movie-tap')];
  var originalParents = overlayNodes.map(function (node) { return node.parentNode; });
  function updateFullscreen() {
    var target = document.fullscreenElement;
    // Browser.requestFullscreen can insert a canvas wrapper and fullscreen it.
    // Move DOM overlays inside that wrapper before it handles this event.
    var wrapper = target && target !== document.documentElement && target !== canvas && target.contains(canvas) ? target : null;
    overlayNodes.forEach(function (node, i) {
      var destination = wrapper || originalParents[i];
      if (node.parentNode !== destination) destination.appendChild(node);
    });
    fullscreen.textContent = document.fullscreenElement ? 'Выйти из полного экрана' : 'На весь экран';
  }
  async function requestPageFullscreen(options) {
    if (!document.documentElement.requestFullscreen) throw new Error('Полноэкранный режим недоступен');
    if (document.fullscreenElement === document.documentElement) return;
    return document.documentElement.requestFullscreen(options);
  }
  // Emscripten SDL requests fullscreen on the canvas; use the page so the
  // controls and movie overlays stay visible in the fullscreen top layer.
  if (canvas.requestFullscreen) {
    canvas.requestFullscreen = function (options) { return requestPageFullscreen(options).catch(function () { announce('Не удалось включить полный экран'); }); };
  }
  fullscreen.addEventListener('click', async function () {
    try {
      if (document.fullscreenElement) await document.exitFullscreen();
      else await requestPageFullscreen();
      announce('');
    } catch (_) { announce('Не удалось включить полный экран'); }
  });
  document.addEventListener('fullscreenchange', updateFullscreen);
  document.addEventListener('fullscreenerror', function () { announce('Не удалось включить полный экран'); });
  updateFullscreen();
})();
