import os, hashlib, secrets
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Optional

import jwt
from fastapi import FastAPI, Depends, HTTPException, Header
from pydantic import BaseModel, Field, ConfigDict
from sqlalchemy import create_engine, String, Integer, Numeric, Date, DateTime, ForeignKey, Boolean, select, func
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker, Session

DATABASE_URL = os.getenv('DATABASE_URL', 'postgresql+psycopg://postgres:postgres@localhost:5432/app')
SECRET = os.getenv('JWT_SECRET', 'change-this-local-secret')
engine = create_engine(DATABASE_URL, pool_pre_ping=True)
SessionLocal = sessionmaker(engine, expire_on_commit=False)

class Base(DeclarativeBase): pass
class User(Base):
    __tablename__='users'
    id: Mapped[int]=mapped_column(primary_key=True); username: Mapped[str]=mapped_column(String(80), unique=True); salt: Mapped[str]=mapped_column(String(64)); password_hash: Mapped[str]=mapped_column(String(128))
class Supplier(Base):
    __tablename__='suppliers'
    id: Mapped[int]=mapped_column(primary_key=True); name: Mapped[str]=mapped_column(String(160), unique=True)
class Product(Base):
    __tablename__='products'
    id: Mapped[int]=mapped_column(primary_key=True); name: Mapped[str]=mapped_column(String(200), index=True); sale_price: Mapped[Decimal]=mapped_column(Numeric(12,2)); purchase_price: Mapped[Decimal]=mapped_column(Numeric(12,2)); stock: Mapped[Decimal]=mapped_column(Numeric(14,3), default=0); min_stock: Mapped[Decimal]=mapped_column(Numeric(14,3), default=0); unit: Mapped[str]=mapped_column(String(40), default='unidad'); vat_rate: Mapped[Decimal]=mapped_column(Numeric(5,2), default=15)
class Purchase(Base):
    __tablename__='purchases'
    id: Mapped[int]=mapped_column(primary_key=True); supplier_id: Mapped[Optional[int]]=mapped_column(ForeignKey('suppliers.id')); supplier_name: Mapped[str]=mapped_column(String(160)); received_at: Mapped[date]=mapped_column(Date); total: Mapped[Decimal]=mapped_column(Numeric(14,2)); created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)); lines: Mapped[list['PurchaseLine']]=relationship(cascade='all, delete-orphan')
class PurchaseLine(Base):
    __tablename__='purchase_lines'
    id: Mapped[int]=mapped_column(primary_key=True); purchase_id: Mapped[int]=mapped_column(ForeignKey('purchases.id')); product_id: Mapped[int]=mapped_column(ForeignKey('products.id')); product_name: Mapped[str]=mapped_column(String(200)); quantity: Mapped[Decimal]=mapped_column(Numeric(14,3)); unit_cost: Mapped[Decimal]=mapped_column(Numeric(12,2))
class Sale(Base):
    __tablename__='sales'
    id: Mapped[int]=mapped_column(primary_key=True); kind: Mapped[str]=mapped_column(String(20)); customer_name: Mapped[str]=mapped_column(String(160)); identification: Mapped[str]=mapped_column(String(40)); phone: Mapped[str]=mapped_column(String(40)); address: Mapped[str]=mapped_column(String(300)); discount_percent: Mapped[Decimal]=mapped_column(Numeric(4,2)); subtotal: Mapped[Decimal]=mapped_column(Numeric(14,2)); discount_amount: Mapped[Decimal]=mapped_column(Numeric(14,2)); vat_amount: Mapped[Decimal]=mapped_column(Numeric(14,2)); total: Mapped[Decimal]=mapped_column(Numeric(14,2)); created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)); electronic_status: Mapped[str]=mapped_column(String(30), default='not_requested'); lines: Mapped[list['SaleLine']]=relationship(cascade='all, delete-orphan')
class SaleLine(Base):
    __tablename__='sale_lines'
    id: Mapped[int]=mapped_column(primary_key=True); sale_id: Mapped[int]=mapped_column(ForeignKey('sales.id')); product_id: Mapped[int]=mapped_column(ForeignKey('products.id')); product_name: Mapped[str]=mapped_column(String(200)); quantity: Mapped[Decimal]=mapped_column(Numeric(14,3)); unit_price: Mapped[Decimal]=mapped_column(Numeric(12,2)); vat_rate: Mapped[Decimal]=mapped_column(Numeric(5,2)); line_total: Mapped[Decimal]=mapped_column(Numeric(14,2))
