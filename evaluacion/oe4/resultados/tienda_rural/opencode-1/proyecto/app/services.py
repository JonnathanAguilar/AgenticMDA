"""Lógica de negocio de inventario, compras, ventas y devoluciones."""

from __future__ import annotations

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import local_today
from .deps import BusinessError
from .models import (
    Counter,
    InventoryMovement,
    Loss,
    MovementType,
    Product,
    Purchase,
    PurchaseItem,
    ReturnItem,
    Sale,
    SaleItem,
    SaleReturn,
    Supplier,
)
from .schemas import (
    InitialStockCreate,
    LossCreate,
    PurchaseCreate,
    ReturnCreate,
    ReturnItemCreate,
    SaleCreate,
)

CENT = Decimal("0.01")
MILLI = Decimal("0.001")


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def quantity(value: Decimal) -> Decimal:
    return value.quantize(MILLI, rounding=ROUND_HALF_UP)


def as_decimal(value: object) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if value is None:
        return Decimal("0")
    return Decimal(str(value))


def fmt_quantity(value: Decimal) -> str:
    text = format(value.normalize(), "f")
    return text if text else "0"


def get_supplier(db: Session, supplier_id: int) -> Supplier:
    supplier = db.get(Supplier, supplier_id)
    if supplier is None:
        raise BusinessError(404, "Proveedor no encontrado.")
    return supplier


def get_product(db: Session, product_id: int, *, lock: bool = False) -> Product:
    statement = select(Product).where(Product.id == product_id)
    if lock:
        statement = statement.with_for_update()
    product = db.scalar(statement)
    if product is None:
        raise BusinessError(404, "Producto no encontrado.")
    return product


def get_locked_products(db: Session, product_ids: list[int]) -> dict[int, Product]:
    """Bloquea los productos en orden de id para evitar interbloqueos."""
    ids = sorted(set(product_ids))
    products = db.scalars(
        select(Product)
        .where(Product.id.in_(ids))
        .order_by(Product.id)
        .with_for_update()
    ).all()
    found = {product.id: product for product in products}
    missing = [str(product_id) for product_id in ids if product_id not in found]
    if missing:
        raise BusinessError(
            404,
            "Producto(s) no encontrado(s): " + ", ".join(missing) + ".",
        )
    return found


def add_movement(
    db: Session,
    *,
    product: Product,
    movement_type: MovementType,
    delta: Decimal,
    stock_after: Decimal,
    unit_cost: Decimal | None,
    reason: str | None,
    reference_type: str | None,
    reference_id: int | None,
    movement_date: date,
) -> InventoryMovement:
    movement = InventoryMovement(
        product=product,
        movement_type=movement_type,
        quantity_delta=quantity(delta),
        stock_after=quantity(stock_after),
        unit_cost=money(unit_cost) if unit_cost is not None else None,
        reason=reason,
        reference_type=reference_type,
        reference_id=reference_id,
        movement_date=movement_date,
    )
    db.add(movement)
    return movement


