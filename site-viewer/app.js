(function () {
  "use strict";

  var entryView = document.getElementById("entry-view");
  var confirmView = document.getElementById("confirm-view");
  var viewerView = document.getElementById("viewer-view");

  var urlForm = document.getElementById("url-form");
  var urlInput = document.getElementById("url-input");
  var urlError = document.getElementById("url-error");

  var confirmHost = document.getElementById("confirm-host");
  var confirmUrl = document.getElementById("confirm-url");
  var confirmTitle = document.getElementById("confirm-title");
  var openSiteButton = document.getElementById("open-site");
  var editUrlButton = document.getElementById("edit-url");

  var viewerHost = document.getElementById("viewer-host");
  var viewerUrl = document.getElementById("viewer-url");
  var externalLink = document.getElementById("external-link");
  var backButton = document.getElementById("back-button");
  var siteFrame = document.getElementById("site-frame");
  var frameLoading = document.getElementById("frame-loading");
  var frameFallback = document.getElementById("frame-fallback");
  var fallbackOpen = document.getElementById("fallback-open");
  var fallbackBack = document.getElementById("fallback-back");
  var brandHome = document.getElementById("brand-home");

  var currentUrl = null;
  var loadTimer = null;
  var viewerFrameLoaded = false;

  function normalizeUrl(rawValue) {
    var value = String(rawValue || "").trim();

    if (!value) {
      return { error: "আগে একটি ওয়েবসাইটের ঠিকানা লিখুন।" };
    }

    if (value.length > 2048) {
      return { error: "ঠিকানাটি অনেক বড়। ছোট একটি ঠিকানা দিন।" };
    }

    var candidate = value;
    if (!/^[a-z][a-z0-9+.-]*:/i.test(candidate)) {
      candidate = "https://" + candidate.replace(/^\/+/, "");
    }

    var parsed;
    try {
      parsed = new URL(candidate);
    } catch (error) {
      return { error: "ঠিকানাটি সঠিক নয়। যেমন লিখুন: https://example.com" };
    }

    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return { error: "শুধু http বা https ঠিকানা খোলা যাবে। অন্য ধরনের লিংক নিরাপদ নয়।" };
    }

    if (parsed.username || parsed.password) {
      return { error: "ঠিকানায় ইউজারনেম বা পাসওয়ার্ড দেবেন না। শুধু সাইটের ঠিকানা দিন।" };
    }

    var host = parsed.hostname.toLowerCase();
    if (!host || (host.indexOf(".") === -1 && host !== "localhost")) {
      return { error: "সঠিক ওয়েবসাইট ঠিকানা দিন। যেমন: example.com" };
    }

    if (window.location.origin === parsed.origin) {
      return { error: "এই ভিউয়ারের নিজের ঠিকানা এখানে খোলা যায় না। অন্য একটি সাইটের ঠিকানা দিন।" };
    }

    return { url: parsed };
  }

  function clearError() {
    urlError.hidden = true;
    urlError.textContent = "";
    urlInput.removeAttribute("aria-invalid");
  }

  function showError(message) {
    urlError.textContent = message;
    urlError.hidden = false;
    urlInput.setAttribute("aria-invalid", "true");
  }

  function showView(name) {
    entryView.hidden = name !== "entry";
    confirmView.hidden = name !== "confirm";
    viewerView.hidden = name !== "viewer";
    window.scrollTo(0, 0);
  }

  function stopFrame() {
    if (loadTimer) {
      window.clearTimeout(loadTimer);
      loadTimer = null;
    }
    frameFallback.hidden = true;
    frameLoading.hidden = false;
    siteFrame.removeAttribute("src");
  }

  function resetToEntry(keepValue) {
    stopFrame();
    currentUrl = null;
    showView("entry");
    if (!keepValue) {
      urlInput.value = "";
    }
    clearError();
    urlInput.focus();
  }

  function runCheck(rawValue) {
    var result = normalizeUrl(rawValue);
    if (result.error) {
      showError(result.error);
      showView("entry");
      urlInput.focus();
      return;
    }

    clearError();
    currentUrl = result.url;
    confirmHost.textContent = currentUrl.hostname;
    confirmUrl.textContent = currentUrl.href;
    showView("confirm");
    confirmTitle.focus();
  }

  function openCurrentSite() {
    if (!currentUrl) {
      return;
    }

    viewerHost.textContent = currentUrl.hostname;
    viewerUrl.textContent = currentUrl.href;
    externalLink.href = currentUrl.href;
    fallbackOpen.href = currentUrl.href;

    stopFrame();
    showView("viewer");

    loadTimer = window.setTimeout(function () {
      if (!viewerFrameLoaded) {
        frameLoading.hidden = true;
        frameFallback.hidden = false;
      }
    }, 9000);

    viewerFrameLoaded = false;
    siteFrame.src = currentUrl.href;
  }

  siteFrame.addEventListener("load", function () {
    if (!siteFrame.getAttribute("src")) {
      return;
    }
    viewerFrameLoaded = true;
    if (loadTimer) {
      window.clearTimeout(loadTimer);
      loadTimer = null;
    }
    frameLoading.hidden = true;
    frameFallback.hidden = true;
  });

  urlForm.addEventListener("submit", function (event) {
    event.preventDefault();
    runCheck(urlInput.value);
  });

  urlInput.addEventListener("input", function () {
    if (!urlError.hidden) {
      clearError();
    }
  });

  document.querySelectorAll(".chip[data-url]").forEach(function (chip) {
    chip.addEventListener("click", function () {
      urlInput.value = chip.getAttribute("data-url") || "";
      clearError();
      urlInput.focus();
    });
  });

  openSiteButton.addEventListener("click", openCurrentSite);

  editUrlButton.addEventListener("click", function () {
    showView("entry");
    clearError();
    urlInput.focus();
    urlInput.select();
  });

  backButton.addEventListener("click", function () {
    stopFrame();
    showView("confirm");
    confirmTitle.focus();
  });

  fallbackBack.addEventListener("click", function () {
    resetToEntry(true);
  });

  brandHome.addEventListener("click", function () {
    resetToEntry(true);
  });

  document.addEventListener("keydown", function (event) {
    if (event.key === "Escape" && !viewerView.hidden) {
      stopFrame();
      showView("confirm");
      confirmTitle.focus();
    }
  });
})();
