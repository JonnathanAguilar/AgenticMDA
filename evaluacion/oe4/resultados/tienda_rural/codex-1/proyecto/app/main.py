from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
import os
import jwt
from jwt import InvalidTokenError
from pwdlib import PasswordHash
from fastapi import FastAPI, Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from sqlalchemy import select, func, text
from sqlalchemy.exc import IntegrityError
from .database import engine, get_db
from .models import Base, User, Supplier, Product, ProductSupplier, Purchase, PurchaseLine, Sale, SaleLine, Return, StockAdjustment
from .schemas import Credentials, Token, SupplierIn, ProductIn, ProductUpdate, PurchaseIn, SaleIn, ReturnIn, AdjustmentIn

app = FastAPI(title='Reina del Cisne API', version='1.0.0', description='Gestión de tienda, inventario, ventas y compras.')
password_hash = PasswordHash.recommended()
security = HTTPBearer(auto_error=False)
SECRET = os.getenv('JWT_SECRET', 'desarrollo-reemplazar-clave-secreta')

def auth(credentials: HTTPAuthorizationCredentials | None = Depends(security), db: Session = Depends(get_db)):
    if not credentials or credentials.scheme.lower() != 'bearer': raise HTTPException(401, 'Se requiere Authorization: Bearer <token>')
    try:
        payload = jwt.decode(credentials.credentials, SECRET, algorithms=['HS256'])
        uid = int(payload['sub'])
    except (InvalidTokenError, KeyError, ValueError): raise HTTPException(401, 'Token inválido o vencido')
    user = db.get(User, uid)
    if not user: raise HTTPException(401, 'Usuario no existe')
    return user

def money(x): return Decimal(x).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
def notfound(obj, label):
    if obj is None: raise HTTPException(404, f'{label} no encontrado')
    return obj

def product_locked(db, pid):
    p = db.scalar(select(Product).where(Product.id==pid).with_for_update())
    return notfound(p, 'Producto')

@app.on_event('startup')
def startup(): Base.metadata.create_all(bind=engine)

@app.get('/health')
def health(): return {'status':'ok'}

@app.post('/auth/register', response_model=Token, status_code=201, summary='Crear cuenta')
def register(data: Credentials, db: Session=Depends(get_db)):
    if db.scalar(select(func.count(User.id))) > 0: raise HTTPException(409, 'La cuenta inicial ya fue creada')
    user=User(username=data.username, password_hash=password_hash.hash(data.password))
    db.add(user)
    try: db.commit(); db.refresh(user)
    except IntegrityError: db.rollback(); raise HTTPException(409, 'Nombre de usuario ya registrado o la cuenta inicial ya fue creada')
    token=jwt.encode({'sub':str(user.id), 'exp':datetime.now(timezone.utc)+timedelta(hours=12)}, SECRET, algorithm='HS256')
    return {'access_token':token}

@app.post('/auth/login', response_model=Token, summary='Iniciar sesión')
def login(data: Credentials, db: Session=Depends(get_db)):
    user=db.scalar(select(User).where(User.username==data.username))
    if not user or not password_hash.verify(data.password, user.password_hash): raise HTTPException(401, 'Usuario o contraseña incorrectos')
    return {'access_token':jwt.encode({'sub':str(user.id), 'exp':datetime.now(timezone.utc)+timedelta(hours=12)}, SECRET, algorithm='HS256')}

@app.post('/suppliers', status_code=201, summary='Registrar proveedor')
def create_supplier(data: SupplierIn, db: Session=Depends(get_db), _:User=Depends(auth)):
    s=Supplier(**data.model_dump()); db.add(s)
    try: db.commit(); db.refresh(s)
    except IntegrityError: db.rollback(); raise HTTPException(409, 'Ya existe un proveedor con ese documento')
    return s
