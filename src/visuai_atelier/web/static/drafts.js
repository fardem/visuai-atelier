// Generate page: the draft of the card on the server (web/drafts.py). What the server has not confirmed yet stays in
// localStorage, one record per opened page: { page, pages, base, draft, time }, see Drafts.save in drafts.py.
(function () {
  "use strict";

  var PREFIX = { image: "atelier.draft.", video: "atelier.videoDraft." };
  var BROWSER = "atelier.browser";
  var SEND_MS = 2700; // with SAVE_MS of generate.js, the server has a change after 3 seconds
  var RETRY_MS = 30000; // after a request that failed
  var ANSWER_MS = 30000; // longest wait for an answer
  var AWAY_MS = 30000; // after so long without pointer or key, the user may have been at another device
  var ACTION_MS = 10000; // a message with a button stays this long

  var data = JSON.parse(document.getElementById("draft-data").textContent);
  var texts = JSON.parse(document.getElementById("generate-texts").textContent);
  var browser = browserId();
  var page = browser + "." + random();
  var pages = {}; // the changes in the card: opened page → number of its last one
  var base = data.stored ? data.stored.version : 0; // the version that the card goes on from
  var known = null; // the card as the server has it, as text; null while that is open
  var kept = null; // the card at change pages[page]
  var sending = null; // the card as it is on its way
  var saves = 0; // number of the last save; only its answer counts
  var other = null; // a version from elsewhere that waits for the user's choice
  var asking = false;
  var timer = null; // of a change
  var retry = null; // of a request that failed
  var active = Date.now();
  var dropMessage = function () {}; // takes the message of show() away
  var card = null; // window.atelierCard

  pages[page] = 0;

  function random() {
    return Date.now().toString(36) + Math.random().toString(36).slice(2, 10); // randomUUID needs https
  }

  // The same in all tabs.
  function browserId() {
    var id = random();
    try {
      id = window.localStorage.getItem(BROWSER) || id;
      window.localStorage.setItem(BROWSER, id);
    } catch (error) {
      // private mode
    }
    return id;
  }

  function text() {
    return JSON.stringify(card.draft());
  }

  /* ---- localStorage ---- */

  // "/" stands in no project name.
  function prefix(project) {
    return PREFIX[card.kind] + data.user + "/" + (project || card.project) + "/";
  }

  function read(key) {
    try {
      var found = JSON.parse(window.localStorage.getItem(key));
      return found && typeof found === "object" ? found : null;
    } catch (error) {
      return null;
    }
  }

  function remove(key) {
    try {
      window.localStorage.removeItem(key);
    } catch (error) {
      // private mode
    }
  }

  // The newest first, also those under a former name of the project; the key without user and page holds a bare draft
  // from the time when only the browser kept it.
  function records() {
    var names = [card.project].concat(data.former);
    var bare = names.map(function (name) {
      return PREFIX[card.kind] + name;
    });
    var keys = [];
    try {
      keys = Object.keys(window.localStorage);
    } catch (error) {
      // private mode
    }
    return keys.filter(function (key) {
      return read(key) && (bare.indexOf(key) >= 0 || names.some(function (name) {
        return key.indexOf(prefix(name)) === 0;
      }));
    }).map(function (key) {
      var record = bare.indexOf(key) >= 0 ? { page: "", pages: {}, base: 0, draft: read(key), time: 0 } : read(key);
      return Object.assign(record, { key: key });
    }).sort(function (one, two) {
      return two.time - one.time;
    });
  }

  // Returns the record, which is also what the server gets.
  function keep(draft) {
    var now = JSON.stringify(draft);
    if (now !== kept) {
      kept = now;
      pages[page] += 1;
    }
    var record = JSON.stringify({ page: page, pages: pages, base: base, draft: draft, time: Date.now() });
    try {
      window.localStorage.setItem(prefix() + page, record);
    } catch (error) {
      // private mode or full storage: only the server keeps the draft
    }
    return record;
  }

  /* ---- Comparing ---- */

  // Whether something typed or chosen is lost when `next` takes the place of the draft; Clear leaves the texts around
  // the prompt, so only another one counts.
  function hasText(draft, next) {
    var around = draft.texts || {};
    return !!String(draft.prompt || "").trim() || (draft.references || []).length > 0 ||
      ["before", "after"].some(function (part) {
        return around[part] && around[part] !== (next.texts || {})[part];
      });
  }

  // What the user types and chooses, without the values of the chips.
  function same(one, two) {
    var parts = [one, two].map(function (draft) {
      var around = draft.texts || {};
      var roles = draft.roles || {};
      return JSON.stringify([draft.prompt || "", (draft.references || []).map(function (path) {
        return [path, roles[path] || ""];
      }), around.before || "", around.after || ""]);
    });
    return parts[0] === parts[1];
  }

  // Whether `changes`, the pages of the server's draft or of another record, contain the last one of `record`.
  function isIn(record, changes) {
    return changes[record.page] >= record.pages[record.page];
  }

  // Whether nothing in the server's draft is missing in `record`. The same rule as in Drafts.save.
  function goesOnFrom(record, stored) {
    return record.base === stored.version || isIn(stored, record.pages);
  }

  /* ---- Sending ---- */

  function changed() {
    if (text() === known) {
      remove(prefix() + page);
      return;
    }
    dropMessage(); // its Undo would take away what was typed since
    keep(card.draft());
    timer = timer || setTimeout(send, SEND_MS);
  }

  // The card shows the server's draft.
  function settled() {
    known = text();
    kept = null; // back to an earlier text is a change, too
    changed();
  }

  // Resolves to { status, answer }; status 0 without a readable answer.
  function request(options) {
    return fetch("/projects/" + encodeURIComponent(card.project) + "/drafts/" + card.kind, Object.assign({
      credentials: "same-origin", cache: "no-store", signal: AbortSignal.timeout(ANSWER_MS),
      headers: { Accept: "application/json", "Content-Type": "application/json" },
    }, options)).then(function (response) {
      return response.json().then(function (answer) {
        return { status: response.status, answer: answer };
      });
    }).catch(function () {
      return { status: 0 };
    });
  }

  // One save at a time; only a page that is being left does not wait for the answer.
  function send(leaving, back) {
    clearTimeout(timer);
    clearTimeout(retry);
    timer = null;
    var now = text();
    if (other || now === known || now === sending || (sending !== null && !leaving)) {
      return;
    }
    sending = now;
    known = null;
    saves += 1;
    var number = saves;
    request({ method: "POST", keepalive: !!leaving, body: keep(card.draft()) }).then(function (result) {
      if (number !== saves) {
        return;
      }
      sending = null;
      if (result.status === 409) {
        take(result.answer, back);
      } else if (result.status === 200) {
        base = result.answer.version;
        known = now;
        onlyOwnChanges();
        changed();
      } else if (result.status !== 413) { // too long: tried again with the next change
        retry = setTimeout(send, RETRY_MS);
      }
    });
  }

  // The version that the card goes on from has the others.
  function onlyOwnChanges() {
    var own = pages[page];
    pages = {};
    pages[page] = own;
  }

  /* ---- A version from elsewhere ---- */

  // back: the page was restored by the Back button, so its text is as old as in a page opened anew.
  function take(stored, back) {
    var mine = card.draft();
    var now = text();
    var unsent = now !== known && !(now === kept && isIn({ page: page, pages: pages }, stored.pages));
    var typed = unsent && hasText(mine, stored.draft);
    setOther(null);
    if (goesOnFrom({ base: base, pages: pages }, stored) ||
        (typed && (same(stored.draft, mine) || !hasText(stored.draft, mine)))) {
      base = stored.version;
      send();
    } else if (typed) {
      ask(stored);
    } else if (!back && stored.page.split(".")[0] === browser) {
      settled(); // written in another tab: this one keeps its text, and the next change in it asks
    } else {
      card.holdGenerate();
      show(stored, unsent || hasText(mine, stored.draft) ? mine : null);
    }
  }

  // `mine`: what a message offers to bring back.
  function show(stored, mine) {
    base = stored.version;
    onlyOwnChanges();
    dropMessage();
    var fields = card.fields(); // with the service, which the draft leaves out
    card.show(stored.draft, true, fields);
    if (mine) {
      var undo = function () {
        card.show(mine, false, fields);
      };
      dropMessage = window.atelierToast(texts.draftTaken, { ms: ACTION_MS, action: { label: texts.undo, onClick: undo } });
    }
  }

  function setOther(stored) {
    other = stored;
    document.getElementById("draft-note").hidden = !stored;
    window.promptCard.layout();
  }

  // Until the user has chosen, nothing is sent and the record keeps its base, so that a reload asks again.
  function ask(stored) {
    known = null;
    setOther(stored);
  }

  document.addEventListener("click", function (event) {
    var button = event.target.closest ? event.target.closest("[data-draft]") : null;
    if (!button || !other) {
      return;
    }
    var stored = other;
    setOther(null);
    if (button.getAttribute("data-draft") === "show") {
      show(stored, card.draft());
    } else {
      base = stored.version;
      send();
    }
  });

  /* ---- Looking at the server ---- */

  function check(back) {
    if (asking || sending !== null || card.busy()) {
      return;
    }
    if (!other && text() !== known) {
      send(false, back);
      return;
    }
    asking = true;
    request({}).then(function (result) {
      asking = false;
      var stored = result.status === 200 ? result.answer : null;
      if (stored && stored.version > (other || { version: base }).version && sending === null && !card.busy()) {
        take(stored, back);
      }
    });
  }

  function leave() {
    changed(); // also what is not sent before the user has chosen
    send(true);
  }

  function listen() {
    document.addEventListener("visibilitychange", function () {
      if (document.visibilityState === "visible") {
        check();
      } else {
        leave();
      }
    });
    window.addEventListener("focus", function () {
      check();
    });
    window.addEventListener("pageshow", function (event) {
      if (event.persisted) { // the answers to requests from before may never come
        sending = null;
        asking = false;
        check(true);
      }
    });
    window.addEventListener("pagehide", leave);
    ["pointermove", "pointerdown", "keydown"].forEach(function (name) {
      document.addEventListener(name, function () {
        var before = active;
        active = Date.now();
        if (active - before > AWAY_MS) {
          check();
        }
      }, true);
    });
  }

  /* ---- Opening the page ---- */

  // The draft to show: { draft, stored } (stored: the server has it), or null.
  function start() {
    var stored = data.stored;
    var mine = null;
    card = window.atelierCard;
    listen(); // here, so that generate_video.js, loaded later, sets the length first when the page is left
    records().forEach(function (record, index, all) {
      var done = all.some(function (later) {
        return later !== record && isIn(record, later.pages);
      }) || (stored && isIn(record, stored.pages));
      if (done || (stored && !goesOnFrom(record, stored) &&
          (same(stored.draft, record.draft) || !hasText(record.draft, stored.draft)))) {
        remove(record.key);
      } else {
        mine = mine || record; // another one comes up when the page is opened the next time
      }
    });
    if (!mine) {
      return stored && { draft: stored.draft, stored: true };
    }
    var asks = stored && !goesOnFrom(mine, stored) && hasText(stored.draft, mine.draft);
    Object.assign(pages, mine.pages);
    base = asks ? mine.base : base;
    remove(mine.key);
    keep(mine.draft);
    if (asks) {
      ask(stored);
    }
    return { draft: mine.draft, stored: false };
  }

  window.cardDrafts = { start: start, changed: changed, settled: settled };
})();
