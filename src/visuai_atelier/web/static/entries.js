// Presets and snippets of the Generate page: their tags and lists (tag_rows.js), the dialogs (_entry_dialogs.html) and
// the requests to web/presets.py. The card itself is window.atelierCard (generate.js).
(function () {
  "use strict";

  var ACTION_MS = 10000; // a message with a button stays this long
  var MAX_TEXT = 4000; // as in presets.py
  var TEXT_GROWS_TO = 220; // pixels, the text fields of the dialogs
  var OUTPUT = ["aspect", "tier", "inputs", "duration"]; // these say what they are without their name

  var card = window.atelierCard;
  var texts = JSON.parse(document.getElementById("entry-texts").textContent);
  var source = JSON.parse(document.getElementById("entry-data").textContent);
  var lists = { presets: source.presets, snippets: source.snippets };
  var region = document.getElementById("toasts");
  var wide = window.matchMedia("(min-width: 1100px)"); // the two columns of .generate-grid
  var changes = { presets: 0, snippets: 0 }; // requests sent that change the list
  var queue = Promise.resolve(); // changes run one after another
  var applying = 0; // number of the last preset clicked; an answer for an earlier one is void
  var messages = {}; // by kind, messages that go with the next change: { remove, by: values of card:changed }
  var visited = null; // the prompt field that has had the focus, so that its caret means something

  // One pass, so that a placeholder inside a name stays text.
  function fill(text, values) {
    return text.replace(/\{(\w+)\}/g, function (all, key) {
      return key in values ? String(values[key]) : all;
    });
  }

  function find(list, id) {
    return lists[list].filter(function (entry) {
      return entry.id === id;
    })[0] || null;
  }

  /* ---- Messages ---- */

  function say(text, label, action) {
    return window.atelierToast(text, label ? { ms: ACTION_MS, action: { label: label, onClick: action } } : {});
  }

  // A message whose button puts back what the next change would make worthless.
  function sayUntil(kind, by, text, label, action) {
    dropMessage(kind);
    messages[kind] = { by: by, remove: say(text, label, action) };
  }

  function dropMessage(kind) {
    if (messages[kind]) {
      messages[kind].remove();
      delete messages[kind];
    }
  }

  // The card is a draft, so the way over the sign-in page loses nothing but the text of an open dialog.
  function fail(error) {
    if (error.signedOut && !document.querySelector("dialog[open]")) {
      window.atelierSignIn();
    } else {
      window.atelierToast(error.text, { error: true });
    }
  }

  /* ---- Requests ---- */

  // Rejects with { text, signedOut, reason, entries }.
  function request(path, body) {
    var options = { credentials: "same-origin", headers: { Accept: "application/json" } };
    if (body) {
      options.method = "POST";
      options.headers["Content-Type"] = "application/json";
      options.body = JSON.stringify(body);
    }
    return fetch("/projects/" + encodeURIComponent(card.project) + "/" + path, options).then(function (response) {
      return response.json().catch(function () {
        return {};
      }).then(function (answer) {
        if (response.ok) {
          return answer;
        }
        throw {
          text: answer.error || fill(region.getAttribute("data-request-failed"), { status: response.status }),
          signedOut: response.status === 401,
          reason: answer.reason,
          entries: answer.entries,
        };
      });
    }, function () {
      return window.atelierNoAnswer().then(function (text) {
        throw { text: text };
      });
    });
  }

  function take(list, entries) {
    if (!entries) {
      return;
    }
    lists[list] = entries;
    dropMissing();
    refresh();
  }

  // Resolves to the changed entry. Every answer brings the whole list; only the one to the last change counts. After
  // "changed" the tags stay as they are until the user asks for the new ones.
  function change(list, path, body) {
    changes[list] += 1;
    var number = changes[list];
    dropMessage(list + path.split("/").slice(0, 2).join("/")); // its "Undo" names the version before this change
    var send = function () {
      return request(list + path, Object.assign({ kind: card.kind }, body));
    };
    queue = queue.then(send, send);
    return queue.then(function (answer) {
      if (number === changes[list]) {
        take(list, answer.entries);
      }
      return answer.entry;
    }, function (error) {
      if (error.reason !== "changed") {
        take(list, error.entries);
      }
      throw error;
    });
  }

  /* ---- The chosen preset ---- */

  function isChosen(entry) {
    return !!card.chosen && card.chosen.id === entry.id;
  }

  function current() {
    var preset = card.chosen ? find("presets", card.chosen.id) : null;
    return preset && !preset.gone ? preset : null;
  }

  function dropMissing() {
    if (card.chosen && !current()) {
      card.keepService();
      card.choose(null);
    }
  }

  function changedKeys(preset) {
    return window.presetValues.differences(preset, card.form()).map(function (change) {
      return change.key;
    });
  }

  // The form shows the same service as before. One that the preset does not fix counts as chosen by hand.
  function holdService(service) {
    card.keepService();
    if (service) {
      var fields = document.querySelector("form.job-card").elements;
      var group = card.form().group;
      var other = card.fields().service !== service;
      fields.fixed_service.value = group + ":" + service;
      fields.service_for.value = other ? group : "";
      fields.service_from.value = other ? "hand" : "";
      card.save();
    }
  }

  /* ---- Values as the card shows them ---- */

  function chip(key) {
    return document.querySelector('#model-row [data-chip="' + key + '"], #output-row [data-chip="' + key + '"]');
  }

  function shown(key) {
    var value = card.fields()[key];
    if (key === "duration") {
      return value + " " + document.body.getAttribute("data-seconds");
    }
    if (key === "inputs") {
      return texts.inputs[value]; // a model with one kind of input has no chip for it
    }
    if (chip(key)) {
      return chip(key).querySelector(".chip-value").textContent.trim();
    }
    // a model that no active service offers has no chip for the service
    var field = document.querySelector('#model-row input[type="hidden"][name="' + key + '"][data-label]');
    return field ? field.getAttribute("data-label") : value;
  }

  function nameOf(key, preset) {
    if (key === "before" || key === "after") {
      return texts.preset[key];
    }
    return preset && preset.labels[key] ? preset.labels[key][0]
      : chip(key).querySelector(".chip-label, .visually-hidden").textContent.replace(":", "").trim();
  }

  // The values of the form in the shape of entry.labels.
  function shownLabels() {
    var form = card.form();
    var labels = { model: ["", shown("model")] };
    OUTPUT.concat("count", Object.keys(form.defaults)).forEach(function (key) {
      if (key in form.fields && form.hidden.indexOf(key) < 0) {
        labels[key] = [chip(key) ? nameOf(key) : "", shown(key)];
      }
    });
    return labels;
  }

  // `channel`: "" for the first one, which every service has.
  function facts(labels, channel) {
    var out = channel ? [labels.model[1], channel] : [labels.model[1]];
    OUTPUT.forEach(function (key) {
      if (labels[key]) {
        out.push(labels[key][1]);
      }
    });
    if (labels.count && labels.count[1] !== "1") {
      out.push(labels.count[1] + " " + labels.count[0]);
    }
    Object.keys(labels).forEach(function (key) {
      if (OUTPUT.concat("model", "channel", "service", "count").indexOf(key) < 0) {
        out.push(labels[key].join(" "));
      }
    });
    return out.join(" · ");
  }

  // [name, " from → to"] per difference; texts are too long to be shown.
  function described(preset, found) {
    return found.map(function (change) {
      var name = nameOf(change.key, preset);
      if (change.key === "before" || change.key === "after") {
        return [name, ""];
      }
      var from = preset.labels[change.key] ? preset.labels[change.key][1] : change.from;
      return [name, " " + from + " → " + shown(change.key)];
    });
  }

  function changedText(preset, found) {
    return fill(texts.preset.changed, { changes: described(preset, found).map(function (part) {
      return part.join("");
    }).join(", ") });
  }

  /* ---- Marks at the card ---- */

  // The button of the model chip has a title of its own, which comes back.
  function setTitle(element, text) {
    if (!element.hasAttribute("data-title")) {
      element.setAttribute("data-title", element.title);
    }
    element.title = text || element.getAttribute("data-title");
  }

  function markCard(preset, found) {
    var byChip = {};
    found.forEach(function (change) {
      var label = preset.labels[change.key];
      byChip[change.key === "channel" ? "model" : change.key] =
        fill(texts.preset.inPreset, { value: label ? label[1] : change.from });
    });
    var mark = function (element, key) {
      element.classList.toggle("is-off-preset", key in byChip);
    };
    var chips = document.querySelectorAll("#model-row [data-chip], #output-row [data-chip]");
    Array.prototype.forEach.call(chips, function (box) {
      mark(box, box.getAttribute("data-chip"));
      setTitle(box.querySelector(".chip-button"), byChip[box.getAttribute("data-chip")]);
    });
    var length = document.getElementById("duration");
    if (length) {
      mark(length, "duration");
      setTitle(length, byChip.duration);
    }
    mark(document.getElementById("around-before"), "before");
    mark(document.getElementById("around-after"), "after");
  }

  /* ---- Tags ---- */

  function markOf(entry) {
    return entry.orphan ? texts.noProject : entry.project ? texts.onlyProject : "";
  }

  // Entries whose project is gone stand at the end of the list and are no tags.
  function sortedOut(entries) {
    return entries.filter(function (entry) {
      return !entry.listOnly;
    }).concat(entries.filter(function (entry) {
      return entry.listOnly;
    }));
  }

  function drawPresets() {
    var chosen = current();
    var found = chosen && !card.loading ? window.presetValues.differences(chosen, card.form()) : [];
    markCard(chosen, found);
    presetRow.draw(sortedOut(lists.presets.map(function (preset) {
      var on = preset === chosen;
      var changed = on && found.length > 0;
      return {
        id: preset.id, name: preset.name, small: preset.gone || preset.summary, mark: markOf(preset),
        title: preset.gone || (changed ? changedText(preset, found) : preset.summary),
        state: changed ? texts.preset.changedState : "",
        on: on, keep: on, off: !!preset.gone, menu: on || !!preset.gone, listOnly: preset.orphan,
      };
    })));
  }

  function drawSnippets() {
    var text = prompt().value;
    snippetRow.draw(sortedOut(lists.snippets.map(function (snippet) {
      var on = placeOf(text, snippet) >= 0;
      var beside = on ? "" : besidePrompt(snippet);
      return {
        id: snippet.id, name: snippet.name, small: snippet.text, mark: markOf(snippet),
        title: (beside ? fill(texts.snippet[beside], { name: snippet.name }) + "\n" : "") + snippet.text,
        on: on, sent: !!beside, listOnly: snippet.orphan,
      };
    })));
  }

  // Above the library, else in the page head and under the prompt; a refusal by the server brings a new card.
  function place() {
    [[presetRow, "preset-place", "head-tags"], [snippetRow, "snippet-place", "snippet-slot"]].forEach(function (item) {
      var home = document.getElementById(item[wide.matches ? 1 : 2]);
      if (item[0].element.parentNode !== home) {
        window.tagRows.closePanel();
        home.append(item[0].element);
      }
    });
    document.getElementById("shelf").hidden = !wide.matches;
  }

  function refresh() {
    place();
    drawPresets();
    drawSnippets();
  }

  function sort(list, ids) {
    var old = lists[list];
    var known = ids.filter(function (id) { return find(list, id); }); // one may be gone since the drag began
    var sorted = known.slice();
    lists[list] = old.map(function (entry) {
      return known.indexOf(entry.id) < 0 ? entry : find(list, sorted.shift());
    });
    refresh();
    change(list, "/order", { ids: known }).catch(function (error) {
      if (!error.entries) {
        take(list, old);
      }
      fail(error);
    });
  }

  /* ---- Applying a preset ---- */

  // What a preset sets, as it is sent.
  function state() {
    var now = card.texts();
    var values = Object.assign({}, card.fields(), {
      before: now.omitBefore ? "" : now.before,
      after: now.omitAfter ? "" : now.after,
    });
    ["service_for", "service_from", "fixed_service"].concat(card.kept()).forEach(function (key) {
      delete values[key];
    });
    return values;
  }

  // Whether the new values replace some that do not come from the preset chosen before.
  function isLoss(old, now, found) {
    var changed = Object.keys(old).filter(function (key) {
      return old[key] !== now[key];
    });
    return found ? changed.some(function (key) { return found.indexOf(key) >= 0; }) : changed.length > 0;
  }

  // Only the page knows the number of references and the times in the texts, which both decide the length.
  function replacedLength(preset) {
    var form = card.form();
    var wanted = preset.values.duration;
    return wanted && form.lengthFromText === null && form.fields.duration !== wanted
      ? [{ label: preset.labels.duration[0], wanted: preset.labels.duration[1], set: shown("duration") }] : [];
  }

  function serviceText(before, replaced) {
    if (replaced) {
      return [fill(texts.preset.serviceReplaced, replaced)];
    }
    var now = shown("service");
    return before === now ? [] : [fill(texts.preset.serviceMoved, { from: before, to: now })];
  }

  function show(answer, words) {
    var preset = answer.entry;
    var chosen = current();
    var found = chosen ? changedKeys(chosen) : null;
    var old = card.snapshot();
    var before = state();
    var service = shown("service");
    card.setTexts({ before: preset.before, after: preset.after, omitBefore: false, omitAfter: false });
    card.lengthByHand(false); // after the texts, whose times go before the length of the preset
    card.choose(preset);
    card.swap(answer.rows);
    lists.presets = lists.presets.map(function (entry) {
      return entry.id === preset.id ? preset : entry;
    });
    card.lock(false);
    card.save();
    refresh();
    var details = serviceText(service, answer.service).concat(
      answer.replaced.concat(replacedLength(preset)).map(function (value) {
        return fill(texts.preset.valueReplaced, value);
      }));
    if (details.length || isLoss(before, state(), found)) {
      sayUntil("preset", ["values", "texts"], [fill(words, { name: preset.name })].concat(details).join(" "), texts.undo,
        function again() {
          card.restore(old).then(function (done) {
            if (!done) {
              sayUntil("preset", ["values", "texts"], fill(words, { name: preset.name }), texts.undo, again);
            }
          });
        });
    }
  }

  // Values, texts and tag change together when the answer is there; until then the card is locked.
  function apply(id, words) {
    applying += 1;
    var number = applying;
    dropMessage("preset");
    card.settled().then(function () { // "Undo" brings the values of the draft back
      if (number === applying) {
        load(id, number, words);
      }
    });
  }

  function load(id, number, words) {
    var fields = card.fields();
    card.abort();
    card.lock(true);
    request("presets/" + id + "/fields?" + new URLSearchParams({
      kind: card.kind, images: card.references(), service: fields.service, service_for: fields.service_for,
      service_from: fields.service_from, inputs: card.holdsClip() ? "extend" : "",
    })).then(function (answer) {
      if (number === applying) {
        show(answer, words || texts.preset.chosen);
      }
    }, function (error) {
      if (number === applying) {
        card.lock(false);
        take("presets", error.entries);
        fail(error);
      }
    });
  }

  function pickPreset(id) {
    var preset = find("presets", id);
    if (preset.gone || preset.orphan) {
      openPreset(preset);
    } else {
      apply(id);
    }
  }

  /* ---- Menu of the chosen preset ---- */

  function presetMenu(id) {
    var preset = find("presets", id);
    var edit = { label: texts.edit, action: function () { openPreset(preset); } };
    if (preset.gone) {
      return { note: [preset.gone], changed: true, items: [edit, { label: texts.delete, action: function () {
        remove("presets", preset);
      } }] };
    }
    var form = card.form();
    var found = window.presetValues.differences(preset, form);
    if (!found.length) {
      var follows = form.lengthFromText === null ? [] :
        [document.createElement("br"), fill(texts.preset.lengthFromText, { length: form.lengthFromText })];
      return { note: [preset.summary].concat(follows), changed: false, items: [edit] };
    }
    return { note: changedNote(preset, found), changed: true, items: [
      { label: texts.preset.update, action: function () { updatePreset(preset); } },
      { label: texts.preset.saveAs, action: function () { openPreset(null); } },
      { label: texts.preset.reset, action: function () { apply(id, texts.preset.wasReset); } },
      null,
      edit,
    ] };
  }

  function changedNote(preset, found) {
    var around = texts.preset.changed.split("{changes}");
    var nodes = [around[0]];
    described(preset, found).forEach(function (part, index) {
      var name = document.createElement("b");
      name.textContent = part[0];
      nodes.push(index ? ", " : "", name, part[1]);
    });
    return nodes.concat(around[1]);
  }

  /* ---- Changing entries ---- */

  // The fields that the server stores.
  function stored(preset) {
    return { name: preset.name, project: preset.project, service: preset.service, before: preset.before,
      after: preset.after, values: preset.values };
  }

  // After a change of the chosen preset that leaves the form alone.
  function keepChosen(old, preset) {
    if (isChosen(preset)) {
      card.choose(preset);
      if (preset.service !== old.service) {
        holdService(preset.service);
      }
      refresh();
    }
  }

  function updatePreset(preset) {
    card.settled().then(function () {
      var next = Object.assign({ version: preset.version }, window.presetValues.merged(preset, card.form()));
      return change("presets", "/" + preset.id, next);
    }).then(function (entry) {
      keepChosen(preset, entry);
      sayUntil("presets/" + entry.id, [], fill(texts.preset.updated, { name: entry.name }), texts.undo, function () {
        change("presets", "/" + entry.id, Object.assign({ version: entry.version }, stored(preset)))
          .then(function (back) {
            keepChosen(entry, back);
          }, refused);
      });
    }, refused);
  }

  function refused(error) {
    if (error.reason !== "changed") {
      fail(error);
      return;
    }
    window.atelierToast(error.text, { error: true, ms: ACTION_MS, action: { label: texts.reload, onClick: function () {
      take("presets", error.entries);
      if (current()) {
        card.choose(current());
      }
    } } });
  }

  function remove(list, entry) {
    var words = texts[list === "presets" ? "preset" : "snippet"];
    var wasChosen = list === "presets" && isChosen(entry);
    return change(list, "/" + entry.id + "/delete", {}).then(function () {
      say(fill(words.deleted, { name: entry.name }), texts.undo, function () {
        change(list, "/" + entry.id + "/restore", {}).then(function (back) {
          if (wasChosen && !card.chosen) {
            card.choose(back);
            holdService(back.service);
            refresh();
          }
        }, fail);
      });
    });
  }

  /* ---- Dialogs ---- */

  // The dialog of one list; `own` sets and reads the fields that only this kind of entry has.
  function entryDialog(list, own) {
    var kind = list === "presets" ? "preset" : "snippet";
    var row = list === "presets" ? presetRow : snippetRow;
    var dialog = document.getElementById(kind + "-dialog");
    var name = document.getElementById(kind + "-name");
    var error = dialog.querySelector(".error");
    var submit = dialog.querySelector('[type="submit"]');
    var areas = Array.prototype.slice.call(dialog.querySelectorAll("textarea"));
    var entry = null; // the entry that is edited; null for a new one
    var shows = 0; // counts what the dialog shows, so that an answer does not close it for another entry

    function button(action) {
      return dialog.querySelector("[data-" + action + "]");
    }

    function grow(area) {
      area.style.height = "auto";
      area.style.height = Math.min(area.scrollHeight + 2, TEXT_GROWS_TO) + "px"; // 2: the border
    }

    function clearError() {
      error.hidden = true;
      Array.prototype.forEach.call(dialog.querySelectorAll("[aria-invalid]"), function (field) {
        field.removeAttribute("aria-invalid");
      });
    }

    function showError(refusal) {
      error.querySelector("span").textContent = refusal.text;
      button("overwrite").hidden = button("reload").hidden = refusal.reason !== "changed";
      error.hidden = false;
      var invalid = refusal.reason === "name" || refusal.reason === "name_taken" ? [name]
        : refusal.reason === "text" ? areas.filter(function (area) {
          var length = Array.from(area.value).length;
          return length > MAX_TEXT || (kind === "snippet" && !area.value.trim());
        }) : [];
      invalid.forEach(function (field) {
        field.setAttribute("aria-invalid", "true");
      });
      if (invalid.length) {
        invalid[0].focus();
      }
    }

    // `edited`: the entry to change, null for a new one with the values of `values`.
    function show(edited, values) {
      entry = edited;
      shows += 1;
      clearError();
      submit.disabled = button("delete").disabled = false;
      dialog.querySelector("h2").textContent = edited ? texts[kind].editTitle : texts[kind].newTitle;
      button("delete").hidden = !edited;
      button("duplicate").hidden = !edited || !!edited.gone; // the server takes no new preset with a model that is gone
      name.value = values.name;
      // An entry with a project is one of this page; after a rename only the entry has the new name.
      check(dialog, kind + "-project", values.orphan || !values.project ? "" : card.project);
      own.write(values, edited);
      if (!dialog.open) {
        dialog.showModal();
      }
      areas.forEach(grow);
    }

    function read() {
      return Object.assign({ name: name.value, project: picked(dialog, kind + "-project") }, own.read());
    }

    function closeAfter(answer) {
      var number = shows;
      answer.then(function () {
        if (number === shows) {
          close();
        }
      }, function (refusal) {
        if (number !== shows) {
          fail(refusal);
          return;
        }
        submit.disabled = button("delete").disabled = false;
        showError(refusal);
      });
    }

    // `version`: null overwrites a change from another tab.
    function save(version) {
      var before = entry;
      var values = held;
      clearError();
      submit.disabled = true;
      closeAfter(change(list, before ? "/" + before.id : "",
        before ? Object.assign({ version: version }, read()) : read()).then(function (saved) {
        own.saved(before, saved, values);
      }));
    }

    // The tag that had the focus may have been drawn anew.
    function close() {
      dialog.close();
      if (document.activeElement === document.body) {
        row.focus(entry ? entry.id : 0);
      }
    }

    dialog.querySelector("form").addEventListener("submit", function (event) {
      event.preventDefault();
      save(entry ? entry.version : null);
    });
    dialog.addEventListener("input", function (event) {
      event.target.removeAttribute("aria-invalid");
      if (event.target.matches("textarea")) {
        grow(event.target);
      }
    });
    button("close").addEventListener("click", function () {
      dialog.close();
    });
    dialog.addEventListener("close", function () {
      shows += 1;
    });
    button("overwrite").addEventListener("click", function () {
      save(null);
    });
    button("reload").addEventListener("click", function () {
      var number = shows;
      request(list + "?kind=" + card.kind).then(function (answer) {
        take(list, answer.entries);
        var fresh = find(list, entry.id);
        if (number !== shows) {
          return;
        }
        if (fresh) {
          show(fresh, fresh);
        } else {
          dialog.close();
        }
      }, showError);
    });
    button("delete").addEventListener("click", function () {
      button("delete").disabled = true;
      closeAfter(remove(list, entry));
    });
    button("duplicate").addEventListener("click", function () {
      var copy = read();
      copy.name = copyName(copy.name, name.maxLength);
      show(null, Object.assign(own.copy(entry), copy));
      name.focus();
    });
    return show;
  }

  function copyName(name, most) {
    var letters = Array.from(name.trim());
    while (fill(texts.copyName, { name: letters.join("") }).length > most) {
      letters.pop();
    }
    return fill(texts.copyName, { name: letters.join("").trim() });
  }

  function check(dialog, name, value) {
    Array.prototype.forEach.call(dialog.querySelectorAll('input[name="' + name + '"]'), function (radio) {
      radio.checked = radio.value === value;
    });
  }

  function picked(dialog, name) {
    return dialog.querySelector('input[name="' + name + '"]:checked').value;
  }

  /* ---- Presets: dialog ---- */

  // What the dialog holds besides its fields: { values, labels, services, gone, copy, offered }.
  var held = null;

  function presetPart() {
    var dialog = document.getElementById("preset-dialog");
    var before = document.getElementById("preset-before");
    var after = document.getElementById("preset-after");
    var line = dialog.querySelector(".entry-values p");
    var takeButton = dialog.querySelector("[data-take]");
    var edited = null;

    function same(values) {
      return Object.keys(Object.assign({}, values, held.values)).every(function (key) {
        return values[key] === held.values[key];
      });
    }

    // Only services that have the model. A channel other than the first exists at the service it was chosen for.
    function offer(service) {
      var offered = held.services.indexOf(service) >= 0 ? service : "";
      Array.prototype.forEach.call(dialog.querySelectorAll('input[name="preset-service"]'), function (radio) {
        radio.parentNode.hidden = radio.value !== "" && held.services.indexOf(radio.value) < 0;
      });
      check(dialog, "preset-service", offered);
    }

    function draw() {
      line.textContent = held.gone || facts(held.labels, held.values.channel);
      line.classList.toggle("is-off", !!held.gone);
      takeButton.hidden = !edited || same(window.presetValues.merged(edited, card.form()).values);
    }

    takeButton.addEventListener("click", function () {
      var service = picked(dialog, "preset-service");
      var next = window.presetValues.merged(edited, card.form());
      held = formValues(next.values);
      Object.keys(held.values).forEach(function (key) { // merged() keeps what the card does not show
        if (held.values[key] === edited.values[key] && edited.labels[key]) {
          held.labels[key] = edited.labels[key];
        }
      });
      offer((held.values.channel !== edited.values.channel && channelService(held.values)) ||
        (service === edited.service ? next.service : service));
      draw();
      dialog.querySelector('[type="submit"]').focus(); // the button has hidden itself
    });

    return {
      write: function (values, entry) {
        edited = entry;
        held = { values: values.values, labels: values.labels, services: values.services, gone: values.gone,
          copy: values.copy, offered: { before: values.before, after: values.after } };
        before.value = values.before;
        after.value = values.after;
        offer(values.service);
        draw();
      },
      read: function () {
        return { before: before.value, after: after.value, service: picked(dialog, "preset-service"),
          values: held.values };
      },
      copy: function () {
        return Object.assign({}, held, { copy: true });
      },
      saved: presetSaved,
    };
  }

  function formValues(values) {
    var labels = shownLabels();
    if (values.inputs) {
      labels.inputs = ["", texts.inputs[values.inputs]]; // also where the shown service has no chip for it
    }
    return { values: values, labels: labels, services: card.form().offered, gone: "", copy: false };
  }

  function channelService(values) {
    return values.channel ? card.fields().service : "";
  }

  function openPreset(preset) {
    if (preset) {
      showPresetDialog(preset, preset);
      return;
    }
    card.settled().then(newPreset);
  }

  function newPreset() {
    var chosen = current();
    var now = state();
    var values = card.form().fields;
    if (values.channel === card.form().firstChannel) {
      values.channel = "";
    }
    showPresetDialog(null, Object.assign(formValues(values), {
      name: "", project: "", before: now.before, after: now.after,
      service: channelService(values) || (chosen ? window.presetValues.merged(chosen, card.form()).service : ""),
    }));
  }

  function presetSaved(old, preset, values) {
    var text = fill(texts.preset.saved, { name: preset.name });
    if (!old) {
      if (!values.copy) {
        card.choose(preset);
        holdService(preset.service);
        takeTyped(preset, values.offered);
        refresh();
      }
      say(text);
    } else if (isChosen(preset)) {
      card.settled().then(function () {
        followEdit(old, preset, text);
      });
    } else {
      say(text);
    }
  }

  // The form takes a text typed for a new preset; one left as offered can be an omitted text of the form.
  function takeTyped(preset, offered) {
    var next = card.texts();
    var typed = [["before", "omitBefore"], ["after", "omitAfter"]].filter(function (names) {
      return preset[names[0]] !== window.promptText.cleanText(offered[names[0]]);
    });
    typed.forEach(function (names) {
      next[names[0]] = preset[names[0]];
      next[names[1]] = false;
    });
    if (typed.length) {
      showTexts(next);
    }
  }

  // A time in the texts can set the length of the clip.
  function showTexts(next) {
    card.setTexts(next);
    if (window.clipLength && window.clipLength.update()) {
      document.getElementById("duration").dispatchEvent(new Event("change", { bubbles: true })); // asks for the price
    }
  }

  // The form takes the new texts and the new service only where it still shows the old ones.
  function followEdit(old, preset, text) {
    var service = shown("service");
    var showsOld = old.service ? changedKeys(old).indexOf("service") < 0 : !card.fields().service_from;
    var now = card.texts();
    var next = Object.assign({}, now, {
      before: now.before === old.before ? preset.before : now.before,
      after: now.after === old.after ? preset.after : now.after,
    });
    card.choose(preset);
    if (next.before !== now.before || next.after !== now.after) {
      showTexts(next);
    }
    if (preset.service === old.service || !showsOld) {
      keepChosen(old, preset);
      say(text);
      return;
    }
    var snapshot = card.snapshot();
    var missing = snapshot.fields.model === preset.values.model ? preset.values : {};
    snapshot.fields = Object.assign({}, missing, snapshot.fields, {
      service_for: "", service_from: "", fixed_service: preset.service ? card.form().group + ":" + preset.service : "",
    });
    card.restore(snapshot).then(function () {
      say([text].concat(serviceText(service, null)).join(" "));
    });
  }

  /* ---- Snippets ---- */

  function prompt() {
    return document.getElementById("prompt");
  }

  // Where `part` stands in `text` with no letter, mark or digit running on at its ends.
  function places(text, part) {
    var found = [];
    var word = /[\p{L}\p{M}\p{N}_]/u;
    var first = word.test(Array.from(part)[0]);
    var last = word.test(Array.from(part).pop());
    for (var at = text.indexOf(part); at >= 0; at = text.indexOf(part, at + 1)) {
      var left = Array.from(text.slice(Math.max(0, at - 2), at)).pop() || "";
      var right = Array.from(text.slice(at + part.length, at + part.length + 2))[0] || "";
      if (!(first && word.test(left)) && !(last && word.test(right))) {
        found.push(at);
      }
    }
    return found;
  }

  // The first place outside of a longer snippet that stands there, else -1.
  function placeOf(text, snippet) {
    var longer = lists.snippets.filter(function (other) {
      return other.text.length > snippet.text.length && other.text.indexOf(snippet.text) >= 0;
    });
    var own = places(text, snippet.text).filter(function (at) {
      return !longer.some(function (other) {
        return places(text, other.text).some(function (from) {
          return from <= at && at + snippet.text.length <= from + other.text.length;
        });
      });
    });
    return own.length ? own[0] : -1;
  }

  // The key of the text that names the place, if a text around the prompt has the snippet.
  function besidePrompt(snippet) {
    var now = card.texts();
    return !now.omitBefore && placeOf(now.before, snippet) >= 0 ? "inBefore"
      : !now.omitAfter && placeOf(now.after, snippet) >= 0 ? "inAfter" : "";
  }

  // execCommand keeps Ctrl+Z.
  function write(from, to, text) {
    var field = prompt();
    field.focus({ preventScroll: true });
    field.setSelectionRange(from, to);
    if (!document.execCommand(text ? "insertText" : "delete", false, text)) {
      field.setRangeText(text, from, to, "end");
      field.dispatchEvent(new Event("input", { bubbles: true }));
    }
  }

  // At the caret, behind a word it stands in, else at the end; with the space or line break that is missing.
  function insertSnippet(snippet) {
    var field = prompt();
    var text = field.value;
    var from = field === visited ? field.selectionStart : text.length;
    var to = field === visited ? field.selectionEnd : text.length;
    if (from === to && /\S$/.test(text.slice(0, from))) {
      from = to = from + /^[^\s.,;:!?]*/.exec(text.slice(from))[0].length;
    }
    var left = text.slice(0, from);
    var right = text.slice(to);
    var put = snippet.text;
    if (left && !/\s$/.test(left) && !/^[.,;:!?]/.test(put)) {
      put = (/^(\n|$)/.test(right) ? "\n" : " ") + put;
    }
    if (right && !/^[\s.,;:!?]/.test(right)) {
      put += /\n$/.test(left) ? "\n" : " ";
    }
    write(from, to, put);
    if (!right) {
      field.scrollTop = field.scrollHeight;
    }
  }

  function removeSnippet(snippet, from) {
    var text = prompt().value;
    var to = from + snippet.text.length;
    if (/^\s/.test(text.slice(to))) {
      to += 1;
    } else if (/\s$/.test(text.slice(0, from))) {
      from -= 1;
    }
    var cut = text.slice(from, to);
    write(from, to, "");
    sayUntil("snippet", ["prompt"], fill(texts.snippet.removed, { name: snippet.name }), texts.undo, function () {
      write(from, from, cut);
    });
  }

  function pickSnippet(id) {
    var snippet = find("snippets", id);
    var from = placeOf(prompt().value, snippet);
    var beside = besidePrompt(snippet);
    if (snippet.orphan) {
      showSnippetDialog(snippet, snippet);
    } else if (from >= 0) {
      removeSnippet(snippet, from);
    } else if (beside) {
      sayUntil("snippet", ["prompt", "texts"], fill(texts.snippet[beside], { name: snippet.name }),
        texts.snippet.insertAnyway, function () {
          insertSnippet(snippet);
        });
    } else {
      insertSnippet(snippet);
    }
  }

  function snippetPart() {
    var area = document.getElementById("snippet-text");
    return {
      write: function (values) {
        area.value = values.text;
      },
      read: function () {
        return { text: area.value };
      },
      copy: function () {
        return {};
      },
      saved: snippetSaved,
    };
  }

  function openSnippet() {
    var field = prompt();
    var marked = field === visited ? field.value.slice(field.selectionStart, field.selectionEnd).trim() : "";
    showSnippetDialog(null, { name: "", project: "", text: marked });
  }

  function snippetSaved(old, snippet) {
    var text = fill(texts.snippet.saved, { name: snippet.name });
    if (!old || old.text === snippet.text || !places(prompt().value, old.text).length) {
      say(text);
      return;
    }
    say(text + " " + texts.snippet.oldInPrompt, texts.snippet.replaceInPrompt, function () {
      places(prompt().value, old.text).reverse().forEach(function (from) {
        write(from, from + old.text.length, snippet.text);
      });
    });
  }

  /* ---- Start ---- */

  function rowOptions(list, pick, edit, add) {
    var words = texts[list === "presets" ? "preset" : "snippet"];
    return {
      newLabel: words.new,
      allLabel: function (count) {
        return fill(texts.all, { count: count });
      },
      editLabel: function (name) {
        return fill(texts.editNamed, { name: name });
      },
      pick: pick,
      edit: function (id) {
        edit(find(list, id));
      },
      add: add,
      sort: function (ids) {
        sort(list, ids);
      },
      menu: presetMenu,
    };
  }

  var presetRow = window.tagRows.create(document.getElementById("preset-row"),
    rowOptions("presets", pickPreset, openPreset, function () {
      openPreset(null);
    }));
  var snippetRow = window.tagRows.create(document.getElementById("snippet-row"),
    rowOptions("snippets", pickSnippet, function (snippet) {
      showSnippetDialog(snippet, snippet);
    }, openSnippet));
  var shelf = window.tagRows.shareRow(document.getElementById("shelf"), [presetRow, snippetRow]);
  var showPresetDialog = entryDialog("presets", presetPart());
  var showSnippetDialog = entryDialog("snippets", snippetPart());

  document.addEventListener("focusin", function (event) {
    if (event.target.id === "prompt") {
      visited = event.target;
    }
  });

  document.addEventListener("card:changed", function (event) {
    var detail = event.detail;
    Object.keys(messages).forEach(function (kind) {
      if (messages[kind].by.indexOf(detail.what) >= 0 && (detail.user || detail.what === "prompt")) {
        dropMessage(kind);
      }
    });
    if (detail.what === "draft") {
      checkDraft();
    }
    refresh();
  });

  // The draft of another device can name a preset, or a version of one, that this page does not have yet.
  function checkDraft() {
    var known = card.chosen ? find("presets", card.chosen.id) : null;
    if (!card.chosen || (known && known.version >= card.chosen.version)) {
      followDraft();
      return;
    }
    request("presets?kind=" + card.kind).then(function (answer) {
      take("presets", answer.entries);
      followDraft();
    }, function () {}); // the choice stays as the draft has it
  }

  // The draft names the version of the preset it was written with.
  function followDraft() {
    dropMissing();
    var preset = current();
    if (preset && preset.version !== card.chosen.version) {
      card.choose(preset);
      say(fill(texts.preset.stale, { name: preset.name }), texts.preset.applyAgain, function () {
        apply(preset.id);
      });
    }
  }

  function layout() {
    place();
    shelf.use(wide.matches);
    refresh();
  }

  wide.addEventListener("change", layout);
  document.addEventListener("htmx:afterSettle", place);
  layout();
})();
