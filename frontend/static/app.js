// frontend/static/app.js

function indicator(name, status) {
    const row = document.createElement('div');
    row.className = 'indicator';
    const dot = document.createElement('span');
    dot.className = `dot ${status}`;
    const text = document.createElement('span');
    text.textContent = `${name}: ${status}`;
    row.append(dot, text);
    return row;
}

async function updateHealth() {
    const grid = document.getElementById('health-grid');
    const versionLine = document.getElementById('rail-version');
    try {
        const response = await fetch('/api/health');
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        // Shape: {version, increment, db, runtime, tests, src}
        versionLine.textContent = `version ${data.version} · ${data.increment}`;
        grid.innerHTML = '';
        for (const section of ['db', 'runtime', 'tests', 'src']) {
            grid.appendChild(indicator(section, data[section] || 'unknown'));
        }
    } catch (err) {
        grid.innerHTML = '';
        grid.appendChild(indicator('health', 'unknown'));
        versionLine.textContent = `version unknown · ${err.message}`;
    }
}

function statusSummary(rows) {
    const operable = rows.filter((row) => row.connectable !== false);
    const green = operable.filter((row) => row.status === 'green').length;
    if (!operable.length) return { text: 'No platforms configured', tone: 'warning' };
    if (green === operable.length) {
        return { text: `All ${operable.length} supported platforms connected`, tone: 'healthy' };
    }
    return { text: `${green} of ${operable.length} supported connected`, tone: 'warning' };
}

function renderRoster(rows) {
    const roster = document.getElementById('connection-roster');
    roster.innerHTML = '';
    if (!rows.length) {
        const empty = document.createElement('div');
        empty.className = 'connection';
        empty.textContent = 'No platforms yet';
        roster.appendChild(empty);
        return;
    }
    for (const row of rows) {
        const entry = document.createElement('div');
        entry.className = 'connection';
        const dot = document.createElement('span');
        dot.className = `dot ${row.status}`;
        dot.setAttribute('aria-label', row.status);
        const text = document.createElement('span');
        text.textContent = `${row.platform}: ${row.status}`;
        if (row.connectable === false) {
            text.title = 'declared platform, no connector yet';
        } else {
            text.title = row.verified_at
                ? `account ${row.handle || 'unknown'} · verified ${row.verified_at}`
                : 'never verified';
        }
        entry.append(dot, text);
        roster.appendChild(entry);
    }
}

function renderRailStatus(rows) {
    const badge = document.getElementById('rail-status');
    const summary = statusSummary(rows);
    badge.textContent = summary.text;
    badge.className = `status-badge rail-status ${summary.tone}`;
}

function actionButton(row, action, text, extraClass) {
    const button = document.createElement('button');
    button.type = 'button';
    button.dataset.action = action;
    button.dataset.platform = row.platform;
    button.textContent = text;
    button.setAttribute('aria-label', `${text} ${row.label || row.platform}`);
    if (extraClass) button.className = extraClass;
    return button;
}

function platformCard(row, typedHandles) {
    const card = document.createElement('div');
    card.className = 'platform-card';
    card.dataset.platform = row.platform;

    const heading = document.createElement('h3');
    heading.textContent = row.label || row.platform;
    card.appendChild(heading);

    if (row.blurb) {
        const blurb = document.createElement('p');
        blurb.className = 'muted';
        blurb.textContent = row.blurb;
        card.appendChild(blurb);
    }

    const status = document.createElement('div');
    status.className = 'platform-status';
    status.setAttribute('role', 'status');
    status.setAttribute('aria-live', 'polite');

    if (row.connectable === false) {
        // Declared, not enabled: a label and a note, never controls for a
        // connector that does not exist.
        card.classList.add('planned');
        status.appendChild(indicator('status', row.status));
        const note = document.createElement('span');
        note.className = 'muted';
        note.textContent = 'No connector yet - status only.';
        status.appendChild(note);
        card.appendChild(status);
        return card;
    }

    status.appendChild(indicator('status', row.status));
    const account = document.createElement('span');
    account.className = 'muted';
    account.textContent = row.handle ? `account ${row.handle}` : 'no account recorded';
    const verified = document.createElement('span');
    verified.className = 'muted';
    verified.textContent = row.verified_at
        ? `verified ${row.verified_at}`
        : 'never verified';
    const path = document.createElement('span');
    path.className = 'muted';
    path.textContent = row.profile_path;
    path.title = row.profile_path;
    status.append(account, verified, path);
    card.appendChild(status);

    const group = document.createElement('div');
    group.className = 'form-group';
    const label = document.createElement('label');
    label.htmlFor = `handle-${row.platform}`;
    label.textContent = 'Account handle';
    const input = document.createElement('input');
    input.type = 'text';
    input.id = `handle-${row.platform}`;
    input.dataset.handle = row.platform;
    input.placeholder = row.handle_placeholder || '';
    input.value = typedHandles[row.platform] ?? row.handle ?? '';
    group.append(label, input);
    card.appendChild(group);

    const actions = document.createElement('div');
    actions.className = 'platform-actions';
    actions.append(
        actionButton(row, 'connect', 'Connect'),
        actionButton(row, 'refresh', 'Refresh'),
        actionButton(row, 'remove', 'Remove', 'danger')
    );
    card.appendChild(actions);
    return card;
}

