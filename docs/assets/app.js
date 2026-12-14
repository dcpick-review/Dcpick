/* 디시픽(dcpick) — app.js
   모바일 메뉴, 히어로 즉시 검색, 목록 필터·검색, 목차 현재 위치 표시. 외부 라이브러리 없음. */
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

  function normalize(text) {
    return (text || "").toLowerCase().replace(/\s+/g, " ").trim();
  }

  function prefersReduced() {
    return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  /* ------------------------------------------------------ 목록 필터·검색 */
  var list = document.querySelector("[data-list]");
  var bar = document.querySelector("[data-filterbar]");
  var setListQuery = null;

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

    setListQuery = function (q) {
      if (!input) return;
      input.value = q;
      apply();
    };

    apply();
  }

  /* ------------------------------------------------ 히어로 즉시 검색 결과 */
  var heroForm = document.querySelector("[data-hero-form]");
  var heroInput = document.querySelector("[data-hero-input]");
  var heroPanel = document.querySelector("[data-hero-results]");
  var heroCards = Array.prototype.slice.call(document.querySelectorAll(".card[data-search]"));

  if (heroForm && heroInput && heroPanel && heroCards.length) {
    var HERO_MAX = 5;
    var heroIndex = heroCards.map(function (card) {
      return {
        href: card.getAttribute("href") || "",
        title: card.getAttribute("data-title") || "",
        summary: card.getAttribute("data-summary") || "",
        cat: card.getAttribute("data-cat") || "",
        catName: card.getAttribute("data-cat-name") || "",
        emoji: card.getAttribute("data-emoji") || "",
        thumb: card.getAttribute("data-thumb") || "",
        blob: normalize(card.getAttribute("data-search"))
      };
    });

    function el(tag, cls, text) {
      var node = document.createElement(tag);
      if (cls) node.className = cls;
      if (text != null) node.textContent = text;
      return node;
    }

    function heroHit(item) {
      var a = el("a", "hit");
      a.href = item.href;
      var thumb = el("span", "hit__thumb hit__thumb--" + item.cat);
      if (item.thumb) {
        var img = document.createElement("img");
        img.src = item.thumb;
        img.alt = "";
        img.loading = "lazy";
        img.decoding = "async";
        thumb.appendChild(img);
      } else {
        thumb.textContent = item.emoji;
      }
      var body = el("span", "hit__body");
      if (item.catName) body.appendChild(el("span", "pill pill--" + item.cat, item.catName));
      body.appendChild(el("span", "hit__title", item.title));
      if (item.summary) body.appendChild(el("span", "hit__summary", item.summary));
      a.appendChild(thumb);
      a.appendChild(body);
      var li = el("li");
      li.appendChild(a);
      return li;
    }

    function closeHero() {
      heroPanel.hidden = true;
      heroPanel.innerHTML = "";
      heroInput.setAttribute("aria-expanded", "false");
    }

    function renderHero() {
      var raw = (heroInput.value || "").replace(/\s+/g, " ").trim();
      var q = normalize(raw);
      if (!q) {
        closeHero();
        return;
      }

      var hits = heroIndex.filter(function (item) {
        return item.blob.indexOf(q) !== -1;
      });

      heroPanel.innerHTML = "";

      var head = el("div", "heroresults__head");
      head.appendChild(el("p", "heroresults__count", "‘" + raw + "’ 검색 결과 " + hits.length + "편"));
      var close = el("button", "heroresults__close", "✕");
      close.type = "button";
      close.setAttribute("aria-label", "검색 결과 닫기");
      close.addEventListener("click", function () {
        closeHero();
        heroInput.focus();
      });
      head.appendChild(close);
      heroPanel.appendChild(head);

      if (!hits.length) {
        heroPanel.appendChild(
          el("p", "heroresults__empty", "‘" + raw + "’와 일치하는 글이 없습니다. 다른 키워드로 찾아보세요.")
        );
      } else {
        var ul = el("ul", "heroresults__list");
        hits.slice(0, HERO_MAX).forEach(function (item) {
          ul.appendChild(heroHit(item));
        });
        heroPanel.appendChild(ul);
        if (hits.length > HERO_MAX) {
          var foot = el("div", "heroresults__foot");
          var more = el(
            "button",
            "heroresults__more",
            "나머지 " + (hits.length - HERO_MAX) + "편, 아래 목록에서 모두 보기 ↓"
          );
          more.type = "button";
          more.addEventListener("click", function () {
            if (setListQuery) setListQuery(raw);
            var target = document.getElementById("list");
            closeHero();
            if (target && target.scrollIntoView) {
              try {
                target.scrollIntoView({ behavior: prefersReduced() ? "auto" : "smooth", block: "start" });
              } catch (err) {
                target.scrollIntoView();
              }
            }
          });
          foot.appendChild(more);
          heroPanel.appendChild(foot);
        }
      }

      heroPanel.hidden = false;
      heroInput.setAttribute("aria-expanded", "true");
    }

    var heroTimer = null;
    heroInput.addEventListener("input", function () {
      window.clearTimeout(heroTimer);
      if (setListQuery) setListQuery(heroInput.value);
      heroTimer = window.setTimeout(renderHero, 80);
    });
    heroInput.addEventListener("focus", function () {
      if (heroInput.value.trim()) renderHero();
    });
    heroInput.addEventListener("keydown", function (e) {
      if (e.key === "Escape") closeHero();
    });
    heroForm.addEventListener("submit", function (e) {
      e.preventDefault();
      window.clearTimeout(heroTimer);
      renderHero();
    });
    document.addEventListener("click", function (e) {
      if (heroPanel.hidden) return;
      if (heroPanel.contains(e.target) || heroForm.contains(e.target)) return;
      closeHero();
    });

    var heroInitial = new URLSearchParams(window.location.search).get("q") || "";
    if (heroInitial) {
      heroInput.value = heroInitial;
      renderHero();
    }
  }

  /* -------------------------------------------------------- 목차 하이라이트 */
  var toc = document.querySelector(".toc");
  var tocLinks = Array.prototype.slice.call(document.querySelectorAll(".toc__list a"));

  /* 목차 클릭 → 고정 헤더에 가리지 않게 바로 그 구간으로 부드럽게 이동 */
  if (toc) {
    var HEAD_GAP = 16;

    function scrollToTarget(target, animate) {
      var headH = header ? header.getBoundingClientRect().height : 0;
      var top = target.getBoundingClientRect().top + window.pageYOffset - headH - HEAD_GAP;
      if (top < 0) top = 0;
      var smooth = animate && !prefersReduced() && "scrollBehavior" in document.documentElement.style;
      try {
        window.scrollTo(smooth ? { top: top, behavior: "smooth" } : { top: top });
      } catch (err) {
        window.scrollTo(0, top);
      }
    }

    toc.addEventListener("click", function (e) {
      var link = e.target.closest ? e.target.closest('a[href^="#"]') : null;
      if (!link) return;
      var id = decodeURIComponent(link.getAttribute("href").slice(1));
      var target = id && document.getElementById(id);
      if (!target) return;
      e.preventDefault();
      scrollToTarget(target, true);
      if (window.history && history.replaceState) history.replaceState(null, "", "#" + id);
      if (!target.hasAttribute("tabindex")) target.setAttribute("tabindex", "-1");
      try { target.focus({ preventScroll: true }); } catch (err) { /* 구형 브라우저 */ }
    });

    /* 주소에 #sec-3 처럼 들어온 경우에도 헤더에 가리지 않게 */
    function settleHash() {
      if (window.location.hash.length < 2) return;
      var target = document.getElementById(decodeURIComponent(window.location.hash.slice(1)));
      if (!target) return;
      scrollToTarget(target, false);
    }
    settleHash();
    window.addEventListener("load", settleHash);
  }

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
