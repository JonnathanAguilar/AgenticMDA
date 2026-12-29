from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import os
from typing import Annotated

from fastapi import Depends, FastAPI, HTTPException, Query, status
from fastapi.security import OAuth2PasswordBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import ( create_engine, String, Integer, Numeric, Date, DateTime,
    ForeignKey, Boolean, UniqueConstraint, select, func, CheckConstraint)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker, Session

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg://postgres:postgres@localhost:5432/app")
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
SECRET_KEY = os.getenv("SECRET_KEY", "change-this-secret-key-before-public-deployment")
ALGORITHM = "HS256"
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2 = OAuth2PasswordBearer(tokenUrl="/auth/login")
app = FastAPI(title="Reina del Cisne API", version="1.0.0")

class Base(DeclarativeBase): pass

class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    username: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(255))

class Supplier(Base):
    __tablename__ = "suppliers"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(160))
    document: Mapped[str] = mapped_column(String(13), unique=True, index=True)
    phone: Mapped[str] = mapped_column(String(10))

class Product(Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200), index=True)
    sale_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    purchase_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), default=0)
    stock: Mapped[Decimal] = mapped_column(Numeric(14, 3), default=0)
    unit: Mapped[str] = mapped_column(String(20))
    expiration_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    size: Mapped[str | None] = mapped_column(String(40), nullable=True)
    color: Mapped[str | None] = mapped_column(String(60), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True)

class Purchase(Base):
    __tablename__ = "purchases"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[int] = mapped_column(Integer, unique=True)
    supplier_id: Mapped[int] = mapped_column(ForeignKey("suppliers.id"))
    purchased_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    items: Mapped[list["PurchaseItem"]] = relationship(cascade="all, delete-orphan")

class PurchaseItem(Base):
    __tablename__ = "purchase_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    purchase_id: Mapped[int] = mapped_column(ForeignKey("purchases.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2))

class Sale(Base):
    __tablename__ = "sales"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[int] = mapped_column(Integer, unique=True)
    sold_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    customer_name: Mapped[str | None] = mapped_column(String(160), nullable=True)
    total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    items: Mapped[list["SaleItem"]] = relationship(cascade="all, delete-orphan")

class SaleItem(Base):
    __tablename__ = "sale_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    sale_id: Mapped[int] = mapped_column(ForeignKey("sales.id"))
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    unit_cost: Mapped[Decimal] = mapped_column(Numeric(12, 2))

class Return(Base):
    __tablename__ = "returns"
    id: Mapped[int] = mapped_column(primary_key=True)
    number: Mapped[int] = mapped_column(Integer, unique=True)
    sale_item_id: Mapped[int] = mapped_column(ForeignKey("sale_items.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    refund_total: Mapped[Decimal] = mapped_column(Numeric(12, 2))
    returned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    reason: Mapped[str | None] = mapped_column(String(300), nullable=True)

class StockAdjustment(Base):
    __tablename__ = "stock_adjustments"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id"))
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3))
    reason: Mapped[str] = mapped_column(String(300))
    adjusted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

Base.metadata.create_all(engine)

def db():
    session = SessionLocal()
    try: yield session
    finally: session.close()

DB = Annotated[Session, Depends(db)]

class Schema(BaseModel):
    model_config = ConfigDict(from_attributes=True)

class Credentials(BaseModel):
    username: str = Field(min_length=1, max_length=80)
    password: str = Field(min_length=8, max_length=72)

class Token(Schema): access_token: str; token_type: str = "bearer"
class SupplierIn(Schema):
    name: str = Field(min_length=1, max_length=160)
    document: str
    phone: str
    @field_validator("document")
    @classmethod
    def valid_document(cls, v):
        if not v.isdigit() or len(v) not in (10,13): raise ValueError("El RUC debe tener 13 dígitos o la cédula 10 dígitos")
        return v
    @field_validator("phone")
    @classmethod
    def valid_phone(cls, v):
        if not v.isdigit() or len(v)!=10: raise ValueError("El celular debe tener 10 dígitos")
        return v
class ProductIn(Schema):
    name: str = Field(min_length=1, max_length=200)
    sale_price: Decimal = Field(ge=0)
    purchase_price: Decimal = Field(default=0, ge=0)
    stock: Decimal = Field(default=0, ge=0)
    unit: str
    expiration_date: date | None = None
    size: str | None = None
    color: str | None = None
    @field_validator("unit")
    @classmethod
    def unit_valid(cls,v):
        if v not in ("libra","kilo","unidad","galón","litro"): raise ValueError("Unidad debe ser libra, kilo, unidad, galón o litro")
        return v
