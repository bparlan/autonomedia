// frontend/static/brand_usage.js
//
// The Brands page's "Brand use" panel, from GET /api/brands/usage:
// ideas that type a brand handle by hand (convert them to tokens), the
// missing handles those ideas need most (fill these first), and typed
// handles no brand matches (add them as brands).

import { useBrandTokens } from './idea_edit.js';
import { confirmAction, noticeAction } from './ui.js';

const FILL_SHOWN = 6;

function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined) node.textContent = text;
    return node;
}

function button(label, aria, onClick) {
    const node = el('button', '', label);
    node.type = 'button';
    node.setAttribute('aria-label', aria);
    node.addEventListener('click', onClick);
    return node;
}

export async function loadBrandUsage() {
    try {
        const response = await fetch('/api/brands/usage');
        return response.ok ? await response.json() : null;
    } catch {
        return null;
    }
}

// One brand's usage row, matched case-insensitively by key.
export function brandUsageFor(usage, key) {
    return (usage?.brands || []).find((row) => row.key.toLowerCase() === key.toLowerCase()) || null;
}

function typedIdeas(usage) {
    const ideas = new Map();
    for (const brand of usage.brands) {
        for (const row of brand.typed_ideas) {
            const entry = ideas.get(row.idea_id) || { ...row, mentions: [] };
            entry.mentions.push(...row.mentions);
            ideas.set(row.idea_id, entry);
        }
    }
    return [...ideas.values()];
}

async function convertAll(ideas, onChanged) {
    const yes = await confirmAction({
        title: `Use brand tokens in ${ideas.length} ideas?`,
        message: 'Each typed handle that matches a brand becomes its {{brand:key}} token. '
            + 'Drafts keep their current text; redraft an idea from its row when you want '
            + 'the new wording. Nothing is posted.',
        confirmLabel: `Convert ${ideas.length}`,
    });
    if (!yes) return;
    const failed = [];
    for (const idea of ideas) {
        const response = await fetch(`/api/ideas/${encodeURIComponent(idea.idea_id)}/brand-tokens`, {
            method: 'POST',
        }).catch(() => null);
        if (!response?.ok) failed.push(idea.topic || idea.idea_id);
    }
    if (failed.length) {
        await noticeAction({ title: 'Some ideas were not converted', message: failed.join(', ') });
    }
    await onChanged();
}

function typedSection(usage, onChanged) {
    const ideas = typedIdeas(usage);
    const section = el('section', 'brand-use-block');
    section.setAttribute('aria-label', 'Typed handles');
    const head = el('div', 'brand-use-head');
    head.append(el('h3', '', 'Typed by hand'));
    if (!ideas.length) {
        section.append(head, el('p', 'muted', 'Every idea names its brands with tokens.'));
        return section;
    }
    head.append(button(
        `Use tokens in all ${ideas.length}`,
        `Use brand tokens in all ${ideas.length} ideas`,
        () => convertAll(ideas, onChanged),
    ));
    const note = el('p', 'muted', `${ideas.length} ideas type a brand handle, which then goes out verbatim on every platform.`);
    const list = el('ul', 'brand-use-list');
    for (const idea of ideas) {
        const item = el('li');
        item.append(
            el('span', 'brand-use-topic', idea.topic || idea.idea_id),
            el('span', 'muted-id', idea.idea_id),
            el('code', 'muted', [...new Set(idea.mentions)].join(' ')),
            button('Use tokens', `Use brand tokens in ${idea.topic || idea.idea_id}`, async (event) => {
                event.currentTarget.disabled = true;
                try {
                    await useBrandTokens(idea.idea_id);
                } catch (err) {
                    await noticeAction({ title: 'Could not use brand tokens', message: err.message });
                }
                await onChanged();
            }),
        );
        list.append(item);
    }
    section.append(head, note, list);
    return section;
}

function fillSection(usage) {
    const section = el('section', 'brand-use-block');
    section.setAttribute('aria-label', 'Handles to fill first');
    section.append(el('h3', '', 'Fill these handles first'));
    if (!usage.fill_first.length) {
        section.append(el('p', 'muted', 'Every brand your ideas use has a handle on each platform they target.'));
        return section;
    }
    // Grouped by brand: one line per brand, platforms in order of need.
    const groups = new Map();
    for (const row of usage.fill_first) {
        const group = groups.get(row.key) || { name: row.display_name, ideas: 0, platforms: [] };
        group.ideas = Math.max(group.ideas, row.ideas);
        group.platforms.push(row.platform);
        groups.set(row.key, group);
    }
    const list = el('ul', 'brand-use-list');
    for (const [key, group] of [...groups].slice(0, FILL_SHOWN)) {
        const item = el('li');
        item.append(
            el('span', 'brand-use-topic', group.name),
            el('span', 'muted', `${group.platforms.join(', ')} · used by ${group.ideas} idea${group.ideas === 1 ? '' : 's'}`),
        );
        item.dataset.brand = key;
        list.append(item);
    }
    if (groups.size > FILL_SHOWN) list.append(el('li', 'muted', `+${groups.size - FILL_SHOWN} more brands`));
    section.append(
        list,
        el('p', 'muted', 'Without a handle the token becomes the brand hashtag on that platform. Cells marked "needed" in the table are these.'),
    );
    return section;
}

function untrackedSection(usage, onAddBrand) {
    if (!usage.untracked.length) return null;
    const section = el('section', 'brand-use-block');
    section.setAttribute('aria-label', 'Handles with no brand');
    section.append(el('h3', '', 'Handles with no brand'));
    const list = el('ul', 'brand-use-list');
    for (const row of usage.untracked) {
        const item = el('li');
        const key = row.mention.replace(/^@/, '').split('@')[0];
        item.append(
            el('code', '', row.mention),
            el('span', 'muted', `in ${row.ideas.length} idea${row.ideas.length === 1 ? '' : 's'}`),
            button('Add as brand', `Add ${row.mention} as a brand`, () => onAddBrand(key)),
        );
        list.append(item);
    }
    section.append(list);
    return section;
}

export function renderBrandUsage(usage, { onChanged, onAddBrand }) {
    const host = document.getElementById('brand-usage');
    if (!host) return;
    host.replaceChildren();
    if (!usage) {
        host.append(el('p', 'muted', 'Brand use could not be loaded.'));
        return;
    }
    const parts = [typedSection(usage, onChanged), fillSection(usage), untrackedSection(usage, onAddBrand)];
    host.append(...parts.filter(Boolean));
}
