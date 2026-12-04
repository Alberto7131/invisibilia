// Small progressive enhancements. Every page works without this file.
(function () {
  "use strict";

  // "Select all" in tables.
  document.querySelectorAll("[data-check-all]").forEach(function (master) {
    master.addEventListener("change", function () {
      var table = master.closest("table");
      table.querySelectorAll('tbody input[type="checkbox"]').forEach(function (box) {
        box.checked = master.checked;
      });
    });
  });

  // Radio buttons that show or hide a block (profile form: acting for someone else).
  document.querySelectorAll("[data-toggle]").forEach(function (input) {
    input.addEventListener("change", function () {
      var target = document.getElementById(input.dataset.toggle);
      if (target && input.checked) target.hidden = input.dataset.show !== "1";
    });
  });

  // Show the US state picker only for the United States.
  var country = document.querySelector("[data-country]");
  if (country) {
    var sync = function () {
      var us = country.value === "US";
      document.querySelectorAll("[data-us-only]").forEach(function (el) { el.hidden = !us; });
      document.querySelectorAll("[data-non-us]").forEach(function (el) { el.hidden = us; });
    };
    country.addEventListener("change", sync);
    sync();
  }

  // Copy buttons.
  document.querySelectorAll("[data-copy]").forEach(function (button) {
    button.addEventListener("click", function () {
      var source = document.querySelector(button.dataset.copy);
      if (!source || !navigator.clipboard) return;
      navigator.clipboard.writeText(source.value || source.textContent).then(function () {
        var label = button.textContent;
        button.textContent = "Copied";
        setTimeout(function () { button.textContent = label; }, 1600);
      });
    });
  });
})();
