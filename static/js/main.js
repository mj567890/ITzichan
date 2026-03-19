/**
 * XX学校IT资产管理系统 - 公共JS脚本
 */

// ============================================================
// 弹窗控制
// ============================================================
function openModal(title, bodyHtml) {
    document.getElementById('modal-title').textContent = title;
    document.getElementById('modal-body').innerHTML = bodyHtml;
    document.getElementById('modal-overlay').style.display = 'flex';
}

function closeModal(event) {
    if (event && event.target !== event.currentTarget) return;
    document.getElementById('modal-overlay').style.display = 'none';
}

document.addEventListener('keydown', function(e) {
    if (e.key === 'Escape') {
        document.getElementById('modal-overlay').style.display = 'none';
    }
});


// ============================================================
// Toast 消息提示
// ============================================================
function showToast(message, type) {
    type = type || 'success';
    var toast = document.createElement('div');
    toast.className = 'toast toast-' + type;
    toast.textContent = message;
    document.body.appendChild(toast);
    setTimeout(function() {
        toast.style.opacity = '0';
        toast.style.transition = 'opacity 0.3s';
        setTimeout(function() {
            if (toast.parentNode) toast.parentNode.removeChild(toast);
        }, 300);
    }, 3000);
}


// ============================================================
// 全局 API 请求封装（统一错误处理 + 加载状态）
// ============================================================
function apiGet(url) {
    return fetch(url).then(function(r) {
        if (r.status === 401) { location.href = '/login'; throw new Error('未登录'); }
        if (r.status === 403) { showToast('权限不足', 'error'); throw new Error('权限不足'); }
        return r.json();
    }).then(function(res) {
        if (res.code !== 0 && res.code !== undefined) {
            showToast(res.msg || '请求失败', 'error');
        }
        return res;
    }).catch(function(err) {
        if (err.message !== '未登录' && err.message !== '权限不足') {
            showToast('网络请求失败', 'error');
        }
        throw err;
    });
}

function apiPost(url, data) {
    return fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    }).then(function(r) {
        if (r.status === 401) { location.href = '/login'; throw new Error('未登录'); }
        if (r.status === 403) { showToast('权限不足', 'error'); throw new Error('权限不足'); }
        return r.json();
    }).then(function(res) {
        if (res.code !== 0 && res.code !== undefined) {
            showToast(res.msg || '操作失败', 'error');
        }
        return res;
    }).catch(function(err) {
        if (err.message !== '未登录' && err.message !== '权限不足') {
            showToast('网络请求失败', 'error');
        }
        throw err;
    });
}

function apiPut(url, data) {
    return fetch(url, {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    }).then(function(r) {
        if (r.status === 401) { location.href = '/login'; throw new Error('未登录'); }
        return r.json();
    });
}

function apiDelete(url) {
    return fetch(url, { method: 'DELETE' }).then(function(r) {
        if (r.status === 401) { location.href = '/login'; throw new Error('未登录'); }
        return r.json();
    });
}

function apiUpload(url, formData) {
    return fetch(url, { method: 'POST', body: formData }).then(function(r) {
        if (r.status === 401) { location.href = '/login'; throw new Error('未登录'); }
        return r.json();
    });
}


// ============================================================
// 全局加载遮罩
// ============================================================
function showLoading(text) {
    var el = document.getElementById('global-loading');
    if (!el) {
        el = document.createElement('div');
        el.id = 'global-loading';
        el.innerHTML = '<div class="loading-spinner"></div><span>' + (text || '加载中...') + '</span>';
        document.body.appendChild(el);
    } else {
        el.querySelector('span').textContent = text || '加载中...';
        el.style.display = 'flex';
    }
}

function hideLoading() {
    var el = document.getElementById('global-loading');
    if (el) el.style.display = 'none';
}


// ============================================================
// 公共分页组件
// ============================================================
function renderPagination(containerId, total, currentPage, pageSize, loadFunc) {
    var totalPages = Math.ceil(total / pageSize);
    var el = document.getElementById(containerId);
    if (!el) return;
    if (totalPages <= 1) { el.innerHTML = '<span class="page-info">共 ' + total + ' 条</span>'; return; }
    var html = '<span class="page-info">共 ' + total + ' 条，第 ' + currentPage + '/' + totalPages + ' 页</span>';
    html += '<button class="page-btn" onclick="' + loadFunc + '(1)" ' + (currentPage <= 1 ? 'disabled' : '') + '>&laquo;</button>';
    html += '<button class="page-btn" onclick="' + loadFunc + '(' + (currentPage - 1) + ')" ' + (currentPage <= 1 ? 'disabled' : '') + '>&lsaquo;</button>';
    var start = Math.max(1, currentPage - 2), end = Math.min(totalPages, currentPage + 2);
    for (var i = start; i <= end; i++) {
        html += '<button class="page-btn ' + (i === currentPage ? 'active' : '') + '" onclick="' + loadFunc + '(' + i + ')">' + i + '</button>';
    }
    html += '<button class="page-btn" onclick="' + loadFunc + '(' + (currentPage + 1) + ')" ' + (currentPage >= totalPages ? 'disabled' : '') + '>&rsaquo;</button>';
    html += '<button class="page-btn" onclick="' + loadFunc + '(' + totalPages + ')" ' + (currentPage >= totalPages ? 'disabled' : '') + '>&raquo;</button>';
    el.innerHTML = html;
}


