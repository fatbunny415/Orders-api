from pydantic import BaseModel

class OrderCreate(BaseModel):
    user_id: int
    product_id: int
    quantity: int
    total: float

class OrderOut(OrderCreate):
    id: int
    class Config:
        orm_mode = True