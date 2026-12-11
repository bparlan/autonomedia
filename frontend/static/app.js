// frontend/static/app.js

async function updateHealth() {
    const grid = document.getElementById('health-grid');
    try {
        const response = await fetch('/api/health');
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        
        // Data format: { "database": "healthy", "runtime": "healthy", ... }
        grid.innerHTML = '';
        for (const [component, status] of Object.entries(data)) {
            const badge = document.createElement('div');
            badge.className = `status-badge ${status === 'healthy' ? 'healthy' : 'unhealthy'}`;
            badge.textContent = `${component}: ${status}`;
            grid.appendChild(badge);
        }
    } catch (err) {
        grid.innerHTML = `<div class="status-badge unhealthy">Error: ${err.message}</div>`;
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
        title.textContent = `${platform} (${entry.status})`;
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
        const response = await fetch(`/api/post/${ideaId}`, {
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
const VIEW_NAMES = ['ideas', 'platforms', 'scheduler'];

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
    } catch (err) {
        const row = document.createElement('tr');
        const cell = document.createElement('td');
        cell.colSpan = 4;
        cell.textContent = `Error: ${err.message}`;
        row.appendChild(cell);
        tbody.appendChild(row);
    }
}

// Initial update
updateHealth();
// Refresh health every 30 seconds
setInterval(updateHealth, 30000);
loadIdeas();

document.getElementById('trigger-btn').addEventListener('click', triggerPost);
document.getElementById('create-btn').addEventListener('click', createIdea);
document.getElementById('refresh-ideas-btn').addEventListener('click', loadIdeas);
document.querySelectorAll('.nav-item').forEach((button) => {
    button.addEventListener('click', () => switchView(button.dataset.view));
});
document.getElementById('nav-toggle').addEventListener('click', () => {
    const open = document.body.classList.toggle('nav-open');
    document.getElementById('nav-toggle').setAttribute('aria-expanded', String(open));
});
