// The text sent to a model, for counter and preview; the same rules as prompt_text.py.
(function () {
  "use strict";

  function strip(text) {
    return text.replace(/^[ \t\r\n]+|[ \t\r\n]+$/g, ""); // trim() also removes other white space
  }

  function cleanRole(text) {
    return strip(text.replace(/[ \t\r\n]+/g, " "));
  }

  function cleanText(text) {
    return strip(text.replace(/\r\n?/g, "\n"));
  }

  function mentionName(mention, number) {
    return mention.replace("{n}", number);
  }

  // data: {prompt, roles, before, after, mention, separator, lead}; roles has one text per reference, also empty ones.
  // The answer holds [name, text] of each part that is not empty, in the order they are sent.
  function parts(data) {
    var lines = data.roles.map(function (role, index) {
      var text = cleanRole(role);
      return text && mentionName(data.mention, index + 1) + data.separator + text;
    });
    return [
      ["lead", data.lead],
      ["roles", lines.filter(Boolean).join("\n")],
      ["before", cleanText(data.before)],
      ["prompt", data.prompt],
      ["after", cleanText(data.after)],
    ].filter(function (part) {
      return part[1];
    });
  }

  function compose(data) {
    return parts(data).map(function (part) {
      return part[1];
    }).join("\n\n");
  }

  // Characters as the server counts them; an emoji has a length of 2 or more in JavaScript.
  function length(text) {
    return Array.from(text).length;
  }

  window.promptText = {
    cleanRole: cleanRole,
    cleanText: cleanText,
    mentionName: mentionName,
    parts: parts,
    compose: compose,
    length: length,
  };
})();
