// Chips ([data-chip] with .chip-button and .chip-panel) and messages (window.atelierToast, #toasts).
// A chip's value is its radios named by data-chip, else by the first radio: Down/Up on the closed
// chip switch it, and the chosen radio's data-label goes into .chip-value.
(function () {
  "use strict";

  var TOAST_MS = 4000;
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
      return radio.name === name;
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
    openChip = chip;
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

  document.addEventListener("pointerdown", function () {
    lastInput = "pointer";
  }, true);

  document.addEventListener("click", function (event) {
    if (openChip && !openChip.isConnected) {
      openChip = null; // replaced by an htmx swap
    }
    var chip = event.target.closest("[data-chip]");
    if (openChip && openChip !== chip) {
      close(openChip, false);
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
    var key = event.key;
    lastInput = key.indexOf("Arrow") === 0 ? "arrow" : "key";
    var chip = event.target.closest ? event.target.closest("[data-chip]") : null;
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
    if (event.target === button) {
      if (key !== "ArrowDown" && key !== "ArrowUp") {
        return;
      }
      event.preventDefault();
      if (!isOpen && valueGroup(chip).length) {
        stepValue(chip, key === "ArrowDown" ? 1 : -1);
        return;
      }
      open(chip);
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

  // relatedTarget is null after a click on nothing focusable; the click handler closes the chip then
  document.addEventListener("focusout", function (event) {
    if (openChip && openChip.contains(event.target) && event.relatedTarget && !openChip.contains(event.relatedTarget)) {
      close(openChip, false);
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

  // ---- Messages ----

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

  function schedule(toast) {
    if (toast.hasAttribute("data-timed")) {
      return;
    }
    toast.setAttribute("data-timed", "");
    var timer = setTimeout(leave, TOAST_MS, toast);
    var hold = function () {
      clearTimeout(timer);
    };
    var release = function () {
      clearTimeout(timer);
      timer = setTimeout(leave, TOAST_MS, toast);
    };
    toast.addEventListener("mouseenter", hold);
    toast.addEventListener("focusin", hold);
    toast.addEventListener("mouseleave", release);
    toast.addEventListener("focusout", release);
  }

  window.atelierToast = function (text, options) {
    options = options || {};
    if (!region) {
      return null;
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
      });
      toast.appendChild(control);
    }
    region.appendChild(toast);
    schedule(toast);
    return toast;
  };

  if (region) {
    Array.prototype.forEach.call(region.querySelectorAll(".toast"), schedule);
    new MutationObserver(function (records) {
      records.forEach(function (record) {
        Array.prototype.forEach.call(record.addedNodes, function (node) {
          if (node.nodeType === 1 && node.classList.contains("toast")) {
            schedule(node);
          }
        });
      });
    }).observe(region, { childList: true });
  }
})();
