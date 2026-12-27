(() => {
    const artifact = globalThis.obsArtifact;
    const data = JSON.parse(document.querySelector("[data-artifact-data]").textContent);
    const reader = document.querySelector("[data-chapter-scroll]");
    const chapter = document.querySelector("[data-active-chapter]");
    const body = chapter.querySelector("[data-chapter-body]");
    const screen = document.createElement("div");
    screen.className = "paged-reader chapter-body";
    screen.dataset.transientView = "";
    screen.hidden = true;
    body.append(screen);
    const printed = document.createElement("div");
    printed.className = "print-book chapter-body";
    printed.dataset.transientView = "";
    document.body.append(printed);
    let paged = false;
    let printing = false;
    let exportPending = null;
    let liveNodes = [];
    // The other chapters on the open chapter's sheet, by slug: their nodes, as live as its own. They keep
    // them through every layout, and one becomes the open chapter in place (adopt).
    let neighbours = new Map();
    let originalChildren = new Map();
    let measuredStarts = new Map();
    let measuredCounts = new Map();
    let measuredTableAllocations = new Map();
    let measuredTotal = 0;
    // Each chapter that shares its sheet with others: its slug to that sheet's slugs, in reading order.
    let sharedPages = new Map();
    // Current-chapter page slots measured synchronously while whole-artifact numbering is pending,
    // so the live screen gets its final layout at once and numbering later updates in place.
    let provisionalCounts = new Map();
    let provisionalAllocations = new Map();
    let measurementEpoch = 0;
    let measurementScheduled = false;
    let printMediaBoxes = [];
    const root = document.documentElement;
    const screens = () => root.classList.contains("screens-mode");
    const paper = data.paper;
    root.style.setProperty("--paper-width", `${paper.widthMillimeters}mm`);
    root.style.setProperty("--paper-height", `${paper.heightMillimeters}mm`);
    root.style.setProperty("--paper-margin", `${paper.marginMillimeters}mm`);
    root.style.setProperty("--paper-code-font", `${data.reading.codeFontPoints}pt`);
    root.style.setProperty("--heading-space-before", `${data.reading.headingSpaceBeforeEm}em`);
    root.style.setProperty("--heading-space-after", `${data.reading.headingSpaceAfterEm}em`);
    root.style.setProperty("--paragraph-minimum-lines", data.reading.paragraphMinimumLines);
    const printStyle = document.createElement("style");
    printStyle.textContent = `
        @page { size: ${paper.widthMillimeters}mm ${paper.heightMillimeters}mm; margin: 0; }
        @page artifact-portrait { size: ${paper.widthMillimeters}mm ${paper.heightMillimeters}mm; margin: 0; }
        @page artifact-landscape { size: ${paper.heightMillimeters}mm ${paper.widthMillimeters}mm; margin: 0; }
    `;
    document.head.append(printStyle);

    const sourceFor = (slug) => {
        const source = document.createElement("div");
        artifact.renderStatic(slug, source, true,
            ...(chapter.dataset.chapter === slug
                ? [chapter.dataset.tableFilter || "", chapter.dataset.tableProjection || ""] : []));
        // At once, not when the page next sees it: a copy is measured in the same turn.
        globalThis.obsPayload?.hydrate(source);
        return source;
    };
    // The pictures whose size is known, by address: a copy of one has its height at once. Each is kept, for a
    // browser gives a copy the size at once only while a loaded picture of that address exists.
    const pictures = new Map();
    const picturesIn = (source) => [...source.querySelectorAll("img")].filter((image) => !image.closest(".resource-icon"));
    const sized = (image) => Boolean(pictures.get(image.src)?.settled || image.naturalWidth);
    const load = (address) => {
        if (!pictures.has(address)) {
            const image = new Image();
            const picture = {image, settled: false};
            pictures.set(address, picture);
            image.src = address;
            // A picture that cannot load has its last size too, that of its label.
            picture.loaded = Promise.resolve(image.decode?.()).catch(() => {}).then(() => { picture.settled = true; });
        }
        return pictures.get(address).loaded;
    };
    // Waits for the pictures the file holds. One from the web may never come: its chapter stands alone
    // until it does, and then the pages are measured again.
    const awaitPictures = async (source) => {
        await globalThis.obsPayload?.ready().catch(() => {});
        const missing = picturesIn(source).filter((image) => image.src && !sized(image));
        const held = missing.filter((image) => /^(?:data|blob):/i.test(image.src));
        missing.filter((image) => !held.includes(image) && !pictures.has(image.src)).forEach((image) =>
            load(image.src).then(measureAgain));
        await Promise.all(held.map((image) => load(image.src)));
    };
    // Front-page groups ("@abstract", "@contents", ...) are projections of the manifest note.
    const notesBySlug = new Map(data.notes.map((record) => [record.slug, record]));
    const authorClasses = (slug) => notesBySlug.get(slug.startsWith("@") ? "home" : slug)?.cssClasses || [];
    const groups = (chapters, liveHome = null, includeChapters = true) => {
        const home = liveHome || sourceFor("home");
        const cover = home.querySelector(".document-heading");
        cover?.remove();
        const pageHeading = (text) => {
            const heading = document.createElement("h1");
            heading.textContent = text;
            return heading;
        };
        // Front pages are the manifest's obsHtml.pages declaration, in its order and with its titles.
        const builders = {
            cover: () => {
                const title = document.createElement("section");
                title.className = "title-page";
                title.append(cover);
                return [{slug: "home", source: title, title: ""}];
            },
            abstract: (declaration) => {
                const abstract = document.createElement("section");
                if (declaration.title) abstract.append(pageHeading(declaration.title));
                const sections = [{slug: "@abstract", source: abstract, title: declaration.title || ""}];
                for (const node of [...home.childNodes]) {
                    const heading = node.nodeType === 1 && (node.matches("h2") ? node
                        : node.matches(".collapsible-heading") ? node.querySelector(":scope > h2") : null);
                    if (heading) {
                        const source = document.createElement("section");
                        sections.push({slug: `@${heading.id.replace(/^home--/, "")}`, source,
                            title: heading.textContent.trim()});
                    }
                    sections.at(-1).source.append(node);
                }
                // A heading never ends a sheet: a heading-only group, such as the declared Abstract
                // title before the first second-level heading, opens the following group instead.
                const heading = (node) => node.nodeType === 1 &&
                    (node.matches(".collapsible-heading") || /^H[1-6]$/.test(node.tagName));
                const headingOnly = (section) => {
                    const nodes = [...section.source.childNodes]
                        .filter((node) => node.nodeType === 1 || node.textContent.trim());
                    return nodes.length && nodes.every(heading);
                };
                for (let index = sections.length - 2; index >= 0; index -= 1) {
                    if (!headingOnly(sections[index])) continue;
                    sections[index + 1].source.prepend(...sections[index].source.childNodes);
                    sections.splice(index, 1);
                }
                return sections.filter((section, index) => index || declaration.title ||
                    [...section.source.childNodes].some((node) => node.nodeType === 1 || node.textContent.trim()));
            },
            contents: (declaration) => {
                const contents = document.createElement("section");
                if (declaration.title) contents.append(pageHeading(declaration.title));
                const list = document.createElement("ol");
                list.className = "page-contents";
                artifact.navigationChapters().forEach((record) => {
                    const item = document.createElement("li");
                    item.style.setProperty("--chapter-depth", record.depth);
                    const link = document.createElement("a");
                    link.href = `#${record.slug}`;
                    link.textContent = record.title;
                    const number = document.createElement("span");
                    number.className = "contents-page-number";
                    number.dataset.contentsChapter = record.slug;
                    link.append(number);
                    item.append(link);
                    list.append(item);
                });
                contents.append(list);
                return [{slug: "@contents", source: contents, title: declaration.title || ""}];
            },
        };
        const front = data.document.pages.flatMap((declaration) => builders[declaration.page](declaration));
        // A compact heading is never a sheet of its own; it opens the first front page.
        if (cover?.matches(".document-heading--compact")) front[0]?.source.prepend(cover);
        return [
            ...front,
            ...(includeChapters ? chapters.map((record) => ({slug: record.slug, source: sourceFor(record.slug)})) : []),
        ];
    };

    // Artifact-ui.md "Short chapters share a page": the chapters ``entries`` ({slug, source}) as the
    // one source of the sheet they share, each in a section that names it.
    const sharedSource = (entries) => {
        const source = document.createElement("div");
        source.append(...entries.map((entry) => {
            const section = document.createElement("section");
            section.className = "shared-chapter";
            section.dataset.sharedChapter = entry.slug;
            section.append(...entry.source.childNodes);
            return section;
        }));
        return source;
    };
    // A chapter with a figure the page itself draws, such as a plot: its height is known only once
    // drawn, and its controls belong to the open chapter.
    const drawsFigure = (slug) => {
        const template = document.createElement("template");
        template.innerHTML = notesBySlug.get(slug)?.html || "";
        return template.content.querySelector(".figure-live:first-child") !== null;
    };
    // Whether a chapter may share a sheet at all: a reader can open it, and it neither asks for a bless, whose
    // controls belong to the open chapter, nor draws a figure.
    const shareable = (slug) => notesBySlug.has(slug) && slug !== "home" && artifact.isDocument(notesBySlug.get(slug)) &&
        !notesBySlug.get(slug).bless && !drawsFigure(slug);
    // Whether two neighbouring chapters may share a sheet: one style class set applies to both, too.
    const mayShare = (left, right) => shareable(left) && shareable(right) &&
        authorClasses(left).join(" ") === authorClasses(right).join(" ");
    // Finds the chapters that share a sheet, asked one laid-out entry at a time in reading order.
    const sheetSharing = () => {
        const shared = new Map();
        let open = null;
        // How high the open chapters are together, at least and at most: the space between two of them is
        // known only once they are laid out.
        let least = 0;
        let most = 0;
        // How much of its sheet the content laid out last takes, without the margin after it.
        const height = () => {
            const content = printed.firstElementChild.querySelector(".paper-content");
            const last = content.lastElementChild;
            return last ? last.getBoundingClientRect().bottom - content.getBoundingClientRect().top : 0;
        };
        const onOneSheet = () => printed.children.length === 1 &&
            printed.firstElementChild.dataset.pageOrientation === "portrait" &&
            !printed.firstElementChild.classList.contains("paper-sheet-flexible") &&
            picturesIn(printed).every(sized);
        // ``printed`` holds the entry's own layout; ``again`` gives an entry's source once more.
        const add = (slug, again) => {
            const alone = !onOneSheet() || slug.startsWith("@") || slug === "home";
            const own = alone ? 0 : height();
            const content = printed.firstElementChild.querySelector(".paper-content");
            const room = content.clientHeight + 1;
            if (!alone && open && least + own <= room && mayShare(open.at(-1), slug)) {
                const slugs = [...open, slug];
                const between = 6 * parseFloat(getComputedStyle(content).fontSize);
                // Only a pair that may or may not fit is laid out together. A chapter without a height is not
                // laid out, so nothing shows that it fits.
                const certain = own > 0 && most + between + own <= room;
                if (!certain) {
                    layout(printed, [{slug: slugs[0], source: sharedSource(slugs.map((each) =>
                        ({slug: each, source: again(each)})))}], false, false, true);
                }
                if (certain || onOneSheet() && printed.querySelector(".shared-chapter:last-child")?.getBoundingClientRect().height) {
                    open = slugs;
                    least = certain ? least + own : height();
                    most = certain ? most + between + own : least;
                    slugs.forEach((each) => shared.set(each, slugs));
                    return;
                }
            }
            open = alone ? null : [slug];
            least = most = own;
        };
        return {add, shared};
    };

    // Limits a figure's picture to the height its caption leaves on the sheet of ``content``.
    const fitFigure = (figure, content) => {
        const image = figure.querySelector(":scope > img, :scope > svg.figure-visual");
        if (!image || getComputedStyle(image).display === "none") return;
        const style = getComputedStyle(figure);
        const chrome = figure.getBoundingClientRect().height -
            image.getBoundingClientRect().height +
            parseFloat(style.marginBlockStart) + parseFloat(style.marginBlockEnd);
        const available = content.clientHeight - chrome - 1;
        if (available <= 0) throw new Error("Figure caption cannot fit the configured paper area.");
        figure.style.setProperty("--figure-paper-image-height", `${available}px`);
    };

    // Split overflowing containers recursively, retaining semantic wrappers on each sheet.
    const paginate = (source, destination, slug, live = false, logical = false) => {
        if (live && !originalChildren.has(source)) originalChildren.set(source, [...source.childNodes]);
        const pageOffset = destination.children.length;
        const pageIndex = () => destination.children.length - pageOffset - 1;
        const logicalPages = live ? (measuredStarts.size ? measuredCounts.get(slug)
            : provisionalCounts.get(slug)) || null : null;
        const tableAllocations = new Map();
        let activeTableAllocation = null;
        let content;
        let containers;
        let pageHasContent;
        let expanded = false;
        let orientation = "portrait";
        let wideDepth = 0;
        let widePrelude = false;
        let pendingPortrait = false;
        const path = [];
        const listPositions = new Map();
        const usedLiveContainers = new Set();
        const newPage = () => {
            // Numbered screen sheets grow within their original allocation instead of stealing later slots.
            if (live && ((logicalPages && pageIndex() >= logicalPages - 1) ||
                    (activeTableAllocation && pageIndex() >= activeTableAllocation.last))) {
                content.closest(".paper-sheet").classList.add("paper-sheet-flexible");
                expanded = false;
                return;
            }
            if (containers) {
                [...containers].reverse().forEach(([original, copy]) => {
                    if (!copy.childNodes.length) copy.remove();
                    if (original.tagName === "TABLE" && !copy.querySelector("tbody tr")) copy.remove();
                });
                if (!pageHasContent && !content.closest(".paper-sheet").hasAttribute("data-logical-reserved")) {
                    content.closest(".paper-sheet").remove();
                }
            }
            const sheet = document.createElement("section");
            sheet.className = "paper-sheet";
            sheet.classList.add(...authorClasses(slug));
            sheet.dataset.pageChapter = slug;
            sheet.dataset.pageOrientation = orientation;
            content = document.createElement("div");
            content.className = "paper-content";
            sheet.append(content);
            destination.append(sheet);
            containers = new Map();
            pageHasContent = false;
            expanded = false;
        };
        newPage();
        // A local filter can leave allocated slots empty without moving subsequent content.
        const reserveUntil = (last) => {
            while (pageIndex() < last) {
                if (!pageHasContent) content.closest(".paper-sheet").dataset.logicalReserved = "";
                newPage();
            }
            if (!pageHasContent) content.closest(".paper-sheet").dataset.logicalReserved = "";
        };
        const orient = (value, force = false) => {
            if (orientation === value && !force) return;
            orientation = value;
            newPage();
        };
        const parent = () => {
            let current = content;
            path.forEach((original) => {
                if (!containers.has(original)) {
                    const retain = live && !usedLiveContainers.has(original);
                    const columns = original.tagName === "TABLE" && original.querySelector("colgroup");
                    const header = original.tagName === "TABLE" && original.querySelector("thead");
                    const warning = original.matches(".data-table-shell") &&
                        original.querySelector(":scope > [data-table-filter-warning]");
                    const copy = retain ? original : original.cloneNode(false);
                    if (retain) {
                        if (!originalChildren.has(original)) {
                            originalChildren.set(original, [...original.childNodes]);
                        }
                        copy.replaceChildren();
                        usedLiveContainers.add(original);
                    } else if (live) {
                        copy.dataset.pageContinuation = "";
                    }
                    if (original.tagName === "OL" && listPositions.has(original)) {
                        copy.start = listPositions.get(original);
                    }
                    if (original.tagName === "TABLE") {
                        if (columns) copy.append(retain ? columns : columns.cloneNode(true));
                        if (header) copy.append(retain ? header : header.cloneNode(true));
                    }
                    if (warning) copy.append(retain ? warning : warning.cloneNode(true));
                    current.append(copy);
                    containers.set(original, copy);
                }
                current = containers.get(original);
            });
            return current;
        };
        const fits = () => (live && content.closest(".paper-sheet").classList.contains("paper-sheet-flexible")) ||
            content.scrollHeight <= content.clientHeight + 1;
        const overflowingContainer = (node) => node.nodeType === 1 &&
            node.matches("section, div, table, tbody, ol, ul, blockquote, p, li, pre, code, a, span, strong, em") &&
            !node.matches(".collapsible-heading");
        const isHeading = (node) => node.nodeType === 1 &&
            (node.matches(".collapsible-heading") || /^H[1-6]$/.test(node.tagName));
        // Retain semantic wrappers and heading chains down to the first content block.
        const leading = (nodes) => {
            const copies = [];
            let complete = false;
            for (const node of nodes) {
                if ((node.nodeType === 3 && !node.textContent.trim()) || node.hidden) continue;
                let copy = node.cloneNode(true);
                if (isHeading(node)) {
                    copies.push(copy);
                    continue;
                }
                if (node.nodeType === 1 && node.matches("section, div, blockquote") &&
                        !node.matches(".data-table-shell, .content-card, figure")) {
                    const start = leading([...node.childNodes]);
                    copy = node.cloneNode(false);
                    copy.append(...start.copies);
                    complete = start.complete;
                } else {
                    complete = true;
                    if (!live && copy.nodeType === 1) {
                        if (copy.matches("ol, ul")) {
                            [...copy.children].slice(1).forEach((child) => child.remove());
                        } else if (copy.matches("table")) {
                            [...copy.querySelectorAll("tbody tr")].slice(1).forEach((row) => row.remove());
                        } else if (copy.matches("p") && !copy.querySelector("img:not(.resource-icon *), svg:not(.resource-icon *)")) {
                            copy.dataset.leadingParagraph = "";
                        }
                    }
                }
                copies.push(copy);
                if (complete) break;
            }
            return {copies, complete};
        };
        const textRange = (element, count) => {
            const range = document.createRange();
            range.setStart(element, 0);
            const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT);
            while (walker.nextNode()) {
                if (count <= walker.currentNode.length) {
                    range.setEnd(walker.currentNode, count);
                    return range;
                }
                count -= walker.currentNode.length;
            }
            range.setEnd(element, element.childNodes.length);
            return range;
        };
        const lineCount = (element) => {
            const tops = [];
            for (const rect of textRange(element, element.textContent.length).getClientRects()) {
                if (rect.width && rect.height && !tops.some((top) => Math.abs(top - rect.top) < 2)) {
                    tops.push(rect.top);
                }
            }
            return tops.length;
        };
        const splitParagraph = (node) => {
            const remaining = node.cloneNode(true);
            const minimum = data.reading.paragraphMinimumLines;
            while (remaining.textContent.length) {
                const fragment = remaining.cloneNode(false);
                parent().append(fragment);
                let low = 0;
                let high = remaining.textContent.length;
                while (low < high) {
                    const middle = Math.ceil((low + high) / 2);
                    fragment.replaceChildren(textRange(remaining, middle).cloneContents());
                    if (fits()) low = middle;
                    else high = middle - 1;
                }
                if (low === remaining.textContent.length) {
                    fragment.replaceChildren(...remaining.childNodes);
                    pageHasContent = true;
                    return;
                }
                const words = [...remaining.textContent.matchAll(/\s+/g)]
                    .map((match) => match.index + match[0].length).filter((end) => end <= low);
                let count = 0;
                for (const end of words.reverse()) {
                    fragment.replaceChildren(textRange(remaining, end).cloneContents());
                    if (lineCount(fragment) < minimum) break;
                    const tail = remaining.cloneNode(false);
                    const range = textRange(remaining, end);
                    range.setStart(range.endContainer, range.endOffset);
                    range.setEnd(remaining, remaining.childNodes.length);
                    tail.append(range.cloneContents());
                    parent().append(tail);
                    const tailLines = lineCount(tail);
                    tail.remove();
                    if (tailLines >= minimum) {
                        count = end;
                        break;
                    }
                }
                if (!count && !pageHasContent) count = low;
                if (!count) {
                    fragment.remove();
                    if (!pageHasContent) throw new Error("Paper area is too small to fit text.");
                    newPage();
                    continue;
                }
                fragment.replaceChildren(textRange(remaining, count).extractContents());
                pageHasContent = true;
                if (remaining.textContent.length) newPage();
            }
        };
        const place = (node) => {
            const wide = node.nodeType === 1 && node.matches('[data-table-wide="true"]') && !wideDepth;
            const key = node.dataset?.dataTable || node.dataset?.reviewTable;
            const allocation = wide && logicalPages ? (measuredStarts.size ? measuredTableAllocations
                : provisionalAllocations).get(slug)?.get(key) : null;
            let first;
            if (wide) {
                orient("landscape", !widePrelude && pageHasContent);
                if (allocation) reserveUntil(allocation.first);
                first = pageIndex();
                activeTableAllocation = allocation;
                pendingPortrait = false;
                widePrelude = false;
                wideDepth += 1;
            }
            try {
                placeNode(node);
            } finally {
                if (wide) {
                    if (allocation) reserveUntil(allocation.last);
                    if (logical && key) tableAllocations.set(key, {first, last: pageIndex()});
                    activeTableAllocation = null;
                    wideDepth -= 1;
                    pendingPortrait = true;
                }
            }
        };
        const placeNode = (node) => {
            if (node.nodeType === 3 && !node.textContent.trim()) {
                if (live) parent().append(node);
                return;
            }
            if (expanded) newPage();
            // A sheet's chapters are placed block by block, as a chapter alone on its sheet is.
            if (node.nodeType === 1 && node.hasAttribute("data-shared-chapter")) {
                const children = [...node.childNodes];
                path.push(node);
                parent();
                placeChildren(children);
                path.pop();
                return;
            }
            const copy = live ? node : node.cloneNode(true);
            parent().append(copy);
            // A figure whose kind draws its body in the page is drawn now, so its page holds its height;
            // so are a decision figure's details (pugh-figure.js, placeDetails).
            if (copy.nodeType === 1 && copy.matches("figure, [data-pugh-details]")) globalThis.obsFigures?.place(copy);
            if (copy.nodeType === 1 && copy.matches("figure")) fitFigure(copy, content);
            if (!live && node.nodeName === "PRE" && copy.scrollWidth > copy.clientWidth) {
                copy.style.fontSize = `${parseFloat(getComputedStyle(copy).fontSize) *
                    copy.clientWidth / copy.scrollWidth}px`;
                node.style.fontSize = copy.style.fontSize;
            }
            if (!live && node.nodeName === "TABLE") {
                node.style.minWidth = "0";
                copy.style.minWidth = "0";
            }
            if (copy.nodeType === 1) {
                const planned = (root) => [
                    ...(root.matches("table[data-column-plan]") ? [root] : []),
                    ...root.querySelectorAll("table[data-column-plan]"),
                ];
                const sources = planned(node);
                planned(copy).forEach((table, index) => {
                    // Wide tables are only fitted once they are placed on their landscape pages.
                    if (table.dataset.tableWide === "true" && !wideDepth) return;
                    const widths = globalThis.obsDataTable.fitStaticTable(table);
                    const source = sources[index];
                    if (!widths || !source || source === table) return;
                    [...source.querySelector(":scope > colgroup").children].forEach((column, position) => {
                        column.style.width = widths[position];
                    });
                    delete source.dataset.columnPlan;
                });
            }
            if (!live && node.nodeName === "TABLE" && !node.querySelector("colgroup")) {
                const cells = [...copy.querySelectorAll("thead tr:first-child > th")];
                const total = cells.reduce((sum, cell) => sum + cell.getBoundingClientRect().width, 0);
                if (total) {
                    const columns = document.createElement("colgroup");
                    cells.forEach((cell) => {
                        const column = document.createElement("col");
                        column.style.width = `${100 * cell.getBoundingClientRect().width / total}%`;
                        columns.append(column);
                    });
                    node.prepend(columns.cloneNode(true));
                    node.style.tableLayout = "fixed";
                    copy.prepend(columns);
                    copy.style.tableLayout = "fixed";
                }
            }
            const mixed = node.nodeType === 1 && !wideDepth &&
                node.querySelector('[data-table-wide="true"]');
            if (fits() && !mixed) {
                pageHasContent = true;
                return;
            }
            copy.remove();
            const whole = (live || logical) && node.nodeType === 1 &&
                node.matches(".data-table-shell, table, ol, ul, pre, p, .content-card") &&
                (!(wideDepth && node.matches(".data-table-shell, table")) ||
                    node.matches('[data-screen-page-breaks="false"]')) && !mixed;
            if (whole) {
                if (pageHasContent && !node.matches(".data-table-shell, table, ol, ul, pre")) newPage();
                parent().append(copy);
                pageHasContent = true;
                if (!fits()) {
                    content.closest(".paper-sheet").classList.add("paper-sheet-flexible");
                    expanded = true;
                }
                return;
            }
            if (pageHasContent && node.nodeType !== 3 && !overflowingContainer(node) &&
                    !(live && node.nodeName === "TR")) {
                newPage();
                parent().append(copy);
                if (fits()) {
                    pageHasContent = true;
                    return;
                }
                copy.remove();
            }
            if (live && node.nodeName === "TR") {
                const table = path.find((ancestor) => ancestor.nodeName === "TABLE");
                if (pageHasContent && containers.get(table)?.querySelector("tbody tr")) newPage();
                parent().append(copy);
                pageHasContent = true;
                if (!fits()) {
                    content.closest(".paper-sheet").classList.add("paper-sheet-flexible");
                    expanded = true;
                }
            } else if (!live && node.nodeName === "P" && !node.querySelector("img:not(.resource-icon *), svg:not(.resource-icon *)") && node.textContent.trim()) {
                splitParagraph(node);
            } else if (!live && node.nodeName === "TR") {
                splitRow(node);
            } else if (node.nodeType === 3) {
                if (live) {
                    parent().append(node);
                    pageHasContent = true;
                    return;
                }
                let remaining = node.textContent;
                while (remaining) {
                    const text = document.createTextNode("");
                    parent().append(text);
                    let low = 0;
                    let high = remaining.length;
                    while (low < high) {
                        const middle = Math.ceil((low + high) / 2);
                        text.textContent = remaining.slice(0, middle);
                        if (fits()) low = middle;
                        else high = middle - 1;
                    }
                    if (!low) {
                        text.remove();
                        if (!pageHasContent) throw new Error("Paper area is too small to fit text.");
                        newPage();
                        continue;
                    }
                    const boundary = remaining.slice(0, low).lastIndexOf(" ");
                    const count = low < remaining.length && boundary > 0 ? boundary + 1 : low;
                    text.textContent = remaining.slice(0, count);
                    pageHasContent = true;
                    remaining = remaining.slice(count);
                    if (remaining) newPage();
                }
            } else if (node.childNodes.length && !node.matches("img, svg")) {
                if (live && !originalChildren.has(node)) {
                    originalChildren.set(node, [...node.childNodes]);
                }
                path.push(node);
                placeChildren([...node.childNodes].filter((child) =>
                    !(node.tagName === "TABLE" && ["THEAD", "COLGROUP"].includes(child.nodeName)) &&
                    !child.matches?.("[data-table-filter-warning]"),
                ));
                path.pop();
            } else {
                throw new Error(`Content cannot fit the configured paper area: ${node.nodeName}`);
            }
        };
        const splitRow = (row) => {
            const cells = [...row.children];
            const remaining = cells.map((cell) => cell.cloneNode(true));
            while (remaining.some((cell) => cell.childNodes.length)) {
                const fragment = row.cloneNode(false);
                cells.forEach((cell) => fragment.append(cell.cloneNode(false)));
                parent().append(fragment);
                let advanced = false;
                remaining.forEach((cell, index) => {
                    const target = fragment.children[index];
                    const textNodes = [];
                    const walker = document.createTreeWalker(cell, NodeFilter.SHOW_TEXT);
                    while (walker.nextNode()) textNodes.push(walker.currentNode);
                    const length = textNodes.reduce((sum, text) => sum + text.length, 0);
                    const rangeFor = (count) => {
                        const range = document.createRange();
                        range.setStart(cell, 0);
                        let offset = count;
                        for (const text of textNodes) {
                            if (offset <= text.length) {
                                range.setEnd(text, offset);
                                return range;
                            }
                            offset -= text.length;
                        }
                        range.setEnd(cell, cell.childNodes.length);
                        return range;
                    };
                    let low = 0;
                    let high = length;
                    while (low < high) {
                        const middle = Math.ceil((low + high) / 2);
                        target.replaceChildren(rangeFor(middle).cloneContents());
                        if (fits()) low = middle;
                        else high = middle - 1;
                    }
                    if (low === length) {
                        target.replaceChildren(...cell.childNodes);
                        advanced ||= length > 0 || target.childNodes.length > 0;
                    } else {
                        const boundary = cell.textContent.slice(0, low).lastIndexOf(" ");
                        const count = boundary > 0 ? boundary + 1 : low;
                        const range = rangeFor(count);
                        target.replaceChildren(range.extractContents());
                        advanced ||= count > 0;
                    }
                });
                if (!advanced || !fits()) {
                    throw new Error("A table row cannot fit the configured paper area.");
                }
                pageHasContent = true;
                if (remaining.some((cell) => cell.childNodes.length)) newPage();
            }
        };
        const firstIsWide = (nodes) => {
            for (const node of nodes) {
                if ((node.nodeType === 3 && !node.textContent.trim()) || node.hidden || isHeading(node)) continue;
                if (node.nodeType !== 1) return false;
                if (node.matches('[data-table-wide="true"]')) return true;
                return node.matches("section, div, blockquote") && firstIsWide([...node.childNodes]);
            }
            return false;
        };
        const placeChildren = (nodes) => nodes.forEach((node, index) => {
            if (node.nodeType === 3 && !node.textContent.trim()) {
                place(node);
                return;
            }
            if (!wideDepth && pendingPortrait) {
                orient("portrait");
                pendingPortrait = false;
            }
            if (!wideDepth && isHeading(node) && firstIsWide(nodes.slice(index))) {
                orient("landscape");
                widePrelude = true;
            }
            const list = path[path.length - 1];
            if (node.nodeName === "LI" && list?.tagName === "OL") {
                listPositions.set(list, (Number(list.getAttribute("start")) || 1) +
                    nodes.slice(0, index).filter((item) => item.nodeName === "LI").length);
            }
            if (isHeading(node)) {
                const preview = leading(nodes.slice(index)).copies;
                parent().append(...preview);
                preview.forEach((copy) => {
                    if (copy.nodeType !== 1) return;
                    const paragraphs = copy.matches("[data-leading-paragraph]")
                        ? [copy] : [...copy.querySelectorAll("[data-leading-paragraph]")];
                    paragraphs.forEach((paragraph) => {
                        if (lineCount(paragraph) < 2 * data.reading.paragraphMinimumLines) return;
                        paragraph.style.maxHeight = `${parseFloat(getComputedStyle(paragraph).lineHeight) *
                            data.reading.paragraphMinimumLines}px`;
                        paragraph.style.overflow = "hidden";
                    });
                });
                const needsBreak = !fits() && pageHasContent;
                preview.forEach((copy) => copy.remove());
                if (needsBreak) newPage();
            }
            place(node);
        });
        placeChildren([...source.childNodes]);
        if (logicalPages) reserveUntil(logicalPages - 1);
        return tableAllocations;
    };
    const fixLinks = (destination, forPrint) => {
        const ids = new Set();
        destination.querySelectorAll("[id]").forEach((element) => {
            if (ids.has(element.id)) element.removeAttribute("id");
            else {
                ids.add(element.id);
                element.id = `${forPrint ? "pdf" : "page"}-${element.id}`;
            }
        });
        const companion = decodeURIComponent(window.location.pathname || "").split("/").pop() || "artifact.html";
        // A distinct document URL keeps Chromium from dropping unprinted same-file destinations.
        const companionLink = (fragment) => `${encodeURIComponent(companion)}?#${fragment}`;
        destination.querySelectorAll("a[href]").forEach((link) => {
            const href = link.getAttribute("href");
            if (forPrint && (link.hasAttribute("data-source-download") ||
                    /^(?:blob:|data:|obs-asset:)/i.test(href))) {
                const row = link.closest("[data-row-key]")?.dataset.rowKey;
                const owner = row?.startsWith("note:") ? row.slice(5)
                    : link.closest(".paper-sheet")?.dataset.pageChapter;
                link.setAttribute("href", companionLink(
                    !link.hasAttribute("data-source-download") && owner && !owner.startsWith("@")
                        ? owner : "home"));
                link.removeAttribute("download");
                return;
            }
            if (!href.startsWith("#")) return;
            const rawFragment = href.slice(1);
            const fragment = decodeURIComponent(rawFragment.split("?", 1)[0]);
            const sourceChapter = link.dataset.sourceChapter;
            const [slug, heading] = fragment.split("/", 2);
            const target = sourceChapter ? fragment : heading ? `${slug}--${heading}` : slug;
            if (forPrint) {
                const internal = ids.has(target);
                link.setAttribute("href", internal ? `#pdf-${target}`
                    : companionLink(sourceChapter ? `${sourceChapter}/@${fragment}` : rawFragment));
            }
        });
    };
    // No text twice in one view: the title sheet's cover already shows the identity,
    // confidentiality and legal lines, and a sheet that shows its section's heading
    // leaves the section out of its running header.
    const writeHeader = (header, sheet, title = "") => {
        const slug = sheet.dataset.pageChapter;
        if (slug === "home") return;
        const sectionTitle = data.notes.find((record) => record.slug === slug)?.title || title;
        const headings = new Set([...sheet.querySelectorAll("h1, h2, h3, h4, h5, h6")]
            .map((heading) => heading.textContent.trim()));
        [...header.children].forEach((line, index) => {
            line.innerHTML = globalThis.obsRunningHeader.content(data.document.metadataHtml, slug, sectionTitle)[index];
            if (headings.has(line.textContent.trim())) line.replaceChildren();
        });
    };
    const layout = (destination, entries, forPrint, live = false, logical = false, allocations = null) => {
        destination.replaceChildren();
        destination.classList.toggle("logical-pages", logical);
        const sectionTitles = new Map(entries.filter((entry) => entry.title !== undefined)
            .map((entry) => [entry.slug, entry.title]));
        entries.forEach(({slug, source}) => {
            const start = destination.children.length;
            const tables = paginate(source, destination, slug, live, logical);
            if (logical) allocations?.set(slug, tables);
            const first = destination.children[start];
            if (!live) {
                first.id = slug;
                [...destination.children].slice(start).forEach((sheet) =>
                    sheet.querySelectorAll("[data-shared-chapter]").forEach((section) => {
                        if (section.dataset.sharedChapter !== slug) section.id = section.dataset.sharedChapter;
                    }));
            }
            if (slug === "@history") first.dataset.documentHistory = "";
            if (slug === "@metadata") first.dataset.documentMetadata = "";
        });
        if (!live) fixLinks(destination, forPrint);
        const starts = new Map();
        [...destination.children].forEach((sheet, index) => {
            if (!starts.has(sheet.dataset.pageChapter)) starts.set(sheet.dataset.pageChapter, index + 1);
            sheet.querySelectorAll("[data-shared-chapter]").forEach(({dataset}) => {
                if (!starts.has(dataset.sharedChapter)) starts.set(dataset.sharedChapter, index + 1);
            });
        });
        destination.querySelectorAll("[data-contents-chapter]").forEach((number) => {
            number.textContent = String((live ? measuredStarts : starts).get(number.dataset.contentsChapter) || "");
        });
        [...destination.children].forEach((sheet, index) => {
            if (forPrint && screens()) return;
            const metadataHtml = data.document.metadataHtml;
            const joined = (...keys) => keys.map((key) => metadataHtml[key]).filter(Boolean).join(" · ");
            const slug = sheet.dataset.pageChapter;
            const header = document.createElement("header");
            header.className = "paper-header";
            header.append(document.createElement("span"), document.createElement("span"));
            writeHeader(header, sheet, sectionTitles.get(slug) || "");
            const footer = document.createElement("footer");
            footer.className = "paper-footer";
            const legal = document.createElement("div");
            legal.className = "paper-legal";
            legal.innerHTML = slug === "home" ? "" : joined("copyright", "confidentiality");
            const author = document.createElement("span");
            author.innerHTML = joined("authors", "organization");
            const reference = document.createElement("span");
            reference.innerHTML = joined("document number", "template");
            const number = document.createElement("span");
            number.className = "paper-page-number";
            const previous = [...destination.children].slice(0, index)
                .filter((item) => item.dataset.pageChapter === slug).length;
            number.textContent = live && !measuredStarts.size ? "Calculating pages…" :
                `Page ${live ? (measuredStarts.get(slug) || 1) + previous : index + 1} of ${
                    live ? measuredTotal : destination.children.length}`;
            if (live && !measuredStarts.size) {
                number.setAttribute("role", "status");
                number.setAttribute("aria-busy", "true");
            }
            footer.append(legal, author, reference, number);
            const pageIndex = live ? (measuredStarts.get(slug) || 1) + previous - 1 : index;
            sheet.dataset.pageSide = pageIndex % 2 ? "even" : "odd";
            sheet.prepend(header);
            sheet.append(footer);
        });
        if (forPrint) {
            printMediaBoxes = [...destination.children].map((sheet) => ({
                widthMillimeters: sheet.dataset.pageOrientation === "landscape"
                    ? paper.heightMillimeters : paper.widthMillimeters,
                heightMillimeters: sheet.dataset.pageOrientation === "landscape"
                    ? paper.widthMillimeters : paper.heightMillimeters,
            }));
        }
        return starts;
    };
    const showError = (error) => {
        const status = document.querySelector("[data-export-status]");
        status.textContent = `Page layout failed: ${error.message}`;
        status.hidden = false;
        console.error(status.textContent);
    };
    const showExportError = (error) => {
        const status = document.querySelector("[data-export-status]");
        status.textContent = `PDF export failed: ${error.message}`;
        status.hidden = false;
        console.error(status.textContent);
        // Ctrl+P has no visible control; a limited host's notice entry carries the reason instead.
        if (globalThis.obsCapabilities?.limit("printing")) globalThis.obsNotices.reveal("capability-printing");
    };
    // Where the open chapter stands on one sheet, alone or with others: its section there, else nothing.
    // Such a sheet is arranged around the chapter, whose nodes stay in the page (arrange).
    const wholeSection = () => screen.children.length === 1 && screenSlug !== null &&
        screen.querySelector(":scope > .paper-sheet > .paper-content > [data-shared-open]") || null;
    const sectionOf = (slug) => [...screen.querySelectorAll("[data-shared-chapter]")]
        .find((section) => section.dataset.sharedChapter === slug);
    const restoreLive = () => {
        const tables = new Map([...screen.querySelectorAll(
            "[data-data-table]:not([data-page-continuation])",
        )].map(
            (table) => [table.dataset.dataTable, table],
        ));
        const current = (node) => tables.get(node.dataset?.dataTable) ||
            globalThis.obsFigures?.pageNode(node) || node;
        // One sheet holds its chapters whole, and what they hold now is what they hold (arrange).
        const section = wholeSection();
        if (section) {
            originalChildren.clear();
            liveNodes = [...section.childNodes];
            neighbours.forEach((_nodes, slug) => neighbours.set(slug, [...sectionOf(slug).childNodes]));
        }
        [...originalChildren].reverse().forEach(([node, children]) => {
            if (node.dataset?.headingSection) {
                const fragment = [...screen.querySelectorAll("[data-heading-section]")].find(
                    (item) => item.dataset.headingSection === node.dataset.headingSection,
                );
                if (fragment) node.hidden = fragment.hidden;
            }
            node.replaceChildren(...children.map(current));
        });
        originalChildren.clear();
        // The neighbours wait in the page, out of sight: a table draws itself, and says so, only there.
        const waiting = document.createElement("div");
        waiting.dataset.sharedCopy = "";
        waiting.hidden = true;
        neighbours.forEach((nodes, slug) => {
            neighbours.set(slug, nodes.map(current));
            waiting.append(...neighbours.get(slug));
        });
        if (liveNodes.length) body.replaceChildren(...liveNodes.map(current), ...(neighbours.size ? [waiting] : []));
        liveNodes = [];
    };
    const refreshSheets = (reason = "") => {
        if (!paged) return;
        const hasVisibleContent = (node) => {
            if (node.nodeType === 3) return Boolean(node.textContent.trim());
            // The section around a chapter shows what the chapter shows.
            if (node.nodeType === 1 && node.hasAttribute("data-shared-chapter")) return [...node.childNodes].some(hasVisibleContent);
            if (node.nodeType !== 1 || node.hidden ||
                    getComputedStyle(node).display === "none" ||
                    node.matches("[data-review-gutter]")) return false;
            if (node.matches("img, svg, math, input, textarea, hr")) return true;
            return [...node.childNodes].some(hasVisibleContent);
        };
        screen.querySelectorAll(".paper-sheet").forEach((sheet) => {
            sheet.hidden = !hasVisibleContent(sheet.querySelector(".paper-content"));
        });
        document.dispatchEvent(new CustomEvent("obs-pages-layout", {
            detail: reason ? {reason} : null,
        }));
    };
    // The sheets a reader sees stay as they are until the new numbers are known, without the chapters
    // that a filter has hidden.
    const invalidateMeasurements = () => {
        measuredStarts.clear();
        measuredTableAllocations.clear();
        const visible = new Set(artifact.exportChapters().map(({slug}) => slug));
        const kept = new Map();
        new Set(sharedPages.values()).forEach((slugs) => {
            const left = slugs.filter((slug) => visible.has(slug));
            if (left.length > 1) left.forEach((slug) => kept.set(slug, left));
        });
        sharedPages = kept;
        provisionalCounts = new Map();
        provisionalAllocations = new Map();
        measurementEpoch++;
    };
    const measureProvisionally = (slug) => {
        if (measuredStarts.size || provisionalCounts.has(slug) || slug === "home" ||
                !artifact.exportChapters().some(record => record.slug === slug)) return;
        printed.classList.add("measuring-pages");
        try {
            layout(printed, [{slug, source: sourceFor(slug)}], false, false, true, provisionalAllocations);
            provisionalCounts.set(slug, printed.children.length);
        } finally {
            printed.replaceChildren();
            printed.classList.remove("measuring-pages");
        }
    };
    const numberPages = (counts, allocations, shared) => {
        measuredCounts = counts;
        measuredTableAllocations = allocations;
        sharedPages = shared;
        let total = 0;
        measuredCounts.forEach((count, slug) => {
            const lead = sharedPages.get(slug)?.[0] ?? slug;
            measuredStarts.set(slug, lead === slug ? total + 1 : measuredStarts.get(lead));
            if (lead === slug) total += count;
        });
        measuredTotal = total;
    };
    const scheduleMeasurements = () => {
        if (measurementScheduled || printing) return;
        measurementScheduled = true;
        const measure = async () => {
            const epoch = measurementEpoch;
            const counts = new Map();
            const allocations = new Map();
            const sharing = sheetSharing();
            try {
                const entries = groups(artifact.exportChapters(), null, false);
                const chapters = artifact.exportChapters();
                for (const entry of [...entries, ...chapters.map(record => ({slug: record.slug}))]) {
                    await globalThis.obsStartup.yield();
                    if (printing || epoch !== measurementEpoch) return;
                    const source = entry.source || sourceFor(entry.slug);
                    if (picturesIn(source).length) await awaitPictures(source);
                    if (printing || epoch !== measurementEpoch) return;
                    printed.classList.add("measuring-pages");
                    try {
                        layout(printed, [{slug: entry.slug, source,
                            title: entry.title}],
                            false, false, true, allocations);
                        counts.set(entry.slug, printed.children.length);
                        sharing.add(entry.slug, sourceFor);
                    } finally {
                        printed.replaceChildren();
                        printed.classList.remove("measuring-pages");
                    }
                }
                if (epoch !== measurementEpoch) return;
                numberPages(counts, allocations, sharing.shared);
                renderScreen("measurement", true);
            } finally {
                measurementScheduled = false;
                if (!measuredStarts.size && !printing && epoch !== measurementEpoch) scheduleMeasurements();
            }
        };
        globalThis.obsStartup.defer("Page numbering", measure);
    };
    let screenSlug = null;
    // Page counts and wide-table slots each live chapter was laid out with.
    let screenBasis = new Map();
    const allocationKey = (allocation) => JSON.stringify([...(allocation || [])]);
    // Measurement only changes the live layout when its page counts or wide-table slots differ
    // from those the shown sheets were laid out with; otherwise renumber in place so live
    // tables stay attached.
    const chapterSheets = () => {
        const bySlug = new Map();
        [...screen.children].filter((sheet) => sheet.matches(".paper-sheet")).forEach((sheet) => {
            const slug = sheet.dataset.pageChapter;
            if (!bySlug.has(slug)) bySlug.set(slug, []);
            bySlug.get(slug).push(sheet);
        });
        return bySlug;
    };
    const writeNumbers = () => {
        screen.querySelectorAll("[data-contents-chapter]").forEach(number => {
            number.textContent = String(measuredStarts.get(number.dataset.contentsChapter) || "");
        });
        chapterSheets().forEach((sheets, slug) => sheets.forEach((sheet, previous) => {
            const pageIndex = (measuredStarts.get(slug) || 1) + previous - 1;
            const number = sheet.querySelector(":scope > .paper-footer .paper-page-number");
            if (number) {
                number.textContent = measuredStarts.size ? `Page ${pageIndex + 1} of ${measuredTotal}` : "Calculating pages…";
                if (measuredStarts.size) {
                    number.removeAttribute("role");
                    number.removeAttribute("aria-busy");
                } else {
                    number.setAttribute("role", "status");
                    number.setAttribute("aria-busy", "true");
                }
            }
            sheet.dataset.pageSide = pageIndex % 2 ? "even" : "odd";
        }));
    };
    const renumberScreen = () => {
        if (!screen.isConnected || screenSlug !== chapter.dataset.chapter) return false;
        const bySlug = chapterSheets();
        if (!bySlug.size) return false;
        // A neighbour that was opened while a layout waited stands on the sheet as it was before (adopt).
        const present = [...screen.querySelectorAll("[data-shared-chapter]")].map((each) => each.dataset.sharedChapter);
        if (present.length && present.join(" ") !== (sharedPages.get(screenSlug) || [screenSlug]).join(" ")) return false;
        for (const [slug, sheets] of bySlug) {
            const basis = screenBasis.get(slug);
            if (!basis || basis.shared !== sharedPages.get(slug)?.join(" ") || measuredCounts.get(slug) !== sheets.length ||
                    basis.count !== sheets.length ||
                    basis.allocation !== allocationKey(measuredTableAllocations.get(slug))) return false;
        }
        writeNumbers();
        return true;
    };
    // A chapter has a review identity only while it is open, so comments and reviews reach its own content
    // alone: a neighbour's blocks keep their ids under another name.
    const identify = (root, open) => {
        const [from, to] = open ? ["data-neighbour-node-id", "data-node-id"] : ["data-node-id", "data-neighbour-node-id"];
        root.querySelectorAll(`[${from}]`).forEach((element) => {
            element.setAttribute(to, element.getAttribute(from));
            element.removeAttribute(from);
        });
    };
    const showOpen = (section, open) => {
        delete section.dataset[open ? "sharedCopy" : "sharedOpen"];
        section.dataset[open ? "sharedOpen" : "sharedCopy"] = "";
        identify(section, open);
    };
    // The page count and wide-table slots of a chapter as far as they are known.
    const known = (slug) => {
        const measured = measuredStarts.size > 0;
        return {count: (measured ? measuredCounts : provisionalCounts).get(slug),
            allocation: (measured ? measuredTableAllocations : provisionalAllocations).get(slug)};
    };
    const basisOf = (slug) => ({count: known(slug).count, allocation: allocationKey(known(slug).allocation),
        shared: sharedPages.get(slug)?.join(" ")});
    // Whether the chapter stands whole on one upright sheet, which others may share.
    const isOneSheet = (slug) => known(slug).count === 1 && !known(slug).allocation?.size && shareable(slug);
    // A neighbour's section, live as the open chapter's.
    const neighbourSection = (slug) => {
        const content = document.createElement("div");
        if (neighbours.has(slug)) content.append(...neighbours.get(slug));
        else artifact.renderLive(slug, content);
        neighbours.set(slug, [...content.childNodes]);
        const section = sharedSource([{slug, source: content}]).firstElementChild;
        showOpen(section, false);
        return section;
    };
    // The open chapter's sheet: its content, in a section where it is one sheet, and there its neighbours' in
    // reading order.
    const openSheet = (slug, live) => {
        if (!isOneSheet(slug)) {
            neighbours.clear();
            return live;
        }
        const shared = sharedPages.get(slug) || [slug];
        [...neighbours.keys()].filter((each) => !shared.includes(each)).forEach((each) => neighbours.delete(each));
        const source = sharedSource([{slug, source: live}]);
        const section = source.firstElementChild;
        showOpen(section, true);
        source.replaceChildren(...shared.map((each) => each === slug ? section : neighbourSection(each)));
        return source;
    };
    // Brings the sheet of a chapter that is whole on it up to date around that chapter: neighbours come and
    // go, pictures and numbers follow, and no node of the open chapter leaves the page, so the field a reader
    // types in, the text they marked and the menu they opened stay. False where a layout has to move nodes.
    const arrange = (reason) => {
        const slug = chapter.dataset.chapter;
        const section = wholeSection();
        if (!section || screenSlug !== slug || section.dataset.sharedChapter !== slug) return false;
        ensureMeasured(slug);
        if (!isOneSheet(slug) || screen.querySelector('[data-table-wide="true"]')) return false;
        holdOpenChapter();
        const content = section.parentElement;
        const shared = sharedPages.get(slug) || [slug];
        [...content.children].forEach((each) => {
            if (each === section || shared.includes(each.dataset.sharedChapter)) return;
            neighbours.delete(each.dataset.sharedChapter);
            each.remove();
        });
        let next = null;
        [...shared].reverse().forEach((each) => {
            const present = each === slug ? section : sectionOf(each);
            const placed = present || neighbourSection(each);
            if (!present) content.insertBefore(placed, next);
            next = placed;
        });
        screen.classList.add("laying-out");
        try {
            [...content.children].forEach((each) => [...each.children].filter((node) => node.matches("figure"))
                .forEach((figure) => fitFigure(figure, content)));
        } finally {
            screen.classList.remove("laying-out");
        }
        screenBasis = new Map([[slug, basisOf(slug)]]);
        writeNumbers();
        refreshSheets(reason);
        placeOpenChapter();
        return true;
    };
    // Makes a neighbour the open chapter with every element of the sheet where it is, or says that it is none.
    const adopt = (slug) => {
        const before = screenSlug;
        if (!paged || printing || !screen.isConnected || before !== chapter.dataset.chapter || !neighbours.has(slug)) return false;
        neighbours.delete(slug);
        neighbours.set(before, liveNodes);
        screenSlug = slug;
        screenBasis = new Map([[slug, basisOf(slug)]]);
        screen.querySelectorAll("[data-shared-chapter]").forEach((section) =>
            showOpen(section, section.dataset.sharedChapter === slug));
        screen.querySelectorAll(".paper-sheet").forEach((sheet) => {
            sheet.dataset.pageChapter = slug;
            writeHeader(sheet.querySelector(":scope > .paper-header"), sheet);
        });
        return true;
    };
    // The reader keeps their place while a sheet gains or loses its neighbours, and where a click on
    // a neighbour opens it: ``held`` is a chapter and how far down the reader its first line stood.
    let held = null;
    const openTop = () => (screen.querySelector("[data-shared-open]") || screen.querySelector(".paper-content"))
        ?.getBoundingClientRect().top - reader.getBoundingClientRect().top;
    const holdOpenChapter = () => {
        if (held?.slug === chapter.dataset.chapter || !screen.isConnected || !screen.children.length ||
                screenSlug !== chapter.dataset.chapter ||
                !sharedPages.has(screenSlug) && !screen.querySelector("[data-shared-open]")) return;
        held = {slug: screenSlug, top: openTop()};
    };
    // The open chapter stands where it was held; a chapter opened by a link or an arrow stands at its
    // heading, or at the top of the sheet where it is the sheet's first.
    const placeOpenChapter = () => {
        const shared = sharedPages.get(chapter.dataset.chapter);
        const hold = held?.slug === chapter.dataset.chapter ? held : null;
        held = null;
        if (!screen.querySelector("[data-shared-open]")) return;
        if (hold) reader.scrollTop += openTop() - hold.top;
        else if (shared && shared[0] !== chapter.dataset.chapter) reader.scrollTop += openTop();
    };
    // The first thing a reader does in a neighbour, by pointer, key or a text mark, opens its chapter before
    // the event reaches its target. The sheet stays as it is, so the event goes on at the element it was
    // meant for. A finger may only scroll: its tap opens the chapter.
    const enterNeighbour = (event) => {
        const target = event.target.nodeType === 1 ? event.target : event.target.parentElement;
        const section = target?.closest("[data-shared-copy]");
        if (!section || event.type === "pointerdown" && event.pointerType === "touch") return;
        artifact.activateChapter(section.dataset.sharedChapter, event.type === "focusin" ? "replace" : "push", true);
    };
    ["pointerdown", "mousedown", "click", "focusin"].forEach((type) => screen.addEventListener(type, enterNeighbour, true));
    document.addEventListener("selectionchange", () => {
        const selection = globalThis.getSelection();
        if (selection?.rangeCount && !selection.isCollapsed && screen.contains(selection.anchorNode)) {
            enterNeighbour({type: "selectionchange", target: selection.anchorNode});
        }
    }, true);
    // A layout takes the element with the focus out of the page and puts it back: the focus follows.
    let focusBefore = null;
    const restoreFocus = (focused) => {
        const element = focused || focusBefore;
        focusBefore = null;
        if (element && screen.contains(element) && document.activeElement !== element) element.focus({preventScroll: true});
    };
    // Measures the pages where no numbers are known, or starts to, and then the chapter ``slug`` at once.
    const ensureMeasured = (slug) => {
        if (measuredStarts.size) return;
        if (globalThis.obsStartup) {
            scheduleMeasurements();
            measureProvisionally(slug);
            return;
        }
        printed.classList.add("measuring-pages");
        try {
            const counts = new Map();
            const allocations = new Map();
            const sharing = sheetSharing();
            groups(artifact.exportChapters()).forEach((entry) => {
                layout(printed, [entry], false, false, true, allocations);
                counts.set(entry.slug, printed.children.length);
                sharing.add(entry.slug, sourceFor);
            });
            numberPages(counts, allocations, sharing.shared);
        } finally {
            printed.replaceChildren();
            printed.classList.remove("measuring-pages");
        }
    };
    // Whether a reader is at work on the sheet, so that taking its nodes out of the page would lose
    // something: a field with the focus, marked text, an open menu or a pressed pointer.
    let pressed = false;
    const atWork = () => {
        const selection = globalThis.getSelection();
        return pressed || screen.contains(document.activeElement) && document.activeElement.matches("input, textarea, select") ||
            Boolean(selection?.rangeCount && !selection.isCollapsed && screen.contains(selection.anchorNode)) ||
            Boolean(screen.querySelector(".options-menu:popover-open"));
    };
    // A layout that nobody asked for waits until the reader is done (atWork).
    let waiting = null;
    const resume = () => requestAnimationFrame(() => {
        if (waiting === null || atWork()) return;
        const reason = waiting;
        waiting = null;
        renderScreen(reason, true);
    });
    ["focusout", "selectionchange", "click", "keyup"].forEach((type) =>
        document.addEventListener(type, () => { if (waiting !== null) resume(); }));
    document.addEventListener("pointerdown", () => { pressed = true; }, true);
    ["pointerup", "pointercancel"].forEach((type) => document.addEventListener(type, () => {
        pressed = false;
        if (waiting !== null) resume();
    }, true));
    // Taking a field out of the page gives its edit to the page in the midst of that (a ``change`` event), and
    // the edit asks for a layout of its own. So the edit is given before, and what is asked for
    // while nodes are on their way waits for the end.
    let moving = false;
    let asked = null;
    const move = (work) => {
        const focused = screen.contains(document.activeElement) ? document.activeElement : null;
        if (focused?.matches("[data-property-editor]")) focused.blur();
        moving = true;
        asked = null;
        try {
            work();
        } finally {
            moving = false;
        }
        const later = asked;
        asked = null;
        later?.();
        return focused;
    };
    const renderScreen = (reason = "", patient = false) => {
        if (!paged || printing) return;
        if (moving) {
            asked = () => renderScreen(reason, patient);
            return;
        }
        if (reason === "measurement" && renumberScreen()) {
            refreshSheets(reason);
            return;
        }
        try {
            if (reason !== "chapter" && arrange(reason)) return;
        } catch (error) {
            showError(error);
            setPaged(false);
            return;
        }
        const slug = chapter.dataset.chapter;
        if (patient && screenSlug === slug && screen.children.length && atWork()) {
            ensureMeasured(slug);
            waiting = reason;
            writeNumbers();
            refreshSheets(reason);
            return;
        }
        waiting = null;
        holdOpenChapter();
        let focused;
        try {
            focused = move(() => {
                if (screen.isConnected) restoreLive();
                else {
                    originalChildren.clear();
                    liveNodes = [];
                }
                screenSlug = slug;
                const selected = artifact.exportChapters();
                ensureMeasured(slug);
                liveNodes = [...body.childNodes].filter((node) =>
                    node !== screen && !(node.nodeType === 1 && node.hasAttribute("data-shared-copy")));
                const source = document.createElement("div");
                source.append(...liveNodes);
                const entries = slug === "home" ? groups(selected, source, false)
                    : [{slug, source: openSheet(slug, source)}];
                body.replaceChildren(screen);
                screen.classList.add("laying-out");
                screenBasis = new Map();
                entries.forEach(entry => {
                    if (known(entry.slug).count !== undefined) screenBasis.set(entry.slug, basisOf(entry.slug));
                });
                try {
                    layout(screen, entries, false, true);
                } finally {
                    screen.classList.remove("laying-out");
                }
            });
        } catch (error) {
            showError(error);
            setPaged(false);
            return;
        }
        refreshSheets(reason);
        if (reason !== "chapter") placeOpenChapter();
        restoreFocus(focused);
    };
    // Numbers that hold no more are measured again, and the sheets follow.
    const measureAgain = () => {
        if (moving) {
            asked = measureAgain;
            return;
        }
        invalidateMeasurements();
        renderScreen("", true);
    };
    const setPaged = (enabled) => {
        // The reader stays where they are in the chapter as its neighbours come or go.
        const top = () => body.getBoundingClientRect().top - reader.getBoundingClientRect().top;
        const was = paged && wholeSection() ? openTop() : !paged && enabled && reader.scrollTop ? top() : null;
        paged = enabled;
        chapter.hidden = false;
        screen.hidden = !enabled;
        root.classList.toggle("paged-mode", enabled);
        root.classList.toggle("screens-mode", !enabled && data.reading.layout === "screens");
        const toggle = document.querySelector("[data-pages-toggle]");
        if (toggle) toggle.checked = enabled;
        if (enabled) {
            renderScreen();
            if (was !== null && wholeSection()) reader.scrollTop += openTop() - was;
        } else {
            neighbours.clear();
            move(() => {
                restoreLive();
                screen.replaceChildren();
            });
            if (was !== null) reader.scrollTop += top() - was;
        }
        document.dispatchEvent(new CustomEvent("obs-pages-layout"));
    };
    // Artifact-ui.md "Screens": printed from screens, each screen starts a page, as the reader sees
    // it: Home without its cover, then the chapters, with no front pages, running header or footer.
    const printEntries = () => {
        if (!screens()) return groups(artifact.exportChapters());
        const home = sourceFor("home");
        home.querySelector(".document-heading")?.remove();
        const shown = [...home.childNodes].some((node) => node.nodeType === 1 || node.textContent.trim());
        return [...(shown ? [{slug: "home", source: home}] : []),
            ...artifact.exportChapters().map((record) => ({slug: record.slug, source: sourceFor(record.slug)}))];
    };
    // The print book's entries with short chapters joined onto the sheet they share, measured now from the
    // entries' own content, whose pictures are loaded.
    const shareSheets = (entries) => {
        if (screens()) return entries;
        const sources = new Map(entries.map(({slug, source}) => [slug, source]));
        const sharing = sheetSharing();
        printed.classList.add("measuring-pages");
        try {
            entries.forEach((entry) => {
                layout(printed, [entry], false, false, true);
                sharing.add(entry.slug, (slug) => sources.get(slug).cloneNode(true));
            });
        } finally {
            printed.replaceChildren();
            printed.classList.remove("measuring-pages");
        }
        return entries.flatMap((entry) => {
            const slugs = sharing.shared.get(entry.slug);
            if (!slugs) return [entry];
            return slugs[0] !== entry.slug ? [] : [{slug: entry.slug,
                source: sharedSource(slugs.map((slug) => ({slug, source: sources.get(slug)})))}];
        });
    };
    const preparePrint = () => {
        printing = true;
        root.classList.add("preparing-print");
        layout(printed, shareSheets(printEntries()), true);
    };
    const finishPrint = () => {
        printing = false;
        root.classList.remove("preparing-print");
        printed.replaceChildren();
        renderScreen("", true);
    };
    const waitForPrintAssets = async (container) => {
        const controller = new AbortController();
        let timeout;
        const prepare = async () => {
            globalThis.obsAssets?.hydrate(container);
            if (globalThis.obsPayload) {
                globalThis.obsPayload.hydrate(container);
                await globalThis.obsPayload.ready();
            }
            if (window.obsFigures) await window.obsFigures.preparePrint(container);
            const readiness = [...container.querySelectorAll("img")].map(async (image) => {
                image.loading = "eager";
                const label = image.alt || image.getAttribute("src") || "unnamed image";
                if (!image.complete) {
                    await new Promise((resolve, reject) => {
                        image.addEventListener("load", resolve, {once: true, signal: controller.signal});
                        image.addEventListener("error", () => reject(
                            new Error(`Image could not load: ${label}`),
                        ), {once: true, signal: controller.signal});
                    });
                }
                if (!image.naturalWidth) throw new Error(`Image could not load: ${label}`);
                if (image.decode) {
                    try {
                        await image.decode();
                    } catch (error) {
                        throw new Error(`Image could not decode: ${label}: ${error.message}`);
                    }
                }
            });
            if (document.fonts) readiness.push(document.fonts.ready);
            await Promise.all(readiness);
        };
        try {
            await Promise.race([
                prepare(),
                new Promise((_resolve, reject) => {
                    timeout = globalThis.setTimeout(() => reject(new Error(
                        "Timed out waiting for print images or fonts. Check image access and retry.",
                    )), data.printReadyTimeoutMilliseconds);
                }),
            ]);
        } finally {
            globalThis.clearTimeout(timeout);
            controller.abort();
        }
    };
    const exportPDF = () => {
        if (exportPending) return exportPending;
        exportPending = (async () => {
            // Canary: a host that refuses the print dialog never prints, so do not prepare.
            if (globalThis.obsCapabilities?.limit("printing")) {
                throw new Error(globalThis.obsCapabilities?.explain("printing"));
            }
            await globalThis.obsHtmlReady;
            await artifact.whenChapterReady?.();
            document.dispatchEvent(new CustomEvent("obs-print-start"));
            printing = true;
            root.classList.add("preparing-print");
            try {
                const entries = printEntries();
                printed.replaceChildren(...entries.map(({source}) => source));
                await waitForPrintAssets(printed);
                layout(printed, shareSheets(entries), true);
                await waitForPrintAssets(printed);
                await new Promise((resolve, reject) => {
                    requestAnimationFrame(() => {
                        try {
                            // Where the canary could not tell, a print dialog that never opened
                            // (no beforeprint) means the host ignored the call: undo the preparation.
                            let opened = false;
                            const open = () => { opened = true; };
                            window.addEventListener("beforeprint", open, {once: true});
                            window.print();
                            window.removeEventListener("beforeprint", open);
                            if (!opened && globalThis.obsCapabilities?.undecided("printing")) {
                                finishPrint();
                                reject(new Error(globalThis.obsCapabilities?.fail("printing",
                                    "window.print() returned without opening the print dialog (no beforeprint)")));
                            } else resolve();
                        } catch (error) {
                            finishPrint();
                            reject(error);
                        }
                    });
                });
            } catch (error) {
                finishPrint();
                throw error;
            }
        })().finally(() => {
            exportPending = null;
        });
        return exportPending;
    };
    // The reader scrolls to its top after this event and then places the open chapter (artifact.js).
    document.addEventListener("obs-chapter-change", (event) => {
        if (event.detail?.adopted) return;
        neighbours.clear();
        renderScreen("chapter");
    });
    document.addEventListener("obs-chapter-content-changing", () => {
        if (!paged) return;
        holdOpenChapter();
        move(() => {
            restoreLive();
            screen.replaceChildren();
        });
    });
    document.addEventListener("obs-chapter-content-ready", () => renderScreen());
    document.addEventListener("obs-artifact-filter", measureAgain);
    let tableLayoutRestored = false;
    document.addEventListener("obs-table-before-change", (event) => {
        if (!paged || moving || !screen.contains(event.target)) return;
        // A table that is whole on its sheet changes where it stands.
        tableLayoutRestored = true;
        if (wholeSection() || ![...originalChildren.keys()].some((node) => event.target.contains(node))) return;
        holdOpenChapter();
        focusBefore = move(() => {
            restoreLive();
            screen.replaceChildren();
        });
    });
    document.addEventListener("obs-table-change", (event) => {
        if (event.detail?.reason === "detail-selection") return;
        if (tableLayoutRestored) {
            tableLayoutRestored = false;
            renderScreen(event.detail?.reason === "row-details" ? "row-details" : "", true);
        } else refreshSheets("table-change");
    });
    document.addEventListener("obs-table-definition-change", () => renderScreen());
    // part live-source {
    // A live table's rows lay out again as a new query's do (generic-tables.md, Projection), but nobody asked
    // for them now, so they wait for a reader at work.
    document.addEventListener("obs-table-rows-change", () => renderScreen("", true));
    // } part live-source
    document.addEventListener("obs-section-toggle", refreshSheets);
    reader.addEventListener("load", (event) => {
        if (event.target.tagName === "IMG" && !event.target.closest(".resource-icon") && paged) {
            renderScreen("", true);
        }
    }, true);
    window.addEventListener("resize", refreshSheets);
    // part style-relayout {
    // A theme the reader chooses lays the sheets out again in its fonts and spacing, its page
    // numbers measured again (artifact-ui.md, Styling).
    new MutationObserver(measureAgain).observe(root, {attributes: true, attributeFilter: ["data-style"]});
    // } part style-relayout
    document.addEventListener("keydown", event => {
        if (!(event.ctrlKey || event.metaKey) || event.altKey || event.key.toLowerCase() !== "p") return;
        event.preventDefault();
        exportPDF().catch(showExportError);
    });
    window.addEventListener("beforeprint", () => {
        if (!printing) {
            try {
                preparePrint();
            } catch (error) {
                finishPrint();
                showError(error);
            }
        }
    });
    window.addEventListener("afterprint", finishPrint);
    globalThis.obsPages = {
        setPaged, exportPDF, placeOpenChapter,
        adopt,
        // The chapters on the sheet of the chapter ``slug`` in the paged view, or nothing where it stands alone.
        sharing: (slug) => paged ? sharedPages.get(slug) : undefined,
        get printMediaBoxes() {
            return printMediaBoxes.map((box) => ({...box}));
        },
    };
    setPaged(data.reading.layout === "paged");
})();
