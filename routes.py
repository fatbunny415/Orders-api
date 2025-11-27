from fastapi import Depends, HTTPException, APIRouter
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
import database
import models
import schemas
import httpx
import asyncio
from starlette import status

router = APIRouter()

models.Base.metadata.create_all(bind=database.engine)

PRODUCTS_SERVICES_URL = "http://127.0.0.1:8001"
USERS_SERVICES_URL = "http://127.0.0.1:8002"
MAX_RETRIES = 3
RETRY_DELAY_SECONDS = 2

# ---------------------------
# Seguridad con token simulado
# ---------------------------
security = HTTPBearer()

def verify_admin_token(credentials: HTTPAuthorizationCredentials = Depends(security)):
    if credentials.scheme != "Bearer" or credentials.credentials != "admin123":
        raise HTTPException(status_code=403, detail="Token inválido o no autorizado")
    return True

# ---------------------------
# Base de datos
# ---------------------------
def get_db():
    db = database.SessionLocal()
    try:
        yield db
    finally:
        db.close()

# ---------------------------
# Servicios externos
# ---------------------------
async def get_products_from_sevice(product_id: int):
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                res = await client.get(f"{PRODUCTS_SERVICES_URL}/products/{product_id}")
                if res.status_code == 200:
                    return res.json()
                elif res.status_code == 404:
                    raise HTTPException(status_code=404, detail="Producto no encontrado")
                else:
                    raise HTTPException(status_code=400, detail="Error en el servicio de productos")
        except httpx.RequestError:
            print(f"Intento {attempt} fallo, reintentando...")
            if attempt < MAX_RETRIES:
                await asyncio.sleep(RETRY_DELAY_SECONDS)
            else:
                raise HTTPException(status_code=503, detail="Servicio de productos no disponible")

async def get_users_from_service(user_id: int):
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                res = await client.get(f"{USERS_SERVICES_URL}/users/{user_id}")
                if res.status_code == 200:
                    return res.json()
                elif res.status_code == 404:
                    raise HTTPException(status_code=404, detail="Usuario no encontrado")
                else:
                    raise HTTPException(status_code=400, detail="Error en el servicio de usuarios")
        except httpx.RequestError:
            print(f"Intento {attempt} fallo, reintentando...")
            if attempt < MAX_RETRIES:
                await asyncio.sleep(RETRY_DELAY_SECONDS)
            else:
                raise HTTPException(status_code=503, detail="Servicio de usuarios no disponible")

# ---------------------------
# Endpoints
# ---------------------------

@router.post("/orders/", response_model=schemas.OrderOut, status_code=status.HTTP_201_CREATED)
async def create_order(order: schemas.OrderCreate, db: Session = Depends(get_db)):
    await get_users_from_service(order.user_id)
    await get_products_from_sevice(order.product_id)

    new_order = models.Order(
        user_id=order.user_id,
        product_id=order.product_id,
        quantity=order.quantity,
        total=order.total
    )

    db.add(new_order)
    db.commit()
    db.refresh(new_order)
    return new_order

@router.get("/orders/")
async def list_orders(
    db: Session = Depends(get_db),
    is_admin: bool = Depends(verify_admin_token)
):
    return db.query(models.Order).all()

@router.get("/orders/{order_id}")
async def get_order(
    order_id: int,
    db: Session = Depends(get_db),
    is_admin: bool = Depends(verify_admin_token)
):
    order = db.query(models.Order).filter(models.Order.id == order_id).first()
    if not order:
        raise HTTPException(status_code=404, detail="Orden no encontrada")

    user_data = None
    product_data = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                res_user = await client.get(f"{USERS_SERVICES_URL}/users/{order.user_id}")
                if res_user.status_code == 200:
                    user_data = res_user.json()
                    break
                elif res_user.status_code == 404:
                    raise HTTPException(status_code=404, detail="Usuario no encontrado")
        except httpx.RequestError:
            print(f"Intento {attempt} fallo, reintentando...")
            if attempt < MAX_RETRIES:
                await asyncio.sleep(RETRY_DELAY_SECONDS)
            else:
                user_data = None

    for attempt in range(1, MAX_RETRIES + 1):
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                res_product = await client.get(f"{PRODUCTS_SERVICES_URL}/products/{order.product_id}")
                if res_product.status_code == 200:
                    product_data = res_product.json()
                    break
                elif res_product.status_code == 404:
                    raise HTTPException(status_code=404, detail="Producto no encontrado")
        except httpx.RequestError:
            print(f"Intento {attempt} fallo, reintentando...")
            if attempt < MAX_RETRIES:
                await asyncio.sleep(RETRY_DELAY_SECONDS)
            else:
                product_data = None

    if not user_data:
        return {
            "user": "Datos de usuario no disponibles (servicio de usuarios caído)",
            "product": product_data,
            "order": order,
        }

    if not product_data:
        return {
            "user": user_data,
            "product": "Datos de producto no disponibles (servicio de productos caído)",
            "order": order
        }

    return {
        "user": user_data,
        "product": product_data,
        "order": order
    }