class Quote(Base):
    __tablename__='quotes'
    id: Mapped[int]=mapped_column(primary_key=True); customer_name: Mapped[str]=mapped_column(String(160)); identification: Mapped[str]=mapped_column(String(40)); phone: Mapped[str]=mapped_column(String(40)); address: Mapped[str]=mapped_column(String(300)); valid_until: Mapped[date]=mapped_column(Date); discount_percent: Mapped[Decimal]=mapped_column(Numeric(4,2)); subtotal: Mapped[Decimal]=mapped_column(Numeric(14,2)); discount_amount: Mapped[Decimal]=mapped_column(Numeric(14,2)); vat_amount: Mapped[Decimal]=mapped_column(Numeric(14,2)); total: Mapped[Decimal]=mapped_column(Numeric(14,2)); created_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc)); lines: Mapped[list['QuoteLine']]=relationship(cascade='all, delete-orphan')
class QuoteLine(Base):
    __tablename__='quote_lines'
    id: Mapped[int]=mapped_column(primary_key=True); quote_id: Mapped[int]=mapped_column(ForeignKey('quotes.id')); product_id: Mapped[int]=mapped_column(ForeignKey('products.id')); product_name: Mapped[str]=mapped_column(String(200)); quantity: Mapped[Decimal]=mapped_column(Numeric(14,3)); quoted_price: Mapped[Decimal]=mapped_column(Numeric(12,2)); vat_rate: Mapped[Decimal]=mapped_column(Numeric(5,2)); line_total: Mapped[Decimal]=mapped_column(Numeric(14,2))
class Expense(Base):
    __tablename__='expenses'
    id: Mapped[int]=mapped_column(primary_key=True); description: Mapped[str]=mapped_column(String(240)); amount: Mapped[Decimal]=mapped_column(Numeric(14,2)); incurred_on: Mapped[date]=mapped_column(Date)
class Borrowing(Base):
    __tablename__='borrowings'
    id: Mapped[int]=mapped_column(primary_key=True); lender_name: Mapped[str]=mapped_column(String(160)); product_id: Mapped[int]=mapped_column(ForeignKey('products.id')); product_name: Mapped[str]=mapped_column(String(200)); quantity: Mapped[Decimal]=mapped_column(Numeric(14,3)); returned_quantity: Mapped[Decimal]=mapped_column(Numeric(14,3), default=0); borrowed_at: Mapped[datetime]=mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))

def db():
    s=SessionLocal()
    try: yield s
    finally: s.close()
def digest(password, salt): return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1).hex()
def current_user(authorization: str=Header(default=''), s: Session=Depends(db)):
    if not authorization.startswith('Bearer '): raise HTTPException(401,'Se requiere Authorization: Bearer <token>')
    try: data=jwt.decode(authorization[7:], SECRET, algorithms=['HS256']); user=s.get(User,int(data['sub']))
    except Exception: user=None
    if not user: raise HTTPException(401,'Token inválido o vencido')
    return user
def money(v): return Decimal(v).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
app=FastAPI(title='Ferretería API', version='1.0.0', description='Inventario, ventas, proformas, compras y reportes del negocio.')
@app.on_event('startup')
def startup(): Base.metadata.create_all(engine)
@app.get('/')
def root(): return {'api':'Ferretería API','docs':'/docs','status':'ok'}
class Register(BaseModel): username:str=Field(min_length=3,max_length=80); password:str=Field(min_length=8)
class Login(Register): pass
@app.post('/auth/register', status_code=201)
def register(x:Register,s:Session=Depends(db)):
    if s.scalar(select(func.count(User.id)))>0: raise HTTPException(403,'La cuenta inicial ya fue creada; solicita acceso al dueño.')
    salt=secrets.token_hex(16); u=User(username=x.username,salt=salt,password_hash=digest(x.password,salt)); s.add(u); s.commit(); return {'id':u.id,'username':u.username}
@app.post('/auth/token')
def login(x:Login,s:Session=Depends(db)):
    u=s.scalar(select(User).where(User.username==x.username))
    if not u or not secrets.compare_digest(u.password_hash,digest(x.password,u.salt)): raise HTTPException(401,'Usuario o contraseña incorrectos')
    token=jwt.encode({'sub':str(u.id),'exp':datetime.now(timezone.utc)+timedelta(hours=12)},SECRET,algorithm='HS256'); return {'access_token':token,'token_type':'bearer'}