@app.get('/suppliers', summary='Listar proveedores')
def suppliers(db:Session=Depends(get_db), _:User=Depends(auth)): return db.scalars(select(Supplier).order_by(Supplier.name)).all()
@app.get('/suppliers/{sid}', summary='Consultar proveedor')
def supplier(sid:int, db:Session=Depends(get_db), _:User=Depends(auth)): return notfound(db.get(Supplier,sid),'Proveedor')
@app.put('/suppliers/{sid}', summary='Actualizar proveedor')
def update_supplier(sid:int, data:SupplierIn, db:Session=Depends(get_db), _:User=Depends(auth)):
    s=notfound(db.get(Supplier,sid),'Proveedor')
    for k,v in data.model_dump().items(): setattr(s,k,v)
    try: db.commit(); db.refresh(s)
    except IntegrityError: db.rollback(); raise HTTPException(409,'Documento de proveedor ya registrado')
    return s
@app.delete('/suppliers/{sid}', status_code=204, summary='Eliminar proveedor')
def delete_supplier(sid:int, db:Session=Depends(get_db), _:User=Depends(auth)):
    s=notfound(db.get(Supplier,sid),'Proveedor')
    if db.scalar(select(func.count(Purchase.id)).where(Purchase.supplier_id==sid)): raise HTTPException(409,'No se puede eliminar un proveedor con compras registradas')
    db.execute(text('DELETE FROM product_suppliers WHERE supplier_id = :sid'), {'sid': sid})
    db.delete(s); db.commit()

@app.post('/products',status_code=201,summary='Registrar producto con inventario inicial')
def create_product(data:ProductIn,db:Session=Depends(get_db),_:User=Depends(auth)):
    d=data.model_dump(); sid=d.pop('supplier_id'); p=Product(**d); db.add(p); db.flush()
    if sid is not None:
        notfound(db.get(Supplier,sid),'Proveedor'); db.add(ProductSupplier(product_id=p.id,supplier_id=sid))
    db.commit(); db.refresh(p); return p
@app.get('/products',summary='Listar productos')
def products(active:bool|None=None,db:Session=Depends(get_db),_:User=Depends(auth)):
    q=select(Product).order_by(Product.name)
    if active is not None: q=q.where(Product.active==active)
    return db.scalars(q).all()
@app.get('/products/{pid}',summary='Consultar producto')
def get_product(pid:int,db:Session=Depends(get_db),_:User=Depends(auth)): return notfound(db.get(Product,pid),'Producto')
@app.patch('/products/{pid}',summary='Actualizar producto')
def update_product(pid:int,data:ProductUpdate,db:Session=Depends(get_db),_:User=Depends(auth)):
    p=notfound(db.get(Product,pid),'Producto')
    for k,v in data.model_dump(exclude_unset=True).items(): setattr(p,k,v)
    db.commit(); db.refresh(p); return p
@app.delete('/products/{pid}',summary='Desactivar producto')
def delete_product(pid:int,db:Session=Depends(get_db),_:User=Depends(auth)):
    p=notfound(db.get(Product,pid),'Producto'); p.active=False; db.commit(); return {'message':'Producto desactivado'}
@app.post('/products/{pid}/suppliers/{sid}',status_code=204,summary='Asociar proveedor a producto')
def link_supplier(pid:int,sid:int,db:Session=Depends(get_db),_:User=Depends(auth)):
    notfound(db.get(Product,pid),'Producto'); notfound(db.get(Supplier,sid),'Proveedor')
    if not db.get(ProductSupplier,(pid,sid)): db.add(ProductSupplier(product_id=pid,supplier_id=sid)); db.commit()

@app.post('/purchases',status_code=201,summary='Registrar compra y aumentar existencias')
def create_purchase(data:PurchaseIn,db:Session=Depends(get_db),_:User=Depends(auth)):
    notfound(db.get(Supplier,data.supplier_id),'Proveedor')
    purchase=Purchase(supplier_id=data.supplier_id, purchased_at=data.purchased_at or datetime.now(timezone.utc), total=0); db.add(purchase); db.flush()
    total=Decimal(0)
    for line in data.lines:
        p=product_locked(db,line.product_id); p.stock += line.quantity; p.cost_price=line.unit_cost
        db.add(ProductSupplier(product_id=p.id,supplier_id=data.supplier_id)) if not db.get(ProductSupplier,(p.id,data.supplier_id)) else None
        db.add(PurchaseLine(purchase_id=purchase.id,product_id=p.id,quantity=line.quantity,unit_cost=line.unit_cost)); total += line.quantity*line.unit_cost
    purchase.total=money(total); db.commit(); db.refresh(purchase)
    return {'id':purchase.id,'supplier_id':purchase.supplier_id,'purchased_at':purchase.purchased_at,'total':purchase.total}
