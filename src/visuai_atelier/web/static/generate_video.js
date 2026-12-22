// Generate page in video mode: length (number, slider, from the texts), what depends on the number of chosen
// images (data-rules of #output-row), the H.265 note and the question before sending.
(function () {
  "use strict";

  var HEVC = 'video/mp4; codecs="hvc1.2.4.L153.B0"'; // Main 10, which the services deliver
  var playsHevc = document.createElement("video").canPlayType(HEVC) !== "";
  var texts = JSON.parse(document.getElementById("generate-texts").textContent);
  var named = null; // seconds the texts name (prompt_length.js)
  var follows = false; // the length is the one the texts name, and changes with the model's limits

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

  function byHand() {
    return document.querySelector("form.job-card").elements.length_by_hand;
  }

  // The prompt goes first, then the text after it, then the one before it; never the roles, whose times belong to the
  // images. True when they name another length than before.
  function readTexts() {
    var before = named;
    var around = window.promptCard.texts();
    named = window.promptLength(document.getElementById("prompt").value) ||
      (around.omitAfter ? null : window.promptLength(around.after)) ||
      (around.omitBefore ? null : window.promptLength(around.before));
    return named !== before;
  }

  function followTexts() {
    if (follows) {
      setLength(allowed(named, Math.ceil));
    }
    var max = allowed(Infinity, Math.floor);
    var note = document.getElementById("length-note");
    note.hidden = named === null || named <= max;
    note.textContent = note.hidden ? "" : texts.overLength.replace("{length}", named).replace("{max}", max);
  }

  function follow() {
    readTexts();
    follows = named !== null && byHand().value !== "1";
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
    readTexts();
    // A draft or an earlier job brings its own length, which follows the texts only if it is the one named there; else
    // it counts as chosen by hand. Before the draft is back, the field still shows another length.
    if (!restoring && !follows && named !== null) {
      byHand().value = Number(field.value) === allowed(named, Math.ceil) && byHand().value !== "1" ? "" : "1";
      follow();
    }
    followTexts();
    row().querySelector('[data-chip="aspect"]').hidden = !rules().aspect[Math.min(images, 1)];
  }

  document.addEventListener("input", function (event) {
    var id = event.target.id;
    if (id === "duration" || id === "duration-range") {
      document.getElementById(id === "duration" ? "duration-range" : "duration").value = event.target.value;
      byHand().value = "1";
      follows = false;
    }
  });

  // Other times in the texts end a length by hand; without any the length of the chosen preset counts again.
  document.addEventListener("card:changed", function (event) {
    if (!event.detail.user || (event.detail.what !== "prompt" && event.detail.what !== "texts") || !readTexts()) {
      return;
    }
    var field = document.getElementById("duration");
    var before = field.value;
    var preset = window.atelierCard.chosen;
    byHand().value = "";
    follow();
    if (named === null && preset && preset.duration) {
      setLength(preset.duration);
      fitLength();
    }
    followTexts();
    if (field.value !== before) {
      field.dispatchEvent(new Event("change", { bubbles: true })); // the price is asked for again
    }
  });

  window.clipLength = {
    follow: follow,
    // A draft is put back: its length is compared with the texts once its values are there.
    restart: function () {
      follows = false;
    },
    // The length while it follows the texts, else null.
    fromText: function () {
      return follows ? Number(document.getElementById("duration").value) : null;
    },
  };

  // Capture phase: the corrected length has to be there before htmx asks for the price.
  document.addEventListener("change", function (event) {
    if (event.target.id === "duration" || event.target.id === "duration-range") {
      fitLength();
    }
  }, true);

  /* ---- H.265 ---- */

  function checkHevc() {
    document.getElementById("hevc-note").hidden = playsHevc || rules().hevc.indexOf(tierValue()) === -1;
  }

  document.addEventListener("change", function (event) {
    if (event.target.name === "tier") {
      checkHevc();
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

  function showSendPrice() {
    document.querySelector("#send-dialog .send-price").textContent = document.querySelector("#price > span").textContent;
  }

  document.addEventListener("price:changed", showSendPrice);

  document.addEventListener("htmx:confirm", function (event) {
    if (!event.detail.elt.matches("form.job-card")) {
      return;
    }
    event.preventDefault();
    var dialog = document.getElementById("send-dialog");
    dialog.querySelector(".send-facts").textContent = [chipText("#model-chip"), chipText(".service-chip"), tierValue(),
      document.getElementById("duration").value + " s"].join(" · ");
    showSendPrice();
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
})();