function renderPlatformCards(rows) {
    const grid = document.getElementById('platform-grid');
    // Keep a half-typed handle across the periodic refresh.
    const typed = {};
    for (const input of grid.querySelectorAll('[data-handle]')) {
        typed[input.dataset.handle] = input.value;
    }
    grid.replaceChildren(...rows.map((row) => platformCard(row, typed)));
}

function renderPlatformOptions(rows) {
    for (const id of ['ideas-platform', 'contents-platform']) {
        const select = document.getElementById(id);
        if (!select) continue;
        const current = select.value;
        select.replaceChildren(new Option('All platforms', ''));
        for (const row of rows) {
            select.appendChild(new Option(row.platform, row.platform));
        }
        if ([...select.options].some((option) => option.value === current)) {
            select.value = current;
        }
    }
}

async function loadConnections() {
    const roster = document.getElementById('connection-roster');
    try {
        const response = await fetch('/api/connections');
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const rows = await response.json();
        renderRoster(rows);
        renderRailStatus(rows);
        renderPlatformCards(rows);
        renderPlatformOptions(rows);
    } catch (err) {
        roster.innerHTML = '';
        roster.appendChild(indicator('connections', 'unknown'));
        const badge = document.getElementById('rail-status');
        badge.textContent = `Connection status unknown: ${err.message}`;
        badge.className = 'status-badge rail-status warning';
    }
}

async function connectPlatform(platform, button) {
    const card = button.closest('.platform-card');
    const input = card.querySelector('[data-handle]');
    const handle = input.value.trim();
    if (!handle) {
        alert(`Enter your ${platform} handle before connecting.`);
        input.focus();
        return;
    }
    const status = card.querySelector('.platform-status');
    button.disabled = true;
    status.textContent = `Waiting for ${platform} sign-in in the browser window...`;
    try {
        const response = await fetch(`/api/connections/${platform}/connect`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ handle }),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || `HTTP ${response.status}`);
        await loadConnections();
    } catch (err) {
        status.textContent = `Connect failed: ${err.message}`;
    } finally {
        button.disabled = false;
    }
}

async function refreshPlatform(platform, button) {
    button.disabled = true;
    try {
        const response = await fetch(`/api/connections/${platform}/refresh`, {
            method: 'POST',
        });
        if (!response.ok) {
            const detail = await response.json().catch(() => ({}));
            throw new Error(detail.detail || `HTTP ${response.status}`);
        }
        await loadConnections();
    } catch (err) {
        alert(`Refresh failed: ${err.message}`);
    } finally {
        button.disabled = false;
    }
}

async function removePlatform(platform, button) {
    const ok = confirm(
        `Remove ${platform}? This wipes its local browser profile and recorded account.`,
    );
    if (!ok) return;
    button.disabled = true;
    try {
        const response = await fetch(`/api/connections/${platform}?confirm=true`, {
            method: 'DELETE',
        });
        if (!response.ok) {
            const detail = await response.json().catch(() => ({}));
            throw new Error(detail.detail || `HTTP ${response.status}`);
        }
        await loadConnections();
    } catch (err) {
        alert(`Remove failed: ${err.message}`);
        button.disabled = false;
    }
}

