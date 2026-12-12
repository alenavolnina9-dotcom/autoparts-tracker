# Деплой «АвтоДеталь» на PythonAnywhere

Инструкция рассчитана на бесплатный аккаунт **PythonAnywhere Beginner**.
Проект — Flask + SQLite, поэтому PythonAnywhere подходит лучше, чем Streamlit
Cloud: база хранится в файле и не пропадает при перезапуске.

В примерах ниже замените:

- `USERNAME` — на ваше имя пользователя PythonAnywhere;
- `CHANGE_ME...` — на свои пароли и секреты.

Итоговый адрес сайта: `https://USERNAME.pythonanywhere.com`.

---

## 0. Требования

- Аккаунт PythonAnywhere.
- Репозиторий на GitHub, в корне которого лежат `run.py`, `app/`,
  `requirements.txt`. Не должно быть лишней вложенной папки
  `autoparts-tracker/autoparts-tracker/`.
- Python 3.11, 3.12 или 3.13. В инструкции используется 3.13; если в вашем
  аккаунте её нет, выберите 3.12 и замените команды.

---

## 1. Загрузить код

Откройте **Consoles → Bash** и выполните:

```bash
cd ~
git clone https://github.com/USERNAME/autoparts-tracker.git
cd autoparts-tracker
ls
```

В списке должны быть:

```text
app  deploy  requirements.txt  run.py  tests
```

Если репозиторий приватный, настройте SSH-ключ на PythonAnywhere или загрузите
архив через вкладку **Files**.

Проверьте, что путь к проекту именно такой:

```text
/home/USERNAME/autoparts-tracker
```

---

## 2. Создать виртуальное окружение

В том же Bash-консоли:

```bash
cd ~/autoparts-tracker
mkvirtualenv --python=/usr/bin/python3.13 autoparts-venv
pip install --upgrade pip
pip install -r requirements.txt
```

Если команда `mkvirtualenv` не найдена:

```bash
cd ~/autoparts-tracker
python3.13 -m venv .venv
source .venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
```

Во втором случае виртуальное окружение будет лежать здесь:

```text
/home/USERNAME/autoparts-tracker/.venv
```

Проверка:

```bash
python -c "import flask, dotenv, tzdata; print('ok')"
```

Должно вывести `ok`.

---

## 3. Создать `.env` и `secrets/.env`

Настройки без секретов:

```bash
cd ~/autoparts-tracker
cp deploy/env.pythonanywhere.example .env
nano .env
```

Пароли и ключи — в отдельную папку `secrets/`, она в `.gitignore`:

```bash
mkdir -p ~/autoparts-tracker/secrets
cp deploy/secrets.env.example ~/autoparts-tracker/secrets/.env
nano ~/autoparts-tracker/secrets/.env
```

Заполните значения:

`.env`:

```dotenv
DATABASE_PATH=/home/USERNAME/autoparts-tracker/instance/autoparts.sqlite3
APP_TIMEZONE=Europe/Moscow
APP_DEBUG=0
APP_HOST=127.0.0.1
APP_PORT=5000

SEED_DEFAULT_USERS=1
SEED_ADMIN_USERNAME=admin
SEED_MANAGER_USERNAME=manager

NOTIFICATION_CHANNEL=sms
SMS_MODE=console
MAX_MODE=console
```

`secrets/.env`:

```dotenv
SECRET_KEY=длинная-случайная-строка
SEED_ADMIN_PASSWORD=ВАШ_СИЛЬНЫЙ_ПАРОЛЬ
SEED_MANAGER_PASSWORD=ВАШ_ПАРОЛЬ_МЕНЕДЖЕРА
DEMO_ACCESS=0
SMS_API_KEY=
SMS_AUTH_HEADER=
MAX_BOT_TOKEN=
```

Сгенерировать `SECRET_KEY`:

```bash
python -c "import secrets; print(secrets.token_urlsafe(48))"
```

Сохраните файлы: в `nano` — `Ctrl+O`, Enter, затем `Ctrl+X`.

Важно:

- `DATABASE_PATH` должен быть **абсолютным** и указывать внутрь проекта;
- не загружайте локальные `instance/` и `secrets/` — на сервере они создаются
  заново, а база и секреты должны принадлежать только вам;
- пароли из `secrets/.env` применяются только при создании пользователей в
  пустой базе, поэтому задайте их **до** первого запуска;
- после первого запуска и создания пользователей поставьте
  `SEED_DEFAULT_USERS=0`, чтобы при случайном удалении базы пользователи
  не создались снова с этими паролями.

---

## 4. Создать веб-приложение

1. Откройте вкладку **Web**.
2. Нажмите **Add a new web app**.
3. Выберите **Manual configuration**, не «Flask».
4. Выберите **Python 3.13** (или 3.12).
5. Заполните:

| Поле | Значение |
| --- | --- |
| Source code | `/home/USERNAME/autoparts-tracker` |
| Working directory | `/home/USERNAME/autoparts-tracker` |
| Virtualenv | `autoparts-venv` или `/home/USERNAME/autoparts-tracker/.venv` |

Если виртуальное окружение создавалось через `mkvirtualenv`, достаточно
указать короткое имя `autoparts-venv`.

---

