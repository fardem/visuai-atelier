// Inbox: Keep and Discard (forms with data-inbox-done, sent by htmx; the answer is a message in #toasts)
// take the result's tile off the page and, in the lightbox, show the next image. The selection bar
// (#discard-form) discards the ticked results. Without JavaScript the forms load the page again.
(function () {
  "use strict";

  var inbox = document.querySelector(".inbox");
  var bar = document.getElementById("discard-form");
  if (!inbox || !bar) {
    return;
  }
  var lastAssetId = null; // the ID of the last Keep since the page loaded

  function each(list, action) {
    Array.prototype.forEach.call(list, action);
  }

  function isInboxForm(element) {
    return !!element && element.nodeType === 1 && element.hasAttribute("data-inbox-done");
  }

  /* ---- Tiles ---- */

  function tileFor(resultId) {
    return Array.prototype.filter.call(inbox.querySelectorAll(".tile[data-result]"), function (tile) {
      return tile.getAttribute("data-result") === resultId;
    })[0] || null;
  }

  // A job without tiles loses its group; without any group the page says that the inbox is empty.
  function tidy() {
    each(inbox.querySelectorAll(".inbox-group"), function (group) {
      if (!group.querySelector(".tile")) {
        group.remove();
      }
    });
    inbox.querySelector(".inbox-empty").hidden = !!inbox.querySelector(".inbox-group");
    showSelection();
  }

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
    if (bar.hidden || !tile || event.target.closest(".tile-tools, .tile-foot, input")) {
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

  showSelection(); // the browser may have kept ticks on Back

  /* ---- Keep and Discard ---- */

  // Not event.detail.successful: the htmx-config of base.html counts 400 and 409 as success.
  document.addEventListener("htmx:afterRequest", function (event) {
    var form = event.detail.elt;
    var status = event.detail.xhr ? event.detail.xhr.status : 0;
    if (!isInboxForm(form) || status < 200 || status > 299) {
      return;
    }
    var assetId = form.elements.asset_id;
    if (assetId && assetId.value && assetId.validity.valid) {
      lastAssetId = assetId.value.trim();
    }
    var tile = tileFor(form.getAttribute("data-result"));
    if (tile) {
      tile.remove();
      tidy();
    }
    if (form.closest("#lightbox")) {
      document.dispatchEvent(new CustomEvent("lightbox:next"));
    }
  });

  // A refused file operation is answered with a message too; htmx swaps no 5xx answer by itself.
  document.addEventListener("htmx:beforeSwap", function (event) {
    if (isInboxForm(event.detail.elt) && event.detail.xhr.status === 500) {
      event.detail.shouldSwap = true;
    }
  });

  /* ---- Keep panel of a tile ---- */

  function closeKeep(except) {
    each(inbox.querySelectorAll("details.keep[open]"), function (keep) {
      if (keep !== except) {
        keep.open = false;
      }
    });
  }

  // The form was filled when the page loaded: after a Keep it takes over that ID and asks for a new name,
  // unless something was typed into it. Capture phase: toggle does not bubble.
  inbox.addEventListener("toggle", function (event) {
    var keep = event.target;
    if (!keep.matches || !keep.matches("details.keep") || !keep.open) {
      return;
    }
    closeKeep(keep); // only one open, also where <details name> is not known
    var form = keep.querySelector("form");
    var assetId = form.elements.asset_id;
    if (lastAssetId !== null && window.htmx) {
      if (assetId.value === assetId.defaultValue) {
        assetId.defaultValue = assetId.value = lastAssetId;
      }
      if (form.elements.filename.value === form.elements.filename.defaultValue) {
        window.htmx.trigger(assetId, "keep:refresh");
      }
    }
    assetId.focus({ preventScroll: true });
    keep.querySelector(".keep-panel").scrollIntoView({ block: "nearest" });
  }, true);

  inbox.addEventListener("keydown", function (event) {
    var keep = event.key === "Escape" ? event.target.closest("details.keep[open]") : null;
    if (keep) {
      keep.open = false;
      keep.querySelector("summary").focus();
    }
  });

  document.addEventListener("click", function (event) {
    if (!event.target.closest || !event.target.closest("details.keep")) {
      closeKeep(null);
    }
  });

  /* ---- Lightbox ---- */

  document.addEventListener("lightbox:deleted", tidy);

  // A restored result shows only after loading the page again.
  document.addEventListener("lightbox:restored", function (event) {
    var query = new URLSearchParams({ done: "restore", count: String(event.detail.count || 1) });
    window.location.assign(window.location.pathname + "?" + query.toString());
  });
})();
