// Конфигурация API
const API_BASE_URL = 'http://localhost:8001';

// Состояние приложения
let currentRole = null;
let token = null;
let currentUsername = null;
let currentChatId = null;
let isProcessing = false;
let isRegistering = false;

// ==================== Инициализация ====================

document.addEventListener('DOMContentLoaded', () => {
    const savedToken = localStorage.getItem('token');
    const savedRole = localStorage.getItem('role');
    const savedUsername = localStorage.getItem('username');

    if (savedToken && savedRole) {
        token = savedToken;
        currentRole = savedRole;
        currentUsername = savedUsername;

        if (currentRole === 'admin') {
            showAdminPanel();
        } else {
            showUserPanel();
        }
    } else {
        showRoleSelection();
    }

    // Снимаем скрытие страницы (защита от мигания при загрузке)
    document.documentElement.style.visibility = '';
});

// ==================== Навигация ====================

function showRoleSelection() {
    hideAllPanels();
    document.getElementById('roleSelection').style.display = 'flex';
}

function showAdminLogin() {
    hideAllPanels();
    document.getElementById('adminLogin').style.display = 'flex';
}

function showUserLogin() {
    hideAllPanels();
    isRegistering = false;
    updateUserForm();
    document.getElementById('userLogin').style.display = 'flex';
}

function showAdminPanel() {
    hideAllPanels();
    currentRole = 'admin';
    document.getElementById('adminPanel').style.display = 'flex';
    document.getElementById('adminName').textContent = currentUsername || 'admin';
    loadDocuments();
    loadSettings();
}

function showUserPanel() {
    hideAllPanels();
    currentRole = 'user';
    document.getElementById('userPanel').style.display = 'flex';
    document.getElementById('sessionInfo').textContent = `Пользователь: ${currentUsername}`;
}

function hideAllPanels() {
    document.getElementById('roleSelection').style.display = 'none';
    document.getElementById('adminLogin').style.display = 'none';
    document.getElementById('userLogin').style.display = 'none';
    document.getElementById('adminPanel').style.display = 'none';
    document.getElementById('userPanel').style.display = 'none';
}

function logout() {
    localStorage.removeItem('token');
    localStorage.removeItem('role');
    localStorage.removeItem('username');
    token = null;
    currentRole = null;
    currentUsername = null;
    currentChatId = null;
    showRoleSelection();
}

function toggleUserForm() {
    isRegistering = !isRegistering;
    updateUserForm();
}

function updateUserForm() {
    const title = document.getElementById('userFormTitle');
    const loginBtn = document.getElementById('userLoginBtn');
    const toggleBtn = document.getElementById('toggleFormBtn');
    const errorDiv = document.getElementById('userLoginError');

    if (isRegistering) {
        title.textContent = 'Регистрация пользователя';
        loginBtn.textContent = 'Зарегистрироваться';
        toggleBtn.textContent = 'Уже есть аккаунт? Войти';
    } else {
        title.textContent = 'Вход пользователя';
        loginBtn.textContent = 'Войти';
        toggleBtn.textContent = 'Нет аккаунта? Регистрация';
    }
    errorDiv.style.display = 'none';
}

// ==================== Авторизация ====================

async function loginAdmin(event) {
    event.preventDefault();

    const username = document.getElementById('adminUsername').value;
    const password = document.getElementById('adminPassword').value;
    const errorDiv = document.getElementById('adminLoginError');

    try {
        const response = await fetch(`${API_BASE_URL}/admin/login`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password })
        });

        const data = await response.json();

        if (response.ok) {
            token = data.access_token;
            currentRole = 'admin';
            currentUsername = username;
            localStorage.setItem('token', token);
            localStorage.setItem('role', 'admin');
            localStorage.setItem('username', username);
            errorDiv.style.display = 'none';
            showAdminPanel();
        } else {
            errorDiv.textContent = data.detail || 'Ошибка авторизации';
            errorDiv.style.display = 'block';
        }
    } catch (error) {
        console.error('Login error:', error);
        errorDiv.textContent = 'Ошибка подключения к серверу';
        errorDiv.style.display = 'block';
    }
}

