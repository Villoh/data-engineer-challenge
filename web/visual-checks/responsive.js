async page => {
  // Widths 320..1920, plus WCAG 1.4.10 reflow: 400% zoom of a 1280 px window = 320 CSS px wide,
  // 200% = 640 CSS px; and 320x256 for the short-viewport case. Overflow = page scrolls sideways or
  // an element sticks out of the viewport (scroll regions that scroll inside themselves are allowed).
  const BASE = "__BASE__";
  const OUT = "__OUT__";
  const sizes = [[320, 720, "320"], [375, 812, "375"], [768, 1024, "768"], [1024, 768, "1024"], [1440, 900, "1440"], [1920, 1080, "1920"], [640, 400, "zoom200-of-1280x800"], [320, 200, "zoom400-of-1280x800"], [320, 256, "320x256"]];
  const out = [];
  for (const [w, h, name] of sizes) {
    for (const scheme of ["light", "dark"]) {
      if (scheme === "dark" && !["320", "1920", "zoom400-of-1280x800"].includes(name)) continue;
      await page.setViewportSize({ width: w, height: h });
      await page.emulateMedia({ colorScheme: scheme, reducedMotion: "reduce", forcedColors: "none", contrast: "no-preference" });
      await page.goto(BASE);
      await page.waitForSelector("text=Show all 28 days");
      const store = page.getByRole("combobox", { name: "Store" });
      await page.waitForFunction(() => document.querySelectorAll("optgroup").length > 0);
      await store.selectOption(await store.evaluate((el) => el.querySelector("optgroup option").value));
      await page.waitForSelector("text=Returns rate");
      await page.waitForTimeout(1000);
      const r = await page.evaluate(() => {
        const vw = document.documentElement.clientWidth;
        const pageScroll = document.documentElement.scrollWidth > vw;
        const insideScroller = (el) => { for (let e = el.parentElement; e; e = e.parentElement) { const o = getComputedStyle(e).overflowX; if (o === "auto" || o === "scroll" || o === "hidden") return true; } return false; };
        const sticking = [...document.body.querySelectorAll("*")].filter((el) => { const b = el.getBoundingClientRect(); return b.width > 0 && (b.right > vw + 1 || b.left < -1) && !insideScroller(el); }).slice(0, 5).map((el) => `${el.tagName.toLowerCase()}.${String(el.className).slice(0, 40)}`);
        const scrollers = [...document.querySelectorAll('[role="region"][tabindex="0"]')].map((el) => `${el.getAttribute("aria-label")} (${el.scrollWidth}/${el.clientWidth}px)`);
        // Text clipped by its own box (ellipsis or overflow hidden cutting glyphs).
        const clipped = [...document.querySelectorAll("p, span, th, td, label, h1, h2, button")].filter((el) => el.children.length === 0 && el.clientWidth > 1 && el.scrollWidth > el.clientWidth + 1 && getComputedStyle(el).overflowX !== "visible").slice(0, 5).map((el) => el.textContent.trim().slice(0, 30));
        return { pageScroll, sticking, scrollers, clipped };
      });
      out.push(`${name} ${scheme}: horizontal page scroll ${r.pageScroll ? "YES" : "no"}; elements outside the viewport ${r.sticking.length ? JSON.stringify(r.sticking) : "none"}; clipped text ${r.clipped.length ? JSON.stringify(r.clipped) : "none"}; keyboard scroll regions ${JSON.stringify(r.scrollers)}`);
      await page.screenshot({ path: `${OUT}/responsive-${name}-${scheme}.png`, fullPage: true });
    }
  }
  return out.join("\n");
}
