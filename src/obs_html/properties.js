(() => {
    "use strict";
    const editors = root => [...(root.matches?.("[data-property-editor]") ? [root] : []),
        ...root.querySelectorAll("[data-property-editor]")];
    // The value each field was last given; another one is what a reader has typed since.
    const shown = new WeakMap();
    const typed = editor => editor === document.activeElement && shown.has(editor) && editor.value !== shown.get(editor);
    // Shows the note's value in each field of ``root``, but in none that a reader is typing in.
    const refresh = root => editors(root).filter(editor => !typed(editor)).forEach(editor => {
        const note = globalThis.obsArtifact.records.find(record => record.slug === editor.dataset.propertyNote);
        if (note && note.editableProperties?.[editor.dataset.propertyField]) {
            const value = note.frontmatter[editor.dataset.propertyField];
            if (shown.get(editor) !== value || editor.value !== value) editor.value = value;
            shown.set(editor, editor.value);
            if (editor.hasAttribute("data-property-single-line")) {
                editor.dataset.propertyOriginalDisplay = editor.value;
            }
        }
    });
    document.addEventListener("change", event => {
        const editor = event.target.closest?.("[data-property-editor]");
        if (!editor) return;
        if (editor.hasAttribute("data-property-single-line") &&
                editor.value === editor.dataset.propertyOriginalDisplay) return;
        try {
            globalThis.obsArtifact.commitProperty(editor.dataset.propertyNote, editor.dataset.propertyField, editor.value);
            shown.set(editor, editor.value);
            editor.setCustomValidity("");
        } catch (error) {
            editor.setCustomValidity(error.message);
            editor.reportValidity();
        }
    });
    // A value written elsewhere while a reader typed shows now, where they took back what they typed.
    document.addEventListener("focusout", event => {
        const editor = event.target;
        if (editor.matches?.("[data-property-editor]") && editor.value === shown.get(editor)) refresh(editor);
    });
    document.addEventListener("keydown", event => {
        if (event.target.matches?.("[data-property-editor]") && event.key === "Enter" && !event.shiftKey) {
            event.preventDefault();
            event.target.blur();
        }
    });
    document.addEventListener("obs-canonical-property-change", () => refresh(document));
    new MutationObserver(mutations => mutations.forEach(mutation => mutation.addedNodes.forEach(node => {
        if (node.nodeType === 1) refresh(node);
    }))).observe(document.body, {childList: true, subtree: true});
    refresh(document);
})();