async function createIdea() {
    const topicInput = document.getElementById('topic-input');
    const contentInput = document.getElementById('content-input');
    const createPlatformsInput = document.getElementById('create-platforms-input');
    const createOutputPre = document.getElementById('create-output-pre');
    const createBtn = document.getElementById('create-btn');

    const topic = topicInput.value.trim();
    const content = contentInput.value.trim();
    if (!topic || !content) {
        alert("Please enter topic and content");
        return;
    }

    const platformsText = createPlatformsInput.value.trim();
    const platforms = platformsText ? platformsText.split(',').map(s => s.trim()).filter(Boolean) : null;

    createBtn.disabled = true;
    createOutputPre.textContent = `Creating idea "${topic}"...`;

    try {
        const response = await fetch('/api/ideas', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ topic, content, platforms })
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || `HTTP ${response.status}`);
        createOutputPre.textContent = JSON.stringify(result, null, 2);
        document.getElementById('idea-id-input').value = result.idea_id;
        updateHealth();
        loadIdeas();
        loadContents();
    } catch (err) {
        createOutputPre.textContent = `Error: ${err.message}`;
    } finally {
        createBtn.disabled = false;
    }
}

function formatPreview(result, outputPre) {
    if (!result.dry_run) {
        outputPre.textContent = 'Server returned a non-preview response.';
        return;
    }
    outputPre.textContent = '';
    const header = document.createElement('div');
    header.textContent = `Dry-run preview for idea ${result.idea_id} - nothing posted online.`;
    outputPre.appendChild(header);
    for (const [platform, entry] of Object.entries(result.results || {})) {
        const section = document.createElement('div');
        section.style.marginTop = '0.75rem';
        const title = document.createElement('strong');
        title.textContent = platform;
        const body = document.createElement('div');
        body.textContent = entry.rewrite || entry.error || '';
        body.style.whiteSpace = 'pre-wrap';
        section.appendChild(title);
        section.appendChild(body);
        outputPre.appendChild(section);
    }
}

async function triggerPost() {
    const ideaIdInput = document.getElementById('idea-id-input');
    const platformsInput = document.getElementById('platforms-input');
    const outputPre = document.getElementById('output-pre');
    const triggerBtn = document.getElementById('trigger-btn');
    
    const ideaId = ideaIdInput.value.trim();
    if (!ideaId) {
        alert("Please enter an Idea ID");
        return;
    }
    
    const platformsText = platformsInput.value.trim();
    const platforms = platformsText ? platformsText.split(',').map(s => s.trim()) : null;
    
    triggerBtn.disabled = true;
    outputPre.textContent = `Previewing rewrites for ${ideaId} (dry-run)...`;
    
    try {
        const response = await fetch(`/api/ideas/${ideaId}/preview`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ platforms: platforms })
        });
        
        const result = await response.json();
        formatPreview(result, outputPre);
    } catch (err) {
        outputPre.textContent = `Error: ${err.message}`;
    } finally {
        triggerBtn.disabled = false;
        // Refresh health status in case database or environment changed
        updateHealth();
    }
}

// Sidebar navigation: swap views without a page reload.
const VIEW_NAMES = ['ideas', 'contents', 'platforms', 'scheduler'];

function switchView(viewName) {
    for (const name of VIEW_NAMES) {
        const section = document.getElementById(`view-${name}`);
        const button = document.querySelector(`.nav-item[data-view="${name}"]`);
        if (name === viewName) {
            section.hidden = false;
            button.setAttribute('aria-current', 'page');
        } else {
            section.hidden = true;
            button.removeAttribute('aria-current');
        }
    }
    document.body.classList.remove('nav-open');
    document.getElementById('nav-toggle').setAttribute('aria-expanded', 'false');
    if (viewName === 'platforms') {
        loadConnections();
    } else if (viewName === 'contents') {
        loadContents();
    }
}

