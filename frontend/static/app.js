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
    const green = rows.filter((row) => row.status === 'green').length;
    if (!rows.length) return { text: 'No platforms configured', tone: 'warning' };
    if (green === rows.length) {
        return { text: `All ${rows.length} platforms connected`, tone: 'healthy' };
    }
    return { text: `${green} of ${rows.length} platforms connected`, tone: 'warning' };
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
        text.title = row.verified_at
            ? `account ${row.handle || 'unknown'} · verified ${row.verified_at}`
            : 'never verified';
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

function renderPlatformCards(rows) {
    for (const row of rows) {
        const card = document.querySelector(`.platform-card[data-platform="${row.platform}"]`);
        if (!card) continue;
        const status = card.querySelector('.platform-status');
        status.innerHTML = '';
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
        const input = card.querySelector('[data-handle]');
        if (input && document.activeElement !== input && !input.value.trim()) {
            input.value = row.handle || '';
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

function buildPlatformsCell(idea, posts = []) {
    const cell = document.createElement('td');
    const platforms = Array.isArray(idea.platforms) ? idea.platforms : [];
    const verification = idea.verification_status || {};
    const latest = {};
    for (const post of posts) {
        if (!latest[post.platform]) latest[post.platform] = post;
    }
    if (!platforms.length) {
        cell.textContent = 'No target platforms';
        return cell;
    }
    for (const platform of platforms) {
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
        cell.appendChild(button);
        if (verified && idea.status === 'ready_to_post') {
            const publish = document.createElement('button');
            publish.type = 'button';
            publish.textContent = `publish ${platform}`;
            publish.setAttribute(
                'aria-label',
                `Publish idea ${idea.id} on ${platform}`
            );
            publish.addEventListener('click', () => publishIdea(idea.id, platform, publish));
            cell.appendChild(publish);
        }
        const attempt = latest[platform];
        const note = document.createElement('span');
        note.className = 'muted';
        note.textContent = attempt
            ? ` ${attempt.status}${attempt.error_log ? `: ${attempt.error_log}` : ''}`
            : ' no attempts';
        cell.appendChild(note);
    }
    return cell;
}

async function fetchPostHistory(ideaId) {
    const response = await fetch(`/api/ideas/${encodeURIComponent(ideaId)}/posts`);
    if (!response.ok) return [];
    const data = await response.json();
    return Array.isArray(data.posts) ? data.posts : [];
}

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
        const response = await fetch('/api/ideas');
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const ideas = await response.json();
        const histories = await Promise.all(ideas.map((idea) => fetchPostHistory(idea.id)));
        if (!ideas.length) {
            const row = document.createElement('tr');
            const cell = document.createElement('td');
            cell.colSpan = 4;
            cell.textContent = 'No ideas yet.';
            row.appendChild(cell);
            tbody.appendChild(row);
            return;
        }
        for (const [index, idea] of ideas.entries()) {
            const row = document.createElement('tr');
            const idCell = document.createElement('td');
            idCell.textContent = idea.id;
            const topicCell = document.createElement('td');
            topicCell.textContent = idea.topic || '';
            const statusCell = document.createElement('td');
            statusCell.textContent = idea.status || '';
            row.append(idCell, topicCell, statusCell, buildPlatformsCell(idea, histories[index]));
            tbody.appendChild(row);
        }
        scheduleIdeasPoll(ideas);
    } catch (err) {
        const row = document.createElement('tr');
        const cell = document.createElement('td');
        cell.colSpan = 4;
        cell.textContent = `Error: ${err.message}`;
        row.appendChild(cell);
        tbody.appendChild(row);
    }
}

async function loadContents() {
    const tbody = document.getElementById('contents-tbody');
    tbody.innerHTML = '';
    try {
        const response = await fetch('/api/contents');
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const rows = await response.json();
        if (!rows.length) {
            const row = document.createElement('tr');
            const cell = document.createElement('td');
            cell.colSpan = 5;
            cell.textContent = 'No drafts yet. The scheduler renders one per verified platform.';
            row.appendChild(cell);
            tbody.appendChild(row);
            return;
        }
        const newest = {};
        for (const draft of rows) {
            newest[`${draft.idea_id}|${draft.platform}`] = draft;
        }
        for (const draft of rows) {
            const key = `${draft.idea_id}|${draft.platform}`;
            const row = document.createElement('tr');
            const ideaCell = document.createElement('td');
            ideaCell.textContent = draft.idea_id;
            const platformCell = document.createElement('td');
            platformCell.textContent = draft.platform;
            const specCell = document.createElement('td');
            specCell.textContent = draft.spec_id;
            const providerCell = document.createElement('td');
            providerCell.textContent = `${draft.provider}/${draft.model}`;
            const bodyCell = document.createElement('td');
            const body = document.createElement('div');
            body.className = 'draft-body';
            body.textContent = draft.body;
            bodyCell.appendChild(body);
            if (newest[key] && newest[key].id === draft.id) {
                const editBtn = document.createElement('button');
                editBtn.type = 'button';
                editBtn.textContent = 'Edit';
                editBtn.setAttribute('aria-label', `Edit draft for ${draft.idea_id} on ${draft.platform}`);
                editBtn.addEventListener('click', () => toggleDraftEditor(bodyCell, draft));
                bodyCell.appendChild(editBtn);
            } else {
                const stale = document.createElement('div');
                stale.className = 'muted';
                stale.textContent = 'superseded';
                bodyCell.appendChild(stale);
            }
            row.append(ideaCell, platformCell, specCell, providerCell, bodyCell);
            tbody.appendChild(row);
        }
    } catch (err) {
        const row = document.createElement('tr');
        const cell = document.createElement('td');
        cell.colSpan = 5;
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
document.getElementById('refresh-ideas-btn').addEventListener('click', loadIdeas);
document.getElementById('refresh-contents-btn').addEventListener('click', loadContents);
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
