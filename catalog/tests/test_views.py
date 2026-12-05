from datetime import timedelta

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from catalog.models import Article, Car, Product, Service, WorkExample


class PublicCatalogTests(TestCase):
    def test_hidden_positions_are_missing_from_lists_and_details(self):
        car = Car.objects.create(title="Машина", price=100, year=1985, mileage=80000, is_available=False)
        service = Service.objects.create(title="Услуга", price=100, is_active=False)
        product = Product.objects.create(
            title="Товар", price=100, category=Product.Category.ACCESSORY, is_active=False,
        )
        for name, key, obj in [("car", "cars", car), ("service", "services", service), ("product", "products", product)]:
            with self.subTest(section=name):
                page = self.client.get(reverse(f"catalog:{name}_list"))
                if name == "product":
                    self.assertRedirects(page, reverse("catalog:service_list") + "#parts-title")
                else:
                    self.assertFalse(page.context[key].exists())
                self.assertEqual(self.client.get(reverse(f"catalog:{name}_detail", args=[obj.pk])).status_code, 404)

    def test_news_only_shows_published_articles_up_to_now(self):
        published = Article.objects.create(title="Сегодня", text="Новость", is_published=True)
        future = Article.objects.create(
            title="Завтра", text="Будущий выпуск", is_published=True,
            published_at=timezone.now() + timedelta(days=1),
        )
        draft = Article.objects.create(title="Черновик", text="Работа в процессе")

        page = self.client.get(reverse("catalog:article_list"))
        self.assertEqual(list(page.context["articles"]), [published])
        self.assertContains(page, reverse("catalog:article_detail", args=[published.pk]))
        self.assertContains(page, published.title)
        for article in (future, draft):
            self.assertNotContains(page, article.title)
            self.assertEqual(self.client.get(reverse("catalog:article_detail", args=[article.pk])).status_code, 404)

    def test_home_uses_published_works_and_services_show_all_products(self):
        work = WorkExample.objects.create(title="Демонстрационная работа", car_model="ВАЗ 2101")
        WorkExample.objects.create(title="Черновик", car_model="ВАЗ 2105", is_published=False)
        page = self.client.get(reverse("catalog:home"))
        self.assertEqual(list(page.context["works"]), [work])
        self.assertContains(page, work.title)
        self.assertNotContains(page, "Черновик")

        accessory = Product.objects.create(title="Значок", category=Product.Category.ACCESSORY, price=50)
        merch = Product.objects.create(title="Футболка", category=Product.Category.MERCH, price=80, image="products/shirt.jpg")
        page = self.client.get(reverse("catalog:service_list"))
        self.assertNotContains(page, accessory.title)
        self.assertContains(page, merch.title)
        self.assertRedirects(self.client.get(reverse("catalog:product_list")), reverse("catalog:service_list") + "#parts-title")

    def test_showroom_demo_photo_appears_in_list_and_detail(self):
        car = Car.objects.create(pk=2001, title="Машина", price=100, year=1985, mileage=0)
        Car.objects.create(pk=1, title="Машина без фото", price=100, year=1985, mileage=0)
        Car.objects.create(pk=2, title="Машина с фото", price=100, year=1985, mileage=0, image="cars/cover.jpg")
        showroom = self.client.get(reverse("catalog:car_list"))
        self.assertNotContains(showroom, "Машина без фото")
        self.assertContains(showroom, "Машина с фото")
        for route in (reverse("catalog:car_list"), reverse("catalog:car_detail", args=[car.pk])):
            page = self.client.get(route)
            self.assertContains(page, "/static/media/showroom-car-1.png")
            self.assertContains(page, "Пробег уточняется")


class ServiceCatalogTests(TestCase):
    fixtures = ["service_design", "tuning_parts"]

    def test_featured_booking_link_prefills_the_service(self):
        featured = Service.objects.get(pk=3001)
        booking_url = f"{reverse('garage:booking_create')}?service={featured.pk}"
        page = self.client.get(reverse("catalog:service_list"))

        self.assertContains(page, featured.title)
        self.assertContains(page, f'href="{booking_url}"')
        self.assertContains(page, "media/differential-welding.mp4")
        self.assertContains(page, reverse("catalog:service_detail", args=[featured.pk]))
        booking_form = self.client.get(booking_url).context["form"]
        self.assertEqual(booking_form["service"].value(), str(featured.pk))

    def test_service_and_parts_use_updated_catalog_data_and_hide_disabled_rows(self):
        Service.objects.filter(pk=3001).update(is_active=False)
        Service.objects.create(title="Новая услуга", price=120)
        Product.objects.filter(pk=1001).update(title="Обновлённое название запчасти")
        Product.objects.filter(pk=1002).update(is_active=False)
        page = self.client.get(reverse("catalog:service_list"))

        self.assertContains(page, "Новая услуга")
        self.assertContains(page, "Обновлённое название запчасти")
        self.assertContains(page, 'id="parts-title"')
        self.assertNotContains(page, "Заварка дифференциала")
        self.assertNotContains(page, "Укороченные рулевые сошки")