class PurchaseLine(BaseModel):
    product_id: int
    quantity: Decimal = Field(gt=0)
    unit_cost: Decimal = Field(ge=0)
class PurchaseIn(BaseModel): supplier_id: int; items: list[PurchaseLine] = Field(min_length=1); purchased_at: datetime | None = None
class SaleLine(BaseModel): product_id: int; quantity: Decimal = Field(gt=0)
class SaleIn(BaseModel): customer_name: str | None = Field(default=None, max_length=160); items: list[SaleLine] = Field(min_length=1)
class ReturnIn(BaseModel): sale_item_id: int; quantity: Decimal = Field(gt=0); reason: str | None = Field(default=None, max_length=300)
class AdjustmentIn(BaseModel): product_id: int; quantity: Decimal = Field(gt=0); reason: str = Field(min_length=1, max_length=300)

def current_user(token: Annotated[str, Depends(oauth2)], session: DB):
    try: user_id = int(jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])["sub"])
    except (JWTError, KeyError, ValueError): raise HTTPException(401, "Token inválido o vencido", headers={"WWW-Authenticate":"Bearer"})
    user = session.get(User, user_id)
    if not user: raise HTTPException(401, "Usuario no encontrado")
    return user
Auth = Annotated[User, Depends(current_user)]

def next_number(session, model):
    return (session.scalar(select(func.max(model.number))) or 0) + 1
def not_found(item): raise HTTPException(404, f"{item} no encontrado")

@app.get("/health")
def health(session: DB):
    session.execute(select(1)); return {"status":"ok"}

@app.post("/auth/register", response_model=Token, status_code=201)
def register(data: Credentials, session: DB):
    if session.scalar(select(User.id).limit(1)) is not None: raise HTTPException(409, "La cuenta inicial ya fue creada")
    user = User(username=data.username, password_hash=pwd_context.hash(data.password))
    session.add(user)
    try: session.commit()
    except Exception:
        session.rollback(); raise HTTPException(409, "No se pudo crear la cuenta; el nombre puede estar ocupado")
    token=jwt.encode({"sub":str(user.id),"exp":datetime.now(timezone.utc)+timedelta(hours=12)},SECRET_KEY,algorithm=ALGORITHM)
    return {"access_token":token}

@app.post("/auth/login", response_model=Token)
def login(data: Credentials, session: DB):
    user=session.scalar(select(User).where(User.username==data.username))
    if not user or not pwd_context.verify(data.password,user.password_hash): raise HTTPException(401,"Usuario o contraseña incorrectos")
    token=jwt.encode({"sub":str(user.id),"exp":datetime.now(timezone.utc)+timedelta(hours=12)},SECRET_KEY,algorithm=ALGORITHM)
    return {"access_token":token}

@app.post("/suppliers",status_code=201)
def create_supplier(data: SupplierIn, session: DB, _: Auth):
    if session.scalar(select(Supplier).where(Supplier.document==data.document)): raise HTTPException(409,"Ya existe un proveedor con ese documento")
    item=Supplier(**data.model_dump()); session.add(item); session.commit(); session.refresh(item); return item
@app.get("/suppliers")
def suppliers(session: DB, _: Auth): return session.scalars(select(Supplier).order_by(Supplier.name)).all()
@app.get("/suppliers/{supplier_id}")
def get_supplier(supplier_id:int,session:DB,_:Auth): return session.get(Supplier,supplier_id) or not_found("Proveedor")

@app.post("/products",status_code=201)
def create_product(data:ProductIn,session:DB,_:Auth):
    item=Product(**data.model_dump()); session.add(item); session.commit(); session.refresh(item); return item
@app.get("/products")
def products(session:DB,_:Auth,include_inactive:bool=False):
    q=select(Product).order_by(Product.name)
    if not include_inactive:q=q.where(Product.active.is_(True))
    return session.scalars(q).all()
@app.get("/products/{product_id}")
def get_product(product_id:int,session:DB,_:Auth): return session.get(Product,product_id) or not_found("Producto")
@app.patch("/products/{product_id}")
def update_product(product_id:int,data:ProductIn,session:DB,_:Auth):
    item=session.get(Product,product_id)
    if not item:not_found("Producto")
    for k,v in data.model_dump().items():setattr(item,k,v)
    session.commit(); session.refresh(item); return item
