// Workbench behaviour: pane tabs, maximize, campaign switcher, dialog,
// auto-upload on file choice, busy buttons, and wells that show their row.
(() => {
  const key = (pane) => `p37.tab.${location.pathname}.${pane}`;
  const store = {
    get: (k) => { try { return localStorage.getItem(k); } catch { return null; } },
    set: (k, v) => { try { localStorage.setItem(k, v); } catch { /* private mode */ } },
  };

  function select(tab, remember = true) {
    const list = tab.closest('[role="tablist"]');
    const pane = tab.closest(".pane");
    for (const t of list.querySelectorAll('[role="tab"]')) {
      const on = t === tab;
      t.setAttribute("aria-selected", on);
      t.tabIndex = on ? 0 : -1;
      const panel = document.getElementById(t.getAttribute("aria-controls"));
      if (panel) panel.hidden = !on;
    }
    if (remember && pane) store.set(key(pane.getAttribute("aria-label")), tab.id);
  }

  for (const list of document.querySelectorAll('[role="tablist"]')) {
    list.addEventListener("click", (e) => {
      const tab = e.target.closest('[role="tab"]');
      if (tab) select(tab);
    });
    list.addEventListener("keydown", (e) => {
      if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(e.key)) return;
      const tabs = [...list.querySelectorAll('[role="tab"]')];
      const i = tabs.indexOf(document.activeElement);
      if (i < 0) return;
      const j = e.key === "Home" ? 0 : e.key === "End" ? tabs.length - 1
        : (i + (e.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length;
      tabs[j].focus();
      select(tabs[j]);
      e.preventDefault();
    });
  }

  // restore the tabs this campaign had open (Runs always opens on the latest round)
  for (const pane of document.querySelectorAll(".pane")) {
    const name = pane.getAttribute("aria-label");
    if (name === "Runs") continue;
    const id = store.get(key(name));
    const tab = id && document.getElementById(id);
    if (tab && pane.contains(tab)) select(tab, false);
  }

  const bench = document.querySelector(".bench");
  for (const btn of document.querySelectorAll("[data-max]")) {
    btn.addEventListener("click", () => {
      const pane = btn.closest(".pane");
      const on = !pane.classList.contains("is-max");
      document.querySelectorAll(".pane.is-max").forEach((p) => p.classList.remove("is-max"));
      document.querySelectorAll("[data-max]").forEach((b) => b.setAttribute("aria-pressed", "false"));
      pane.classList.toggle("is-max", on);
      bench.classList.toggle("is-max", on);
      btn.setAttribute("aria-pressed", on);
      btn.title = on ? btn.dataset.titleRestore : btn.dataset.titleMax;
    });
  }

  document.querySelector("[data-goto]")?.addEventListener("change", (e) => {
    if (e.target.value) location.href = e.target.value;
  });

  // dialogs: [data-open="id"] opens one, [data-close] closes its own
  for (const opener of document.querySelectorAll("[data-open]")) {
    opener.addEventListener("click", () => {
      opener.closest("details")?.removeAttribute("open");
      document.getElementById(opener.dataset.open)?.showModal();
    });
  }
  for (const closer of document.querySelectorAll("dialog [data-close]")) {
    closer.addEventListener("click", () => closer.closest("dialog").close());
  }
  document.querySelector("dialog[data-open-now]")?.showModal();

  // the actions menu closes when clicking elsewhere
  document.addEventListener("click", (e) => {
    for (const menu of document.querySelectorAll("details.menu[open]")) {
      if (!menu.contains(e.target)) menu.removeAttribute("open");
    }
  });

  for (const input of document.querySelectorAll("input[data-autosubmit]")) {
    input.addEventListener("change", () => { if (input.files.length) input.form.requestSubmit(); });
  }

  document.addEventListener("submit", (e) => {
    const b = e.target.querySelector("button[data-busy]");
    if (b) { b.disabled = true; b.textContent = b.dataset.busy; }
  });

  // a well (or the best-run chip above the panes) jumps to its run's row in the Runs pane
  for (const well of document.querySelectorAll("[data-run]")) {
    well.addEventListener("click", (e) => {
      const tab = document.getElementById(`tab-runs-r${well.dataset.round}`);
      const row = document.getElementById(`row-${well.dataset.run}`);
      if (!tab || !row) return;
      e.preventDefault();
      select(tab, false);
      row.scrollIntoView({ block: "nearest" });
      row.classList.remove("is-flash");
      void row.offsetWidth;
      row.classList.add("is-flash");
      setTimeout(() => row.classList.remove("is-flash"), 1400);
    });
  }
})();
