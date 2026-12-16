/* PhoneDeck website — small, dependency-free enhancements.
   Everything works as plain HTML/CSS if this file fails to load. */

(() => {
  "use strict";

  const docEl = document.documentElement;

  /* ---------- Header state ---------- */
  const header = document.querySelector(".site-header");
  if (header) {
    const updateHeader = () => header.classList.toggle("is-scrolled", window.scrollY > 8);
    updateHeader();
    window.addEventListener("scroll", updateHeader, { passive: true });
  }

  /* ---------- Mobile navigation ---------- */
  const navToggle = document.querySelector(".nav-toggle");
  const nav = document.getElementById("site-nav");

  const setNav = (open) => {
    if (!navToggle || !header) return;
    header.classList.toggle("nav-open", open);
    navToggle.setAttribute("aria-expanded", String(open));
    navToggle.setAttribute("aria-label", open ? "Close menu" : "Open menu");
  };

  if (navToggle && nav && header) {
    navToggle.addEventListener("click", () => {
      setNav(navToggle.getAttribute("aria-expanded") !== "true");
    });

    nav.querySelectorAll("a").forEach((link) => {
      link.addEventListener("click", () => setNav(false));
    });

    document.addEventListener("click", (event) => {
      if (!header.classList.contains("nav-open")) return;
      if (!header.contains(event.target)) setNav(false);
    });

    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && header.classList.contains("nav-open")) {
        setNav(false);
        navToggle.focus();
      }
    });

    const wide = window.matchMedia("(min-width: 1061px)");
    const onWide = (event) => {
      if (event.matches) setNav(false);
    };
    if (typeof wide.addEventListener === "function") wide.addEventListener("change", onWide);
    else if (typeof wide.addListener === "function") wide.addListener(onWide);
  }

  /* ---------- Scroll reveal (animation only; content is never hidden) ---------- */
  const revealItems = Array.from(document.querySelectorAll("[data-reveal]"));
  const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  if (revealItems.length && !reduceMotion && "IntersectionObserver" in window) {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (!entry.isIntersecting) return;
          entry.target.classList.add("is-in");
          observer.unobserve(entry.target);
        });
      },
      { rootMargin: "0px 0px -6% 0px", threshold: 0.06 }
    );
    revealItems.forEach((item) => observer.observe(item));
  }

  /* ---------- Copy buttons ---------- */
  const copyStatus = document.getElementById("copy-status");

  const legacyCopy = (text) => {
    const area = document.createElement("textarea");
    area.value = text;
    area.setAttribute("readonly", "");
    area.style.position = "fixed";
    area.style.top = "0";
    area.style.left = "0";
    area.style.opacity = "0";
    document.body.appendChild(area);
    area.select();
    let ok = false;
    try {
      ok = document.execCommand("copy");
    } catch {
      ok = false;
    }
    area.remove();
    return ok;
  };

  const copyText = async (text) => {
    if (navigator.clipboard && window.isSecureContext) {
      try {
        await navigator.clipboard.writeText(text);
        return true;
      } catch {
        /* fall through to the legacy path */
      }
    }
    return legacyCopy(text);
  };

  document.querySelectorAll(".copy-btn").forEach((button) => {
    const block = button.closest(".codeblock");
    const code = block ? block.querySelector("code") : null;
    if (!code) return;

    let timer = 0;
    const original = button.textContent;
    button.addEventListener("click", async () => {
      const text = code.textContent.replace(/\s+$/, "");
      const ok = await copyText(text);
      window.clearTimeout(timer);
      button.classList.toggle("copied", ok);
      button.textContent = ok ? "Copied" : "Press Ctrl+C";
      if (copyStatus) {
        copyStatus.textContent = ok ? "Commands copied to clipboard." : "Copy failed. Select the command and copy it manually.";
      }
      timer = window.setTimeout(() => {
        button.textContent = original;
        button.classList.remove("copied");
      }, 2000);
    });
  });

  /* ---------- Screenshot filters + lightbox ---------- */
  const chips = Array.from(document.querySelectorAll(".chip[data-filter]"));
  const shots = Array.from(document.querySelectorAll(".shot"));
  const galleryStatus = document.getElementById("gallery-status");
  const lightbox = document.getElementById("lightbox");

  const applyFilter = (filter) => {
    let shown = 0;
    chips.forEach((chip) => {
      const active = chip.dataset.filter === filter;
      chip.classList.toggle("is-active", active);
      chip.setAttribute("aria-pressed", String(active));
    });
    shots.forEach((shot) => {
      const tags = (shot.dataset.tags || "").split(/\s+/);
      const visible = filter === "all" || tags.includes(filter);
      shot.hidden = !visible;
      if (visible) shown += 1;
    });
    if (galleryStatus) {
      galleryStatus.textContent = shown + (shown === 1 ? " screenshot shown." : " screenshots shown.");
    }
  };

  chips.forEach((chip) => {
    chip.addEventListener("click", () => applyFilter(chip.dataset.filter || "all"));
  });

  if (lightbox && shots.length) {
    const lbImg = document.getElementById("lightbox-img");
    const lbCaption = document.getElementById("lightbox-caption");
    const lbCount = document.getElementById("lightbox-count");
    const lbPrev = lightbox.querySelector("[data-lb-prev]");
    const lbNext = lightbox.querySelector("[data-lb-next]");
    const lbClose = lightbox.querySelector("[data-lb-close]");

    let list = [];
    let index = 0;
    let opener = null;

    const render = () => {
      const shot = list[index];
      if (!shot) return;
      const img = shot.querySelector("img");
      if (img) {
        lbImg.src = img.currentSrc || img.src;
        lbImg.alt = img.alt || "";
      }
      const caption = shot.dataset.caption || (shot.querySelector(".shot-cap") ? shot.querySelector(".shot-cap").textContent.trim() : "");
      lbCaption.textContent = caption;
      lbCount.textContent = index + 1 + " / " + list.length;
      const single = list.length < 2;
      lbPrev.disabled = single;
      lbNext.disabled = single;
    };

    const step = (delta) => {
      if (list.length < 2) return;
      index = (index + delta + list.length) % list.length;
      render();
    };

    const cleanup = () => {
      docEl.classList.remove("modal-open");
      if (opener && document.contains(opener)) opener.focus();
      opener = null;
    };

    const close = () => {
      if (typeof lightbox.close === "function") {
        if (lightbox.open) lightbox.close();
      } else {
        lightbox.removeAttribute("open");
      }
      cleanup();
    };

    const open = (shot) => {
      list = shots.filter((item) => !item.hidden);
      index = Math.max(0, list.indexOf(shot));
      opener = document.activeElement instanceof HTMLElement ? document.activeElement : shot;
      render();
      docEl.classList.add("modal-open");
      if (typeof lightbox.showModal === "function") lightbox.showModal();
      else lightbox.setAttribute("open", "");
      if (lbClose) lbClose.focus();
    };

    shots.forEach((shot) => {
      shot.addEventListener("click", () => open(shot));
    });

    if (lbClose) lbClose.addEventListener("click", close);
    if (lbPrev) lbPrev.addEventListener("click", () => step(-1));
    if (lbNext) lbNext.addEventListener("click", () => step(1));

    lightbox.addEventListener("click", (event) => {
      if (event.target === lightbox) close();
    });

    lightbox.addEventListener("keydown", (event) => {
      if (event.key === "ArrowLeft") {
        event.preventDefault();
        step(-1);
      } else if (event.key === "ArrowRight") {
        event.preventDefault();
        step(1);
      }
    });

    lightbox.addEventListener("cancel", () => docEl.classList.remove("modal-open"));
    lightbox.addEventListener("close", cleanup);
  }
})();
