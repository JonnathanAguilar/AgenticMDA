import os
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Optional

from fastapi import Depends, FastAPI, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, create_engine, func
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship, sessionmaker

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./ferreteria.db")
engine = create_engine(DATABASE_URL, pool_pre_ping=True, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)
SECRET = os.getenv("JWT_SECRET", "change-this-secret-before-public-deployment")
pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
bearer = HTTPBearer(auto_error=False)
app = FastAPI(title="Ferretería API", version="1.0.0", description="Gestión de inventario, compras, ventas, proformas y reportes.")

class Base(DeclarativeBase): pass
class User(Base):
    __tablename__="users"
    id: Mapped[int]=mapped_column(primary_key=True); username: Mapped[str]=mapped_column(String(80), unique=True); password_hash: Mapped[str]=mapped_column(String(255))
class Supplier(Base):
    __tablename__="suppliers"
    id: Mapped[int]=mapped_column(primary_key=True); name: Mapped[str]=mapped_column(String(200), unique=True)
class Product(Base):
    __tablename__="products"
    id: Mapped[int]=mapped_column(primary_key=True); name: Mapped[str]=mapped_column(String(200), unique=True); unit: Mapped[str]=mapped_column(String(30), default="unidad")
    sale_price: Mapped[Decimal]=mapped_column(Numeric(12,2)); purchase_price: Mapped[Decimal]=mapped_column(Numeric(12,2)); stock: Mapped[Decimal]=mapped_column(Numeric(14,3), default=0)
    minimum_stock: Mapped[Decimal]=mapped_column(Numeric(14,3), default=0); vat_rate: Mapped[Decimal]=mapped_column(Numeric(5,2), default=15)
class Customer(Base):
    __tablename__="customers"
    id: Mapped[int]=mapped_column(primary_key=True); name: Mapped[str]=mapped_column(String(200)); identification: Mapped[str]=mapped_column(String(30)); phone: Mapped[str]=mapped_column(String(40)); address: Mapped[str]=mapped_column(String(300))
class Purchase(Base):
    __tablename__="purchases"
    id: Mapped[int]=mapped_column(primary_key=True); supplier_id: Mapped[Optional[int]]=mapped_column(ForeignKey("suppliers.id"), nullable=True); supplier_name: Mapped[str]=mapped_column(String(200)); received_at: Mapped[date]=mapped_column(Date); total: Mapped[Decimal]=mapped_column(Numeric(14,2)); created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)
    lines: Mapped[list["PurchaseLine"]]=relationship(cascade="all, delete-orphan")
class PurchaseLine(Base):
    __tablename__="purchase_lines"
    id: Mapped[int]=mapped_column(primary_key=True); purchase_id: Mapped[int]=mapped_column(ForeignKey("purchases.id")); product_id: Mapped[int]=mapped_column(ForeignKey("products.id")); quantity: Mapped[Decimal]=mapped_column(Numeric(14,3)); unit_cost: Mapped[Decimal]=mapped_column(Numeric(12,2)); product_name: Mapped[str]=mapped_column(String(200))
class Sale(Base):
    __tablename__="sales"
    id: Mapped[int]=mapped_column(primary_key=True); customer_id: Mapped[int]=mapped_column(ForeignKey("customers.id")); kind: Mapped[str]=mapped_column(String(20)); discount_rate: Mapped[Decimal]=mapped_column(Numeric(4,2)); subtotal: Mapped[Decimal]=mapped_column(Numeric(14,2)); discount: Mapped[Decimal]=mapped_column(Numeric(14,2)); vat: Mapped[Decimal]=mapped_column(Numeric(14,2)); total: Mapped[Decimal]=mapped_column(Numeric(14,2)); electronic_status: Mapped[str]=mapped_column(String(30), default="not_applicable"); created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)
    lines: Mapped[list["SaleLine"]]=relationship(cascade="all, delete-orphan")
class SaleLine(Base):
    __tablename__="sale_lines"
    id: Mapped[int]=mapped_column(primary_key=True); sale_id: Mapped[int]=mapped_column(ForeignKey("sales.id")); product_id: Mapped[int]=mapped_column(ForeignKey("products.id")); product_name: Mapped[str]=mapped_column(String(200)); quantity: Mapped[Decimal]=mapped_column(Numeric(14,3)); unit_price: Mapped[Decimal]=mapped_column(Numeric(12,2)); vat_rate: Mapped[Decimal]=mapped_column(Numeric(5,2)); line_total: Mapped[Decimal]=mapped_column(Numeric(14,2))
