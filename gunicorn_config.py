"""
Gunicorn 生产部署配置
用法: gunicorn -c gunicorn_config.py "app:create_app()"
"""
import multiprocessing
import os

# 绑定地址和端口
bind = os.environ.get('GUNICORN_BIND', '127.0.0.1:5000')

# 工作进程数（CPU核心数 * 2 + 1）
workers = int(os.environ.get('GUNICORN_WORKERS', multiprocessing.cpu_count() * 2 + 1))

# 工作模式
worker_class = 'sync'

# 超时时间
timeout = 120

# 最大请求数（超过后 worker 自动重启，防止内存泄漏）
max_requests = 1000
max_requests_jitter = 50

# 日志
accesslog = os.environ.get('GUNICORN_ACCESS_LOG', 'logs/access.log')
errorlog = os.environ.get('GUNICORN_ERROR_LOG', 'logs/error.log')
loglevel = 'info'

# 进程名称
proc_name = 'it_asset_mgr'

# 预加载应用
preload_app = True

# 守护进程模式（systemd 管理时设为 False）
daemon = False
