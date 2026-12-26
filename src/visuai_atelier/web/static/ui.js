// Chips ([data-chip] with .chip-button and .chip-panel), fields with a list (data-combobox) and messages
// (window.atelierToast, #toasts).
// A chip's value is its radios named by data-chip, else by the first radio: Down/Up on the closed
// chip switch it, and the chosen radio's data-label goes into .chip-value.
(function () {
  "use strict";

  var TOAST_MS = 4000;
  var EDGE_PX = 8; // between an open panel and the side of the window
  var LEAVE_MS = 200; // longer than --dur in app.css, so the fade ends before the removal
  var openChip = null;
  var lastInput = ""; // "arrow": a radio changed by an arrow key keeps its panel open

  function chipButton(chip) {
    return chip.querySelector(":scope > .chip-button");
  }

  function chipPanel(chip) {
    return chip.querySelector(":scope > .chip-panel");
  }

  function valueGroup(chip) {
    var radios = chipPanel(chip).querySelectorAll('input[type="radio"]');
    if (!radios.length) {
      return [];
    }
    var name = chip.getAttribute("data-chip") || radios[0].name;
    return Array.prototype.filter.call(radios, function (radio) {
      return radio.name === name && !radio.disabled;
    });
  }

  function entries(chip) {
    return Array.prototype.slice.call(
      chipPanel(chip).querySelectorAll('a[href], button:not([disabled]), input:not([type="hidden"]):not([disabled])')
    );
  }

  function startEntry(chip) {
    var list = entries(chip);
    for (var i = 0; i < list.length; i++) {
      if (list[i].checked || list[i].hasAttribute("aria-current")) {
        return list[i];
      }
    }
    return list[0];
  }

  function open(chip) {
    if (openChip && openChip !== chip) {
      close(openChip, false);
    }
    chipButton(chip).setAttribute("aria-expanded", "true");
    chipPanel(chip).hidden = false;
    turnUp(chipPanel(chip));
    moveIntoWindow(chipPanel(chip));
    openChip = chip;
  }

  // A panel with data-flip opens upwards where it does not fit below: above the bars at the bottom of the window.
  function turnUp(panel) {
    if (!panel.hasAttribute("data-flip")) {
      return;
    }
    panel.classList.remove("is-up");
    var bottom = window.innerHeight;
    Array.prototype.forEach.call(document.querySelectorAll(".tabbar, .selection-bar"), function (bar) {
      if (bar.offsetHeight) {
        bottom = Math.min(bottom, bar.getBoundingClientRect().top);
      }
    });
    var button = panel.parentNode.getBoundingClientRect();
    var fits = panel.getBoundingClientRect().bottom <= bottom;
    panel.classList.toggle("is-up", !fits && button.top > bottom - button.bottom);
  }

  function moveIntoWindow(panel) {
    panel.style.translate = "";
    var box = panel.getBoundingClientRect();
    var right = document.documentElement.clientWidth - EDGE_PX;
    var shift = Math.max(Math.min(right - box.right, 0), EDGE_PX - box.left);
    panel.style.translate = shift ? shift + "px" : "";
  }

  function close(chip, focusButton) {
    chipButton(chip).setAttribute("aria-expanded", "false");
    chipPanel(chip).hidden = true;
    if (openChip === chip) {
      openChip = null;
    }
    if (focusButton) {
      chipButton(chip).focus();
    }
  }

  function showValue(chip, radio) {
    var value = chipButton(chip).querySelector(".chip-value");
    var label = radio.getAttribute("data-label");
    if (value && label !== null) {
      value.textContent = label;
    }
  }

  function choose(radio) {
    radio.checked = true;
    radio.dispatchEvent(new Event("input", { bubbles: true }));
    radio.dispatchEvent(new Event("change", { bubbles: true }));
  }

  // stops at the first and last value, like a select
  function stepValue(chip, step) {
    var group = valueGroup(chip).filter(function (radio) {
      return !radio.disabled;
    });
    var index = group.findIndex(function (radio) {
      return radio.checked;
    });
    var next = group[index === -1 ? (step > 0 ? 0 : -1) : index + step];
    if (next) {
      choose(next);
    }
  }

  function currentChip() {
    if (openChip && !openChip.isConnected) {
      openChip = null; // replaced by an htmx swap
    }
    return openChip;
  }

  // iOS Safari sends no click for a tap on content that is not interactive, so a tap outside closes here
  document.addEventListener("pointerdown", function (event) {
    lastInput = "pointer";
    var chip = currentChip();
    if (chip && !chip.contains(event.target)) {
      close(chip, false);
    }
  }, true);

  document.addEventListener("click", function (event) {
    var current = currentChip();
    var chip = event.target.closest("[data-chip]");
    if (current && current !== chip) {
      close(current, false);
    }
    if (!chip || !chipButton(chip) || !chipPanel(chip)) {
      return;
    }
    if (chipButton(chip).contains(event.target)) {
      if (chipPanel(chip).hidden) {
        open(chip);
      } else {
        close(chip, false);
      }
      return;
    }
    // a link or button in the panel opens a page or sends its form
    var item = event.target.closest("a[href], button");
    if (item && chipPanel(chip).contains(item)) {
      close(chip, false);
    }
  });

  document.addEventListener("keydown", function (event) {
    var key = event.key || ""; // Chrome sends no key when an autofill suggestion is picked
    lastInput = key.indexOf("Arrow") === 0 ? "arrow" : "key";
    var inside = event.target.closest ? event.target.closest("[data-chip]") : null;
    var current = currentChip();
    if (key === "Escape" && current && current !== inside) {
      event.preventDefault();
      close(current, true);
      return;
    }
    // Safari and Firefox on macOS do not focus a clicked button, so its keys arrive at the body
    var chip = inside || (event.target === document.body ? current : null);
    if (!chip || !chipButton(chip) || !chipPanel(chip)) {
      return;
    }
    var button = chipButton(chip);
    var panel = chipPanel(chip);
    var isOpen = !panel.hidden;
    if (key === "Escape") {
      if (isOpen) {
        event.preventDefault();
        close(chip, true);
      }
      return;
    }
    if (event.target === button || !inside) {
      if (key !== "ArrowDown" && key !== "ArrowUp") {
        return;
      }
      event.preventDefault();
      if (!isOpen && valueGroup(chip).length) {
        stepValue(chip, key === "ArrowDown" ? 1 : -1);
        return;
      }
      if (!isOpen) {
        open(chip);
      }
      var list = entries(chip);
      var target = key === "ArrowUp" && !valueGroup(chip).length ? list[list.length - 1] : startEntry(chip);
      if (target) {
        target.focus();
      }
      return;
    }
    if (!panel.contains(event.target)) {
      return;
    }
    if (event.target.type === "radio") {
      if (key === "Enter") {
        event.preventDefault(); // Enter in a radio would send the surrounding form
        close(chip, true);
      }
      return;
    }
    var moves = { ArrowDown: 1, ArrowUp: -1, Home: 0, End: 0 };
    if (!(key in moves)) {
      return;
    }
    event.preventDefault();
    var items = entries(chip);
    var at = items.indexOf(event.target);
    var next = key === "Home" ? 0 : key === "End" ? items.length - 1 : (at + moves[key] + items.length) % items.length;
    items[next].focus();
  });

  document.addEventListener("focusin", function (event) {
    var current = currentChip();
    if (current && !current.contains(event.target)) {
      close(current, false);
    }
  });

  document.addEventListener("change", function (event) {
    var radio = event.target;
    var chip = radio.type === "radio" ? radio.closest("[data-chip]") : null;
    if (!chip || !chipButton(chip) || valueGroup(chip).indexOf(radio) === -1) {
      return;
    }
    showValue(chip, radio);
    if (chip === openChip && lastInput !== "arrow") {
      close(chip, true);
    }
  });

  /* ---- Field with a list (input[data-combobox] names a datalist): all entries on click, filtered while typing ---- */

  var combo = null; // the open list: { field, panel, active }
  var choosing = false;

  function closeCombo() {
    if (combo) {
      combo.field.setAttribute("aria-expanded", "false");
      combo.field.removeAttribute("aria-controls");
      combo.field.removeAttribute("aria-activedescendant");
      combo.panel.remove();
      combo = null;
    }
  }

  function showCombo(field, filtered) {
    var source = document.getElementById(field.getAttribute("data-combobox"));
    var needle = filtered ? field.value.trim().toLowerCase() : "";
    var values = Array.prototype.map.call(source ? source.options : [], function (option) {
      return option.value;
    }).filter(function (value) {
      return value.toLowerCase().indexOf(needle) !== -1;
    });
    if (!combo || combo.field !== field) {
      closeCombo();
      var panel = document.createElement("div");
      panel.className = "chip-panel combo-panel";
      panel.id = field.id + "-list";
      panel.setAttribute("role", "listbox");
      field.insertAdjacentElement("afterend", panel);
      field.setAttribute("aria-controls", panel.id);
      combo = { field: field, panel: panel, active: -1 };
    }
    combo.panel.textContent = "";
    combo.active = -1;
    field.removeAttribute("aria-activedescendant");
    values.forEach(function (value, index) {
      var item = document.createElement("button");
      item.type = "button";
      item.tabIndex = -1;
      item.id = combo.panel.id + "-" + index;
      item.setAttribute("role", "option");
      item.setAttribute("data-value", value);
      item.setAttribute("aria-selected", String(value === field.value));
      item.textContent = value;
      combo.panel.appendChild(item);
    });
    combo.panel.hidden = values.length === 0;
    field.setAttribute("aria-expanded", String(!combo.panel.hidden));
  }

  // The input event lets inbox.js ask for a new file name.
  function chooseEntry(value) {
    var field = combo.field;
    closeCombo();
    field.value = value;
    choosing = true;
    field.dispatchEvent(new Event("input", { bubbles: true }));
    choosing = false;
  }

  function markActive(at) {
    var items = combo.panel.querySelectorAll("[role=option]");
    combo.active = items.length ? (at + items.length) % items.length : -1;
    Array.prototype.forEach.call(items, function (item, index) {
      item.classList.toggle("is-active", index === combo.active);
      if (index === combo.active) {
        item.scrollIntoView({ block: "nearest" });
        combo.field.setAttribute("aria-activedescendant", item.id);
      }
    });
  }

  document.addEventListener("focusin", function (event) {
    if (event.target.matches && event.target.matches("input[data-combobox]")) {
      showCombo(event.target, false);
    }
  });

  document.addEventListener("click", function (event) {
    var item = combo && event.target.closest ? event.target.closest(".combo-panel [role=option]") : null;
    if (item && combo.panel.contains(item)) {
      chooseEntry(item.getAttribute("data-value"));
    } else if (event.target.matches && event.target.matches("input[data-combobox]") && !combo) {
      showCombo(event.target, false);
    }
  });

  // the field keeps the focus while an entry is clicked
  document.addEventListener("mousedown", function (event) {
    if (combo && combo.panel.contains(event.target)) {
      event.preventDefault();
    }
  });

  document.addEventListener("focusout", function (event) {
    if (combo && event.target === combo.field) {
      closeCombo();
    }
  });

  document.addEventListener("input", function (event) {
    if (!choosing && event.target.matches && event.target.matches("input[data-combobox]")) {
      showCombo(event.target, true);
    }
  });

  // Capture phase: Esc closes only the list, not the lightbox.
  document.addEventListener("keydown", function (event) {
    var field = event.target;
    if (!field.matches || !field.matches("input[data-combobox]")) {
      return;
    }
    if (!combo || combo.field !== field) {
      if (event.key === "ArrowDown") {
        event.preventDefault();
        showCombo(field, false);
      }
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      markActive(combo.active + (event.key === "ArrowDown" ? 1 : combo.active === -1 ? 0 : -1));
    } else if (event.key === "Enter" && combo.active !== -1) {
      event.preventDefault();
      event.stopPropagation();
      chooseEntry(combo.panel.querySelectorAll("[role=option]")[combo.active].getAttribute("data-value"));
    } else if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      closeCombo();
    } else if (event.key === "Tab" || event.key === "Enter") {
      closeCombo();
    }
  }, true);

  /* ---- Messages ---- */

  var region = document.getElementById("toasts");

  function leave(toast) {
    if (toast.classList.contains("is-leaving")) {
      return;
    }
    toast.classList.add("is-leaving");
    setTimeout(function () {
      toast.remove();
    }, LEAVE_MS);
  }

  // Returns a function that removes the toast at once.
  function schedule(toast, ms) {
    toast.setAttribute("data-timed", "");
    var timer = setTimeout(leave, ms, toast);
    var hold = function () {
      clearTimeout(timer);
    };
    var release = function () {
      clearTimeout(timer);
      timer = setTimeout(leave, ms, toast);
    };
    toast.addEventListener("mouseenter", hold);
    toast.addEventListener("focusin", hold);
    toast.addEventListener("mouseleave", release);
    toast.addEventListener("focusout", release);
    return function () {
      toast.remove(); // a focused button sends focusout here, which starts the timer again
      hold();
    };
  }

  function scheduleNew(toast) {
    if (!toast.hasAttribute("data-timed")) {
      schedule(toast, TOAST_MS);
    }
  }

  // Options: ms (how long it stays), action ({ label, onClick or href }), error. Returns a function that removes it.
  window.atelierToast = function (text, options) {
    options = options || {};
    if (!region) {
      return function () {};
    }
    var toast = document.createElement("div");
    toast.className = options.error ? "toast is-error" : "toast";
    var message = document.createElement("span");
    message.textContent = text;
    toast.appendChild(message);
    var action = options.action;
    if (action) {
      var control = document.createElement(action.href ? "a" : "button");
      control.textContent = action.label;
      if (action.href) {
        control.href = action.href;
      } else {
        control.type = "button";
      }
      control.addEventListener("click", function (event) {
        if (action.onClick) {
          action.onClick(event);
        }
        leave(toast);
      }, { once: true }); // it stays clickable while it fades
      toast.appendChild(control);
    }
    region.appendChild(toast);
    return schedule(toast, options.ms || TOAST_MS);
  };

  // The text for a request without an answer: a sign-in page in front of the app redirects to another host, which looks
  // like a lost connection unless the redirect is not followed.
  window.atelierNoAnswer = function () {
    return fetch(location.pathname, { method: "HEAD", redirect: "manual", cache: "no-store" })
      .then(function (response) {
        return response.type === "opaqueredirect" ? "data-sign-in-ended" : "data-no-connection";
      }, function () {
        return "data-no-connection";
      }).then(function (name) {
        return region.getAttribute(name);
      });
  };

  // The sign-in page with the reason; afterwards the open page comes back. After a refused upload the address of the
  // gallery takes only POST, so its list names the way back.
  window.atelierSignIn = function () {
    var results = document.getElementById("gallery-results");
    var here = results ? results.getAttribute("data-url") : location.pathname + location.search;
    location.assign("/login?next=" + encodeURIComponent(here) + "&code=ended");
  };

  // The reason that error_pages.py and json_error give in a JSON answer, else "".
  function reasonIn(xhr) {
    try {
      return JSON.parse(xhr.responseText).error || "";
    } catch (error) {
      return "";
    }
  }

  // One message per failed htmx request, except for a poll (hx-trigger "every …"), which asks again by itself;
  // a page that shows the answer itself sets isError to false.
  function requestFailed(event) {
    var source = event.detail.elt;
    var trigger = source && source.getAttribute ? source.getAttribute("hx-trigger") || "" : "";
    if (!region || /(^|,)\s*every\s/.test(trigger)) {
      return;
    }
    var xhr = event.detail.xhr;
    var text = event.type === "htmx:sendError" ? window.atelierNoAnswer()
      : reasonIn(xhr) || region.getAttribute("data-request-failed").replace("{status}", xhr ? String(xhr.status) : "");
    Promise.resolve(text).then(function (shown) {
      window.atelierToast(shown, { error: true });
    });
  }

  document.addEventListener("htmx:responseError", requestFailed);
  document.addEventListener("htmx:sendError", requestFailed);

  if (region) {
    Array.prototype.forEach.call(region.querySelectorAll(".toast"), scheduleNew);
    new MutationObserver(function (records) {
      records.forEach(function (record) {
        Array.prototype.forEach.call(record.addedNodes, function (node) {
          if (node.nodeType === 1 && node.classList.contains("toast")) {
            scheduleNew(node);
          }
        });
      });
    }).observe(region, { childList: true });
  }
})();
