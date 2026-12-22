// The clip length a prompt names, for generate_video.js.
(function () {
  "use strict";

  var UNIT = "(?:s|secs?|seconds?|sek|sekunden?|sn|saniye\\p{L}*)(?!\\p{L})";
  var NUMBER = "\\d{1,3}(?:[.,]\\d{1,3})?";
  var CODE = "\\d{1,2}:[0-5]\\d(?:[.,]\\d{1,3})?"; // minutes:seconds
  var TO = "\\s{0,3}(?:[-–—−~]|to|bis|ile)\\s{0,3}";
  var START = "(?:^|[^\\p{L}\\d.,:])"; // instead of a lookbehind, which Safari only knows since 16.4
  var MARKS = "[\\s\"'*_]{0,4}"; // quotes of JSON, stars of Markdown
  var MAX_GAP = 1; // seconds between two sections: "0–2, 3–5" counts whole seconds

  function pattern(source) {
    return new RegExp(source, "giu");
  }

  var RANGES = [
    pattern(START + "(" + NUMBER + ")(?:\\s?" + UNIT + ")?" + TO + "(" + NUMBER + ")\\s?" + UNIT),
    pattern(START + "(" + CODE + ")" + TO + "(" + CODE + ")(?![\\d:])"),
    pattern(START + "(?:seconds?|sekunden?|saniye)\\s(" + NUMBER + ")" + TO + "(" + NUMBER + ")(?=\\s?(?:[:)\\]]|$))"),
  ];

  // Only words that speak of the whole clip before the name: a "transition duration" is not its length.
  var NAMED = pattern("(?:^|[^\\p{L}\\d\\s]\\s{0,3}|\\n\\s{0,8}|(?:^|\\s)(?:a|the|total|overall|clip|video|toplam)\\s)" +
    "(?:duration|length|(?:gesamt|clip|video)?-?(?:dauer|länge)|süre|süresi)" + MARKS + "(?:[:=]|of|von)?" + MARKS +
    "(?:(" + CODE + ")(?![\\d:])|(" + NUMBER + ")\\s?" + UNIT + ")(?!\\s?(?:per|each|pro|je)(?!\\p{L}))");

  var SHOT = pattern(START + "(" + NUMBER + ")[\\s-]?(?:s|secs?|second|sek|sekunden|saniyelik)[\\s-]" +
    "(?:(?:long|single|continuous|cinematic|seamless|unbroken|uninterrupted|static|tracking|lange[rsn]?|" +
    "durchgehende[rsn]?|tek|kesintisiz|uzun)\\s){0,3}" +
    "(?:clip|shot|video|take|scene|sequence|aufnahme|einstellung|szene|sequenz|klip|çekim|plan|sahne)(?!\\p{L})");

  function seconds(text) {
    var parts = text.replace(",", ".").split(":").map(Number);
    return parts.length > 1 ? parts[0] * 60 + parts[1] : parts[0];
  }

  // Every match of a pattern, as its filled groups in seconds.
  function matches(expression, text) {
    return Array.from(text.matchAll(expression), function (match) {
      return match.slice(1).filter(Boolean).map(seconds);
    });
  }

  // Several of them describe the parts of a clip, not the clip.
  function only(found) {
    return found.length === 1 ? found[0][0] : 0;
  }

  function timeline(text) {
    var sections = [].concat.apply([], RANGES.map(function (range) {
      return matches(range, text);
    }));
    sections.sort(function (a, b) {
      return a[0] - b[0];
    });
    var total = 0;
    if (sections.length && sections[0][0] === 0) {
      sections.forEach(function (section) {
        if (section[0] <= total + MAX_GAP) {
          total = Math.max(total, section[1]);
        }
      });
    }
    return total;
  }

  // Whole seconds, rounded up; null when the prompt names no length.
  window.promptLength = function (text) {
    return Math.ceil(only(matches(NAMED, text)) || timeline(text) || only(matches(SHOT, text))) || null;
  };
})();
