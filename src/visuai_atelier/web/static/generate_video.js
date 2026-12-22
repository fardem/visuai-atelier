// Generate page in video mode: length (number, slider, from the prompt), what depends on the number of chosen
// images (data-rules of #output-row), the H.265 note and the question before sending.
(function () {
  "use strict";

  var HEVC = 'video/mp4; codecs="hvc1.2.4.L153.B0"'; // Main 10, which the services deliver
  var hevcChosen = false;
  var picked = false; // the user changed a chip; a restored draft shows no H.265 note
  var texts = {};
  var named = null; // seconds the prompt names (prompt_length.js)
  var byHand = false; // the user chose the length since the prompt last named another one
  var follows = false; // the length is the one the prompt names, and changes with the model's limits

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

  // The length on the model's steps: Math.round for one typed in, Math.ceil for one that has to suffice.
  function allowed(value, rounding) {
    var field = document.getElementById("duration");
    var first = Number(field.min);
    var step = Number(field.step);
    var steps = rounding((value - first) / step);
    return first + Math.min(Math.max(steps, 0), Math.floor((Number(field.max) - first) / step)) * step;
  }

  function setLength(value) {
    document.getElementById("duration").value = String(value);
    document.getElementById("duration-range").value = String(value);
  }

  function fitLength() {
    var wanted = parseFloat(document.getElementById("duration").value);
    setLength(allowed(isNaN(wanted) ? 0 : wanted, Math.round));
  }

  // Reads the prompt; true when it names another length than before.
  function readPrompt() {
    var before = named;
    named = window.promptLength(document.querySelector("textarea[data-autogrow]").value);
    byHand = byHand && named === before;
    return named !== before;
  }

  function followPrompt() {
    if (follows) {
      setLength(allowed(named, Math.ceil));
    }
    var max = allowed(Infinity, Math.floor);
    var note = document.getElementById("length-note");
    note.hidden = named === null || named <= max;
    note.textContent = note.hidden ? "" : texts.overLength.replace("{length}", named).replace("{max}", max);
  }

  function applyRules(restoring) {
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
    readPrompt();
    // A draft or an earlier job brings its own length; it follows the prompt only if it is the one named there.
    follows = named !== null && !byHand && ((follows && !restoring) || Number(field.value) === allowed(named, Math.ceil));
    followPrompt();
    row().querySelector('[data-chip="aspect"]').hidden = !rules().aspect[Math.min(images, 1)];
  }

  document.addEventListener("input", function (event) {
    var id = event.target.id;
    if (id === "duration" || id === "duration-range") {
      document.getElementById(id === "duration" ? "duration-range" : "duration").value = event.target.value;
      byHand = true;
      follows = false;
    } else if (event.target.matches("textarea[data-autogrow]") && readPrompt()) {
      var field = document.getElementById("duration");
      var before = field.value;
      follows = named !== null;
      followPrompt();
      if (field.value !== before) {
        field.dispatchEvent(new Event("change", { bubbles: true })); // the price is asked for again
      }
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

  document.addEventListener("references:changed", function (event) {
    applyRules(event.detail.restoring);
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
