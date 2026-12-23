// How the form differs from a preset, and what the preset holds after an update from the form. No access to the page:
// `preset` is an entry of the server, `form` the state of the card.
(function () {
  "use strict";

  var COMMON = ["inputs", "aspect", "tier", "duration", "count"]; // fields of every model of a kind

  function sameModel(preset, form) {
    return preset.values.model === form.fields.model;
  }

  // The first channel is "" in a preset, because its name depends on the service.
  function valueOf(form, key) {
    return key === "channel" && form.fields.channel === form.firstChannel ? "" : form.fields[key];
  }

  function isHidden(form, key) {
    return form.hidden.indexOf(key) >= 0;
  }

  function followsText(form, key) {
    return key === "duration" && form.lengthFromText !== null;
  }

  // "" (as in Settings) stays, and so does a fixed service that has the model and takes no jobs at the moment.
  function serviceOf(preset, form) {
    var away = form.offered.indexOf(preset.service) >= 0 && form.usable.indexOf(preset.service) < 0;
    return !preset.service || away ? preset.service : form.fields.service;
  }

  // The same blanks as strip() in prompt_text.js; trim() also removes other white space.
  function sentText(text, omitted) {
    return omitted ? "" : text.replace(/^[ \t\r\n]+|[ \t\r\n]+$/g, "");
  }

  function differences(preset, form) {
    var found = [];

    function compare(key, from, to) {
      if (from !== to) {
        found.push({ key: key, from: from, to: to });
      }
    }

    function compareValue(key, fallback) {
      if (!isHidden(form, key) && !followsText(form, key)) {
        compare(key, key in preset.values ? preset.values[key] : fallback, valueOf(form, key));
      }
    }

    compareValue("model");
    if (sameModel(preset, form)) {
      compareValue("channel", "");
    }
    compare("service", preset.service, serviceOf(preset, form));
    COMMON.forEach(function (key) {
      // A preset saved where the clip has the shape of its image names no ratio.
      var fallback = key === "aspect" && sameModel(preset, form) ? form.ratio : null;
      if ((key in preset.values || fallback) && key in form.fields) {
        compareValue(key, fallback);
      }
    });
    if (sameModel(preset, form)) {
      Object.keys(form.defaults).forEach(function (key) {
        compareValue(key, form.defaults[key]);
      });
    }
    compare("before", preset.before, sentText(form.texts.before, form.texts.omitBefore));
    compare("after", preset.after, sentText(form.texts.after, form.texts.omitAfter));
    return found;
  }

  function merged(preset, form) {
    var same = sameModel(preset, form);
    var service = serviceOf(preset, form);
    var values = same ? Object.assign({}, preset.values) : {};
    ["model", "channel"].concat(COMMON, Object.keys(form.defaults)).forEach(function (key) {
      if (key in preset.values && (followsText(form, key) || (same && isHidden(form, key)))) {
        values[key] = preset.values[key];
      } else if (key in form.fields) {
        values[key] = valueOf(form, key);
      }
    });
    if (service && (form.channels[service] || []).indexOf(values.channel) < 0) {
      values.channel = "";
    }
    return {
      values: values,
      before: sentText(form.texts.before, form.texts.omitBefore) || preset.before,
      after: sentText(form.texts.after, form.texts.omitAfter) || preset.after,
      service: service,
    };
  }

  window.presetValues = { differences: differences, merged: merged };
})();