class SupplierIn(BaseModel): name:str=Field(min_length=1,max_length=160)
class ProductIn(BaseModel): name:str; sale_price:Decimal=Field(ge=0); purchase_price:Decimal=Field(ge=0); stock:Decimal=Field(default=0,ge=0); min_stock:Decimal=Field(default=0,ge=0); unit:str='unidad'; vat_rate:Decimal=Field(default=15,ge=0,le=15)
class ProductPatch(BaseModel): name:Optional[str]=None; sale_price:Optional[Decimal]=None; purchase_price:Optional[Decimal]=None; stock:Optional[Decimal]=None; min_stock:Optional[Decimal]=None; unit:Optional[str]=None; vat_rate:Optional[Decimal]=None
@app.post('/suppliers',status_code=201)
def add_supplier(x:SupplierIn,s:Session=Depends(db),_:User=Depends(current_user)):
    a=Supplier(name=x.name); s.add(a)
    try:s.commit()
    except Exception:s.rollback(); raise HTTPException(409,'Ya existe un proveedor con ese nombre')
    s.refresh(a); return a
@app.get('/suppliers')
def suppliers(s:Session=Depends(db),_:User=Depends(current_user)): return list(s.scalars(select(Supplier).order_by(Supplier.name)))
@app.post('/products',status_code=201)
def add_product(x:ProductIn,s:Session=Depends(db),_:User=Depends(current_user)):
    if x.vat_rate not in (0,5,15): raise HTTPException(422,'IVA permitido: 0, 5 o 15')
    a=Product(**x.model_dump()); s.add(a); s.commit(); s.refresh(a); return a
@app.get('/products')
def products(search:Optional[str]=None,s:Session=Depends(db),_:User=Depends(current_user)):
    q=select(Product).order_by(Product.name)
    if search:q=q.where(Product.name.ilike(f'%{search}%'))
    return list(s.scalars(q))
@app.get('/products/{pid}')
def product(pid:int,s:Session=Depends(db),_:User=Depends(current_user)):
    p=s.get(Product,pid)
    if not p:raise HTTPException(404,'Producto no encontrado')
    return p
@app.patch('/products/{pid}')
def edit_product(pid:int,x:ProductPatch,s:Session=Depends(db),_:User=Depends(current_user)):
    p=s.get(Product,pid)
    if not p:raise HTTPException(404,'Producto no encontrado')
    for k,v in x.model_dump(exclude_unset=True).items():
        if k=='vat_rate' and v not in (0,5,15): raise HTTPException(422,'IVA permitido: 0, 5 o 15')
        if isinstance(v,Decimal) and v<0:raise HTTPException(422,'Los valores no pueden ser negativos')
        setattr(p,k,v)
    s.commit();s.refresh(p);return p
class LineIn(BaseModel): product_id:int; quantity:Decimal=Field(gt=0); unit_price:Optional[Decimal]=Field(default=None,ge=0)
class PurchaseIn(BaseModel): supplier_id:Optional[int]=None; supplier_name:Optional[str]=None; received_at:date=Field(default_factory=date.today); lines:list[LineIn]=Field(min_length=1)
@app.post('/purchases',status_code=201)
def purchase(x:PurchaseIn,s:Session=Depends(db),_:User=Depends(current_user)):
    supplier=s.get(Supplier,x.supplier_id) if x.supplier_id else None; sn=supplier.name if supplier else (x.supplier_name or '').strip()
    if not sn: raise HTTPException(422,'Indique el proveedor o vendedor de la compra')
    obj=Purchase(supplier_id=supplier.id if supplier else None,supplier_name=sn,received_at=x.received_at,total=0); s.add(obj); s.flush();total=Decimal(0)
    for l in x.lines:
        p=s.get(Product,l.product_id)
        if not p:raise HTTPException(404,f'Producto {l.product_id} no encontrado')
        cost=l.unit_price if l.unit_price is not None else p.purchase_price
        if cost != p.purchase_price:
            old_cost=p.purchase_price
            if old_cost>0: p.sale_price=money(cost*p.sale_price/old_cost)
            p.purchase_price=cost
        p.stock+=l.quantity; total+=l.quantity*cost; obj.lines.append(PurchaseLine(product_id=p.id,product_name=p.name,quantity=l.quantity,unit_cost=cost))
    obj.total=money(total);s.commit();s.refresh(obj);return obj
@app.get('/purchases')
def purchases(day:Optional[date]=None,s:Session=Depends(db),_:User=Depends(current_user)):
    q=select(Purchase).order_by(Purchase.received_at.desc(),Purchase.id.desc())
    if day:q=q.where(Purchase.received_at==day)
    rows=list(s.scalars(q));return {'total':money(sum((r.total for r in rows),Decimal(0))),'items':rows}