@app.delete("/products/{product_id}",status_code=204)
def deactivate_product(product_id:int,session:DB,_:Auth):
    item=session.get(Product,product_id)
    if not item:not_found("Producto")
    item.active=False; session.commit()

@app.post("/purchases",status_code=201)
def create_purchase(data:PurchaseIn,session:DB,_:Auth):
    if not session.get(Supplier,data.supplier_id):not_found("Proveedor")
    ids=[x.product_id for x in data.items]
    if len(ids)!=len(set(ids)):raise HTTPException(422,"No repita productos en la misma compra")
    items=[]; total=Decimal("0")
    for line in data.items:
        p=session.get(Product,line.product_id)
        if not p or not p.active:not_found("Producto activo")
        total+=line.quantity*line.unit_cost
        items.append((p,line))
    purchase=Purchase(number=next_number(session,Purchase),supplier_id=data.supplier_id,purchased_at=data.purchased_at or datetime.now(timezone.utc),total=total)
    session.add(purchase); session.flush()
    for p,l in items:
        p.stock+=l.quantity;p.purchase_price=l.unit_cost
        session.add(PurchaseItem(purchase_id=purchase.id,product_id=p.id,quantity=l.quantity,unit_cost=l.unit_cost))
    session.commit(); return {"id":purchase.id,"number":purchase.number,"supplier_id":purchase.supplier_id,"purchased_at":purchase.purchased_at,"total":purchase.total,"items":[{"product_id":p.id,"quantity":l.quantity,"unit_cost":l.unit_cost} for p,l in items]}
@app.get("/purchases")
def purchases(session:DB,_:Auth):return session.scalars(select(Purchase).order_by(Purchase.number)).all()
@app.get("/purchases/{purchase_id}")
def get_purchase(purchase_id:int,session:DB,_:Auth):return session.get(Purchase,purchase_id) or not_found("Compra")

@app.post("/sales",status_code=201)
def create_sale(data:SaleIn,session:DB,_:Auth):
    ids=[x.product_id for x in data.items]
    if len(ids)!=len(set(ids)):raise HTTPException(422,"No repita productos en la misma venta")
    lines=[]; total=Decimal("0")
    for line in data.items:
        p=session.scalar(select(Product).where(Product.id==line.product_id).with_for_update())
        if not p or not p.active:not_found("Producto activo")
        if p.stock<line.quantity:raise HTTPException(409,f"Existencia insuficiente para '{p.name}': disponible {p.stock} {p.unit}")
        lines.append((p,line));total+=p.sale_price*line.quantity
    sale=Sale(number=next_number(session,Sale),customer_name=data.customer_name,total=total)
    session.add(sale);session.flush()
    for p,l in lines:
        p.stock-=l.quantity
        session.add(SaleItem(sale_id=sale.id,product_id=p.id,quantity=l.quantity,unit_price=p.sale_price,unit_cost=p.purchase_price))
    session.commit()
    return {"id":sale.id,"number":sale.number,"sold_at":sale.sold_at,"customer_name":sale.customer_name,"total":sale.total,"items":[{"product_id":p.id,"name":p.name,"quantity":l.quantity,"unit":p.unit,"unit_price":p.sale_price,"line_total":p.sale_price*l.quantity} for p,l in lines]}
@app.get("/sales")
def sales(session:DB,_:Auth,from_date:date|None=None,to_date:date|None=None):
    q=select(Sale).order_by(Sale.number)
    if from_date:q=q.where(Sale.sold_at>=datetime.combine(from_date,datetime.min.time(),tzinfo=timezone.utc))
    if to_date:q=q.where(Sale.sold_at<datetime.combine(to_date+timedelta(days=1),datetime.min.time(),tzinfo=timezone.utc))
    return session.scalars(q).all()
@app.get("/sales/{sale_id}")
def get_sale(sale_id:int,session:DB,_:Auth):return session.get(Sale,sale_id) or not_found("Venta")

@app.post("/returns",status_code=201)
def create_return(data:ReturnIn,session:DB,_:Auth):
    si=session.scalar(select(SaleItem).where(SaleItem.id==data.sale_item_id).with_for_update())
    if not si:not_found("Línea de venta")
    already=session.scalar(select(func.coalesce(func.sum(Return.quantity),0)).where(Return.sale_item_id==si.id))
    remaining=si.quantity-already
    if data.quantity>remaining:raise HTTPException(409,f"La cantidad devuelta supera lo comprado; queda por devolver {remaining}")
    product=session.scalar(select(Product).where(Product.id==si.product_id).with_for_update())
    refund=si.unit_price*data.quantity
    ret=Return(number=next_number(session,Return),sale_item_id=si.id,quantity=data.quantity,refund_total=refund,reason=data.reason)
    product.stock+=data.quantity;session.add(ret);session.commit()
    return {"id":ret.id,"number":ret.number,"sale_item_id":si.id,"quantity":ret.quantity,"refund_total":ret.refund_total,"returned_at":ret.returned_at}
