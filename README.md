# Bratishka Customs

Учебный сайт тюнинг-ателье на Django и SQLite. На сайте можно посмотреть услуги, автомобили и запчасти, оставить заявку на тюнинг или оформить заказ. Менеджеры ведут заявки и заказы в админке.

## Как запустить

Нужен Python 3.12. Выполните в папке проекта:

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python manage.py migrate
python manage.py loaddata demo_catalog showroom_design tuning_parts service_design
python manage.py setup_roles
python manage.py createsuperuser
python manage.py runserver
```

В Windows для создания окружения используйте `py -3.12 -m venv .venv`, для активации в PowerShell — `.venv\Scripts\Activate.ps1`.

Сайт — http://127.0.0.1:8000/. Админка — http://127.0.0.1:8000/admin/. При локальном запуске без SMTP коды из писем выводятся в терминал. Для реальной отправки скопируйте `.env.example` в `.env` и заполните настройки почты.

Запуск тестов — `python manage.py test`.