@app.get('/products/{pid}/last-purchase')
def last_purchase(pid:int,s:Session=Depends(db),_:User=Depends(current_user)):
    row=s.scalar(select(PurchaseLine).where(PurchaseLine.product_id==pid).join(Purchase).order_by(Purchase.received_at.desc(),Purchase.id.desc()))
    if not row:raise HTTPException(404,'No hay compras registradas para el producto')
    p=s.get(Purchase,row.purchase_id);return {'date':p.received_at,'supplier':p.supplier_name,'quantity':row.quantity,'unit_cost':row.unit_cost}
class SaleIn(BaseModel): kind:str=Field(pattern='^(invoice|receipt)$'); customer_name:str; identification:str; phone:str=''; address:str=''; discount_percent:Decimal=0; lines:list[LineIn]=Field(min_length=1)
def create_sale(x,s,borrow_shortages=False):
    if x.discount_percent not in (0,2,3):raise HTTPException(422,'El descuento permitido es 0 %, 2 % o 3 %')
    staged=[]
    for l in x.lines:
        p=s.get(Product,l.product_id)
        if not p:raise HTTPException(404,f'Producto {l.product_id} no encontrado')
        if p.stock<l.quantity:
            if not borrow_shortages:raise HTTPException(409,f'Stock insuficiente para {p.name}: disponible {p.stock}, solicitado {l.quantity}')
            raise HTTPException(409,'Registre el préstamo de mercadería antes de vender (POST /borrowings)')
        staged.append((p,l))
    subtotal=Decimal(0); tax=Decimal(0); built=[]
    for p,l in staged:
        price=l.unit_price if l.unit_price is not None else p.sale_price; base=money(price*l.quantity);subtotal+=base;built.append((p,l,price,base))
    subtotal=money(subtotal); disc=money(subtotal*x.discount_percent/100); taxable=Decimal(0)
    for p,l,price,base in built: taxable+=money(base*(100-x.discount_percent)/100)*p.vat_rate/100
    tax=money(taxable) if x.kind=='invoice' else Decimal('0.00'); obj=Sale(kind=x.kind,customer_name=x.customer_name,identification=x.identification,phone=x.phone,address=x.address,discount_percent=x.discount_percent,subtotal=subtotal,discount_amount=disc,vat_amount=tax,total=money(subtotal-disc+tax)); s.add(obj);s.flush()
    for p,l,price,base in built:
        p.stock-=l.quantity; obj.lines.append(SaleLine(product_id=p.id,product_name=p.name,quantity=l.quantity,unit_price=price,vat_rate=p.vat_rate,line_total=money(base*(100-x.discount_percent)/100)))
    s.commit();s.refresh(obj);return obj
@app.post('/sales',status_code=201)
def sales_create(x:SaleIn,s:Session=Depends(db),_:User=Depends(current_user)):return create_sale(x,s)
@app.get('/sales')
def sales(day:Optional[date]=None,s:Session=Depends(db),_:User=Depends(current_user)):
    q=select(Sale).order_by(Sale.created_at.desc())
    if day:q=q.where(func.date(Sale.created_at)==day)
    rows=list(s.scalars(q));return {'total':money(sum((r.total for r in rows),Decimal(0))),'items':rows}
class QuoteIn(BaseModel): customer_name:str; identification:str=''; phone:str=''; address:str=''; valid_until:date; discount_percent:Decimal=0; lines:list[LineIn]=Field(min_length=1)
@app.post('/quotes',status_code=201)
def quote_create(x:QuoteIn,s:Session=Depends(db),_:User=Depends(current_user)):
    if x.discount_percent not in (0,2,3):raise HTTPException(422,'El descuento permitido es 0 %, 2 % o 3 %')
    subtotal=Decimal(0); tax=Decimal(0); entries=[]
    for l in x.lines:
        p=s.get(Product,l.product_id)
        if not p:raise HTTPException(404,f'Producto {l.product_id} no encontrado')
        price=l.unit_price if l.unit_price is not None else p.sale_price; line=money(price*l.quantity);subtotal+=line;tax+=line*p.vat_rate/100;entries.append((p,l,price,line))
    subtotal=money(subtotal);disc=money(subtotal*x.discount_percent/100);tax=money(tax*(100-x.discount_percent)/100);q=Quote(customer_name=x.customer_name,identification=x.identification,phone=x.phone,address=x.address,valid_until=x.valid_until,discount_percent=x.discount_percent,subtotal=subtotal,discount_amount=disc,vat_amount=tax,total=money(subtotal-disc+tax));s.add(q);s.flush()
    for p,l,price,line in entries:q.lines.append(QuoteLine(product_id=p.id,product_name=p.name,quantity=l.quantity,quoted_price=price,vat_rate=p.vat_rate,line_total=money(line*(100-x.discount_percent)/100)))
    s.commit();s.refresh(q);return q
