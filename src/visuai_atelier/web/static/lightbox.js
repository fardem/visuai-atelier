// Lightbox of every page, opened by a plain click on data-lightbox (group) with data-src and data-details;
// data-kind (image, video, audio, text) is needed for audio and text, data-text (URL of the text) for text;
// data-delete (POST URL) offers Delete, and an answer with undo (trash ids) offers Undo, posted to data-restore.
// Events: lightbox:next (next image or close), lightbox:deleted (src, path), lightbox:restored (src, path, count),
// lightbox:renamed (old, path, src). window.atelierLightbox: open, post and remove for the files of the gallery.
(function () {
  "use strict";

  var ACTION_MS = 10000; // a message with a button stays this long
  var dialog = document.getElementById("lightbox");
  if (!dialog || typeof dialog.showModal !== "function") {
    return; // the triggers stay links to the image
  }
  var stage = dialog.querySelector(".lightbox-stage");
  var frame = dialog.querySelector(".lightbox-fit");
  var image = dialog.querySelector(".lightbox-image");
  var video = dialog.querySelector(".lightbox-video");
  var audio = dialog.querySelector(".lightbox-audio");
  var textBox = dialog.querySelector(".lightbox-text");
  var note = dialog.querySelector(".lightbox-note");
  var counter = dialog.querySelector(".lightbox-count");
  var download = dialog.querySelector(".lightbox-download");
  var remove = dialog.querySelector(".lightbox-delete");
  var closeButton = dialog.querySelector(".lightbox-close");
  var previous = dialog.querySelector('.lightbox-step[data-step="-1"]');
  var next = dialog.querySelector('.lightbox-step[data-step="1"]');
  var details = document.getElementById("lightbox-details");
  var toasts = document.getElementById("toasts");
  var toastsHome = toasts ? toasts.parentNode : null;
  var toastsPlace = toasts ? toasts.nextSibling : null;

  var group = null;
  var opener = null; // the element clicked to open the lightbox
  var current = null; // the group member shown: the opener, then the member stepped to
  var src = "";
  var kind = ""; // of the file shown
  var index = 0;
  var detailsUrl = "";
  var pressedBackground = false;
  var deleting = {}; // data-src of the files on their way into the trash
  var unplayable = false; // the browser cannot show the clip

  /* ---- Group ---- */

  // Looked up on every step: htmx may have replaced the tiles since the last one. Tiles hidden by a
  // filter (library search, folder) are skipped.
  function members() {
    return Array.prototype.filter.call(document.querySelectorAll("[data-lightbox]"), function (element) {
      return element.getAttribute("data-lightbox") === group && !element.closest("[hidden]");
    });
  }

  // The element of a group for an image; htmx may have replaced the one held before.
  function memberFor(name, source) {
    return Array.prototype.filter.call(document.querySelectorAll("[data-lightbox]"), function (element) {
      return element.getAttribute("data-lightbox") === name && element.getAttribute("data-src") === source;
    })[0] || null;
  }

  function position(list) {
    for (var i = 0; i < list.length; i++) {
      if (list[i].getAttribute("data-src") === src) {
        return i;
      }
    }
    return -1;
  }

  function fileName(url) {
    return decodeURIComponent(url.split("/").pop());
  }

  // A focused control that disappears hands the focus to Close, so the keys reach the lightbox.
  function setHidden(control, hidden) {
    if (hidden && document.activeElement === control) {
      closeButton.focus();
    }
    control.hidden = hidden;
  }

  function showPlace(at, total) {
    counter.textContent = at + 1 + " / " + total;
    setHidden(previous, total < 2);
    setHidden(next, total < 2);
    previous.setAttribute("aria-disabled", String(at <= 0));
    next.setAttribute("aria-disabled", String(at >= total - 1));
  }

  // Requests from #lightbox-details run one after another (htmx queues them); the htmx:beforeSwap
  // handler below drops an answer for an image other than the shown one. Forms in the details swap their own targets.
  function loadDetails(url) {
    detailsUrl = url || "";
    details.textContent = "";
    if (url && window.htmx) {
      // ui.js shows a failed request; the catch keeps the rejected promise out of the console
      return window.htmx.ajax("GET", url, { source: details, target: details, swap: "innerHTML" }).catch(function () {});
    }
    return Promise.resolve();
  }

  function kindOf(member) {
    return member.getAttribute("data-kind") ||
      (/\.(mp4|mov)$/i.test(member.getAttribute("data-src")) ? "video" : "image");
  }

  // Fits the image into the stage, and says whether it is larger in the file than shown.
  function fitImage() {
    frame.classList.remove("is-actual");
    stage.style.minHeight = "";
    image.style.width = "";
    frame.classList.toggle("can-zoom", kind === "image" && actualWidth() > image.offsetWidth);
  }

  // One pixel of the file on one pixel of the screen, in CSS pixels.
  function actualWidth() {
    return image.naturalWidth / window.devicePixelRatio;
  }

  // The clicked place moves to the middle of the frame.
  function showActualSize(event) {
    var box = image.getBoundingClientRect();
    var x = (event.clientX - box.left) / box.width;
    var y = (event.clientY - box.top) / box.height;
    stage.style.minHeight = stage.getBoundingClientRect().height + "px"; // on phones the image gives the stage its height
    image.style.width = actualWidth() + "px";
    frame.classList.add("is-actual");
    frame.scrollLeft = image.offsetLeft + x * image.offsetWidth - frame.clientWidth / 2;
    frame.scrollTop = image.offsetTop + y * image.offsetHeight - frame.clientHeight / 2;
  }

  function showImage(url) {
    frame.hidden = false;
    image.classList.add("is-loading"); // else the old image shows until the new one has loaded
    image.src = url;
    image.alt = fileName(src);
  }

  // The size comes from the ratio: with a poster the element would take the size of the poster.
  function setRatio(ratio) {
    video.style.setProperty("--ratio", String(ratio));
  }

  function drop(player) {
    setHidden(player, true);
    player.pause();
    player.removeAttribute("src");
    player.load(); // ends the download
  }

  function showNote(message) {
    note.textContent = message;
    note.hidden = false;
  }

  // The answer may come after a step to another file.
  function loadText(url) {
    var shown = src;
    fetch(url, { headers: { Accept: "application/json" }, credentials: "same-origin" }).then(function (response) {
      if (!response.ok) {
        throw toasts.getAttribute("data-request-failed").replace("{status}", String(response.status));
      }
      return response.json();
    }, function () {
      return window.atelierNoAnswer().then(function (message) {
        throw message;
      });
    }).then(function (answer) {
      if (src !== shown) {
        return;
      }
      textBox.textContent = answer.text;
      if (answer.shortened) {
        showNote(dialog.getAttribute("data-text-shortened"));
      } else if (!answer.text) {
        setHidden(textBox, true);
        showNote(dialog.getAttribute("data-text-empty"));
      }
    }).catch(function (message) {
      if (src === shown) {
        setHidden(textBox, true);
        showNote(String(message));
      }
    });
  }

  // The tile's thumbnail shows at once; this one replaces it, also where the browser cannot play the clip.
  function loadPoster(thumbUrl) {
    var clip = src;
    var large = new Image();
    large.addEventListener("load", function () {
      if (src !== clip) {
        return;
      }
      if (!video.hidden) {
        video.poster = large.src;
      } else if (unplayable) {
        image.src = large.src;
      }
    });
    large.src = thumbUrl + "?size=large";
  }

  function showMedia(member) {
    kind = kindOf(member);
    stage.setAttribute("data-kind", kind);
    unplayable = false;
    note.hidden = true;
    fitImage();
    if (kind !== "video") {
      drop(video);
    }
    if (kind !== "audio") {
      drop(audio);
    }
    setHidden(textBox, kind !== "text");
    textBox.textContent = "";
    if (kind === "image") {
      showImage(src);
      return;
    }
    frame.hidden = true;
    image.removeAttribute("src");
    if (kind === "video") {
      showClip(member);
    } else if (kind === "audio") {
      audio.hidden = false;
      audio.setAttribute("aria-label", fileName(src));
      audio.src = src;
    } else {
      textBox.setAttribute("aria-label", fileName(src));
      loadText(member.getAttribute("data-text"));
    }
  }

  function showClip(member) {
    var thumb = member.querySelector("img");
    video.hidden = false;
    video.poster = thumb ? thumb.src : "";
    setRatio(thumb && thumb.naturalWidth ? thumb.naturalWidth / thumb.naturalHeight : 16 / 9);
    video.src = src;
    if (thumb) {
      loadPoster(thumb.src);
    }
  }

  // With the focus the browser plays and pauses a clip or sound by the space bar, and scrolls a text by its keys.
  function focusMedia() {
    var media = { video: video, audio: audio, text: textBox }[kind];
    if (media && !media.hidden) {
      media.focus({ preventScroll: true });
    }
  }

  function show(member, at, total) {
    current = member;
    src = member.getAttribute("data-src");
    index = at;
    showMedia(member);
    download.href = src + "?download=1";
    setHidden(remove, !member.hasAttribute("data-delete"));
    showPlace(at, total);
    loadDetails(member.getAttribute("data-details"));
  }

  // An image that left the group (deleted, moved) gives its place to the one after it.
  function step(offset) {
    var list = members();
    var at = position(list);
    var target = at !== -1 ? at + offset : offset > 0 ? index : index - 1;
    if (target < 0 || target >= list.length) {
      return false;
    }
    show(list[target], target, list.length);
    focusMedia();
    return true;
  }

  function open(trigger) {
    opener = trigger;
    group = trigger.getAttribute("data-lightbox");
    var list = members();
    show(trigger, list.indexOf(trigger), list.length);
    if (toasts) {
      dialog.appendChild(toasts); // the top layer covers everything else: messages show and work only in here
    }
    dialog.showModal();
    focusMedia();
  }

  /* ---- Clips: frame steps and saving a frame (.clip-tools in the details) ---- */

  function clipTools() {
    return details.querySelector(".clip-tools");
  }

  function secondsText(value) {
    var text = value.toFixed(2);
    return document.documentElement.lang === "en" ? text : text.replace(".", ",");
  }

  function showTime() {
    var place = details.querySelector(".clip-time");
    if (place) {
      place.textContent = unplayable ? "" : secondsText(video.currentTime) + " s";
    }
  }

  // Without the codec some browsers report an error, others play only the sound.
  function markUnplayable() {
    if (video.hidden || !video.hasAttribute("src")) {
      return;
    }
    var poster = video.poster;
    unplayable = true;
    drop(video);
    if (poster) {
      showImage(poster);
    }
    showClipState();
  }

  function showClipState() {
    var tools = clipTools();
    if (!tools) {
      return;
    }
    tools.querySelector(".clip-unplayable").hidden = !unplayable;
    Array.prototype.forEach.call(tools.querySelectorAll('[data-frame-step], [data-frame-save="current"]'), function (button) {
      button.disabled = unplayable;
    });
    showTime();
  }

  // To the middle of a frame: at its first moment rounding may still show the one before.
  function stepFrame(offset) {
    var tools = clipTools();
    var fps = tools ? parseFloat(tools.getAttribute("data-fps")) : 0;
    if (!fps || unplayable || !video.duration) {
      return;
    }
    video.pause();
    var last = Math.max(Math.round(video.duration * fps) - 1, 0);
    var frame = Math.min(Math.max(Math.floor(video.currentTime * fps + 0.01) + offset, 0), last);
    video.currentTime = (frame + 0.5) / fps;
  }

  function askFrame(which) {
    var ask = details.querySelector(".frame-dialog");
    var text = ask.querySelector(".frame-which");
    video.pause();
    ask.setAttribute("data-seconds", which === "last" ? "" : String(video.currentTime));
    text.textContent = which === "last" ? text.getAttribute("data-last")
      : text.getAttribute("data-current").replace("{time}", secondsText(video.currentTime));
    ask.querySelector(".error").hidden = true;
    ask.showModal();
  }

  function saveFrame(button) {
    var ask = button.closest("dialog");
    var tools = clipTools();
    var use = button.getAttribute("data-frame-use");
    var buttons = ask.querySelectorAll("[data-frame-use]");
    var lock = function (locked) {
      Array.prototype.forEach.call(buttons, function (item) {
        item.disabled = locked;
      });
    };
    var body = new FormData();
    body.append("path", tools.getAttribute("data-path"));
    body.append("seconds", ask.getAttribute("data-seconds"));
    body.append("use", use);
    lock(true);
    post(tools.getAttribute("data-frames"), body, dialog.getAttribute("data-frame-failed")).then(function (answer) {
      if (answer.error) {
        lock(false);
        ask.querySelector(".error").textContent = answer.error;
        ask.querySelector(".error").hidden = false;
      } else if (use === "start") {
        window.location.assign(tools.getAttribute("data-generate") + encodeURIComponent(answer.path));
      } else {
        lock(false);
        ask.close();
        toast(button.getAttribute("data-saved").replace("{path}", function () {
          return answer.path;
        }));
      }
    });
  }

  video.addEventListener("error", markUnplayable);
  video.addEventListener("loadedmetadata", function () {
    if (video.videoWidth) {
      setRatio(video.videoWidth / video.videoHeight);
    } else {
      markUnplayable();
    }
  });
  audio.addEventListener("error", function () {
    if (!audio.hidden && audio.hasAttribute("src")) {
      drop(audio);
      showNote(dialog.getAttribute("data-audio-unplayable"));
    }
  });
  video.addEventListener("timeupdate", showTime);
  video.addEventListener("seeked", showTime);

  details.addEventListener("click", function (event) {
    var button = event.target.closest("button");
    if (!button) {
      return;
    }
    if (button.hasAttribute("data-frame-step")) {
      stepFrame(Number(button.getAttribute("data-frame-step")));
    } else if (button.hasAttribute("data-frame-save")) {
      askFrame(button.getAttribute("data-frame-save"));
    } else if (button.hasAttribute("data-frame-use")) {
      saveFrame(button);
    } else if (button.hasAttribute("data-frame-cancel")) {
      button.closest("dialog").close();
    }
  });

  details.addEventListener("htmx:afterSettle", showClipState);

  /* ---- Delete and undo ---- */

  // The text of a data attribute with a name; as a string "$&" in the name would stand for the match.
  function named(attribute, name) {
    return dialog.getAttribute(attribute).replace("{name}", function () {
      return name;
    });
  }

  function toast(text, error, action) {
    if (window.atelierToast) {
      window.atelierToast(text, { error: !!error, action: action, ms: action ? ACTION_MS : 0 });
    }
  }

  // The JSON answer of a POST, {} for 204; a refusal, a failed request and an answer that is no JSON or
  // comes after a redirect (the login page) give {error}.
  function post(url, body, failed) {
    return fetch(url, { method: "POST", body: body, headers: { Accept: "application/json" }, credentials: "same-origin" })
      .then(function (response) {
        if (response.status === 204 && !response.redirected) {
          return {};
        }
        return response.json().then(function (answer) {
          return response.ok && !response.redirected ? answer || {} : { error: (answer && answer.error) || failed };
        }, function () {
          return { error: failed };
        });
      }, function () {
        return { error: failed };
      });
  }

  function restore(url, ids, shown, path) {
    var body = new FormData();
    ids.forEach(function (id) {
      body.append("ids", id);
    });
    post(url, body, dialog.getAttribute("data-restore-failed")).then(function (answer) {
      if (answer.error) {
        toast(answer.error, true);
        return;
      }
      toast(named("data-restored", answer.names.join(", ")));
      document.dispatchEvent(new CustomEvent("lightbox:restored",
        { detail: { src: shown, path: path, count: answer.restored } }));
    });
  }

  // Resolves to whether the file is in the trash and its tile gone.
  function removeMember(member) {
    var url = member.getAttribute("data-delete");
    var shown = member.getAttribute("data-src");
    if (!url || deleting[shown]) {
      return Promise.resolve(false);
    }
    var path = new URL(member.getAttribute("data-details"), window.location.href).searchParams.get("path") || "";
    var restoreUrl = member.getAttribute("data-restore");
    var body = new FormData();
    body.append("path", path);
    deleting[shown] = true;
    return post(url, body, dialog.getAttribute("data-delete-failed"))
      .then(function (answer) {
        delete deleting[shown];
        if (answer.error) {
          toast(answer.error, true);
          return false;
        }
        var ids = Array.isArray(answer.undo) ? answer.undo : [];
        toast(named("data-deleted", fileName(shown)), false,
          restoreUrl && ids.length ? { label: dialog.getAttribute("data-undo"), onClick: function () {
            restore(restoreUrl, ids, shown, path);
          } } : null);
        var gone = member.isConnected ? member : memberFor(member.getAttribute("data-lightbox"), shown);
        if (gone) {
          (gone.closest(".tile, .file-row") || gone).remove();
        }
        document.dispatchEvent(new CustomEvent("lightbox:deleted", { detail: { src: shown, path: path } }));
        return true;
      });
  }

  function deleteShown() {
    var shown = src;
    if (!current) {
      return;
    }
    video.pause();
    audio.pause();
    removeMember(current).then(function (removed) {
      if (removed && dialog.open && src === shown && !step(1) && !step(-1)) {
        dialog.close();
      }
    });
  }

  window.atelierLightbox = { open: open, post: post, remove: removeMember };

  /* ---- Rename (form.rename-inline in the details) ---- */

  // As Python's quote() and Jinja's urlencode write a file name into a URL.
  function quoteName(name) {
    return encodeURIComponent(name).replace(/[!'()*]/g, function (character) {
      return "%" + character.charCodeAt(0).toString(16).toUpperCase();
    });
  }

  // The address of the details or the text, for the file at another path.
  function withPath(address, path) {
    var url = new URL(address, window.location.href);
    url.searchParams.set("path", path);
    return url.pathname + url.search;
  }

  function showRename(open) {
    var form = details.querySelector(".rename-inline");
    if (!form) {
      return;
    }
    var field = form.elements.new_name;
    form.hidden = !open;
    details.querySelector(".details-name-text").hidden = open;
    details.querySelector("[data-rename-open]").hidden = open;
    form.querySelector(".rename-error").hidden = true;
    if (open) {
      field.focus();
      field.select();
    } else {
      field.value = field.defaultValue;
      details.querySelector("[data-rename-open]").focus();
    }
  }

  function rename(form) {
    var member = current;
    var shown = src;
    var folder = form.elements.path.value;
    var old = (folder ? folder + "/" : "") + form.elements.name.value;
    var save = form.querySelector('button[type="submit"]');
    if (save.disabled) {
      return; // the first Enter is still on its way
    }
    save.disabled = true;
    post(form.action, new FormData(form), dialog.getAttribute("data-rename-failed")).then(function (answer) {
      var error = form.querySelector(".rename-error");
      save.disabled = false;
      if (answer.error) {
        error.textContent = answer.error;
        error.hidden = false;
        return;
      }
      if (answer.path === old) {
        showRename(false);
        return;
      }
      var fresh = shown.slice(0, shown.lastIndexOf("/") + 1) + quoteName(answer.name);
      member.setAttribute("data-src", fresh);
      if (member.hasAttribute("href")) {
        member.setAttribute("href", fresh);
      }
      ["data-details", "data-text"].forEach(function (name) {
        if (member.hasAttribute(name)) {
          member.setAttribute(name, withPath(member.getAttribute(name), answer.path));
        }
      });
      if (dialog.open && src === shown) {
        src = fresh;
        showMedia(member);
        download.href = fresh + "?download=1";
        // the new details replace the focused name field
        loadDetails(member.getAttribute("data-details")).then(function () {
          var pencil = details.querySelector("[data-rename-open]");
          if (pencil && dialog.open && src === fresh) {
            pencil.focus();
          }
        });
      }
      toast(named("data-renamed", answer.name));
      document.dispatchEvent(new CustomEvent("lightbox:renamed", { detail: { old: old, path: answer.path, src: fresh } }));
    });
  }

  details.addEventListener("click", function (event) {
    if (event.target.closest("[data-rename-open]")) {
      showRename(true);
    } else if (event.target.closest("[data-rename-cancel]")) {
      showRename(false);
    }
  });

  details.addEventListener("submit", function (event) {
    if (event.target.classList.contains("rename-inline")) {
      event.preventDefault();
      rename(event.target);
    }
  });

  /* ---- Events ---- */

  document.addEventListener("click", function (event) {
    var trigger = event.target.closest ? event.target.closest("[data-lightbox][data-src]") : null;
    if (!trigger || event.defaultPrevented || event.button !== 0 || event.ctrlKey || event.metaKey ||
        event.shiftKey || event.altKey) {
      return;
    }
    event.preventDefault();
    open(trigger);
  });

  // The empty stage around the image counts as background; a press that started on the image or the
  // details and ends outside does not close.
  function isBackground(target) {
    return target === dialog || target === stage || target === frame;
  }

  dialog.addEventListener("pointerdown", function (event) {
    pressedBackground = isBackground(event.target);
  });

  dialog.addEventListener("click", function (event) {
    var control = event.target.closest(".lightbox-step, .lightbox-close, .lightbox-delete");
    if (control && control.classList.contains("lightbox-step")) {
      step(Number(control.getAttribute("data-step")));
    } else if (control === closeButton) {
      dialog.close();
    } else if (control === remove) {
      deleteShown();
    } else if (event.target === image && frame.classList.contains("is-actual")) {
      fitImage();
    } else if (event.target === image && frame.classList.contains("can-zoom")) {
      showActualSize(event);
    } else if (pressedBackground && isBackground(event.target)) {
      dialog.close();
    }
  });

  // Capture phase: while the lightbox is open, these keys reach nothing on the page behind it.
  // In a text field of the details (file name in the inbox) ← and → move the caret.
  document.addEventListener("keydown", function (event) {
    if (!dialog.open || details.querySelector("dialog[open]")) {
      return;
    }
    if ((event.key === "," || event.key === ".") && kind === "video" && !event.target.closest("input, textarea, select")) {
      event.preventDefault();
      event.stopPropagation();
      stepFrame(event.key === "," ? -1 : 1);
    } else if (event.key === "Escape" && event.target.closest(".rename-inline")) {
      event.preventDefault(); // Esc leaves the name field, not the lightbox
      event.stopPropagation();
      showRename(false);
    } else if (event.key === "Escape") {
      event.stopPropagation(); // the dialog closes itself
    } else if ((event.key === "ArrowLeft" || event.key === "ArrowRight") && !event.altKey && !event.ctrlKey &&
               !event.metaKey && !event.shiftKey && !event.target.closest("input, textarea, select")) {
      event.preventDefault();
      event.stopPropagation();
      step(event.key === "ArrowLeft" ? -1 : 1);
    }
  }, true);

  image.addEventListener("load", function () {
    image.classList.remove("is-loading");
    fitImage();
  });

  window.addEventListener("resize", fitImage);

  image.addEventListener("error", function () {
    image.classList.remove("is-loading");
  });

  details.addEventListener("htmx:beforeSwap", function (event) {
    if (event.detail.target === details && event.detail.requestConfig.path !== detailsUrl) {
      event.detail.shouldSwap = false;
    }
  });

  // htmx may replace the tiles while the lightbox is open (job page polling, library reload):
  // the shown element, counter and arrows follow the new ones. htmx.swap() fires no afterSwap.
  document.addEventListener("htmx:afterSettle", function (event) {
    if (!dialog.open || details.contains(event.target)) {
      return;
    }
    var list = members();
    var at = position(list);
    if (at !== -1) {
      current = list[at];
      index = at;
      showPlace(at, list.length);
    }
  });

  document.addEventListener("lightbox:next", function () {
    if (dialog.open && !step(1)) {
      dialog.close();
    }
  });

  // The element itself, or the one that replaced it; null when its file is no longer on the page.
  function onPage(member) {
    return member && (member.isConnected ? member :
      memberFor(member.getAttribute("data-lightbox"), member.getAttribute("data-src")));
  }

  // Focus goes to the file shown last, else back to the opener.
  dialog.addEventListener("close", function () {
    var back = onPage(current) || onPage(opener);
    if (toasts) {
      toastsHome.insertBefore(toasts, toastsPlace);
    }
    group = null;
    opener = null;
    current = null;
    src = "";
    kind = "";
    detailsUrl = "";
    image.removeAttribute("src");
    fitImage();
    drop(video);
    drop(audio);
    textBox.textContent = "";
    details.textContent = "";
    if (back) {
      back.focus();
    }
  });
})();
