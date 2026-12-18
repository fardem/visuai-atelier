// Gallery: "select all" per folder section for moving and deleting, and images dropped anywhere on the page are
// uploaded into the open folder. Without JavaScript the file picker still works. The question
// before deleting is in confirm.js.
(function () {
  "use strict";
  // "Select all" per folder section: ticks the images of that section only.
  Array.prototype.forEach.call(document.querySelectorAll("input.select-section"), function (all) {
    all.parentNode.hidden = false;
    var section = all.closest(".folder-section");
    all.addEventListener("change", function () {
      var boxes = section.querySelectorAll('input[name="names"][form="move-form"]');
      Array.prototype.forEach.call(boxes, function (box) {
        box.checked = all.checked;
      });
    });
  });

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
