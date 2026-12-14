/* 디시픽(dcpick) — app.js
   모바일 메뉴, 목록 필터·검색, 목차 현재 위치 표시. 외부 라이브러리 없음. */
(function () {
  "use strict";

  /* ---------------------------------------------------------- 모바일 메뉴 */
  var header = document.querySelector(".site-header");
  var toggle = document.querySelector(".nav-toggle");
  if (header && toggle) {
    toggle.addEventListener("click", function () {
      var open = header.classList.toggle("is-open");
      toggle.setAttribute("aria-expanded", open ? "true" : "false");
      toggle.setAttribute("aria-label", open ? "메뉴 닫기" : "메뉴 열기");
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && header.classList.contains("is-open")) {
        header.classList.remove("is-open");
        toggle.setAttribute("aria-expanded", "false");
        toggle.focus();
      }
    });
  }

  /* ------------------------------------------------------ 목록 필터·검색 */
  var list = document.querySelector("[data-list]");
  var bar = document.querySelector("[data-filterbar]");

  function normalize(text) {
    return (text || "").toLowerCase().replace(/\s+/g, " ").trim();
  }

  if (list && bar) {
    var cards = Array.prototype.slice.call(list.querySelectorAll(".card"));
    var chips = Array.prototype.slice.call(bar.querySelectorAll("[data-filter]"));
    var input = bar.querySelector("[data-search-input]");
    var empty = document.querySelector("[data-empty]");
    var count = document.querySelector("[data-count]");
    var activeCat = "all";

    var params = new URLSearchParams(window.location.search);
    var initialQ = params.get("q") || "";
    var initialCat = params.get("cat") || "all";
    if (input && initialQ) input.value = initialQ;
    if (initialCat !== "all") activeCat = initialCat;

    function apply() {
      var q = normalize(input ? input.value : "");
      var shown = 0;
      cards.forEach(function (card) {
        var catOk = activeCat === "all" || card.dataset.cat === activeCat;
        var textOk = !q || normalize(card.dataset.search).indexOf(q) !== -1;
        var ok = catOk && textOk;
        card.hidden = !ok;
        if (ok) shown += 1;
      });
      chips.forEach(function (chip) {
        chip.classList.toggle("is-active", chip.dataset.filter === activeCat);
      });
      if (empty) empty.hidden = shown !== 0;
      if (count) count.textContent = shown + "편의 글";
      if (list.hidden) list.hidden = false;
    }

    chips.forEach(function (chip) {
      chip.addEventListener("click", function () {
        activeCat = chip.dataset.filter;
        apply();
      });
    });

    if (input) {
      var timer = null;
      input.addEventListener("input", function () {
        window.clearTimeout(timer);
        timer = window.setTimeout(apply, 120);
      });
      input.addEventListener("keydown", function (e) {
        if (e.key === "Enter") {
          e.preventDefault();
          window.clearTimeout(timer);
          apply();
        }
      });
    }

    apply();
  }

  /* -------------------------------------------------------- 목차 하이라이트 */
  var tocLinks = Array.prototype.slice.call(document.querySelectorAll(".toc__list a"));
  if (tocLinks.length && "IntersectionObserver" in window) {
    var headers = tocLinks
      .map(function (a) {
        var id = decodeURIComponent(a.getAttribute("href").slice(1));
        return document.getElementById(id);
      })
      .filter(Boolean);

    var current = null;
    var observer = new IntersectionObserver(
      function (entries) {
        entries.forEach(function (entry) {
          if (!entry.isIntersecting) return;
          var link = document.querySelector('.toc__list a[href="#' + entry.target.id + '"]');
          if (!link || link === current) return;
          if (current) current.classList.remove("is-current");
          link.classList.add("is-current");
          current = link;
        });
      },
      { rootMargin: "-84px 0px -70% 0px", threshold: 0 }
    );
    headers.forEach(function (h) { observer.observe(h); });
  }
})();
