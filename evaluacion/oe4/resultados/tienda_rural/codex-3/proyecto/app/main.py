from datetime import date, datetime
from decimal import Decimal
import os
from typing import Optional

from fastapi import FastAPI, Depends, HTTPException, Query
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import ( create_engine, String, Integer, Numeric, Date, DateTime,
    ForeignKey, CheckConstraint, select, func)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker, Session

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/app")
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)

class Base(DeclarativeBase): pass

class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    identification: Mapped[str] = mapped_column(String(13), unique=True)
    phone: Mapped[str] = mapped_column(String(10))

class Product(Base):
    __tablename__ = "products"
    __table_args__ = (CheckConstraint("sale_price >= 0 AND purchase_price >= 0 AND stock >= 0"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(180), index=True)
    sale_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    stock: Mapped[Decimal] = mapped_column(Numeric(12, 3), default=0)
    unit: Mapped[str] = mapped_column(String(20))
    expiry_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    size: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    color: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)

class ProductSupplier(Base):
    __tablename__ = "product_suppliers"
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), primary_key=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id", ondelete="CASCADE"), primary_key=True)

class Purchase(Base):
    __tablename__ = "purchases"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[date] = mapped_column(Date, default=date.today)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    items: Mapped[list["PurchaseItem"]] = relationship(cascade="all, delete-orphan")

class PurchaseItem(Base):
    __tablename__ = "purchase_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id", ondelete="CASCADE"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2))

class Sale(Base):
    __tablename__ = "sales"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    customer_name: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    items: Mapped[list["SaleItem"]] = relationship(cascade="all, delete-orphan")

class SaleItem(Base):
    __tablename__ = "sale_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id", ondelete="CASCADE"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2))

class ReturnRecord(Base):
    __tablename__ = "returns"
    id: Mapped[int] = mapped_column(primary_key=True)
    date: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id"))
    refund_total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    items: Mapped[list["ReturnItem"]] = relationship(cascade="all, delete-orphan")

