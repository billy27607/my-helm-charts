// Added to the pendant's index.html by the xcarve chart: a dead-man switch
// for hold-to-move (smooth jog).
//
// Pendant 1.2.0 keeps sending short jog moves until the tile's release
// ("up") reaches it, and its release handling is unreliable: lifting a
// finger after it slid off the tile throws, pointercancel is wired to the
// wrong tile, and all tiles share one state object. A lost release jogged
// the machine to the end of the axis. The chart patches the pendant's jog
// loop to ask xcJogAllowed() before each move and stop when nothing is
// pressed, whatever happened to the tile's own events.
(function () {
  var pressed = new Set();
  function press(e) { pressed.add(e.pointerId); }
  function release(e) { pressed.delete(e.pointerId); }
  function releaseAll() { pressed.clear(); }
  window.addEventListener('pointerdown', press, true);
  window.addEventListener('pointerup', release, true);
  window.addEventListener('pointercancel', release, true);
  // A mouse released outside the window sends no pointerup
  window.addEventListener('pointermove', function (e) {
    if (e.pointerType === 'mouse' && e.buttons === 0) release(e);
  }, true);
  document.addEventListener('mouseleave', releaseAll, true);
  // Touches: when the last finger lifts, nothing is pressed
  function touchesGone(e) { if (!e.touches || e.touches.length === 0) releaseAll(); }
  window.addEventListener('touchend', touchesGone, true);
  window.addEventListener('touchcancel', touchesGone, true);
  // Tab switched, app backgrounded, screen locked
  window.addEventListener('blur', releaseAll);
  window.addEventListener('pagehide', releaseAll);
  document.addEventListener('visibilitychange', function () {
    if (document.hidden) releaseAll();
  });
  window.xcJogAllowed = function () { return pressed.size > 0; };
})();
