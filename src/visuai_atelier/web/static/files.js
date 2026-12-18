// Gallery: "select all" for moving and deleting, a question before deleting, and images
// dropped anywhere on the page are uploaded into the open folder. Without JavaScript the
// file picker still works, and deleting goes into the trash without the question.
(function () {
  "use strict";
  // Delete asks first: one image (data-confirm on its form) or the checked ones (data-confirm-selected).
  document.addEventListener("submit", function (event) {
    var button = event.submitter;
    var text = event.target.getAttribute("data-confirm");
    if (button && button.hasAttribute("data-confirm-selected")) {
      var count = document.querySelectorAll('input[name="names"][form="move-form"]:checked').length;
      text = count ? button.getAttribute("data-confirm-selected").replace("{count}", count) : null;
    }
    if (text && !window.confirm(text)) {
      event.preventDefault();
    }
  });

  var all = document.getElementById("select-all");
  if (all) {
    all.parentNode.hidden = false;
    all.addEventListener("change", function () {
      var boxes = document.querySelectorAll('input[name="names"][form="move-form"]');
      Array.prototype.forEach.call(boxes, function (box) {
        box.checked = all.checked;
      });
    });
  }

  var form = document.getElementById("upload-form");
  var zone = document.getElementById("drop-zone");
  if (!form || !zone) {
    return;
  }
  var input = form.querySelector('input[type="file"]');

  function carriesFiles(event) {
    var types = event.dataTransfer && event.dataTransfer.types;
    return !!types && Array.prototype.indexOf.call(types, "Files") !== -1;
  }

  ["dragenter", "dragover"].forEach(function (name) {
    document.addEventListener(name, function (event) {
      if (carriesFiles(event)) {
        event.preventDefault();
        zone.classList.add("active");
      }
    });
  });
  document.addEventListener("dragleave", function (event) {
    if (!event.relatedTarget) {
      zone.classList.remove("active");
    }
  });
  document.addEventListener("drop", function (event) {
    if (!carriesFiles(event)) {
      return;
    }
    event.preventDefault();
    zone.classList.remove("active");
    if (!event.dataTransfer.files.length) {
      return;
    }
    input.files = event.dataTransfer.files;
    if (form.requestSubmit) {
      form.requestSubmit();
    } else {
      form.submit();
    }
  });
})();