@app.get('/purchases',summary='Listar compras')
def purchases(db:Session=Depends(get_db),_:User=Depends(auth)): return db.scalars(select(Purchase).order_by(Purchase.purchased_at.desc())).all()
@app.get('/purchases/{purchase_id}',summary='Detalle de compra')
def purchase_detail(purchase_id:int,db:Session=Depends(get_db),_:User=Depends(auth)):
    p=notfound(db.get(Purchase,purchase_id),'Compra'); lines=db.scalars(select(PurchaseLine).where(PurchaseLine.purchase_id==p.id)).all()
    return {'id':p.id,'supplier_id':p.supplier_id,'purchased_at':p.purchased_at,'total':p.total,'lines':lines}

@app.post('/sales',status_code=201,summary='Registrar venta en efectivo')
def create_sale(data:SaleIn,db:Session=Depends(get_db),_:User=Depends(auth)):
    quantities={}
    for l in data.lines: quantities[l.product_id]=quantities.get(l.product_id,Decimal(0))+l.quantity
    locked={pid:product_locked(db,pid) for pid in quantities}
    for pid,q in quantities.items():
        p=locked[pid]
        if not p.active: raise HTTPException(409,f'El producto {p.name} está desactivado')
        if p.stock<q: raise HTTPException(409,f'Existencia insuficiente de {p.name}: disponibles {p.stock}, solicitados {q}')
    sale=Sale(customer_name=data.customer_name,total=0); db.add(sale); db.flush(); total=Decimal(0)
    for line in data.lines:
        p=locked[line.product_id]; p.stock-=line.quantity; db.add(SaleLine(sale_id=sale.id,product_id=p.id,quantity=line.quantity,unit_price=p.sale_price,unit_cost=p.cost_price)); total+=line.quantity*p.sale_price
    sale.total=money(total); db.commit(); db.refresh(sale)
    return {'id':sale.id,'number':f'V-{sale.id:06d}','customer_name':sale.customer_name,'sold_at':sale.sold_at,'total':sale.total}
@app.get('/sales',summary='Listar ventas')
def sales(from_date:datetime|None=None,to_date:datetime|None=None,db:Session=Depends(get_db),_:User=Depends(auth)):
    q=select(Sale).order_by(Sale.sold_at.desc())
    if from_date: q=q.where(Sale.sold_at>=from_date)
    if to_date: q=q.where(Sale.sold_at<=to_date)
    return db.scalars(q).all()
@app.get('/sales/{sale_id}',summary='Detalle de venta')
def sale_detail(sale_id:int,db:Session=Depends(get_db),_:User=Depends(auth)):
    s=notfound(db.get(Sale,sale_id),'Venta'); lines=db.scalars(select(SaleLine).where(SaleLine.sale_id==s.id)).all()
    returned=db.scalars(select(Return).where(Return.sale_id==s.id)).all()
    return {'id':s.id,'number':f'V-{s.id:06d}','customer_name':s.customer_name,'sold_at':s.sold_at,'total':s.total,'lines':lines,'returns':returned}

