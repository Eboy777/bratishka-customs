from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_safe

from garage.cart import position_key, preview_photo, read_quantities

from .models import Article, Car, Product, Service, WorkExample
from .photos import SHOWROOM_PHOTO_IDS, showroom_photo


WORK_MEDIA = {
    WorkExample.Showcase.RED_HOT: ("media/car1.png", "media/car1.mp4", "media/red-hot-chili-zhiga.png"),
    WorkExample.Showcase.GLAM: ("media/car3.png", "media/car3.mp4", "media/glamurnaya-kopeyka.png"),
    WorkExample.Showcase.SEVEN: ("media/car2.png", "media/car2.mp4", "media/gonchaya-semyorka.png"),
}


@require_safe
def home(request):
    works = WorkExample.objects.filter(is_published=True)
    work_cards = []
    for work in works:
        photo, video, title_image = WORK_MEDIA.get(work.showcase, ("", "", ""))
        work_cards.append({"work": work, "photo": photo, "video": video, "title_image": title_image})
    return render(request, "catalog/home.html", {
        "works": works,
        "work_cards": work_cards,
        "services": Service.objects.filter(is_active=True),
    })


@require_safe
def car_list(request):
    cars = Car.objects.filter(is_available=True).filter(
        ~Q(image="") | Q(pk__in=SHOWROOM_PHOTO_IDS)
    ).order_by("pk")
    quantities = read_quantities(request.session)
    listings = []
    positions = ("50% 75%", "50% 60%", "50% 63%", "50% 63%", "50% 55%", "50% 57%")
    for car in cars:
        photo_index = car.pk - 2001
        photo = showroom_photo(car.pk)
        lines = car.description.splitlines()
        listings.append({
            "car": car,
            "selected": position_key("car", car.pk) in quantities,
            "photo": photo,
            "photo_position": positions[photo_index] if photo else "center",
            "color": lines[0] if photo and lines else "",
            "specs": lines[1:] if photo else [],
        })
    return render(request, "catalog/car_list.html", {
        "cars": cars,
        "listings": listings,
        "has_preview_cars": any(listing["photo"] for listing in listings),
    })


@require_safe
def car_detail(request, pk):
    car = get_object_or_404(Car, pk=pk, is_available=True)
    quantities = read_quantities(request.session)
    return render(request, "catalog/car_detail.html", {
        "car": car,
        "photo": showroom_photo(car.pk),
        "selected": position_key("car", car.pk) in quantities,
    })


@require_safe
def service_list(request):
    service_videos = {
        3001: "media/differential-welding.mp4",
        3002: "media/steering-angle.mp4",
        3003: "media/exterior-customization.mp4",
    }
    services = Service.objects.filter(is_active=True)
    featured_services = [
        {"service": service, "video": service_videos[service.pk]}
        for service in services.filter(pk__in=service_videos).order_by("pk")
    ]
    products = Product.objects.filter(is_active=True).order_by("category", "pk")
    parts = []
    for product in products:
        photo = preview_photo("product", product.pk)
        if product.image or photo:
            parts.append({"product": product, "photo": photo})
    return render(request, "catalog/service_list.html", {
        "services": services,
        "featured_services": featured_services,
        "other_services": services.exclude(pk__in=service_videos),
        "parts": parts,
    })


@require_safe
def service_detail(request, pk):
    service = get_object_or_404(Service, pk=pk, is_active=True)
    return render(request, "catalog/service_detail.html", {"service": service})


def published_articles():
    return Article.objects.filter(is_published=True, published_at__lte=timezone.now())


@require_safe
def article_list(request):
    return render(request, "catalog/article_list.html", {"articles": published_articles()})


@require_safe
def article_detail(request, pk):
    article = get_object_or_404(published_articles(), pk=pk)
    return render(request, "catalog/article_detail.html", {"article": article})


@require_safe
def product_list(request):
    return redirect(f"{reverse('catalog:service_list')}#parts-title")


@require_safe
def product_detail(request, pk):
    product = get_object_or_404(Product, pk=pk, is_active=True)
    return render(request, "catalog/product_detail.html", {"product": product})
