// Question before a form with data-confirm is sent, focus on Cancel (Enter or Esc never delete); a button with
// data-confirm-selected asks with the ticked count ({count}), data-confirm-yes names the red button; without
// JavaScript or <dialog> the form is sent unasked.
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
      var ticked = Array.prototype.filter.call(form.elements, function (field) {
        return field.type === "checkbox" && field.checked;
      }).length;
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
