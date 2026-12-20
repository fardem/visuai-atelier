// The code field with data-otp becomes one box per digit: a digit moves on, Backspace in an empty box moves back,
// pasting or autofill spreads the digits, and the last digit sends the form. Without JavaScript the field stays.
(function () {
  "use strict";
  var field = document.querySelector("input[data-otp]");
  if (!field || !field.form) {
    return;
  }
  var DIGITS = 6;
  var form = field.form;
  var label = document.querySelector('label[for="' + field.id + '"]');
  var group = document.createElement("div");
  var boxes = [];
  var sent = false;

  group.className = "otp";
  group.setAttribute("role", "group");
  if (label) {
    label.id = field.id + "-label";
    group.setAttribute("aria-labelledby", label.id);
  }
  for (var i = 0; i < DIGITS; i++) {
    var box = document.createElement("input");
    box.type = "text";
    box.className = "otp-digit";
    box.id = field.id + "-" + (i + 1);
    box.inputMode = "numeric";
    box.autocomplete = i === 0 ? "one-time-code" : "off";
    box.spellcheck = false;
    box.setAttribute("aria-label", field.getAttribute("data-otp-digit").replace("{n}", String(i + 1)));
    boxes.push(box);
    group.appendChild(box);
  }
  if (label) {
    label.htmlFor = boxes[0].id;
  }
  field.required = false;  // checked in the submit handler; the browser cannot point at a hidden field
  field.removeAttribute("pattern");
  field.hidden = true;
  field.after(group);

  function code() {
    return boxes.map(function (item) { return item.value; }).join("");
  }

  function send() {
    field.value = code();
    if (field.value.length === DIGITS && !sent) {
      form.requestSubmit();
    }
  }

  // Puts `digits` into the boxes from `start` on and moves to the box after the last one filled.
  function fill(start, digits) {
    for (var k = 0; k < digits.length && start + k < DIGITS; k++) {
      boxes[start + k].value = digits.charAt(k);
    }
    boxes[Math.min(start + digits.length, DIGITS - 1)].focus();
    send();
  }

  function firstEmpty() {
    for (var k = 0; k < DIGITS; k++) {
      if (!boxes[k].value) {
        return k;
      }
    }
    return DIGITS - 1;
  }

  boxes.forEach(function (box, index) {
    box.addEventListener("focus", function () {
      var empty = firstEmpty();
      if (empty < index) {
        boxes[empty].focus();  // the code is typed from the left
        return;
      }
      box.select();
    });

    box.addEventListener("input", function (event) {
      // A typed digit replaces the box; autofill brings all digits at once.
      var typed = event.inputType === "insertText" && event.data ? event.data : box.value;
      var digits = typed.replace(/\D/g, "");
      box.value = "";
      if (digits) {
        fill(index, digits);
      } else {
        send();
      }
    });

    box.addEventListener("paste", function (event) {
      var digits = (event.clipboardData ? event.clipboardData.getData("text") : "").replace(/\D/g, "");
      event.preventDefault();
      if (digits) {
        fill(digits.length >= DIGITS ? 0 : index, digits.slice(0, DIGITS));
      }
    });

    box.addEventListener("keydown", function (event) {
      if (event.key === "Backspace" && !box.value && index > 0) {
        event.preventDefault();
        boxes[index - 1].value = "";
        boxes[index - 1].focus();
        send();
      } else if (event.key === "ArrowLeft" && index > 0) {
        event.preventDefault();
        boxes[index - 1].focus();
      } else if (event.key === "ArrowRight" && index < DIGITS - 1 && box.value) {
        event.preventDefault();
        boxes[index + 1].focus();
      }
    });
  });

  // A short code, or the same code a second time (autofill plus a key press, a double click), would each count
  // as a failed attempt.
  form.addEventListener("submit", function (event) {
    field.value = code();
    if (sent || field.value.length !== DIGITS) {
      event.preventDefault();
      if (!sent) {
        boxes[firstEmpty()].focus();
      }
      return;
    }
    sent = true;
    boxes.forEach(function (item) { item.readOnly = true; });
  });

  function reopen() {
    sent = false;
    boxes.forEach(function (item) { item.readOnly = false; item.value = ""; });
    boxes[0].focus();
  }

  // Back from the next page, or Esc that stopped the sending: the boxes must take input again.
  window.addEventListener("pageshow", function (event) {
    if (event.persisted) {
      reopen();
    }
  });
  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && sent) {
      reopen();
    }
  });

  if (field.hasAttribute("autofocus")) {
    boxes[0].focus();
  }
})();