// ============================================================
// 通知中心
// ============================================================
var _notifyTimer = null;

function initNotifications() {
    loadUnreadCount();
    // 每30秒轮询一次未读数
    _notifyTimer = setInterval(loadUnreadCount, 30000);
    // 点击页面其他区域关闭通知面板
    document.addEventListener('click', function(e) {
        var bell = document.getElementById('notify-bell');
        if (bell && !bell.contains(e.target)) {
            var dropdown = document.getElementById('notify-dropdown');
            if (dropdown) dropdown.classList.remove('show');
        }
    });
}

function loadUnreadCount() {
    fetch('/api/notifications/unread_count').then(function(r) {
        if (r.status === 401) return null;
        return r.json();
    }).then(function(res) {
        if (!res || res.code !== 0) return;
        var badge = document.getElementById('notify-badge');
        if (!badge) return;
        var count = res.data.count;
        if (count > 0) {
            badge.textContent = count > 99 ? '99+' : count;
            badge.style.display = '';
        } else {
            badge.style.display = 'none';
        }
    }).catch(function() {});
}

function toggleNotifyPanel() {
    var dropdown = document.getElementById('notify-dropdown');
    if (!dropdown) return;
    var isShow = dropdown.classList.contains('show');
    if (isShow) {
        dropdown.classList.remove('show');
    } else {
        dropdown.classList.add('show');
        loadNotifyList();
    }
}

function loadNotifyList() {
    fetch('/api/notifications?limit=8').then(function(r) {
        return r.json();
    }).then(function(res) {
        var list = document.getElementById('notify-list');
        if (!list) return;
        if (!res.data || res.data.length === 0) {
            list.innerHTML = '<div style="padding:40px;text-align:center;color:#999;">暂无消息</div>';
            return;
        }
        var html = '';
        res.data.forEach(function(n) {
            var cls = n.is_read ? 'notify-item' : 'notify-item unread';
            html += '<a class="' + cls + '" href="javascript:;" onclick="readNotify(' + n.id + ', this)">';
            html += '<div class="notify-title">' + escapeHtml(n.title) + '</div>';
            html += '<div class="notify-content">' + escapeHtml(n.content || '') + '</div>';
            html += '<div class="notify-time">' + (n.created_at || '') + '</div>';
            html += '</a>';
        });
        list.innerHTML = html;
    }).catch(function() {});
}

function readNotify(id, el) {
    fetch('/api/notifications/' + id + '/read', { method: 'POST' }).then(function(r) {
        return r.json();
    }).then(function() {
        if (el) el.classList.remove('unread');
        loadUnreadCount();
    }).catch(function() {});
}

function markAllRead(e) {
    if (e) { e.stopPropagation(); e.preventDefault(); }
    fetch('/api/notifications/read_all', { method: 'POST' }).then(function(r) {
        return r.json();
    }).then(function() {
        loadUnreadCount();
        loadNotifyList();
        showToast('已全部标为已读');
    }).catch(function() {});
}

function escapeHtml(str) {
    var div = document.createElement('div');
    div.appendChild(document.createTextNode(str));
    return div.innerHTML;
}

// 页面加载时自动初始化通知
document.addEventListener('DOMContentLoaded', function() {
    if (document.getElementById('notify-bell')) {
        initNotifications();
    }
});


// ============================================================
// 移动端菜单
// ============================================================
function toggleMobileMenu() {
    var overlay = document.getElementById('mobile-menu-overlay');
    if (overlay) overlay.style.display = overlay.style.display === 'none' ? '' : 'none';
}

function closeMobileMenu() {
    var overlay = document.getElementById('mobile-menu-overlay');
    if (overlay) overlay.style.display = 'none';
}


// ============================================================
// 全局搜索
// ============================================================
var _searchTimer = null;

function onGlobalSearch(val) {
    clearTimeout(_searchTimer);
    var panel = document.getElementById('search-results');
    if (!panel) return;
    if (!val || val.trim().length < 1) {
        panel.style.display = 'none';
        return;
    }
    _searchTimer = setTimeout(function() {
        fetch('/api/search?q=' + encodeURIComponent(val.trim()))
            .then(function(r) { return r.json(); })
            .then(function(res) {
                var list = res.data || [];
                if (list.length === 0) {
                    panel.innerHTML = '<div class="search-empty">未找到相关结果</div>';
                } else {
                    panel.innerHTML = list.map(function(item) {
                        return '<a class="search-result-item" href="' + item.url + '">'
                            + '<i class="layui-icon ' + item.icon + '"></i>'
                            + '<div><div class="sr-title">' + escapeHtml(item.title) + '</div>'
                            + '<div class="sr-desc">' + escapeHtml(item.desc) + '</div></div></a>';
                    }).join('');
                }
                panel.style.display = '';
            }).catch(function() {});
    }, 300);
}

// 点击外部关闭搜索结果
document.addEventListener('click', function(e) {
    var wrap = document.getElementById('global-search-wrap');
    if (wrap && !wrap.contains(e.target)) {
        var panel = document.getElementById('search-results');
        if (panel) panel.style.display = 'none';
        wrap.classList.remove('focus');
    }
});

// Ctrl+K 快捷键聚焦搜索
document.addEventListener('keydown', function(e) {
    if ((e.ctrlKey || e.metaKey) && e.key === 'k') {
        e.preventDefault();
        var input = document.getElementById('global-search-input');
        if (input) { input.focus(); input.select(); }
    }
});