class Quote(Base):
    __tablename__="quotes"
    id: Mapped[int]=mapped_column(primary_key=True); customer_id: Mapped[int]=mapped_column(ForeignKey("customers.id")); valid_until: Mapped[date]=mapped_column(Date); discount_rate: Mapped[Decimal]=mapped_column(Numeric(4,2)); subtotal: Mapped[Decimal]=mapped_column(Numeric(14,2)); discount: Mapped[Decimal]=mapped_column(Numeric(14,2)); vat: Mapped[Decimal]=mapped_column(Numeric(14,2)); total: Mapped[Decimal]=mapped_column(Numeric(14,2)); created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)
    lines: Mapped[list["QuoteLine"]]=relationship(cascade="all, delete-orphan")
class QuoteLine(Base):
    __tablename__="quote_lines"
    id: Mapped[int]=mapped_column(primary_key=True); quote_id: Mapped[int]=mapped_column(ForeignKey("quotes.id")); product_id: Mapped[int]=mapped_column(ForeignKey("products.id")); product_name: Mapped[str]=mapped_column(String(200)); quantity: Mapped[Decimal]=mapped_column(Numeric(14,3)); unit_price: Mapped[Decimal]=mapped_column(Numeric(12,2)); vat_rate: Mapped[Decimal]=mapped_column(Numeric(5,2))
class Expense(Base):
    __tablename__="expenses"
    id: Mapped[int]=mapped_column(primary_key=True); description: Mapped[str]=mapped_column(String(250)); amount: Mapped[Decimal]=mapped_column(Numeric(14,2)); spent_on: Mapped[date]=mapped_column(Date)
class Loan(Base):
    __tablename__="loans"
    id: Mapped[int]=mapped_column(primary_key=True); product_id: Mapped[int]=mapped_column(ForeignKey("products.id")); product_name: Mapped[str]=mapped_column(String(200)); quantity: Mapped[Decimal]=mapped_column(Numeric(14,3)); friend_name: Mapped[str]=mapped_column(String(200)); returned: Mapped[Decimal]=mapped_column(Numeric(14,3), default=0); created_at: Mapped[datetime]=mapped_column(DateTime, default=datetime.utcnow)

class AuthIn(BaseModel): username: str; password: str = Field(min_length=8)
class SupplierIn(BaseModel): name: str = Field(min_length=1, max_length=200)
class ProductIn(BaseModel):
    name: str; sale_price: Decimal = Field(ge=0); purchase_price: Decimal = Field(ge=0); stock: Decimal = Field(default=0, ge=0); minimum_stock: Decimal = Field(default=0, ge=0); vat_rate: Decimal = Field(default=15); unit: str = "unidad"
class CustomerIn(BaseModel): name: str; identification: str; phone: str = ""; address: str = ""
class LineIn(BaseModel): product_id: int; quantity: Decimal = Field(gt=0); unit_price: Optional[Decimal] = Field(default=None, ge=0)
class PurchaseIn(BaseModel): supplier_id: Optional[int]=None; supplier_name: Optional[str]=None; received_at: date = Field(default_factory=date.today); lines: list[LineIn]
class SaleIn(BaseModel): customer_id: int; kind: str = "factura"; discount_rate: Decimal = 0; lines: list[LineIn]
class QuoteIn(BaseModel): customer_id: int; valid_until: date; discount_rate: Decimal = 0; lines: list[LineIn]
class ExpenseIn(BaseModel): description: str; amount: Decimal = Field(gt=0); spent_on: date = Field(default_factory=date.today)
class LoanIn(BaseModel): product_id: int; quantity: Decimal = Field(gt=0); friend_name: str
class ReturnIn(BaseModel): quantity: Decimal = Field(gt=0)

def dbdep():
    db=SessionLocal()
    try: yield db
    finally: db.close()
def current_user(creds: HTTPAuthorizationCredentials=Depends(bearer), db: Session=Depends(dbdep)):
    if creds is None: raise HTTPException(401,"Se requiere token Bearer")
    try: uid=jwt.decode(creds.credentials,SECRET,algorithms=["HS256"]).get("sub")
    except JWTError: raise HTTPException(401,"Token inválido o expirado")
    user=db.get(User,int(uid)) if uid else None
    if not user: raise HTTPException(401,"Token inválido")
    return user
