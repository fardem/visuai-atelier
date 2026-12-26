// Rows of tags (.tag-row in _shelf.html): as many tags as fit, a list of all of them, a menu at a tag, sorting by
// dragging.
(function () {
  "use strict";

  var FILTER_FROM = 12; // entries, from here on the list has a filter
  var HOLD_MS = 250; // a finger holds a tag this long before it can be dragged
  var MOUSE_START = 5; // pixels the mouse moves with the button down before a drag starts
  var TOUCH_SLOP = 10; // a finger moving this far before the hold ends scrolls instead
  var TAP_MS = 500; // the click of a finger comes this long after its release at most
  var SCROLL_EDGE = 28; // pixels at the ends of the list where it scrolls during a drag
  var PANEL_EDGE = 12; // distance of a panel to the edge of the window
  var MIN_PANEL = 180;
  var RESERVE = 1; // pixels a shared row leaves free, more than widths differ by rounding

  var open = null; // the open panel: { button, panel, row }
  var drag = null;
  var dropped = false; // the click that follows a drag is none
  var waiting = []; // rows to fit once no panel is open and nothing is dragged

  function fromTemplate(id) {
    return document.getElementById(id).content.firstElementChild.cloneNode(true);
  }

  function each(list, action) {
    Array.prototype.forEach.call(list, action);
  }

  function idOf(element) {
    return Number(element.getAttribute("data-id"));
  }

  /* ---- Panels ---- */

  function closePanel(focusButton) {
    if (!open) {
      return;
    }
    var was = open;
    open = null;
    was.button.setAttribute("aria-expanded", "false");
    was.panel.remove();
    if (focusButton) {
      was.button.focus();
    }
    fitWaiting();
  }

  // Opened with the mouse, a panel leaves the focus where it was, for example in the prompt.
  function hasFocus() {
    return open.button.parentNode.contains(document.activeElement);
  }

  // As high as the free space of the window, upwards where that is larger.
  function placePanel(button, panel) {
    var root = document.documentElement;
    panel.style.maxHeight = "none";
    var tabbar = document.querySelector(".tabbar");
    var at = button.getBoundingClientRect();
    var below = root.clientHeight - (tabbar ? tabbar.offsetHeight : 0) - at.bottom - PANEL_EDGE;
    var above = at.top - Math.max(0, document.querySelector(".topbar").getBoundingClientRect().bottom) - PANEL_EDGE;
    var up = panel.offsetHeight > below && above > below;
    panel.classList.toggle("is-up", up);
    panel.style.maxHeight = Math.max(MIN_PANEL, up ? above : below) + "px";
    panel.style.right = "auto";
    var left = button.parentNode.getBoundingClientRect().left;
    var most = root.clientWidth - PANEL_EDGE - panel.offsetWidth; // innerWidth grows with a panel over the edge
    panel.style.left = Math.max(PANEL_EDGE, Math.min(left, most)) - left + "px";
  }

  function showPanel(button, panel, row) {
    closePanel();
    button.after(panel);
    button.setAttribute("aria-expanded", "true");
    open = { button: button, panel: panel, row: row };
    placePanel(button, panel);
  }

  // iOS Safari sends no click for a tap on content that is not interactive.
  document.addEventListener("pointerdown", function (event) {
    dropped = false;
    if (open && !open.button.parentNode.contains(event.target)) {
      closePanel();
    }
  }, true);

  document.addEventListener("focusin", function (event) {
    if (open && !open.button.parentNode.contains(event.target)) {
      closePanel();
    }
  });

  function placeAgain() {
    if (open) {
      var rows = open.panel.querySelector(".list-rows");
      var top = rows ? rows.scrollTop : 0;
      placePanel(open.button, open.panel);
      if (rows) {
        rows.scrollTop = top;
      }
    }
  }

  window.addEventListener("resize", placeAgain);

  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") {
      return;
    }
    if (drag && drag.active) {
      endDrag(false);
    } else if (open) {
      event.preventDefault();
      closePanel(hasFocus());
    }
  });

  /* ---- Sorting by dragging: the mouse at once, a finger after a short hold ---- */

  // `upright`: the items stand below each other. done() runs after a drag that changed the order.
  function sortable(box, selector, upright, done) {
    box.addEventListener("pointerdown", function (event) {
      var item = event.target.closest(selector);
      if (drag || !item || event.button !== 0 || event.target.closest(".edit") ||
          (!upright && event.target.closest(".chip-panel"))) {
        return;
      }
      drag = {
        box: box, item: item, selector: selector, upright: upright, done: done, next: item.nextElementSibling,
        pressed: event.target.closest("button"), far: false, // a press that hardly moves stays a click
        pointer: event.pointerId, touch: event.pointerType !== "mouse", active: false, timer: null, scrollTimer: null,
        startX: event.clientX, startY: event.clientY, x: event.clientX, y: event.clientY,
      };
      if (drag.touch) {
        drag.timer = setTimeout(startDrag, HOLD_MS);
      }
    });
  }

  function startDrag() {
    if (!drag.upright) {
      if (open && open.button === drag.pressed) {
        drag.pressed = null; // the click on it would open the panel again
      }
      closePanel();
    }
    drag.active = true;
    drag.item.classList.add("is-dragging");
    document.documentElement.classList.add("is-sorting");
    try {
      drag.box.setPointerCapture(drag.pointer);
    } catch (error) {
      // the pointer is already gone; the next pointer event ends the drag
    }
  }

  function follow() {
    clearTimeout(drag.scrollTimer);
    var nearest = null;
    each(drag.box.querySelectorAll(drag.selector), function (item) {
      if (item === drag.item || !item.offsetWidth) {
        return;
      }
      var at = item.getBoundingClientRect();
      var x = drag.x - at.left - at.width / 2;
      var y = drag.y - at.top - at.height / 2;
      var distance = (drag.upright ? 0 : x * x) + 9 * y * y; // the line under the pointer goes before a closer tag
      if (!nearest || distance < nearest.distance) {
        nearest = { item: item, distance: distance, after: drag.upright ? y > 0 : x > 0 };
      }
    });
    if (nearest) {
      var before = nearest.after ? nearest.item.nextElementSibling : nearest.item;
      var hidden = drag.upright ? null : nearest.item.previousElementSibling;
      while (hidden && hidden.hidden) { // behind hidden tags stands the chosen one, any other would be hidden there
        before = hidden;
        hidden = hidden.previousElementSibling;
      }
      if (before !== drag.item && before !== drag.item.nextElementSibling) {
        nearest.item.parentNode.insertBefore(drag.item, before);
      }
    }
    if (drag.upright) {
      scrollList();
    }
  }

  // The list scrolls while the pointer rests at its upper or lower end.
  function scrollList() {
    var at = drag.box.getBoundingClientRect();
    var before = drag.box.scrollTop;
    drag.box.scrollTop += drag.y < at.top + SCROLL_EDGE ? -8 : drag.y > at.bottom - SCROLL_EDGE ? 8 : 0;
    if (drag.box.scrollTop !== before) {
      drag.scrollTimer = setTimeout(follow, 16);
    }
  }

  function endDrag(keep) {
    var was = drag;
    drag = null;
    clearTimeout(was.timer);
    clearTimeout(was.scrollTimer);
    if (!was.active) {
      fitWaiting();
      return;
    }
    was.item.classList.remove("is-dragging");
    document.documentElement.classList.remove("is-sorting");
    if (!keep || !was.far) {
      was.item.parentNode.insertBefore(was.item, was.next);
    } else if (was.item.nextElementSibling !== was.next) {
      was.done();
    }
    if (keep && !was.far && was.pressed) {
      was.pressed.click();
    }
    dropped = true;
    setTimeout(function () {
      dropped = false;
    }, was.touch ? TAP_MS : 0);
    fitWaiting();
  }

  document.addEventListener("pointermove", function (event) {
    if (!drag || event.pointerId !== drag.pointer) {
      return;
    }
    drag.x = event.clientX;
    drag.y = event.clientY;
    var moved = Math.max(Math.abs(drag.x - drag.startX), Math.abs(drag.y - drag.startY));
    drag.far = drag.far || moved > TOUCH_SLOP;
    if (!drag.active) {
      if (drag.touch && moved > TOUCH_SLOP) {
        endDrag(false);
        return;
      }
      if (drag.touch || moved < MOUSE_START) {
        return;
      }
      startDrag();
    }
    follow();
  });

  document.addEventListener("pointerup", function (event) {
    if (drag && event.pointerId === drag.pointer) {
      endDrag(true);
    }
  });

  document.addEventListener("pointercancel", function (event) {
    if (drag && event.pointerId === drag.pointer) {
      endDrag(false);
    }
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
    if (drag && drag.touch) {
      event.preventDefault();
    }
  });

  /* ---- Number of visible tags ---- */

  function wait(row) {
    if (waiting.indexOf(row) < 0) {
      waiting.push(row);
    }
  }

  function fitWaiting() {
    window.promptCard.whenReleased(fitNow); // tags that move between press and release would miss their click
  }

  function fitNow() {
    if (!drag) {
      waiting.splice(0).forEach(function (row) {
        row.fit();
      });
    }
  }

  function lineCount(tags) {
    var tops = [];
    tags.forEach(function (tag) {
      if (!tag.hidden && tops.indexOf(tag.offsetTop) < 0) {
        tops.push(tag.offsetTop);
      }
    });
    return tops.length;
  }

  // In the next frame: a new size within the callback is an error of the observer.
  function onNewWidth(element, action) {
    var width = 0;
    new ResizeObserver(function () {
      window.requestAnimationFrame(function () {
        if (element.clientWidth !== width) {
          width = element.clientWidth;
          action();
        }
      });
    }).observe(element);
  }

  // Two rows in `element`: side by side (.is-one-row) while all of both fits there uncut, else each on its own lines.
  function shareRow(element, rows) {
    var shelf = { use: use, fit: fit };

    // Off while the rows stand elsewhere, each alone.
    function use(on) {
      element.classList.remove("is-one-row");
      rows.forEach(function (row) {
        row.setShelf(on ? shelf : null);
      });
      if (on) {
        fit();
      }
    }

    function isWideEnough() {
      var room = element.getBoundingClientRect().width;
      element.classList.add("is-one-row", "is-measured"); // as wide as its content
      var needed = element.getBoundingClientRect().width;
      element.classList.remove("is-measured");
      return needed + RESERVE <= room;
    }

    // With an open panel or during a drag two rows stay two; only a row that has become too wide changes.
    function fit() {
      if (!element.clientWidth) {
        return;
      }
      var held = drag || open;
      if (held) {
        wait(shelf);
      }
      element.style.minHeight = element.getBoundingClientRect().height + "px"; // a page at its end would scroll
      if (!held) {
        rows.forEach(function (row) {
          row.showEverything();
        });
      }
      var oneRow = (!held || element.classList.contains("is-one-row")) && isWideEnough();
      element.classList.toggle("is-one-row", oneRow);
      if (!oneRow) {
        rows.forEach(function (row) {
          row.hideRest();
        });
      }
      element.style.minHeight = "";
      if (!oneRow) {
        placeAgain();
      }
    }

    window.addEventListener("resize", fit); // the observer reports after the narrower window is painted
    onNewWidth(element, fit);

    return shelf;
  }

  // options, all functions but the first: newLabel, allLabel(count), editLabel(name), pick(id), edit(id), add(),
  // sort(ids), menu(id) → { note: Node[], changed, items: [{ label, action } or null for a line] }
  function create(element, options) {
    var first = element.querySelector("[data-first]");
    var box = element.querySelector(".tags");
    var all = element.querySelector("[data-all]");
    var add = element.querySelector("[data-new]");
    var entries = [];
    var shown = ""; // ids, names and the chosen one, which decide what fits
    var listed = ""; // what the open list shows
    var shelf = null; // from shareRow(), while the row stands there
    var row = {
      element: element, draw: draw, setShelf: setShelf, fit: fit, showEverything: showEverything, hideRest: hideRest,
      focus: focus,
    };

    function entryOf(id) {
      return entries.filter(function (entry) {
        return entry.id === id;
      })[0];
    }

    function tagOf(id) {
      return box.querySelector('[data-id="' + id + '"]');
    }

    function order(items) {
      return Array.prototype.map.call(items, idOf);
    }

    // The button of the list: a pencil, "All n" while tags are hidden.
    function showAll(more) {
      all.classList.toggle("has-menu", more);
      all.classList.toggle("is-icon", !more);
      all.querySelector("span").textContent = more ? options.allLabel(entries.length) : "";
    }

    function fit() {
      if (shelf) {
        shelf.fit();
      } else {
        hideRest();
      }
    }

    function showEverything() {
      each(box.querySelectorAll(".pop"), function (tag) {
        if (!entryOf(idOf(tag.firstElementChild))) {
          tag.remove(); // its entry is gone since the drag began
        }
        tag.hidden = false;
      });
      add.parentNode.hidden = !entries.length;
      showAll(false);
    }

    function hideRest() {
      if (drag || (open && element.contains(open.button))) {
        wait(shelf || row);
        return;
      }
      if (!element.clientWidth || !entries.length) {
        return;
      }
      showEverything();
      var tags = Array.prototype.slice.call(box.children);
      element.classList.add("is-measured");
      if (shelf) {
        fitTwoLines(tags);
      } else {
        fitOneLine(tags);
      }
      element.classList.remove("is-measured");
    }

    function isKept(tag) {
      return entryOf(idOf(tag.firstElementChild)).keep;
    }

    // Tags at the end go first; the chosen one stays, then it ends the second line.
    function fitTwoLines(tags) {
      if (lineCount(tags) <= 2) {
        return;
      }
      showAll(true);
      var free = tags.filter(function (tag) {
        return !isKept(tag);
      });
      var show = function (count) {
        free.forEach(function (tag, index) {
          tag.hidden = index >= count;
        });
      };
      var fits = 0;
      var most = free.length;
      while (fits < most) { // halving, because every count lays out the whole row
        var middle = Math.ceil((fits + most) / 2);
        show(middle);
        if (lineCount(tags) > 2) {
          most = middle - 1;
        } else {
          fits = middle;
        }
      }
      show(fits);
    }

    // The button for a new entry goes when that makes room for one more tag; it also stands in the list.
    function fitOneLine(tags) {
      var gap = parseFloat(window.getComputedStyle(element).columnGap);
      var total = function (items) {
        return items.reduce(function (sum, item) {
          return sum + item.offsetWidth + gap;
        }, 0);
      };
      var plus = total([add.parentNode]);
      if (total(tags) + total([all.parentNode]) + plus - gap <= element.clientWidth) {
        return;
      }
      showAll(true);
      var free = tags.filter(function (tag) {
        return !isKept(tag);
      });
      var room = element.clientWidth + gap - total([all.parentNode]) - total(tags.filter(isKept));
      var fitting = function (space) {
        var count = 0;
        while (count < free.length && space >= free[count].offsetWidth + gap) {
          space -= free[count].offsetWidth + gap;
          count += 1;
        }
        return count;
      };
      var withPlus = fitting(room - plus);
      var without = fitting(room);
      var drop = without > withPlus || room < plus;
      add.parentNode.hidden = drop;
      free.forEach(function (tag, index) {
        tag.hidden = index >= (drop ? without : withPlus);
      });
    }

    function setShelf(next) {
      shelf = next;
      element.classList.toggle("is-cloud", !!shelf);
      if (!shelf) {
        fit();
      }
    }

    function paint(tag, entry) {
      var button = tag.firstElementChild;
      button.setAttribute("data-id", entry.id);
      button.title = entry.title;
      button.firstElementChild.textContent = entry.name;
      button.lastElementChild.textContent = entry.state ? " " + entry.state : "";
      button.setAttribute("aria-pressed", String(!!entry.on));
      button.classList.toggle("is-on", !!entry.on);
      button.classList.toggle("is-changed", !!entry.state);
      button.classList.toggle("is-off", !!entry.off);
      button.classList.toggle("is-sent", !!entry.sent);
      button.classList.toggle("has-menu", !!entry.menu);
      if (entry.menu && !button.hasAttribute("aria-expanded")) {
        button.setAttribute("aria-expanded", "false");
      } else if (!entry.menu) {
        button.removeAttribute("aria-expanded");
      }
      tag.classList.toggle("is-kept", !!entry.keep);
    }

    // Entry: { id, name, title, small, mark, state, on, keep, off, sent, menu, listOnly }. keep: always visible; small
    // and mark: second line and note in the list; state: what a screen reader adds to the name.
    function draw(next) {
      entries = next;
      var tags = next.filter(function (entry) {
        return !entry.listOnly;
      });
      if (open && open.row === row && open.button !== all &&
          !tags.some(function (entry) { return entry.id === idOf(open.button) && entry.menu; })) {
        closePanel();
      }
      first.hidden = next.length > 0;
      box.hidden = all.parentNode.hidden = !next.length;
      if (!next.length) {
        add.parentNode.hidden = true; // otherwise fit() decides
      }
      var nodes = tags.map(function (entry) {
        var button = tagOf(entry.id);
        var tag = button ? button.parentNode : fromTemplate("tag-template");
        paint(tag, entry);
        return tag;
      });
      if (!drag && tagOrder(nodes).join() !== tagOrder(box.children).join()) {
        var focused = box.contains(document.activeElement) ? idOf(document.activeElement) : 0;
        box.replaceChildren.apply(box, nodes);
        if (focused) {
          focus(focused); // a node that moves loses it
        }
      }
      if (open && open.button === all) {
        fillList(open.panel);
      } else if (open && open.row === row) {
        fillMenu(open.panel, idOf(open.button));
        placeAgain();
      }
      var now = JSON.stringify(tags.map(function (entry) {
        return [entry.id, entry.name, !!entry.keep];
      }).concat(next.length));
      if (now !== shown) {
        shown = now;
        fit();
      }
    }

    function tagOrder(nodes) {
      return Array.prototype.map.call(nodes, function (tag) {
        return idOf(tag.firstElementChild);
      });
    }

    // The tag, or the button of the list while the tag is hidden or gone.
    function focus(id) {
      var button = tagOf(id);
      if (button && button.offsetWidth) {
        button.focus();
      } else {
        (entries.length ? all : first).focus();
      }
    }

    /* ---- Menu and list ---- */

    function menuItem(item) {
      var button = document.createElement(item ? "button" : "hr");
      if (item) {
        button.type = "button";
        button.textContent = item.label;
        button.addEventListener("click", function () {
          closePanel(hasFocus());
          item.action();
        });
      }
      return button;
    }

    function menuPanel(id) {
      var panel = fromTemplate("menu-template");
      fillMenu(panel, id);
      return panel;
    }

    // An action sends the version of the entry that it was made for, so a change of the entries draws the menu again.
    function fillMenu(panel, id) {
      var menu = options.menu(id);
      var note = panel.querySelector(".note");
      var focused = panel.contains(document.activeElement) ? document.activeElement.textContent : "";
      var items = menu.items.map(menuItem);
      note.replaceChildren.apply(note, menu.note);
      note.classList.toggle("is-change", menu.changed);
      panel.replaceChildren.apply(panel, [note].concat(items));
      if (focused) {
        (items.filter(function (item) { return item.textContent === focused; })[0] || open.button).focus();
      }
    }

    function listRow(entry) {
      var line = fromTemplate("list-row-template");
      var pick = line.querySelector(".pick");
      var edit = line.querySelector(".edit");
      line.setAttribute("data-id", entry.id);
      line.classList.toggle("is-off", !!entry.off);
      pick.title = entry.small;
      pick.classList.toggle("is-current", !!entry.on);
      if (entry.on) {
        pick.setAttribute("aria-current", "true");
      }
      pick.querySelector("span > span").textContent = entry.name;
      pick.querySelector("em").textContent = entry.mark;
      pick.querySelector("small").textContent = entry.small;
      edit.title = options.editLabel(entry.name);
      edit.setAttribute("aria-label", edit.title);
      return line;
    }

    function fillList(panel) {
      var now = JSON.stringify(entries);
      if (now === listed || drag) {
        return;
      }
      listed = now;
      var rows = panel.querySelector(".list-rows");
      var top = rows.scrollTop;
      var focused = rows.contains(document.activeElement) ? document.activeElement : null;
      rows.replaceChildren.apply(rows, entries.map(listRow));
      filterList(panel);
      rows.scrollTop = top;
      if (focused) {
        var line = rows.querySelector('[data-id="' + idOf(focused.closest(".list-row")) + '"]');
        if (line) {
          line.querySelector(focused.classList.contains("edit") ? ".edit" : ".pick").focus();
        }
      }
    }

    function filterList(panel) {
      var filter = panel.querySelector(".list-filter");
      filter.hidden = entries.length < FILTER_FROM && !filter.value;
      var needle = filter.value.trim().toLowerCase();
      var found = 0;
      each(panel.querySelectorAll(".list-row"), function (line) {
        line.hidden = line.querySelector(".pick").textContent.toLowerCase().indexOf(needle) < 0;
        found += line.hidden ? 0 : 1;
      });
      panel.querySelector(".note").hidden = found > 0 || !entries.length;
    }

    function listPanel() {
      var panel = fromTemplate("list-template");
      var rows = panel.querySelector(".list-rows");
      var filter = panel.querySelector(".list-filter");
      panel.querySelector(".new span").textContent = options.newLabel;
      listed = "";
      fillList(panel);
      filter.addEventListener("input", function () {
        filterList(panel);
      });
      // in the job card these would ask for the price again and send the form
      filter.addEventListener("change", function (event) {
        event.stopPropagation();
      });
      filter.addEventListener("keydown", function (event) {
        if (event.key === "Enter") {
          event.preventDefault();
        }
      });
      sortable(rows, ".list-row", true, function () {
        options.sort(order(rows.children));
      });
      rows.addEventListener("keydown", function (event) {
        var step = event.altKey ? { ArrowUp: -1, ArrowDown: 1 }[event.key] : 0;
        var line = event.target.closest(".list-row");
        if (step && line) {
          event.preventDefault();
          moveRow(rows, line, step);
        }
      });
      panel.addEventListener("click", function (event) {
        var button = event.target.closest("button");
        var line = event.target.closest(".list-row");
        if (!button) {
          return;
        }
        closePanel(hasFocus());
        if (!line) {
          options.add();
        } else if (button.classList.contains("edit")) {
          options.edit(idOf(line));
        } else {
          options.pick(idOf(line));
        }
      });
      return panel;
    }

    // One place up or down among the rows that the filter shows.
    function moveRow(rows, line, step) {
      var lines = Array.prototype.slice.call(rows.children);
      var from = lines.indexOf(line);
      var to = from + step;
      while (lines[to] && lines[to].hidden) {
        to += step;
      }
      if (lines[to]) {
        lines.splice(to, 0, lines.splice(from, 1)[0]);
        options.sort(order(lines)); // draws the list again
        document.activeElement.scrollIntoView({ block: "nearest" });
      }
    }

    /* ---- Events ---- */

    // The prompt keeps its focus and its selection.
    element.addEventListener("mousedown", function (event) {
      if (event.target.closest("button")) {
        event.preventDefault();
      }
    });

    element.addEventListener("click", function (event) {
      var button = event.target.closest(".tag");
      if (!button) {
        return;
      }
      if (button === first || button === add) {
        closePanel();
        options.add();
      } else if (open && open.button === button) {
        closePanel();
      } else if (button === all) {
        showPanel(all, listPanel(), row);
      } else if (entryOf(idOf(button)).menu) {
        showPanel(button, menuPanel(idOf(button)), row);
      } else {
        closePanel();
        options.pick(idOf(button));
      }
    });

    sortable(box, ".pop", false, function () {
      options.sort(tagOrder(box.children));
    });

    // Side by side the rows change their width with the layout, so there the shelf is observed.
    onNewWidth(element, function () {
      if (!shelf) {
        fit();
      }
    });

    document.fonts.ready.then(fit);
    document.fonts.addEventListener("loadingdone", fit); // for letters that only a later name brings

    return row;
  }

  window.tagRows = { create: create, shareRow: shareRow, closePanel: closePanel };
})();