async function setApproval(ideaId, platform, verified, button) {
    button.disabled = true;
    try {
        const response = await fetch(`/api/ideas/${encodeURIComponent(ideaId)}/approve`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ platform, verified }),
        });
        if (!response.ok) {
            const detail = await response.json().catch(() => ({}));
            throw new Error(detail.detail || `HTTP ${response.status}`);
        }
        await loadIdeas();
    } catch (err) {
        button.disabled = false;
        alert(`Approval failed: ${err.message}`);
    }
}

async function publishIdea(ideaId, platform, button) {
    button.disabled = true;
    try {
        const response = await fetch(`/api/ideas/${encodeURIComponent(ideaId)}/publish`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ platform }),
        });
        if (!response.ok) {
            const detail = await response.json().catch(() => ({}));
            throw new Error(detail.detail || `HTTP ${response.status}`);
        }
        // The attempt runs after this response; poll until it settles.
        setTimeout(loadIdeas, 800);
    } catch (err) {
        button.disabled = false;
        alert(`Publish failed: ${err.message}`);
    }
}

function formatWhen(value) {
    if (!value) return '—';
    const text = String(value);
    const parsed = text.includes('T') ? text : `${text.replace(' ', 'T')}Z`;
    const date = new Date(parsed);
    return Number.isNaN(date.getTime()) ? text : date.toLocaleString();
}

function statusChip(status) {
    const chip = document.createElement('span');
    chip.className = `chip ${status || 'unknown'}`;
    chip.textContent = status || 'unknown';
    return chip;
}

function platformPills(idea) {
    const wrap = document.createElement('div');
    wrap.className = 'platform-list';
    const platforms = Array.isArray(idea.platforms) ? idea.platforms : [];
    const verification = idea.verification_status || {};
    for (const platform of platforms) {
        const entry = verification[platform];
        const verified = Boolean(entry && typeof entry === 'object' ? entry.verified : entry);
        const pill = document.createElement('span');
        pill.className = `platform-pill${verified ? ' verified' : ''}`;
        pill.textContent = platform;
        pill.title = verified ? `${platform}: approved` : `${platform}: not approved`;
        wrap.appendChild(pill);
    }
    if (!platforms.length) {
        const muted = document.createElement('span');
        muted.className = 'muted';
        muted.textContent = 'none';
        wrap.appendChild(muted);
    }
    return wrap;
}

function metaEntry(list, label, value) {
    const dt = document.createElement('dt');
    dt.textContent = label;
    const dd = document.createElement('dd');
    if (value instanceof Node) {
        dd.appendChild(value);
    } else {
        dd.textContent = value;
    }
    list.append(dt, dd);
}

function buildPlatformControls(idea) {
    const wrap = document.createElement('div');
    wrap.className = 'row-actions';
    const platforms = Array.isArray(idea.platforms) ? idea.platforms : [];
    const verification = idea.verification_status || {};
    const latest = idea.latest_posts && typeof idea.latest_posts === 'object'
        ? idea.latest_posts
        : {};
    if (!platforms.length) {
        const muted = document.createElement('span');
        muted.className = 'muted';
        muted.textContent = 'No target platforms.';
        wrap.appendChild(muted);
        return wrap;
    }
    for (const platform of platforms) {
        const group = document.createElement('div');
        group.className = 'platform-control';
        const entry = verification[platform];
        const verified = Boolean(entry && typeof entry === 'object' ? entry.verified : entry);
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = `${platform}: ${verified ? 'approved' : 'approve'}`;
        button.setAttribute('aria-pressed', String(verified));
        button.setAttribute(
            'aria-label',
            `${verified ? 'Revoke' : 'Approve'} ${platform} for idea ${idea.id}`
        );
        button.addEventListener('click', () => setApproval(idea.id, platform, !verified, button));
        group.appendChild(button);
        if (verified && idea.status === 'ready_to_post') {
            const publish = document.createElement('button');
            publish.type = 'button';
            publish.textContent = `publish ${platform}`;
            publish.setAttribute('aria-label', `Publish idea ${idea.id} on ${platform}`);
            publish.addEventListener('click', () => publishIdea(idea.id, platform, publish));
            group.appendChild(publish);
        }
        const attempt = latest[platform];
        const note = document.createElement('div');
        note.className = `attempt-note${attempt ? ` ${attempt.status}` : ''}`;
        note.textContent = attempt
            ? `${attempt.status}${attempt.error_log ? `: ${attempt.error_log}` : ''}`
            : 'no attempts';
        group.appendChild(note);
        wrap.appendChild(group);
    }
    return wrap;
}

