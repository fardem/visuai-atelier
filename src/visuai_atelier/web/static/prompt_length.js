// The clip length a prompt names, for generate_video.js. A wrong length costs money: in doubt none is found.
(function () {
  "use strict";

  var UNIT = "(?:s|secs?|seconds?|sek|sekunden?|sn|saniye\\p{L}*)(?!\\p{L})";
  var NUMBER = "\\d{1,3}(?:[.,]\\d{1,3})?";
  var CODE = "\\d{1,2}:[0-5]\\d(?:[.,]\\d{1,3})?(?!\\d|:\\d)"; // minutes:seconds
  var TO = "\\s{0,3}(?:[-–—−~]|to|bis|ile)\\s{0,3}";
  var START = "(?:^|[^\\p{L}\\d.,:]|\\D:)"; // instead of a lookbehind, which Safari only knows since 16.4
  var MARKS = "[\\s\"'*_]{0,4}"; // quotes of JSON, stars of Markdown
  var MAX_GAP = 3; // seconds without a section that still belong to the clip
  var SHORTEST_ASIDE = 3; // seconds; a shorter "…, duration 1 s" is that of a fade or a camera move

  function pattern(source) {
    return new RegExp(source, "giu");
  }

  var RANGES = [
    pattern(START + "(" + NUMBER + ")(?:\\s?" + UNIT + ")?" + TO + "(" + NUMBER + ")\\s?" + UNIT),
    pattern(START + "(" + CODE + ")" + TO + "(" + CODE + ")"),
    pattern(START + "(?:seconds?|sekunden?|saniye)\\s(" + NUMBER + ")" + TO + "(" + NUMBER + ")(?=\\s?(?:[:)\\]]|$))"),
  ];

  var VALUE = MARKS + "(?:[:=]|of|von)?" + MARKS + "(?:about|approx\\.?|ca\\.?|circa|etwa|rund|yaklaşık|[~≈])?\\s?" +
    "(?:(" + CODE + ")|(" + NUMBER + ")\\s?" + UNIT + ")(?!\\s?(?:per|each|pro|je)(?!\\p{L}))";
  var TOTAL = pattern("(?:^|[^\\p{L}])(?:(?:total|overall|toplam)\\s(?:duration|length|runtime|süre)|gesamt-?(?:dauer|länge))" +
    VALUE);
  // Before the name stands punctuation, a new line or a word that speaks of the whole clip: a "transition duration"
  // is not its length.
  var BEFORE = "(?:^|[^\\p{L}\\d\\s]\\s{0,3}|\\n\\s{0,8}|(?:^|\\s)(?:a|the|clip|video|klip)\\s)";
  var NAMED = [
    pattern(BEFORE + "(?:duration|length|runtime|(?:clip|video)?-?(?:dauer|länge)|laufzeit|süre|süresi)" + VALUE),
    pattern("(?:^|[^\\p{L}])(?:clip|video)\\s(?:is|lasts|runs|runs for|ist|dauert)\\s" + VALUE),
    // without a unit only as a line or a JSON value of its own
    pattern(BEFORE + "(?:duration|dauer|süre)(?:[_\\s(]{1,2}(?:s|sec|seconds?|sekunden|saniye)\\)?)?[\"'*]{0,3}\\s?[:=]" +
      MARKS + "(\\d{1,2})(?=[ \"'*]{0,3}(?:[,}\\n]|$))"),
  ];

  var AGE = pattern("(?:(?:in|from|of)\\s(?:her|his|their|my|your|the)|early|mid|late)[\\s-](?:(?:early|mid|late)[\\s-])?" +
    "\\d0s|['’][2-9]0s"); // "in her 30s", "the late 90s", "’20s"
  var SHOT = pattern(START + "(?![4-9]0s)(" + NUMBER + ")[ \u00a0-]?" + // "80s" is the decade
    "(?:s|secs?|seconds?|sek|sekunden|sekündige[rsn]?|sn|saniyelik)[ \u00a0-]" +
    "(?:(?:long|single|continuous|cinematic|seamless|unbroken|uninterrupted|static|tracking|vertical|horizontal|aerial|" +
    "drone|handheld|looping|slow-motion|wide|realistic|photorealistic|animated|4k|hd|" +
    "lange[rsn]?|durchgehende[rsn]?|filmische[rsn]?|bir|tek|kesintisiz|uzun|sinematik)[ \u00a0]){0,4}" +
    "(?:clip|shot|video|take|scene|sequence|aufnahme|einstellung|szene|sequenz|klip|çekim|plan|sahne)(?!\\p{L})");

  function seconds(text) {
    var parts = text.replace(",", ".").split(":").map(Number);
    return parts.length > 1 ? parts[0] * 60 + parts[1] : parts[0];
  }

  // Every match of a pattern, as its filled groups in seconds, with its text and what stands before it.
  function matches(expression, text) {
    return Array.from(text.matchAll(expression), function (match) {
      return { values: match.slice(1).filter(Boolean).map(seconds), text: match[0], before: text.slice(0, match.index) };
    });
  }

  // Several of them describe the parts of a clip, not the clip.
  function only(found) {
    return found.length === 1 ? found[0].values[0] : 0;
  }

  function count(text, sign) {
    return text.split(sign).length - 1;
  }

  // Not the duration of an object inside the JSON, nor a short one in passing.
  function ofTheClip(match) {
    var text = match.before + match.text;
    return count(text, "{") - count(text, "}") < 2 && !(/^[,(]/.test(match.text) && match.values[0] < SHORTEST_ASIDE);
  }

  function all(patterns, text) {
    return [].concat.apply([], patterns.map(function (expression) {
      return matches(expression, text);
    }));
  }

  function timeline(text) {
    var sections = all(RANGES, text).map(function (match) {
      return match.values;
    });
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
  window.promptLength = function (prompt) {
    var text = prompt.replace(/İ/g, "i"); // the i flag does not match it with i
    var named = only(matches(TOTAL, text)) || Math.max(only(all(NAMED, text).filter(ofTheClip)), timeline(text));
    return Math.ceil(named || only(matches(SHOT, text.replace(AGE, " ")))) || null;
  };
})();
