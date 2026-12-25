// Gallery: folder tree, selection bar (#move-form), tiles dragged onto a tree folder, files dropped
// from the file manager (uploaded into the shown folder), dialogs New folder and Rename; deleting asks in confirm.js.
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

  /* ---- Counts after a delete in the lightbox ---- */

  function add(element, step) {
    if (element) {
      element.textContent = String(Number(element.textContent) + step);
    }
  }

  // lightbox.js has removed the tile already; the shown page comes again from the server (reloadResults
  // below), Undo loads the whole page again (lightbox:restored).
  document.addEventListener("lightbox:deleted", function (event) {
    var folder = event.detail.path.split("/").slice(0, -1).join("/");
    each(gallery.querySelectorAll("[data-rel]:not(.folder-section)"), function (element) {
      if (element.getAttribute("data-rel") === folder) {
        add(element.querySelector(".tree-count, small"), -1);
      }
    });
    each(gallery.querySelectorAll(".trash-count"), function (count) {
      add(count, 1);
    });
    reloadResults();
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

  // The shown page again, after a delete or rename in the lightbox: images move up from the next page, the
  // counts and the pages are the server's. The answer of an older reload is dropped.
  var reloads = 0;

  function reloadResults() {
    var results = document.getElementById("gallery-results");
    if (!window.htmx || !results) {
      return;
    }
    var reload = ++reloads;
    var region = document.getElementById("toasts");
    fetch(results.getAttribute("data-url"), { headers: { Accept: "application/json" } }).then(function (response) {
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
      if (reload === reloads && current) {
        window.htmx.swap(current, html, { swapStyle: "outerHTML" }, { select: "#gallery-results" });
      }
    }, function (text) {
      if (reload === reloads && text) {
        toast(text);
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

  // While something is selected, a click on a tile selects it instead of opening the lightbox
  // (this listener runs before the one of lightbox.js on the document).
  gallery.addEventListener("click", function (event) {
    var tile = event.target.closest(".tile.managed");
    if (!bar || bar.hidden || !tile || event.target.closest(".tile-tools, input")) {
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
        return box.closest(".tile").getAttribute("data-path");
      }).filter(function (path) {
        return !/\.(mp4|mov)$/i.test(path); // a clip is no reference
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

  // The gallery shows a restored image only after loading the page again, with the same filter and page.
  document.addEventListener("lightbox:restored", function (event) {
    var results = document.getElementById("gallery-results");
    if (results) {
      window.location.assign(results.getAttribute("data-url") + "&done=restore&count=" + (event.detail.count || 1));
    }
  });

  // The new name may move the image to another place in the sort order or out of the filter.
  document.addEventListener("lightbox:renamed", reloadResults);

  /* ---- Tiles dragged onto a folder of the tree ---- */

  var dragged = null; // the tile being dragged; its drag carries no files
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
      return box.closest(".tile");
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
    var tile = event.target.closest ? event.target.closest(".tile.managed") : null;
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
      newName.value = name.replace(/\.[^.]+$/, "");
      newName.maxLength = Number(opener.getAttribute("data-max"));
    }
    dialog.showModal();
    var field = dialog.querySelector('input:not([type="hidden"])');
    field.focus();
    field.select();
  });

  each(document.querySelectorAll("dialog.form-dialog"), function (dialog) {
    dialog.addEventListener("click", function (event) {
      if (event.target.closest("[data-close]")) {
        dialog.close();
      }
    });
  });
})();
