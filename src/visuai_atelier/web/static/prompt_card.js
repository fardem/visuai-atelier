// Generate page: the texts before and after the prompt, the counter with the text as it is sent, and the height of the
// prompt field, which gives way so that Generate stays in the window.
(function () {
  "use strict";

  var HEIGHT_KEY = "atelier.promptHeight";
  var PROMPT_LINES = 12; // the prompt grows up to this many lines, then scrolls
  var MIN_PX = 150;
  var MIN_PHONE_PX = 140;
  var CARD_SHARE = 0.4; // the card takes this share of the window …
  var CARD_REST_PX = 250; // … and what its other rows need with one row of references
  var EDGE_PX = 16; // distance of the card to the end of the window
  var STRIP_MIN_PX = 96; // the images of one row of references
  var LOW_WINDOW_PX = 700; // in a lower window the card does not fit even with one row of references
  var AROUND_MAX_PX = 113; // six lines

  var pressed = false; // a mouse button or finger is down
  var waiting = []; // what has to wait until it is up again
  var ownHeight = null; // the height this script set last
  var observer = null;

  function form() {
    return document.querySelector("form.job-card");
  }

  function prompt() {
    return document.getElementById("prompt");
  }

  function modelRow() {
    return document.getElementById("model-row");
  }

  function twoColumns() {
    return window.matchMedia("(min-width: 1100px) and (min-height: 700px)").matches;
  }

  function isPhone() {
    return window.matchMedia("(max-width: 639px)").matches;
  }

  function notify(user) {
    document.dispatchEvent(new CustomEvent("texts:changed", { detail: { user: user } }));
  }

  /* ---- Nothing moves between press and release, or the click misses its button ---- */

  // Not the right button: on Linux and macOS its context menu takes the release.
  document.addEventListener("pointerdown", function (event) {
    pressed = event.button === 0;
  }, true);

  function release() {
    pressed = false;
    setTimeout(function () { // after the click
      if (!pressed) {
        waiting.splice(0).forEach(function (action) {
          action();
        });
      }
    }, 0);
  }

  document.addEventListener("pointerup", release, true);
  document.addEventListener("pointercancel", release, true);

  // Also without a press the action waits: at focusout the new focus is not set yet.
  function whenReleased(action) {
    if (waiting.indexOf(action) < 0) {
      waiting.push(action);
    }
    if (!pressed) {
      release();
    }
  }

  /* ---- Texts before and after the prompt ---- */

  function line(part) {
    return document.getElementById("around-" + part);
  }

  function area(part) {
    return line(part).querySelector("textarea");
  }

  function omitField(part) {
    return form().elements["omit_" + part];
  }

  function texts() {
    return {
      before: area("before").value,
      after: area("after").value,
      omitBefore: omitField("before").value === "1",
      omitAfter: omitField("after").value === "1",
    };
  }

  function setText(part, text, omitted) {
    area(part).value = text;
    omitField(part).value = omitted ? "1" : "";
    drawLine(part);
  }

  function setTexts(next) {
    setText("before", next.before || "", next.omitBefore);
    setText("after", next.after || "", next.omitAfter);
    ["before", "after"].forEach(function (part) {
      line(part).setAttribute("data-text", area(part).value); // an open line must not bring back the text replaced here
    });
    notify(false);
  }

  function drawLine(part) {
    var box = line(part);
    var text = window.promptText.cleanText(area(part).value);
    var open = box.classList.contains("is-open");
    box.hidden = !text && !open;
    box.classList.toggle("is-omitted", omitField(part).value === "1");
    box.querySelector(".line").textContent = text.replace(/\n/g, " ");
    form().querySelector(".job-body").classList.toggle("is-bare", line("before").hidden);
  }

  function growAround(field) {
    field.style.height = "auto";
    field.style.height = Math.min(field.scrollHeight, AROUND_MAX_PX) + "px";
  }

  function openLine(part) {
    var box = line(part);
    var field = area(part);
    box.classList.add("is-open");
    box.setAttribute("data-text", field.value);
    box.querySelector(".line").setAttribute("aria-expanded", "true");
    field.focus();
    field.setSelectionRange(field.value.length, field.value.length);
    growAround(field);
    layout();
  }

  // An emptied text counts as left out: it stays in its line and can be put back.
  function closeLine(part) {
    var box = line(part);
    var field = area(part);
    if (!box.classList.contains("is-open")) {
      return;
    }
    box.classList.remove("is-open");
    box.querySelector(".line").setAttribute("aria-expanded", "false");
    if (!window.promptText.cleanText(field.value) && box.getAttribute("data-text")) {
      setText(part, box.getAttribute("data-text"), true);
      notify(true);
    }
    drawLine(part);
    layout();
  }

  function partOf(element) {
    return element.closest(".around").id.slice("around-".length);
  }

  document.addEventListener("click", function (event) {
    var box = event.target.closest(".around");
    if (!box) {
      return;
    }
    var part = partOf(box);
    var button = event.target.closest("[data-action]");
    if (button) {
      var omit = button.getAttribute("data-action") === "omit";
      omitField(part).value = omit ? "1" : "";
      box.classList.remove("is-open");
      if (!window.promptText.cleanText(area(part).value)) {
        area(part).value = box.getAttribute("data-text") || "";
      }
      drawLine(part);
      box.querySelector('[data-action="' + (omit ? "put-back" : "omit") + '"]').focus({ preventScroll: true });
      notify(true);
      layout();
    } else if (!box.classList.contains("is-open")) {
      openLine(part);
    }
  });

  document.addEventListener("input", function (event) {
    if (event.target.matches(".around textarea")) {
      var part = partOf(event.target);
      omitField(part).value = "";
      growAround(event.target);
      drawLine(part);
      notify(true);
      layout();
    }
  });

  document.addEventListener("focusout", function (event) {
    if (event.target.closest(".around.is-open")) {
      var part = partOf(event.target);
      whenReleased(function () {
        if (!line(part).contains(document.activeElement)) {
          closeLine(part);
        }
      });
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && event.target.matches(".around textarea") &&
        !document.querySelector(".pop > .chip-panel")) { // tag_rows.js closes the list first
      event.preventDefault();
      prompt().focus();
    }
  });

  /* ---- The text as it is sent ---- */

  function data() {
    var now = texts();
    return {
      prompt: prompt().value,
      roles: window.cardRoles.sent(),
      before: now.omitBefore ? "" : now.before,
      after: now.omitAfter ? "" : now.after,
      mention: modelRow().getAttribute("data-mention"),
      separator: modelRow().getAttribute("data-role-separator"),
      lead: modelRow().getAttribute("data-lead"),
    };
  }

  // Characters of the whole text and of the typed prompt alone.
  function lengths() {
    return {
      sent: window.promptText.length(window.promptText.compose(data())),
      typed: window.promptText.length(prompt().value),
    };
  }

  function drawSent(names) {
    var panel = document.getElementById("sent-panel");
    var list = document.createElement("dl");
    window.promptText.parts(data()).forEach(function (part) {
      var name = document.createElement("dt");
      var text = document.createElement("dd");
      name.textContent = names[part[0]];
      text.textContent = part[1];
      list.append(name, text);
    });
    panel.replaceChildren(list);
  }

  // The panel opens to the side with more room, inside the window.
  function placeSent() {
    var panel = document.getElementById("sent-panel");
    var box = panel.parentNode.getBoundingClientRect();
    var above = box.top - EDGE_PX;
    var below = window.innerHeight - box.bottom - EDGE_PX;
    panel.classList.toggle("is-up", above > below);
    panel.style.maxHeight = Math.max(above, below) + "px";
  }

  /* ---- Height ---- */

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

  // Height of the text, at most PROMPT_LINES lines. The field shrinks for the reading; the page must not scroll then.
  function textHeight(field) {
    var style = window.getComputedStyle(field);
    var padding = parseFloat(style.paddingTop) + parseFloat(style.paddingBottom);
    var scroll = [window.scrollX, window.scrollY, field.scrollTop];
    var height = field.style.height;
    field.style.height = "0px";
    var wanted = field.scrollHeight;
    field.style.height = height;
    field.scrollTop = scroll[2];
    if (window.scrollY !== scroll[1]) {
      window.scrollTo(scroll[0], scroll[1]);
    }
    return Math.min(wanted, PROMPT_LINES * parseFloat(style.lineHeight) + padding);
  }

  // What the window leaves for the prompt field when the card stands at its place with the page scrolled to the top.
  function room(rest) {
    var grid = document.querySelector(".generate-grid").getBoundingClientRect().top + window.scrollY;
    var notes = form().getBoundingClientRect().top - document.getElementById("generate-main").getBoundingClientRect().top;
    return window.innerHeight - grid - notes - rest - EDGE_PX;
  }

  function layout() {
    var field = prompt();
    if (pressed) {
      whenReleased(layout);
      return;
    }
    var strip = form().querySelector(".ref-line");
    var scrolled = strip.scrollTop;
    strip.style.maxHeight = "";
    var rest = form().offsetHeight - field.offsetHeight;
    var height;
    if (isPhone()) {
      height = Math.max(MIN_PHONE_PX, document.activeElement === field ? textHeight(field) : 0);
    } else {
      var free = room(rest);
      var base = savedHeight() || (twoColumns() ? CARD_SHARE * window.innerHeight + CARD_REST_PX - rest : 0);
      height = Math.max(MIN_PX, Math.min(Math.max(base, textHeight(field)), free));
      if (window.innerHeight >= LOW_WINDOW_PX && free < MIN_PX) {
        strip.style.maxHeight = Math.max(STRIP_MIN_PX, strip.offsetHeight - (MIN_PX - free)) + "px";
        strip.scrollTop = scrolled;
      }
    }
    field.style.height = Math.round(height) + "px";
    ownHeight = field.offsetHeight;
    fade();
  }

  function fade() {
    prompt().classList.toggle("is-scrolled", prompt().scrollTop > 2);
  }

  document.addEventListener("scroll", function (event) {
    if (event.target === prompt()) {
      fade();
    }
  }, true);

  ["focusin", "focusout"].forEach(function (name) {
    document.addEventListener(name, function (event) {
      if (event.target === prompt()) {
        whenReleased(layout);
      }
    });
  });

  // Before the layout that waits for the release: a height that differs now was dragged by hand.
  document.addEventListener("pointerup", function () {
    var field = prompt();
    if (field && ownHeight !== null && Math.abs(field.offsetHeight - ownHeight) > 2) {
      saveHeight(field.offsetHeight);
      whenReleased(layout);
    }
  });

  window.addEventListener("resize", function () {
    if (prompt()) {
      layout();
    }
  });

  // The rows of the card change their height through wrapping chips, notes and tags.
  function observe() {
    if (observer) {
      observer.disconnect();
    }
    observer = new ResizeObserver(function () {
      if (prompt()) {
        layout();
      }
    });
    Array.prototype.forEach.call(form().querySelectorAll(".job-row, .prompt-meta, .around, .ref-row"), function (part) {
      observer.observe(part);
    });
  }

  function start() {
    ["before", "after"].forEach(drawLine);
    observe();
    layout();
  }

  window.promptCard = {
    start: start,
    whenReleased: whenReleased,
    texts: texts,
    setTexts: setTexts,
    data: data,
    lengths: lengths,
    drawSent: drawSent,
    placeSent: placeSent,
    layout: layout,
  };
})();
