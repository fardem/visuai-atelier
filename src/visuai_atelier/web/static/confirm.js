// A question before deleting, in a dialog with the focus on Cancel: Enter or Esc never delete.
// Forms with data-confirm ask before they are sent; a button with data-confirm-selected asks with
// the number of images ticked for its form ({count}); data-confirm-yes names the red button.
// Without JavaScript, or in a browser without <dialog>, the form is sent without the question.
(function () {
  "use strict";
  var dialog = document.getElementById("confirm-dialog");
  if (!dialog || typeof dialog.showModal !== "function") {
    return;
  }
  var text = dialog.querySelector(".confirm-text");
  var yes = dialog.querySelector(".confirm-yes");
  var no = dialog.querySelector(".confirm-no");
  var yesDefault = yes.textContent;
  var pending = null;

  document.addEventListener("submit", function (event) {
    var form = event.target;
    var button = event.submitter || null;
    if (form.dataset.confirmed === "1") {
      delete form.dataset.confirmed;
      return;
    }
    var question = form.getAttribute("data-confirm");
    var yesLabel = form.getAttribute("data-confirm-yes");
    if (button && button.hasAttribute("data-confirm-selected")) {
      var ticked = form.id ? document.querySelectorAll('input[name="names"][form="' + form.id + '"]:checked').length : 0;
      question = ticked ? button.getAttribute("data-confirm-selected").replace("{count}", ticked) : null;
      yesLabel = button.getAttribute("data-confirm-yes");
    }
    if (!question) {
      return;
    }
    event.preventDefault();
    pending = { form: form, button: button };
    text.textContent = question;
    yes.textContent = yesLabel || yesDefault;
    dialog.showModal();
    no.focus();
  });

  no.addEventListener("click", function () {
    dialog.close();
  });
  dialog.addEventListener("close", function () {
    pending = null;
  });
  yes.addEventListener("click", function () {
    var chosen = pending;
    dialog.close();
    if (!chosen) {
      return;
    }
    chosen.form.dataset.confirmed = "1";
    if (!chosen.form.requestSubmit) {
      chosen.form.submit();
    } else if (chosen.button) {
      chosen.form.requestSubmit(chosen.button);
    } else {
      chosen.form.requestSubmit();
    }
  });
})();