@app.get('/quotes')
def quotes(s:Session=Depends(db),_:User=Depends(current_user)):return list(s.scalars(select(Quote).order_by(Quote.created_at.desc())))
@app.get('/quotes/{qid}')
def get_quote(qid:int,s:Session=Depends(db),_:User=Depends(current_user)):
    q=s.get(Quote,qid)
    if not q:raise HTTPException(404,'Proforma no encontrada')
    return q
class ExpenseIn(BaseModel): description:str;amount:Decimal=Field(gt=0);incurred_on:date=Field(default_factory=date.today)
@app.post('/expenses',status_code=201)
def expense(x:ExpenseIn,s:Session=Depends(db),_:User=Depends(current_user)):
    e=Expense(**x.model_dump());s.add(e);s.commit();s.refresh(e);return e
@app.get('/expenses')
def expenses(day:Optional[date]=None,s:Session=Depends(db),_:User=Depends(current_user)):
    q=select(Expense).order_by(Expense.incurred_on.desc())
    if day:q=q.where(Expense.incurred_on==day)
    rows=list(s.scalars(q));return {'total':money(sum((r.amount for r in rows),Decimal(0))),'items':rows}
class BorrowIn(BaseModel): lender_name:str;product_id:int;quantity:Decimal=Field(gt=0)
@app.post('/borrowings',status_code=201)
def borrow(x:BorrowIn,s:Session=Depends(db),_:User=Depends(current_user)):
    p=s.get(Product,x.product_id)
    if not p:raise HTTPException(404,'Producto no encontrado')
    p.stock+=x.quantity;b=Borrowing(lender_name=x.lender_name,product_id=p.id,product_name=p.name,quantity=x.quantity,returned_quantity=0);s.add(b);s.commit();s.refresh(b);return b
class ReturnIn(BaseModel): quantity:Decimal=Field(gt=0)
@app.post('/borrowings/{bid}/return')
def return_borrow(bid:int,x:ReturnIn,s:Session=Depends(db),_:User=Depends(current_user)):
    b=s.get(Borrowing,bid)
    if not b:raise HTTPException(404,'Préstamo no encontrado')
    if b.returned_quantity+x.quantity>b.quantity:raise HTTPException(409,'La reposición supera la cantidad prestada pendiente')
    p=s.get(Product,b.product_id)
    if p.stock<x.quantity:raise HTTPException(409,'No hay existencias suficientes para reponer el préstamo')
    p.stock-=x.quantity;b.returned_quantity+=x.quantity;s.commit();return b
@app.get('/reports/daily')
def daily(day:date=Depends(lambda: date.today()),s:Session=Depends(db),_:User=Depends(current_user)):
    ps=list(s.scalars(select(Purchase).where(Purchase.received_at==day).order_by(Purchase.id)));ss=list(s.scalars(select(Sale).where(func.date(Sale.created_at)==day).order_by(Sale.id)))
    return {'date':day,'purchases_total':money(sum((p.total for p in ps),Decimal(0))),'purchases':ps,'sales_total':money(sum((v.total for v in ss),Decimal(0))),'sales':ss}
@app.get('/reports/monthly')
def monthly(year:int,month:int,s:Session=Depends(db),_:User=Depends(current_user)):
    if month<1 or month>12:raise HTTPException(422,'Mes debe estar entre 1 y 12')
    start=date(year,month,1);end=date(year+1,1,1) if month==12 else date(year,month+1,1)
    sales_total=s.scalar(select(func.coalesce(func.sum(Sale.total),0)).where(func.date(Sale.created_at)>=start,func.date(Sale.created_at)<end));exp_total=s.scalar(select(func.coalesce(func.sum(Expense.amount),0)).where(Expense.incurred_on>=start,Expense.incurred_on<end))
    return {'year':year,'month':month,'income':money(sales_total),'expenses':money(exp_total),'profit':money(Decimal(sales_total)-Decimal(exp_total))}
@app.get('/reports/low-stock')
def low_stock(s:Session=Depends(db),_:User=Depends(current_user)):return list(s.scalars(select(Product).where(Product.stock<=Product.min_stock).order_by(Product.name)))