## 5. Настроить WSGI-файл

На вкладке **Web** в разделе **Code** нажмите ссылку на WSGI-файл. Обычно это:

```text
/var/www/USERNAME_pythonanywhere_com_wsgi.py
```

Удалите всё содержимое и вставьте код из файла
`deploy/pythonanywhere_wsgi.py`, заменив `USERNAME`:

```python
import os
import sys

PROJECT_HOME = "/home/USERNAME/autoparts-tracker"

if PROJECT_HOME not in sys.path:
    sys.path.insert(0, PROJECT_HOME)

os.environ.setdefault("APP_DEBUG", "0")

from run import app as application  # noqa: E402
```

Сохраните файл.

---

## 6. Настроить статические файлы

На вкладке **Web** в разделе **Static files** добавьте:

| URL | Directory |
| --- | --- |
| `/static/` | `/home/USERNAME/autoparts-tracker/app/static` |

Это нужно для CSS, JavaScript и иконок PWA. Без этого сайт откроется, но будет
без оформления.

---

## 7. Первый запуск

Нажмите зелёную кнопку **Reload** на вкладке **Web**.

Первый запрос создаст:

```text
/home/USERNAME/autoparts-tracker/instance/autoparts.sqlite3
```

и применит миграции `001`, `002`, `003`.

Проверить пользователей можно в Bash:

```bash
cd ~/autoparts-tracker
workon autoparts-venv
# или: source .venv/bin/activate
flask --app run.py list-users
```

Сменить пароль администратора:

```bash
flask --app run.py set-password admin
```

Добавить демонстрационные заказы:

```bash
flask --app run.py seed-demo
```

Откройте сайт:

```text
https://USERNAME.pythonanywhere.com
```

Войдите с логином `admin` и паролем из `secrets/.env` (`SEED_ADMIN_PASSWORD`).
Если пароль не задавали, он записан в `instance/initial_passwords.txt`.

---

## 8. Если сайт не открывается

1. Вкладка **Web** → ссылка **Error log**.
2. Проверьте последние строки лога:
   ```bash
   tail -n 100 /var/log/USERNAME.pythonanywhere.com.error.log
   ```
3. Типичные ошибки:

| Ошибка | Причина |
| --- | --- |
| `ModuleNotFoundError: No module named 'flask'` | Неверно указан virtualenv или не установлены зависимости |
| `ModuleNotFoundError: No module named 'app'` | Неверный путь в WSGI-файле или лишняя вложенная папка |
| `no such table` | Не применились миграции; проверьте `DATABASE_PATH` и перезагрузите приложение |
| CSS не загружается | Не добавлено статическое правило `/static/` |
| `502` / `Error code: 502` | Ошибка импорта WSGI; смотрите Error log |

После исправления кода или `.env` всегда нажимайте **Reload**.

---

## 9. Обновление проекта

Если код лежит в GitHub:

```bash
cd ~/autoparts-tracker
git pull
workon autoparts-venv
# или: source .venv/bin/activate
pip install -r requirements.txt
```

Затем **Web → Reload**.

Если зависимости не менялись, `pip install` можно пропустить.

---

## 10. Резервная копия базы

```bash
mkdir -p ~/backups
cp ~/autoparts-tracker/instance/autoparts.sqlite3 \
   ~/backups/autoparts-$(date +%F-%H%M).sqlite3
cp -r ~/autoparts-tracker/secrets \
   ~/backups/secrets-$(date +%F-%H%M)
ls -lh ~/backups
```

Файл можно скачать через вкладку **Files**. Для регулярных копий настройте
**Tasks** (на бесплатном аккаунте доступна одна задача).

---

## 11. Ограничения бесплатного аккаунта

- Внешние HTTP-запросы ограничены белым списком. Реальные webhook-запросы к
  SMS/MAX-провайдерам могут не работать. Для демонстрации оставьте
  `SMS_MODE=console` и `MAX_MODE=console`; для реальных уведомлений нужен
  платный аккаунт или проверенный провайдер.
- Одно веб-приложение и ограниченное количество CPU-секунд в день.
- SQLite подходит для небольшого магазина. Не включайте несколько workers,
  чтобы избежать блокировок записи.
- HTTPS на `*.pythonanywhere.com` уже включён; принудительное перенаправление
  можно включить на вкладке **Web**.

---

## 12. Чек-лист

- [ ] В корне проекта на PythonAnywhere есть `run.py`, `app/`, `requirements.txt`.
- [ ] Создано виртуальное окружение, `pip install -r requirements.txt` прошёл.
- [ ] Создан `.env` с абсолютным `DATABASE_PATH`.
- [ ] Создан `secrets/.env` с `SECRET_KEY` и сильными паролями.
- [ ] `secrets/` и `.env` не попали в GitHub.
- [ ] В Web указан правильный Source code и Virtualenv.
- [ ] WSGI-файл содержит путь `/home/USERNAME/autoparts-tracker`.
- [ ] Добавлено статическое правило `/static/`.
- [ ] Нажата кнопка **Reload**.
- [ ] Сайт открывается, вход работает, CSS загружается.
- [ ] После первого запуска `SEED_DEFAULT_USERS=0`.
- [ ] Сделан бэкап базы и папки `secrets/`.
