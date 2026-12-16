"""Реекспорт усіх FastAPI-роутерів CORPUS TERRAE."""

from routers.admin import router as admin_router
from routers.auth import router as auth_router
from routers.cart import router as cart_router
from routers.catalog import router as catalog_router
from routers.catalog_studio import router as catalog_studio_router
from routers.creative import router as creative_router
from routers.crm_bridge import router as crm_bridge_router
from routers.orders import router as orders_router
from routers.shipping import router as shipping_router
from routers.supply import router as supply_router
from routers.webhooks import router as webhooks_router
from routers.wishlist import router as wishlist_router

ALL_ROUTERS = [
    auth_router,
    catalog_router,
    catalog_studio_router,
    creative_router,
    wishlist_router,
    cart_router,
    orders_router,
    shipping_router,
    supply_router,
    admin_router,
    crm_bridge_router,
    webhooks_router,
]

__all__ = [
    "ALL_ROUTERS",
    "admin_router",
    "auth_router",
    "cart_router",
    "catalog_router",
    "catalog_studio_router",
    "creative_router",
    "crm_bridge_router",
    "orders_router",
    "shipping_router",
    "supply_router",
    "webhooks_router",
    "wishlist_router",
]
