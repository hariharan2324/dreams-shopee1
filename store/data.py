"""Store details and static storefront banners.

The product catalogue lives in PostgreSQL and is read through
``store.catalogue``. What remains here is shop details, the static hero banner
imagery.
"""

STORE = {
    "name": "Dream's Shopee",
    "tagline": "Clothing for the whole family — everyday comfort and festive elegance.",
    "email": "hello@dreamsshopee.in",
    "phone": "+91 98765 00000",
    "phone_link": "+919876500000",
    "whatsapp": "+919876500000",
    "address_lines": [
        "Dream's Shopee, Shop No. 4, Main Bazaar Road",
        "Kelambakkam, Chennai, Tamil Nadu 603103",
    ],
    "city": "Kelambakkam, Chennai",
    "hours": "Mon – Sun · 9:30 AM to 9:00 PM",
    "maps_url": "https://maps.google.com/?q=Kelambakkam+Chennai",
}

BANNERS = [
    {
        "title": "The Festive Edit",
        "subtitle": "Silks, kurtas and celebration wear for the whole family.",
        "eyebrow": "New arrivals",
        "image": "store/img/hero.webp",
        "link_name": "shop_new",
        "cta": "Shop new arrivals",
    },
    {
        "title": "Up to 20% off Sarees",
        "subtitle": "Handpicked Banarasi and handloom cotton sarees.",
        "eyebrow": "Limited time",
        "image": "store/img/product-saree.webp",
        "link_name": "shop_sale",
        "cta": "Shop the sale",
    },
    {
        "title": "Little Ones, Big Smiles",
        "subtitle": "Kids Week — 15% off kidswear.",
        "eyebrow": "For the little ones",
        "image": "store/img/category-kids.webp",
        "link_name": "shop_kids",
        "cta": "Shop kids",
    },
]