def money(x): return Decimal(x).quantize(Decimal("0.01"))
def validate_discount(rate):
    if rate not in (Decimal("0"),Decimal("2"),Decimal("3")): raise HTTPException(422,"El descuento permitido es 0 %, 2 % o 3 %")
def customer_or_404(db,id):
    obj=db.get(Customer,id)
    if not obj: raise HTTPException(404,"Cliente no encontrado")
    return obj
@app.on_event("startup")
def startup(): Base.metadata.create_all(engine)
@app.get("/health")
def health(): return {"status":"ok"}
@app.post("/auth/register",status_code=201)
def register(data:AuthIn,db:Session=Depends(dbdep)):
    if db.query(User).count(): raise HTTPException(409,"La cuenta inicial ya fue creada")
    u=User(username=data.username,password_hash=pwd.hash(data.password)); db.add(u); db.commit(); db.refresh(u)
    token=jwt.encode({"sub":str(u.id),"exp":datetime.utcnow()+timedelta(hours=12)},SECRET,algorithm="HS256")
    return {"access_token":token,"token_type":"bearer"}
@app.post("/auth/login")
def login(data:AuthIn,db:Session=Depends(dbdep)):
    u=db.query(User).filter_by(username=data.username).first()
    if not u or not pwd.verify(data.password,u.password_hash): raise HTTPException(401,"Usuario o contraseña incorrectos")
    return {"access_token":jwt.encode({"sub":str(u.id),"exp":datetime.utcnow()+timedelta(hours=12)},SECRET,algorithm="HS256"),"token_type":"bearer"}
@app.post("/suppliers",status_code=201)
def add_supplier(data:SupplierIn,db:Session=Depends(dbdep),_:User=Depends(current_user)):
    obj=Supplier(name=data.name); db.add(obj)
    try: db.commit()
    except Exception: db.rollback(); raise HTTPException(409,"Ya existe un proveedor con ese nombre")
    db.refresh(obj); return obj
@app.get("/suppliers")
def suppliers(db:Session=Depends(dbdep),_:User=Depends(current_user)): return db.query(Supplier).order_by(Supplier.name).all()
@app.post("/products",status_code=201)
def add_product(data:ProductIn,db:Session=Depends(dbdep),_:User=Depends(current_user)):
    if data.vat_rate not in (0,5,15): raise HTTPException(422,"IVA permitido: 0, 5 o 15")
    obj=Product(**data.model_dump()); db.add(obj)
    try: db.commit()
    except Exception: db.rollback(); raise HTTPException(409,"Ya existe un producto con ese nombre")
    db.refresh(obj); return obj
@app.get("/products")
def products(db:Session=Depends(dbdep),_:User=Depends(current_user)): return db.query(Product).order_by(Product.name).all()
@app.get("/products/low-stock")
def low_stock(db:Session=Depends(dbdep),_:User=Depends(current_user)):
    return db.query(Product).filter(Product.stock<=Product.minimum_stock).order_by(Product.name).all()
@app.get("/products/{product_id}/last-purchase")
def last_purchase(product_id:int,db:Session=Depends(dbdep),_:User=Depends(current_user)):
    if not db.get(Product,product_id): raise HTTPException(404,"Producto no encontrado")
    row=db.query(PurchaseLine,Purchase).join(Purchase,PurchaseLine.purchase_id==Purchase.id).filter(PurchaseLine.product_id==product_id).order_by(Purchase.received_at.desc(),Purchase.id.desc()).first()
    if not row: return {"product_id":product_id,"purchase":None}
    line,purchase=row; return {"product_id":product_id,"date":purchase.received_at,"supplier":purchase.supplier_name,"quantity":line.quantity,"unit_cost":line.unit_cost}
@app.post("/customers",status_code=201)
def add_customer(data:CustomerIn,db:Session=Depends(dbdep),_:User=Depends(current_user)):
    obj=Customer(**data.model_dump()); db.add(obj); db.commit(); db.refresh(obj); return obj