@app.get("/returns")
def returns(session:DB,_:Auth):return session.scalars(select(Return).order_by(Return.number)).all()

@app.post("/inventory/adjustments",status_code=201)
def adjust_stock(data:AdjustmentIn,session:DB,_:Auth):
    p=session.scalar(select(Product).where(Product.id==data.product_id).with_for_update())
    if not p or not p.active:not_found("Producto activo")
    if data.quantity>p.stock:raise HTTPException(409,f"No puede descontar {data.quantity}; existencia actual {p.stock}")
    p.stock-=data.quantity
    adj=StockAdjustment(product_id=p.id,quantity=data.quantity,reason=data.reason);session.add(adj);session.commit()
    return {"id":adj.id,"product_id":p.id,"quantity":adj.quantity,"reason":adj.reason,"adjusted_at":adj.adjusted_at,"stock":p.stock}
@app.get("/inventory/adjustments")
def adjustments(session:DB,_:Auth):return session.scalars(select(StockAdjustment).order_by(StockAdjustment.adjusted_at.desc())).all()
@app.get("/inventory/low-stock")
def low_stock(session:DB,_:Auth,threshold:Decimal=Query(default=Decimal("3"),ge=0)):
    return session.scalars(select(Product).where(Product.active.is_(True),Product.stock<=threshold).order_by(Product.stock)).all()
@app.get("/inventory")
def inventory(session:DB,_:Auth):return session.scalars(select(Product).where(Product.active.is_(True)).order_by(Product.name)).all()

@app.get("/reports/monthly")
def monthly_report(session:DB,_:Auth,year:int=Query(ge=2000,le=2200),month:int=Query(ge=1,le=12)):
    start=datetime(year,month,1,tzinfo=timezone.utc)
    end=datetime(year+1,1,1,tzinfo=timezone.utc) if month==12 else datetime(year,month+1,1,tzinfo=timezone.utc)
    revenue=session.scalar(select(func.coalesce(func.sum(SaleItem.quantity*SaleItem.unit_price),0)).join(Sale).where(Sale.sold_at>=start,Sale.sold_at<end)) or Decimal("0")
    cogs=session.scalar(select(func.coalesce(func.sum(SaleItem.quantity*SaleItem.unit_cost),0)).join(Sale).where(Sale.sold_at>=start,Sale.sold_at<end)) or Decimal("0")
    refund=session.scalar(select(func.coalesce(func.sum(Return.refund_total),0)).join(SaleItem).join(Sale).where(Return.returned_at>=start,Return.returned_at<end)) or Decimal("0")
    returned_cost=session.scalar(select(func.coalesce(func.sum(Return.quantity*SaleItem.unit_cost),0)).join(SaleItem).join(Sale).where(Return.returned_at>=start,Return.returned_at<end)) or Decimal("0")
    # Compute net quantities by product, subtracting only returns recorded in this month.
    sold_rows=session.execute(select(Product.id,Product.name,Product.unit,func.coalesce(func.sum(SaleItem.quantity),0)).join(SaleItem,SaleItem.product_id==Product.id).join(Sale).where(Sale.sold_at>=start,Sale.sold_at<end).group_by(Product.id,Product.name,Product.unit)).all()
    products=[]
    for pid,name,unit,sold in sold_rows:
        returned=session.scalar(select(func.coalesce(func.sum(Return.quantity),0)).join(SaleItem).join(Sale).where(SaleItem.product_id==pid,Return.returned_at>=start,Return.returned_at<end)) or Decimal("0")
        products.append({"product_id":pid,"name":name,"unit":unit,"quantity_sold":sold-returned})
    return {"year":year,"month":month,"gross_sales":revenue,"refunds":refund,"net_sales":revenue-refund,"gross_cost_of_goods":cogs,"returned_cost":returned_cost,"profit":revenue-cogs-refund+returned_cost,"products_sold":products}

@app.get("/")
def root():return {"name":"Reina del Cisne API","docs":"/docs","health":"/health"}