def create_sale(db: Session, payload: SaleCreate) -> Sale:
    products = get_locked_products(
        db, [item.product_id for item in payload.items]
    )

    # El contador con bloqueo de fila garantiza números consecutivos sin huecos
    # en ventas confirmadas.
    counter = db.scalar(
        select(Counter).where(Counter.name == "sale_number").with_for_update()
    )
    if counter is None:
        counter = Counter(name="sale_number", value=0)
        db.add(counter)
        db.flush()
    counter.value += 1

    sale_date = local_today()
    sale = Sale(
        number=counter.value,
        sale_date=sale_date,
        customer_name=payload.customer_name,
        total=Decimal("0"),
    )
    db.add(sale)
    db.flush()  # asigna el id para referenciarlo en los movimientos

    total = Decimal("0")
    for item in payload.items:
        product = products[item.product_id]
        requested = quantity(item.quantity)
        if product.stock < requested:
            raise BusinessError(
                400,
                f"No hay suficiente existencia de '{product.name}'. "
                f"Disponible: {fmt_quantity(product.stock)} {product.unit.value}; "
                f"solicitado: {fmt_quantity(requested)}.",
            )

        unit_price = product.sale_price
        unit_cost = product.purchase_price
        subtotal = money(requested * unit_price)
        profit = money(requested * (unit_price - unit_cost))

        product.stock = quantity(product.stock - requested)
        sale.items.append(
            SaleItem(
                product=product,
                quantity=requested,
                unit_price=unit_price,
                unit_cost=unit_cost,
                subtotal=subtotal,
                profit=profit,
                returned_quantity=Decimal("0"),
            )
        )
        add_movement(
            db,
            product=product,
            movement_type=MovementType.SALE,
            delta=-requested,
            stock_after=product.stock,
            unit_cost=unit_cost,
            reason=f"Venta #{sale.number}",
            reference_type="sale",
            reference_id=sale.id,
            movement_date=sale_date,
        )
        total += subtotal

    sale.total = money(total)
    db.commit()
    return sale


def create_purchase(db: Session, payload: PurchaseCreate) -> Purchase:
    supplier = get_supplier(db, payload.supplier_id)
    products = get_locked_products(
        db, [item.product_id for item in payload.items]
    )

    purchase_date = payload.purchase_date or local_today()
    purchase = Purchase(
        supplier=supplier,
        purchase_date=purchase_date,
        notes=payload.notes,
        total=Decimal("0"),
    )
    db.add(purchase)
    db.flush()

    total = Decimal("0")
    for item in payload.items:
        product = products[item.product_id]
        received = quantity(item.quantity)
        unit_cost = money(item.unit_cost)
        subtotal = money(received * unit_cost)

        product.stock = quantity(product.stock + received)
        product.purchase_price = unit_cost
        if all(existing.id != supplier.id for existing in product.suppliers):
            product.suppliers.append(supplier)

        purchase.items.append(
            PurchaseItem(
                product=product,
                quantity=received,
                unit_cost=unit_cost,
                subtotal=subtotal,
            )
        )
        add_movement(
            db,
            product=product,
            movement_type=MovementType.PURCHASE,
            delta=received,
            stock_after=product.stock,
            unit_cost=unit_cost,
            reason=f"Compra #{purchase.id}",
            reference_type="purchase",
            reference_id=purchase.id,
            movement_date=purchase_date,
        )
        total += subtotal

    purchase.total = money(total)
    db.commit()
    return purchase


