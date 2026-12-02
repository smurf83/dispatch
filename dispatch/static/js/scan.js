// New-delivery page helpers:
//  1. Read text from a docket photo in the browser (Tesseract.js OCR).
//  2. Send that text (or pasted text) to Flask, which guesses the fields.
//  3. Show a live fee preview as the distance is typed.
(function () {
  "use strict";

  var TESSERACT_URL = "https://cdn.jsdelivr.net/npm/tesseract.js@5.1.1/dist/tesseract.min.js";
  var config = window.DISPATCH;
  var form = document.getElementById("delivery-form");
  var fileInput = document.getElementById("docket-image");
  var preview = document.getElementById("docket-preview");
  var textArea = document.getElementById("docket-text");
  var readButton = document.getElementById("read-text");
  var statusEl = document.getElementById("scan-status");
  var distance = document.getElementById("distance");
  var feePreview = document.getElementById("fee-preview");
  var csrfToken = document.querySelector('meta[name="csrf-token"]').content;

  function setStatus(message) { statusEl.textContent = message; }

  function loadTesseract() {
    if (window.Tesseract) return Promise.resolve(window.Tesseract);
    return new Promise(function (resolve, reject) {
      var script = document.createElement("script");
      script.src = TESSERACT_URL;
      script.onload = function () { resolve(window.Tesseract); };
      script.onerror = function () { reject(new Error("Couldn't download the text reader. Check your internet connection.")); };
      document.head.appendChild(script);
    });
  }

  function fillForm(text) {
    if (!text.trim()) { setStatus("There's no text to read yet."); return; }
    setStatus("Finding the delivery details…");
    fetch(config.extractUrl, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken },
      body: JSON.stringify({ text: text })
    })
      .then(function (response) {
        if (!response.ok) throw new Error("The server couldn't read that text. Please fill in the form yourself.");
        return response.json();
      })
      .then(function (fields) {
        var found = 0;
        Object.keys(fields).forEach(function (name) {
          var input = form.elements[name];
          if (input && fields[name]) { input.value = fields[name]; found++; }
        });
        setStatus(found
          ? "Filled in " + found + " field(s). Check each one before saving."
          : "No details found. Please fill in the form yourself.");
      })
      .catch(function (error) { setStatus(error.message); });
  }

  fileInput.addEventListener("change", function () {
    var file = fileInput.files && fileInput.files[0];
    if (!file) return;
    if (file.size > 15 * 1024 * 1024) { setStatus("That image is over 15 MB. Try a smaller photo."); return; }
    preview.src = URL.createObjectURL(file);
    preview.hidden = false;
    fileInput.disabled = true;
    setStatus("Loading the text reader…");
    loadTesseract()
      .then(function (Tesseract) {
        return Tesseract.recognize(file, "eng", {
          logger: function (m) {
            if (m.status === "recognizing text") setStatus("Reading the docket… " + Math.round(m.progress * 100) + "%");
          }
        });
      })
      .then(function (result) {
        textArea.value = result.data.text;
        fillForm(result.data.text);
      })
      .catch(function (error) { setStatus(error.message || "Couldn't read that image. Try pasting the text instead."); })
      .finally(function () { fileInput.disabled = false; });
  });

  readButton.addEventListener("click", function () { fillForm(textArea.value); });

  function updateFee() {
    var km = parseFloat(distance.value) || 0;
    var cents = Math.round(config.baseFeeCents + km * config.perKmCents);
    feePreview.textContent = "€" + (cents / 100).toFixed(2);
  }
  distance.addEventListener("input", updateFee);
  updateFee();
})();
