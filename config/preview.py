from pathlib import Path

from django.template import Origin
from django.template.loaders.base import Loader


class PreviewLoader(Loader):
    """Последний источник шаблонов для локальной проверки до работы дизайнера."""

    path = Path(__file__).with_name("preview.html")
    pages = {
        "accounts/login.html": "Вход",
        "accounts/register.html": "Регистрация",
        "accounts/verify.html": "Подтверждение email",
        "catalog/home.html": "Bratishka Customs",
        "catalog/car_list.html": "Автосалон",
        "catalog/car_detail.html": "Автомобиль",
        "catalog/service_list.html": "Услуги",
        "catalog/service_detail.html": "Услуга",
        "catalog/article_list.html": "Новости",
        "catalog/article_detail.html": "Статья",
        "catalog/product_detail.html": "Товар",
        "garage/booking_form.html": "Заявка на услугу",
        "garage/submitted.html": "Обращение принято",
        "garage/cart.html": "Корзина",
        "garage/checkout.html": "Оформление заказа",
        "garage/dashboard.html": "Кабинет",
        "garage/booking_list.html": "Мои заявки",
        "garage/booking_detail.html": "Заявка",
        "garage/order_list.html": "Мои заказы",
        "garage/order_detail.html": "Заказ",
        "staff/statistics.html": "Статистика",
        "staff/booking_timing.html": "Время в статусах",
    }

    def get_template_sources(self, template_name):
        if template_name in self.pages:
            yield Origin(str(self.path), template_name=template_name, loader=self)

    def get_contents(self, origin):
        name = origin.template_name
        title = self.pages[name]
        content = self.path.read_text(encoding="utf-8")
        return f'{{% with page="{name}" heading="{title}" %}}\n{content}\n{{% endwith %}}'
