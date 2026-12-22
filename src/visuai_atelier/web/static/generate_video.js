// Generate page in video mode: length (number, slider, from the texts), what depends on the number of chosen
// images (data-rules of #output-row), the H.265 note and the question before sending.
(function () {
  "use strict";

  var HEVC = 'video/mp4; codecs="hvc1.2.4.L153.B0"'; // Main 10, which the services deliver
  var playsHevc = document.createElement("video").canPlayType(HEVC) !== "";
  var texts = JSON.parse(document.getElementById("generate-texts").textContent);
  var named = null; // seconds the texts name (prompt_length.js)
  var follows = false; // the length is the one the texts name, and changes with the model's limits
  var PAUSE_MS = 600; // while "5–12 seconds" is typed, "5–12 se" names no length or a shorter one
  var pause = null; // runs until such a change counts
  var taken = false; // the texts have changed since the draft was put back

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
    if (follows && named !== null) {
      setLength(allowed(named, Math.ceil));
    }
    var max = allowed(Infinity, Math.floor);
    var note = document.getElementById("length-note");
    note.hidden = named === null || named <= max;
    note.textContent = note.hidden ? "" : texts.overLength.replace("{length}", named).replace("{max}", max);
  }

  function follow() {
    stopPause();
    readTexts();
    follows = named !== null && byHand().value !== "1";
  }

  function stopPause() {
    clearTimeout(pause);
    pause = null;
  }

  function presetLength() {
    var preset = window.atelierCard.chosen;
    if (named === null && preset && preset.values && preset.values.duration) {
      setLength(preset.values.duration);
      fitLength();
    }
  }

  // True when action() has changed the length; the price is then asked for by a change event.
  function changes(action) {
    var field = document.getElementById("duration");
    var before = field.value;
    action();
    return field.value !== before;
  }

  function askPrice() {
    document.getElementById("duration").dispatchEvent(new Event("change", { bubbles: true }));
  }

  // Other times in the texts end a length by hand; without any the length of the chosen preset counts again.
  function takeTexts() {
    taken = true;
    byHand().value = "";
    follow();
    presetLength();
    followTexts();
  }

  function endPause() {
    if (pause !== null && changes(takeTexts)) {
      askPrice();
    }
  }

  // Blocks the resolutions that the chosen images exclude. True when the chosen one was among them: the next lower one
  // that they allow takes its place.
  function blockTiers(blocked) {
    var radios = Array.prototype.slice.call(row().querySelectorAll('input[name="tier"]'));
    var allowed = radios.filter(function (radio) {
      radio.disabled = blocked.indexOf(radio.value) !== -1;
      return !radio.disabled;
    });
    var chosen = radios.filter(function (radio) {
      return radio.checked;
    })[0];
    if (!chosen || !chosen.disabled) {
      return false;
    }
    var next = allowed.filter(function (radio) {
      return radios.indexOf(radio) < radios.indexOf(chosen);
    }).pop() || allowed[0];
    next.checked = true;
    row().querySelector('[data-chip="tier"] .chip-value').textContent = next.getAttribute("data-label"); // as in ui.js
    return true;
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
    if (restoring && taken) {
      presetLength();
    }
    // A draft or an earlier job brings its own length, which follows the texts only if it is the one named there; else
    // it counts as chosen by hand. Before the draft is back, the field still shows another length.
    if (!restoring && !follows && named !== null) {
      byHand().value = Number(field.value) === allowed(named, Math.ceil) && byHand().value !== "1" ? "" : "1";
      follow();
    }
    followTexts();
    var aspect = row().querySelector('[data-chip="aspect"]');
    if (aspect) {
      aspect.hidden = !rules().aspect[Math.min(images, 1)];
    }
    // While a draft is put back, the row still shows other values.
    if (!restoring && blockTiers(rules().blocked[Math.min(images, 2)])) {
      askPrice();
    }
  }

  document.addEventListener("input", function (event) {
    var id = event.target.id;
    if (id === "duration" || id === "duration-range") {
      document.getElementById(id === "duration" ? "duration-range" : "duration").value = event.target.value;
      byHand().value = "1";
      follows = false;
      stopPause();
      followTexts();
    }
  });

  document.addEventListener("card:changed", function (event) {
    if (!event.detail.user || (event.detail.what !== "prompt" && event.detail.what !== "texts")) {
      return;
    }
    var before = named;
    var waits = pause !== null;
    if (readTexts()) {
      waits = before !== null && (named === null || named < before);
      if (!waits && changes(takeTexts)) {
        askPrice();
      }
    }
    if (waits) {
      clearTimeout(pause);
      pause = setTimeout(endPause, PAUSE_MS);
    }
  });

  window.addEventListener("pagehide", function () {
    if (pause !== null) {
      takeTexts();
      window.atelierCard.save();
    }
  });

  window.clipLength = {
    follow: follow,
    // After a script has changed the texts; true when the length is another one now.
    update: function () {
      return readTexts() && changes(takeTexts);
    },
    follows: function () {
      return follows;
    },
    // A draft is put back: unless its length followed the texts, both are compared once its values are there.
    restart: function (followed) {
      taken = false;
      follows = follows && followed;
    },
    // The length while it follows the texts, else null.
    fromText: function () {
      return follows || pause !== null ? Number(document.getElementById("duration").value) : null;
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

  function showSendFacts() {
    document.querySelector("#send-dialog .send-facts").textContent = [chipText("#model-chip"), chipText(".service-chip"),
      tierValue(), document.getElementById("duration").value + " s"].join(" · ");
  }

  document.addEventListener("price:changed", showSendPrice);

  // An upload that ends while the question is open adds a reference, which can change the length.
  document.addEventListener("card:changed", showSendFacts);

  document.addEventListener("htmx:confirm", function (event) {
    if (!event.detail.elt.matches("form.job-card")) {
      return;
    }
    event.preventDefault();
    endPause();
    var dialog = document.getElementById("send-dialog");
    showSendFacts();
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
