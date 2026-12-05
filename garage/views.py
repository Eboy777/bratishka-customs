from decimal import Decimal
from pathlib import Path

from django.contrib import messages
from django.core.exceptions import ValidationError
from django.db import OperationalError, transaction
from django.http import FileResponse, Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods, require_POST, require_safe

from accounts.codes import ChallengeError, issue_challenge, pending_challenge
from accounts.utils import has_verified_session, verified_login_required
from catalog.models import Service

from . import cart as session_cart
from .assignment import assign_next_manager
from .forms import BookingForm, CartPositionForm, CartQuantityForm, CheckoutForm
from .models import Booking, BookingStatusEvent, BookingUpdate, Order, OrderItem
from .notifications import queue_booking_notification
from .permissions import can_view_booking_work


def _save_customer(form, user):
    record = form.save(commit=False)
    if user is not None:
        record.owner = user
        record.email = user.email
        record.email_verified = True
    record.save()
    return record


def _start_guest_confirmation(request, record, purpose):
    try:
        issue_challenge(
            request, email=record.email, purpose=purpose, target_id=record.pk, reuse_existing=purpose == "order",
        )
    except ChallengeError as error:
        messages.error(request, " ".join(error.messages))
    return redirect("accounts:verify")


@transaction.atomic
def _create_booking(form, user):
    service = form.cleaned_data["service"]
    if not Service.objects.filter(pk=service.pk, is_active=True).exists():
        raise ValidationError("Эта услуга сейчас недоступна. Выберите другую.")

    booking = _save_customer(form, user)
    assign_next_manager(booking)
    BookingUpdate.objects.create(booking=booking, status=booking.status, author=user, note="Заявка принята.")
    BookingStatusEvent.objects.create(
        booking=booking, status=booking.status, author=user, changed_at=booking.created_at,
    )
    if booking.email_verified:
        queue_booking_notification(booking, event_key="created", changes={"created": True})
    return booking


@require_http_methods(["GET", "POST"])
def booking_create(request):
    user = request.user if has_verified_session(request) else None
    if request.method == "GET":
        service = request.GET.get("service", "")
        if len(service) > 19 or not service.isascii() or not service.isdecimal():
            service = ""
        form = BookingForm(user=user, initial={"service": service})
    else:
        form = BookingForm(request.POST, user=user)
        if form.is_valid():
            try:
                booking = _create_booking(form, user)
            except ValidationError as error:
                form.add_error("service", error)
            except OperationalError as error:
                if "locked" not in str(error).lower():
                    raise
                form.add_error(None, "База данных занята. Повторите отправку формы.")
            else:
                if user is None:
                    return _start_guest_confirmation(request, booking, "booking")
                return redirect("garage:submitted")
    return render(request, "garage/booking_form.html", {"form": form})


@require_safe
def submitted(request):
    return render(request, "garage/submitted.html")


@require_safe
def cart_view(request):
    if request.headers.get("Accept") == "application/json":
        response = JsonResponse({"quantities": session_cart.read_quantities(request.session)})
        response["Cache-Control"] = "no-store"
        return response
    items = session_cart.read_items(request.session)
    return render(request, "garage/cart.html", session_cart.cart_context(items))


def _cart_error(request, error):
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"error": error}, status=400)
    messages.error(request, error)
    return redirect("garage:cart")


@require_POST
def cart_add(request):
    data = request.POST.copy()
    data.setdefault("quantity", "1")
    form = CartQuantityForm(data)
    if not form.is_valid():
        return _cart_error(request, "Проверьте позицию и количество в корзине.")

    kind = form.cleaned_data["kind"]
    object_id = form.cleaned_data["object_id"]
    if not session_cart.available_positions(kind).filter(pk=object_id).exists():
        return _cart_error(request, "Эта позиция сейчас недоступна.")

    key = session_cart.position_key(kind, object_id)
    quantities = session_cart.read_quantities(request.session)
    quantity = 1 if kind == "car" else quantities.get(key, 0) + form.cleaned_data["quantity"]
    if quantity > 99:
        return _cart_error(request, "В корзине может быть до 99 единиц одного товара.")

    quantities[key] = quantity
    session_cart.store_quantities(request.session, quantities)
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"quantity": quantity})
    if request.POST.get("return_to") == "showroom":
        return redirect(f"{reverse('catalog:car_list')}#car-{object_id}")
    return redirect("garage:cart")


@require_POST
def cart_update(request):
    form = CartQuantityForm(request.POST)
    if not form.is_valid():
        return _cart_error(request, "Проверьте позицию и количество в корзине.")

    key = session_cart.position_key(form.cleaned_data["kind"], form.cleaned_data["object_id"])
    quantities = session_cart.read_quantities(request.session)
    if key not in quantities:
        return _cart_error(request, "Этой позиции больше нет в корзине.")

    quantities[key] = form.cleaned_data["quantity"]
    session_cart.store_quantities(request.session, quantities)
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"quantity": quantities[key]})
    return redirect("garage:cart")


@require_POST
def cart_remove(request):
    form = CartPositionForm(request.POST)
    if not form.is_valid():
        return _cart_error(request, "Эту позицию не удалось убрать из корзины.")

    object_id = form.cleaned_data["object_id"]
    key = session_cart.position_key(form.cleaned_data["kind"], object_id)
    quantities = session_cart.read_quantities(request.session)
    quantities.pop(key, None)
    session_cart.store_quantities(request.session, quantities)
    if request.headers.get("Accept") == "application/json":
        return JsonResponse({"quantity": 0})
    if request.POST.get("return_to") == "showroom":
        return redirect(f"{reverse('catalog:car_list')}#car-{object_id}")
    return redirect("garage:cart")


