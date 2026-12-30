(function () {
  // Prevent third-party admin scripts (jQuery/AdminLTE) from triggering Chrome
  // Permissions-Policy violations on the deprecated 'unload' event.
  var origAddEventListener = EventTarget.prototype.addEventListener;
  EventTarget.prototype.addEventListener = function (type, listener, options) {
    if (type === "unload") {
      return origAddEventListener.call(this, "pagehide", listener, options);
    }
    return origAddEventListener.call(this, type, listener, options);
  };

  // Inject accessible labels on Django Admin /admin/login/ inputs and a compact Calendar Date Picker on Booking/Invoice changelists.
  document.addEventListener("DOMContentLoaded", function () {
    var path = window.location.pathname || "";
    if (path.indexOf("/admin/login") !== -1) {
      var attachLoginLabel = function (input, id, labelText) {
        if (!input) return;
        if (!input.id) input.id = id;
        input.setAttribute("aria-label", labelText);
        if (!document.querySelector('label[for="' + input.id + '"]')) {
          var lbl = document.createElement("label");
          lbl.htmlFor = input.id;
          lbl.textContent = labelText;
          lbl.style.display = "block";
          lbl.style.fontSize = "13px";
          lbl.style.fontWeight = "600";
          lbl.style.color = "#343a40";
          lbl.style.marginBottom = "4px";
          var group = input.closest ? input.closest(".input-group") : input.parentNode;
          if (group && group.parentNode) {
            group.parentNode.insertBefore(lbl, group);
          }
        }
      };
      attachLoginLabel(
        document.querySelector('input[name="username"], #id_username'),
        "id_username",
        "Email address"
      );
      attachLoginLabel(
        document.querySelector('input[name="password"], #id_password'),
        "id_password",
        "Password"
      );
      return;
    }
    var dateField = null;
    if (path.indexOf("/admin/core/booking/") !== -1) {
      dateField = "booking_start";
    } else if (path.indexOf("/admin/core/invoice/") !== -1) {
      dateField = "created_at";
    }
    if (!dateField) return;

    var searchForm = document.getElementById("changelist-search");
    if (!searchForm) return;
    var row = searchForm.querySelector(".form-inline, .row, div") || searchForm;

    var params = new URLSearchParams(window.location.search);
    var currentVal = params.get(dateField + "__gte") || "";
    if (currentVal.length > 10) currentVal = currentVal.slice(0, 10);

    var wrap = document.createElement("div");
    wrap.className = "form-group";
    wrap.style.display = "inline-flex";
    wrap.style.alignItems = "center";
    wrap.style.gap = "6px";
    wrap.style.marginLeft = "8px";

    var input = document.createElement("input");
    input.type = "date";
    input.value = currentVal;
    input.title = "Filter by date (click to open calendar)";
    input.setAttribute("aria-label", "Filter by calendar date");
    input.className = "form-control";
    input.style.height = "38px";
    input.style.minWidth = "150px";
    input.style.cursor = "pointer";

    input.addEventListener("click", function () {
      if (typeof input.showPicker === "function") {
        try {
          input.showPicker();
        } catch (e) {}
      }
    });

    input.addEventListener("change", function () {
      var nextParams = new URLSearchParams(window.location.search);
      nextParams.delete(dateField + "__gte");
      nextParams.delete(dateField + "__lt");
      nextParams.delete("p");
      if (input.value) {
        var parts = input.value.split("-");
        var d = new Date(
          parseInt(parts[0], 10),
          parseInt(parts[1], 10) - 1,
          parseInt(parts[2], 10) + 1
        );
        var nextDay =
          d.getFullYear() +
          "-" +
          String(d.getMonth() + 1).padStart(2, "0") +
          "-" +
          String(d.getDate()).padStart(2, "0");
        nextParams.set(dateField + "__gte", input.value);
        nextParams.set(dateField + "__lt", nextDay);
      }
      var qs = nextParams.toString();
      window.location.search = qs ? "?" + qs : "";
    });

    wrap.appendChild(input);

    if (currentVal) {
      var clearBtn = document.createElement("button");
      clearBtn.type = "button";
      clearBtn.textContent = "Clear Date";
      clearBtn.className = "btn btn-sm btn-outline-secondary";
      clearBtn.style.height = "38px";
      clearBtn.addEventListener("click", function () {
        var nextParams = new URLSearchParams(window.location.search);
        nextParams.delete(dateField + "__gte");
        nextParams.delete(dateField + "__lt");
        nextParams.delete("p");
        var qs = nextParams.toString();
        window.location.search = qs ? "?" + qs : "";
      });
      wrap.appendChild(clearBtn);
    }

    row.appendChild(wrap);
  });
})();