function buildIdeaDetailRow(idea, expanded) {
    const detail = document.createElement('tr');
    detail.className = 'detail-row';
    detail.id = `idea-detail-${idea.id}`;
    detail.hidden = !expanded;
    const cell = document.createElement('td');
    cell.colSpan = 6;
    const grid = document.createElement('div');
    grid.className = 'detail-grid';

    const left = document.createElement('div');
    const bodyTitle = document.createElement('h4');
    bodyTitle.textContent = 'Base content';
    const body = document.createElement('div');
    body.className = 'draft-body';
    body.textContent = idea.base_content || '(no base content)';
    const meta = document.createElement('dl');
    meta.className = 'meta-list';
    metaEntry(meta, 'ID', idea.id);
    metaEntry(meta, 'Type', idea.type || 'idea');
    metaEntry(meta, 'Topic', idea.topic || '(untitled)');
    if (idea.batch_id) metaEntry(meta, 'Batch', idea.batch_id);
    if (idea.link_url) {
        if (/^https?:\/\//i.test(idea.link_url)) {
            const link = document.createElement('a');
            link.href = idea.link_url;
            link.target = '_blank';
            link.rel = 'noopener noreferrer';
            link.textContent = idea.link_url;
            metaEntry(meta, 'Link', link);
        } else {
            metaEntry(meta, 'Link', idea.link_url);
        }
    }
    const hashtags = Array.isArray(idea.hashtags) ? idea.hashtags : [];
    if (hashtags.length) metaEntry(meta, 'Hashtags', hashtags.join(' '));
    let mentionText = '';
    if (Array.isArray(idea.mentions)) {
        mentionText = idea.mentions.join(', ');
    } else if (idea.mentions && typeof idea.mentions === 'object') {
        mentionText = Object.entries(idea.mentions)
            .map(([platform, handle]) => `${platform}: ${handle}`)
            .join(', ');
    }
    if (mentionText) metaEntry(meta, 'Mentions', mentionText);
    metaEntry(meta, 'Created', formatWhen(idea.created_at));
    left.append(bodyTitle, body, meta);

    const right = document.createElement('div');
    const controlsTitle = document.createElement('h4');
    controlsTitle.textContent = 'Platform controls';
    right.append(controlsTitle, buildPlatformControls(idea));

    grid.append(left, right);
    cell.appendChild(grid);
    detail.appendChild(cell);
    return detail;
}

function ideaQuery() {
    const params = new URLSearchParams();
    const q = document.getElementById('ideas-search').value.trim();
    const status = document.getElementById('ideas-status').value;
    const platform = document.getElementById('ideas-platform').value;
    const batch = document.getElementById('ideas-batch').value.trim();
    if (q) params.set('q', q);
    if (status) params.set('status', status);
    if (platform) params.set('platform', platform);
    if (batch) params.set('batch_id', batch);
    return params;
}

const expandedIdeas = new Set();

let ideasPoll = null;

function scheduleIdeasPoll(ideas) {
    clearTimeout(ideasPoll);
    if (ideas.some((idea) => idea.status === 'publishing')) {
        ideasPoll = setTimeout(loadIdeas, 2000);
    }
}

