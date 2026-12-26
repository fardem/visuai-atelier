// Trash: "Select all" and the selection bar (#trash-form); deleting asks in confirm.js.
(function () {
  "use strict";

  var trash = document.querySelector(".trash");
  var bar = document.getElementById("trash-form");
  if (!trash || !bar) {
    return;
  }
  var all = trash.querySelector(".select-all input");

  function boxes() {
    return Array.prototype.slice.call(trash.querySelectorAll('input[name="ids"]'));
  }

  function showSelection() {
    var count = boxes().filter(function (box) {
      return box.checked;
    }).length;
    bar.hidden = count === 0;
    trash.classList.toggle("is-selecting", count > 0);
    bar.querySelector(".selection-count").textContent = bar.getAttribute("data-count").replace("{count}", count);
    all.checked = count === boxes().length;
  }

  function tick(checked) {
    boxes().forEach(function (box) {
      box.checked = checked;
    });
    showSelection();
  }

  trash.addEventListener("change", function (event) {
    if (event.target === all) {
      tick(all.checked);
    } else if (event.target.matches('input[name="ids"]')) {
      showSelection();
    }
  });

  // While something is selected, a click on an image selects it instead of opening the lightbox
  // (this listener runs before the one of lightbox.js on the document).
  trash.addEventListener("click", function (event) {
    if (bar.hidden || !event.target.closest(".tile-image") || event.target.closest(".tile-tools")) {
      return;
    }
    event.preventDefault();
    var box = event.target.closest(".tile").querySelector('input[name="ids"]');
    box.checked = !box.checked;
    showSelection();
  });

  bar.querySelector("[data-clear]").addEventListener("click", function () {
    tick(false);
  });

  all.parentNode.hidden = false; // without JavaScript there is no bar
  showSelection(); // the browser may have kept ticks on Back
})();