class ReturnItem(Base):
    __tablename__ = "return_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    return_id: Mapped[int] = mapped_column(ForeignKey("returns.id", ondelete="CASCADE"))
    sale_item_id: Mapped[int] = mapped_column(ForeignKey("sale_items.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))

class InventoryAdjustment(Base):
    __tablename__ = "inventory_adjustments"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    date: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    quantity: Mapped[Decimal] = mapped_column(Numeric(12, 3))
    reason: Mapped[str] = mapped_column(String(300))

class SupplierIn(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    identification: str = Field(pattern=r"^(\d{10}|\d{13})$")
    phone: str = Field(pattern=r"^\d{10}$")

class SupplierOut(SupplierIn):
    id: int
    model_config = ConfigDict(from_attributes=True)

class ProductIn(BaseModel):
    name: str = Field(min_length=1, max_length=180)
    sale_price: Decimal = Field(ge=0)
    purchase_price: Decimal = Field(ge=0)
    stock: Decimal = Field(default=Decimal("0"), ge=0)
    unit: str
    supplier_ids: list[int] = Field(default_factory=list)
    expiry_date: Optional[date] = None
    size: Optional[str] = None
    color: Optional[str] = None
    @field_validator("unit")
    @classmethod
    def valid_unit(cls, v):
        if v not in {"libra", "kilo", "unidad", "galón", "litro"}:
            raise ValueError("Unidad debe ser libra, kilo, unidad, galón o litro")
        return v

class ProductOut(BaseModel):
    id: int; name: str; sale_price: Decimal; purchase_price: Decimal; stock: Decimal
    unit: str; expiry_date: Optional[date]; size: Optional[str]; color: Optional[str]
    model_config = ConfigDict(from_attributes=True)

class PurchaseItemIn(BaseModel):
    product_id: int
    quantity: Decimal = Field(gt=0)
    unit_cost: Decimal = Field(ge=0)

class PurchaseIn(BaseModel):
    supplier_id: int
    date: date = Field(default_factory=date.today)
    items: list[PurchaseItemIn] = Field(min_length=1)

class SaleItemIn(BaseModel):
    product_id: int
    quantity: Decimal = Field(gt=0)

class SaleIn(BaseModel):
    customer_name: Optional[str] = Field(default=None, max_length=160)
    items: list[SaleItemIn] = Field(min_length=1)

class AdjustmentIn(BaseModel):
    quantity: Decimal = Field(gt=0)
    reason: str = Field(min_length=1, max_length=300)

class ReturnItemIn(BaseModel):
    sale_item_id: int
    quantity: Decimal = Field(gt=0)

class ReturnIn(BaseModel):
    items: list[ReturnItemIn] = Field(min_length=1)

app = FastAPI(title="Reina del Cisne API", version="1.0.0")
@app.on_event("startup")
def startup(): Base.metadata.create_all(engine)

def db_session():
    db = SessionLocal()
    try: yield db
    finally: db.close()

def missing(what): raise HTTPException(404, f"{what} no existe")
def bad(message): raise HTTPException(400, message)
def commit(db):
    try: db.commit()
    except Exception:
        db.rollback()
        raise

@app.get("/health")
def health(): return {"status": "ok"}

@app.post("/suppliers", response_model=SupplierOut, status_code=201)
def create_supplier(data: SupplierIn, db: Session = Depends(db_session)):
    if db.scalar(select(Supplier).where(Supplier.identification == data.identification)):
        bad("Ya existe un proveedor con esa identificación")
    obj = Supplier(**data.model_dump()); db.add(obj); commit(db); db.refresh(obj); return obj

@app.get("/suppliers", response_model=list[SupplierOut])
def list_suppliers(db: Session = Depends(db_session)): return list(db.scalars(select(Supplier).order_by(Supplier.name)))

@app.post("/products", response_model=ProductOut, status_code=201)
def create_product(data: ProductIn, db: Session = Depends(db_session)):
    fields = data.model_dump(exclude={"supplier_ids"})
    obj = Product(**fields); db.add(obj); db.flush()
    for sid in set(data.supplier_ids):
        if not db.get(Supplier, sid): bad(f"Proveedor {sid} no existe")
        db.add(ProductSupplier(product_id=obj.id, supplier_id=sid))
    commit(db); db.refresh(obj); return obj

@app.get("/products", response_model=list[ProductOut])
def list_products(db: Session = Depends(db_session), low_stock: bool = False):
    q = select(Product).order_by(Product.name)
    if low_stock: q = q.where(Product.stock <= 3)
    return list(db.scalars(q))

@app.get("/products/{product_id}", response_model=ProductOut)
def get_product(product_id: int, db: Session = Depends(db_session)):
    obj = db.get(Product, product_id)
    if not obj: missing("Producto")
    return obj

@app.post("/purchases", status_code=201)
def create_purchase(data: PurchaseIn, db: Session = Depends(db_session)):
    if not db.get(Supplier, data.supplier_id): missing("Proveedor")
    # Prevalidate all lines before changing inventory.
    products = {}
    for item in data.items:
        p = db.get(Product, item.product_id)
        if not p: missing(f"Producto {item.product_id}")
        products[item.product_id] = p
    purchase = Purchase(supplier_id=data.supplier_id, date=data.date); db.add(purchase); db.flush()
    for item in data.items:
        p = products[item.product_id]
        p.stock += item.quantity; p.purchase_price = item.unit_cost
        db.add(PurchaseItem(purchase_id=purchase.id, product_id=p.id, quantity=item.quantity, unit_cost=item.unit_cost))
        db.add(ProductSupplier(product_id=p.id, supplier_id=data.supplier_id))
    commit(db); return {"id": purchase.id, "date": purchase.date, "supplier_id": purchase.supplier_id}

@app.get("/purchases")
def list_purchases(db: Session = Depends(db_session)):
    return [{"id": p.id, "date": p.date, "supplier_id": p.supplier_id,
             "items": [{"product_id": i.product_id, "quantity": i.quantity, "unit_cost": i.unit_cost} for i in p.items]}
            for p in db.scalars(select(Purchase).order_by(Purchase.id.desc())).all()]

@app.post("/sales", status_code=201)
def create_sale(data: SaleIn, db: Session = Depends(db_session)):
    prods = {}
    for item in data.items:
        p = db.scalar(select(Product).where(Product.id == item.product_id).with_for_update())
        if not p: missing(f"Producto {item.product_id}")
        prods[item.product_id] = p
    totals = {}
    for item in data.items: totals[item.product_id] = totals.get(item.product_id, Decimal(0)) + item.quantity
    for pid, quantity in totals.items():
        if prods[pid].stock < quantity: bad(f"Existencia insuficiente de '{prods[pid].name}': disponible {prods[pid].stock}")
    total = sum((item.quantity * prods[item.product_id].sale_price for item in data.items), Decimal(0))
    sale = Sale(customer_name=data.customer_name, total=total); db.add(sale); db.flush()
    for item in data.items:
        p = prods[item.product_id]; price = p.sale_price
        p.stock -= item.quantity
        db.add(SaleItem(sale_id=sale.id, product_id=p.id, quantity=item.quantity, unit_price=price, unit_cost=p.purchase_price))
    commit(db)
    return {"id": sale.id, "number": f"V-{sale.id:06d}", "date": sale.date, "customer_name": sale.customer_name, "total": total,
            "items": [{"product_id": it.product_id, "quantity": it.quantity, "unit_price": it.unit_price} for it in sale.items]}

@app.get("/sales")
def list_sales(db: Session = Depends(db_session)):
    return [{"id": s.id, "number": f"V-{s.id:06d}", "date": s.date, "customer_name": s.customer_name, "total": s.total,
             "items": [{"id": i.id, "product_id": i.product_id, "quantity": i.quantity, "unit_price": i.unit_price, "unit_cost": i.unit_cost} for i in s.items]}
            for s in db.scalars(select(Sale).order_by(Sale.id.desc())).all()]

@app.post("/sales/{sale_id}/returns", status_code=201)
def return_sale(sale_id: int, data: ReturnIn, db: Session = Depends(db_session)):
    if not db.get(Sale, sale_id): missing("Venta")
    line_ids = {x.sale_item_id for x in data.items}
    lines = {x.id: x for x in db.scalars(select(SaleItem).where(SaleItem.id.in_(line_ids), SaleItem.sale_id == sale_id).with_for_update())}
    if len(lines) != len(line_ids): bad("Cada línea devuelta debe pertenecer a esta venta")
    returned = {lid: db.scalar(select(func.coalesce(func.sum(ReturnItem.quantity), 0)).join(ReturnRecord).where(ReturnItem.sale_item_id == lid)) or Decimal(0) for lid in line_ids}
    requested = {}
    for it in data.items:
        requested[it.sale_item_id] = requested.get(it.sale_item_id, Decimal(0)) + it.quantity
    products = {}
    for line_id, quantity in requested.items():
        line = lines[line_id]
        if returned[line_id] + quantity > line.quantity: bad("La cantidad devuelta supera la cantidad comprada")
        p = db.scalar(select(Product).where(Product.id == line.product_id).with_for_update())
        products[line.product_id] = p
    refund = sum((it.quantity * lines[it.sale_item_id].unit_price for it in data.items), Decimal(0))
    rec = ReturnRecord(sale_id=sale_id, refund_total=refund); db.add(rec); db.flush()
    for it in data.items:
        line = lines[it.sale_item_id]; products[line.product_id].stock += it.quantity
        db.add(ReturnItem(return_id=rec.id, sale_item_id=line.id, quantity=it.quantity))
    commit(db); return {"id": rec.id, "sale_id": sale_id, "refund_total": refund}

@app.post("/products/{product_id}/adjustments", status_code=201)
def adjust_inventory(product_id: int, data: AdjustmentIn, db: Session = Depends(db_session)):
    p = db.scalar(select(Product).where(Product.id == product_id).with_for_update())
    if not p: missing("Producto")
    if p.stock < data.quantity: bad(f"Existencia insuficiente: disponible {p.stock}")
    p.stock -= data.quantity
    record = InventoryAdjustment(product_id=product_id, quantity=data.quantity, reason=data.reason)
    db.add(record); commit(db); db.refresh(record); return {"id": record.id, "product_id": product_id, "quantity": record.quantity, "reason": record.reason, "date": record.date}

@app.get("/reports/monthly")
def monthly_report(year: int = Query(ge=2000, le=9999), month: int = Query(ge=1, le=12), db: Session = Depends(db_session)):
    start = date(year, month, 1); end = date(year + (month == 12), month % 12 + 1, 1)
    lower, upper = datetime.combine(start, datetime.min.time()), datetime.combine(end, datetime.min.time())
    sale_items = db.scalars(select(SaleItem).join(Sale).where(Sale.date >= lower, Sale.date < upper)).all()
    counts = {}; profit = Decimal(0)
    for item in sale_items:
        counts[item.product_id] = counts.get(item.product_id, Decimal(0)) + item.quantity
        profit += item.quantity * (item.unit_price - item.unit_cost)
    return_rows = db.execute(select(ReturnItem, SaleItem).join(ReturnRecord, ReturnRecord.id == ReturnItem.return_id).join(SaleItem, SaleItem.id == ReturnItem.sale_item_id).where(ReturnRecord.date >= lower, ReturnRecord.date < upper)).all()
    for returned_item, sale_line in return_rows:
        counts[sale_line.product_id] = counts.get(sale_line.product_id, Decimal(0)) - returned_item.quantity
        profit -= returned_item.quantity * (sale_line.unit_price - sale_line.unit_cost)
    out = []
    for pid, qty in counts.items():
        if qty != 0:
            p = db.get(Product, pid); out.append({"product_id": pid, "product_name": p.name, "net_quantity_sold": qty})
    return {"year": year, "month": month, "profit": profit, "products": out}

@app.get("/reports/low-stock", response_model=list[ProductOut])
def low_stock(db: Session = Depends(db_session)): return list(db.scalars(select(Product).where(Product.stock <= 3).order_by(Product.stock, Product.name)))
