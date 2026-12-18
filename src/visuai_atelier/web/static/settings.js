// Settings: a button with data-default-for writes its data-default into the field with that id.
(function () {
  "use strict";
  document.addEventListener("click", function (event) {
    var button = event.target.closest("button[data-default-for]");
    var field = button ? document.getElementById(button.getAttribute("data-default-for")) : null;
    if (field) {
      field.value = button.getAttribute("data-default");
      field.focus();
    }
  });
})();
