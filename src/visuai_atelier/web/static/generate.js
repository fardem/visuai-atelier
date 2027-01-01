// Generate page: job card, library, uploads and the draft; handlers sit on the document because htmx replaces
// #model-row, #output-row and #generate-main. See also roles.js, prompt_card.js, entries.js and drafts.js.
(function () {
  "use strict";

  var WIDTH_KEY = "atelier.cardShare"; // percent of the row the job card takes; none: the width of app.css
  var CARD_MIN_PX = 600; // as the default width in app.css; narrower, the model chip cuts the model name
  var LIBRARY_MIN_PX = 420; // two columns of library tiles
  var SAVE_MS = 300; // drafts.js hears of a change at most this often
  var HOLD_MS = 250; // a finger holds a reference this long before it can be dragged
  var MOUSE_START = 5; // pixels the mouse moves with the button down before a drag starts
  var TOUCH_SLOP = 10; // a finger moving this far before the hold ends scrolls the page instead
  var DRAG_EDGE = 28; // pixels: a reference dragged this close to the end of a scrolling row scrolls it
  var DROP_CLEAR_MS = 150; // without a new dragover for this long, the files have left the window
  var UNDO_MS = 10000; // for a message that brings back a replaced draft
  var LIBRARY_DELAY_MS = 300; // the library asks the server this long after the last keystroke or new order
  var SEND_WAIT_MS = 1000; // a click on Generate this soon after another draft or a job started meant the one before

  var texts = {};
  var ready = false; // false while a draft is being put back: no saving in between
  var saveTimer = null;
  var drag = null;
  var pendingFocus = null;
  var dropTimer = null;
  var innerDrag = false;
  var librarySeq = 0;
  var libraryTimer = null;
  var libraryPage = 1; // the page last asked for; its answer can still be on its way
  var askedPaths = []; // the references that the tab Selected was last loaded with
  var rowsSeq = 0; // a later request for the chip rows makes an earlier answer void
  var locked = false; // Generate waits for the values of a preset or a draft
  var sendWait = null; // runs for SEND_WAIT_MS, Generate waits
  var checkedLine = null; // the last ended job line that was compared with the rows
  var chosen = null; // the chosen preset: {id, version, values}
  var drafting = Promise.resolve(); // done when the values of a draft are there
  var pendingFields = null; // the values of a draft that the rows do not show yet
  var uploads = 0; // running ones, Generate waits for their references
  var rowsRequest = null; // the request of a chip for new rows; a job sent before would have the price of the old ones
  var meaning = null; // {frames, paths}: the chosen images before another model or service took them as something else
  var sentPrompt = ""; // the prompt when Generate was pressed
  var typedSince = null; // {text, start, end}: the prompt typed meanwhile, which a refusal must not take away

  /* ---- Lookups ---- */

  function form() {
    return document.querySelector("form.job-card");
  }

  function row() {
    return document.getElementById("selected-references");
  }

  function modelRow() {
    return document.getElementById("model-row");
  }

  function library() {
    return document.querySelector("aside.library");
  }

  function promptField() {
    return document.getElementById("prompt");
  }

  function tiles() {
    var current = row();
    return current ? Array.prototype.slice.call(current.querySelectorAll(".ref-tile")) : [];
  }

  function tilePaths() {
    return tiles().map(function (tile) {
      return tile.getAttribute("data-path");
    });
  }

  function picks() {
    return Array.prototype.slice.call(document.querySelectorAll("input.ref-pick"));
  }

  function tileFor(path) {
    return tiles().filter(function (tile) {
      return tile.getAttribute("data-path") === path;
    })[0];
  }

  function maximum() {
    var current = row();
    var max = current ? parseInt(current.getAttribute("data-max"), 10) : NaN;
    return isNaN(max) ? 16 : max;
  }

  function checkedValue(name) {
    var radio = document.querySelector('input[type="radio"][name="' + name + '"]:checked');
    return radio ? radio.value : "";
  }

  function fill(text, values) {
    Object.keys(values).forEach(function (key) {
      text = text.replace("{" + key + "}", function () { // as a string "$&" in a name would stand for the match
        return String(values[key]);
      });
    });
    return text;
  }

  // Same grouping as grouped() in web/deps.py: a narrow no-break space every three digits.
  function grouped(number) {
    return String(number).replace(/\B(?=(\d{3})+(?!\d))/g, "\u202f");
  }

  function thumbUrl(path) {
    var project = form().getAttribute("data-project");
    return "/thumbs/" + encodeURIComponent(project) + "/" + encodeURIComponent(path).replace(/%2F/g, "/");
  }

  function notSelectedText(count) {
    if (extending()) {
      return fill(texts.notSelectedExtend, { count: count });
    }
    var max = maximum();
    if (max === 0) {
      return fill(texts.notSelectedNoReferences, { count: count });
    }
    return max === 1 ? fill(texts.notSelectedOne, { count: count })
      : fill(texts.notSelected, { count: count, max: max });
  }

  function toast(text, options) {
    if (window.atelierToast) {
      window.atelierToast(text, options);
    }
  }

  // For entries.js and generate_video.js; user: the user changed it, not a script.
  function notify(what, user) {
    document.dispatchEvent(new CustomEvent("card:changed", { detail: { what: what, user: user } }));
  }

  function showNote(id, text) {
    var note = document.getElementById(id);
    if (note) {
      note.hidden = !text;
      note.textContent = text || "";
    }
  }

  /* ---- Limits, numbers and the Generate button ---- */

  function asFrames() {
    return modelRow().getAttribute("data-frames") === "true";
  }

  function extending() {
    return modelRow().getAttribute("data-extend") === "true";
  }

  // A clip in the row is always there to be extended; the rows follow it (syncExtending).
  function holdsClip() {
    return tilePaths().some(function (path) {
      return /\.(mp4|mov)$/i.test(path); // VIDEO_EXTS in gallery.py
    });
  }

  // "Start" and "End" for a clip's frames, else the name the model knows the image by.
  function placeName(index) {
    if (extending()) {
      return texts.clip;
    }
    if (asFrames() && index < maximum()) {
      return index ? texts.end : texts.start;
    }
    return window.promptText.mentionName(modelRow().getAttribute("data-mention"), index + 1);
  }

  // The chosen model's reference limit and texts onto the row and the library note.
  function applyLimits() {
    var fields = modelRow();
    var current = row();
    if (!fields || !current) {
      return;
    }
    current.setAttribute("data-max", fields.getAttribute("data-max-references"));
    var full = document.querySelector(".library-full");
    if (full) {
      full.textContent = fields.getAttribute("data-limit-text");
    }
    var strip = current.closest(".ref-strip");
    strip.querySelector(".if-empty").textContent = fields.getAttribute("data-refs-empty");
    strip.querySelector(".if-filled").textContent = fields.getAttribute("data-refs-hint");
    var frames = asFrames();
    strip.classList.toggle("is-frames", frames);
    var add = strip.querySelector(".ref-add");
    add.querySelector("span").textContent = !frames ? texts.chooseFiles : tiles().length ? texts.endFrame : texts.startFrame;
    add.hidden = maximum() > 0 && tiles().length >= maximum();
    promptField().placeholder = fields.getAttribute("data-prompt-placeholder");
  }

  // Only a button this script disabled is enabled again: without an API key it stays disabled.
  function blockSubmit(blocked) {
    var current = form();
    var button = current ? current.querySelector('button[type="submit"]') : null;
    if (!button) {
      return;
    }
    if (blocked && !button.disabled) {
      button.disabled = true;
      button.setAttribute("data-limit-blocked", "");
    } else if (!blocked && button.hasAttribute("data-limit-blocked")) {
      button.removeAttribute("data-limit-blocked");
      button.disabled = false;
    }
  }

  // Names the highest number in the sent text that no chosen image has; it blocks nothing, since a text can mean
  // something else by it.
  function mentionNote() {
    if (asFrames()) {
      return "";
    }
    var mention = modelRow().getAttribute("data-mention");
    var numbers = mention.split("{n}").map(function (part) {
      return part.replace(/[\\^$.*+?()[\]{}|]/g, "\\$&");
    }).join("(\\d+)(?!\\w|:\\d)"); // neither "image 16:9" nor "image 4K"
    var found = Array.from(window.promptText.compose(window.promptCard.data()).matchAll(new RegExp(numbers, "gi")),
      function (match) {
        return Number(match[1]);
      });
    var highest = Math.max.apply(null, [0].concat(found));
    var count = tiles().length;
    return highest <= count ? ""
      : fill(texts.mentionMissing, { name: window.promptText.mentionName(mention, highest), count: count });
  }

  // References past the model's limit, missing references and a prompt longer than the model takes
  // are marked and block Generate, as does a missing image that the model needs; nothing is removed or shortened.
  function checkLimits() {
    var fields = modelRow();
    if (!fields) {
      return;
    }
    var max = maximum();
    var list = tiles();
    var extra = Math.max(0, list.length - max);
    list.forEach(function (tile, index) {
      tile.classList.toggle("over-limit", index >= max);
    });
    showNote("reference-over", extra ? fill(fields.getAttribute("data-over-references-text"), { max: max, extra: extra }) : "");
    showNote("mention-over", mentionNote());
    var needed = list.length ? "" : fields.getAttribute("data-needed-text");
    showNote("reference-needed", needed);
    var missing = list.some(function (tile) {
      return tile.classList.contains("is-missing");
    });
    var missingNote = document.getElementById("reference-missing");
    if (missingNote) {
      missingNote.hidden = !missing;
    }
    var maxPrompt = parseInt(fields.getAttribute("data-max-prompt"), 10);
    var length = window.promptCard.lengths();
    var tooLong = length.sent > maxPrompt;
    var added = length.sent - length.typed;
    var values = { length: grouped(length.sent), added: grouped(added), max: grouped(maxPrompt) };
    showNote("prompt-over",
      tooLong ? fill(added ? texts.overSent : fields.getAttribute("data-over-prompt-text"), values) : "");
    var count = document.getElementById("prompt-count");
    count.textContent = values.length + " / " + values.max;
    count.classList.toggle("is-over", tooLong);
    var counter = count.closest(".chip-button");
    if (!length.sent && counter.getAttribute("aria-expanded") === "true") {
      counter.click(); // ui.js closes the panel; a disabled button takes no click
    }
    counter.disabled = !length.sent;
    if (!document.getElementById("sent-panel").hidden) {
      window.promptCard.drawSent(texts.parts);
    }
    blockSubmit(extra > 0 || !!needed || missing || tooLong || locked || sendWait !== null || rowsRequest !== null ||
      uploads > 0 || extending() !== holdsClip());
  }

  function holdGenerate() {
    clearTimeout(sendWait);
    sendWait = setTimeout(function () {
      sendWait = null;
      checkLimits();
    }, SEND_WAIT_MS);
    checkLimits();
  }

  function showClear() {
    var field = promptField();
    var clear = document.querySelector('[data-action="clear-draft"]');
    if (clear && field) {
      clear.hidden = !field.value && tiles().length === 0;
    }
  }

  // Numbers in the row and on the library tiles, the counter, the limit; setChanged dispatches change on the
  // form, which makes #price ask for the price again.
  function refresh(setChanged) {
    var current = row();
    if (!current) {
      return;
    }
    applyLimits();
    var list = tiles();
    var max = maximum();
    var full = list.length >= max;
    var numbers = {};
    list.forEach(function (tile, index) {
      tile.querySelector(".ref-number").textContent = placeName(index);
      numbers[tile.getAttribute("data-path")] = index + 1;
    });
    picks().forEach(function (box) {
      var number = numbers[box.value];
      var tile = box.closest(".tile");
      box.checked = !!number;
      box.disabled = !number && full;
      if (tile) {
        tile.classList.toggle("is-dimmed", !number && full);
        tile.querySelector(".ref-badge").textContent = number ? String(number) : "";
      }
    });
    var note = document.querySelector(".library-full");
    if (note) {
      note.hidden = !full;
    }
    var counter = document.getElementById("reference-count");
    if (counter) {
      counter.textContent = list.length + "/" + max;
    }
    var chosenCount = document.getElementById("selected-count");
    if (chosenCount) {
      chosenCount.textContent = String(list.length);
      followReferences();
    }
    var strip = current.closest(".ref-strip");
    strip.classList.toggle("is-empty", list.length === 0);
    strip.classList.toggle("no-references", max === 0);
    current.style.setProperty("--columns", Math.min(list.length, 5)); // so few tiles leave their room to .ref-add
    window.cardRoles.draw(texts);
    showClear();
    showMeaning();
    checkLimits();
    document.dispatchEvent(new CustomEvent("references:changed", // generate_video.js, before the price is asked for
      { detail: { restoring: !ready } }));
    if (setChanged && form()) {
      form().dispatchEvent(new Event("change", { bubbles: true }));
    }
    window.promptCard.layout();
    notify("references", setChanged === true && ready);
    scheduleSave();
    syncExtending();
  }

  // Other models and chips belong to the form as soon as the clip comes or goes.
  function syncExtending() {
    if (ready && !locked && extending() !== holdsClip()) {
      loadRows(withPreset(chipFields()));
    }
  }

  /* ---- Price ---- */

  // #price shows the last answer. While a new one is on its way, the old price belongs to other settings:
  // it goes, and with it estimated_cost, which would be stored with the job.
  function showPriceNote(text) {
    var note = document.createElement("span");
    note.className = "muted";
    note.textContent = text;
    document.getElementById("price").replaceChildren(note);
  }

  function priceChanged() {
    document.dispatchEvent(new CustomEvent("price:changed")); // the question before sending in generate_video.js
  }

  document.addEventListener("htmx:beforeRequest", function (event) {
    if (event.target.id === "price") {
      showPriceNote(texts.priceLoading);
      priceChanged();
    } else if (event.target.closest("#model-row, #output-row")) {
      rowsRequest = event.detail.xhr;
      checkLimits();
    } else if (event.target === form()) {
      sentPrompt = promptField().value;
    }
  });

  document.addEventListener("htmx:afterRequest", function (event) {
    if (event.target.id === "price") {
      if (!event.detail.successful) {
        showPriceNote(texts.priceUnknown);
      }
      priceChanged();
    } else if (event.detail.xhr === rowsRequest) {
      rowsRequest = null;
      if (!event.detail.successful) {
        showPriceNote(texts.priceUnknown); // the chip shows a value that the price does not know
        priceChanged();
      }
      checkLimits();
    }
  });

  document.addEventListener("htmx:beforeSwap", function (event) {
    if (event.detail.shouldSwap && event.detail.target.id === "generate-main") {
      var field = promptField();
      typedSince = field.value === sentPrompt ? null
        : { text: field.value, start: field.selectionStart, end: field.selectionEnd };
      rowsRequest = null; // its answer finds no chip any more
    }
  });

  // Before htmx asks for the price: a time in this text sets the length of the clip.
  document.addEventListener("htmx:afterSwap", function (event) {
    if (event.target.id === "generate-main" && typedSince !== null) {
      promptField().value = typedSince.text;
      if (document.activeElement === promptField()) {
        promptField().setSelectionRange(typedSince.start, typedSince.end);
      }
      typedSince = null;
      refresh(false);
      scheduleSave();
    }
  });

  // No hx-swap-oob: an answer for a row that is gone would look for its services in the new one.
  document.addEventListener("htmx:afterSwap", function (event) {
    if (event.target.id === "price") {
      Array.prototype.forEach.call(event.target.querySelectorAll("[data-service-price]"), function (price) {
        var place = document.getElementById("service-price-" + price.getAttribute("data-service-price"));
        if (place) {
          place.textContent = price.textContent;
        }
      });
    }
  });

  /* ---- Frames that become references, or the other way round ---- */

  // The note stays until the images change or are again what they were before.
  function showMeaning() {
    if (meaning && meaning.paths !== tilePaths().join("\n")) {
      meaning = null;
    }
    var count = Math.min(tiles().length, maximum());
    var text = "";
    if (meaning && count && meaning.frames !== asFrames()) {
      text = !asFrames() ? (count > 1 ? texts.nowReferences : texts.nowReference)
        : count > 1 ? texts.nowFrames : texts.nowStart;
    }
    showNote("reference-meaning", text);
  }

  function chosenAs(inputs) {
    return inputs && inputs !== "extend" ? { frames: inputs === "frames", paths: tilePaths().join("\n") } : null; // clips only
  }

  document.addEventListener("change", function (event) {
    if (event.target.name === "inputs") {
      meaning = null; // chosen by the user
    }
  });

  // The field and not the row: a click on another model can end the request that would bring the row of the input.
  function keepMeaning() {
    var inputs = form() && form().elements.inputs;
    if (inputs && !meaning && maximum()) {
      meaning = chosenAs(inputs.value);
    }
  }

  document.addEventListener("htmx:beforeSwap", function (event) {
    if (["model-row", "generate-main"].indexOf(event.detail.target.id) >= 0) {
      keepMeaning();
    }
  });

  /* ---- Reference row ---- */

  function newTile(path, src) {
    var template = document.getElementById("ref-tile-template");
    var tile = template.content.firstElementChild.cloneNode(true);
    tile.setAttribute("data-path", path);
    tile.setAttribute("title", path);
    tile.querySelector('input[name="references"]').value = path;
    tile.querySelector(".name").textContent = path;
    tile.querySelector("img").src = src || thumbUrl(path);
    window.cardRoles.fillTile(tile);
    return tile;
  }

  // false when the row is full; a reference already in the row counts as added
  function addReference(path, src) {
    var current = row();
    if (!current || !path) {
      return false;
    }
    if (tileFor(path)) {
      return true;
    }
    if (tiles().length >= maximum()) {
      return false;
    }
    current.appendChild(newTile(path, src));
    return true;
  }

  // A draft may hold more references than the model takes: they are kept and marked, as after a model change.
  function setReferences(paths) {
    tiles().forEach(function (tile) {
      tile.remove();
    });
    var current = row();
    paths.forEach(function (path) {
      if (typeof path === "string" && path && !tileFor(path)) {
        current.appendChild(newTile(path));
      }
    });
  }

  function libraryThumb(box) {
    var img = box.closest(".tile") ? box.closest(".tile").querySelector("img") : null;
    return img && img.complete && img.naturalWidth ? img.currentSrc || img.src : "";
  }

  document.addEventListener("change", function (event) {
    var box = event.target;
    if (!box.classList || !box.classList.contains("ref-pick") || !row()) {
      return;
    }
    var tile = tileFor(box.value);
    if (box.checked && !tile && !addReference(box.value, libraryThumb(box))) {
      box.checked = false;
    } else if (!box.checked && tile) {
      tile.remove();
    }
    refresh(true);
  });

  function moveTile(tile, before) {
    row().insertBefore(tile, before);
    dropRefusal();
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest ? event.target.closest(".ref-tile [data-action]") : null;
    var current = row();
    if (!button || !current || !current.contains(button)) {
      return;
    }
    var tile = button.closest(".ref-tile");
    if (button.getAttribute("data-action") === "first") {
      moveTile(tile, current.firstElementChild);
      refresh(false);
    } else if (button.getAttribute("data-action") === "remove") {
      tile.remove();
      refresh(true);
    }
  });

  // A focused reference moves one place with the left and right arrow keys.
  document.addEventListener("keydown", function (event) {
    var tile = event.target;
    var current = row();
    if (!current || !tile.classList || !tile.classList.contains("ref-tile") || tile.parentNode !== current) {
      return;
    }
    if (event.key === "ArrowLeft" && tile.previousElementSibling) {
      moveTile(tile, tile.previousElementSibling);
      tile.focus();
    } else if (event.key === "ArrowRight" && tile.nextElementSibling) {
      moveTile(tile.nextElementSibling, tile);
    } else if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") {
      return;
    }
    event.preventDefault();
    refresh(false);
  });

  // The browser shows a cached thumbnail of a deleted file without asking, so each tile in the row asks the server
  // once. Only 404 stands for a moved or deleted file; the share or the connection can be gone too.
  function verifyTile(tile) {
    var src = tile.querySelector("img").getAttribute("src");
    if (!src || tile.hasAttribute("data-verified")) {
      return;
    }
    tile.setAttribute("data-verified", "");
    fetch(src, { cache: "no-cache", credentials: "same-origin" }).then(function (response) {
      if (response.status === 404) {
        tile.classList.add("is-missing");
        checkLimits();
      }
    }, function () {}); // without a connection nothing is known
  }

  function verifyTiles() {
    tiles().forEach(verifyTile);
  }

  // Image errors do not bubble, so the listener captures them.
  document.addEventListener("error", function (event) {
    var tile = event.target.tagName === "IMG" ? event.target.closest(".ref-tile") : null;
    if (tile) {
      verifyTile(tile);
    }
  }, true);

  /* ---- Dragging references with mouse, pen or finger ---- */
  // The mouse drags at once, a finger only after a short hold, so a swipe over the row scrolls the page.

  function startDrag() {
    var tile = drag.tile;
    var box = tile.getBoundingClientRect();
    var ghost = tile.cloneNode(true);
    ghost.classList.add("ref-ghost");
    ghost.removeAttribute("tabindex");
    ghost.setAttribute("aria-hidden", "true");
    Array.prototype.forEach.call(ghost.querySelectorAll("[name]"), function (field) {
      field.removeAttribute("name");
    });
    ghost.style.left = box.left + "px";
    ghost.style.top = box.top + "px";
    ghost.style.width = box.width + "px";
    document.body.appendChild(ghost);
    tile.classList.add("dragging");
    document.body.classList.add("ref-dragging");
    drag.ghost = ghost;
    drag.active = true;
    try {
      tile.setPointerCapture(drag.pointerId);
    } catch (error) {
      // the pointer is already gone; the next pointer event ends the drag
    }
    follow();
  }

  // The row scrolls while the pointer rests at its upper or lower end.
  function scrollRow() {
    clearTimeout(drag.scrollTimer);
    var line = row().parentNode;
    var box = line.getBoundingClientRect();
    var step = drag.lastY < box.top + DRAG_EDGE ? -8 : drag.lastY > box.bottom - DRAG_EDGE ? 8 : 0;
    var before = line.scrollTop;
    line.scrollTop += step;
    if (line.scrollTop !== before) {
      drag.scrollTimer = setTimeout(follow, 16);
    }
  }

  function follow() {
    drag.ghost.style.transform = "translate(" + (drag.lastX - drag.x) + "px, " + (drag.lastY - drag.y) + "px)";
    var current = row();
    if (!current || drag.tile.parentNode !== current) {
      return; // an htmx swap replaced the row during the drag
    }
    var area = current.getBoundingClientRect();
    if (drag.lastY < area.top - 60 || drag.lastY > area.bottom + 60) {
      return; // far from the row: the reference keeps its place
    }
    scrollRow();
    var nearest = null;
    var best = Infinity;
    tiles().forEach(function (tile) {
      if (tile === drag.tile) {
        return;
      }
      var box = tile.getBoundingClientRect();
      var centerX = box.left + box.width / 2;
      var distance = Math.pow(drag.lastX - centerX, 2) + Math.pow(drag.lastY - (box.top + box.height / 2), 2);
      if (distance < best) {
        best = distance;
        nearest = { tile: tile, centerX: centerX };
      }
    });
    if (!nearest) {
      return;
    }
    var before = drag.lastX < nearest.centerX ? nearest.tile : nearest.tile.nextElementSibling;
    if (before !== drag.tile && before !== drag.tile.nextElementSibling) {
      moveTile(drag.tile, before);
      refresh(false);
    }
  }

  function endDrag() {
    if (!drag) {
      return;
    }
    clearTimeout(drag.timer);
    clearTimeout(drag.scrollTimer);
    if (drag.active) {
      drag.ghost.remove();
      drag.tile.classList.remove("dragging");
      document.body.classList.remove("ref-dragging");
      drag.tile.focus({ preventScroll: true });
      refresh(false);
    }
    drag = null;
  }

  document.addEventListener("pointerdown", function (event) {
    var current = row();
    var tile = event.target.closest ? event.target.closest(".ref-tile") : null;
    if (drag || !current || !tile || tile.parentNode !== current || event.button !== 0 ||
        event.target.closest("button, textarea")) {
      return;
    }
    drag = {
      tile: tile,
      pointerId: event.pointerId,
      touch: event.pointerType !== "mouse",
      x: event.clientX,
      y: event.clientY,
      lastX: event.clientX,
      lastY: event.clientY,
      active: false,
      timer: null,
      scrollTimer: null,
    };
    if (drag.touch) {
      drag.timer = setTimeout(function () {
        if (drag && !drag.active) {
          startDrag();
        }
      }, HOLD_MS);
    }
  });

  document.addEventListener("pointermove", function (event) {
    if (!drag || event.pointerId !== drag.pointerId) {
      return;
    }
    drag.lastX = event.clientX;
    drag.lastY = event.clientY;
    if (!drag.active) {
      var moved = Math.max(Math.abs(drag.lastX - drag.x), Math.abs(drag.lastY - drag.y));
      if (drag.touch && moved > TOUCH_SLOP) {
        endDrag(); // a swipe: let the page scroll
      } else if (!drag.touch && moved >= MOUSE_START) {
        startDrag();
      }
      return;
    }
    event.preventDefault();
    follow();
  });

  document.addEventListener("pointerup", function (event) {
    if (drag && event.pointerId === drag.pointerId) {
      endDrag();
    }
  });

  document.addEventListener("pointercancel", function (event) {
    if (drag && event.pointerId === drag.pointerId) {
      endDrag();
    }
  });

  // While a finger drags, the page must not scroll and no context menu may open.
  document.addEventListener("touchmove", function (event) {
    if (drag && drag.active) {
      event.preventDefault();
    }
  }, { passive: false });

  document.addEventListener("contextmenu", function (event) {
    if (drag && event.target.closest && event.target.closest(".ref-tile") && !event.target.closest("textarea")) {
      event.preventDefault();
    }
  });

  /* ---- Prompt ---- */

  function textChanged() {
    showClear();
    checkLimits();
    window.promptCard.layout();
    scheduleSave();
  }

  document.addEventListener("input", function (event) {
    if (event.target === promptField()) {
      textChanged();
      notify("prompt", true);
    }
  });

  document.addEventListener("texts:changed", function (event) { // prompt_card.js
    textChanged();
    notify("texts", event.detail.user);
  });

  document.addEventListener("roles:changed", function (event) { // roles.js
    textChanged();
    if (event.detail.user) {
      dropRefusal();
    }
  });

  // Before ui.js opens the panel.
  document.addEventListener("click", function (event) {
    if (event.target.closest(".count-chip > .chip-button")) {
      window.promptCard.drawSent(texts.parts);
      window.promptCard.placeSent();
    }
  }, true);

  // A choice in a chip or a length by hand; a length set by generate_video.js is no choice of the user.
  document.addEventListener("change", function (event) {
    if (event.target.closest("#model-row, #output-row")) {
      notify("values", event.isTrusted || event.target.type === "radio");
    }
  });

  /* ---- Library: view, filter, folder, sort, page size, pages ---- */

  // htmx.swap keeps the focus only on elements with an id; chip, radio and page button are found again by role.
  function libraryFocus(shelf) {
    var active = document.activeElement;
    if (!active || active.id || !shelf.contains(active)) {
      return null;
    }
    var chip = active.closest("[data-chip]");
    if (chip) {
      return {
        chip: chip.getAttribute("data-chip"),
        open: chip.querySelector(":scope > .chip-button").getAttribute("aria-expanded") === "true",
        radio: active.type === "radio" ? active.name : null,
      };
    }
    if (active.type === "radio") {
      return { radio: active.name };
    }
    if (active.classList.contains("ref-pick")) {
      return { pick: active.value };
    }
    if (active.hasAttribute("data-page")) {
      return { step: Array.prototype.indexOf.call(shelf.querySelectorAll(".pager-step"), active) };
    }
    return null;
  }

  function restoreLibraryFocus(shelf, state) {
    var target;
    if (state.chip) {
      var button = shelf.querySelector('[data-chip="' + state.chip + '"] > .chip-button');
      if (button && state.open) {
        button.click(); // ui.js opens the panel and keeps track of it
      }
      target = state.radio && button ? button.parentNode.querySelector('input[name="' + state.radio + '"]:checked') : null;
      target = target || button;
    } else if (state.radio) {
      target = shelf.querySelector('input[name="' + state.radio + '"]:checked');
    } else if (state.pick) {
      target = Array.prototype.filter.call(shelf.querySelectorAll("input.ref-pick"), function (pick) {
        return pick.value === state.pick;
      })[0];
    } else {
      var step = state.step === -1 ? null : shelf.querySelectorAll(".pager-step")[state.step];
      target = step && !step.disabled ? step : shelf.querySelector('.pager [aria-current="page"]');
    }
    if (target) {
      target.focus();
    }
  }

  function loadLibrarySoon() {
    librarySeq += 1; // a slow answer must not replace newer text
    libraryPage = 1;
    clearTimeout(libraryTimer);
    libraryTimer = setTimeout(loadLibrary, LIBRARY_DELAY_MS, 1);
  }

  // The tab Selected is loaded again for a new reference or order; a deselected image stays until then.
  function followReferences() {
    var next = 0;
    if (checkedValue("library-view") === "selected" && !tilePaths().every(function (path) {
      next = askedPaths.indexOf(path, next) + 1;
      return next > 0;
    })) {
      loadLibrarySoon();
    }
  }

  // The server answers with the whole library for one page; a later request makes an earlier answer void.
  function loadLibrary(page) {
    var shelf = library();
    if (!shelf) {
      return Promise.resolve();
    }
    clearTimeout(libraryTimer);
    librarySeq += 1;
    libraryPage = page;
    var seq = librarySeq;
    var search = document.getElementById("library-search");
    var query = new URLSearchParams({
      view: checkedValue("library-view"),
      folder: checkedValue("library-folder"),
      q: search ? search.value : "",
      sort: checkedValue("library-sort"),
      size: checkedValue("library-size"),
      page: String(page),
    });
    askedPaths = query.get("view") === "selected" ? tilePaths() : [];
    askedPaths.forEach(function (path) {
      query.append("ref", path);
    });
    var region = document.getElementById("toasts");
    return fetch(shelf.getAttribute("data-url") + "?" + query.toString(), {
      credentials: "same-origin", headers: { Accept: "application/json" }, // 401 instead of the sign-in page
    })
      .then(function (response) {
        if (response.status === 401) {
          window.atelierSignIn();
          throw "";
        }
        if (!response.ok) {
          throw region ? region.getAttribute("data-request-failed").replace("{status}", String(response.status)) : "";
        }
        return response.text();
      }, function () {
        return window.atelierNoAnswer().then(function (text) {
          throw text;
        });
      })
      .then(function (html) {
        if (seq === librarySeq && library()) {
          var focus = libraryFocus(library());
          htmx.swap(library(), html, { swapStyle: "outerHTML" }); // keeps focus and caret of #library-search
          if (focus && library()) {
            restoreLibraryFocus(library(), focus);
          }
          libraryPage = shownPage();
          refresh(false);
        }
      })
      .catch(function (text) {
        if (seq === librarySeq) {
          askedPaths = []; // the next change of the references tries again
          libraryPage = shownPage();
          if (text) {
            toast(String(text), { error: true });
          }
        }
      });
  }

  function shownPage() {
    return parseInt(library().getAttribute("data-page"), 10) || 1;
  }

  function reloadLibrary() {
    return loadLibrary(libraryPage);
  }

  document.addEventListener("job-ended", function () { // finished.js
    if (form() && checkedValue("library-view") === "recent") {
      reloadLibrary();
    }
  });

  // The change event lets ui.js write the chip's value.
  function setFolder(folder) {
    var radio = Array.prototype.filter.call(document.querySelectorAll('input[name="library-folder"]'), function (input) {
      return input.value === folder;
    })[0];
    if (radio && !radio.checked) {
      radio.checked = true;
      radio.dispatchEvent(new Event("change", { bubbles: true }));
    }
  }

  document.addEventListener("change", function (event) {
    var name = event.target.name;
    if (name === "library-view" || name === "library-folder" || name === "library-sort" || name === "library-size") {
      loadLibrary(1);
      scheduleSave();
    } else if (event.target.id === "library-files") {
      upload(event.target.files);
      event.target.value = "";
    } else if (form() && form().contains(event.target)) {
      scheduleSave();
    }
  });

  document.addEventListener("input", function (event) {
    if (event.target.id === "library-search") {
      loadLibrarySoon();
    }
  });

  document.addEventListener("click", function (event) {
    var button = event.target.closest ? event.target.closest("aside.library [data-page]") : null;
    if (button && !button.disabled) {
      loadLibrary(parseInt(button.getAttribute("data-page"), 10));
    }
  });

  /* ---- Uploads from the file explorer ---- */

  function hasFiles(event) {
    var types = event.dataTransfer ? event.dataTransfer.types : null;
    return !innerDrag && !!types && Array.prototype.indexOf.call(types, "Files") !== -1;
  }

  function dropZone(target) {
    return target.closest ? target.closest("form.job-card, aside.library") : null;
  }

  function markDrop(zone) {
    Array.prototype.forEach.call(document.querySelectorAll(".is-drop"), function (element) {
      if (element !== zone) {
        element.classList.remove("is-drop");
      }
    });
    if (zone) {
      zone.classList.add("is-drop");
    }
  }

  function upload(fileList) {
    var files = Array.prototype.slice.call(fileList || []);
    var target = document.querySelector("form.library-upload");
    if (!files.length || !target || !row()) {
      return;
    }
    var data = new FormData();
    var size = 0;
    files.forEach(function (file) {
      data.append("files", file, file.name);
      size += file.size;
    });
    if (size > Number(target.getAttribute("data-max-mb")) * 1024 * 1024) {
      toast(target.getAttribute("data-too-large"), { error: true });
      return;
    }
    var busy = toastBusy();
    uploads += 1;
    checkLimits();
    fetch(target.action, { method: "POST", body: data, headers: { Accept: "application/json" }, credentials: "same-origin" })
      .then(function (response) {
        return response.json().catch(function () {
          return {};
        }).then(function (body) {
          return { status: response.status, ok: response.ok, body: body || {} };
        });
      }, function () {
        return { status: 0, ok: false, body: {} };
      })
      .then(function (result) {
        uploads -= 1; // the only place, so that no answer leaves Generate blocked
        if (busy) {
          busy.remove();
        }
        if (result.ok && Array.isArray(result.body.paths)) {
          uploaded(result.body.paths);
        } else {
          checkLimits();
          uploadFailed(result);
        }
      });
  }

  // Paths come back in upload order; they join the row at the end while it has room.
  function uploaded(paths) {
    var skipped = paths.filter(function (path) {
      return !addReference(path);
    }).length;
    refresh(true);
    var text = fill(texts.uploaded, { count: paths.length });
    toast(skipped ? text + " " + notSelectedText(skipped) : text);
    loadLibrary(1);
  }

  // A 413 without an answer of the app comes from the proxy in front of it: the size is checked before sending.
  function uploadFailed(result) {
    if (result.status === 401 && !document.querySelector("dialog[open]")) { // its text would be lost
      window.atelierSignIn();
      return;
    }
    var some = Array.isArray(result.body.paths) && result.body.paths.length > 0;
    var text = result.body.error ? (some ? "" : texts.uploadFailed + ": ") + result.body.error
      : result.status === 413 ? texts.uploadProxyLimit : texts.uploadFailed;
    Promise.resolve(result.status ? text : window.atelierNoAnswer()).then(function (shown) {
      toast(shown, { error: true });
    });
    if (some) {
      loadLibrary(1); // the files placed before the refusal stay
    }
  }

  function toastBusy() {
    var region = document.getElementById("toasts");
    if (!region) {
      return null;
    }
    var note = document.createElement("div");
    note.className = "toast";
    note.setAttribute("data-timed", ""); // stays until the upload ends
    note.textContent = texts.uploading;
    region.appendChild(note);
    return note;
  }

  document.addEventListener("dragstart", function () {
    innerDrag = true; // an image of this page, not a file
  });

  document.addEventListener("dragend", function () {
    innerDrag = false;
  });

  document.addEventListener("dragover", function (event) {
    if (!hasFiles(event) || !form()) {
      return;
    }
    event.preventDefault(); // else the browser opens a file dropped anywhere on the page
    var zone = dropZone(event.target);
    event.dataTransfer.dropEffect = zone ? "copy" : "none";
    markDrop(zone);
    clearTimeout(dropTimer);
    dropTimer = setTimeout(markDrop, DROP_CLEAR_MS, null);
  });

  document.addEventListener("drop", function (event) {
    if (!hasFiles(event) || !form()) {
      return;
    }
    event.preventDefault();
    clearTimeout(dropTimer);
    markDrop(null);
    if (dropZone(event.target)) {
      upload(event.dataTransfer.files);
    }
  });

  /* ---- Draft per project ---- */

  // The service comes from the settings or from the chosen preset (fixed_service) each time, so the draft leaves it out.
  var NOT_IN_DRAFT = ["service", "service_for", "service_from"];
  var BY_SERVICE = ["channel", "inputs"]; // hidden fields where the service has only one
  var NO_CHOICE = BY_SERVICE.concat("estimated_cost");

  // The named values of both chip rows; channel and input only where there is a choice.
  function chipFields() {
    var fields = {};
    ["model-row", "output-row"].forEach(function (id) {
      var part = document.getElementById(id);
      Array.prototype.forEach.call(part ? part.querySelectorAll("input[name]") : [], function (input) {
        var none = input.type === "radio" ? !input.checked : NO_CHOICE.indexOf(input.name) >= 0;
        if (!none) {
          fields[input.name] = input.value;
        }
      });
    });
    return fields;
  }

  function lengthByHand() {
    var field = form().elements.length_by_hand; // clips only
    return !!field && field.value === "1";
  }

  function setLengthByHand(on) {
    if (window.clipLength) {
      form().elements.length_by_hand.value = on ? "1" : "";
      window.clipLength.follow();
    }
  }

  function currentDraft() {
    var fields = chipFields();
    NOT_IN_DRAFT.forEach(function (name) {
      delete fields[name];
    });
    if (holdsClip()) {
      fields.inputs = "extend";
    } else if (form().getAttribute("data-kind") === "video" && tiles().length && !asFrames()) {
      fields.inputs = "references"; // also without a choice: another service would open the images as frames
    }
    return Object.assign({
      prompt: promptField().value,
      references: tilePaths(),
      fields: pendingFields || fields,
      folder: checkedValue("library-folder"),
      lengthByHand: lengthByHand(),
      lengthFollows: !!window.clipLength && window.clipLength.follows(),
      texts: window.promptCard.texts(),
      chosen: chosen,
    }, window.cardRoles.draft());
  }

  // Without the values that the server or generate_video.js corrects when the rows are put in.
  function byUser(draft) {
    return JSON.stringify(Object.assign({}, draft, { fields: null, lengthByHand: null, lengthFollows: null }));
  }

  function saveNow() {
    clearTimeout(saveTimer);
    saveTimer = null;
    if ((ready || pendingFields) && form()) {
      window.cardDrafts.changed();
    }
  }

  function scheduleSave() {
    if ((ready || pendingFields) && !saveTimer) {
      saveTimer = setTimeout(saveNow, SAVE_MS);
    }
  }

  function applyContent(draft, newer) {
    promptField().value = typeof draft.prompt === "string" ? draft.prompt : "";
    window.cardRoles.takeDraft(draft);
    setReferences(Array.isArray(draft.references) ? draft.references : []);
    window.cardRoles.fillFromDraft(draft, newer);
  }

  // Adds what the draft leaves out: the service of the chips `old`, else one chosen by hand on this page. A preset in
  // the draft that has another service goes first.
  function withService(fields, old) {
    var now = old || chipFields();
    if ((old ? !old.service_from : now.service_from !== "hand") || (fields.fixed_service || "") !== now.fixed_service) {
      return fields;
    }
    return NOT_IN_DRAFT.reduce(function (all, name) {
      all[name] = now[name];
      return all;
    }, Object.assign({}, fields));
  }

  // Prompt, references, roles, texts and library folder at once; the chip values come from the server, which
  // corrects a model that is gone or values outside its limits. stored: the server has this draft; nothing is sent
  // unless the user changes something. old: the chips whose service stays.
  function applyDraft(draft, stored, old) {
    var newer = stored && ready; // not the draft that the page opens with
    ready = false;
    locked = true; // until the values of the draft are there
    lockRows();
    applyContent(draft, newer);
    window.cardRoles.setSwitch(draft.sendRoles !== false);
    window.promptCard.setTexts(draft.texts && typeof draft.texts === "object" ? draft.texts : {});
    setLengthByHand(draft.lengthByHand === true);
    if (window.clipLength) {
      window.clipLength.restart(draft.lengthFollows === true);
    }
    chosen = draft.chosen && typeof draft.chosen === "object" ? draft.chosen : null;
    if (typeof draft.folder === "string") {
      setFolder(draft.folder);
    }
    refresh(false);
    var fields = draft.fields && typeof draft.fields === "object" ? draft.fields : {};
    pendingFields = fields;
    var shown = byUser(currentDraft());
    if (stored) {
      window.cardDrafts.settled();
    }
    drafting = loadRows(withPreset(withService(fields, old))).then(function (loaded) {
      ready = true;
      locked = false;
      lockRows();
      verifyTiles();
      meaning = chosenAs(fields.inputs);
      refresh(!loaded); // rows from the server load their price themselves
      if (stored && byUser(currentDraft()) === shown) {
        window.cardDrafts.settled();
      } else {
        saveNow();
      }
      notify("draft", false);
    });
    return drafting;
  }

  /* ---- Chip rows from the server ---- */

  function hasChoice(name) {
    return !!document.querySelector('.job-row input[type="radio"][name="' + name + '"]');
  }

  // What `fields` lacks, because the service before did not have it, as the chosen preset has it.
  function withPreset(fields) {
    var values = (chosen && chosen.values) || {};
    return values.model === fields.model ? Object.assign({}, values, fields) : fields;
  }

  // The settings at the default of their model, except where the chosen preset has another value.
  function untouched() {
    var fields = chipFields();
    var preset = withPreset({ model: fields.model });
    return Array.prototype.filter.call(document.querySelectorAll("#model-row [data-default]"), function (chip) {
      var name = chip.getAttribute("data-chip");
      return fields[name] === chip.getAttribute("data-default") && (!(name in preset) || preset[name] === fields[name]);
    }).map(function (chip) {
      return chip.getAttribute("data-chip");
    });
  }

  document.addEventListener("htmx:configRequest", function (event) {
    if (event.target.matches("#model-row input, #output-row input")) {
      event.detail.parameters.images = String(tiles().length);
      event.detail.parameters.untouched = untouched().join(" ");
    }
    // The price at the other service belongs to the values that a switch to it brings.
    if (!event.target.matches('#price, #model-row input[name="service"], #model-row input[name="channel"]')) {
      return;
    }
    var sent = event.detail.parameters;
    var full = withPreset(chipFields());
    Object.keys(full).forEach(function (key) {
      if (sent[key] === undefined || (BY_SERVICE.indexOf(key) >= 0 && !hasChoice(key))) {
        sent[key] = full[key];
      }
    });
  });

  // Puts both rows of an answer into the card. What depends on them is set before htmx gets to know them, because the
  // price is asked for at that moment.
  function swapRows(html) {
    pendingFields = null;
    keepMeaning();
    var part = document.createElement("template");
    part.innerHTML = html;
    var rows = ["model-row", "output-row"].map(function (id) {
      var next = part.content.getElementById(id);
      next.removeAttribute("hx-swap-oob");
      document.getElementById(id).replaceWith(next);
      return next;
    });
    window.promptCard.start();
    refresh(false);
    rows.forEach(function (next) {
      htmx.process(next);
    });
    lockRows();
    notify("rows", false);
  }

  // Not the length that generate_video.js sets from the texts.
  document.addEventListener("change", function (event) {
    if (event.target.closest("#model-row, #output-row") && (event.isTrusted || event.target.type === "radio")) {
      pendingFields = null;
    }
  });

  function abortRows() {
    rowsSeq += 1;
    htmx.trigger(modelRow(), "htmx:abort"); // a request of a chip, hx-sync="#model-row:replace"
  }

  function rowsFailed(status) {
    if (status === 401) {
      window.atelierSignIn();
    } else if (status) {
      toast(document.getElementById("toasts").getAttribute("data-request-failed").replace("{status}", String(status)),
        { error: true });
    } else {
      window.atelierNoAnswer().then(function (text) {
        toast(text, { error: true });
      });
    }
    return null;
  }

  // Resolves to false when the server gave no rows; before() runs right before they are put in.
  function loadRows(fields, before) {
    abortRows();
    var seq = rowsSeq;
    var query = new URLSearchParams({ images: String(tiles().length) });
    Object.keys(fields).forEach(function (key) {
      if (typeof fields[key] === "string") {
        query.append(key, fields[key]);
      }
    });
    if (holdsClip()) {
      query.set("inputs", "extend");
    } else if (query.get("inputs") === "extend") {
      query.delete("inputs");
    }
    var source = modelRow().querySelector("[hx-get]");
    return fetch(source.getAttribute("hx-get") + "?" + query.toString(), {
      credentials: "same-origin", headers: { Accept: "application/json" }, // 401 instead of the sign-in page
    })
      .then(function (response) {
        return response.ok || seq !== rowsSeq ? response.text() : rowsFailed(response.status);
      })
      .catch(function () {
        return seq !== rowsSeq ? null : rowsFailed(0);
      })
      .then(function (html) {
        if (html === null || seq !== rowsSeq) {
          return false;
        }
        if (before) {
          before();
        }
        swapRows(html);
        return true;
      });
  }

  function lockRows() {
    [modelRow(), document.getElementById("output-row")].forEach(function (part) {
      part.inert = locked;
    });
    checkLimits();
  }

  // The line about a refused model is part of the rows; the last job can bring it up or end it.
  document.addEventListener("htmx:afterSwap", function () {
    var line = document.getElementById("last-job-line");
    if (!line || line.hasAttribute("hx-get") || line === checkedLine || locked) {
      return;
    }
    checkedLine = line;
    var fields = chipFields();
    var warned = !!modelRow().querySelector('[data-warning="refused"]');
    if (line.getAttribute("data-choice") === [fields.service, fields.model, fields.channel].join(" ")
        && (line.getAttribute("data-refused") === "true") !== warned) {
      loadRows(withPreset(fields));
    }
  });

  /* ---- For entries.js ---- */

  // Settings that the shown model does not have; their hidden fields only keep the value for another model.
  function keptNames() {
    return Array.prototype.map.call(document.querySelectorAll("#model-row [data-kept]"), function (input) {
      return input.name;
    });
  }

  function valuesForPreset() {
    var defaults = {};
    var hidden = Array.prototype.map.call(document.querySelectorAll("#output-row [data-chip][hidden]"), function (chip) {
      return chip.getAttribute("data-chip");
    });
    BY_SERVICE.forEach(function (name) {
      if (!hasChoice(name)) {
        hidden.push(name);
      }
    });
    Array.prototype.forEach.call(document.querySelectorAll("#model-row [data-default]"), function (chip) {
      defaults[chip.getAttribute("data-chip")] = chip.getAttribute("data-default");
    });
    var fields = modelRow();
    var sent = chipFields();
    var onlyInput = document.querySelector('#output-row input[type="hidden"][name="inputs"]');
    var ratio = document.querySelector('#output-row [data-chip="aspect"][data-default]');
    if (onlyInput && !extending()) {
      sent.inputs = onlyInput.value; // another service of the model may have a choice
    }
    if (!hasChoice("aspect")) {
      delete sent.aspect; // the hidden field only keeps the ratio for another model
    }
    keptNames().forEach(function (name) {
      delete sent[name];
    });
    return {
      fields: sent,
      firstChannel: fields.getAttribute("data-first-channel"),
      defaults: defaults,
      ratio: ratio ? ratio.getAttribute("data-default") : null,
      hidden: hidden,
      texts: window.promptCard.texts(),
      lengthFromText: window.clipLength ? window.clipLength.fromText() : null,
      group: fields.getAttribute("data-group"),
      usable: fields.getAttribute("data-usable").split(" ").filter(Boolean),
      channels: JSON.parse(fields.getAttribute("data-channels")),
      offered: fields.getAttribute("data-offered").split(" "),
    };
  }

  function choose(entry) {
    chosen = entry ? { id: entry.id, version: entry.version, values: entry.values } : null;
    scheduleSave();
  }

  function snapshot() {
    return { fields: chipFields(), texts: window.promptCard.texts(), chosen: chosen, lengthByHand: lengthByHand() };
  }

  // Resolves to false when the request failed; nothing has changed then.
  function restoreSnapshot(old) {
    locked = true;
    lockRows();
    var loading = loadRows(old.fields, function () {
      dropRefusal();
      window.promptCard.setTexts(old.texts);
      chosen = old.chosen;
      setLengthByHand(old.lengthByHand);
    });
    var seq = rowsSeq;
    return loading.then(function (loaded) {
      if (seq !== rowsSeq) {
        return true; // another request has the rows now
      }
      locked = false;
      lockRows();
      return loaded;
    });
  }

  window.atelierCard = {
    get kind() {
      return form().getAttribute("data-kind");
    },
    get project() {
      return form().getAttribute("data-project");
    },
    get chosen() {
      return chosen;
    },
    references: function () {
      return tiles().length;
    },
    holdsClip: holdsClip,
    fields: chipFields,
    kept: keptNames,
    form: valuesForPreset,
    snapshot: snapshot,
    restore: restoreSnapshot,
    swap: function (html) {
      dropRefusal();
      swapRows(html);
    },
    abort: abortRows,
    settled: function () {
      return drafting;
    },
    get loading() {
      return !ready; // the rows do not show the values of the draft yet
    },
    lock: function (on) {
      locked = on;
      lockRows();
    },
    texts: window.promptCard.texts,
    setTexts: window.promptCard.setTexts,
    lengthByHand: setLengthByHand,
    choose: choose,
    // The service a deleted preset has set stays, as one chosen by hand.
    keepService: function () {
      var fields = form().elements;
      if (fields.fixed_service.value) {
        fields.fixed_service.value = "";
        fields.service_for.value = modelRow().getAttribute("data-group");
        fields.service_from.value = "hand";
      }
    },
    save: saveNow,
    // For drafts.js
    draft: currentDraft,
    show: applyDraft,
    holdGenerate: holdGenerate,
    // The draft must not be replaced now.
    busy: function () {
      return !ready || locked || drag !== null || rowsRequest !== null || !!document.querySelector("dialog[open]") ||
        form().classList.contains("htmx-request");
    },
  };

  /* ---- Opening the page ---- */

  // ?ref= (any number) joins the row after the draft; these and ?from=, ?start=, ?extend=, ?tier= then leave the address,
  // so that a reload shows the draft.
  function applyAddress() {
    var params = new URLSearchParams(window.location.search);
    var refs = params.getAll("ref");
    if (refs.length) {
      var skipped = refs.filter(function (path) {
        return !addReference(path);
      }).length;
      verifyTiles();
      refresh(true);
      if (skipped) {
        toast(notSelectedText(skipped));
      }
    }
    if (refs.length || params.has("from") || params.has("start") || params.has("extend")) {
      ["ref", "from", "start", "extend", "tier"].forEach(function (name) {
        params.delete(name);
      });
      var rest = params.toString();
      window.history.replaceState(window.history.state, "",
        window.location.pathname + (rest ? "?" + rest : "") + window.location.hash);
    }
  }

  function restore() {
    var found = window.cardDrafts.start();
    var old = found && found.draft;
    var params = new URLSearchParams(window.location.search);
    var clip = params.get("extend");
    var start = clip || params.get("start");
    if (start) {
      // the file from the lightbox becomes the start frame or the clip to extend; prompt and settings stay
      var next = Object.assign({}, old || currentDraft(), { references: [start] });
      next.fields = Object.assign({}, next.fields, { inputs: clip ? "extend" : "frames" });
      applyDraft(next).then(function () {
        applyAddress();
        if (old && (old.references || []).some(function (path) { return path !== start; })) {
          toast(clip ? texts.extendReplaced : texts.startReplaced, { ms: UNDO_MS, action: { label: texts.undo, onClick: function () {
            applyDraft(old);
          } } });
        }
      });
    } else if (form().hasAttribute("data-from-job")) {
      ready = true;
      meaning = chosenAs(form().getAttribute("data-inputs"));
      refresh(false);
      saveNow();
      toast(texts.fromJob, old ? { ms: UNDO_MS, action: { label: texts.undo, onClick: function () {
        applyDraft(old);
      } } } : {});
      applyAddress();
    } else if (old) {
      applyDraft(old, found.stored).then(applyAddress);
    } else {
      ready = true;
      refresh(false);
      window.cardDrafts.settled();
      applyAddress();
    }
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest ? event.target.closest('[data-action="clear-draft"]') : null;
    if (!button || !form()) {
      return;
    }
    var old = currentDraft();
    applyContent({}); // the roles typed go too, the texts around the prompt stay like the chips
    if (window.clipLength) {
      window.clipLength.update();
    }
    refresh(true);
    var cleared = currentDraft();
    notify("prompt", true);
    saveNow();
    promptField().focus();
    toast(texts.cleared, { ms: UNDO_MS, action: { label: texts.undo, onClick: function () {
      applyContent(old);
      window.cardRoles.setSwitch(old.sendRoles);
      if (window.clipLength) {
        var now = currentDraft();
        var same = now.fields.duration === cleared.fields.duration && now.lengthByHand === cleared.lengthByHand;
        document.getElementById("duration").value = same ? old.fields.duration : now.fields.duration;
        setLengthByHand(same ? old.lengthByHand : now.lengthByHand);
      }
      verifyTiles();
      refresh(true);
    } } });
  });

  /* ---- Sending ---- */

  // The line about a refused job belongs to the form as it was sent; without it the card moves up.
  function dropRefusal() {
    window.promptCard.whenReleased(removeRefusal);
  }

  function removeRefusal() {
    var line = document.getElementById("send-refusal");
    if (line) {
      line.remove();
      window.promptCard.layout();
    }
  }

  document.addEventListener("card:changed", function (event) {
    if (event.detail.user) {
      dropRefusal();
    }
  });

  // A held Enter on Generate would answer the question before sending as well.
  document.addEventListener("keydown", function (event) {
    if (event.repeat && event.key === "Enter" && event.target.closest &&
        event.target.closest("form.job-card button[type='submit'], #send-dialog")) {
      event.preventDefault();
    }
  });

  // Ctrl or Cmd + Enter sends, unless sending is blocked or already running.
  document.addEventListener("keydown", function (event) {
    var current = form();
    if (!current || event.key !== "Enter" || !(event.ctrlKey || event.metaKey) || event.defaultPrevented ||
        (event.target.closest && event.target.closest("dialog"))) {
      return;
    }
    event.preventDefault();
    var button = current.querySelector('button[type="submit"]');
    if (button && !event.repeat && !button.disabled && !current.classList.contains("htmx-request")) {
      button.click();
    }
  });

  // The next send needs the new token, or the server answers with the job just started.
  document.addEventListener("job-started", function (event) {
    var detail = event.detail || {};
    var current = form();
    if (current && detail.token) {
      current.elements.client_token.value = detail.token;
    }
    dropRefusal();
    holdGenerate();
    toast(fill(texts.started, { service: detail.service }), detail.url ? { action: { label: texts.open, href: detail.url } } : {});
  });

  // htmx enables the button again after the request, whatever blocked it before
  document.addEventListener("htmx:afterRequest", function (event) {
    if (event.target === form()) {
      refresh(false);
    }
  });

  // "Use as reference" in the lightbox adds the image here instead of loading the page again.
  document.addEventListener("click", function (event) {
    var link = event.target.closest ? event.target.closest("[data-use-reference]") : null;
    if (!link || !row() || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey ||
        event.shiftKey) {
      return;
    }
    event.preventDefault();
    if (!addReference(link.getAttribute("data-use-reference"))) {
      toast(notSelectedText(1));
    }
    refresh(true);
    var dialog = link.closest("dialog") || document.getElementById("lightbox");
    if (dialog && dialog.open && typeof dialog.close === "function") {
      dialog.close();
    }
  });

  // An image deleted in the lightbox leaves the reference row, and the library is loaded again.
  document.addEventListener("lightbox:deleted", function (event) {
    if (!form()) {
      return;
    }
    var tile = tileFor(event.detail.path);
    if (tile) {
      tile.remove();
      refresh(true);
    }
    reloadLibrary();
  });

  document.addEventListener("lightbox:restored", function () {
    if (form()) {
      reloadLibrary();
    }
  });

  // A renamed reference keeps its place in the row under the new path.
  document.addEventListener("lightbox:renamed", function (event) {
    if (!form()) {
      return;
    }
    var tile = tileFor(event.detail.old);
    var role = tile ? tile.querySelector(".role").value : "";
    window.cardRoles.renamed(event.detail.old, event.detail.path);
    if (tile) {
      var next = newTile(event.detail.path);
      next.querySelector(".role").value = role;
      tile.replaceWith(next);
      refresh(true);
    }
    reloadLibrary();
  });

  /* ---- Chip rows swapped by htmx: open panel and focus stay ---- */

  function chipState() {
    var open = document.querySelector(
      '#model-row .chip-button[aria-expanded="true"], #output-row .chip-button[aria-expanded="true"]');
    var active = document.activeElement;
    var chip = open ? open.closest("[data-chip]")
      : active && active.closest ? active.closest("#model-row [data-chip], #output-row [data-chip]") : null;
    if (!chip) {
      return null;
    }
    return {
      panel: chip.querySelector(":scope > .chip-button").getAttribute("aria-controls"),
      open: !!open,
      radio: active && active.type === "radio" && chip.contains(active) ? active.name : null,
    };
  }

  document.addEventListener("htmx:beforeSwap", function (event) {
    if (event.detail.target && event.detail.target.id === "model-row") {
      pendingFocus = chipState();
    }
  });

  document.addEventListener("htmx:afterSwap", function () {
    var state = pendingFocus;
    pendingFocus = null;
    var button = state ? document.querySelector('.chip-button[aria-controls="' + state.panel + '"]') : null;
    if (!button) {
      return;
    }
    if (state.open) {
      button.click(); // ui.js opens the panel and keeps track of it
    }
    var radio = state.radio ? button.parentNode.querySelector('input[name="' + state.radio + '"]:checked') : null;
    (radio || button).focus();
  });

  /* ---- Divider between the job card and the library (.split-handle) ---- */

  var splitDrag = null; // the pointer that drags the divider and its distance to the card edge

  function cardShare() {
    var grid = document.querySelector(".generate-grid");
    var main = document.getElementById("generate-main");
    return grid && main ? main.offsetWidth / grid.clientWidth * 100 : 0;
  }

  // Position and limits in percent of the row, as setCardShare clamps them.
  function showShare() {
    var handle = document.querySelector(".split-handle");
    var grid = document.querySelector(".generate-grid");
    var width = grid ? grid.clientWidth : 0;
    if (handle && width) {
      handle.setAttribute("aria-valuenow", String(Math.round(cardShare())));
      handle.setAttribute("aria-valuemin", String(Math.round(CARD_MIN_PX / width * 100)));
      handle.setAttribute("aria-valuemax", String(Math.round(Math.max(CARD_MIN_PX, width - LIBRARY_MIN_PX) / width * 100)));
    }
  }

  // null goes back to the width of app.css
  function setCardShare(share) {
    var grid = document.querySelector(".generate-grid");
    if (!grid) {
      return;
    }
    if (share === null) {
      grid.style.removeProperty("--card-width");
    } else {
      grid.style.setProperty("--card-width",
        "clamp(" + CARD_MIN_PX + "px, " + share.toFixed(1) + "%, calc(100% - " + LIBRARY_MIN_PX + "px))");
    }
    showShare();
  }

  function saveShare(share) {
    try {
      if (share === null) {
        window.localStorage.removeItem(WIDTH_KEY);
      } else {
        window.localStorage.setItem(WIDTH_KEY, share.toFixed(1));
      }
    } catch (error) {
      // private mode: the width is simply not remembered
    }
  }

  function restoreShare() {
    var share = NaN;
    try {
      share = parseFloat(window.localStorage.getItem(WIDTH_KEY));
    } catch (error) {
      // private mode
    }
    setCardShare(isNaN(share) ? null : share);
  }

  document.addEventListener("pointerdown", function (event) {
    var handle = event.target.closest ? event.target.closest(".split-handle") : null;
    if (!handle || event.button !== 0 || splitDrag) {
      return;
    }
    event.preventDefault(); // no text selection while dragging
    handle.setPointerCapture(event.pointerId);
    handle.classList.add("is-dragging");
    splitDrag = { handle: handle, pointer: event.pointerId, startX: event.clientX, moved: false,
      offset: event.clientX - document.getElementById("generate-main").getBoundingClientRect().right };
  });

  document.addEventListener("pointermove", function (event) {
    var grid = document.querySelector(".generate-grid");
    if (!splitDrag || event.pointerId !== splitDrag.pointer || !grid) {
      return;
    }
    if (event.clientX !== splitDrag.startX) {
      splitDrag.moved = true;
    }
    if (splitDrag.moved) {
      var box = grid.getBoundingClientRect();
      setCardShare((event.clientX - splitDrag.offset - box.left) / box.width * 100);
    }
  });

  // A click without a move keeps the width of app.css.
  function endSplitDrag(event) {
    if (splitDrag && event.pointerId === splitDrag.pointer) {
      splitDrag.handle.classList.remove("is-dragging");
      if (splitDrag.moved) {
        saveShare(cardShare()); // the share after clamping
      }
      splitDrag = null;
    }
  }

  document.addEventListener("pointerup", endSplitDrag);
  document.addEventListener("pointercancel", endSplitDrag);

  document.addEventListener("dblclick", function (event) {
    if (event.target.closest && event.target.closest(".split-handle")) {
      setCardShare(null);
      saveShare(null);
    }
  });

  document.addEventListener("keydown", function (event) {
    if (!event.target.classList || !event.target.classList.contains("split-handle")) {
      return;
    }
    var step = { ArrowLeft: -2, ArrowRight: 2 }[event.key];
    if (step) {
      event.preventDefault();
      setCardShare(cardShare() + (event.shiftKey ? step * 5 : step));
      saveShare(cardShare());
    }
  });

  document.addEventListener("focusin", function (event) {
    if (event.target.classList && event.target.classList.contains("split-handle")) {
      showShare();
    }
  });

  /* ---- Start ---- */

  function init() {
    window.promptCard.start();
    verifyTiles();
    refresh(false);
  }

  document.addEventListener("DOMContentLoaded", function () {
    var source = document.getElementById("generate-texts");
    texts = source ? JSON.parse(source.textContent) : {};
    if (form()) {
      window.cardRoles.start();
      init();
      restore();
      restoreShare();
    }
  });

  document.addEventListener("htmx:load", function (event) {
    if (event.target.matches("#generate-main, #model-row, #output-row")) {
      init();
      notify("rows", false);
    }
  });
})();
