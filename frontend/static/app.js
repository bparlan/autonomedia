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

// Initial update
updateHealth();
// Refresh health every 30 seconds
setInterval(updateHealth, 30000);

document.getElementById('trigger-btn').addEventListener('click', triggerPost);
document.getElementById('create-btn').addEventListener('click', createIdea);