def create_return(db: Session, sale_id: int, payload: ReturnCreate) -> SaleReturn:
    sale = db.scalar(
        select(Sale)
        .where(Sale.id == sale_id)
        .with_for_update()
    )
    if sale is None:
        raise BusinessError(404, "Venta no encontrada.")

    sale_items = {item.id: item for item in sale.items}
    resolved: list[tuple[SaleItem, ReturnItemCreate]] = []
    seen_sale_items: set[int] = set()
    for item in payload.items:
        sale_item: SaleItem | None = None
        if item.sale_item_id is not None:
            sale_item = sale_items.get(item.sale_item_id)
            if sale_item is None:
                raise BusinessError(
                    400,
                    f"La línea de venta {item.sale_item_id} no pertenece a la "
                    f"venta #{sale.number}.",
                )
            if (
                item.product_id is not None
                and sale_item.product_id != item.product_id
            ):
                raise BusinessError(
                    400,
                    "La línea de venta indicada no corresponde al producto "
                    "seleccionado.",
                )
        else:
            candidates = [
                line for line in sale.items if line.product_id == item.product_id
            ]
            if not candidates:
                raise BusinessError(
                    400,
                    f"El producto {item.product_id} no forma parte de la venta "
                    f"#{sale.number}.",
                )
            sale_item = candidates[0]

        if sale_item.id in seen_sale_items:
            raise BusinessError(
                400,
                "No se puede repetir la misma línea de venta en una devolución; "
                "junte las cantidades en una sola línea.",
            )
        seen_sale_items.add(sale_item.id)
        resolved.append((sale_item, item))

    products = get_locked_products(
        db, [sale_item.product_id for sale_item, _ in resolved]
    )

    return_date = local_today()
    sale_return = SaleReturn(
        sale=sale,
        return_date=return_date,
        reason=payload.reason,
        total_refund=Decimal("0"),
        total_profit_reduction=Decimal("0"),
    )
    db.add(sale_return)
    db.flush()

    total_refund = Decimal("0")
    total_reduction = Decimal("0")
    for sale_item, item in resolved:
        product = products[sale_item.product_id]
        returned = quantity(item.quantity)
        available = quantity(sale_item.quantity - sale_item.returned_quantity)
        if returned > available:
            raise BusinessError(
                400,
                f"No se puede devolver {fmt_quantity(returned)} de "
                f"'{product.name}': solo quedan {fmt_quantity(available)} "
                "por devolver de esta venta.",
            )

        refund = money(returned * sale_item.unit_price)
        profit_reduction = money(
            returned * (sale_item.unit_price - sale_item.unit_cost)
        )

        sale_item.returned_quantity = quantity(
            sale_item.returned_quantity + returned
        )
        product.stock = quantity(product.stock + returned)

        sale_return.items.append(
            ReturnItem(
                sale_item=sale_item,
                product=product,
                quantity=returned,
                unit_price=sale_item.unit_price,
                unit_cost=sale_item.unit_cost,
                refund=refund,
                profit_reduction=profit_reduction,
            )
        )
        add_movement(
            db,
            product=product,
            movement_type=MovementType.RETURN,
            delta=returned,
            stock_after=product.stock,
            unit_cost=sale_item.unit_cost,
            reason=payload.reason,
            reference_type="return",
            reference_id=sale_return.id,
            movement_date=return_date,
        )
        total_refund += refund
        total_reduction += profit_reduction

    sale_return.total_refund = money(total_refund)
    sale_return.total_profit_reduction = money(total_reduction)
    db.commit()
    return sale_return


def add_initial_stock(db: Session, payload: InitialStockCreate) -> InventoryMovement:
    product = get_product(db, payload.product_id, lock=True)
    added = quantity(payload.quantity)
    unit_cost = money(payload.unit_cost)
    entry_date = payload.entry_date or local_today()

    product.stock = quantity(product.stock + added)
    product.purchase_price = unit_cost

    movement = add_movement(
        db,
        product=product,
        movement_type=MovementType.INITIAL,
        delta=added,
        stock_after=product.stock,
        unit_cost=unit_cost,
        reason="Inventario inicial",
        reference_type="initial",
        reference_id=None,
        movement_date=entry_date,
    )
    db.commit()
    return movement


def create_loss(db: Session, payload: LossCreate) -> Loss:
    product = get_product(db, payload.product_id, lock=True)
    removed = quantity(payload.quantity)
    if product.stock < removed:
        raise BusinessError(
            400,
            f"No hay suficiente existencia de '{product.name}' para descontar. "
            f"Disponible: {fmt_quantity(product.stock)} {product.unit.value}; "
            f"solicitado: {fmt_quantity(removed)}.",
        )

    loss_date = payload.loss_date or local_today()
    product.stock = quantity(product.stock - removed)
    loss = Loss(
        product=product,
        quantity=removed,
        reason=payload.reason,
        notes=payload.notes,
        loss_date=loss_date,
    )
    db.add(loss)
    db.flush()

    add_movement(
        db,
        product=product,
        movement_type=MovementType.LOSS,
        delta=-removed,
        stock_after=product.stock,
        unit_cost=product.purchase_price,
        reason=payload.reason,
        reference_type="loss",
        reference_id=loss.id,
        movement_date=loss_date,
    )
    db.commit()
    return loss
