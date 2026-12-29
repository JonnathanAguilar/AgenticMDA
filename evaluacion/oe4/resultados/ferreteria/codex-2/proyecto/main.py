from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import os
from typing import Optional

import jwt
from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from pydantic import BaseModel, ConfigDict, Field
from pwdlib import PasswordHash
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, create_engine, func, select
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./ferreteria.db")
engine = create_engine(DATABASE_URL, **({"connect_args": {"check_same_thread": False}} if DATABASE_URL.startswith("sqlite") else {}))
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
SECRET = os.getenv("JWT_SECRET", "local-development-secret-change-me")
ALGORITHM = "HS256"
password_hash = PasswordHash.recommended()
oauth = OAuth2PasswordBearer(tokenUrl="/auth/login")

class Base(DeclarativeBase): pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    password: Mapped[str] = mapped_column(String(255))

class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), index=True)

class Product(Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    unit: Mapped[str] = mapped_column(String(40), default="unidad")
    sale_price: Mapped[Decimal] = mapped_column(Numeric(12,2))
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(12,2))
    stock: Mapped[Decimal] = mapped_column(Numeric(12,3), default=0)
    minimum_stock: Mapped[Decimal] = mapped_column(Numeric(12,3), default=0)
    iva_rate: Mapped[Decimal] = mapped_column(Numeric(4,2), default=Decimal("15.00"))

class Customer(Base):
    __tablename__ = "customers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    identification: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)

class Purchase(Base):
    __tablename__ = "purchases"
    id: Mapped[int] = mapped_column(primary_key=True)
    supplier_id: Mapped[Optional[int]] = mapped_column(ForeignKey("suppliers.id"), nullable=True)
    supplier_name: Mapped[str] = mapped_column(String(200))
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    total: Mapped[Decimal] = mapped_column(Numeric(12,2), default=0)

class PurchaseLine(Base):
    __tablename__ = "purchase_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12,3))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12,2))

class Sale(Base):
    __tablename__ = "sales"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_id: Mapped[Optional[int]] = mapped_column(ForeignKey("customers.id"), nullable=True)
    customer_name: Mapped[str] = mapped_column(String(200))
    identification: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    kind: Mapped[str] = mapped_column(String(20))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(4,2), default=0)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12,2), default=0)
    discount: Mapped[Decimal] = mapped_column(Numeric(12,2), default=0)
    iva: Mapped[Decimal] = mapped_column(Numeric(12,2), default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(12,2), default=0)

class SaleLine(Base):
    __tablename__ = "sale_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    product_name: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12,3))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12,2))
    iva_rate: Mapped[Decimal] = mapped_column(Numeric(4,2))

class Proforma(Base):
    __tablename__ = "proformas"
    id: Mapped[int] = mapped_column(primary_key=True)
    customer_name: Mapped[str] = mapped_column(String(200))
    identification: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    valid_until: Mapped[date]
    discount_percent: Mapped[Decimal] = mapped_column(Numeric(4,2), default=0)
    total: Mapped[Decimal] = mapped_column(Numeric(12,2), default=0)