@app.post('/returns',status_code=201,summary='Registrar devolución parcial o total')
def create_return(data:ReturnIn,db:Session=Depends(get_db),_:User=Depends(auth)):
    notfound(db.get(Sale,data.sale_id),'Venta'); p=product_locked(db,data.product_id)
    lines=db.scalars(select(SaleLine).where(SaleLine.sale_id==data.sale_id,SaleLine.product_id==data.product_id)).all()
    if not lines: raise HTTPException(422,'El producto no pertenece a esta venta')
    bought=sum((Decimal(x.quantity) for x in lines),Decimal(0))
    already=db.scalar(select(func.coalesce(func.sum(Return.quantity),0)).where(Return.sale_id==data.sale_id,Return.product_id==data.product_id))
    if Decimal(already)+data.quantity>bought: raise HTTPException(422,f'La devolución supera lo comprado; máximo disponible {bought-Decimal(already)}')
    line=lines[0]
    refund=money(line.unit_price*data.quantity); p.stock+=data.quantity
    r=Return(sale_id=data.sale_id,product_id=data.product_id,quantity=data.quantity,refund_total=refund,reason=data.reason); db.add(r); db.commit(); db.refresh(r)
    return {'id':r.id,'sale_id':r.sale_id,'product_id':r.product_id,'quantity':r.quantity,'refund_total':r.refund_total,'returned_at':r.returned_at}

@app.post('/inventory/adjustments',status_code=201,summary='Descontar producto dañado o vencido')
def adjustment(data:AdjustmentIn,db:Session=Depends(get_db),_:User=Depends(auth)):
    p=product_locked(db,data.product_id)
    if p.stock<data.quantity: raise HTTPException(409,f'Existencia insuficiente: disponibles {p.stock}, solicitados {data.quantity}')
    p.stock-=data.quantity; a=StockAdjustment(**data.model_dump()); db.add(a); db.commit(); db.refresh(a); return a
@app.get('/inventory/adjustments',summary='Historial de bajas de inventario')
def adjustments(db:Session=Depends(get_db),_:User=Depends(auth)): return db.scalars(select(StockAdjustment).order_by(StockAdjustment.adjusted_at.desc())).all()

@app.get('/reports/monthly',summary='Resumen mensual de ganancia y unidades vendidas')
def monthly_report(year:int,month:int,db:Session=Depends(get_db),_:User=Depends(auth)):
    if not 1<=month<=12: raise HTTPException(422,'El mes debe estar entre 1 y 12')
    start=datetime(year,month,1,tzinfo=timezone.utc); end=datetime(year+1,1,1,tzinfo=timezone.utc) if month==12 else datetime(year,month+1,1,tzinfo=timezone.utc)
    gross=db.scalar(select(func.coalesce(func.sum(SaleLine.quantity*(SaleLine.unit_price-SaleLine.unit_cost)),0)).join(Sale,Sale.id==SaleLine.sale_id).where(Sale.sold_at>=start,Sale.sold_at<end)) or Decimal(0)
    returned_margin=db.scalar(select(func.coalesce(func.sum(Return.quantity*(SaleLine.unit_price-SaleLine.unit_cost)),0)).join(SaleLine, (SaleLine.sale_id==Return.sale_id) & (SaleLine.product_id==Return.product_id)).where(Return.returned_at>=start,Return.returned_at<end)) or Decimal(0)
    return_rows=db.execute(select(Return.product_id,func.sum(Return.quantity).label('qty')).where(Return.returned_at>=start,Return.returned_at<end).group_by(Return.product_id)).all()
    returns_by_product={r.product_id:Decimal(r.qty) for r in return_rows}
    rows=db.execute(select(SaleLine.product_id,Product.name,func.sum(SaleLine.quantity).label('qty')).join(Sale,Sale.id==SaleLine.sale_id).join(Product,Product.id==SaleLine.product_id).where(Sale.sold_at>=start,Sale.sold_at<end).group_by(SaleLine.product_id,Product.name).order_by(Product.name)).all()
    sold=[]
    for r in rows:
        qty=Decimal(r.qty)-returns_by_product.get(r.product_id,Decimal(0))
        if qty: sold.append({'product_id':r.product_id,'product_name':r.name,'quantity_sold':qty})
    return {'year':year,'month':month,'profit':money(gross-returned_margin),'units_sold_by_product':sold}
@app.get('/reports/low-stock',summary='Productos con existencias de 3 o menos')
def low_stock(db:Session=Depends(get_db),_:User=Depends(auth)): return db.scalars(select(Product).where(Product.active.is_(True),Product.stock<=3).order_by(Product.stock,Product.name)).all()