@app.get("/customers")
def customers(db:Session=Depends(dbdep),_:User=Depends(current_user)): return db.query(Customer).order_by(Customer.name).all()
@app.post("/purchases",status_code=201)
def create_purchase(data:PurchaseIn,db:Session=Depends(dbdep),_:User=Depends(current_user)):
    if not data.lines: raise HTTPException(422,"La compra debe incluir productos")
    supplier=db.get(Supplier,data.supplier_id) if data.supplier_id else None
    if data.supplier_id and not supplier: raise HTTPException(404,"Proveedor no encontrado")
    supplier_name=supplier.name if supplier else data.supplier_name
    if not supplier_name: raise HTTPException(422,"Indique proveedor o nombre del vendedor")
    purchase=Purchase(supplier_id=supplier.id if supplier else None,supplier_name=supplier_name,received_at=data.received_at,total=0); total=Decimal(0)
    try:
        db.add(purchase); db.flush()
        for item in data.lines:
            p=db.get(Product,item.product_id)
            if not p: raise HTTPException(404,f"Producto {item.product_id} no encontrado")
            cost=item.unit_price if item.unit_price is not None else p.purchase_price
            old_cost=p.purchase_price
            # Keep the existing markup when a newly received purchase changes cost.
            p.sale_price=money(cost*p.sale_price/old_cost) if old_cost else money(cost)
            p.stock+=item.quantity; p.purchase_price=cost; total+=item.quantity*cost
            db.add(PurchaseLine(purchase_id=purchase.id,product_id=p.id,product_name=p.name,quantity=item.quantity,unit_cost=cost))
        purchase.total=money(total); db.commit(); db.refresh(purchase); return purchase
    except Exception:
        db.rollback(); raise
@app.get("/purchases")
def purchases(day:date|None=None,db:Session=Depends(dbdep),_:User=Depends(current_user)):
    q=db.query(Purchase)
    if day: q=q.filter(Purchase.received_at==day)
    return q.order_by(Purchase.received_at.desc()).all()
def compute(db,customer_id,lines,discount_rate,kind):
    validate_discount(discount_rate); customer_or_404(db,customer_id)
    if not lines: raise HTTPException(422,"Debe incluir al menos un producto")
    subtotal=Decimal(0); taxable=Decimal(0); tax=Decimal(0); built=[]
    for item in lines:
        p=db.get(Product,item.product_id)
        if not p: raise HTTPException(404,f"Producto {item.product_id} no encontrado")
        price=item.unit_price if item.unit_price is not None else p.sale_price
        row=item.quantity*price; subtotal+=row
        if kind=="factura": taxable+=row; tax+=row*p.vat_rate/100
        built.append((p,item.quantity,price,row))
    discount=money(subtotal*discount_rate/100); after=subtotal-discount
    vat=money(tax*(after/subtotal)) if subtotal else Decimal(0)
    return money(subtotal),discount,vat,money(after+vat),built
@app.post("/sales",status_code=201)
def create_sale(data:SaleIn,db:Session=Depends(dbdep),_:User=Depends(current_user)):
    kind=data.kind.lower()
    if kind not in ("factura","nota_venta"): raise HTTPException(422,"Tipo permitido: factura o nota_venta")
    subtotal,discount,vat,total,built=compute(db,data.customer_id,data.lines,data.discount_rate,kind)
    for p,qty,price,row in built:
        if p.stock<qty: raise HTTPException(409,f"Stock insuficiente para {p.name}: disponible {p.stock}, solicitado {qty}. Registre el préstamo antes de vender")
    sale=Sale(customer_id=data.customer_id,kind=kind,discount_rate=data.discount_rate,subtotal=subtotal,discount=discount,vat=vat,total=total,electronic_status="pendiente_configuracion" if kind=="factura" else "not_applicable")
    db.add(sale); db.flush()
    for p,qty,price,row in built:
        p.stock-=qty; db.add(SaleLine(sale_id=sale.id,product_id=p.id,product_name=p.name,quantity=qty,unit_price=price,vat_rate=p.vat_rate,line_total=money(row)))
    db.commit(); db.refresh(sale); return sale
@app.get("/sales")
def sales(day:date|None=None,db:Session=Depends(dbdep),_:User=Depends(current_user)):
    q=db.query(Sale)
    if day: q=q.filter(func.date(Sale.created_at)==day)
    return q.order_by(Sale.created_at.desc()).all()
@app.post("/quotes",status_code=201)
def create_quote(data:QuoteIn,db:Session=Depends(dbdep),_:User=Depends(current_user)):
    if data.valid_until<date.today(): raise HTTPException(422,"La validez no puede terminar antes de hoy")
    subtotal,discount,vat,total,built=compute(db,data.customer_id,data.lines,data.discount_rate,"factura")
    obj=Quote(customer_id=data.customer_id,valid_until=data.valid_until,discount_rate=data.discount_rate,subtotal=subtotal,discount=discount,vat=vat,total=total); db.add(obj); db.flush()
    for p,qty,price,row in built: db.add(QuoteLine(quote_id=obj.id,product_id=p.id,product_name=p.name,quantity=qty,unit_price=price,vat_rate=p.vat_rate))
    db.commit(); db.refresh(obj); return obj
