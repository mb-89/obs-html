(() => {
    "use strict";

    const island = document.querySelector("[data-comment-island]");
    const authorInput = document.querySelector("[data-comment-author]");
    const addButton = document.querySelector("[data-comment-add]");
    const saveButton = document.querySelector("[data-comment-save]");
    const loadButton = document.querySelector("[data-comment-load]");
    const copyButton = document.querySelector("[data-comment-copy]");
    const fileInput = document.querySelector("[data-comment-files]");
    const filterInput = document.querySelector("[data-comment-filter-input]");
    const filterState = document.querySelector("[data-comment-filter-state]");
    const kindSelect = document.querySelector("[data-comment-kind]");
    const reviewSummary = document.querySelector("[data-review-summary]");
    const list = document.querySelector("[data-comment-list]");
    const announcer = document.querySelector("[data-comment-announcer]");
    const saveGuidance = document.querySelector("[data-review-save-guidance]");
    const chapterBody = document.querySelector("[data-chapter-body]");
    const activeChapter = chapterBody?.closest("[data-active-chapter]");
    const chapterScroll = document.querySelector("[data-chapter-scroll]");
    if (!island || !authorInput || !addButton || !saveButton || !copyButton ||
            !loadButton || !fileInput || !filterInput || !filterState || !kindSelect || !reviewSummary ||
            !list || !saveGuidance || !chapterBody) {
        return;
    }

    const commentModel = globalThis.obsCommentModel;
    const reviewItemsCache = new Map();
    let activeFilter = globalThis.obsQuery.compile("");
    let activeReviewFilter = globalThis.obsQuery.compile("");
    let savedSnapshot = null;
    let savedArtifactSnapshot = null;
    let modelSnapshot;
    let modelSnapshotRevision = -1;
    let archiveSnapshot = "";
    let archiveSnapshotRevision = -1;

    const currentSnapshot = () => {
        const revision = globalThis.obsArtifact?.revision ?? 0;
        if (modelSnapshotRevision !== revision) {
            const artifact = globalThis.obsArtifact?.serializeModel
                ? JSON.parse(globalThis.obsArtifact.serializeModel()) : "";
            artifact.notes?.forEach((note) => delete note.frontmatterHtml);
            delete artifact.readerState;
            modelSnapshot = JSON.stringify(artifact);
            modelSnapshotRevision = revision;
        }
        return JSON.stringify(data) + modelSnapshot;
    };

    const isDirty = () => savedSnapshot !== null && currentSnapshot() !== savedSnapshot;
    const currentArtifactSnapshot = () => {
        const revision = globalThis.obsArtifact.revision;
        if (archiveSnapshotRevision !== revision) {
            archiveSnapshot = document.getElementById("obs-source-archive")?.textContent || "";
            archiveSnapshotRevision = revision;
        }
        // Reader state is never a change (artifact-ui.md "What counts as a change"): the saved
        // HTML still keeps it, but no reader action marks the HTML changed.
        return {semantic: currentSnapshot(), archive: archiveSnapshot};
    };
    const isArtifactDirty = () => {
        if (savedArtifactSnapshot === null) return false;
        const snapshot = currentArtifactSnapshot();
        return Object.keys(snapshot).some(key => snapshot[key] !== savedArtifactSnapshot[key]);
    };

    // Changed HTML is an information entry of the notice center; its details download the changed HTML.
    const artifactDownload = document.createElement("button");
    artifactDownload.type = "button";
    artifactDownload.dataset.artifactDownload = "";
    artifactDownload.textContent = "Download changed HTML";
    // A blocked download cannot be observed, so where the canary could not decide, the help names the remedy.
    const downloadHint = globalThis.obsCapabilities?.hint("downloads");
    if (downloadHint) artifactDownload.dataset.hoverHelp = downloadHint;
    const changedHtmlNotice = {
        id: "changed-html", severity: "information", title: "This HTML has changed",
        details: [
            "Comments or edits changed since this HTML was last saved. " +
                "Download the changed HTML to keep them; leaving the page asks first.",
            artifactDownload,
        ],
    };

    const updateSaveGuidance = () => {
        const dirty = isDirty();
        saveGuidance.dataset.dirty = String(dirty);
        saveGuidance.textContent = dirty
            ? "Unsaved review changes. Download HTML to keep review comments, decisions, and property edits before leaving."
            : "No unsaved review changes. Download HTML to keep review comments, decisions, and property edits.";
        const artifactDirty = isArtifactDirty();
        saveGuidance.dataset.artifactDirty = String(artifactDirty);
        if (artifactDirty) {
            if (!globalThis.obsNotices.has(changedHtmlNotice.id)) globalThis.obsNotices.post(changedHtmlNotice);
        } else globalThis.obsNotices.remove(changedHtmlNotice.id);
        document.dispatchEvent(new CustomEvent("obs-artifact-state-change", {
            detail: {dirty: artifactDirty},
        }));
    };

    window.addEventListener("beforeunload", (event) => {
        if (!isArtifactDirty()) return;
        event.preventDefault();
        event.returnValue = "";
    });

    // Ids are immutable and unique across every principal's overlay file (obs input-model, Overlay files).
    const freshId = (kind) => `${kind}-${globalThis.crypto?.randomUUID?.() ||
        `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`}`;
    const now = () => new Date().toISOString();

    const reportFailure = (message) => {
        announcer.textContent = message;
        announcer.classList.remove("visually-hidden");
        announcer.setAttribute("role", "alert");
        console.error(message);
    };
    let data;
    try {
        data = commentModel.fromCore(JSON.parse(island.textContent || "{}"));
    } catch (error) {
        reportFailure(`Comments could not be loaded: ${error.message}. The original review data was preserved.`);
        [addButton, saveButton, loadButton, copyButton].forEach((button) => { button.disabled = true; });
        return;
    }
    const artifactData = JSON.parse(document.querySelector("[data-artifact-data]").textContent);
    const rowRecords = artifactData.rowRecords || {};
    const recordRows = Object.fromEntries(Object.entries(rowRecords).map(([key, record]) => [record, key]));

    const authorKey = "obs-html-reviewer";
    authorInput.value = globalThis.obsStorage.read(authorKey, "reviewer") || "";
    authorInput.addEventListener("input", () => {
        globalThis.obsStorage.write(authorKey, authorInput.value, "reviewer");
    });
    authorInput.addEventListener("change", () => {
        renderComments();
        syncReviewFields();
        updateReviewSummary();
        updateReviewMode();
        refreshReviewFilter();
    });

    const escapeJson = (value) => JSON.stringify(value)
        .replaceAll("&", "\\u0026")
        .replaceAll("<", "\\u003c")
        .replaceAll(">", "\\u003e");

    const currentAuthor = () => authorInput.value.trim() || "Reviewer";
    // The island the reader saves: the core's format, under the reader's name, which the core's
    // import holds the reader's entries to.
    const exported = () => commentModel.toCore({...data, names: [currentAuthor()]});

    const persist = () => {
        island.textContent = escapeJson(exported());
        updateSaveGuidance();
    };

    const newComment = (fields) => ({
        id: freshId("comment"), author: currentAuthor(), created: now(), mediaType: "text/plain",
        text: "", state: "open", ...fields, replies: [],
    });
    // A comment's state is the core's (obs.comments.comment_state); only its author edits its body.
    const stateOf = (node) => commentModel.commentState(node, data.states);
    const ownComment = (node) => node.author === currentAuthor();

    const walk = (nodes, visit) => {
        nodes.forEach((node) => {
            visit(node);
            walk(node.replies, visit);
        });
    };

    const findNode = (id, nodes = data.annotations, parent = null) => {
        for (const node of nodes) {
            if (node.id === id) {
                return {node, nodes, parent};
            }
            const found = findNode(id, node.replies, node);
            if (found) {
                return found;
            }
        }
        return null;
    };

    // Where each target sits in the Document (artifact-ui.md "Comments bar"): its chapter's place in
    // the contents, then its block's in the chapter, read from the chapter's own HTML, so a target of
    // a chapter that is not open has a place too. A note outside the contents follows them.
    const placeCache = new Map();
    const chapterPlaces = (record) => {
        const cached = placeCache.get(record.slug);
        if (cached?.html === record.html) return cached;
        // An inert copy: a parsed document runs no script and loads nothing.
        const content = new DOMParser().parseFromString(
            `<!doctype html><html><body>${record.html || ""}`, "text/html").body;
        const blocks = new Map();
        const spans = [];
        const sections = [];
        let order = 0;
        let offset = 0;
        // Each top-level heading opens a section that runs to the next heading of its level or
        // higher; a block's sections are the open ones, outermost first.
        [...content.childNodes].forEach((child) => {
            const level = child.nodeType === Node.ELEMENT_NODE ? /^H([1-6])$/.exec(child.tagName)?.[1] : undefined;
            if (level) while (sections.length && sections.at(-1).level >= Number(level)) sections.pop();
            const place = {order: order++, sections: sections.map((section) => section.title)};
            const length = (child.textContent || "").length;
            spans.push({start: offset, end: offset + length, place});
            offset += length;
            if (child.nodeType !== Node.ELEMENT_NODE) return;
            [child, ...child.querySelectorAll("[data-node-id]")].forEach((element) => {
                if (element.dataset.nodeId && !blocks.has(element.dataset.nodeId)) {
                    blocks.set(element.dataset.nodeId, element === child ? place : {...place, order: order++});
                }
            });
            if (level) sections.push({level: Number(level), title: child.textContent.replace(/\s+/g, " ").trim()});
        });
        // The chapter's own title heading names no section of its own.
        const title = record.title;
        const own = (place) => ({...place, sections: place.sections[0] === title ? place.sections.slice(1) : place.sections});
        const places = {
            html: record.html,
            block: (node) => (blocks.has(node) ? own(blocks.get(node)) : null),
            at: (start) => {
                const span = spans.find((candidate) => start < candidate.end) || spans.at(-1);
                return span ? own(span.place) : null;
            },
        };
        placeCache.set(record.slug, places);
        return places;
    };
    // A note's record and its place in the Document: its place in the contents, else after them.
    const notePlace = (slug) => {
        const records = globalThis.obsArtifact?.records || [];
        const toc = artifactData.toc || [];
        const index = records.findIndex((record) => record.slug === slug);
        const inContents = toc.indexOf(slug);
        return {record: records[index], chapter: inContents >= 0 ? inContents : toc.length + Math.max(index, 0)};
    };
    const targetPlace = (target) => {
        const {record, chapter} = notePlace(target.chapter);
        const places = record ? chapterPlaces(record) : null;
        const node = keyedRow(target)?.table ?? target.node;
        const place = (node !== undefined && places?.block(node)) ||
            (Number.isInteger(target.start) && places?.at(target.start)) || {order: -1, sections: []};
        return {chapter, order: place.order, start: Number.isInteger(target.start) ? target.start : 0,
            path: [record?.title || target.chapter, ...place.sections]};
    };
    // Cards in document order: by chapter, block and text position; a note's front matter card
    // first, a block's metadata card before the comments on it, and comments on one place in the
    // order they were made in.
    const documentOrder = (cards) => cards
        .map((card, index) => ({...card, index}))
        .sort((first, second) => first.place.chapter - second.place.chapter ||
            first.place.order - second.place.order || first.place.start - second.place.start ||
            first.index - second.index);
    // A card's label is its path, `Chapter › Section › block`, the block named by its marked text.
    const targetLabel = (target) => {
        const quote = (target.quote || "").replace(/\s+/g, " ").trim();
        return [...targetPlace(target).path, ...(quote ? [quote] : [])].join(" › ");
    };

    // Metadata cards (artifact-ui.md, Comments bar): each note's front matter, with its Source file
    // row, and each block or section that sets a field (obs input-model#Block records), read-only.
    const metadataCards = () => {
        const records = globalThis.obsArtifact?.records || [];
        const bySlug = new Map(records.map((record) => [record.slug, record]));
        return [
            ...records.filter((record) => globalThis.obsArtifact.isDocument(record) &&
                (record.metadataEntries.length || globalThis.obsSourceFile?.value(record.slug)))
                .map((record) => ({id: `frontmatter:${record.slug}`, kind: "frontmatter", chapter: record.slug, record})),
            ...(artifactData.blocks || []).filter((block) => bySlug.has(block.block.chapter))
                .map((block) => ({id: block.key, kind: "block", chapter: block.block.chapter, block,
                    record: bySlug.get(block.block.chapter)})),
        ];
    };
    // A card's place and path: a front matter card stands first in its note, `Chapter › front matter`;
    // a block's card at its block, `Chapter › Section › kind`, a section's ending in its own title.
    const metadataPlace = (card) => {
        const {chapter} = notePlace(card.chapter);
        const title = card.record.title || card.chapter;
        if (card.kind === "frontmatter") return {chapter, order: -2, start: -1, path: [title, "front matter"]};
        const {node, kind, path} = card.block.block;
        const place = chapterPlaces(card.record).block(node);
        if (!place) return {chapter, order: -1, start: -1, path: path.split(" › ")};
        const own = kind === "section" ? path.split(" › ").at(-1) : kind;
        const chapterHeading = kind === "section" && own === title && !place.sections.length;
        return {chapter, order: place.order, start: -1, path: [title, ...place.sections, ...(chapterHeading ? [] : [own])]};
    };
    const valueText = (value) => Array.isArray(value) ? value.map(valueText).join(", ")
        : value !== null && typeof value === "object" ? JSON.stringify(value) : String(value);
    // What a field query reads of a card: its block's effective values, as the core's block record
    // holds them, or its note's front matter.
    const metadataRecord = (card, place) => {
        const values = card.kind === "frontmatter"
            ? (card.record.generated === "home" ? artifactData.document.metadata : card.record.frontmatter)
            : card.block.fields;
        const path = place.path.join(" › ");
        const shown = card.kind === "frontmatter" ? card.record.metadataEntries.map(([field, value]) => [field, value])
            : Object.entries(card.block.block.fields).map(([key, value]) => [key, value === null ? "unset" : valueText(value)]);
        return {
            frontmatter: values || {}, sourcePath: card.record.sourcePath,
            fields: {chapter: card.chapter, path, kind: card.kind === "frontmatter" ? "front matter" : card.block.block.kind},
            haystack: [path, ...shown.flat()].join("\n"), detail: "",
        };
    };
    // The element a block's card names: its block's, or a section's heading.
    const metadataElement = (card) => card.kind === "block"
        ? chapterBody.querySelector(`[data-node-id="${CSS.escape(card.block.block.node)}"]`) : null;
    // What a block's card highlights: its block, or a section's heading and its body, without the
    // review controls.
    const metadataRoots = (card) => {
        const element = metadataElement(card);
        if (!element) return [];
        const level = Number(/^H([1-6])$/.exec(element.tagName)?.[1]);
        if (!level) return [element];
        const roots = [element];
        const body = element.parentElement.matches(".collapsible-heading")
            ? element.parentElement.nextElementSibling : null;
        if (body?.matches("[data-heading-section]")) return [...roots, body];
        for (let next = element.nextElementSibling; next; next = next.nextElementSibling) {
            const other = Number(/^H([1-6])$/.exec(next.tagName)?.[1]);
            if (other && other <= level) break;
            roots.push(next);
        }
        return roots;
    };
    const metadataRanges = (card) => metadataRoots(card).flatMap((root) => {
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        const ranges = [];
        while (walker.nextNode()) {
            const text = walker.currentNode;
            if (!text.data.trim() || text.parentElement.closest(notCounted)) continue;
            const range = document.createRange();
            range.selectNodeContents(text);
            ranges.push(range);
        }
        return ranges;
    });
    const paintMetadata = (card) => {
        if (!globalThis.CSS?.highlights || typeof Highlight === "undefined") return;
        const ranges = card ? metadataRanges(card) : [];
        if (ranges.length) CSS.highlights.set("obs-metadata", new Highlight(...ranges));
        else CSS.highlights.delete("obs-metadata");
    };
    const navigateToMetadata = async (card) => {
        const opened = await globalThis.obsArtifact?.activateChapter(card.chapter);
        if (opened === false) return;
        await globalThis.obsArtifact?.whenChapterReady?.();
        requestAnimationFrame(() => {
            const element = metadataElement(card);
            if (element) {
                globalThis.obsPugh?.reveal(element);
                element.scrollIntoView({block: "center"});
            }
            paintMetadata(card);
            markOnScreen();
        });
    };
    const renderMetadataCard = (card, place) => {
        const wrapper = document.createElement("div");
        wrapper.className = "metadata-node";
        wrapper.dataset.metadataCard = card.id;
        wrapper.dataset.metadataKind = card.kind;
        const article = document.createElement("article");
        article.className = "comment-card metadata-card";
        const fields = document.createElement("div");
        fields.className = "comment-fields";
        const target = document.createElement("button");
        target.type = "button";
        target.className = "metadata-target";
        target.textContent = target.title = place.path.join(" › ");
        target.addEventListener("click", () => navigateToMetadata(card));
        addField(fields, "Target", target);
        if (card.kind === "frontmatter") {
            card.record.metadataEntries.forEach(([field, value]) => {
                const content = addField(fields, field, "");
                content.parentElement.dataset.metadataField = field;
                globalThis.obsArtifact.appendFieldValue(content, card.record, field, value);
            });
            const source = globalThis.obsSourceFile?.value(card.chapter);
            if (source) addField(fields, "Source file", source).parentElement.dataset.metadataSourceFile = "";
        } else {
            Object.entries(card.block.block.fields).forEach(([key, value]) => {
                const content = addField(fields, key, "");
                const row = content.parentElement;
                row.dataset.metadataField = key;
                if (value === null) {
                    const unset = document.createElement("em");
                    unset.className = "metadata-unset";
                    unset.textContent = "unset";
                    content.append(unset);
                } else content.append(valueText(value));
                if (!Object.hasOwn(card.block.inherited || {}, key)) return;
                // An override of a value from farther out: its section's, its container's or its note's.
                row.dataset.override = "";
                const override = document.createElement("span");
                override.className = "metadata-override";
                override.textContent = `overrides ${valueText(card.block.inherited[key])}`;
                content.append(" ", override);
            });
        }
        article.append(fields);
        wrapper.append(article);
        return wrapper;
    };

    // Scrolling marks the cards of what is on screen: a comment's marked text, a block, or for a front
    // matter card its open note.
    const cardTargets = new Map();
    let markFrame = 0;
    const markOnScreen = () => {
        markFrame = 0;
        const open = globalThis.obsArtifact?.isBarOpen?.("comments");
        const view = chapterScroll?.getBoundingClientRect();
        cardTargets.forEach(({chapter, rects}, element) => {
            const shown = open && view && chapter === activeChapter?.dataset.chapter && rects().some((rect) =>
                (rect.width || rect.height) && rect.bottom > view.top && rect.top < view.bottom);
            element.toggleAttribute("data-on-screen", Boolean(shown));
        });
    };
    const scheduleMark = () => {
        if (!markFrame) markFrame = requestAnimationFrame(markOnScreen);
    };

    const recordFor = (annotation) => {
        const authors = [];
        const statuses = [];
        const texts = [];
        const ids = [];
        walk([annotation], (node) => {
            authors.push(node.author);
            statuses.push(stateOf(node));
            texts.push(node.text);
            ids.push(node.id);
        });
        return {
            fields: {
                author: authors,
                status: statuses,
                chapter: annotation.target.chapter,
                quote: annotation.target.quote,
                text: texts,
                id: ids,
            },
            haystack: [annotation.target.chapter, annotation.target.quote, ...authors, ...texts].join("\n"),
            detail: [annotation.target.prefix, annotation.target.suffix].join("\n"),
        };
    };

    const addField = (container, key, value) => {
        const row = document.createElement("div");
        row.className = "comment-field";
        const label = document.createElement("span");
        label.className = "comment-key";
        label.textContent = key;
        const content = document.createElement("div");
        content.className = "comment-value";
        if (value instanceof Node) {
            content.append(value);
        } else {
            content.textContent = value;
        }
        row.append(label, content);
        container.append(row);
        return content;
    };

    // A keyed row's node is `<table id>:<record id>` (obs input-model, Keyed rows); the build gives
    // each data table its node id and each runtime row key its record (spec/input-model.md,
    // Comments and the core model).
    const keyedRow = (target) => {
        const [table, record] = (target.node || "").split(":");
        return record === undefined ? null : {table, key: recordRows[record]};
    };
    const tableElement = (node) => [...chapterBody.querySelectorAll("[data-data-table], [data-review-table]")]
        .find((element) => element.dataset.nodeId === node);

    const navigateTo = async (annotation) => {
        // part detail-comments {
        // A block of a note a Base table of the open chapter has a row for opens that row's details,
        // the first such table's in page order (input-model.md, Comments and the core model).
        if (annotation.target.chapter !== activeChapter?.dataset.chapter &&
                annotation.target.node !== undefined && !keyedRow(annotation.target)) {
            const reveal = {note: annotation.target.chapter, details: true};
            if ([...chapterBody.querySelectorAll("[data-data-table]:not([data-shared-copy] *)")].some((table) => {
                table.dispatchEvent(new CustomEvent("obs-table-reveal-row", {detail: reveal}));
                return reveal.revealed;
            })) {
                requestAnimationFrame(() => {
                    repaintHighlights();
                    rangeForTarget(annotation.target)?.startContainer.parentElement?.scrollIntoView({block: "center"});
                });
                return;
            }
        }
        // } part detail-comments
        const opened = await globalThis.obsArtifact?.activateChapter(annotation.target.chapter);
        if (opened === false) return;
        const keyed = keyedRow(annotation.target);
        if (keyed) {
            tableElement(keyed.table)?.dispatchEvent(new CustomEvent("obs-table-reveal-row", {
                detail: {
                    key: keyed.key, details: annotation.target.field !== undefined,
                    column: annotation.target.field,
                },
            }));
        }
        requestAnimationFrame(() => {
            repaintHighlights();
            // part pipe-table-rows-one-line {
            // A pipe table's row whose cut cell holds the comment's text opens first (generic-tables.md, Pipe tables).
            const opening = rangeForTarget(annotation.target);
            if (opening && globalThis.obsPipeTables?.reveal([opening.startContainer])) repaintHighlights();
            // } part pipe-table-rows-one-line
            const range = rangeForTarget(annotation.target);
            range?.startContainer.parentElement?.scrollIntoView({block: "center"});
        });
    };

    const renderNode = (node, annotation, depth = 0) => {
        const wrapper = document.createElement("div");
        wrapper.className = "comment-node";
        wrapper.style.setProperty("--comment-depth", String(depth));
        wrapper.dataset.commentId = node.id;

        const card = document.createElement("article");
        card.className = "comment-card";
        const fields = document.createElement("div");
        fields.className = "comment-fields";

        const targetButton = document.createElement("button");
        targetButton.type = "button";
        targetButton.className = "comment-target";
        const scope = annotation.batch ? `[Full ${annotation.batch.scope}] ` : "";
        targetButton.textContent = scope + targetLabel(annotation.target);
        targetButton.title = targetButton.textContent;
        targetButton.addEventListener("click", () => navigateTo(annotation));
        addField(fields, "Target", targetButton);
        addField(fields, "Author", node.author);
        addField(fields, "Status", stateOf(node));

        const editor = document.createElement("textarea");
        editor.className = "comment-text-editor";
        editor.rows = Math.max(2, node.text.split("\n").length);
        editor.value = node.text;
        editor.setAttribute("aria-label", "Comment text");
        editor.readOnly = !ownComment(node);
        editor.addEventListener("input", () => {
            node.text = editor.value;
            node.modified = now();
            persist();
        });
        addField(fields, "Text", editor);

        const actions = document.createElement("div");
        actions.className = "comment-card-actions";
        const reply = document.createElement("button");
        reply.type = "button";
        reply.textContent = "Reply";
        reply.addEventListener("click", () => {
            const created = newComment({});
            const {id} = created;
            node.replies.push(created);
            persist();
            renderComments();
            updateReviewMode();
            requestAnimationFrame(() => {
                list.querySelector(`[data-comment-id="${CSS.escape(id)}"] .comment-text-editor`)?.focus();
            });
        });
        actions.append(reply);

        const resolve = document.createElement("button");
        resolve.type = "button";
        resolve.textContent = stateOf(node) === "open" ? "Resolve" : "Reopen";
        // Any resolve or reopen, of the reader's own comment too, is the reader's own state entry.
        resolve.addEventListener("click", () => {
            data.states.push({id: freshId("state"), author: currentAuthor(), created: now(), target: node.id,
                state: stateOf(node) === "open" ? "resolved" : "open"});
            persist();
            renderComments();
            repaintHighlights();
        });
        actions.append(resolve);

        // Only the author deletes a comment: another's stays in its author's file, like its body.
        const remove = document.createElement("button");
        remove.type = "button";
        remove.textContent = "Delete";
        remove.addEventListener("click", () => {
            const found = findNode(node.id);
            if (!found) {
                return;
            }
            found.nodes.splice(found.nodes.indexOf(found.node), 1);
            const removed = new Set();
            walk([found.node], (deleted) => removed.add(deleted.id));
            data.states = data.states.filter((entry) => !removed.has(entry.target));
            persist();
            renderComments();
            updateReviewMode();
            repaintHighlights();
        });
        if (ownComment(node)) actions.append(remove);
        addField(fields, "Actions", actions);

        card.append(fields);
        wrapper.append(card);

        if (node.replies.length) {
            const children = document.createElement("div");
            children.className = "comment-children";
            node.replies.forEach((child) => children.append(renderNode(child, annotation, depth + 1)));
            wrapper.append(children);
        }
        return wrapper;
    };

    // The bar's cards: the comments and the metadata cards the kind filter shows and the query matches.
    const renderComments = () => {
        list.replaceChildren();
        cardTargets.clear();
        const kind = kindSelect.value;
        const visible = kind === "metadata" ? []
            : data.annotations.filter((annotation) => activeFilter.match(recordFor(annotation)));
        const metadata = metadataCards();
        const placed = kind === "comments" ? [] : metadata.map((card) => ({card, place: metadataPlace(card)}))
            .filter(({card, place}) => activeFilter.match(metadataRecord(card, place)));
        const counts = [
            ...(kind === "metadata" ? [] : [`${visible.length} of ${data.annotations.length} comments`]),
            ...(kind === "comments" ? [] : [`${placed.length} of ${metadata.length} metadata cards`]),
        ];
        filterState.textContent = counts.join(", ");
        documentOrder([
            ...visible.map((annotation) => ({annotation, place: targetPlace(annotation.target)})),
            ...placed,
        ]).forEach(({annotation, card, place}) => {
            const element = annotation ? renderNode(annotation, annotation) : renderMetadataCard(card, place);
            list.append(element);
            cardTargets.set(element, annotation
                ? {chapter: annotation.target.chapter, rects: () => [...(rangeForTarget(annotation.target)?.getClientRects() || [])]}
                : {chapter: card.chapter, rects: card.kind === "frontmatter"
                    ? () => [chapterScroll.getBoundingClientRect()]
                    : () => metadataRoots(card).flatMap((root) => [...root.getClientRects()])});
        });
        scheduleMark();
    };
    // The note's front matter card where the bar shows it, and the bar opened on it, the filters
    // cleared where they hide it: search reveals a match in a note's fields there (artifact.js).
    const frontmatterCard = (slug) => list.querySelector(`:scope > [data-metadata-card="${CSS.escape(`frontmatter:${slug}`)}"]`);
    const revealFrontmatter = (slug, field) => {
        globalThis.obsArtifact?.openBar?.("comments", "right");
        if (!frontmatterCard(slug)) {
            if (kindSelect.value === "comments") kindSelect.value = "all";
            filterInput.value = "";
            activeFilter = globalThis.obsQuery.compile("");
            renderComments();
        }
        const card = frontmatterCard(slug);
        const row = field === undefined ? null : [...(card?.querySelectorAll("[data-metadata-field]") || [])]
            .find((item) => item.dataset.metadataField.toLocaleLowerCase() === field.toLocaleLowerCase());
        (row || card)?.scrollIntoView({block: "nearest"});
        return card;
    };
    kindSelect.addEventListener("change", renderComments);

    filterInput.addEventListener("input", () => {
        try {
            activeFilter = globalThis.obsQuery.compile(filterInput.value);
            filterInput.removeAttribute("aria-invalid");
            delete filterInput.dataset.hoverHelp;
            renderComments();
        } catch (error) {
            filterInput.setAttribute("aria-invalid", "true");
            filterInput.dataset.hoverHelp = error instanceof Error ? error.message : String(error);
        }
    });

    // part detail-comments {
    // The note section of an expanded detail, outside every record-field panel, that shows a target
    // of another chapter, the first in page order; null for the open chapter's own targets
    // (input-model.md, Comments and the core model).
    const detailSection = (target) => target.chapter === activeChapter?.dataset.chapter ? null :
        [...chapterBody.querySelectorAll("tr[data-detail-owner] section[data-reference-note]")].find((section) =>
            section.dataset.referenceNote === target.chapter && !section.closest("[data-detail-column], [data-shared-copy]")) || null;
    // } part detail-comments
    // The keyed row, and the record field of its detail panel, an element is in; {} outside one.
    const tableScope = (element) => {
        const row = element?.closest("tr[data-row-key], tr[data-detail-owner]");
        const table = row?.closest("[data-data-table], [data-review-table]");
        const record = rowRecords[row?.dataset.rowKey || row?.dataset.detailOwner];
        if (!table?.dataset.nodeId || record === undefined) return {};
        const panel = element.closest("[data-detail-column]");
        return {
            node: `${table.dataset.nodeId}:${record}`,
            ...(row.dataset.detailOwner && panel && row.contains(panel) ? {field: panel.dataset.detailColumn} : {}),
        };
    };
    // The element whose text a target's positions count in: its node's, or the chapter's.
    const targetRoot = (target) => {
        // part detail-comments {
        const detail = detailSection(target);
        if (detail) return target.node === undefined || keyedRow(target) ? null
            : detail.querySelector(`[data-node-id="${CSS.escape(target.node)}"]`);
        // } part detail-comments
        if (target.node === undefined) return chapterBody;
        const keyed = keyedRow(target);
        if (!keyed) return chapterBody.querySelector(`[data-node-id="${CSS.escape(target.node)}"]`);
        const table = tableElement(keyed.table);
        const rows = table ? [...table.querySelectorAll(target.field === undefined ? "[data-row-key]" : "[data-detail-owner]")]
            .filter((element) => element.closest("[data-data-table], [data-review-table]") === table) : [];
        const row = rows.find((element) =>
            (target.field === undefined ? element.dataset.rowKey : element.dataset.detailOwner) === keyed.key);
        if (!row || target.field === undefined) return row;
        return [...row.querySelectorAll("[data-detail-column]")].find(panel =>
            panel.dataset.detailColumn === target.field && panel.closest("[data-detail-owner]") === row);
    };
    // The text a target's positions never count: the running page header and footer, and the review
    // gutter's controls, which the bar inserts only while it is open (spec/input-model.md, Comments
    // and the core model); nor the copies of the chapters that share the open one's sheet (pages.js).
    const notCounted = ".paper-header, .paper-footer, [data-review-gutter], [data-shared-copy]"/* part pipe-table-rows-one-line { */ +
        ", [data-pipe-row-toggle]"/* } part pipe-table-rows-one-line */;
    const canonicalText = (node) => {
        const copy = node.cloneNode(true);
        copy.querySelectorAll(notCounted).forEach((item) => item.remove());
        return copy.textContent || "";
    };
    const rangeText = (range) => canonicalText(range.cloneContents());
    // A target's positions count from the start of its root's text; a block's may run on past the
    // block into the text that follows it, a keyed row's stay inside the row.
    const marked = (chapter, root, range, onward = false) => {
        const before = range.cloneRange();
        before.selectNodeContents(root);
        before.setEnd(range.startContainer, range.startOffset);
        const start = rangeText(before).length;
        const quote = rangeText(range);
        const context = range.cloneRange();
        context.selectNodeContents(root);
        if (onward) context.setEnd(chapterBody, chapterBody.childNodes.length);
        // part detail-comments {
        // A block of a note's detail runs on only inside the note's section.
        if (onward?.nodeType === Node.ELEMENT_NODE) context.setEnd(onward, onward.childNodes.length);
        // } part detail-comments
        const complete = rangeText(context);
        return {
            chapter, quote,
            prefix: complete.slice(Math.max(0, start - 40), start),
            suffix: complete.slice(start + quote.length, start + quote.length + 40),
            start, end: start + quote.length,
        };
    };
    const blockAt = (node) => (node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement)
        ?.closest("[data-node-id]");
    const selectedTarget = () => {
        const selection = globalThis.getSelection();
        if (!selection || selection.rangeCount !== 1 || selection.isCollapsed) {
            return null;
        }
        const range = selection.getRangeAt(0);
        if (!chapterBody.contains(range.commonAncestorContainer)) {
            return null;
        }
        if (range.startContainer.parentElement?.closest("[data-shared-copy]") || !rangeText(range).trim()) {
            return null;
        }
        // part detail-comments {
        // A selection in a row's note detail, outside its record-field panels, targets the block of the
        // detail's note it starts in, under the note's chapter (input-model.md, Comments and the core model).
        const start = range.startContainer.nodeType === Node.ELEMENT_NODE
            ? range.startContainer : range.startContainer.parentElement;
        const row = start?.closest("tr[data-row-key], tr[data-detail-owner]");
        const panel = start?.closest("[data-detail-column]");
        if (row?.hasAttribute("data-detail-owner") && !(panel && row.contains(panel))) {
            const section = start.closest("section[data-reference-note]");
            const block = section && row.contains(section) ? blockAt(start) : null;
            return block && section.contains(block) && section.contains(range.endContainer)
                ? {...marked(section.dataset.referenceNote, block, range, section), node: block.dataset.nodeId} : null;
        }
        // } part detail-comments
        // A selection in a keyed row targets the row; any other targets the block it starts in.
        const table = tableScope(range.startContainer.parentElement);
        if (table.node) {
            const root = targetRoot(table);
            return root?.contains(range.endContainer)
                ? {...marked(activeChapter?.dataset.chapter || "", root, range), ...table} : null;
        }
        const block = blockAt(range.startContainer);
        if (!block || !chapterBody.contains(block)) return null;
        return {...marked(activeChapter?.dataset.chapter || "", block, range, true), node: block.dataset.nodeId};
    };

    const targetForElement = (element) => {
        const scope = tableScope(element);
        const node = scope.node ? scope : element.dataset.reviewItem ? {node: element.dataset.reviewItem} : {};
        const range = document.createRange();
        range.selectNodeContents(element);
        return {...marked(activeChapter?.dataset.chapter || "", targetRoot(node) || chapterBody, range), ...node};
    };

    const sectionForElement = (element) => {
        const heading = element?.closest("[data-heading-section]")?.previousElementSibling;
        return heading?.querySelector("[data-heading-toggle]")?.dataset.label ||
            heading?.textContent.trim() || "";
    };

    const markdownFence = (value) => {
        const longest = Math.max(0, ...[...value.matchAll(/`+/g)].map(([run]) => run.length));
        const fence = "`".repeat(Math.max(3, longest + 1));
        return `${fence}text\n${value}${value.endsWith("\n") ? "" : "\n"}${fence}`;
    };

    const chapterRecord = (slug) =>
        globalThis.obsArtifact?.records?.find((record) => record.slug === slug);

    const pageForTarget = (target) => {
        if (target.chapter !== activeChapter?.dataset.chapter/* part detail-comments { */ && !detailSection(target)/* } part detail-comments */ ||
                !document.documentElement.classList.contains("paged-mode")) return null;
        const range = rangeForTarget(target);
        if (!range || !target.quote || rangeText(range) !== target.quote) return null;
        // A range can start at the preceding text node's end, outside the marked item.
        let offset = 0;
        const node = textNodes(targetRoot(target)).find((candidate) => {
            offset += candidate.data.length;
            return target.start < offset;
        });
        const element = node?.parentElement;
        if (!element?.getClientRects().length ||
                ["hidden", "collapse"].includes(getComputedStyle(element).visibility)) return null;
        const sheet = element?.closest(".paper-sheet[data-page-chapter]");
        if (!sheet || sheet.dataset.pageChapter !== target.chapter/* part detail-comments { */ &&
                !(detailSection(target) && sheet.dataset.pageChapter === activeChapter?.dataset.chapter)/* } part detail-comments */) return null;
        const label = sheet.querySelector(".paper-page-number")?.textContent || "";
        return /^\s*Page (\d+) of \d+\s*$/.exec(label)?.[1] || null;
    };

    const tableColumnLabel = (target) => {
        const keyed = keyedRow(target);
        if (target.chapter !== activeChapter?.dataset.chapter || !keyed || !target.field) return "";
        return [...(tableElement(keyed.table)?.querySelectorAll("[data-column-key]") || [])]
            .find((element) => element.dataset.columnKey === target.field)?.textContent.trim() || "";
    };

    const anchorDescription = (target) => {
        if (keyedRow(target)) {
            const anchor = `keyed row "${target.node}"`;
            if (target.field === undefined) return anchor;
            const label = tableColumnLabel(target);
            return `${anchor}, expanded detail, subject column "${target.field}"${label ? ` (${label})` : ""}`;
        }
        const position = Number.isInteger(target.start) && Number.isInteger(target.end)
            ? `text positions ${target.start}-${target.end}` : "text positions unavailable";
        return `${target.node ? `review item "${target.node}"` : "chapter anchor"}, ${position}`;
    };

    // Whether a target marks its whole item, which the item's text in the open chapter shows.
    const wholeItem = (target) => {
        if (target.chapter !== activeChapter?.dataset.chapter/* part detail-comments { */ && !detailSection(target)/* } part detail-comments */ || target.node === undefined) return false;
        const root = targetRoot(target);
        return Boolean(root) && target.start === 0 && target.end === canonicalText(root).length;
    };

    const formatComments = () => {
        const artifact = JSON.parse(document.querySelector("[data-artifact-data]").textContent);
        const metadata = artifact.document?.metadata || {};
        const identity = [
            document.title,
            metadata.product?.name,
            metadata["document type"],
            metadata["document number"],
        ].filter(Boolean).join(" · ");
        const lines = [
            `# Comments — ${identity || "Untitled"}`,
            "",
            `Root comments: ${data.annotations.length}`,
        ];
        data.annotations.forEach((annotation, index) => {
            const target = annotation.target;
            const record = chapterRecord(target.chapter);
            const page = pageForTarget(target);
            const section = (() => {
                if (target.chapter !== activeChapter?.dataset.chapter/* part detail-comments { */ && !detailSection(target)/* } part detail-comments */) return "";
                const root = target.node === undefined ? null : targetRoot(target);
                const range = root ? null : rangeForTarget(target);
                const node = root || range?.startContainer;
                const element = node?.nodeType === Node.ELEMENT_NODE ? node : node?.parentElement;
                return sectionForElement(element);
            })();
            lines.push(
                "",
                `## Thread ${index + 1}`,
                `- Root comment: ${annotation.id}`,
                `- Chapter: ${record?.title || target.chapter} (${target.chapter})`,
                `- Section: ${section || "unavailable"}`,
                `- Page: ${page || "unavailable (target is not on a currently rendered page)"}`,
                `- Anchor: ${anchorDescription(target)}`,
                `- Marked context${wholeItem(target) ? " (whole-item context)" : ""}:`,
                "",
                markdownFence(target.quote || ""),
            );
            if (annotation.batch) {
                lines.push(
                    `- Batch scope: full ${annotation.batch.scope}`,
                    "- Affected review items:",
                    ...annotation.batch.items.map((item) =>
                        `  - ${item.chapter} ${item.node}`),
                );
            }
            const appendNode = (node, parentId, depth) => {
                lines.push(
                    "",
                    `### ${parentId ? `Reply ${node.id} to ${parentId} (depth ${depth})`
                        : `Root comment ${node.id}`}`,
                    `- Author: ${node.author}`,
                    `- Status: ${stateOf(node)}`,
                    "- Text:",
                    "",
                    markdownFence(node.text),
                );
                node.replies.forEach((reply) => appendNode(reply, node.id, depth + 1));
            };
            appendNode(annotation, "", 0);
        });
        return `${lines.join("\n")}\n`;
    };

    const showCopyFeedback = (message, isError = false) => {
        announcer.textContent = message;
        announcer.setAttribute("role", isError ? "alert" : "status");
        announcer.classList.remove("visually-hidden");
    };

    const copyComments = async () => {
        if (!data.annotations.length) {
            showCopyFeedback("There are no comments to copy.", true);
            return;
        }
        const clipboard = globalThis.navigator?.clipboard;
        const clipboardLimit = globalThis.obsCapabilities?.limit("clipboard");
        if (clipboardLimit?.refused) {
            showCopyFeedback(`Comments were not copied. ${globalThis.obsCapabilities.explain("clipboard")}`, true);
            return;
        }
        if (typeof clipboard?.writeText !== "function") {
            showCopyFeedback("Clipboard is unavailable; comments were not copied.", true);
            return;
        }
        let contents;
        try {
            contents = formatComments();
        } catch (error) {
            const detail = error instanceof Error ? error.message : String(error);
            showCopyFeedback(`Comments could not be prepared for copying: ${detail}`, true);
            console.error("Comments could not be prepared for copying.", error);
            return;
        }
        try {
            showCopyFeedback("Copying comments…");
            await clipboard.writeText(contents);
            showCopyFeedback("Comments copied to clipboard.");
        } catch (error) {
            const detail = error instanceof Error ? error.message : String(error);
            // Where the canary could not decide, a rejected write is the observed refusal.
            const reason = globalThis.obsCapabilities?.fail("clipboard",
                `navigator.clipboard.writeText rejected: ${detail}`);
            showCopyFeedback(`Comments could not be copied to clipboard: ${detail}${reason ? ` ${reason}` : ""}`, true);
            console.error("Comments could not be copied to clipboard.", error);
        }
    };

    const createAnnotation = (target, batch) => {
        const annotation = newComment({target, ...(batch ? {batch} : {})});
        const {id} = annotation;
        data.annotations.push(annotation);
        persist();
        renderComments();
        updateReviewMode();
        repaintHighlights();
        requestAnimationFrame(() => {
            list.querySelector(`[data-comment-id="${CSS.escape(id)}"] .comment-text-editor`)?.focus();
        });
    };

    let pendingTarget = null;

    const updateSelectedTarget = () => {
        pendingTarget = selectedTarget();
        addButton.disabled = !pendingTarget;
        addButton.title = pendingTarget ? "Add comment" : "Select chapter text to add a comment";
    };

    document.addEventListener("selectionchange", updateSelectedTarget);

    addButton.addEventListener("click", () => {
        if (!pendingTarget) return;
        const target = pendingTarget;
        pendingTarget = null;
        addButton.disabled = true;
        globalThis.getSelection()?.removeAllRanges();
        createAnnotation(target);
    });

    const textNodes = (root = chapterBody) => {
        const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
        const nodes = [];
        while (walker.nextNode()) {
            if (!walker.currentNode.parentElement.closest(notCounted)) {
                nodes.push(walker.currentNode);
            }
        }
        return nodes;
    };

    const rangeForTarget = (target) => {
        if (target.chapter !== activeChapter?.dataset.chapter/* part detail-comments { */ && !detailSection(target)/* } part detail-comments */ ||
                !Number.isInteger(target.start) || !Number.isInteger(target.end)) {
            return null;
        }
        const root = targetRoot(target);
        if (!root) return null;
        // A block's positions may run on past it; a keyed row's and the chapter's stay inside their root.
        const all = root === chapterBody || keyedRow(target) ? textNodes(root) : textNodes(/* part detail-comments { */detailSection(target) || /* } part detail-comments */chapterBody);
        const first = all.findIndex((node) => root.contains(node));
        const nodes = first < 0 ? [] : all.slice(first);
        const span = commentModel.anchorSpan(nodes.map((node) => node.data).join(""), target, reviewGutterText());
        const points = commentModel.rangePoints(nodes.map((node) => node.data.length), span.start, span.end);
        if (!points) return null;
        const range = document.createRange();
        range.setStart(nodes[points.start.index], points.start.offset);
        range.setEnd(nodes[points.end.index], points.end.offset);
        return range;
    };

    const reviewElements = (root) => [...root.querySelectorAll("p, li, tr, pre, figure")]
        .filter((element) => {
            if (element.closest(".data-table-detail-row")) return false;
            // A figure is one review item, whatever it draws inside it (a decision figure's rows and lists),
            // and so are a decision figure's details, which the figure draws beside it (render.py, decision tabs).
            if (element.closest("[data-pugh-details]")) return false;
            if (element.matches("tr")) return !element.closest("thead, figure") &&
                (!element.closest("[data-data-table], [data-review-table]") || element.hasAttribute("data-row-key"));
            if (element.closest("tr")) return false;
            if (element.matches("li")) return !element.closest("figure");
            if (element.matches("figure")) return !element.closest("li");
            if (element.matches("p[data-figure-caption-review]")) return !element.closest("li");
            return !element.closest("li, figure");
        });

    // An item's review id is its block's core id (data-node-id), or its keyed row's; an element
    // without one, such as a data table's status paragraph, is no item.
    const reviewId = (element) => {
        const table = element.closest("[data-data-table], [data-review-table]");
        if (!element.matches("tr[data-row-key]") || !table) return element.dataset.nodeId || null;
        const record = rowRecords[element.dataset.rowKey];
        return table.dataset.nodeId && record !== undefined ? `${table.dataset.nodeId}:${record}` : null;
    };
    const identifiedReviewElements = (root) => reviewElements(root)
        .map((element) => ({element, id: reviewId(element)})).filter((item) => item.id !== null);
    const reviewItems = () => chapterBody.dataset.generatedView
        ? []
        : identifiedReviewElements(chapterBody);

    const itemTarget = (chapter, item) => ({chapter, node: item});
    const reviewDecision = (chapter, item, reviewer) => data.decisions.find((decision) =>
        decision.reviewer === reviewer && commentModel.sameTarget(decision.target, itemTarget(chapter, item)));

    const aggregateState = (chapter, item) => commentModel.reviewState(data.decisions, itemTarget(chapter, item));
    const reviewerState = (chapter, item) =>
        commentModel.reviewState(data.decisions, itemTarget(chapter, item), currentAuthor());

    const refreshReviewFilter = () => {
        if (activeReviewFilter.fields.includes("review")) globalThis.obsFilter?.refresh();
    };

    const nodeCount = (node) => 1 + node.replies.reduce(
        (total, reply) => total + nodeCount(reply),
        0,
    );

    // A comment intersects an item when it targets the item, or a block inside it, or marks
    // chapter text that overlaps the item's.
    const commentCountForItem = (element, chapter, item) => {
        const associated = data.annotations.reduce((total, annotation) =>
            total + (annotation.batch?.items.some((identity) =>
                identity.chapter === chapter && identity.node === item) ? nodeCount(annotation) : 0), 0);
        const inChapter = data.annotations.filter((annotation) =>
            !annotation.batch && annotation.target.chapter === chapter);
        let extent = null;
        // part detail-comments {
        // A keyed row counts the comments on blocks of its note where that note is another chapter.
        const note = element.dataset.rowNote;
        const onNote = note && note !== chapter ? data.annotations.filter((annotation) => !annotation.batch &&
            annotation.target.chapter === note && annotation.target.node !== undefined && !keyedRow(annotation.target))
            .reduce((total, annotation) => total + nodeCount(annotation), 0) : 0;
        // } part detail-comments
        return associated + /* part detail-comments { */onNote + /* } part detail-comments */inChapter.reduce((total, annotation) => {
            const target = annotation.target;
            let intersects = false;
            if (target.node !== undefined) {
                intersects = target.node === item || (!keyedRow(target) &&
                    Boolean(element.querySelector(`[data-node-id="${CSS.escape(target.node)}"]`)));
            } else if (Number.isInteger(target.start) && Number.isInteger(target.end)) {
                const range = document.createRange();
                range.selectNodeContents(element);
                extent ||= marked(chapter, chapterBody, range);
                intersects = target.start < extent.end && target.end > extent.start;
            }
            return total + (intersects ? nodeCount(annotation) : 0);
        }, 0);
    };

    const decide = (chapter, item, reviewer, state) => ({
        id: freshId("decision"), reviewer, created: now(), target: itemTarget(chapter, item), state,
    });

    // Changing a decision replaces the reviewer's own one; deciding the same again withdraws it
    // (obs input-model, Review semantics).
    const setReviewDecision = (chapter, item, requestedState, target) => {
        const reviewer = currentAuthor();
        const known = reviewDecision(chapter, item, reviewer);
        const removing = known?.state === requestedState;
        if (known) data.decisions.splice(data.decisions.indexOf(known), 1);
        if (!removing) data.decisions.push(decide(chapter, item, reviewer, requestedState));
        persist();
        syncReviewFields();
        updateReviewSummary();
        updateReviewMode();
        refreshReviewFilter();
        if (requestedState === "rejected" && !removing) createAnnotation(target);
    };

    const reviewButton = (kind, label) => {
        const button = document.createElement("button");
        button.type = "button";
        button.className = `review-action review-action--${kind}`;
        globalThis.obsAssets.append(button, kind === "comment" ? "comments" : kind);
        button.setAttribute("aria-label", label);
        button.title = label;
        return button;
    };

    // The text one review gutter shows, which a copy saved by release 3.9.0 or earlier counted.
    let gutterText = null;
    const reviewGutterText = () => gutterText ??=
        ["accept", "reject", "comment"].map((kind) => reviewButton(kind, "").textContent).join("");

    const reviewItemsForRecord = (record) => {
        const isDocument = globalThis.obsArtifact.isDocument(record);
        const cached = reviewItemsCache.get(record.slug);
        if (cached && cached.html === record.html && cached.isDocument === isDocument) return cached.items;
        if (!isDocument || (!record.html.trim() && !record.tables?.length)) {
            reviewItemsCache.set(record.slug, {html: record.html, isDocument, items: []});
            return [];
        }
        const root = document.createElement("div");
        globalThis.obsArtifact.renderStatic(record.slug, root, false);
        const identities = new Map(identifiedReviewElements(root).map((item) => [item.element, item.id]));
        const items = [];
        let headings = [];
        let headingIndex = 0;
        root.querySelectorAll("h1, h2, h3, h4, h5, h6, p, li, tr, pre, figure").forEach((element) => {
            if (/^H[1-6]$/.test(element.tagName)/* part shown-copy { */ && !element.closest("div.embed")/* } part shown-copy */) {
                const level = Number(element.tagName.slice(1));
                headings = headings.filter((heading) => heading.level < level);
                headings.push({key: `heading-${headingIndex++}`, level});
            }
            if (identities.has(element)) items.push({
                chapter: record.slug, id: identities.get(element),
                sections: headings.map((heading) => heading.key),
                scope: headings.at(-1)?.level === 1 ? "chapter" : "section",
            });
        });
        reviewItemsCache.set(record.slug, {html: record.html, isDocument, items});
        return items;
    };

    const chapterSlugs = new Set(JSON.parse(
        document.querySelector("[data-artifact-data]").textContent,
    ).toc);
    const allReviewItems = () => globalThis.obsArtifact.records
        .filter((record) => chapterSlugs.has(record.slug)).flatMap(reviewItemsForRecord);

    const setBatchDecision = (chapter, item, state, target, documentScope) => {
        const chapterItems = reviewItemsForRecord(
            globalThis.obsArtifact.records.find((record) => record.slug === chapter),
        );
        const anchor = chapterItems.find((candidate) => candidate.id === item);
        if (!anchor) throw new Error("The review item is not in the canonical chapter.");
        const scope = documentScope ? "document" : anchor.scope;
        const section = anchor.sections.at(-1);
        const candidates = documentScope ? allReviewItems() : chapterItems.filter((candidate) =>
            scope === "chapter" || (section ? candidate.sections.includes(section) : !candidate.sections.length));
        const affected = candidates.filter((candidate) =>
            reviewerState(candidate.chapter, candidate.id) === "waiting");
        if (!affected.length) return;
        const reviewer = currentAuthor();
        const items = affected.map((candidate) => itemTarget(candidate.chapter, candidate.id));
        affected.forEach((candidate) => data.decisions.push(decide(candidate.chapter, candidate.id, reviewer, state)));
        persist();
        syncReviewFields();
        updateReviewSummary();
        updateReviewMode();
        refreshReviewFilter();
        if (state === "rejected") createAnnotation(target, {scope, items});
    };

    const syncReviewFields = () => {
        globalThis.obsArtifact.records.forEach((record) => {
            const states = [...new Set(reviewItemsForRecord(record).map((item) =>
                reviewerState(item.chapter, item.id)
            ))];
            record.fields.review = states;
            record.filterAttributes.review = states;
        });
    };

    const updateReviewSummary = () => {
        const counts = {accepted: 0, rejected: 0, waiting: 0};
        allReviewItems().forEach((item) => {
            counts[reviewerState(item.chapter, item.id)] += 1;
        });
        Object.entries(counts).forEach(([state, count]) => {
            reviewSummary.querySelector(
                `[data-review-summary-state="${state}"] [data-review-summary-count]`
            ).textContent = count;
        });
    };

    const applyReviewFilter = (items) => {
        chapterBody.querySelectorAll("[data-review-filter-hidden]").forEach((element) => {
            element.hidden = false;
            element.removeAttribute("data-review-filter-hidden");
        });
        if (!activeReviewFilter.fields.includes("review")) return;
        const chapter = activeChapter?.dataset.chapter;
        const record = globalThis.obsArtifact.records.find((candidate) => candidate.slug === chapter);
        if (!record) return;
        items.forEach((item) => {
            const state = reviewerState(chapter, item.id);
            const matches = activeReviewFilter.match({
                ...record,
                fields: {...record.fields, review: state},
            });
            if (!matches) {
                item.element.hidden = true;
                item.element.dataset.reviewFilterHidden = "";
                const details = item.element.nextElementSibling;
                if (details?.hasAttribute("data-detail-owner") &&
                        details.dataset.detailOwner === item.element.dataset.rowKey) {
                    details.hidden = true;
                    details.dataset.reviewFilterHidden = "";
                }
            }
        });
    };

    const positionReviewRails = () => {
        chapterBody.querySelectorAll("[data-review-item]").forEach((element) => {
            if (!element.getClientRects().length) return;
            const sheet = element.closest(".paper-sheet");
            const origin = sheet || chapterBody;
            const left = origin.getBoundingClientRect().left;
            const itemLeft = (element.matches("tr") ? element.firstElementChild : element)
                .getBoundingClientRect().left;
            const gap = parseFloat(getComputedStyle(document.documentElement).fontSize) / 2;
            const inset = sheet ? 0 : parseFloat(getComputedStyle(chapterBody).paddingLeft);
            element.style.setProperty("--review-rail-offset", `${left + inset - gap - itemLeft}px`);
        });
    };

    const updateReviewMode = () => {
        const commentsBar = list.closest("[data-bar]");
        const isOpen = commentsBar && !commentsBar.hidden && Boolean(commentsBar.dataset.dock);
        chapterBody.classList.toggle("review-mode", Boolean(isOpen));
        chapterBody.querySelectorAll("[data-review-gutter]").forEach((gutter) => gutter.remove());
        chapterBody.querySelectorAll("[data-review-item]").forEach((item) => {
            item.removeAttribute("data-review-item");
            item.removeAttribute("data-review-state");
            item.style.removeProperty("--review-rail-offset");
        });

        const items = reviewItems();
        applyReviewFilter(items);
        if (!isOpen) return;
        const reviewer = currentAuthor();
        items.forEach((item) => {
            const chapter = activeChapter?.dataset.chapter || "";
            const current = reviewDecision(chapter, item.id, reviewer)?.state || "waiting";
            const state = aggregateState(chapter, item.id);
            item.element.dataset.reviewItem = item.id;
            item.element.dataset.reviewState = state;
            const gutter = document.createElement("span");
            gutter.className = "review-gutter";
            gutter.dataset.reviewGutter = "";
            gutter.setAttribute("aria-label", `Review item: ${state}`);

            const modifiers = "; Shift-click: waiting items in section/chapter; Ctrl+Shift-click: all waiting items";
            const decide = (state, event) => {
                if (event.shiftKey && event.detail !== 0) {
                    setBatchDecision(chapter, item.id, state, targetForElement(item.element), event.ctrlKey);
                } else {
                    setReviewDecision(chapter, item.id, state,
                        state === "rejected" ? targetForElement(item.element) : null);
                }
            };
            const accept = reviewButton("accept", "Accept item" + modifiers);
            accept.setAttribute("aria-pressed", String(current === "accepted"));
            accept.addEventListener("click", (event) => decide("accepted", event));

            const reject = reviewButton("reject", "Reject item" + modifiers);
            reject.setAttribute("aria-pressed", String(current === "rejected"));
            reject.addEventListener("click", (event) => decide("rejected", event));

            const count = commentCountForItem(item.element, chapter, item.id);
            const comment = reviewButton("comment", `Add comment; ${count} comments`);
            comment.dataset.count = String(count);
            comment.addEventListener("click", () => createAnnotation(targetForElement(item.element)));

            gutter.append(accept, reject, comment);
            if (item.element.matches("tr")) {
                item.element.firstElementChild.prepend(gutter);
                const details = item.element.nextElementSibling;
                if (details?.hasAttribute("data-detail-owner") &&
                        details.dataset.detailOwner === item.element.dataset.rowKey) {
                    details.dataset.reviewOwnerState = state;
                }
            } else item.element.prepend(gutter);
        });
        positionReviewRails();
    };

    const hasOpenComment = (node) =>
        stateOf(node) === "open" || node.replies.some(hasOpenComment);

    const setHoveredAnnotation = (annotation) => {
        chapterBody.classList.toggle("comment-highlight-hover", Boolean(annotation));
        if (!globalThis.CSS?.highlights || typeof Highlight === "undefined") return;
        if (!annotation) {
            CSS.highlights.delete("obs-comments-hover");
            return;
        }
        const range = rangeForTarget(annotation.target);
        if (range) CSS.highlights.set("obs-comments-hover", new Highlight(range));
    };

    const annotationAtPoint = (event) => data.annotations.find((annotation) => {
        if (!hasOpenComment(annotation) ||
                annotation.target.chapter !== activeChapter?.dataset.chapter/* part detail-comments { */ &&
                !detailSection(annotation.target)/* } part detail-comments */) {
            return false;
        }
        const range = rangeForTarget(annotation.target);
        return range && [...range.getClientRects()].some((rect) =>
            event.clientX >= rect.left && event.clientX <= rect.right &&
            event.clientY >= rect.top && event.clientY <= rect.bottom
        );
    });

    const repaintHighlights = () => {
        if (!globalThis.CSS?.highlights || typeof Highlight === "undefined") {
            return;
        }
        setHoveredAnnotation(null);
        const ranges = data.annotations
            .filter(hasOpenComment)
            .map((annotation) => rangeForTarget(annotation.target))
            .filter(Boolean);
        CSS.highlights.set("obs-comments", new Highlight(...ranges));
    };

    const reviewedFilename = () => {
        const stem = document.title.trim().replace(/[<>:"/\\|?*]+/g, "-") || "document";
        return `${stem}-reviewed.html`;
    };

    const captureReviewedCopy = () => {
        // Restored obs-asset: references are fetched in a live-document clone, so clone into an inert one.
        const inert = document.implementation?.createHTMLDocument?.("");
        const clone = inert ? inert.importNode(document.documentElement, true)
            : document.documentElement.cloneNode(true);
        globalThis.obsPayload?.restore(clone);
        globalThis.obsAssets?.restore(clone);
        clone.querySelectorAll("[data-transient-view]").forEach((view) => view.remove());
        clone.querySelectorAll("dialog.figure-overlay").forEach((view) => view.remove());
        clone.classList.remove("paged-mode", "screens-mode", "preparing-print");
        const active = clone.querySelector("[data-active-chapter]");
        if (active) active.hidden = false;
        const clonedIsland = clone.querySelector("[data-comment-island]");
        clonedIsland.textContent = escapeJson(exported());
        const artifactIsland = clone.querySelector("[data-artifact-data]");
        const model = globalThis.obsArtifact?.serializeModel?.() || artifactIsland.textContent;
        globalThis.obsRunningHeader.snapshot(clone, JSON.parse(model).document.metadataHtml);
        // part style-copy {
        // A saved copy holds the start theme, never the reader's choice (artifact-ui.md, Styling).
        clone.dataset.style = JSON.parse(model).reading.style;
        // } part style-copy
        clone.querySelectorAll("[data-review-gutter]").forEach((gutter) => gutter.remove());
        clone.querySelectorAll("[data-review-item]").forEach((item) => {
            item.removeAttribute("data-review-item");
            item.removeAttribute("data-review-state");
            item.style.removeProperty("--review-rail-offset");
        });
        clone.querySelector("[data-chapter-body]")?.classList.remove("review-mode");
        clone.querySelectorAll("[data-transient-content]").forEach((view) => view.replaceChildren());
        clone.querySelectorAll("[data-bar]").forEach((bar) => {
            bar.hidden = true;
            delete bar.dataset.dock;
            clone.querySelector("[data-bar-parking]")?.append(bar);
        });
        clone.querySelectorAll("[data-dock-bar]").forEach((button) =>
            button.setAttribute("aria-pressed", "false"));
        clone.querySelectorAll("[data-bar-resize]").forEach((separator) => separator.remove());
        globalThis.obsArtifactTransport.restoreScripts(clone);
        delete clone.dataset.artifactStatus;
        return {
            clone, model, savedState: currentSnapshot(),
            savedArtifactState: currentArtifactSnapshot(),
            contentBaseline: globalThis.obsArtifact.contentBaseline?.(),
        };
    };

    const reviewedHtml = async (snapshot) => {
        await globalThis.obsHtmlReady;
        await globalThis.obsArtifact.whenChapterReady?.();
        snapshot ||= captureReviewedCopy();
        await globalThis.obsArtifactTransport.writeIsland(
            snapshot.clone.querySelector("[data-artifact-data]"), snapshot.model,
        );
        return `<!doctype html>\n${snapshot.clone.outerHTML}`;
    };

    const saveReviewedCopy = async () => {
        try {
            // Invoke the picker before cloning/compression can consume activation.
            // In Claude's artifact viewer the file offers save through the viewer (file-offers.js).
            const picker = globalThis.showSaveFilePicker && !globalThis.obsFileOffers?.claude
                ? globalThis.showSaveFilePicker({
                    suggestedName: reviewedFilename(),
                    types: [{description: "HTML file", accept: {"text/html": [".html"]}}],
                }).then(handle => ({handle}), error => ({error}))
                : null;
            await globalThis.obsHtmlReady;
            await globalThis.obsArtifact.whenChapterReady?.();
            const snapshot = captureReviewedCopy();
            const picked = picker ? await picker : null;
            let fileError = picked?.error;
            if (fileError?.name === "AbortError") throw fileError;
            const contents = await reviewedHtml(snapshot);
            if (picked?.handle) {
                try {
                    const writable = await picked.handle.createWritable();
                    await writable.write(contents);
                    await writable.close();
                    savedSnapshot = snapshot.savedState;
                    savedArtifactSnapshot = snapshot.savedArtifactState;
                    globalThis.obsArtifact.adoptContentBaseline?.(snapshot.contentBaseline);
                    updateSaveGuidance();
                    announcer.textContent = "HTML saved.";
                    return;
                } catch (error) {
                    if (error?.name === "AbortError") throw error;
                    fileError = error;
                }
            }
            const offer = await globalThis.obsFileOffers.save({filename: reviewedFilename(), data: contents,
                type: "text/html"});
            const failed = fileError ? `File save failed: ${fileError.message}. ` : "";
            announcer.textContent = !offer.saved ? failed + offer.message
                : globalThis.obsFileOffers.claude
                    ? `${failed}${offer.message} It cannot confirm it was saved; unsaved changes remain.`
                    : `${failed}Download started. The browser cannot confirm it was saved; unsaved changes remain.` +
                        (offer.message ? ` ${offer.message}` : "");
        } catch (error) {
            if (error?.name === "AbortError") return;
            announcer.textContent = `HTML could not be saved: ${error.message}`;
        }
    };

    // A value as text that does not depend on its keys' order.
    const stable = (value) => JSON.stringify(value, (_key, item) => item && typeof item === "object" &&
        !Array.isArray(item) ? Object.fromEntries(Object.entries(item).sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0)))
        : item);

    // Returned copies merge by immutable id, like the core's union: a known id with the same payload
    // is one entry, one with another payload rejects the file; a reviewer's later decision on a
    // target replaces the earlier one.
    const byId = (current, imported, kind) => {
        const entries = new Map(current.map((entry) => [entry.id, entry]));
        imported.forEach((entry) => {
            const known = entries.get(entry.id);
            if (known && stable(known) !== stable(entry)) throw new Error(`The ${kind} ${entry.id} differs.`);
            entries.set(entry.id, entry);
        });
        return [...entries.values()];
    };
    const merged = (current, imported) => {
        const comments = byId(current.comments, imported.comments, "comment");
        const states = byId(current.states, imported.states, "state entry");
        const decisions = new Map(current.decisions.map((decision) => [decision.id, decision]));
        imported.decisions.forEach((decision) => {
            const known = decisions.get(decision.id);
            if (known && stable(known) !== stable(decision)) throw new Error(`The decision ${decision.id} differs.`);
            const earlier = [...decisions.values()].find((candidate) => candidate.id !== decision.id &&
                candidate.reviewer === decision.reviewer && commentModel.sameTarget(candidate.target, decision.target));
            if (earlier && Date.parse(earlier.created) > Date.parse(decision.created)) return;
            if (earlier) decisions.delete(earlier.id);
            decisions.set(decision.id, decision);
        });
        return {...current, comments, decisions: [...decisions.values()], states};
    };

    const importFiles = async (files) => {
        let core = commentModel.toCore(data);
        const before = core.comments.length;
        let rejected = 0;
        for (const file of files) {
            try {
                const documentCopy = new DOMParser().parseFromString(await file.text(), "text/html");
                const islands = documentCopy.querySelectorAll("#obs-comments[data-comment-island]");
                if (islands.length !== 1) {
                    throw new Error("Expected one comment island.");
                }
                const imported = commentModel.toCore(commentModel.fromCore(JSON.parse(islands[0].textContent || "{}")));
                core = commentModel.toCore(commentModel.fromCore(merged(core, imported)));
            } catch (_error) {
                rejected += 1;
            }
        }
        const added = core.comments.length - before;
        Object.assign(data, commentModel.fromCore(core));
        persist();
        renderComments();
        syncReviewFields();
        updateReviewSummary();
        updateReviewMode();
        repaintHighlights();
        globalThis.obsFilter?.refresh();
        announcer.textContent = `${added} comments loaded${rejected ? `; ${rejected} files rejected` : ""}.`;
    };

    saveButton.addEventListener("click", saveReviewedCopy);
    artifactDownload.addEventListener("click", saveReviewedCopy);
    loadButton.addEventListener("click", () => fileInput.click());
    copyButton.addEventListener("click", copyComments);
    fileInput.addEventListener("change", async () => {
        await importFiles([...fileInput.files]);
        fileInput.value = "";
    });

    chapterBody.addEventListener("mousemove", (event) => {
        setHoveredAnnotation(annotationAtPoint(event));
    });

    chapterBody.addEventListener("mouseleave", () => setHoveredAnnotation(null));

    document.addEventListener("obs-bar-change", (event) => {
        if (event.detail?.bar === "comments") updateReviewMode();
        requestAnimationFrame(positionReviewRails);
        scheduleMark();
    });
    chapterScroll?.addEventListener("scroll", scheduleMark, {passive: true});
    const reviewLayout = new ResizeObserver(() => requestAnimationFrame(positionReviewRails));
    reviewLayout.observe(chapterBody);
    window.addEventListener("resize", positionReviewRails);
    window.addEventListener("resize", scheduleMark);

    // A press that opens a neighbour on the sheet marks its text or acts on it first: the review controls would
    // come between the press and what it is meant for (artifact-ui.md, Short chapters share a page).
    let pressed = false;
    document.addEventListener("pointerdown", () => { pressed = true; }, true);
    ["pointerup", "pointercancel"].forEach((type) =>
        document.addEventListener(type, () => { pressed = false; }, true));
    const showReview = () => {
        updateReviewMode();
        repaintHighlights();
        paintMetadata(null);
        scheduleMark();
    };
    document.addEventListener("obs-chapter-change", ({detail}) => {
        if (!detail?.adopted || !pressed) {
            showReview();
            return;
        }
        const released = () => {
            ["pointerup", "pointercancel"].forEach((type) => document.removeEventListener(type, released, true));
            requestAnimationFrame(showReview);
        };
        ["pointerup", "pointercancel"].forEach((type) => document.addEventListener(type, released, true));
    });
    document.addEventListener("obs-chapter-content-ready", () => {
        updateReviewMode();
        repaintHighlights();
        scheduleMark();
    });
    // part live-source {
    // A live table's rows change its review items as a new query does (generic-tables.md, Projection).
    let tableRowsChange;
    // } part live-source
    document.addEventListener("obs-table-definition-change", /* part live-source { */tableRowsChange = /* } part live-source */(event) => {
        globalThis.obsArtifact.records.forEach((record) => {
            if (record.tables?.some((table) => table.key === event.detail?.key)) {
                reviewItemsCache.delete(record.slug);
            }
        });
        syncReviewFields();
        updateReviewSummary();
        updateReviewMode();
        globalThis.obsFilter?.refresh();
    });
    // part live-source {
    document.addEventListener("obs-table-rows-change", tableRowsChange);
    // } part live-source
    document.addEventListener("obs-pages-layout", (event) => {
        if (["table-change", "row-details"].includes(event.detail?.reason)) return;
        updateReviewMode();
        repaintHighlights();
        updateSelectedTarget();
    });
    document.addEventListener("obs-table-change", (event) => {
        if (!chapterBody.contains(event.target)) return;
        if (["detail-selection", "row-details"].includes(event.detail?.reason)) {
            requestAnimationFrame(positionReviewRails);
        } else updateReviewMode();
        repaintHighlights();
        updateSelectedTarget();
    });

    document.addEventListener("obs-filter-change", (event) => {
        activeReviewFilter = event.detail?.query || globalThis.obsQuery.compile("");
        updateReviewMode();
    });

    document.addEventListener("obs-canonical-property-change", () => {
        const slugs = new Set(globalThis.obsArtifact.records.map((record) => record.slug));
        reviewItemsCache.forEach((_, slug) => {
            if (!slugs.has(slug)) reviewItemsCache.delete(slug);
        });
        // A Base may select rows from any canonical note, including a newly matching one.
        globalThis.obsArtifact.records.forEach((record) => {
            if (record.tables?.length) reviewItemsCache.delete(record.slug);
        });
        syncReviewFields();
        updateReviewSummary();
        updateReviewMode();
        updateSaveGuidance();
        renderComments();
    });

    reviewSummary.addEventListener("click", (event) => {
        const button = event.target.closest("[data-review-summary-state]");
        if (!button) return;
        syncReviewFields();
        globalThis.obsArtifact.openBar("filter", "right");
        globalThis.obsFilter?.setExpression(`review: /^${button.dataset.reviewSummaryState}$/`);
    });

    chapterBody.addEventListener("click", (event) => {
        const annotation = annotationAtPoint(event);
        if (!annotation) return;
        globalThis.obsArtifact?.openBar?.("comments", "right");
        filterInput.value = "";
        activeFilter = globalThis.obsQuery.compile("");
        renderComments();
        requestAnimationFrame(() => {
            requestAnimationFrame(() => {
                list.querySelector(`[data-comment-id="${CSS.escape(annotation.id)}"]`)
                    ?.scrollIntoView({block: "center"});
            });
        });
    });

    persist();
    savedSnapshot = currentSnapshot();
    savedArtifactSnapshot = currentArtifactSnapshot();
    updateSaveGuidance();
    renderComments();
    const prepareReview = async () => {
        for (const record of globalThis.obsArtifact.records) {
            if (globalThis.obsArtifact.isDocument(record) && record.html.trim()) {
                if (globalThis.obsStartup) await globalThis.obsStartup.yield();
                reviewItemsForRecord(record);
            }
        }
        syncReviewFields();
        updateReviewSummary();
        // Review fields change only what a filter matches; an empty filter matches all.
        if (globalThis.obsArtifact.filterSummary().expression) globalThis.obsFilter?.refresh();
    };
    if (globalThis.obsStartup) {
        reviewSummary.setAttribute("aria-busy", "true");
        globalThis.obsStartup.defer("Review index", async () => {
            await prepareReview();
            reviewSummary.removeAttribute("aria-busy");
        });
    } else {
        syncReviewFields();
        updateReviewSummary();
    }
    updateReviewMode();
    repaintHighlights();

    globalThis.obsComments = {
        data,
        frontmatterCard,
        revealFrontmatter,
        importFiles,
        reviewItems: () => allReviewItems().map(({chapter, id}) => ({chapter, id})),
        reviewedHtml,
        saveReviewedCopy,
    };
})();
