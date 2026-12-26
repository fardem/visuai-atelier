// Gallery: folder tree, selection bar (#move-form), files dragged onto a tree folder, files dropped
// from the file manager (uploaded into the shown folder), the menu of a file in a storage folder, dialogs New folder
// and Rename. A delete (asked in confirm.js) and a rename at a file keep the place on the page.
// .managed is one file: a tile, or a row of the list.
(function () {
  "use strict";

  var gallery = document.querySelector(".gallery");
  var bar = document.getElementById("move-form"); // missing in the Inbox and in a folder without images
  if (!gallery) {
    return;
  }

  function each(list, action) {
    Array.prototype.forEach.call(list, action);
  }

  function toast(text) {
    if (window.atelierToast) {
      window.atelierToast(text, { error: true });
    }
  }

  /* ---- Folder tree ---- */

  // A row is shown when no folder above it is closed.
  function showTree() {
    var closedAt = Infinity; // depth of the closed folder whose rows are being passed
    each(gallery.querySelectorAll(".tree-item"), function (row) {
      var depth = Number(row.getAttribute("data-depth"));
      if (depth <= closedAt) {
        closedAt = Infinity;
      }
      row.hidden = depth > closedAt;
      var toggle = row.querySelector(".tree-toggle");
      if (!row.hidden && toggle && toggle.getAttribute("aria-expanded") !== "true") {
        closedAt = depth;
      }
    });
  }

  gallery.addEventListener("click", function (event) {
    var toggle = event.target.closest(".tree-toggle");
    if (toggle) {
      toggle.setAttribute("aria-expanded", String(toggle.getAttribute("aria-expanded") !== "true"));
      showTree();
    }
  });

  /* ---- Counts and page after a delete or rename at a tile or in the lightbox ---- */

  function add(element, step) {
    if (element) {
      element.textContent = String(Number(element.textContent) + step);
    }
  }

  function countDeleted(path, step) {
    var folder = path.split("/").slice(0, -1).join("/");
    each(gallery.querySelectorAll("[data-rel]:not(.folder-section)"), function (element) {
      if (element.getAttribute("data-rel") === folder) {
        add(element.querySelector(".tree-count, small"), -step);
      }
    });
    each(gallery.querySelectorAll(".trash-count"), function (count) {
      add(count, step);
    });
  }

  // Path of a file deleted or renamed at its tile → function that finds what gets the focus after the reload.
  var focusAfter = {};

  // lightbox.js has removed the tile already.
  document.addEventListener("lightbox:deleted", function (event) {
    countDeleted(event.detail.path, 1);
    reloadResults(focusAfter[event.detail.path]);
  });

  document.addEventListener("lightbox:restored", function (event) {
    countDeleted(event.detail.path, -(event.detail.count || 1));
    reloadResults();
  });

  // The new name may move the image to another place in the sort order or out of the filter.
  document.addEventListener("lightbox:renamed", function (event) {
    reloadResults(focusAfter[event.detail.path]);
  });

  function tiles() {
    return Array.prototype.slice.call(document.querySelectorAll("#gallery-results .managed"));
  }

  // The image or name that opens the file; it carries what a delete needs.
  function openerOf(tile) {
    return tile.querySelector("[data-delete]");
  }

  function isShown(tile) {
    return tile.closest(".folder-section").open;
  }

  // Runs before the listener of confirm.js on the document, which takes the mark "confirmed" away.
  gallery.addEventListener("submit", function (event) {
    var form = event.target;
    if (!window.atelierLightbox || !form.matches("form.delete") || form.dataset.confirmed !== "1") {
      return;
    }
    event.preventDefault();
    var tile = form.closest(".managed");
    var path = tile.getAttribute("data-path");
    var at = tiles().indexOf(tile);
    focusAfter[path] = function () {
      var left = tiles();
      var next = left.slice(at).filter(isShown)[0] || left.slice(0, at).filter(isShown).pop();
      return next ? openerOf(next) : null;
    };
    window.atelierLightbox.remove(openerOf(tile)).then(function () {
      delete focusAfter[path];
    });
  });

  /* ---- Selection ---- */

  function boxes(within) {
    var found = (within || document).querySelectorAll('input[name="names"][form="move-form"]');
    return Array.prototype.slice.call(found);
  }

  function ticked() {
    return boxes().filter(function (box) {
      return box.checked;
    });
  }

  function showSelection() {
    if (!bar) {
      return;
    }
    var count = ticked().length;
    bar.hidden = count === 0;
    gallery.classList.toggle("is-selecting", count > 0);
    bar.querySelector(".selection-count").textContent = bar.getAttribute("data-count").replace("{count}", count);
    each(gallery.querySelectorAll("input.select-section"), function (all) {
      var own = boxes(all.closest(".folder-section"));
      all.checked = own.length > 0 && own.every(function (box) {
        return box.checked;
      });
    });
  }

  // "Select all" per folder section ticks the images of that section on this page.
  function showSelectAll() {
    each(gallery.querySelectorAll("input.select-section"), function (all) {
      all.parentNode.hidden = false;
    });
  }

  gallery.addEventListener("change", function (event) {
    if (event.target.matches("input.select-section")) {
      each(boxes(event.target.closest(".folder-section")), function (box) {
        box.checked = event.target.checked;
      });
      showSelection();
    } else if (event.target.matches('input[name="names"]')) {
      showSelection();
    }
  });

  // Whether #gallery-results shows this address and the search field asks for nothing else.
  function isShownUrl(url) {
    var results = document.getElementById("gallery-results");
    var search = document.getElementById("gallery-search");
    var asked = new URL(url, window.location.href).searchParams.get("q") || "";
    return !!results && results.getAttribute("data-url") === url && (!search || search.value === asked);
  }

  function closedFolders() {
    return Array.prototype.map.call(gallery.querySelectorAll(".folder-section:not([open])"), function (section) {
      return section.getAttribute("data-rel");
    });
  }

  function closeFolders(closed) {
    each(gallery.querySelectorAll(".folder-section"), function (section) {
      section.open = closed.indexOf(section.getAttribute("data-rel")) === -1;
    });
  }

  // A sort by a column head keeps the closed folders closed; a filter opens them, as its hits can be in there.
  var closedBefore = [];

  document.addEventListener("htmx:beforeSwap", function (event) {
    if (event.detail.target.id === "gallery-results" && event.detail.requestConfig.elt.closest(".file-list")) {
      closedBefore = closedFolders();
    }
  });

  document.addEventListener("htmx:afterSwap", function (event) {
    if (event.target.id === "gallery-results" && closedBefore.length) {
      closeFolders(closedBefore);
      closedBefore = [];
    }
  });

  // The shown page again: images move up from the next page, the counts and the pages are the server's. An answer
  // that comes after a newer reload or filter is dropped. `find` returns the element for the focus, unless it is
  // elsewhere by then.
  var reloads = 0;

  function reloadResults(find) {
    var results = document.getElementById("gallery-results");
    if (!window.htmx || !results) {
      return;
    }
    var reload = ++reloads;
    var region = document.getElementById("toasts");
    var url = results.getAttribute("data-url");
    fetch(url, { headers: { Accept: "application/json" } }).then(function (response) {
      if (response.status === 401) {
        window.atelierSignIn();
        throw "";
      }
      if (!response.ok) {
        throw region.getAttribute("data-request-failed").replace("{status}", String(response.status));
      }
      return response.text();
    }, function () {
      return window.atelierNoAnswer().then(function (text) {
        throw text;
      });
    }).then(function (html) {
      var current = document.getElementById("gallery-results");
      if (reload === reloads && isShownUrl(url)) {
        var closed = closedFolders();
        window.htmx.swap(current, html, { swapStyle: "outerHTML" }, { select: "#gallery-results" });
        closeFolders(closed);
      }
    }, function (text) {
      if (reload === reloads && text) {
        toast(text);
      }
    }).then(function () {
      var target = find && reload === reloads && document.activeElement === document.body ? find() : null;
      if (target) {
        target.focus({ preventScroll: true });
      }
    });
  }

  // The filter replaces #gallery-results: its ticks are gone.
  document.addEventListener("htmx:afterSettle", function (event) {
    if (event.target.id === "gallery-results" || event.target.closest("#gallery-results")) {
      showSelectAll();
      showSelection();
    }
  });
  showSelectAll();

  // While something is selected, a click on a file selects it instead of opening it
  // (this listener runs before the one of lightbox.js on the document).
  gallery.addEventListener("click", function (event) {
    var tile = event.target.closest(".managed");
    if (!bar || bar.hidden || !tile || event.target.closest(".tile-tools, .file-menu, input")) {
      return;
    }
    event.preventDefault();
    var box = tile.querySelector('input[name="names"]');
    box.checked = !box.checked;
    showSelection();
  });

  if (bar) {
    bar.querySelector("[data-clear]").addEventListener("click", function () {
      each(ticked(), function (box) {
        box.checked = false;
      });
      showSelection();
    });
    bar.querySelector("[data-as-reference]").addEventListener("click", function () {
      var query = ticked().map(function (box) {
        return box.closest(".managed").getAttribute("data-path");
      }).filter(function (path) {
        return /\.(png|jpe?g|webp)$/i.test(path);
      }).map(function (path) {
        return "ref=" + encodeURIComponent(path);
      });
      if (!query.length) {
        toast(bar.getAttribute("data-no-image"));
        return;
      }
      window.location.assign(bar.getAttribute("data-generate") + "?" + query.join("&"));
    });
    document.addEventListener("lightbox:deleted", showSelection);
    showSelection(); // the browser may have kept ticks on Back
  }

  /* ---- Menu of a file in a storage folder (.file-menu, a chip) ---- */

  function menuButton(tile) {
    return tile.querySelector(".file-menu .chip-button");
  }

  // The menu of a file without a view, at its name.
  function showMenu(tile) {
    var button = menuButton(tile);
    var panel = document.getElementById(button.getAttribute("aria-controls"));
    button.focus({ preventScroll: true });
    button.click();
    var shift = Math.min(openerOf(tile).getBoundingClientRect().left - panel.getBoundingClientRect().left, 0);
    panel.style.translate = (parseFloat(panel.style.translate) || 0) + shift + "px"; // ui.js moved it into the window
  }

  // Ticks this file alone and opens "Move to" of the selection bar.
  function chooseTarget(tile) {
    each(boxes(), function (box) {
      box.checked = tile.contains(box);
    });
    showSelection();
    var button = bar.querySelector(".move-chip .chip-button");
    if (button.getAttribute("aria-expanded") !== "true") {
      button.click();
    }
    bar.elements.target_path.focus();
  }

  gallery.addEventListener("click", function (event) {
    var tile = event.target.closest(".managed");
    if (!tile || event.defaultPrevented) { // the click selected the file
      return;
    }
    if (event.target.closest("[data-file-menu]")) {
      event.stopPropagation(); // ui.js would close the menu again: this click is outside of it
      if (menuButton(tile).getAttribute("aria-expanded") !== "true") {
        showMenu(tile);
      }
    } else if (event.target.closest(".file-menu .chip-panel")) {
      menuButton(tile).focus({ preventScroll: true }); // a dialog gives the focus back here: the entry is hidden then
      if (event.target.closest("[data-file-open]")) {
        window.atelierLightbox.open(openerOf(tile));
      } else if (event.target.closest("[data-file-move]")) {
        event.stopPropagation(); // as above, for "Move to"
        chooseTarget(tile);
      }
    }
  });

  // The keys of a button for the link of a file without an address.
  gallery.addEventListener("keydown", function (event) {
    if ((event.key === "Enter" || event.key === " ") && event.target.matches('.file-link[role="button"]')) {
      event.preventDefault();
      if (!event.repeat) {
        event.target.click();
      }
    }
  });

  /* ---- Files dragged onto a folder of the tree ---- */

  var dragged = null; // the .managed being dragged; its drag carries no files
  var over = null;

  function mark(target) {
    if (over && over !== target) {
      over.classList.remove("is-drop-over");
    }
    over = target && target.hasAttribute("data-drop-target") ? target : null;
    if (over) {
      over.classList.add("is-drop-over");
    }
  }

  function dropTarget(event) {
    return event.target.closest ? event.target.closest("[data-drop-target], [data-drop-refused]") : null;
  }

  // The dragged tile and every ticked one; nothing moves into the folder they are all in already,
  // nor into the Inbox. The messages are those of the move form.
  function moveTo(tile, target) {
    if (target.hasAttribute("data-drop-refused")) {
      toast(target.getAttribute("data-drop-refused"));
      return;
    }
    var folder = target.getAttribute("data-drop-target");
    var tiles = ticked().map(function (box) {
      return box.closest(".managed");
    });
    if (tiles.indexOf(tile) === -1) {
      tiles.push(tile);
    }
    if (tiles.every(function (other) {
      return other.getAttribute("data-folder") === folder;
    })) {
      toast(bar.getAttribute("data-same-folder"));
      return;
    }
    tile.querySelector('input[name="names"]').checked = true;
    bar.elements.target_project.value = bar.getAttribute("data-project");
    var path = bar.elements.target_path;
    var option = Array.prototype.filter.call(path.options, function (other) {
      return other.value === folder;
    })[0];
    if (!option) { // the list holds the folders of another project
      option = new Option(folder, folder);
      path.add(option);
    }
    path.value = folder;
    if (bar.requestSubmit) {
      bar.requestSubmit();
    } else {
      bar.submit();
    }
  }

  document.addEventListener("dragstart", function (event) {
    var tile = event.target.closest ? event.target.closest(".managed") : null;
    if (!bar || !tile) {
      return;
    }
    dragged = tile;
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", tile.getAttribute("data-name"));
  });

  document.addEventListener("dragend", function () {
    dragged = null;
    mark(null);
  });

  /* ---- Upload into the shown folder: files chosen or dropped from the file manager ---- */

  var upload = document.getElementById("upload-form");
  var zone = document.getElementById("drop-zone");
  var input = upload ? upload.querySelector('input[type="file"]') : null;

  var uploading = false; // a second submit would end the first
  var UPLOAD_NOTE_MS = 3600000;

  function sendUpload() {
    var size = 0;
    each(input.files, function (file) {
      size += file.size;
    });
    if (uploading) {
      return;
    }
    if (size > Number(upload.getAttribute("data-max-mb")) * 1024 * 1024) {
      upload.reset(); // else the same file again is no change
      toast(upload.getAttribute("data-too-large"));
      return;
    }
    uploading = true;
    var removeNote = window.atelierToast(upload.getAttribute("data-uploading"), { ms: UPLOAD_NOTE_MS });
    window.addEventListener("pagehide", function () { // the Back button can show this page again
      uploading = false;
      upload.reset();
      removeNote();
    }, { once: true });
    if (upload.requestSubmit) {
      upload.requestSubmit();
    } else {
      upload.submit();
    }
  }

  function carriesFiles(event) {
    var types = event.dataTransfer && event.dataTransfer.types;
    return !dragged && !!types && Array.prototype.indexOf.call(types, "Files") !== -1;
  }

  if (input) {
    input.addEventListener("change", function () {
      if (input.files.length) {
        sendUpload();
      }
    });
  }

  ["dragenter", "dragover"].forEach(function (name) {
    document.addEventListener(name, function (event) {
      if (dragged) {
        var target = dropTarget(event);
        mark(target);
        if (target) {
          event.preventDefault();
          event.dataTransfer.dropEffect = "move";
        }
      } else if (zone && carriesFiles(event)) {
        event.preventDefault();
        zone.classList.add("active");
      }
    });
  });

  document.addEventListener("dragleave", function (event) {
    if (zone && !event.relatedTarget) {
      zone.classList.remove("active");
    }
  });

  document.addEventListener("drop", function (event) {
    if (dragged) {
      event.preventDefault(); // also keeps the name out of a text field
      var target = dropTarget(event);
      if (target) {
        moveTo(dragged, target);
      }
      return;
    }
    if (!zone || !carriesFiles(event)) {
      return;
    }
    event.preventDefault();
    zone.classList.remove("active");
    if (!event.dataTransfer.files.length) {
      return;
    }
    input.files = event.dataTransfer.files;
    sendUpload();
  });

  /* ---- Dialogs: New folder, Rename ---- */

  var opened = 0; // counts the dialogs opened, so that a late answer finds out whether its own is still there

  gallery.addEventListener("click", function (event) {
    var opener = event.target.closest("[data-dialog], [data-rename]");
    var dialog = opener && document.getElementById(opener.hasAttribute("data-rename") ? "rename-dialog" :
      opener.getAttribute("data-dialog"));
    if (!dialog || typeof dialog.showModal !== "function") {
      return;
    }
    if (opener.hasAttribute("data-rename")) {
      var name = opener.getAttribute("data-rename");
      dialog.querySelector('input[name="path"]').value = opener.getAttribute("data-folder");
      dialog.querySelector('input[name="name"]').value = name;
      var newName = dialog.querySelector('input[name="new_name"]');
      newName.value = opener.getAttribute("data-stem");
      newName.maxLength = Number(opener.getAttribute("data-max"));
    }
    dialog.querySelector(".error").hidden = true;
    dialog.querySelector('button[type="submit"]').disabled = false;
    opened++;
    dialog.showModal();
    var field = dialogField(dialog);
    field.focus();
    field.select();
  });

  function dialogField(dialog) {
    return dialog.querySelector('input:not([type="hidden"])');
  }

  // Sends the form without leaving the page: after a refusal the dialog keeps the input and names the reason, else it
  // closes and done(answer, sent) runs. A dialog closed in the meantime or opened again is left alone.
  function sendInPlace(dialog, done) {
    var form = dialog.querySelector("form");
    form.addEventListener("submit", function (event) {
      var send = form.querySelector('button[type="submit"]');
      if (!window.atelierLightbox) {
        return;
      }
      event.preventDefault();
      if (send.disabled) {
        return; // the first Enter is still on its way
      }
      var sent = new FormData(form);
      var own = opened;
      send.disabled = true;
      window.atelierLightbox.post(form.action, sent, form.getAttribute("data-failed")).then(function (answer) {
        var error = form.querySelector(".error");
        if (own === opened && dialog.open) {
          send.disabled = false;
          if (answer.error) {
            error.textContent = answer.error;
            error.hidden = false;
            dialogField(dialog).focus();
          } else {
            dialog.close();
          }
        }
        if (!answer.error) {
          done(answer, sent);
        }
      });
    });
  }

  // The tree and the lists of folders change too, so the page loads again, unless that ended another dialog.
  function folderCreated(answer) {
    if (document.querySelector("dialog[open]")) {
      return;
    }
    var name = answer.path.split("/").pop();
    var url = document.getElementById("gallery-results").getAttribute("data-url");
    window.location.assign(url + "&done=folder&item=" + encodeURIComponent(name));
  }

  function fileRenamed(answer, sent) {
    var folder = sent.get("path");
    var old = (folder ? folder + "/" : "") + sent.get("name");
    if (answer.path === old) {
      return;
    }
    var project = window.location.pathname.split("/")[2];
    var src = "/files/" + project + "/" + answer.path.split("/").map(encodeURIComponent).join("/");
    focusAfter[answer.path] = function () {
      var tile = tiles().filter(function (other) {
        return other.getAttribute("data-path") === answer.path;
      })[0];
      return tile ? menuButton(tile) || tile.querySelector("[data-rename]") : null;
    };
    window.atelierToast(document.querySelector("#rename-dialog form").getAttribute("data-renamed")
      .replace("{name}", function () { // as a string "$&" in the name would stand for the match
        return answer.name;
      }));
    document.dispatchEvent(new CustomEvent("lightbox:renamed", { detail: { old: old, path: answer.path, src: src } }));
    delete focusAfter[answer.path];
  }

  if (document.getElementById("folder-dialog")) { // missing in the Inbox
    sendInPlace(document.getElementById("folder-dialog"), folderCreated);
    sendInPlace(document.getElementById("rename-dialog"), fileRenamed);
  }

  each(document.querySelectorAll("dialog.form-dialog"), function (dialog) {
    dialog.addEventListener("click", function (event) {
      if (event.target.closest("[data-close]")) {
        dialog.close();
      }
    });
  });
})();