async function loadIdeas() {
    const tbody = document.getElementById('ideas-tbody');
    tbody.innerHTML = '';
    try {
        const params = ideaQuery();
        const suffix = params.toString() ? `?${params}` : '';
        const response = await fetch(`/api/ideas${suffix}`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const ideas = await response.json();
        if (!ideas.length) {
            const row = document.createElement('tr');
            const cell = document.createElement('td');
            cell.colSpan = 6;
            cell.textContent = 'No ideas match these filters.';
            row.appendChild(cell);
            tbody.appendChild(row);
            return;
        }
        for (const idea of ideas) {
            const row = document.createElement('tr');
            const topicCell = document.createElement('td');
            const topicButton = document.createElement('button');
            topicButton.type = 'button';
            topicButton.className = 'topic-link';
            topicButton.textContent = idea.topic || '(untitled)';
            topicButton.setAttribute('aria-expanded', String(expandedIdeas.has(idea.id)));
            topicButton.setAttribute('aria-controls', `idea-detail-${idea.id}`);
            topicButton.addEventListener('click', () => {
                const detail = document.getElementById(`idea-detail-${idea.id}`);
                if (!detail) return;
                detail.hidden = !detail.hidden;
                topicButton.setAttribute('aria-expanded', String(!detail.hidden));
                if (detail.hidden) expandedIdeas.delete(idea.id);
                else expandedIdeas.add(idea.id);
            });
            const shortId = document.createElement('span');
            shortId.className = 'muted-id';
            shortId.textContent = idea.id;
            shortId.title = idea.id;
            topicCell.append(topicButton, shortId);

            const typeCell = document.createElement('td');
            typeCell.textContent = idea.type || 'idea';
            const platformsCell = document.createElement('td');
            platformsCell.appendChild(platformPills(idea));
            const draftsCell = document.createElement('td');
            const total = Array.isArray(idea.platforms) ? idea.platforms.length : 0;
            draftsCell.textContent = `${idea.draft_platforms || 0}/${total}`;
            draftsCell.title = idea.latest_draft_at
                ? `latest draft ${formatWhen(idea.latest_draft_at)}`
                : 'no drafts yet';
            const statusCell = document.createElement('td');
            statusCell.appendChild(statusChip(idea.status));
            const updatedCell = document.createElement('td');
            updatedCell.textContent = formatWhen(idea.latest_draft_at || idea.created_at);
            row.append(topicCell, typeCell, platformsCell, draftsCell, statusCell, updatedCell);
            tbody.appendChild(row);
            tbody.appendChild(buildIdeaDetailRow(idea, expandedIdeas.has(idea.id)));
        }
        scheduleIdeasPoll(ideas);
    } catch (err) {
        const row = document.createElement('tr');
        const cell = document.createElement('td');
        cell.colSpan = 6;
        cell.textContent = `Error: ${err.message}`;
        row.appendChild(cell);
        tbody.appendChild(row);
    }
}

function contentsQuery() {
    const params = new URLSearchParams();
    if (document.getElementById('contents-latest-only').checked) {
        params.set('latest_only', 'true');
    }
    const q = document.getElementById('contents-search').value.trim();
    const platform = document.getElementById('contents-platform').value;
    const status = document.getElementById('contents-status').value;
    if (q) params.set('q', q);
    if (platform) params.set('platform', platform);
    if (status) params.set('status', status);
    return params;
}

async function setContentState(contentId, action, button) {
    button.disabled = true;
    try {
        const response = await fetch(
            `/api/contents/${encodeURIComponent(contentId)}/${action}`,
            { method: 'POST' },
        );
        const result = await response.json().catch(() => ({}));
        if (!response.ok) throw new Error(result.detail || `HTTP ${response.status}`);
        await loadContents();
    } catch (err) {
        alert(`${action} failed: ${err.message}`);
        button.disabled = false;
    }
}

async function loadContents() {
    const tbody = document.getElementById('contents-tbody');
    tbody.innerHTML = '';
    try {
        const params = contentsQuery();
        const suffix = params.toString() ? `?${params}` : '';
        const response = await fetch(`/api/contents${suffix}`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const rows = await response.json();
        if (!rows.length) {
            const row = document.createElement('tr');
            const cell = document.createElement('td');
            cell.colSpan = 6;
            cell.textContent = 'No drafts match these filters.';
            row.appendChild(cell);
            tbody.appendChild(row);
            return;
        }
        for (const draft of rows) {
            const row = document.createElement('tr');
            const topicCell = document.createElement('td');
            const topic = document.createElement('div');
            topic.textContent = draft.idea_topic || draft.idea_id;
            const ideaId = document.createElement('span');
            ideaId.className = 'muted-id';
            ideaId.textContent = draft.idea_id;
            ideaId.title = draft.idea_id;
            topicCell.append(topic, ideaId);
            const platformCell = document.createElement('td');
            platformCell.textContent = draft.platform;
            const statusCell = document.createElement('td');
            statusCell.appendChild(statusChip(draft.draft_status));

            const bodyCell = document.createElement('td');
            const body = document.createElement('div');
            body.className = 'draft-body';
            body.textContent = draft.body;
            bodyCell.appendChild(body);
            const bodyActions = document.createElement('div');
            bodyActions.className = 'row-actions';
            if (draft.is_latest) {
                const editBtn = document.createElement('button');
                editBtn.type = 'button';
                editBtn.textContent = 'Edit';
                editBtn.setAttribute('aria-label', `Edit draft for ${draft.idea_id} on ${draft.platform}`);
                editBtn.addEventListener('click', () => toggleDraftEditor(bodyCell, draft));
                bodyActions.appendChild(editBtn);
                const checkBtn = document.createElement('button');
                checkBtn.type = 'button';
                checkBtn.textContent = 'Composer check';
                checkBtn.setAttribute(
                    'aria-label',
                    `Type the ${draft.platform} draft for ${draft.idea_id} into its composer without submitting`,
                );
                checkBtn.addEventListener('click', () => runComposerCheck(draft.idea_id, draft.platform, checkBtn));
                bodyActions.appendChild(checkBtn);
            } else {
                const stale = document.createElement('span');
                stale.className = 'muted';
                stale.textContent = 'superseded';
                bodyActions.appendChild(stale);
            }
            bodyCell.appendChild(bodyActions);

            const specCell = document.createElement('td');
            const spec = document.createElement('div');
            spec.textContent = draft.spec_id;
            const source = document.createElement('span');
            source.className = 'muted-id';
            source.textContent = `${draft.provider}/${draft.model}`;
            specCell.append(spec, source);

            const actionsCell = document.createElement('td');
            const actions = document.createElement('div');
            actions.className = 'row-actions';
            const stateAction = draft.draft_status === 'draft'
                ? 'approve'
                : draft.draft_status === 'paused'
                    ? 'resume'
                    : 'pause';
            const stateButton = document.createElement('button');
            stateButton.type = 'button';
            stateButton.textContent = stateAction === 'approve'
                ? 'Approve'
                : stateAction === 'pause'
                    ? 'Pause'
                    : 'Resume';
            stateButton.setAttribute(
                'aria-label',
                `${stateButton.textContent} ${draft.spec_id} for ${draft.idea_id} on ${draft.platform}`,
            );
            stateButton.addEventListener('click', () => setContentState(draft.id, stateAction, stateButton));
            actions.appendChild(stateButton);
            actionsCell.appendChild(actions);

            row.append(topicCell, platformCell, statusCell, bodyCell, specCell, actionsCell);
            tbody.appendChild(row);
        }
    } catch (err) {
        const row = document.createElement('tr');
        const cell = document.createElement('td');
        cell.colSpan = 6;
        cell.textContent = `Error: ${err.message}`;
        row.appendChild(cell);
        tbody.appendChild(row);
    }
}

function toggleDraftEditor(cell, draft) {
    const existing = cell.querySelector('.draft-editor');
    if (existing) {
        existing.remove();
        return;
    }
    const textarea = document.createElement('textarea');
    textarea.className = 'draft-editor';
    textarea.value = draft.body;
    textarea.setAttribute('aria-label', `Draft body for ${draft.idea_id} on ${draft.platform}`);
    const save = document.createElement('button');
    save.type = 'button';
    save.textContent = 'Save as new spec';
    save.addEventListener('click', async () => {
        save.disabled = true;
        try {
            const response = await fetch(
                `/api/contents/${encodeURIComponent(draft.idea_id)}/${encodeURIComponent(draft.platform)}`,
                {
                    method: 'PUT',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ body: textarea.value }),
                },
            );
            const result = await response.json();
            if (!response.ok) throw new Error(result.detail || `HTTP ${response.status}`);
            await loadContents();
        } catch (err) {
            save.disabled = false;
            alert(`Save failed: ${err.message}`);
        }
    });
    cell.append(textarea, save);
}