@app.get("/quotes")
def quotes(db:Session=Depends(dbdep),_:User=Depends(current_user)): return db.query(Quote).order_by(Quote.created_at.desc()).all()
@app.post("/quotes/{quote_id}/convert",status_code=201)
def convert_quote(quote_id:int,db:Session=Depends(dbdep),_:User=Depends(current_user)):
    q=db.get(Quote,quote_id)
    if not q: raise HTTPException(404,"Proforma no encontrada")
    if q.valid_until<date.today(): raise HTTPException(409,"La proforma está vencida")
    # Current prices are re-read for the sale.
    sale_in=SaleIn(customer_id=q.customer_id,kind="factura",discount_rate=q.discount_rate,lines=[LineIn(product_id=l.product_id,quantity=l.quantity) for l in q.lines])
    return create_sale(sale_in,db,_)
@app.post("/expenses",status_code=201)
def add_expense(data:ExpenseIn,db:Session=Depends(dbdep),_:User=Depends(current_user)):
    obj=Expense(**data.model_dump()); db.add(obj); db.commit(); db.refresh(obj); return obj
@app.get("/expenses")
def expenses(day:date|None=None,db:Session=Depends(dbdep),_:User=Depends(current_user)):
    q=db.query(Expense)
    if day: q=q.filter(Expense.spent_on==day)
    return q.order_by(Expense.spent_on.desc()).all()
@app.post("/loans",status_code=201)
def add_loan(data:LoanIn,db:Session=Depends(dbdep),_:User=Depends(current_user)):
    p=db.get(Product,data.product_id)
    if not p: raise HTTPException(404,"Producto no encontrado")
    p.stock+=data.quantity; obj=Loan(product_id=p.id,product_name=p.name,quantity=data.quantity,friend_name=data.friend_name); db.add(obj); db.commit(); db.refresh(obj); return obj
@app.get("/loans")
def loans(db:Session=Depends(dbdep),_:User=Depends(current_user)): return db.query(Loan).order_by(Loan.created_at.desc()).all()
@app.post("/loans/{loan_id}/return")
def return_loan(loan_id:int,data:ReturnIn,db:Session=Depends(dbdep),_:User=Depends(current_user)):
    loan=db.get(Loan,loan_id)
    if not loan: raise HTTPException(404,"Préstamo no encontrado")
    if loan.returned+data.quantity>loan.quantity: raise HTTPException(409,"La cantidad devuelta supera el préstamo pendiente")
    loan.returned+=data.quantity; p=db.get(Product,loan.product_id); p.stock-=data.quantity; db.commit(); db.refresh(loan); return loan
@app.get("/reports/daily")
def daily_report(day:date=date.today(),db:Session=Depends(dbdep),_:User=Depends(current_user)):
    ps=db.query(Purchase).filter(Purchase.received_at==day).all(); ss=db.query(Sale).filter(func.date(Sale.created_at)==day).all()
    return {"date":day,"purchases_total":money(sum((x.total for x in ps),Decimal(0))),"purchases":ps,"sales_total":money(sum((x.total for x in ss),Decimal(0))),"sales":ss}
@app.get("/reports/monthly")
def monthly_report(year:int,month:int,db:Session=Depends(dbdep),_:User=Depends(current_user)):
    if month<1 or month>12: raise HTTPException(422,"Mes debe estar entre 1 y 12")
    start=date(year,month,1); end=date(year+1,1,1) if month==12 else date(year,month+1,1)
    ss=db.query(Sale).filter(Sale.created_at>=datetime.combine(start,datetime.min.time()),Sale.created_at<datetime.combine(end,datetime.min.time())).all()
    es=db.query(Expense).filter(Expense.spent_on>=start,Expense.spent_on<end).all()
    income=money(sum((s.total for s in ss),Decimal(0))); outgo=money(sum((e.amount for e in es),Decimal(0)))
    return {"year":year,"month":month,"income":income,"expenses_total":outgo,"profit":money(income-outgo),"sales":ss,"expenses":es}
