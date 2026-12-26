// Inbox: Save and Discard (data-inbox-done forms, sent by htmx, answered in #toasts) remove the result's tile
// and show the next image in the lightbox; the selection bar (#discard-form) saves or discards the ticked results.
// The folder stands in the head of a job, the file name at each image; the lightbox shows and changes the same two.
(function () {
  "use strict";

  var inbox = document.querySelector(".inbox");
  var bar = document.getElementById("discard-form");
  if (!inbox || !bar) {
    return;
  }
  var details = document.getElementById("lightbox-details");
  var GONE = 410; // the file of the result is missing, so Save removed its entry

  function each(list, action) {
    Array.prototype.forEach.call(list, action);
  }

  function isInboxForm(element) {
    return !!element && element.nodeType === 1 && element.hasAttribute("data-inbox-done");
  }

  function isSaveForm(element) {
    return isInboxForm(element) && element.matches(".tile-save, .keep-form");
  }

  /* ---- Tiles ---- */

  // The tile of a form's result.
  function tileOf(form) {
    return inbox.querySelector('.tile[data-result="' + form.getAttribute("data-result") + '"]');
  }

  function countDown() {
    each(document.querySelectorAll(".inbox-count"), function (badge) {
      badge.textContent = Math.max(Number(badge.textContent) - 1, 0);
      badge.hidden = badge.textContent === "0";
    });
  }

  // Without a thumbnail: the tile says that the file was deleted on the share, and its Save removes it. An unreadable
  // image has no thumbnail either, so the first byte of the file is asked for (HEAD answers 405).
  function markIfGone(image) {
    var url = image.closest("[data-src]").getAttribute("data-src");
    fetch(url, { headers: { Range: "bytes=0-0" }, cache: "no-store" }).then(function (response) {
      image.closest(".tile").classList.toggle("is-gone", response.status === 404);
    }).catch(function () {}); // without a connection nothing is known
  }

  inbox.addEventListener("error", function (event) {
    if (event.target.matches(".tile img")) {
      markIfGone(event.target);
    }
  }, true);

  each(inbox.querySelectorAll(".tile img"), function (image) {
    if (image.complete && !image.naturalWidth) { // failed before this script ran
      markIfGone(image);
    }
  });

  // A job without tiles loses its group; without any group and without news the page says that the inbox is empty.
  function tidy() {
    each(inbox.querySelectorAll(".inbox-group"), function (group) {
      if (!group.querySelector(".tile")) {
        group.remove();
      }
    });
    inbox.querySelector(".inbox-empty").hidden = !!inbox.querySelector(".inbox-group") || !news.hidden;
    showSelection();
  }

  // For results that this page does not have, a line offers to load it again; the tiles stay, with the names typed there.
  var news = document.querySelector(".inbox-news");
  var known = Array.prototype.map.call(inbox.querySelectorAll(".tile"), function (tile) {
    return tile.getAttribute("data-result");
  });

  document.addEventListener("job-ended", function (event) { // finished.js
    var job = event.detail;
    if (job.project === inbox.getAttribute("data-project") && job.inbox.some(function (result) {
      return known.indexOf(result) < 0;
    })) {
      news.hidden = false;
      tidy();
    }
  });

  /* ---- Selection ---- */

  function ticked() {
    return Array.prototype.filter.call(inbox.querySelectorAll('input[name="ids"]'), function (box) {
      return box.checked;
    });
  }

  function showSelection() {
    var count = ticked().length;
    bar.hidden = count === 0;
    inbox.classList.toggle("is-selecting", count > 0);
    bar.querySelector(".selection-count").textContent = bar.getAttribute("data-count").replace("{count}", count);
  }

  inbox.addEventListener("change", function (event) {
    if (event.target.matches('input[name="ids"]')) {
      showSelection();
    }
  });

  // While something is selected, a click on an image selects it instead of opening the lightbox
  // (this listener runs before the one of lightbox.js on the document).
  inbox.addEventListener("click", function (event) {
    var tile = event.target.closest(".tile");
    if (bar.hidden || !tile || event.target.closest(".tile-tools, .tile-save, input")) {
      return;
    }
    event.preventDefault();
    var box = tile.querySelector('input[name="ids"]');
    box.checked = !box.checked;
    showSelection();
  });

  bar.querySelector("[data-clear]").addEventListener("click", function () {
    each(ticked(), function (box) {
      box.checked = false;
    });
    showSelection();
  });

  // Each ticked tile is saved by its own form, so the numbers follow each other as after single clicks.
  bar.querySelector("[data-save-selected]").addEventListener("click", function () {
    var tiles = ticked().map(function (box) {
      return box.closest(".tile");
    }).filter(function (tile) {
      return !nameField(tile).readOnly; // its Save waits or runs
    });
    var unnamed = tiles.map(nameField).filter(function (field) {
      return !field.value.trim();
    });
    if (unnamed.length) {
      window.atelierToast(bar.getAttribute("data-names-missing"), { error: true });
      unnamed[0].focus();
      return;
    }
    tiles.forEach(function (tile) {
      saveForm(tile).requestSubmit();
    });
  });

  showSelection(); // the browser may have kept ticks on Back

  /* ---- Folder and file name ---- */

  var TYPING_MS = 300; // pause after the last character of a folder
  var timer = 0;
  var asking = null; // the running requests for the names of all tiles

  function folderField(tile) {
    return tile.closest(".inbox-group").querySelector(".inbox-folder input");
  }

  function saveForm(tile) {
    return tile.querySelector(".tile-save");
  }

  function nameField(tile) {
    return saveForm(tile).elements.filename;
  }

  // defaultValue holds the suggestion, so a name typed by hand differs from it.
  function isSuggested(field) {
    return field.value === field.defaultValue;
  }

  // A name longer than its field shows its end: the names of a project differ in the number there.
  function showEnd(field) {
    if (field !== document.activeElement) {
      field.scrollLeft = field.scrollWidth;
    }
  }

  function setName(field, name) {
    field.value = field.title = name;
    showEnd(field);
  }

  function showEnds() {
    each(inbox.querySelectorAll(".tile"), function (tile) {
      showEnd(nameField(tile));
    });
  }

  showEnds();
  document.fonts.ready.then(showEnds);
  window.addEventListener("resize", showEnds);

  function suggestUrl(tile, folder) {
    return inbox.getAttribute("data-suggest") + "?" + new URLSearchParams({
      target: folder.trim(),
      extension: saveForm(tile).getAttribute("data-extension"),
    });
  }

  // The name that the server suggests, "" for none and after a failed request: the fields then stay as they are.
  function ask(url) {
    return fetch(url, { headers: { Accept: "application/json" }, credentials: "same-origin" }).then(function (response) {
      return response.ok ? response.json() : {};
    }).then(function (answer) {
      return answer.name || "";
    }).catch(function () {
      return "";
    });
  }

  // The next free number of `name` in `folder`.
  function askLike(tile, folder, name) {
    return ask(suggestUrl(tile, folder) + "&like=" + encodeURIComponent(name));
  }

  // One request per folder and extension; a newer call replaces a running one, so no late answer changes a field.
  function suggestNames() {
    clearTimeout(timer);
    timer = 0;
    var names = {}; // by URL
    each(inbox.querySelectorAll(".tile"), function (tile) {
      var folder = folderField(tile).value;
      if (folder.trim()) {
        names[suggestUrl(tile, folder)] = "";
      }
    });
    var round = Promise.all(Object.keys(names).map(function (url) {
      return ask(url).then(function (name) {
        names[url] = name;
      });
    })).then(function () {
      if (asking !== round) {
        return;
      }
      asking = null;
      each(inbox.querySelectorAll(".tile"), function (tile) {
        var field = nameField(tile);
        var name = names[suggestUrl(tile, folderField(tile).value)];
        if (!name || field.readOnly) {
          return; // read-only: locked for its Save
        }
        if (isSuggested(field)) {
          setName(field, name);
        }
        field.defaultValue = name;
      });
      fillLightbox();
    });
    asking = round;
  }

  // What stands at the tile goes into the form of the lightbox; the input listener below writes changes back.
  function fillLightbox() {
    var form = details.querySelector(".keep-form");
    var tile = form && tileOf(form);
    if (tile) {
      form.elements.target.value = folderField(tile).value;
      form.elements.filename.defaultValue = nameField(tile).defaultValue;
      form.elements.filename.value = nameField(tile).value;
      form.elements.filename.readOnly = nameField(tile).readOnly;
      form.querySelector('button[type="submit"]').disabled = nameField(tile).readOnly;
    }
  }

  details.addEventListener("htmx:afterSwap", fillLightbox);

  document.addEventListener("input", function (event) {
    var field = event.target;
    var form = field.closest(".keep-form");
    if (form) {
      var tile = tileOf(form);
      if (!tile) {
        return;
      }
      var own = field.name === "target" ? folderField(tile) : nameField(tile);
      own.value = field.value;
      showEnd(own);
      field = own;
    }
    if (field.closest(".inbox-folder")) {
      clearTimeout(timer);
      timer = setTimeout(suggestNames, TYPING_MS);
    } else if (field.closest(".tile-save")) {
      field.title = field.value;
    }
  });

  // An emptied name takes the suggestion again.
  document.addEventListener("focusout", function (event) {
    var field = event.target;
    if (field.name !== "filename") {
      return;
    }
    if (!field.value.trim()) {
      field.value = field.defaultValue;
      field.dispatchEvent(new Event("input", { bubbles: true }));
    }
    if (field.closest(".tile-save")) {
      setTimeout(showEnd, 0, field); // the browser first scrolls it back to the start
    }
  });

  // Folders and typed names outlast Undo, Open job, Back and a new name of the project in this tab.
  var KEPT = "atelier.inbox." + inbox.getAttribute("data-suggest");
  var FORMER = inbox.getAttribute("data-former").split(" ").filter(Boolean).map(function (address) {
    return "atelier.inbox." + address;
  });
  var kept = {}; // also of tiles that are gone: Undo brings them back

  function keep() {
    var set = function (key, value, typed) {
      if (typed) {
        kept[key] = value;
      } else {
        delete kept[key];
      }
    };
    each(inbox.querySelectorAll(".inbox-folder input"), function (field) {
      set(field.id, field.value, field.value !== field.defaultValue);
    });
    each(inbox.querySelectorAll(".tile"), function (tile) {
      set(tile.getAttribute("data-result"), nameField(tile).value, !isSuggested(nameField(tile)));
    });
  }

  function putBack() {
    try {
      each(FORMER.concat(KEPT), function (key) { // the newest last
        Object.assign(kept, JSON.parse(window.sessionStorage.getItem(key)));
      });
    } catch (error) {
      // private mode
    }
    var moved = false;
    each(inbox.querySelectorAll(".inbox-folder input"), function (field) {
      if (kept[field.id]) {
        field.value = kept[field.id];
        moved = true;
      }
    });
    each(inbox.querySelectorAll(".tile"), function (tile) {
      if (kept[tile.getAttribute("data-result")]) {
        setName(nameField(tile), kept[tile.getAttribute("data-result")]);
      }
    });
    if (moved) {
      suggestNames();
    }
  }

  window.addEventListener("pagehide", function () {
    keep();
    try {
      window.sessionStorage.setItem(KEPT, JSON.stringify(kept));
      each(FORMER, function (key) { // else a name taken back would come again
        window.sessionStorage.removeItem(key);
      });
    } catch (error) {
      // private mode
    }
  });

  putBack();

  /* ---- Save and Discard ---- */

  // The next image moves under the pointer; the second click of a double click must not save it, too.
  document.addEventListener("click", function (event) {
    if (event.detail > 1 && event.target.closest("[data-inbox-done] button")) {
      event.preventDefault();
    }
  });

  var saves = 0; // running ones
  var waiting = []; // tiles with a suggested name that another Save may take first
  var sending = false; // the submit event comes from send

  // From the click on Save until the answer, here and in the lightbox.
  function lock(tile, locked) {
    nameField(tile).readOnly = locked;
    saveForm(tile).querySelector("button").disabled = locked;
    fillLightbox();
  }

  function send(tile) {
    sending = true;
    saveForm(tile).requestSubmit(); // does nothing for a tile discarded meanwhile
    sending = false;
  }

  // One after the other: each asks for the next free number of its name when the Save before it is done.
  function saveWaiting() {
    if (saves || !waiting.length) {
      return;
    }
    var tile = waiting.shift();
    var field = nameField(tile);
    saves += 1;
    askLike(tile, saveForm(tile).elements.target.value, field.value).then(function (name) {
      saves -= 1;
      setName(field, name || field.value);
      fillLightbox();
      send(tile);
      saveWaiting();
    });
  }

  // Capture phase: before htmx reads the form; the form of the tile sends every Save, so the lightbox can move on.
  document.addEventListener("submit", function (event) {
    var form = event.target;
    var tile = isSaveForm(form) ? tileOf(form) : null;
    if (!tile || sending) {
      return;
    }
    var ready = folderField(tile).reportValidity();
    var wait = isSuggested(nameField(tile)) && (saves || asking || timer);
    if (ready) {
      saveForm(tile).elements.target.value = folderField(tile).value; // a folder chosen later counts for the next Save
      lock(tile, true);
    }
    if (ready && !wait && form === saveForm(tile)) {
      return;
    }
    event.preventDefault();
    event.stopPropagation();
    if (ready && wait) {
      waiting.push(tile);
      saveWaiting();
    } else if (ready) {
      send(tile);
    }
  }, true);

  function isShown(form) {
    var open = details.querySelector(".keep-form");
    return !!open && open.getAttribute("data-result") === form.getAttribute("data-result");
  }

  // Not event.detail.successful: the htmx-config of base.html counts 400 and 409 as success.
  function finish(event) {
    var form = event.target;
    var tile = tileOf(form);
    var status = event.detail.xhr.status;
    var done = (status >= 200 && status <= 299) || status === GONE;
    var next = done && isShown(form);
    if (done && tile) {
      keep();
      tile.remove();
      countDown();
      tidy();
    }
    if (isSaveForm(form)) {
      saves -= 1;
      if (!done && tile) {
        lock(tile, false);
      }
      if (status === 409 && tile) {
        renumber(tile, nameField(tile).value);
      }
      suggestNames();
      saveWaiting();
    }
    if (next) {
      document.dispatchEvent(new CustomEvent("lightbox:next"));
    }
  }

  function renumber(tile, taken) {
    askLike(tile, folderField(tile).value, taken).then(function (name) {
      if (name && nameField(tile).value === taken) {
        setName(nameField(tile), name);
        fillLightbox();
      }
    });
  }

  // finish listens on the form itself: when the lightbox has moved on, its form is out of the document.
  document.addEventListener("htmx:beforeRequest", function (event) {
    var form = event.detail.elt;
    if (isInboxForm(form)) {
      saves += isSaveForm(form) ? 1 : 0;
      form.addEventListener("htmx:afterRequest", finish, { once: true });
    }
  });

  // A refused file operation is answered with a message too: htmx swaps no 410 or 5xx answer by itself, and isError
  // false keeps ui.js from adding a second one (detail.elt is the target here, the form is in requestConfig).
  // An error of the app itself is JSON, which ui.js reads.
  document.addEventListener("htmx:beforeSwap", function (event) {
    var xhr = event.detail.xhr;
    if (isInboxForm(event.detail.requestConfig.elt) && [GONE, 500].indexOf(xhr.status) !== -1
        && !/json/.test(xhr.getResponseHeader("Content-Type"))) {
      event.detail.shouldSwap = true;
      event.detail.isError = false;
    }
  });
})();