@transaction.atomic
def _create_order(form, session, user):
    token = form.cleaned_data["checkout_token"]
    saved = session.get(session_cart.CHECKOUT_KEY, {})
    if token and token == saved.get("token"):
        previous = Order.objects.filter(checkout_token=token).first()
        if previous is not None:
            return previous

    items = session_cart.read_items(session)
    if not items:
        raise ValidationError("Корзина пуста.")
    if any(not item["available"] for item in items):
        raise ValidationError("Некоторые позиции недоступны. Уберите их из корзины.")
    if not token or token != saved.get("token") or session_cart.checkout_snapshot(items) != saved.get("snapshot"):
        raise ValidationError("Проверьте актуальный состав и сумму заказа. Подтвердите оформление еще раз.")

    form.instance.checkout_token = token
    order = _save_customer(form, user)
    OrderItem.objects.bulk_create([
        OrderItem(
            order=order,
            car_id=item["object_id"] if item["kind"] == "car" else None,
            product_id=item["object_id"] if item["kind"] == "product" else None,
            title=item["title"],
            unit_price=item["unit_price"],
            quantity=item["quantity"],
        )
        for item in items
    ])
    assign_next_manager(order)
    return order


def _checkout_complete(request, order_id):
    pending = pending_challenge(request)
    if pending and pending.get("purpose") == "order" and pending.get("target_id") == order_id:
        return redirect("accounts:verify")
    return redirect("garage:submitted")


@require_http_methods(["GET", "POST"])
def checkout(request):
    user = request.user if has_verified_session(request) else None
    if request.method == "POST":
        completed = request.session.get("completed_checkout", {})
        if request.POST.get("checkout_token") and request.POST["checkout_token"] == completed.get("token"):
            return _checkout_complete(request, completed["order_id"])

        form = CheckoutForm(request.POST, user=user)
        if form.is_valid():
            try:
                order = _create_order(form, request.session, user)
            except ValidationError as error:
                form.add_error(None, error)
            except OperationalError as error:
                if "locked" not in str(error).lower():
                    raise
                form.add_error(None, "База данных занята. Повторите отправку формы.")
            else:
                request.session.pop(session_cart.CART_KEY, None)
                request.session.pop(session_cart.CHECKOUT_KEY, None)
                request.session["completed_checkout"] = {"token": order.checkout_token, "order_id": order.pk}
                if user is None and order.owner_id is None and not order.email_verified:
                    return _start_guest_confirmation(request, order, "order")
                return redirect("garage:submitted")

    items = session_cart.read_items(request.session)
    context = session_cart.cart_context(items)
    if not context["cart_can_checkout"]:
        return render(request, "garage/checkout.html", context)

    token = session_cart.checkout_token(request.session, items)
    if request.method == "POST":
        form.data = form.data.copy()
        form.data["checkout_token"] = token
    else:
        form = CheckoutForm(user=user, initial={"checkout_token": token})
    return render(request, "garage/checkout.html", {"form": form, **context})


@require_safe
@verified_login_required
def dashboard(request):
    return render(request, "garage/dashboard.html", {
        "booking_count": Booking.objects.filter(owner=request.user).count(),
        "order_count": Order.objects.filter(owner=request.user).count(),
    })


@require_safe
@verified_login_required
def booking_list(request):
    bookings = Booking.objects.filter(owner=request.user).select_related("service").order_by("-created_at", "-pk")
    return render(request, "garage/booking_list.html", {"bookings": bookings})


@require_safe
@verified_login_required
def booking_detail(request, pk):
    booking = get_object_or_404(Booking.objects.select_related("service"), pk=pk, owner=request.user)
    return render(request, "garage/booking_detail.html", {
        "booking": booking,
        "updates": booking.updates.order_by("created_at", "pk"),
    })


@require_safe
@verified_login_required
def order_list(request):
    orders = Order.objects.filter(owner=request.user).order_by("-created_at", "-pk")
    return render(request, "garage/order_list.html", {"orders": orders})


@require_safe
@verified_login_required
def order_detail(request, pk):
    order = get_object_or_404(Order, pk=pk, owner=request.user)
    items = list(order.items.select_related("car", "product").order_by("pk"))
    for item in items:
        position = item.car or item.product
        item.photo_url = position.image.url if position.image else ""
        item.preview_photo = session_cart.preview_photo("car" if item.car_id else "product", position.pk)
    return render(request, "garage/order_detail.html", {
        "order": order,
        "items": items,
        "order_total": sum((item.line_total for item in items), Decimal("0.00")),
    })


@require_safe
def update_photo(request, booking_pk, pk):
    if not has_verified_session(request):
        raise Http404

    update = get_object_or_404(BookingUpdate.objects.select_related("booking"), pk=pk, booking_id=booking_pk)
    user = request.user
    if update.booking.owner_id != user.pk and not can_view_booking_work(user, update.booking):
        raise Http404
    if not update.image:
        raise Http404
    try:
        source = update.image.open("rb")
    except FileNotFoundError as error:
        raise Http404 from error

    response = FileResponse(source, filename=Path(update.image.name).name)
    response["Cache-Control"] = "private, no-store"
    return response
