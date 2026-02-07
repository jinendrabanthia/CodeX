document.addEventListener('DOMContentLoaded', () => {
    const sessionId = 'session-' + Date.now();
    const messagesDiv = document.getElementById('chat-messages');
    const input = document.getElementById('query-input');
    const sendBtn = document.getElementById('send-btn');
    const loading = document.getElementById('loading');
    const canvas = document.getElementById('causal-graph');
    const ctx = canvas.getContext('2d');
    const toggleMode = document.getElementById('toggle-mode');
    const exportReport = document.getElementById('export-report');

    toggleMode.addEventListener('click', () => document.body.classList.toggle('dark'));
    exportReport.addEventListener('click', () => {
        const report = messagesDiv.innerText;
        const blob = new Blob([report], { type: 'text/plain' });
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url; a.download = 'chat-report.txt'; a.click();
    });

    sendBtn.addEventListener('click', sendQuery);
    input.addEventListener('keypress', (e) => { if (e.key === 'Enter') sendQuery(); });

    function sendQuery() {
        const query = input.value.trim();
        if (!query) return;
        appendMessage('user', query);
        input.value = '';
        loading.classList.remove('hidden');
        fetch('http://127.0.0.1:8000/api/query/', {  // Update to deployed URL
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ query, session_id: sessionId })
        })
        .then(res => res.json())
        .then(data => {
            loading.classList.add('hidden');
            appendMessage('bot', data.explanation + '\nEvidence: ' + data.evidence.join('\n'));
            drawGraph(data.explanation);
        })
        .catch(err => {
            loading.classList.add('hidden');
            appendMessage('bot', 'Error: ' + err.message);
        });
    }

    function appendMessage(type, text) {
        const msg = document.createElement('div');
        msg.classList.add('message', type);
        msg.textContent = text;
        messagesDiv.appendChild(msg);
        messagesDiv.scrollTop = messagesDiv.scrollHeight;
    }

    function drawGraph(explanation) {
        ctx.clearRect(0, 0, canvas.width, canvas.height);
        ctx.fillStyle = '#1976D2'; ctx.font = '16px Arial';
        ctx.fillText('Query', 50, 100);
        ctx.fillText(explanation.substring(0, 50) + '...', 300, 100);
        ctx.beginPath(); ctx.moveTo(150, 100); ctx.lineTo(250, 100); ctx.strokeStyle = '#00BFA5'; ctx.stroke();
    }
    
});

