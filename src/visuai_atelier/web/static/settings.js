// Settings: a button with data-default-for writes its data-default into the field with that id, one with data-copy
// copies the text of the element with that id, one with data-dialog opens the dialog with that id. The form sends the
// ticked folders of .folder-order in row order. The chip .folder-kinds of a row names its ticks.
(function () {
  "use strict";

  var HOLD_MS = 250; // as in generate.js: a finger holds a row this long before it moves
  var MOUSE_START = 5; // pixels the mouse moves with the button down before a drag starts
  var TOUCH_SLOP = 10; // a finger moving this far before the hold ends scrolls the page instead

  // The reason at a field is about the value sent before.
  function dropReason(field) {
    var reason = document.getElementById(field.getAttribute("aria-describedby"));
    field.removeAttribute("aria-invalid");
    field.removeAttribute("aria-describedby");
    reason.remove();
  }

  document.addEventListener("input", function (event) {
    if (event.target.matches(".service-dialog [aria-invalid]")) {
      dropReason(event.target);
    }
  });

  document.addEventListener("click", function (event) {
    var button = event.target.closest("button[data-default-for]");
    var field = button ? document.getElementById(button.getAttribute("data-default-for")) : null;
    if (field) {
      field.value = button.getAttribute("data-default");
      field.dispatchEvent(new Event("input", { bubbles: true }));
      field.focus();
    }
  });

  /* ---- Copy ---- */

  // The clipboard needs https or localhost; elsewhere the button stays hidden and the codes are selected by hand.
  if (navigator.clipboard && window.isSecureContext) {
    document.querySelectorAll("button[data-copy]").forEach(function (button) {
      var label = button.textContent;
      button.hidden = false;
      button.addEventListener("click", function () {
        var source = document.getElementById(button.getAttribute("data-copy"));
        var lines = Array.prototype.map.call(source.children, function (item) { return item.textContent; });
        navigator.clipboard.writeText(lines.join("\n")).then(function () {
          button.textContent = button.getAttribute("data-copied");
          setTimeout(function () { button.textContent = label; }, 2000);
        });
      });
    });
  }

  /* ---- Services: the service of each model group ---- */

  var card = document.getElementById("service-choice");
  var choice = document.getElementById("choice-form");

  function assigned() {
    return Array.prototype.filter.call(choice.elements, function (input) {
      return input.checked;
    });
  }

  function showCounts() {
    var tags = assigned();
    card.querySelectorAll("[data-count-of]").forEach(function (count) {
      var service = count.getAttribute("data-count-of");
      var number = tags.filter(function (input) { return input.value === service; }).length;
      count.textContent = number === 1 ? count.getAttribute("data-one")
        : count.getAttribute("data-many").replace("{n}", number);
    });
  }

  var saved = assigned();
  var sent = saved;
  card.addEventListener("change", showCounts);
  choice.addEventListener("htmx:beforeRequest", function () {
    sent = assigned();
  });
  // A refused or lost request: back to what the server has; ui.js shows the message.
  choice.addEventListener("htmx:afterRequest", function (event) {
    if (event.detail.successful) {
      saved = sent;
      return;
    }
    sent = saved;
    saved.forEach(function (input) {
      input.checked = true;
    });
    showCounts();
  });
  // Leaving the page drops a choice that waits for the request before it (hx-sync); a beacon still arrives.
  window.addEventListener("pagehide", function () {
    var unsaved = assigned().some(function (input) {
      return saved.indexOf(input) < 0 || sent.indexOf(input) < 0;
    });
    if (unsaved) {
      navigator.sendBeacon(choice.action, new FormData(choice));
    }
  });

  /* ---- Services: the tick "Active" ---- */

  card.querySelectorAll("input[name=active]").forEach(function (tick) {
    var savedTick = tick.checked;
    var sentTick = savedTick;
    tick.addEventListener("htmx:beforeRequest", function () {
      sentTick = tick.checked;
    });
    // 409 (the key was removed in another tab) is no error in htmx-config, see base.html.
    tick.addEventListener("htmx:beforeSwap", function (event) {
      event.detail.isError = event.detail.xhr.status >= 400;
    });
    tick.addEventListener("htmx:afterRequest", function (event) {
      if (event.detail.successful) {
        savedTick = sentTick;
      } else {
        tick.checked = sentTick = savedTick;
      }
    });
    window.addEventListener("pagehide", function () {
      if (tick.checked !== savedTick || tick.checked !== sentTick) {
        navigator.sendBeacon(tick.getAttribute("hx-post"), new URLSearchParams({ active: tick.checked ? "1" : "0" }));
      }
    });
  });

  /* ---- Services: key and addresses in a dialog ---- */

  var toasts = document.getElementById("toasts");
  var toastsPlace = toasts.nextSibling;

  card.querySelectorAll("button[data-dialog]").forEach(function (button) {
    var dialog = document.getElementById(button.getAttribute("data-dialog"));

    function show() {
      dialog.appendChild(toasts); // the top layer covers everything else, as in lightbox.js
      dialog.showModal();
    }

    button.addEventListener("click", show);
    dialog.querySelector("[data-close]").addEventListener("click", function () {
      dialog.close();
    });
    dialog.addEventListener("close", function () {
      toastsPlace.parentNode.insertBefore(toasts, toastsPlace);
      if (document.activeElement === document.body) { // the dialog was open when the page came
        button.focus();
      }
    });
    // The answer to its form: open without JavaScript is not modal, and a reload must not send the form again.
    if (dialog.open) {
      dialog.removeAttribute("open");
      show();
      history.replaceState(null, "", "/settings");
    }
  });

  /* ---- Message when a job ends ---- */

  var notify = window.atelierNotify;
  var notifyState = document.querySelector("#notify [role=status]");
  var notifyButton = document.querySelector("#notify button");

  function showNotify(state) {
    notifyState.textContent = notifyState.getAttribute("data-" + state);
    notifyButton.hidden = !notifyButton.hasAttribute("data-" + state);
    notifyButton.textContent = notifyButton.getAttribute("data-" + state);
  }

  notifyButton.addEventListener("click", function (event) {
    if (event.detail > 1) {
      return; // the second click of a double click would switch it off again
    }
    if (notify.state() === "on") {
      notify.turn(false);
      showNotify("off");
      return;
    }
    Notification.requestPermission().then(function (permission) {
      if (permission !== "granted") {
        showNotify(notify.state());
        return;
      }
      var shown = notify.show(notifyButton.getAttribute("data-test-title"), notifyButton.getAttribute("data-test-text"), "test");
      notify.turn(shown);
      showNotify(shown ? "on" : "unsupported");
    });
  });

  // The permission can change in the settings of the browser.
  window.addEventListener("focus", function () {
    showNotify(notify.state());
  });
  showNotify(notify.state());

  /* ---- Folder order ---- */

  // ↑ on the first row and ↓ on the last are disabled; a focused arrow that gets disabled hands the focus on.
  function showEnds(list) {
    var rows = list.children;
    Array.prototype.forEach.call(rows, function (row, index) {
      var up = row.querySelector('[data-move="-1"]');
      var down = row.querySelector('[data-move="1"]');
      var focused = document.activeElement;
      up.disabled = index === 0;
      down.disabled = index === rows.length - 1;
      if (focused === up && up.disabled) {
        down.focus();
      } else if (focused === down && down.disabled) {
        up.focus();
      }
    });
  }

  // The neighbour moves, not the row, so the focused arrow keeps the focus.
  document.addEventListener("click", function (event) {
    var button = event.target.closest(".folder-order [data-move]");
    if (!button) {
      return;
    }
    var row = button.closest("li");
    var list = row.parentNode;
    if (button.getAttribute("data-move") === "-1" && row.previousElementSibling) {
      list.insertBefore(row.previousElementSibling, row.nextElementSibling);
    } else if (button.getAttribute("data-move") === "1" && row.nextElementSibling) {
      list.insertBefore(row.nextElementSibling, row);
    }
    showEnds(list);
  });

  function showKinds(chip) {
    var names = Array.prototype.map.call(chip.querySelectorAll("input:checked"), function (input) {
      return input.getAttribute("data-label");
    });
    chip.querySelector(".chip-value").textContent = names.join(", ") || chip.getAttribute("data-off");
  }

  document.addEventListener("change", function (event) {
    var chip = event.target.closest(".folder-kinds");
    if (chip) {
      showKinds(chip);
    }
  });

  // After Back the browser brings the ticks back, but not the texts of the chips.
  window.addEventListener("pageshow", function () {
    Array.prototype.forEach.call(document.querySelectorAll(".folder-kinds"), showKinds);
  });

  var drag = null;
  var dropped = false; // the click that follows the end of a drag does not tick the checkbox

  function startDrag() {
    drag.active = true;
    drag.row.classList.add("dragging");
    document.body.classList.add("row-dragging");
    try {
      drag.row.setPointerCapture(drag.pointerId);
    } catch (error) {
      // the pointer is already gone; the next pointer event ends the drag
    }
  }

  // The row goes before the first other row whose middle lies below the pointer.
  function follow() {
    var list = drag.row.parentNode;
    var before = null;
    Array.prototype.some.call(list.children, function (row) {
      if (row === drag.row) {
        return false;
      }
      var box = row.getBoundingClientRect();
      before = drag.y < box.top + box.height / 2 ? row : null;
      return before !== null;
    });
    if (before !== drag.row.nextElementSibling) {
      list.insertBefore(drag.row, before);
      showEnds(list);
    }
  }

  function endDrag() {
    clearTimeout(drag.timer);
    if (drag.active) {
      drag.row.classList.remove("dragging");
      document.body.classList.remove("row-dragging");
      dropped = true;
      setTimeout(function () {
        dropped = false;
      }, 0);
    }
    drag = null;
  }

  document.addEventListener("pointerdown", function (event) {
    var row = event.target.closest(".folder-order li");
    if (drag || !row || event.button !== 0 || event.target.closest("input, button, .chip-panel")) {
      return;
    }
    drag = { row: row, pointerId: event.pointerId, touch: event.pointerType !== "mouse", startY: event.clientY,
      y: event.clientY, active: false, timer: null };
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
    drag.y = event.clientY;
    if (!drag.active) {
      var moved = Math.abs(drag.y - drag.startY);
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

  ["pointerup", "pointercancel"].forEach(function (type) {
    document.addEventListener(type, function (event) {
      if (drag && event.pointerId === drag.pointerId) {
        endDrag();
      }
    });
  });

  document.addEventListener("click", function (event) {
    if (dropped) {
      dropped = false;
      event.preventDefault();
      event.stopPropagation();
    }
  }, true);

  // While a finger drags, the page must not scroll and no context menu may open.
  document.addEventListener("touchmove", function (event) {
    if (drag && drag.active) {
      event.preventDefault();
    }
  }, { passive: false });

  document.addEventListener("contextmenu", function (event) {
    if (drag && event.target.closest && event.target.closest(".folder-order li")) {
      event.preventDefault();
    }
  });
})();
