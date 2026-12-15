// Added to the pendant's index.html by the xcarve chart. No pendant action
// opens a page, so this opens camera.html in its own tab when the CAMERA tile
// is tapped. The pendant renders each tile as div.cell with the button's
// description as aria-label; scripts/xcarve-pendant-layout.py gives the
// CAMERA tile the description below.
document.addEventListener('click', function (e) {
  var cell = e.target.closest && e.target.closest('.cell[aria-label="Open camera"]');
  if (cell && !cell.classList.contains('disabled')) {
    window.open('camera.html', 'xcarve-camera');
  }
}, true);
