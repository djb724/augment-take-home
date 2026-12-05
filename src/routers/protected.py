from fastapi import APIRouter, Depends

from auth import get_current_user

protected_router = APIRouter(tags=["protected"], dependencies=[Depends(get_current_user)])
