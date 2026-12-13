document.documentElement.dataset.theme = READER_THEME;
document.documentElement.classList.toggle("paged-mode", READER_LAYOUT === "paged");
// An app is screens without the walk (artifact-ui.md, App): it shares screens' layout.
document.documentElement.classList.toggle("screens-mode", READER_LAYOUT === "screens" || READER_LAYOUT === "app");
document.documentElement.classList.toggle("app-mode", READER_LAYOUT === "app");