// Composer check: type one stored draft into the real post box, never submit.
function resetComposerPanel(platform) {
    document.getElementById('composer-check').hidden = false;
    document.getElementById('composer-platform').textContent = platform;
    document.getElementById('composer-draft').textContent = '\u2026';
    document.getElementById('composer-observed').textContent = '\u2026';
    const image = document.getElementById('composer-image');
    image.hidden = true;
    image.removeAttribute('src');
    return document.getElementById('composer-note');
}

async function runComposerCheck(ideaId, platform, button) {
    const note = resetComposerPanel(platform);
    note.className = 'composer-note muted';
    note.textContent = `Typing the stored draft into ${platform}'s composer. Nothing is submitted.`;
    button.disabled = true;
    try {
        const response = await fetch(`/api/ideas/${encodeURIComponent(ideaId)}/compose`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ platform }),
        });
        const result = await response.json();
        if (!response.ok) throw new Error(result.detail || `HTTP ${response.status}`);
        renderComposerCheck(result);
    } catch (err) {
        note.className = 'composer-note error';
        note.textContent = `Composer check failed: ${err.message}`;
    } finally {
        button.disabled = false;
    }
}

function renderComposerCheck(result) {
    const note = document.getElementById('composer-note');
    const attempt = result.attempt;
    document.getElementById('composer-draft').textContent =
        result.draft ? result.draft.body : '(no draft recorded for this attempt)';
    document.getElementById('composer-observed').textContent =
        attempt && attempt.observed_text ? attempt.observed_text : '(nothing read back)';
    if (attempt && attempt.evidence_path) {
        const image = document.getElementById('composer-image');
        image.src = `${result.evidence_url}?t=${Date.now()}`;
        image.alt = `Screenshot of the ${result.platform} post box holding the draft`;
        image.hidden = false;
    }
    note.className = 'composer-note';
    if (!attempt || attempt.status !== 'composed') {
        note.classList.add('error');
        const reason = (attempt && attempt.error) || 'no attempt recorded';
        note.textContent = `Composer check failed on ${result.platform}: ${reason}`;
    } else if (attempt.text_matches) {
        note.classList.add('healthy');
        note.textContent = `${result.platform}'s post box holds the draft verbatim. Nothing was submitted.`;
    } else {
        note.classList.add('warning');
        note.textContent = `The ${result.platform} post box text differs from the draft; compare both panes.`;
    }
}

