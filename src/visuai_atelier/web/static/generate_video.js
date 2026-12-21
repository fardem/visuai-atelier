// Generate page in video mode: length (number and slider), what depends on the number of chosen images
// (data-rules of #output-row), the H.265 note and the question before sending.
(function () {
  "use strict";

  var HEVC = 'video/mp4; codecs="hvc1.2.4.L153.B0"'; // Main 10, which the services deliver
  var hevcChosen = false;
  var picked = false; // the user changed a chip; a restored draft shows no H.265 note
  var texts = {};

  function row() {
    return document.getElementById("output-row");
  }

  function rules() {
    return JSON.parse(row().getAttribute("data-rules"));
  }

  function tierValue() {
    var radio = row().querySelector('input[name="tier"]:checked');
    return radio ? radio.value : "";
  }

  /* ---- Length ---- */

  function nearest(value, first, last, step) {
    var steps = Math.round((value - first) / step);
    return first + Math.min(Math.max(steps, 0), Math.floor((last - first) / step)) * step;
  }

  function fitLength() {
    var field = document.getElementById("duration");
    var range = document.getElementById("duration-range");
    var wanted = parseFloat(field.value);
    field.value = String(nearest(isNaN(wanted) ? Number(field.min) : wanted,
      Number(field.min), Number(field.max), Number(field.step)));
    range.value = field.value;
  }

  function applyRules() {
    var images = document.querySelectorAll("#selected-references .ref-tile").length;
    var lengths = rules().lengths[Math.min(images, 2)];
    var fixed = lengths[0] === lengths[1];
    var field = document.getElementById("duration");
    var range = document.getElementById("duration-range");
    [field, range].forEach(function (input) {
      input.min = lengths[0];
      input.max = lengths[1];
      input.step = lengths[2];
    });
    field.readOnly = fixed;
    range.hidden = fixed;
    fitLength();
    var applies = rules().aspect[Math.min(images, 1)];
    row().querySelector('[data-chip="aspect"]').hidden = !applies;
    document.getElementById("aspect-follows").hidden = applies;
  }

  document.addEventListener("input", function (event) {
    if (event.target.id === "duration-range") {
      document.getElementById("duration").value = event.target.value;
    } else if (event.target.id === "duration") {
      document.getElementById("duration-range").value = event.target.value;
    }
  });

  // Capture phase: the corrected length has to be there before htmx asks for the price.
  document.addEventListener("change", function (event) {
    if (event.target.id === "duration" || event.target.id === "duration-range") {
      fitLength();
    }
  }, true);

  /* ---- H.265 ---- */

  function checkHevc() {
    var chosen = rules().hevc.indexOf(tierValue()) !== -1;
    var dialog = document.getElementById("hevc-dialog");
    if (chosen && !hevcChosen && picked && !dialog.open) {
      var plays = document.createElement("video").canPlayType(HEVC) !== "";
      dialog.querySelector(".hevc-yes").hidden = !plays;
      dialog.querySelector(".hevc-no").hidden = plays;
      dialog.showModal();
    }
    hevcChosen = chosen;
  }

  document.addEventListener("change", function (event) {
    if (event.target.type === "radio" && event.target.closest("#model-row, #output-row")) {
      picked = true;
      if (event.target.name === "tier") {
        checkHevc();
      }
    }
  });

  document.addEventListener("references:changed", function () {
    applyRules();
    checkHevc();
  });

  /* ---- Question before sending ---- */

  function chipText(selector) {
    var value = document.querySelector(selector + " .chip-value");
    return value ? value.textContent.trim() : "";
  }

  document.addEventListener("htmx:confirm", function (event) {
    if (!event.detail.elt.matches("form.job-card")) {
      return;
    }
    event.preventDefault();
    var dialog = document.getElementById("send-dialog");
    var price = document.querySelector("#price > span:not(.muted)");
    dialog.querySelector(".send-facts").textContent = [chipText("#model-chip"), chipText(".service-chip"), tierValue(),
      document.getElementById("duration").value + " s"].join(" · ");
    dialog.querySelector(".send-price").textContent = price ? price.textContent : texts.priceUnknown;
    dialog.returnValue = "";
    dialog.onclose = function () {
      if (dialog.returnValue === "send") {
        event.detail.issueRequest(true);
      }
    };
    dialog.showModal();
    dialog.querySelector('button[type="submit"]').focus();
  });

  document.addEventListener("click", function (event) {
    var button = event.target.closest ? event.target.closest("#send-dialog [data-close]") : null;
    if (button) {
      button.closest("dialog").close();
    }
  });

  document.addEventListener("DOMContentLoaded", function () {
    texts = JSON.parse(document.getElementById("generate-texts").textContent);
  });
})();
