// Job page: a Copy button puts its text on the clipboard, or shows and selects it where the browser offers no
// clipboard (plain http outside localhost); after an Undo in the lightbox the results section loads again.
(function () {
  "use strict";

  function toast(text) {
    if (window.atelierToast) {
      window.atelierToast(text);
    }
  }

  function select(element) {
    var range = document.createRange();
    range.selectNodeContents(element);
    var selection = window.getSelection();
    selection.removeAllRanges();
    selection.addRange(range);
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest("[data-copy]");
    var source = button ? document.getElementById(button.getAttribute("data-copy")) : null;
    if (!source) {
      return;
    }
    var selectInstead = function () {
      source.hidden = false;
      select(source);
      toast(button.getAttribute("data-copy-selected"));
    };
    if (!navigator.clipboard || !navigator.clipboard.writeText) {
      selectInstead();
      return;
    }
    navigator.clipboard.writeText(source.textContent).then(function () {
      toast(button.getAttribute("data-copied"));
    }, selectInstead);
  });

  function reloadStatus() {
    var section = document.getElementById("job-status");
    if (section && window.htmx) {
      // ui.js shows a failed request; the catch keeps the rejected promise out of the console
      window.htmx.ajax("GET", section.getAttribute("data-status"), { target: section, swap: "outerHTML" })
        .catch(function () {});
    }
  }

  document.addEventListener("lightbox:restored", reloadStatus);
  document.addEventListener("lightbox:renamed", reloadStatus);
})();
