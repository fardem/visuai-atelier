// Generate page: the role under each reference. A role typed and not sent yet goes before the one remembered from the
// last job; generate.js keeps both in the draft.
(function () {
  "use strict";

  var OPEN_HEIGHT = 70; // pixels, four lines; a longer role scrolls while it is edited
  var PHONE_HEIGHTS = [44, 90]; // two to four lines of the open field on a phone
  var remembered = {}; // path → the role last sent with this image
  var typed = {}; // path → a role typed since the last job, until then also of images taken out of the row
  var cleared = {}; // path → true: the user emptied the field, which makes the next job forget the role
  var sending = null; // the roles of the job being sent

  function row() {
    return document.getElementById("selected-references");
  }

  function tiles() {
    return Array.prototype.slice.call(row().querySelectorAll(".ref-tile"));
  }

  function field(tile) {
    return tile.querySelector(".role");
  }

  function path(tile) {
    return tile.getAttribute("data-path");
  }

  function modelRow() {
    return document.getElementById("model-row");
  }

  // Frames and models without references have no roles; the texts stay in the fields.
  function apply() {
    return modelRow().getAttribute("data-frames") !== "true" && modelRow().getAttribute("data-max-references") !== "0";
  }

  function switchedOn() {
    return document.getElementById("roles-on").checked;
  }

  /* ---- State ---- */

  // The role of an image that joins the row.
  function fillTile(tile) {
    var known = path(tile) in typed ? typed[path(tile)] : remembered[path(tile)];
    field(tile).value = known || "";
  }

  function note(area) {
    var key = path(area.closest(".ref-tile"));
    var before = window.promptText.cleanRole(area.getAttribute("data-before") || "");
    var now = window.promptText.cleanRole(area.value);
    typed[key] = area.value;
    if (now) {
      delete cleared[key];
    } else if (before) {
      cleared[key] = true;
    }
    area.setAttribute("data-before", area.value);
  }

  function draft() {
    var texts = Object.assign({}, typed);
    tiles().forEach(function (tile) {
      texts[path(tile)] = field(tile).value;
    });
    return { roles: texts, typedRoles: Object.keys(typed), clearedRoles: Object.keys(cleared), sendRoles: switchedOn() };
  }

  function known(list) {
    return Array.isArray(list) ? list.filter(function (item) {
      return typeof item === "string";
    }) : [];
  }

  // Before the tiles of the draft are set, which fill themselves through fillTile.
  function takeDraft(old) {
    var texts = old.roles && typeof old.roles === "object" ? old.roles : {};
    typed = {};
    cleared = {};
    known(old.typedRoles).forEach(function (key) {
      typed[key] = String(texts[key] || "");
    });
    known(old.clearedRoles).forEach(function (key) {
      cleared[key] = true;
    });
  }

  // The role an image had in the draft goes before the one remembered since. newer: the draft was written elsewhere
  // after this page was opened, so its roles are also the ones to remember.
  function fillFromDraft(old, newer) {
    var texts = old.roles && typeof old.roles === "object" ? old.roles : {};
    tiles().forEach(function (tile) {
      var key = path(tile);
      if (typeof texts[key] === "string") {
        field(tile).value = texts[key];
        if (newer && !(key in typed)) {
          remembered[key] = texts[key];
        }
      }
    });
  }

  function setSwitch(on) {
    document.getElementById("roles-on").checked = on;
    form().elements.send_roles.value = on ? "1" : "0";
  }

  function forget() {
    typed = {};
    cleared = {};
  }

  function rename(map, from, to) {
    if (from in map) {
      map[to] = map[from];
      delete map[from];
    } else {
      delete map[to];
    }
  }

  function renamed(from, to) {
    [remembered, typed, cleared].forEach(function (map) {
      rename(map, from, to);
    });
  }

  /* ---- Drawing ---- */

  function isPhone() {
    return window.matchMedia("(max-width: 639px)").matches;
  }

  // Two to four lines, so that a row of tiles stays level; the rest fades out until the field is edited.
  function growFields() {
    tiles().forEach(function (tile) {
      var area = field(tile);
      var active = document.activeElement === area;
      area.style.height = "";
      if (active && isPhone()) {
        row().style.setProperty("--role-height", PHONE_HEIGHTS[0] + "px");
        row().style.setProperty("--role-height", Math.min(area.scrollHeight + 2, PHONE_HEIGHTS[1]) + "px");
      }
      if (area.scrollHeight > area.clientHeight && !isPhone()) {
        area.style.height = Math.min(area.scrollHeight, OPEN_HEIGHT) + "px";
      }
      area.classList.toggle("is-cut", !active &&
        (area.scrollHeight > area.clientHeight + 2 || area.scrollWidth > area.clientWidth + 2));
      area.title = active ? "" : area.value;
      if (!active) {
        area.scrollTop = 0;
      }
    });
  }

  function lineName(number) {
    return window.promptText.mentionName(modelRow().getAttribute("data-mention"), number);
  }

  function drawSwitch() {
    row().closest(".ref-strip").classList.toggle("roles-off", !apply() || !switchedOn());
  }

  function draw(texts) {
    var label = row().closest(".ref-strip").querySelector(".role-switch");
    drawSwitch();
    label.hidden = !apply() || !tiles().length;
    label.title = texts.sendRolesHint.replace("{line}", lineName(1) + modelRow().getAttribute("data-role-separator") + "…");
    tiles().forEach(function (tile, index) {
      field(tile).setAttribute("aria-label", texts.roleOf.replace("{number}", index + 1));
      tile.querySelector('input[name="roles_cleared"]').value = path(tile) in cleared ? "1" : "";
    });
    growFields();
  }

  // One text per reference as it is sent, or none at all.
  function sent() {
    return apply() && switchedOn() ? tiles().map(function (tile) {
      return field(tile).value;
    }) : [];
  }

  /* ---- Editing ---- */

  function form() {
    return document.querySelector("form.job-card");
  }

  // user: a role or the switch is another one now, not only the focus.
  function changed(user) {
    growFields();
    document.dispatchEvent(new CustomEvent("roles:changed", { detail: { user: user } }));
  }

  document.addEventListener("input", function (event) {
    if (event.target.matches(".ref-tile .role")) {
      note(event.target);
      event.target.closest(".ref-tile").querySelector('input[name="roles_cleared"]').value =
        path(event.target.closest(".ref-tile")) in cleared ? "1" : "";
      changed(true);
    }
  });

  document.addEventListener("change", function (event) {
    if (event.target.id === "roles-on") {
      setSwitch(event.target.checked);
      drawSwitch();
      changed(true);
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.target.id === "roles-on" && event.key === "Enter" && !event.ctrlKey && !event.metaKey) {
      event.preventDefault(); // Enter in a checkbox would send the surrounding form
      return;
    }
    if (!event.target.matches(".ref-tile .role") || event.isComposing) {
      return;
    }
    if (event.key === "Enter" && !event.ctrlKey && !event.metaKey) {
      event.preventDefault();
      var next = event.target.closest(".ref-tile").nextElementSibling;
      if (next) {
        field(next).focus();
      } else {
        event.target.blur();
      }
    } else if (event.key === "Escape") {
      event.target.blur();
    }
  });

  // On a phone the field opens over the whole width below the images.
  function openOnPhone(area) {
    var tile = area.closest(".ref-tile");
    var line = row().getBoundingClientRect();
    var own = tile.getBoundingClientRect();
    area.style.setProperty("--at-x", line.left - own.left - 1 + "px");
    area.style.setProperty("--at-y", line.bottom - own.top + 6 + "px");
    area.style.setProperty("--at-w", line.width + "px");
    tile.classList.add("is-editing");
  }

  document.addEventListener("focusin", function (event) {
    if (event.target.matches(".ref-tile .role")) {
      event.target.setAttribute("data-before", event.target.value);
      tiles().forEach(function (tile) {
        tile.classList.remove("is-editing");
      });
      if (isPhone()) {
        openOnPhone(event.target);
      }
      changed(false);
    }
  });

  document.addEventListener("focusout", function (event) {
    if (event.target.matches(".ref-tile .role")) {
      var area = event.target;
      window.promptCard.whenReleased(function () {
        if (document.activeElement !== area) {
          area.closest(".ref-tile").classList.remove("is-editing");
          changed(false);
        }
      });
    }
  });

  /* ---- After sending: the same rules as remember_roles() in reference_roles.py ---- */

  document.addEventListener("htmx:beforeRequest", function (event) {
    if (event.target === form()) {
      sending = sent().map(function (role, index) {
        return { path: path(tiles()[index]), role: role, cleared: path(tiles()[index]) in cleared };
      });
    }
  });

  document.addEventListener("job-started", function () {
    (sending || []).forEach(function (item) {
      var role = window.promptText.cleanRole(item.role);
      if (role) {
        remembered[item.path] = role;
      } else if (item.cleared) {
        delete remembered[item.path];
      }
      if (typed[item.path] === item.role) {
        delete typed[item.path];
        delete cleared[item.path];
      }
    });
    var kept = tiles().map(path);
    Object.keys(Object.assign({}, typed, cleared)).forEach(function (key) {
      if (kept.indexOf(key) < 0) {
        delete typed[key];
        delete cleared[key];
      }
    });
    sending = null;
  });

  // After the page is loaded or its card replaced: what the server rendered counts.
  function start() {
    var data = document.getElementById("entry-data");
    remembered = data ? Object.assign({}, JSON.parse(data.textContent).roles) : {};
  }

  window.cardRoles = {
    start: start,
    fillTile: fillTile,
    fillFromDraft: fillFromDraft,
    draft: draft,
    takeDraft: takeDraft,
    setSwitch: setSwitch,
    forget: forget,
    renamed: renamed,
    draw: draw,
    sent: sent,
  };
})();