class ProformaLine(Base):
    __tablename__ = "proforma_lines"
    id: Mapped[int] = mapped_column(primary_key=True)
    proforma_id: Mapped[int] = mapped_column(ForeignKey("proformas.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    product_name: Mapped[str] = mapped_column(String(200))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12,3))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12,2))
    iva_rate: Mapped[Decimal] = mapped_column(Numeric(4,2))

class Expense(Base):
    __tablename__ = "expenses"
    id: Mapped[int] = mapped_column(primary_key=True)
    description: Mapped[str] = mapped_column(String(250))
    amount: Mapped[Decimal] = mapped_column(Numeric(12,2))
    spent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

class Borrow(Base):
    __tablename__ = "borrows"
    id: Mapped[int] = mapped_column(primary_key=True)
    friend_name: Mapped[str] = mapped_column(String(200))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(12,3))
    returned_quantity: Mapped[Decimal] = mapped_column(Numeric(12,3), default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

def get_db():
    db = SessionLocal()
    try: yield db
    finally: db.close()

class Input(BaseModel): model_config = ConfigDict(from_attributes=True)
class UserIn(BaseModel): username: str = Field(min_length=2, max_length=80); password: str = Field(min_length=8)
class SupplierIn(BaseModel): name: str = Field(min_length=1, max_length=200)
class ProductIn(BaseModel):
    name: str; unit: str = "unidad"; sale_price: Decimal = Field(gt=0); purchase_price: Decimal = Field(ge=0); stock: Decimal = Field(default=Decimal(0), ge=0); minimum_stock: Decimal = Field(default=Decimal(0), ge=0); iva_rate: Decimal = Decimal("15")
class ProductPatch(BaseModel):
    name: Optional[str] = None; unit: Optional[str] = None; sale_price: Optional[Decimal] = None; purchase_price: Optional[Decimal] = None; stock: Optional[Decimal] = None; minimum_stock: Optional[Decimal] = None; iva_rate: Optional[Decimal] = None
class CustomerIn(BaseModel): name: str; identification: Optional[str] = None; phone: Optional[str] = None; address: Optional[str] = None
class LineIn(BaseModel): product_id: int; quantity: Decimal = Field(gt=0); unit_price: Optional[Decimal] = Field(default=None, gt=0); sale_price: Optional[Decimal] = Field(default=None, gt=0)
class PurchaseIn(BaseModel): supplier_id: Optional[int] = None; supplier_name: Optional[str] = None; received_at: Optional[datetime] = None; lines: list[LineIn] = Field(min_length=1)
class SaleIn(BaseModel): customer_name: str; identification: Optional[str] = None; phone: Optional[str] = None; address: Optional[str] = None; kind: str = "factura"; discount_percent: Decimal = 0; lines: list[LineIn] = Field(min_length=1)
class ProformaIn(BaseModel): customer_name: str; identification: Optional[str] = None; valid_until: date; discount_percent: Decimal = 0; lines: list[LineIn] = Field(min_length=1)
class ExpenseIn(BaseModel): description: str; amount: Decimal = Field(gt=0); spent_at: Optional[datetime] = None
class BorrowIn(BaseModel): friend_name: str; product_id: int; quantity: Decimal = Field(gt=0)
class ReturnIn(BaseModel): quantity: Decimal = Field(gt=0)

app = FastAPI(title="Ferretería API", version="1.0.0", description="Gestión de productos, inventario, ventas, compras y reportes.")
@app.on_event("startup")
def startup(): Base.metadata.create_all(bind=engine)

def current_user(token: str = Depends(oauth), db: Session = Depends(get_db)):
    try:
        data = jwt.decode(token, SECRET, algorithms=[ALGORITHM]); user = db.get(User, int(data["sub"]))
    except Exception: user = None
    if not user: raise HTTPException(401, "Token inválido o vencido", headers={"WWW-Authenticate": "Bearer"})
    return user

def money(v): return Decimal(v).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
def check_discount(v):
    if v not in (Decimal("0"), Decimal("2"), Decimal("3")): raise HTTPException(422, "El descuento permitido es 0 %, 2 % o 3 %")
def valid_iva(v):
    if v not in (Decimal("0"), Decimal("5"), Decimal("15")): raise HTTPException(422, "El IVA debe ser 0 %, 5 % o 15 %")

@app.get("/health")
def health(): return {"status":"ok"}

@app.post("/auth/register", status_code=201)
def register(data: UserIn, db: Session = Depends(get_db)):
    if db.scalar(select(func.count(User.id))) != 0: raise HTTPException(409, "La primera cuenta ya fue creada; solo un usuario autenticado puede agregar cuentas")
    user = User(username=data.username, password=password_hash.hash(data.password)); db.add(user); db.commit(); db.refresh(user)
    return {"id":user.id,"username":user.username}

@app.post("/auth/users", status_code=201)
def add_user(data: UserIn, db: Session = Depends(get_db), _: User = Depends(current_user)):
    user = User(username=data.username, password=password_hash.hash(data.password)); db.add(user)
    try: db.commit()
    except Exception: db.rollback(); raise HTTPException(409, "El nombre de usuario ya existe")
    db.refresh(user); return {"id":user.id,"username":user.username}

@app.post("/auth/login")
def login(data: UserIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.username == data.username))
    if not user or not password_hash.verify(data.password, user.password): raise HTTPException(401, "Usuario o contraseña incorrectos")
    token = jwt.encode({"sub":str(user.id),"exp":datetime.now(timezone.utc)+timedelta(hours=12)}, SECRET, algorithm=ALGORITHM)
    return {"access_token":token,"token_type":"bearer"}

@app.post("/suppliers", status_code=201)
def add_supplier(data: SupplierIn, db: Session=Depends(get_db), _:User=Depends(current_user)):
    x=Supplier(name=data.name); db.add(x); db.commit(); db.refresh(x); return x
@app.get("/suppliers")
def suppliers(db:Session=Depends(get_db), _:User=Depends(current_user)): return db.scalars(select(Supplier).order_by(Supplier.name)).all()

@app.post("/products", status_code=201)
def add_product(data:ProductIn, db:Session=Depends(get_db), _:User=Depends(current_user)):
    valid_iva(data.iva_rate)
    p=Product(**data.model_dump()); db.add(p); db.commit(); db.refresh(p); return p
@app.get("/products")
def products(db:Session=Depends(get_db), _:User=Depends(current_user)): return db.scalars(select(Product).order_by(Product.name)).all()
@app.get("/products/{pid}")
def product(pid:int, db:Session=Depends(get_db), _:User=Depends(current_user)):
    p=db.get(Product,pid)
    if not p: raise HTTPException(404,"Producto no encontrado")
    return p
@app.patch("/products/{pid}")
def update_product(pid:int, data:ProductPatch, db:Session=Depends(get_db), _:User=Depends(current_user)):
    p=db.get(Product,pid)
    if not p: raise HTTPException(404,"Producto no encontrado")
    changes=data.model_dump(exclude_unset=True)
    if "iva_rate" in changes: valid_iva(changes["iva_rate"])
    for k,v in changes.items(): setattr(p,k,v)
    db.commit(); db.refresh(p); return p

@app.post("/customers", status_code=201)
def add_customer(data:CustomerIn, db:Session=Depends(get_db), _:User=Depends(current_user)):
    c=Customer(**data.model_dump()); db.add(c); db.commit(); db.refresh(c); return c
@app.get("/customers")
def customers(db:Session=Depends(get_db), _:User=Depends(current_user)): return db.scalars(select(Customer).order_by(Customer.name)).all()

@app.post("/purchases", status_code=201)
def create_purchase(data:PurchaseIn, db:Session=Depends(get_db), _:User=Depends(current_user)):
    supplier=None
    if data.supplier_id:
        supplier=db.get(Supplier,data.supplier_id)
        if not supplier: raise HTTPException(404,"Proveedor no encontrado")
    name=supplier.name if supplier else data.supplier_name
    if not name: raise HTTPException(422,"Indica un proveedor registrado o el nombre de quien vendió la mercadería")
    rows=[]; total=Decimal(0)
    for line in data.lines:
        p=db.get(Product,line.product_id)
        if not p: raise HTTPException(404,f"Producto {line.product_id} no encontrado")
        price=line.unit_price if line.unit_price is not None else p.purchase_price
        rows.append((p,line,price)); total+=price*line.quantity
    purchase=Purchase(supplier_id=supplier.id if supplier else None,supplier_name=name,received_at=data.received_at or datetime.now(timezone.utc),total=money(total))
    db.add(purchase); db.flush()
    for p,line,price in rows:
        p.stock+=line.quantity; p.purchase_price=price
        # A changed purchase cost can be accompanied by the new retail price.
        if line.sale_price is not None: p.sale_price=line.sale_price
        db.add(PurchaseLine(purchase_id=purchase.id,product_id=p.id,quantity=line.quantity,unit_price=price))
    db.commit(); db.refresh(purchase); return purchase
@app.get("/purchases")
def purchases(date_from:Optional[date]=None,date_to:Optional[date]=None,db:Session=Depends(get_db),_:User=Depends(current_user)):
    q=select(Purchase).order_by(Purchase.received_at.desc())
    if date_from:q=q.where(func.date(Purchase.received_at)>=date_from)
    if date_to:q=q.where(func.date(Purchase.received_at)<=date_to)
    return db.scalars(q).all()
@app.get("/products/{pid}/last-purchase")
def last_purchase(pid:int,db:Session=Depends(get_db),_:User=Depends(current_user)):
    if not db.get(Product,pid):raise HTTPException(404,"Producto no encontrado")
    row=db.execute(select(PurchaseLine,Purchase).join(Purchase).where(PurchaseLine.product_id==pid).order_by(Purchase.received_at.desc()).limit(1)).first()
    if not row:return {"product_id":pid,"last_purchase":None}
    line,purchase=row
    return {"product_id":pid,"date":purchase.received_at,"supplier":purchase.supplier_name,"quantity":line.quantity,"unit_price":line.unit_price}

def calculate_lines(db, lines, use_current_price=True):
    entries=[]; subtotal=Decimal(0); iva=Decimal(0)
    for line in lines:
        p=db.get(Product,line.product_id)
        if not p:raise HTTPException(404,f"Producto {line.product_id} no encontrado")
        price=p.sale_price if use_current_price or line.unit_price is None else line.unit_price
        entries.append((p,line,price)); subtotal+=price*line.quantity
    return entries,subtotal

@app.post("/sales", status_code=201)
def create_sale(data:SaleIn,db:Session=Depends(get_db),_:User=Depends(current_user)):
    if data.kind not in ("factura","nota_venta"):raise HTTPException(422,"El tipo debe ser factura o nota_venta")
    check_discount(data.discount_percent)
    entries,subtotal=calculate_lines(db,data.lines)
    for p,line,price in entries:
        if p.stock<line.quantity:raise HTTPException(409,f"Stock insuficiente para {p.name}; disponible: {p.stock}. Registra primero el préstamo recibido")
    discount=money(subtotal*data.discount_percent/100); taxable=Decimal(0)
    # Nota de venta: el cliente no solicita IVA; la factura calcula IVA por producto después del descuento.
    if data.kind=="factura": taxable=sum((price*line.quantity*(1-data.discount_percent/100)*p.iva_rate/100 for p,line,price in entries),Decimal(0))
    vat=money(taxable); total=money(subtotal-discount+vat)
    sale=Sale(customer_name=data.customer_name,identification=data.identification,phone=data.phone,address=data.address,kind=data.kind,discount_percent=data.discount_percent,subtotal=money(subtotal),discount=discount,iva=vat,total=total)
    db.add(sale); db.flush()
    for p,line,price in entries:
        p.stock-=line.quantity
        db.add(SaleLine(sale_id=sale.id,product_id=p.id,product_name=p.name,quantity=line.quantity,unit_price=price,iva_rate=p.iva_rate))
    db.commit(); db.refresh(sale); return sale
@app.get("/sales")
def sales(date_from:Optional[date]=None,date_to:Optional[date]=None,db:Session=Depends(get_db),_:User=Depends(current_user)):
    q=select(Sale).order_by(Sale.created_at.desc())
    if date_from:q=q.where(func.date(Sale.created_at)>=date_from)
    if date_to:q=q.where(func.date(Sale.created_at)<=date_to)
    return db.scalars(q).all()

@app.post("/proformas",status_code=201)
def create_proforma(data:ProformaIn,db:Session=Depends(get_db),_:User=Depends(current_user)):
    check_discount(data.discount_percent)
    if data.valid_until<date.today():raise HTTPException(422,"La fecha de validez no puede estar en el pasado")
    entries,subtotal=calculate_lines(db,data.lines)
    discount=money(subtotal*data.discount_percent/100)
    vat=sum((price*line.quantity*(1-data.discount_percent/100)*p.iva_rate/100 for p,line,price in entries),Decimal(0))
    pro=Proforma(customer_name=data.customer_name,identification=data.identification,valid_until=data.valid_until,discount_percent=data.discount_percent,total=money(subtotal-discount+vat))
    db.add(pro); db.flush()
    for p,line,price in entries:db.add(ProformaLine(proforma_id=pro.id,product_id=p.id,product_name=p.name,quantity=line.quantity,unit_price=price,iva_rate=p.iva_rate))
    db.commit();db.refresh(pro);return pro
@app.get("/proformas")
def proformas(db:Session=Depends(get_db),_:User=Depends(current_user)):return db.scalars(select(Proforma).order_by(Proforma.created_at.desc())).all()

@app.post("/expenses",status_code=201)
def add_expense(data:ExpenseIn,db:Session=Depends(get_db),_:User=Depends(current_user)):
    e=Expense(description=data.description,amount=data.amount,spent_at=data.spent_at or datetime.now(timezone.utc));db.add(e);db.commit();db.refresh(e);return e
@app.get("/expenses")
def expenses(date_from:Optional[date]=None,date_to:Optional[date]=None,db:Session=Depends(get_db),_:User=Depends(current_user)):
    q=select(Expense).order_by(Expense.spent_at.desc())
    if date_from:q=q.where(func.date(Expense.spent_at)>=date_from)
    if date_to:q=q.where(func.date(Expense.spent_at)<=date_to)
    return db.scalars(q).all()

@app.post("/borrows",status_code=201)
def borrow(data:BorrowIn,db:Session=Depends(get_db),_:User=Depends(current_user)):
    p=db.get(Product,data.product_id)
    if not p:raise HTTPException(404,"Producto no encontrado")
    p.stock+=data.quantity;b=Borrow(friend_name=data.friend_name,product_id=p.id,quantity=data.quantity);db.add(b);db.commit();db.refresh(b);return b
@app.post("/borrows/{borrow_id}/return")
def return_borrow(borrow_id:int,data:ReturnIn,db:Session=Depends(get_db),_:User=Depends(current_user)):
    b=db.get(Borrow,borrow_id)
    if not b:raise HTTPException(404,"Préstamo no encontrado")
    if b.returned_quantity+data.quantity>b.quantity:raise HTTPException(409,"La cantidad devuelta supera lo prestado")
    p=db.get(Product,b.product_id)
    if p.stock<data.quantity:raise HTTPException(409,"No hay suficiente inventario para reponer esta cantidad")
    b.returned_quantity+=data.quantity;p.stock-=data.quantity;db.commit();db.refresh(b);return b
@app.get("/borrows")
def borrows(db:Session=Depends(get_db),_:User=Depends(current_user)):return db.scalars(select(Borrow).order_by(Borrow.created_at.desc())).all()

@app.get("/reports/daily")
def daily_report(day:date=date.today(),db:Session=Depends(get_db),_:User=Depends(current_user)):
    ps=db.scalars(select(Purchase).where(func.date(Purchase.received_at)==day).order_by(Purchase.received_at)).all()
    ss=db.scalars(select(Sale).where(func.date(Sale.created_at)==day).order_by(Sale.created_at)).all()
    purchase_detail=[{"id":p.id,"supplier":p.supplier_name,"date":p.received_at,"total":p.total,"lines":db.scalars(select(PurchaseLine).where(PurchaseLine.purchase_id==p.id)).all()} for p in ps]
    sale_detail=[{"id":s.id,"customer":s.customer_name,"kind":s.kind,"date":s.created_at,"subtotal":s.subtotal,"discount":s.discount,"iva":s.iva,"total":s.total,"lines":db.scalars(select(SaleLine).where(SaleLine.sale_id==s.id)).all()} for s in ss]
    return {"date":day,"purchase_total":money(sum((p.total for p in ps),Decimal(0))),"purchases":purchase_detail,"sales_total":money(sum((s.total for s in ss),Decimal(0))),"sales":sale_detail}
@app.get("/reports/monthly")
def monthly_report(year:int,month:int,db:Session=Depends(get_db),_:User=Depends(current_user)):
    if month<1 or month>12:raise HTTPException(422,"El mes debe estar entre 1 y 12")
    start=date(year,month,1);end=date(year+1,1,1) if month==12 else date(year,month+1,1)
    sales_rows=db.scalars(select(Sale).where(func.date(Sale.created_at)>=start,func.date(Sale.created_at)<end)).all()
    expense_rows=db.scalars(select(Expense).where(func.date(Expense.spent_at)>=start,func.date(Expense.spent_at)<end)).all()
    income=money(sum((s.total for s in sales_rows),Decimal(0)));expenses_total=money(sum((e.amount for e in expense_rows),Decimal(0)))
    return {"year":year,"month":month,"income":income,"expenses":expenses_total,"profit":money(income-expenses_total),"sales_count":len(sales_rows),"expenses_detail":expense_rows}
@app.get("/reports/low-stock")
def low_stock(db:Session=Depends(get_db),_:User=Depends(current_user)):
    return db.scalars(select(Product).where(Product.stock<=Product.minimum_stock).order_by(Product.name)).all()
