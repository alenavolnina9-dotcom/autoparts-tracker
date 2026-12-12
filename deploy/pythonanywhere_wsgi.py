"""
WSGI-файл для PythonAnywhere.

Скопируйте этот файл в /var/www/USERNAME_pythonanywhere_com_wsgi.py
и замените USERNAME на ваше имя пользователя PythonAnywhere.
"""

import os
import sys

# Путь к папке проекта на PythonAnywhere.
PROJECT_HOME = "/home/USERNAME/autoparts-tracker"

if PROJECT_HOME not in sys.path:
    sys.path.insert(0, PROJECT_HOME)

# На PythonAnywhere приложение работает через WSGI, debug должен быть выключен.
os.environ.setdefault("APP_DEBUG", "0")

from run import app as application  # noqa: E402
