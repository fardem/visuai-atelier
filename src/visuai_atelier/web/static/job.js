// Job page: Copy puts the prompt on the clipboard, or selects it where the browser offers no clipboard
// (plain http outside localhost); after an Undo in the lightbox the results section loads again.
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

  document.addEventListener("lightbox:restored", function () {
    var section = document.getElementById("job-status");
    if (section && window.htmx) {
      // htmx reports a failed request itself (htmx:sendError)
      window.htmx.ajax("GET", section.getAttribute("data-status"), { target: section, swap: "outerHTML" })
        .catch(function () {});
    }
  });
})();
