// "New project": #new in the address opens the dialog (the main button, the empty state and the project chip
// link there). "Rename project": the pencil on a card. A dialog sent back open after a refused name becomes modal.
(function () {
  "use strict";
  var dialog = document.getElementById("new-project");
  var renaming = document.getElementById("rename-project");
  if (!dialog || typeof dialog.showModal !== "function") {
    return;
  }

  function show(one) {
    if (one.open) {
      one.close(); // open without JavaScript is not modal
    }
    sending(one, false);
    one.showModal();
  }

  function sending(one, sent) {
    one.querySelector("[type=submit]").disabled = sent;
  }

  function showIfAsked() {
    if (window.location.hash === "#new" && !dialog.open) {
      show(dialog);
    }
  }

  // without the hash, the next click on a #new link changes the address again and opens the dialog
  dialog.addEventListener("close", function () {
    if (window.location.hash === "#new") {
      history.replaceState(null, "", window.location.pathname + window.location.search);
    }
  });

  [dialog, renaming].forEach(function (one) {
    one.addEventListener("click", function (event) {
      if (event.target.closest("[data-close]")) {
        one.close();
      }
    });
    one.addEventListener("submit", function () {
      sending(one, true); // a second click would send the name again
    });
    window.addEventListener("pageshow", function () { // after Back
      sending(one, false);
    });
  });

  document.addEventListener("click", function (event) {
    var pencil = event.target.closest(".project-rename");
    if (!pencil) {
      return;
    }
    var field = renaming.querySelector("[name=new_name]");
    var error = renaming.querySelector(".error"); // about the name sent before
    if (error) {
      error.remove();
      field.removeAttribute("aria-invalid");
      field.setAttribute("aria-describedby", "rename-project-hint");
    }
    renaming.querySelector("form").action = pencil.getAttribute("data-action");
    field.value = pencil.getAttribute("data-name");
    show(renaming);
    field.select();
  });

  window.addEventListener("hashchange", showIfAsked);
  if (renaming.open) {
    show(renaming);
  } else if (dialog.open) {
    show(dialog);
  } else {
    showIfAsked();
  }
})();
