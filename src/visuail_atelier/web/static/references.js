// Generate page: the selected references in order (image 1, image 2 … as sent to reAPI),
// and a prompt field that grows with its text up to twice its base height and remembers
// a height set by hand. The chosen model's limits come from #model-fields, which htmx
// swaps in when the model changes: what is over a limit is marked and blocks Generate,
// but nothing is removed or shortened. Handlers sit on the document because htmx replaces
// #generate-main after a failed submit.
(function () {
  "use strict";
  var HEIGHT_KEY = "atelier.promptHeight";
  var HOLD_MS = 250; // a finger holds a reference this long before it can be dragged
  var MOUSE_START = 5; // pixels the mouse moves with the button down before a drag starts
  var TOUCH_SLOP = 10; // a finger moving this far before the hold ends scrolls the page instead
  var drag = null;
  var lastHeight = null;

  function row() {
    return document.getElementById("selected-references");
  }

  function tiles() {
    var current = row();
    return current ? Array.prototype.slice.call(current.querySelectorAll(".ref-tile")) : [];
  }

  function picks() {
    return Array.prototype.slice.call(document.querySelectorAll("input.ref-pick"));
  }

  function maximum() {
    var current = row();
    var max = current ? parseInt(current.getAttribute("data-max"), 10) : NaN;
    return isNaN(max) ? 16 : max;
  }

  function modelFields() {
    return document.getElementById("model-fields");
  }

  // The chosen model's limits onto the row, its texts and the prompt field.
  function applyLimits() {
    var fields = modelFields();
    var current = row();
    if (!fields || !current) {
      return;
    }
    var max = fields.getAttribute("data-max-references");
    current.setAttribute("data-max", max);
    var count = document.getElementById("reference-count");
    if (count) {
      count.setAttribute("data-text", fields.getAttribute("data-count-text"));
    }
    var limit = document.getElementById("reference-limit");
    if (limit) {
      limit.textContent = fields.getAttribute("data-limit-text");
    }
    var hint = document.getElementById("reference-hint");
    if (hint) {
      hint.textContent = hint.getAttribute("data-text").replace("{max}", max);
    }
    var field = promptField();
    if (field) {
      field.setAttribute("maxlength", fields.getAttribute("data-max-prompt"));
    }
  }

  function fill(text, values) {
    Object.keys(values).forEach(function (key) {
      text = text.replace("{" + key + "}", String(values[key]));
    });
    return text;
  }

  function showNote(id, text) {
    var note = document.getElementById(id);
    if (note) {
      note.hidden = !text;
      note.textContent = text || "";
    }
  }

  // Only a button this script disabled is enabled again: without an API key it stays disabled.
  function blockSubmit(blocked) {
    var current = row();
    var form = current ? current.closest("form") : null;
    var button = form ? form.querySelector('button[type="submit"]') : null;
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

  // References past the model's limit and a prompt longer than it allows are marked, not removed.
  function checkLimits() {
    var fields = modelFields();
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
    var field = promptField();
    var maxPrompt = parseInt(fields.getAttribute("data-max-prompt"), 10);
    var length = field ? Array.from(field.value).length : 0; // characters as the server counts them
    var tooLong = !isNaN(maxPrompt) && length > maxPrompt;
    showNote("prompt-over", tooLong ? fill(fields.getAttribute("data-over-prompt-text"), { length: length, max: maxPrompt }) : "");
    blockSubmit(extra > 0 || tooLong);
  }

  function tileFor(path) {
    return tiles().filter(function (tile) {
      return tile.getAttribute("data-path") === path;
    })[0];
  }

  // Numbers in the row and on the picker, the count, the limit; tell the price when the set changed.
  function refresh(setChanged) {
    var current = row();
    if (!current) {
      return;
    }
    applyLimits();
    var list = tiles();
    var full = list.length >= maximum();
    var numbers = {};
    list.forEach(function (tile, index) {
      tile.querySelector(".ref-number").textContent = String(index + 1);
      numbers[tile.getAttribute("data-path")] = index + 1;
    });
    picks().forEach(function (box) {
      var number = numbers[box.value];
      box.checked = !!number;
      box.disabled = !number && full;
      var badge = box.parentNode.querySelector(".ref-badge");
      if (badge) {
        badge.textContent = number ? String(number) : "";
      }
    });
    var count = document.getElementById("reference-count");
    if (count) {
      count.textContent = count.getAttribute("data-text").replace("{count}", String(list.length));
    }
    var limit = document.getElementById("reference-limit");
    if (limit) {
      // over the limit, #reference-over says what to do instead
      limit.hidden = maximum() === 0 || list.length !== maximum();
    }
    checkLimits();
    if (setChanged) {
      var form = current.closest("form");
      if (form) {
        form.dispatchEvent(new Event("change", { bubbles: true }));
      }
    }
  }

  function addTile(box) {
    var current = row();
    var template = document.getElementById("ref-tile-template");
    if (!current || !template || tiles().length >= maximum()) {
      return false;
    }
    var tile = template.content.firstElementChild.cloneNode(true);
    tile.setAttribute("data-path", box.value);
    tile.querySelector('input[name="references"]').value = box.value;
    tile.querySelector(".name").textContent = box.value;
    var thumb = box.parentNode.querySelector("img");
    if (thumb) {
      tile.querySelector("img").src = thumb.currentSrc || thumb.src;
    }
    current.appendChild(tile);
    return true;
  }

  // Capture phase: the row is updated before the change reaches the form, so the price
  // request that the change starts already sees the new references.
  document.addEventListener("change", function (event) {
    var box = event.target;
    if (!box.classList || !box.classList.contains("ref-pick")) {
      return;
    }
    var tile = tileFor(box.value);
    if (box.checked && !tile && !addTile(box)) {
      box.checked = false;
    } else if (!box.checked && tile) {
      tile.parentNode.removeChild(tile);
    }
    refresh(false);
  }, true);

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
      current.removeChild(tile);
      refresh(true);
    }
  });

  // A selected (focused) reference moves one place with the left and right arrow keys.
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

  // --- dragging with mouse, pen or finger ------------------------------------------
  // The tile stays in the row as a dimmed placeholder that moves to where it would land;
  // a copy follows the pointer. The mouse drags at once, a finger after a short hold, so
  // a swipe over the row still scrolls the page.

  function startDrag() {
    var tile = drag.tile;
    var box = tile.getBoundingClientRect();
    var ghost = tile.cloneNode(true);
    ghost.classList.add("ref-ghost");
    ghost.removeAttribute("tabindex");
    ghost.setAttribute("aria-hidden", "true");
    var field = ghost.querySelector('input[name="references"]');
    if (field) {
      field.parentNode.removeChild(field);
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
      return; // the row was replaced meanwhile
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
      drag.ghost.parentNode.removeChild(drag.ghost);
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

  // --- prompt field ----------------------------------------------------------------

  function promptField() {
    return document.querySelector("textarea[data-autogrow]");
  }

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

  function grow(field) {
    var base = savedHeight() || parseFloat(field.getAttribute("data-start-height"));
    field.style.height = "auto";
    var wanted = field.scrollHeight + field.offsetHeight - field.clientHeight;
    var height = Math.min(Math.max(wanted, base), 2 * base);
    field.style.height = height + "px";
    lastHeight = field.offsetHeight;
  }

  document.addEventListener("input", function (event) {
    if (event.target.matches && event.target.matches("textarea[data-autogrow]")) {
      grow(event.target);
      checkLimits();
    }
  });

  // A height dragged by hand becomes the new base height and is remembered in this browser.
  document.addEventListener("pointerup", function () {
    var field = promptField();
    if (field && lastHeight !== null && Math.abs(field.offsetHeight - lastHeight) > 2) {
      saveHeight(field.offsetHeight);
      lastHeight = field.offsetHeight;
    }
  });

  function init() {
    var field = promptField();
    if (field && !field.getAttribute("data-start-height")) {
      field.setAttribute("data-start-height", String(field.offsetHeight));
      grow(field);
    }
    refresh(false);
  }

  document.addEventListener("DOMContentLoaded", init);
  document.addEventListener("htmx:load", init);
})();