async function loginUser(event) {
    event.preventDefault();

    const username = document.getElementById('userUsername').value;
    const password = document.getElementById('userPassword').value;
    const errorDiv = document.getElementById('userLoginError');
    const endpoint = isRegistering ? '/user/register' : '/user/login';

    try {
        const response = await fetch(`${API_BASE_URL}${endpoint}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username, password })
        });

        const data = await response.json();

        if (response.ok) {
            token = data.access_token;
            currentRole = 'user';
            currentUsername = username;
            localStorage.setItem('token', token);
            localStorage.setItem('role', 'user');
            localStorage.setItem('username', username);
            errorDiv.style.display = 'none';
            showUserPanel();
        } else {
            errorDiv.textContent = data.detail || (isRegistering ? 'Ошибка регистрации' : 'Ошибка входа');
            errorDiv.style.display = 'block';
        }
    } catch (error) {
        console.error('User auth error:', error);
        errorDiv.textContent = 'Ошибка подключения к серверу. Убедитесь, что backend запущен на порту 8001';
        errorDiv.style.display = 'block';
    }
}

// ==================== Вкладки админ-панели ====================

function showTab(tabName, event) {
    document.querySelectorAll('.tab-content').forEach(tab => {
        tab.style.display = 'none';
    });
    document.querySelectorAll('.tab-btn').forEach(btn => {
        btn.classList.remove('active');
    });
    document.getElementById(tabName + 'Tab').style.display = 'block';
    if (event && event.target) {
        event.target.classList.add('active');
    }
}

// ==================== Работа с документами (админ) ====================

async function uploadDocument() {
    const fileInput = document.getElementById('fileInput');
    const statusDiv = document.getElementById('uploadStatus');

    if (!fileInput.files || fileInput.files.length === 0) {
        statusDiv.textContent = 'Выберите файл';
        statusDiv.className = 'upload-status error';
        return;
    }

    const formData = new FormData();
    formData.append('file', fileInput.files[0]);

    try {
        statusDiv.textContent = 'Загрузка...';
        statusDiv.className = 'upload-status loading';

        const response = await fetch(`${API_BASE_URL}/admin/upload`, {
            method: 'POST',
            headers: { 'Authorization': `Bearer ${token}` },
            body: formData
        });

        const data = await response.json();

        if (response.ok) {
            statusDiv.textContent = data.message || 'Документ загружен успешно';
            statusDiv.className = 'upload-status success';
            fileInput.value = '';
            addDocumentToList(data.filename, data.chunks_count);
        } else {
            statusDiv.textContent = data.detail || 'Ошибка загрузки';
            statusDiv.className = 'upload-status error';
        }
    } catch (error) {
        console.error('Upload error:', error);
        statusDiv.textContent = 'Ошибка подключения к серверу';
        statusDiv.className = 'upload-status error';
    }
}

function addDocumentToList(filename, chunks) {
    const listDiv = document.getElementById('documentsList');
    const placeholder = listDiv.querySelector('.placeholder');
    if (placeholder) placeholder.remove();

    const index = listDiv.querySelectorAll('.document-item').length;
    const div = document.createElement('div');
    div.className = 'document-item';
    div.innerHTML = `
        <div class="document-info">
            <strong>${escapeHtml(filename)}</strong>
            <span>${chunks} фрагментов</span>
        </div>
        <button type="button" onclick="deleteDocument(${index})" class="btn-delete">Удалить</button>
    `;
    listDiv.appendChild(div);
}

async function loadDocuments() {
    const listDiv = document.getElementById('documentsList');

    try {
        const response = await fetch(`${API_BASE_URL}/admin/documents`, {
            headers: { 'Authorization': `Bearer ${token}` }
        });

        const data = await response.json();

        if (response.ok && data.documents && data.documents.length > 0) {
            listDiv.innerHTML = data.documents.map((doc, index) => `
                <div class="document-item">
                    <div class="document-info">
                        <strong>${escapeHtml(doc.filename)}</strong>
                        <span>${doc.chunks} фрагментов</span>
                    </div>
                    <button type="button" onclick="deleteDocument(${index})" class="btn-delete">Удалить</button>
                </div>
            `).join('');
        } else {
            listDiv.innerHTML = '<p class="placeholder">Нет загруженных документов</p>';
        }
    } catch (error) {
        console.error('Load documents error:', error);
        listDiv.innerHTML = '<p class="placeholder error">Ошибка загрузки списка документов</p>';
    }
}

async function deleteDocument(index) {
    if (!confirm('Удалить этот документ?')) return;

    try {
        const response = await fetch(`${API_BASE_URL}/admin/documents/${index}`, {
            method: 'DELETE',
            headers: { 'Authorization': `Bearer ${token}` }
        });

        if (response.ok) {
            const items = document.querySelectorAll('.document-item');
            if (items[index]) {
                items[index].remove();
                // Обновляем индексы кнопок удаления
                document.querySelectorAll('.document-item').forEach((item, i) => {
                    const btn = item.querySelector('.btn-delete');
                    if (btn) btn.setAttribute('onclick', `deleteDocument(${i})`);
                });
            }
            const listDiv = document.getElementById('documentsList');
            if (listDiv.querySelectorAll('.document-item').length === 0) {
                listDiv.innerHTML = '<p class="placeholder">Нет загруженных документов</p>';
            }
        } else {
            const data = await response.json();
            alert(data.detail || 'Ошибка удаления документа');
        }
    } catch (error) {
        console.error('Delete error:', error);
        alert('Ошибка подключения к серверу');
    }
}

// ==================== Настройки эмбеддинга (админ) ====================

async function loadSettings() {
    try {
        const response = await fetch(`${API_BASE_URL}/admin/settings`, {
            headers: { 'Authorization': `Bearer ${token}` }
        });

        const data = await response.json();

        if (response.ok) {
            document.getElementById('chunkSize').value = data.chunk_size;
            document.getElementById('chunkOverlap').value = data.chunk_overlap;
            document.getElementById('topK').value = data.top_k_results;
        }
    } catch (error) {
        console.error('Load settings error:', error);
    }
}

async function saveSettings(event) {
    event.preventDefault();

    const chunkSize = parseInt(document.getElementById('chunkSize').value);
    const chunkOverlap = parseInt(document.getElementById('chunkOverlap').value);
    const topK = parseInt(document.getElementById('topK').value);
    const statusDiv = document.getElementById('settingsStatus');

    try {
        const response = await fetch(`${API_BASE_URL}/admin/settings`, {
            method: 'PUT',
            headers: {
                'Authorization': `Bearer ${token}`,
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                chunk_size: chunkSize,
                chunk_overlap: chunkOverlap,
                top_k_results: topK
            })
        });

        const data = await response.json();

        if (response.ok) {
            statusDiv.textContent = 'Настройки сохранены';
            statusDiv.className = 'settings-status success';
        } else {
            statusDiv.textContent = data.detail || 'Ошибка сохранения';
            statusDiv.className = 'settings-status error';
        }
    } catch (error) {
        console.error('Save settings error:', error);
        statusDiv.textContent = 'Ошибка подключения к серверу';
        statusDiv.className = 'settings-status error';
    }
}

// ==================== Чаты (пользователь) ====================

async function loadChats() {
    const listDiv = document.getElementById('chatsList');

    try {
        const response = await fetch(`${API_BASE_URL}/chats`, {
            headers: { 'Authorization': `Bearer ${token}` }
        });

        if (!response.ok) {
            listDiv.innerHTML = '<p class="placeholder">Ошибка загрузки чатов</p>';
            return;
        }

        const chats = await response.json();
        renderChats(chats);
    } catch (error) {
        console.error('Load chats error:', error);
        listDiv.innerHTML = '<p class="placeholder">Ошибка загрузки чатов</p>';
    }
}

function renderChats(chats) {
    const listDiv = document.getElementById('chatsList');

    if (!Array.isArray(chats) || chats.length === 0) {
        listDiv.innerHTML = '<p class="placeholder">Нет чатов</p>';
        return;
    }

    listDiv.innerHTML = chats.map(chat => `
        <div class="chat-item ${currentChatId === chat.id ? 'active' : ''}" data-chat-id="${chat.id}" onclick="loadChat(${chat.id})">
            <div class="chat-title">${escapeHtml(chat.title)}</div>
            <div class="chat-meta">${chat.message_count} сообщений</div>
            <button type="button" onclick="deleteChat(${chat.id}); event.stopPropagation();" class="chat-delete">×</button>
        </div>
    `).join('');
}

async function loadChat(chatId) {
    currentChatId = chatId;

    document.querySelectorAll('.chat-item').forEach(item => {
        item.classList.toggle('active', item.dataset.chatId == chatId);
    });

    try {
        const response = await fetch(`${API_BASE_URL}/chats/${chatId}`, {
            headers: { 'Authorization': `Bearer ${token}` }
        });

        const messages = await response.json();

        if (response.ok) {
            displayMessages(messages);
        }
    } catch (error) {
        console.error('Load chat error:', error);
    }
}

function displayMessages(messages) {
    const messagesDiv = document.getElementById('chatMessages');

    if (typeof marked === 'undefined') {
        messagesDiv.innerHTML = '<p class="placeholder error">Ошибка: библиотека Markdown не загружена</p>';
        return;
    }

    try {
        messagesDiv.innerHTML = messages.map(msg => {
            if (msg.role === 'user') {
                return `<div class="message user-message">${escapeHtml(msg.content)}</div>`;
            } else {
                const renderedContent = marked.parse(msg.content);
                return `
                    <div class="message assistant-message">
                        ${renderedContent}
                        ${msg.sources && msg.sources.length > 0 ?
                            `<div class="sources-inline">Источники: ${msg.sources.length} фрагментов</div>`
                            : ''
                        }
                    </div>
                `;
            }
        }).join('');

        messagesDiv.scrollTop = messagesDiv.scrollHeight;
    } catch (error) {
        console.error('Error rendering messages:', error);
        messagesDiv.innerHTML = '<p class="placeholder error">Ошибка отображения сообщений</p>';
    }
}

async function deleteChat(chatId) {
    if (!confirm('Удалить этот чат?')) return;

    try {
        const response = await fetch(`${API_BASE_URL}/chats/${chatId}`, {
            method: 'DELETE',
            headers: { 'Authorization': `Bearer ${token}` }
        });

        if (response.ok) {
            if (currentChatId === chatId) {
                startNewChat();
            }
            const item = document.querySelector(`.chat-item[data-chat-id="${chatId}"]`);
            if (item) item.remove();

            const listDiv = document.getElementById('chatsList');
            if (listDiv.querySelectorAll('.chat-item').length === 0) {
                listDiv.innerHTML = '<p class="placeholder">Нет чатов</p>';
            }
        }
    } catch (error) {
        console.error('Delete chat error:', error);
        alert('Ошибка удаления чата');
    }
}

function startNewChat() {
    currentChatId = null;

    document.querySelectorAll('.chat-item').forEach(item => {
        item.classList.remove('active');
    });

    document.getElementById('chatMessages').innerHTML = `
        <div class="welcome-message">
            <h2>Новый чат</h2>
            <p>Задайте вопрос по технической документации</p>
        </div>
    `;
    document.getElementById('sourcesView').innerHTML = '<p class="placeholder">Релевантные фрагменты будут показаны здесь</p>';
}

// ==================== Отправка вопроса ====================

async function sendQuery() {
    const input = document.getElementById('questionInput');
    const question = input.value.trim();

    if (!question || isProcessing) return;

    isProcessing = true;
    const sendBtn = document.getElementById('sendBtn');
    sendBtn.disabled = true;
    sendBtn.textContent = 'Обработка...';

    const messagesDiv = document.getElementById('chatMessages');
    if (messagesDiv.querySelector('.welcome-message')) {
        messagesDiv.innerHTML = '';
    }
    messagesDiv.innerHTML += `<div class="message user-message">${escapeHtml(question)}</div>`;
    messagesDiv.scrollTop = messagesDiv.scrollHeight;

    try {
        const response = await fetch(`${API_BASE_URL}/query`, {
            method: 'POST',
            headers: {
                'Authorization': `Bearer ${token}`,
                'Content-Type': 'application/json'
            },
            body: JSON.stringify({
                question: question,
                chat_id: currentChatId
            })
        });

        const data = await response.json();

        if (response.ok) {
            if (!currentChatId) {
                currentChatId = data.chat_id;
                addChatToSidebar(data.chat_id, question);
            }

            if (typeof marked === 'undefined') {
                messagesDiv.innerHTML += `<div class="message error-message">Ошибка: библиотека Markdown не загружена</div>`;
            } else {
                const renderedAnswer = marked.parse(data.answer);
                messagesDiv.innerHTML += `
                    <div class="message assistant-message">
                        ${renderedAnswer}
                        ${data.sources && data.sources.length > 0 ?
                            `<div class="sources-inline">Источники: ${data.sources.length} фрагментов</div>`
                            : ''
                        }
                    </div>
                `;
            }
            messagesDiv.scrollTop = messagesDiv.scrollHeight;
            displaySources(data.sources);
            input.value = '';
        } else {
            messagesDiv.innerHTML += `<div class="message error-message">Ошибка: ${data.detail}</div>`;
        }
    } catch (error) {
        console.error('Query error:', error);
        messagesDiv.innerHTML += `<div class="message error-message">Ошибка подключения к серверу</div>`;
    } finally {
        isProcessing = false;
        sendBtn.disabled = false;
        sendBtn.textContent = 'Отправить';
    }
}

function addChatToSidebar(chatId, title) {
    const listDiv = document.getElementById('chatsList');
    const placeholder = listDiv.querySelector('.placeholder');
    if (placeholder) placeholder.remove();

    document.querySelectorAll('.chat-item').forEach(item => item.classList.remove('active'));

    const shortTitle = title.length > 50 ? title.substring(0, 50) + '...' : title;
    const div = document.createElement('div');
    div.className = 'chat-item active';
    div.dataset.chatId = chatId;
    div.setAttribute('onclick', `loadChat(${chatId})`);
    div.innerHTML = `
        <div class="chat-title">${escapeHtml(shortTitle)}</div>
        <div class="chat-meta">1 сообщение</div>
        <button type="button" onclick="deleteChat(${chatId}); event.stopPropagation();" class="chat-delete">×</button>
    `;
    listDiv.insertBefore(div, listDiv.firstChild);
}

function displaySources(sources) {
    const sourcesDiv = document.getElementById('sourcesView');

    if (!sources || sources.length === 0) {
        sourcesDiv.innerHTML = '<p class="placeholder">Нет источников</p>';
        return;
    }

    sourcesDiv.innerHTML = sources.map((source, index) => `
        <div class="source-item">
            <div class="source-header">
                <strong>Источник ${index + 1}</strong>
                <span>${source.filename || 'Неизвестный файл'}</span>
            </div>
            <div class="source-content">${source.text || source.content || ''}</div>
        </div>
    `).join('');
}

function handleKeyPress(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        sendQuery();
    }
}

// ==================== UI Helpers ====================

function escapeHtml(text) {
    const div = document.createElement('div');
    div.textContent = text;
    return div.innerHTML;
}

function toggleSidebar() {
    const sidebar = document.getElementById('chatSidebar');
    sidebar.classList.toggle('collapsed');
}
