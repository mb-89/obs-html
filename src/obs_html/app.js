/* App (features.py, app; artifact-ui.md, App): an artifact that opens as an app shows its top-level
   chapters as tabs in the top band, after the breadcrumbs, as the WAI-ARIA APG tabs pattern has them:
   a tablist named Views, one tab per chapter, the open chapter the tab panel its selected tab labels.
   One tab stop; the arrow keys, Home and End move and select (automatic activation), as the tab
   control of a table's detail does (table.js), whose look the list reuses. A tab whose chapter and
   children all fall outside the filter is hidden. Show as pages takes the tabs away with app-mode
   (pages.js); screens.css lays the screen out, app.css takes the walk away. It ships with the feature
   screens, whose layout an app shares, and acts only in an artifact that opens as an app. */
(() => {
  const root = document.documentElement;
  // Screens ship this script too (features.py, screens): only an app has tabs.
  if (root.dataset.layout !== "app") return;
  const PANEL = "obs-app-view";
  let list, tabs = [];
  const active = () => document.querySelector("[data-active-chapter]");
  const open = tab => globalThis.obsArtifact.activateChapter(tab.slug);
  /** Each top-level chapter and the slugs it holds, its own and its children's, in the reading order. */
  const views = () => globalThis.obsArtifact.contentsChapters().reduce((found, chapter) => {
    if (chapter.depth === 0 || !found.length) found.push({slug: chapter.slug, title: chapter.title, holds: new Set()});
    found.at(-1).holds.add(chapter.slug);
    return found;
  }, []);
  const shown = () => tabs.filter(tab => !tab.button.hidden);
  const move = (tab, step) => {
    const visible = shown(), at = visible.indexOf(tab);
    const next = step === "first" ? visible[0] : step === "last" ? visible.at(-1)
      : visible[(at + step + visible.length) % visible.length];
    if (!next) return;
    open(next);
    next.button.focus();
  };
  const build = () => {
    list = document.createElement("div");
    list.className = "data-table-detail-tabs app-tabs";
    list.dataset.appTabs = "";
    list.setAttribute("role", "tablist");
    list.setAttribute("aria-label", "Views");
    tabs = views().map(view => {
      const button = document.createElement("button");
      button.type = "button";
      button.id = `obs-app-tab-${view.slug}`;
      button.textContent = button.title = view.title;
      button.setAttribute("role", "tab");
      button.setAttribute("aria-controls", PANEL);
      const tab = {...view, button};
      // Opening a chapter focuses its scroll box after a gesture (artifact.js); the tab keeps focus.
      button.addEventListener("click", () => { open(tab); button.focus(); });
      button.addEventListener("keydown", event => {
        const step = {ArrowRight: 1, ArrowLeft: -1, Home: "first", End: "last"}[event.key];
        if (step === undefined) return;
        event.preventDefault();  // Not the document's keys, nor a scroll of the band.
        move(tab, step);
      });
      return tab;
    });
    list.append(...tabs.map(tab => tab.button));
    document.querySelector("[data-top-band-path]").after(list);
  };
  const sync = () => {
    const app = root.classList.contains("app-mode"), panel = active();
    list.hidden = !app;
    const visible = new Set(globalThis.obsArtifact.navigationChapters().map(record => record.slug));
    const slug = panel.dataset.chapter;
    tabs.forEach(tab => {
      tab.button.hidden = ![...tab.holds].some(held => visible.has(held));
      const selected = tab.holds.has(slug);
      tab.button.setAttribute("aria-selected", String(selected));
      tab.button.tabIndex = selected ? 0 : -1;
    });
    const selected = tabs.find(tab => tab.holds.has(slug));
    // Where no tab is selected (Home under a filter that matches nothing), the first shown takes the stop.
    if (!selected && shown()[0]) shown()[0].button.tabIndex = 0;
    if (app && selected) {
      panel.id = PANEL;
      panel.setAttribute("role", "tabpanel");
      panel.setAttribute("aria-labelledby", selected.button.id);
      selected.button.scrollIntoView?.({block: "nearest", inline: "nearest"});
    } else if (panel.id === PANEL) {
      panel.removeAttribute("id");
      panel.removeAttribute("role");
      panel.removeAttribute("aria-labelledby");
    }
  };
  document.addEventListener("obs-html-interactive", () => { build(); sync(); });
  ["obs-chapter-change", "obs-artifact-filter", "obs-pages-layout"].forEach(type =>
    document.addEventListener(type, () => { if (list) sync(); }));
})();