// Initial update
updateHealth();
loadConnections();
loadIdeas();
// Refresh health and connections every 30 seconds
setInterval(() => {
    updateHealth();
    loadConnections();
}, 30000);

document.getElementById('trigger-btn').addEventListener('click', triggerPost);
document.getElementById('create-btn').addEventListener('click', createIdea);
document.getElementById('refresh-ideas-btn')?.addEventListener('click', loadIdeas);
document.getElementById('refresh-contents-btn')?.addEventListener('click', loadContents);
document.getElementById('ideas-filter-btn').addEventListener('click', loadIdeas);
document.getElementById('contents-filter-btn').addEventListener('click', loadContents);
for (const id of ['ideas-search', 'ideas-batch', 'contents-search']) {
    document.getElementById(id).addEventListener('keydown', (event) => {
        if (event.key !== 'Enter') return;
        event.preventDefault();
        if (id.startsWith('ideas')) loadIdeas();
        else loadContents();
    });
}
for (const id of ['ideas-status', 'ideas-platform']) {
    document.getElementById(id).addEventListener('change', loadIdeas);
}
for (const id of ['contents-status', 'contents-platform', 'contents-latest-only']) {
    document.getElementById(id).addEventListener('change', loadContents);
}
document.getElementById('view-platforms').addEventListener('click', (event) => {
    const button = event.target.closest('button[data-action]');
    if (!button) return;
    const platform = button.dataset.platform;
    if (button.dataset.action === 'connect') {
        connectPlatform(platform, button);
    } else if (button.dataset.action === 'refresh') {
        refreshPlatform(platform, button);
    } else if (button.dataset.action === 'remove') {
        removePlatform(platform, button);
    }
});
document.querySelectorAll('.nav-item').forEach((button) => {
    button.addEventListener('click', () => switchView(button.dataset.view));
});
document.getElementById('nav-toggle').addEventListener('click', () => {
    const open = document.body.classList.toggle('nav-open');
    document.getElementById('nav-toggle').setAttribute('aria-expanded', String(open));
});
