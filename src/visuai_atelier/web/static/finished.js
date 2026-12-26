// The message when a job ends: in the app while a tab is in front, else from the browser if #notify in the settings
// switched it on (window.atelierNotify), else a mark in the title. The number at the Inbox follows, too.
(function () {
  "use strict";

  var ASK_MS = 5000;
  var FRONT_MS = 2 * ASK_MS; // a tab in front renews its time stamp with every round
  var LOCK_MS = 1000;
  var TOAST_MS = 10000;
  var MAX_TOASTS = 4; // fit on the screen of a phone; the next ones follow
  var MAX_IDS = 50; // as MAX_STATE_IDS in web/generate.py
  var MAX_REPORTED = 100;
  var MARK = "● ";
  var OPEN_KEY = "atelier.jobs.open"; // ids that no tab has reported yet
  var REPORTED_KEY = "atelier.jobs.reported"; // "<id> <end>": a page from the browser's history names old jobs again
  var FRONT_KEY = "atelier.jobs.front"; // when a tab was last in front
  var ON_KEY = "atelier.notify";

  var kept = {}; // the values that localStorage did not take
  var ended = {}; // id → answer of the server, until a tab has reported the job
  var announced = {}; // id → end of the job for which this page has sent job-ended
  var lineJob = null; // the job that the line Last job shows as running
  var refused = false; // the browser has refused a message
  var ownStamp = 0;
  var timer = null;
  var asking = false;
  var stopped = false;

  function load(key) {
    try {
      return key in kept ? kept[key] : JSON.parse(localStorage.getItem(key));
    } catch (error) {
      return null;
    }
  }

  function save(key, value) {
    try {
      localStorage.setItem(key, JSON.stringify(value));
      delete kept[key];
    } catch (error) {
      kept[key] = value;
    }
  }

  function list(key) {
    var value = load(key);
    return Array.isArray(value) ? value : [];
  }

  // The ids in the old or new value of a storage event, which is null when the key did not exist.
  function idsIn(text) {
    try {
      return JSON.parse(text) || [];
    } catch (error) {
      return [];
    }
  }

  function add(ids) {
    var open = list(OPEN_KEY);
    var fresh = ids.filter(function (id) {
      return id && open.indexOf(id) < 0;
    });
    if (fresh.length) {
      save(OPEN_KEY, open.concat(fresh));
    }
  }

  function remove(ids) {
    save(OPEN_KEY, list(OPEN_KEY).filter(function (id) {
      return ids.indexOf(id) < 0;
    }));
  }

  /* ---- Messages of the browser ---- */

  // False where pages may not show messages: the constructor throws in Chrome on Android.
  function show(title, text, tag, url) {
    try {
      var icon = document.querySelector('link[rel="apple-touch-icon"]');
      var note = new Notification(title, { body: text, tag: tag, icon: icon ? icon.href : "" });
      note.onclick = function () {
        window.focus();
        note.close();
        if (url) {
          location.href = url;
        }
      };
      return true;
    } catch (error) {
      refused = true;
      return false;
    }
  }

  // "on", "off", "blocked", "insecure" or "unsupported", as in the data attributes of #notify.
  function state() {
    try {
      if (!window.isSecureContext) {
        return "insecure";
      }
      if (Notification.permission === "default") {
        new Notification(""); // shows nothing without permission, but throws where pages may not show messages
      }
      return refused ? "unsupported" : Notification.permission === "denied" ? "blocked"
        : Notification.permission === "granted" && load(ON_KEY) ? "on" : "off";
    } catch (error) {
      return "unsupported";
    }
  }

  window.atelierNotify = {
    show: show,
    state: state,
    turn: function (on) {
      save(ON_KEY, on);
    },
  };

  /* ---- Reporting ---- */

  function inFront() {
    return document.visibilityState === "visible" && document.hasFocus();
  }

  function anotherTabInFront() {
    var stamp = load(FRONT_KEY);
    return stamp !== ownStamp && Math.abs(Date.now() - stamp) < FRONT_MS;
  }

  // In the window, above the tab bar of a phone and not behind the large view.
  function isShownHere(id) {
    var bottom = window.innerHeight - document.querySelector(".tabbar").offsetHeight;
    var places = document.querySelectorAll('#job-status[data-status="/jobs/' + id + '/status"], ' +
      ':is(#last-job-line, #job-list) a[href="/jobs/' + id + '"]');
    return !document.querySelector("dialog:modal") && Array.prototype.some.call(places, function (place) {
      var box = place.getBoundingClientRect();
      return box.bottom > 0 && box.top < bottom;
    });
  }

  // A modal dialog would cover the message, and the line Last job may be about to show the same job.
  function mustWait() {
    return !!document.querySelector("dialog:modal:not(:has(#toasts)), #last-job.htmx-request");
  }

  function toast(job) {
    window.atelierToast(job.title + " · " + job.text, { ms: TOAST_MS, error: job.failed, action: {
      label: document.getElementById("toasts").getAttribute("data-open-job"), href: job.url } });
  }

  function mark(on) {
    var marked = document.title.indexOf(MARK) === 0;
    if (on !== marked) {
      document.title = on ? MARK + document.title : document.title.slice(MARK.length);
    }
  }

  // The jobs that ended and that no tab has reported yet.
  function waiting() {
    var open = list(OPEN_KEY);
    Object.keys(ended).forEach(function (id) {
      if (open.indexOf(id) < 0) {
        delete ended[id];
      }
    });
    return Object.keys(ended);
  }

  function settle(ids) {
    save(REPORTED_KEY, list(REPORTED_KEY).concat(ids.map(function (id) {
      return id + " " + ended[id].finished_at;
    })).slice(-MAX_REPORTED));
    remove(ids);
  }

  // Tabs in the background wake at the same moment: the lock goes to one of them, and it keeps the lock until the
  // others see the new list.
  function reportByBrowser() {
    navigator.locks.request("atelier.jobs", { ifAvailable: true }, function (lock) {
      if (!lock) {
        return null;
      }
      settle(waiting().filter(function (id) {
        return show(ended[id].title, ended[id].text, id, ended[id].url);
      }));
      mark(waiting().length > 0);
      return new Promise(function (resolve) {
        setTimeout(resolve, LOCK_MS);
      });
    });
  }

  function report() {
    var ids = waiting();
    if (!ids.length) {
      mark(false);
    } else if (inFront()) {
      mark(false);
      if (mustWait()) {
        return;
      }
      var room = MAX_TOASTS - document.querySelectorAll("#toasts .toast").length;
      settle(ids.filter(function (id) {
        var shown = isShownHere(id);
        if (!shown && room > 0) {
          room -= 1;
          toast(ended[id]);
          shown = true;
        }
        return shown;
      }));
    } else if (!anotherTabInFront()) {
      if (load(ON_KEY) && state() === "on") {
        reportByBrowser();
      } else {
        mark(true);
      }
    }
  }

  /* ---- Asking ---- */

  // The number at the Inbox, in the top bar, in the tab bar and with the folders of the gallery.
  function showInbox(count) {
    Array.prototype.forEach.call(document.querySelectorAll(".inbox-count"), function (badge) {
      badge.textContent = String(count);
      badge.hidden = !count && badge.classList.contains("badge");
    });
  }

  // For generate.js and inbox.js; also when another tab has shown the message.
  function announce(id, job) {
    if (announced[id] !== job.finished_at) { // a job that is checked again ends a second time
      announced[id] = job.finished_at;
      document.dispatchEvent(new CustomEvent("job-ended", { detail: Object.assign({ id: id }, job) }));
    }
  }

  function take(answer) {
    var reported = list(REPORTED_KEY);
    var done = [];
    showInbox(answer.inbox);
    Object.keys(answer.jobs).forEach(function (id) {
      var job = answer.jobs[id];
      if (job && job.running) {
        delete announced[id];
      } else if (job) {
        announce(id, job);
      }
      if (!job || reported.indexOf(id + " " + job.finished_at) >= 0) {
        done.push(id);
      } else if (!job.running) {
        ended[id] = job;
      }
    });
    if (done.length) {
      remove(done);
    }
  }

  function ask(ids) {
    var query = ids.map(function (id) {
      return "id=" + encodeURIComponent(id);
    }).concat("project=" + encodeURIComponent(document.body.getAttribute("data-project"))).join("&");
    asking = true;
    fetch("/jobs/state?" + query, {
      headers: { Accept: "application/json" }, credentials: "same-origin", cache: "no-store", redirect: "manual",
    }).then(function (response) {
      if (response.status >= 500) {
        return; // the app restarts
      }
      // A redirect or a page is the way to a sign-in.
      return (response.ok ? response.json() : Promise.reject()).then(take, function () {
        stopped = true;
      });
    }).catch(function () {
      // no connection: the next round asks again
    }).then(function () {
      asking = false;
      report();
    });
  }

  function round() {
    if (inFront()) {
      ownStamp = Date.now();
      save(FRONT_KEY, ownStamp);
    }
    report();
    var open = list(OPEN_KEY);
    if (!open.length || stopped) {
      clearInterval(timer);
      timer = null;
      return;
    }
    timer = timer || setInterval(round, ASK_MS);
    var ids = open.filter(function (id) {
      return !ended[id];
    }).slice(0, MAX_IDS);
    if (ids.length && !asking) {
      ask(ids);
    }
  }

  function look() {
    if (inFront()) {
      round();
    }
  }

  window.addEventListener("focus", look);
  document.addEventListener("visibilitychange", look);

  document.addEventListener("job-started", function (event) {
    add([event.detail.id]);
    round();
  });

  // The line Last job is asked for more often than ASK_MS, so its end counts at once.
  document.addEventListener("htmx:afterSwap", function () {
    var line = document.getElementById("last-job-line");
    var id = line ? line.getAttribute("data-job") : null;
    if (id && line.hasAttribute("hx-get")) {
      lineJob = id;
    } else if (id && id === lineJob) {
      lineJob = null;
      if (!stopped) {
        ask([id]);
      }
    }
  });

  window.addEventListener("storage", function (event) {
    if (event.key !== OPEN_KEY) {
      return;
    }
    if (timer) {
      report();
    } else {
      round();
    }
    var now = idsIn(event.newValue);
    var gone = idsIn(event.oldValue).filter(function (id) { // another tab has taken their answer
      return now.indexOf(id) < 0 && !(id in announced);
    }).slice(0, MAX_IDS);
    if (gone.length && !stopped) {
      ask(gone);
    }
  });

  add(document.body.getAttribute("data-running-jobs").split(" "));
  document.addEventListener("DOMContentLoaded", round); // after htmx, which then loads the line Last job
})();
