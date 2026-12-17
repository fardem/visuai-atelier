// Generate page: the selected references in order (image 1, image 2 … as sent to reAPI),
// and a prompt field that grows with its text up to twice its base height and remembers
// a height set by hand. Handlers sit on the document because htmx replaces
// #generate-main after a failed submit.
(function () {
  "use strict";
  var HEIGHT_KEY = "atelier.promptHeight";
  var dragged = null;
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
    return (current && parseInt(current.getAttribute("data-max"), 10)) || 16;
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
      limit.hidden = !full;
    }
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
    if (!button || !current) {
      return;
    }
    var tile = button.closest(".ref-tile");
    var action = button.getAttribute("data-action");
    if (action === "first") {
      current.insertBefore(tile, current.firstElementChild);
    } else if (action === "left" && tile.previousElementSibling) {
      current.insertBefore(tile, tile.previousElementSibling);
    } else if (action === "right" && tile.nextElementSibling) {
      current.insertBefore(tile.nextElementSibling, tile);
    } else if (action === "remove") {
      current.removeChild(tile);
    }
    refresh(action === "remove");
  });

  // Reorder by dragging a tile within the row.
  document.addEventListener("dragstart", function (event) {
    var tile = event.target.closest ? event.target.closest(".ref-tile") : null;
    if (!tile || !row() || !row().contains(tile)) {
      return;
    }
    dragged = tile;
    tile.classList.add("dragging");
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", tile.getAttribute("data-path"));
  });
  document.addEventListener("dragover", function (event) {
    var current = row();
    if (!dragged || !current || !current.contains(event.target)) {
      return;
    }
    event.preventDefault();
    var over = event.target.closest(".ref-tile");
    if (!over || over === dragged) {
      return;
    }
    var box = over.getBoundingClientRect();
    var after = event.clientX > box.left + box.width / 2;
    current.insertBefore(dragged, after ? over.nextElementSibling : over);
    refresh(false);
  });
  document.addEventListener("drop", function (event) {
    if (dragged && row() && row().contains(event.target)) {
      event.preventDefault();
    }
  });
  document.addEventListener("dragend", function () {
    if (dragged) {
      dragged.classList.remove("dragging");
      dragged = null;
      refresh(false);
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
