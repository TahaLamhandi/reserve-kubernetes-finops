"""Fansy electronics catalogue and server-priced cart preview."""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/store")

PRODUCTS = (
    {"id": "ideapad-slim-3", "name": "Lenovo IdeaPad Slim 3", "category": "Informatique", "price": 4990,
     "format": "Ryzen 5 · 16 Go · SSD 512 Go", "description": "PC portable 15,6 pouces Full HD pour les études et le travail."},
    {"id": "galaxy-a16", "name": "Samsung Galaxy A16", "category": "Téléphonie", "price": 1499, "reference_price": 1599,
     "format": "4 Go · 128 Go · 4G", "description": "Écran Super AMOLED 90 Hz et batterie de 5 000 mAh."},
    {"id": "logitech-g102", "name": "Logitech G102 LightSync", "category": "Gaming", "price": 199, "reference_price": 279,
     "format": "8 000 DPI · USB · RGB", "description": "Souris gaming filaire blanche avec six boutons programmables."},
    {"id": "redragon-k552", "name": "Redragon Kumara K552", "category": "Gaming", "price": 349, "reference_price": 499,
     "format": "Mécanique · TKL · RGB", "description": "Clavier compact avec interrupteurs linéaires et rétroéclairage réglable."},
    {"id": "tapis-rgb-xl", "name": "Tapis de bureau RGB XL", "category": "Gaming", "price": 159,
     "format": "80 × 30 cm · USB", "description": "Tapis à base antidérapante et bord lumineux pour clavier et souris."},
    {"id": "lampe-angle-rgb", "name": "Lampe d’angle LED RGB", "category": "Éclairage", "price": 299,
     "format": "RGB · Télécommande", "description": "Lampadaire fin pour ajouter une lumière d’ambiance à un bureau."},
    {"id": "chargeur-usbc-25", "name": "Chargeur USB-C 25 W", "category": "Téléphonie", "price": 149,
     "format": "USB-C PD · Câble inclus", "description": "Adaptateur secteur compact pour les appareils compatibles USB-C Power Delivery."},
    {"id": "jbl-tune-520bt", "name": "JBL Tune 520BT", "category": "Audio", "price": 399,
     "format": "Bluetooth · Jusqu’à 57 h", "description": "Casque sans fil pliable avec commandes intégrées."},
    {"id": "msi-g244f-e2", "name": "MSI MAG G244F E2", "category": "Gaming", "price": 1349, "reference_price": 1699,
     "format": "23,8″ · Full HD · 180 Hz", "description": "Écran gaming Rapid IPS pour jouer en Full HD à fréquence élevée."},
    {"id": "logitech-brio-100", "name": "Logitech Brio 100", "category": "Informatique", "price": 399,
     "format": "1080p · Microphone · USB", "description": "Webcam Full HD avec microphone intégré et cache de confidentialité."},
    {"id": "gamesir-nova-lite", "name": "GameSir Nova Lite", "category": "Gaming", "price": 349, "reference_price": 399,
     "format": "Bluetooth · 2,4 GHz · USB-C", "description": "Manette sans fil avec sticks à effet Hall pour PC et appareils compatibles."},
    {"id": "kingston-nv3-1to", "name": "Kingston NV3 1 To", "category": "Informatique", "price": 1849,
     "format": "SSD NVMe · M.2 2280 · PCIe 4.0", "description": "Stockage interne pour les ordinateurs équipés d’un emplacement M.2 compatible."},
    {"id": "ugreen-hub-6", "name": "UGREEN Hub USB-C 6-en-1", "category": "Informatique", "price": 369, "reference_price": 429,
     "format": "HDMI · USB-A · USB-C PD", "description": "Adaptateur compact pour brancher un écran et des accessoires sur un portable USB-C compatible."},
    {"id": "tplink-archer-c6", "name": "TP-Link Archer C6", "category": "Réseau", "price": 349,
     "format": "Wi-Fi 5 · AC1200 · Gigabit", "description": "Routeur Wi-Fi double bande pour le réseau domestique."},
    {"id": "enceintes-pc-2", "name": "Enceintes PC 2.0", "category": "Audio", "price": 279,
     "format": "Stéréo · Jack 3,5 mm", "description": "Paire d’enceintes compactes pour ordinateur et bureau."},
    {"id": "power-bank-usbc", "name": "Batterie externe 10 000 mAh", "category": "Téléphonie", "price": 249,
     "format": "USB-C PD · USB-A · 20 W", "description": "Batterie de poche avec voyant de charge pour téléphone et accessoires compatibles."},
)
PRODUCTS = tuple({**product, "image": f"/static/fansy/{product['id']}.webp"} for product in PRODUCTS)
BY_ID = {product["id"]: product for product in PRODUCTS}


@router.get("/catalog")
def catalog():
    return {"currency": "MAD", "items": PRODUCTS}


@router.get("/products/{slug}")
def product_detail(slug: str):
    product = BY_ID.get(slug)
    if product is None:
        raise HTTPException(404, "Produit introuvable.")
    related = [item["id"] for item in PRODUCTS if item["id"] != slug and item["category"] == product["category"]]
    return {**product, "related": related}


class CartLine(BaseModel):
    id: str
    quantity: int = Field(ge=1, le=10)


class Cart(BaseModel):
    lines: list[CartLine] = Field(min_length=1, max_length=len(PRODUCTS))


@router.post("/quote")
def quote(cart: Cart):
    lines = []
    seen = set()
    for item in cart.lines:
        product = BY_ID.get(item.id)
        if product is None or item.id in seen:
            raise HTTPException(422, "Le panier contient un produit invalide ou dupliqué.")
        seen.add(item.id)
        lines.append({"id": item.id, "quantity": item.quantity, "subtotal": product["price"] * item.quantity})
    return {"currency": "MAD", "total": sum(item["subtotal"] for item in lines), "lines": lines}
