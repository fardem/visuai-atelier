// Generate page: job card, library, uploads from the file explorer and a draft per project; handlers
// sit on the document because htmx replaces #model-row, #output-row and #generate-main.
(function () {
  "use strict";

  var HEIGHT_KEY = "atelier.promptHeight";
  var WIDTH_KEY = "atelier.cardShare"; // percent of the row the job card takes; none: the width of app.css
  var CARD_MIN_PX = 600; // as the default width in app.css; narrower, the model chip cuts the model name
  var LIBRARY_MIN_PX = 420; // two columns of library tiles
  var DRAFT_PREFIX = { image: "atelier.draft.", video: "atelier.videoDraft." };
  var SAVE_MS = 300; // the draft is written at most this often
  var PROMPT_LINES = 12; // the prompt grows up to this many lines, then scrolls
  var HOLD_MS = 250; // a finger holds a reference this long before it can be dragged
  var MOUSE_START = 5; // pixels the mouse moves with the button down before a drag starts
  var TOUCH_SLOP = 10; // a finger moving this far before the hold ends scrolls the page instead
  var DROP_CLEAR_MS = 150; // without a new dragover for this long, the files have left the window
  var LIBRARY_DELAY_MS = 300; // the library filter asks the server this long after the last keystroke

  var texts = {};
  var ready = false; // false while a draft is being put back: no saving in between
  var saveTimer = null;
  var drag = null;
  var lastHeight = null;
  var pendingFocus = null;
  var dropTimer = null;
  var innerDrag = false;
  var librarySeq = 0;
  var libraryTimer = null;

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
    return document.querySelector("textarea[data-autogrow]");
  }

  function tiles() {
    var current = row();
    return current ? Array.prototype.slice.call(current.querySelectorAll(".ref-tile")) : [];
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
      text = text.replace("{" + key + "}", String(values[key]));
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

  function showNote(id, text) {
    var note = document.getElementById(id);
    if (note) {
      note.hidden = !text;
      note.textContent = text || "";
    }
  }

  /* ---- Limits, numbers and the Generate button ---- */

  // "Start" and "End" for a clip's frames, else the image's number.
  function placeName(index) {
    var frames = modelRow().getAttribute("data-frames") === "true";
    return !frames ? String(index + 1) : index ? texts.end : texts.start;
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
    var frames = fields.getAttribute("data-frames") === "true";
    strip.classList.toggle("is-frames", frames);
    var add = strip.querySelector(".ref-add");
    add.querySelector("span").textContent = !frames ? texts.chooseFiles : tiles().length ? texts.endFrame : texts.startFrame;
    add.hidden = frames && tiles().length >= maximum();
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

  // References past the model's limit, missing references and a prompt longer than the model takes
  // are marked and block Generate; nothing is removed or shortened.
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
    var missing = list.some(function (tile) {
      return tile.classList.contains("is-missing");
    });
    var missingNote = document.getElementById("reference-missing");
    if (missingNote) {
      missingNote.hidden = !missing;
    }
    var field = promptField();
    var maxPrompt = parseInt(fields.getAttribute("data-max-prompt"), 10);
    var length = field ? Array.from(field.value).length : 0; // characters as the server counts them
    var tooLong = !isNaN(maxPrompt) && length > maxPrompt;
    showNote("prompt-over",
      tooLong ? fill(fields.getAttribute("data-over-prompt-text"), { length: length, max: maxPrompt }) : "");
    var count = document.getElementById("prompt-count");
    if (count && !isNaN(maxPrompt)) {
      count.textContent = grouped(length) + " / " + grouped(maxPrompt);
      count.classList.toggle("is-over", tooLong);
    }
    blockSubmit(extra > 0 || missing || tooLong);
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
    var strip = current.closest(".ref-strip");
    if (strip) {
      strip.classList.toggle("is-empty", list.length === 0);
      strip.classList.toggle("no-references", max === 0);
    }
    showClear();
    checkLimits();
    document.dispatchEvent(new CustomEvent("references:changed", // generate_video.js, before the price is asked for
      { detail: { restoring: !ready } }));
    if (setChanged && form()) {
      form().dispatchEvent(new Event("change", { bubbles: true }));
    }
    scheduleSave();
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
    }
  });

  document.addEventListener("htmx:afterRequest", function (event) {
    if (event.target.id === "price") {
      if (!event.detail.successful) {
        showPriceNote(texts.priceUnknown);
      }
      priceChanged();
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

  document.addEventListener("click", function (event) {
    var button = event.target.closest ? event.target.closest(".ref-tile [data-action]") : null;
    var current = row();
    if (!button || !current || !current.contains(button)) {
      return;
    }
    var tile = button.closest(".ref-tile");
    if (button.getAttribute("data-action") === "first") {
      current.insertBefore(tile, current.firstElementChild);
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
      current.insertBefore(tile, tile.previousElementSibling);
      tile.focus();
    } else if (event.key === "ArrowRight" && tile.nextElementSibling) {
      current.insertBefore(tile.nextElementSibling, tile);
    } else if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") {
      return;
    }
    event.preventDefault();
    refresh(false);
  });

  // A thumbnail that does not load belongs to a moved or deleted file; image errors do not bubble,
  // so the listener captures them.
  function markMissing(tile) {
    if (tile && !tile.classList.contains("is-missing")) {
      tile.classList.add("is-missing");
      checkLimits();
    }
  }

  document.addEventListener("error", function (event) {
    if (event.target.tagName === "IMG" && event.target.getAttribute("src")) {
      markMissing(event.target.closest(".ref-tile"));
    }
  }, true);

  // The browser shows a cached thumbnail of a deleted file without asking, so each tile in the row
  // asks the server once.
  function verifyTiles() {
    tiles().forEach(function (tile) {
      var src = tile.querySelector("img").getAttribute("src");
      if (!src || tile.hasAttribute("data-verified")) {
        return;
      }
      tile.setAttribute("data-verified", "");
      fetch(src, { cache: "no-cache", credentials: "same-origin" }).then(function (response) {
        if (response.status === 404) {
          markMissing(tile);
        }
      }, function () {
        // offline: the image error, if any, marks the tile
      });
    });
  }

  /* ---- Dragging references with mouse, pen or finger ---- */
  // The mouse drags at once, a finger only after a short hold, so a swipe over the row scrolls the page.

  function startDrag() {
    var tile = drag.tile;
    var box = tile.getBoundingClientRect();
    var ghost = tile.cloneNode(true);
    ghost.classList.add("ref-ghost");
    ghost.removeAttribute("tabindex");
    ghost.setAttribute("aria-hidden", "true");
    var field = ghost.querySelector('input[name="references"]');
    if (field) {
      field.remove();
    }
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
      current.insertBefore(drag.tile, before);
      refresh(false);
    }
  }

  function endDrag() {
    if (!drag) {
      return;
    }
    clearTimeout(drag.timer);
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
        event.target.closest("button")) {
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
    if (drag && event.target.closest && event.target.closest(".ref-tile")) {
      event.preventDefault();
    }
  });

  /* ---- Prompt ---- */

  function savedHeight() {
    try {
      return parseFloat(window.localStorage.getItem(HEIGHT_KEY)) || 0;
    } catch (error) {
      return 0;
    }
  }

  function saveHeight(height) {
    try {
      window.localStorage.setItem(HEIGHT_KEY, String(Math.round(height)));
    } catch (error) {
      // private mode: the height is simply not remembered
    }
  }

  // Grows with the text from its base height up to PROMPT_LINES lines; a height dragged by hand is the new base.
  function grow(field) {
    var style = window.getComputedStyle(field);
    var base = savedHeight() || parseFloat(field.getAttribute("data-start-height"));
    var frame = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom) + field.offsetHeight - field.clientHeight;
    var cap = Math.max(base, PROMPT_LINES * (parseFloat(style.lineHeight) || 22) + frame);
    field.style.height = "auto";
    var wanted = field.scrollHeight + field.offsetHeight - field.clientHeight;
    field.style.height = Math.min(Math.max(wanted, base), cap) + "px";
    lastHeight = field.offsetHeight;
  }

  document.addEventListener("input", function (event) {
    if (event.target.matches && event.target.matches("textarea[data-autogrow]")) {
      grow(event.target);
      showClear();
      checkLimits();
      scheduleSave();
    }
  });

  document.addEventListener("pointerup", function () {
    var field = promptField();
    if (field && lastHeight !== null && Math.abs(field.offsetHeight - lastHeight) > 2) {
      saveHeight(field.offsetHeight);
      lastHeight = field.offsetHeight;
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

  // The server answers with the whole library for one page; a later request makes an earlier answer void.
  function loadLibrary(page) {
    var shelf = library();
    if (!shelf) {
      return Promise.resolve();
    }
    librarySeq += 1;
    var seq = librarySeq;
    var search = document.getElementById("library-search");
    var query = new URLSearchParams({
      view: checkedValue("library-view"),
      folder: checkedValue("library-folder"),
      q: search ? search.value : "",
      sort: checkedValue("library-sort"),
      size: checkedValue("library-size"),
      page: String(page || 1),
    });
    var region = document.getElementById("toasts");
    return fetch(shelf.getAttribute("data-url") + "?" + query.toString(), { credentials: "same-origin" })
      .then(function (response) {
        if (!response.ok) {
          throw region ? region.getAttribute("data-request-failed").replace("{status}", String(response.status)) : "";
        }
        return response.text();
      }, function () {
        throw region ? region.getAttribute("data-no-connection") : "";
      })
      .then(function (html) {
        if (seq === librarySeq && library()) {
          var focus = libraryFocus(library());
          htmx.swap(library(), html, { swapStyle: "outerHTML" }); // keeps focus and caret of #library-search
          if (focus && library()) {
            restoreLibraryFocus(library(), focus);
          }
          refresh(false);
        }
      })
      .catch(function (text) {
        if (seq === librarySeq && text) {
          toast(String(text), { error: true });
        }
      });
  }

  function reloadLibrary() {
    var shelf = library();
    return loadLibrary(shelf ? parseInt(shelf.getAttribute("data-page"), 10) || 1 : 1);
  }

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

  // Each keystroke makes a running request void, so a slow answer cannot replace newer text.
  document.addEventListener("input", function (event) {
    if (event.target.id === "library-search") {
      librarySeq += 1;
      clearTimeout(libraryTimer);
      libraryTimer = setTimeout(loadLibrary, LIBRARY_DELAY_MS, 1);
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

  // Paths come back in upload order; they join the row at the end while it has room.
  function upload(fileList) {
    var files = Array.prototype.slice.call(fileList || []);
    var target = document.querySelector("form.library-upload");
    if (!files.length || !target || !row()) {
      return;
    }
    var data = new FormData();
    files.forEach(function (file) {
      data.append("files", file, file.name);
    });
    var busy = toastBusy();
    fetch(target.action, { method: "POST", body: data, headers: { Accept: "application/json" }, credentials: "same-origin" })
      .then(function (response) {
        return response.json().catch(function () {
          return {};
        }).then(function (body) {
          return { ok: response.ok, body: body || {} };
        });
      })
      .then(function (result) {
        var paths = result.body.paths;
        if (!result.ok || !Array.isArray(paths)) {
          toast(result.body.error || texts.uploadFailed, { error: true });
          // the files placed before the refusal stay and join the library; it shows page 1 again
          return Array.isArray(paths) && paths.length ? loadLibrary(1) : null;
        }
        var skipped = paths.filter(function (path) {
          return !addReference(path);
        }).length;
        refresh(true);
        var text = fill(texts.uploaded, { count: paths.length });
        toast(skipped ? text + " " + notSelectedText(skipped) : text);
        return loadLibrary(1);
      })
      .catch(function () {
        toast(texts.uploadFailed, { error: true });
      })
      .then(function () {
        if (busy) {
          busy.remove();
        }
      });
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

  function draftKey() {
    return DRAFT_PREFIX[form().getAttribute("data-kind")] + form().getAttribute("data-project");
  }

  function readDraft() {
    try {
      var draft = JSON.parse(window.localStorage.getItem(draftKey()));
      return draft && typeof draft === "object" ? draft : null;
    } catch (error) {
      return null;
    }
  }

  function writeDraft(draft) {
    try {
      window.localStorage.setItem(draftKey(), JSON.stringify(draft));
    } catch (error) {
      // private mode or full storage: the draft is simply not kept
    }
  }

  // The service is chosen anew from the settings each time, so the draft leaves it out.
  var NOT_IN_DRAFT = ["service", "service_for", "estimated_cost"];

  function chipFields() {
    var fields = {};
    ["model-row", "output-row"].forEach(function (id) {
      var part = document.getElementById(id);
      Array.prototype.forEach.call(part ? part.querySelectorAll("input[name]") : [], function (input) {
        if (NOT_IN_DRAFT.indexOf(input.name) < 0 && (input.type !== "radio" || input.checked)) {
          fields[input.name] = input.value;
        }
      });
    });
    return fields;
  }

  function currentDraft() {
    var field = promptField();
    return {
      prompt: field ? field.value : "",
      references: tiles().map(function (tile) {
        return tile.getAttribute("data-path");
      }),
      fields: chipFields(),
      folder: checkedValue("library-folder"),
      lengthByHand: form().hasAttribute("data-length-by-hand"), // generate_video.js
    };
  }

  function saveNow() {
    clearTimeout(saveTimer);
    saveTimer = null;
    if (ready && form()) {
      writeDraft(currentDraft());
    }
  }

  function scheduleSave() {
    if (ready && !saveTimer) {
      saveTimer = setTimeout(saveNow, SAVE_MS);
    }
  }

  // Prompt, references and library folder at once; the chip values come from the server, which
  // corrects a model that is gone or values outside its limits.
  function applyContent(draft) {
    var field = promptField();
    field.value = typeof draft.prompt === "string" ? draft.prompt : "";
    form().toggleAttribute("data-length-by-hand", draft.lengthByHand === true);
    grow(field);
    setReferences(Array.isArray(draft.references) ? draft.references : []);
    if (typeof draft.folder === "string") {
      setFolder(draft.folder);
    }
  }

  function applyDraft(draft) {
    ready = false;
    applyContent(draft);
    refresh(false);
    var fields = draft.fields && typeof draft.fields === "object" ? draft.fields : {};
    var query = new URLSearchParams();
    Object.keys(fields).forEach(function (key) {
      if (typeof fields[key] === "string") {
        query.append(key, fields[key]);
      }
    });
    var source = modelRow().querySelector("[hx-get]");
    // a swapped image row loads its price itself; after a failed request refresh(true) asks again
    return htmx.ajax("GET", source.getAttribute("hx-get") + "?" + query.toString(),
      { target: "#model-row", swap: "outerHTML" })
      .then(function () {
        return false;
      }, function () {
        return true;
      })
      .then(function (failed) {
        ready = true;
        verifyTiles();
        refresh(failed);
        saveNow();
      });
  }

  // ?ref= (any number) joins the row after the draft; these and ?from=, ?start=, ?tier= then leave the address,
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
    if (refs.length || params.has("from") || params.has("start")) {
      ["ref", "from", "start", "tier"].forEach(function (name) {
        params.delete(name);
      });
      var rest = params.toString();
      window.history.replaceState(window.history.state, "",
        window.location.pathname + (rest ? "?" + rest : "") + window.location.hash);
    }
  }

  function restore() {
    var old = readDraft();
    var start = new URLSearchParams(window.location.search).get("start");
    if (start) {
      // the frame saved in the lightbox becomes the start frame; prompt and settings stay
      var next = old || currentDraft();
      next.references = [start];
      next.fields = Object.assign({}, next.fields, { inputs: "frames" });
      applyDraft(next).then(applyAddress);
    } else if (form().hasAttribute("data-from-job")) {
      ready = true;
      refresh(false);
      saveNow();
      toast(texts.fromJob, old ? { action: { label: texts.undo, onClick: function () {
        applyDraft(old);
      } } } : {});
      applyAddress();
    } else if (old) {
      applyDraft(old).then(applyAddress);
    } else {
      ready = true;
      refresh(false);
      applyAddress();
    }
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest ? event.target.closest('[data-action="clear-draft"]') : null;
    if (!button || !form()) {
      return;
    }
    var old = currentDraft();
    applyContent({ prompt: "", references: [] });
    refresh(true);
    saveNow();
    promptField().focus();
    toast(texts.cleared, { action: { label: texts.undo, onClick: function () {
      applyContent(old);
      verifyTiles();
      refresh(true);
    } } });
  });

  window.addEventListener("pagehide", function () {
    if (saveTimer) {
      saveNow();
    }
  });

  /* ---- Sending ---- */

  // Ctrl or Cmd + Enter sends, unless sending is blocked or already running.
  document.addEventListener("keydown", function (event) {
    var current = form();
    if (!current || event.key !== "Enter" || !(event.ctrlKey || event.metaKey) || event.defaultPrevented ||
        (event.target.closest && event.target.closest("dialog"))) {
      return;
    }
    event.preventDefault();
    var button = current.querySelector('button[type="submit"]');
    if (button && !button.disabled && !current.classList.contains("htmx-request")) {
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
    if (tile) {
      tile.replaceWith(newTile(event.detail.path));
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
    var field = promptField();
    if (field && !field.getAttribute("data-start-height")) {
      field.setAttribute("data-start-height", String(field.offsetHeight));
      grow(field);
    }
    verifyTiles();
    refresh(false);
  }

  document.addEventListener("DOMContentLoaded", function () {
    var source = document.getElementById("generate-texts");
    texts = source ? JSON.parse(source.textContent) : {};
    if (form()) {
      init();
      restore();
      restoreShare();
    }
  });

  document.addEventListener("htmx:load", function () {
    if (form()) {
      init();
    }
  });
})();
