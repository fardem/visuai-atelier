// "New project": #new in the address opens the dialog (the main button, the empty state and the project chip
// link there); a dialog sent back open after a refused name becomes modal.
(function () {
  "use strict";
  var dialog = document.getElementById("new-project");
  if (!dialog || typeof dialog.showModal !== "function") {
    return;
  }

  function show() {
    if (dialog.open) {
      dialog.close(); // open without JavaScript is not modal
    }
    dialog.showModal();
  }

  function showIfAsked() {
    if (window.location.hash === "#new" && !dialog.open) {
      show();
    }
  }

  // without the hash, the next click on a #new link changes the address again and opens the dialog
  dialog.addEventListener("close", function () {
    if (window.location.hash === "#new") {
      history.replaceState(null, "", window.location.pathname + window.location.search);
    }
  });

  dialog.addEventListener("click", function (event) {
    if (event.target.closest("[data-close]")) {
      dialog.close();
    }
  });

  window.addEventListener("hashchange", showIfAsked);
  if (dialog.open) {
    show();
  } else {
    showIfAsked();
  }
})();
