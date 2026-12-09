"""Static page copy: about, FAQ, contact and policy pages."""

ABOUT = {
    "title": "A family clothing store in Kelambakkam",
    "intro": (
        "Dream's Shopee began as a small shop on Main Bazaar Road with one idea: "
        "good clothing should be simple to find and easy to afford. Today we dress "
        "three generations of the same families — everyday cottons for weekdays, "
        "silks and kurtas for celebrations."
    ),
    "sections": [
        {
            "heading": "What we stock",
            "body": (
                "Cotton shirts, tees and chinos for men. Sarees, kurtis, tops and "
                "dresses for women. Playwear, frocks and infant sets for kids. Every "
                "piece is chosen in-store, so the photo you see is what you get."
            ),
        },
        {
            "heading": "Why shop with us",
            "body": (
                "Honest fabric labels, fair prices and a real shop you can walk into. "
                "Order online and collect from the counter, or have it delivered "
                "anywhere in India."
            ),
        },
        {
            "heading": "Visit the store",
            "body": (
                "Shop No. 4, Main Bazaar Road, Kelambakkam, Chennai 603103. We are "
                "open every day from 9:30 AM to 9:00 PM."
            ),
        },
    ],
    "stats": [
        {"value": "14+", "label": "Years on Main Bazaar Road"},
        {"value": "6,000+", "label": "Happy families"},
        {"value": "100%", "label": "In-store curated"},
    ],
}

FAQ_GROUPS = [
    {
        "title": "Orders & delivery",
        "items": [
            {
                "q": "How long does delivery take?",
                "a": "Orders within Chennai arrive in 2–3 working days. Rest of Tamil Nadu takes 3–5 days and other states 5–7 days. You will get tracking details by SMS once the parcel is picked up.",
            },
            {
                "q": "Can I collect my order from the store?",
                "a": "Yes. Choose store pickup at checkout and bring your order number and phone number. We hold pickup orders for seven days.",
            },
            {
                "q": "Do you deliver outside Tamil Nadu?",
                "a": "We deliver across India. International shipping is not available yet.",
            },
        ],
    },
    {
        "title": "Sizes & fit",
        "items": [
            {
                "q": "How do I choose the right size?",
                "a": "Every product page lists the available sizes. Our apparel sizes follow standard Indian measurements: S (36), M (38), L (40), XL (42). If you are between sizes, size up for cottons and stay true to size for linens.",
            },
            {
                "q": "Are the colours exactly as shown?",
                "a": "We photograph in natural light, but screens vary slightly. Deep shades like plum and maroon can look a little richer in person.",
            },
            {
                "q": "Are sarees stitched?",
                "a": "Sarees come with an unstitched blouse piece. Fall and pico stitching can be requested at the store counter.",
            },
        ],
    },
    {
        "title": "Returns & exchanges",
        "items": [
            {
                "q": "What is your return window?",
                "a": "Unused items with tags intact can be returned within 7 days of delivery. Read the full Return & Refund policy for the exceptions.",
            },
            {
                "q": "Can I exchange for another size?",
                "a": "Yes, size exchanges can be arranged within 7 days, subject to stock.",
            },
            {
                "q": "How do refunds work?",
                "a": "Refunds go back to the original payment method within 5–7 working days. Where that is not possible, we refund by bank transfer.",
            },
        ],
    },
    {
        "title": "Payments",
        "items": [
            {
                "q": "Which payment methods do you accept?",
                "a": "UPI, credit and debit cards and netbanking. Payments are processed on a secure page — we never store card details.",
            },
            {
                "q": "Do you offer coupons?",
                "a": "Occasionally. Ask at the store counter for the current code.",
            },
        ],
    },
]

CONTACT = {
    "title": "We are happy to help",
    "subtitle": "Questions about an order, a size or fabric? Message us and we usually reply the same day.",
    "channels": [
        {
            "label": "Call us",
            "value": "+91 98765 00000",
            "detail": "Mon – Sun, 9:30 AM – 9:00 PM",
            "href": "tel:+919876500000",
        },
        {
            "label": "WhatsApp",
            "value": "+91 98765 00000",
            "detail": "Quickest for size help",
            "href": "https://wa.me/919876500000",
        },
        {
            "label": "Email",
            "value": "hello@dreamsshopee.in",
            "detail": "Reply within one working day",
            "href": "mailto:hello@dreamsshopee.in",
        },
    ],
}

POLICIES = {
    "shipping-policy": {
        "title": "Shipping Policy",
        "updated": "1 December 2026",
        "intro": "How and when your Dream's Shopee order reaches you.",
        "sections": [
            {
                "heading": "Delivery timelines",
                "body": [
                    "Chennai city: 2–3 working days.",
                    "Rest of Tamil Nadu: 3–5 working days.",
                    "Other states: 5–7 working days.",
                    "Orders placed before 1:00 PM are usually packed the same day.",
                ],
            },
            {
                "heading": "Tracking your parcel",
                "body": [
                    "You will receive an SMS and email with tracking details once your order is shipped.",
                    "You can also track any order from the Track Order page using your order number.",
                ],
            },
        ],
    },
    "returns-policy": {
        "title": "Return & Refund Policy",
        "updated": "1 December 2026",
        "intro": "Simple, fair returns within seven days of delivery.",
        "sections": [
            {
                "heading": "What you can return",
                "body": [
                    "Unused items with original tags and packaging within 7 days of delivery.",
                    "Wrong item or size delivered.",
                    "Items received damaged or with a manufacturing defect.",
                ],
            },
            {
                "heading": "What we cannot accept",
                "body": [
                    "Washed, worn or altered garments.",
                    "Sarees with fall or pico stitched, and blouse pieces that have been cut.",
                    "Items marked final sale or bought during clearance.",
                    "Innerwear and infant wear for hygiene reasons.",
                ],
            },
            {
                "heading": "How to start a return",
                "body": [
                    "Message us on WhatsApp with your order number and a photo of the item.",
                    "We will share a pickup slot or ask you to drop the parcel at the store.",
                    "Refunds are issued after the item passes a quick quality check.",
                ],
            },
            {
                "heading": "Refund timelines",
                "body": [
                    "Prepaid orders: back to the original payment method in 5–7 working days.",
                    "Delivery charges are refunded only when the fault is ours.",
                ],
            },
        ],
    },
    "cancellation-policy": {
        "title": "Cancellation Policy",
        "updated": "1 December 2026",
        "intro": "Orders can be cancelled until they are packed.",
        "sections": [
            {
                "heading": "Before dispatch",
                "body": [
                    "Cancel free of charge from the Track Order page or by messaging us.",
                    "Prepaid amounts are refunded in full within 5–7 working days.",
                ],
            },
            {
                "heading": "After dispatch",
                "body": [
                    "Once a parcel is handed to the courier it cannot be cancelled.",
                    "You can refuse delivery or start a return after it arrives.",
                ],
            },
            {
                "heading": "Cancellations by us",
                "body": [
                    "If an item is out of stock or fails a quality check, we cancel and refund in full.",
                    "We will always call before cancelling any part of your order.",
                ],
            },
        ],
    },
    "privacy-policy": {
        "title": "Privacy Policy",
        "updated": "1 December 2026",
        "intro": "What we collect, why, and how we look after it.",
        "sections": [
            {
                "heading": "Information we collect",
                "body": [
                    "Contact details you give us: name, phone number, email and delivery address.",
                    "Order details: items, sizes, colours and payment status.",
                    "Basic usage information such as the pages you visit on this site.",
                ],
            },
            {
                "heading": "How we use it",
                "body": [
                    "To pack, deliver and support your orders.",
                    "To let you know about delivery updates and, if you opt in, occasional offers.",
                    "We never sell your personal information.",
                ],
            },
            {
                "heading": "Payments",
                "body": [
                    "Card and UPI details are handled by our payment partner on a secure page.",
                    "Dream's Shopee does not store card numbers or UPI PINs.",
                ],
            },
            {
                "heading": "Your choices",
                "body": [
                    "Ask us any time to see, correct or delete the information we hold about you.",
                    "Write to hello@dreamsshopee.in and we will respond within seven days.",
                ],
            },
        ],
    },
    "terms": {
        "title": "Terms & Conditions",
        "updated": "1 December 2026",
        "intro": "The ground rules for shopping with Dream's Shopee.",
        "sections": [
            {
                "heading": "Using this website",
                "body": [
                    "The content on this site is for personal, non-commercial use.",
                    "Product photographs, descriptions and branding belong to Dream's Shopee.",
                ],
            },
            {
                "heading": "Pricing and availability",
                "body": [
                    "All prices are in Indian Rupees and include applicable taxes.",
                    "Stock is shared between the store and the website, so an item can sell out while you shop.",
                    "If a price is listed incorrectly we will contact you before dispatching.",
                ],
            },
            {
                "heading": "Orders",
                "body": [
                    "We may cancel an order if the item is unavailable, if payment fails, or if we suspect misuse.",
                    "Coupons cannot be combined unless stated otherwise.",
                ],
            },
            {
                "heading": "Governing law",
                "body": [
                    "These terms are governed by the laws of India, with courts in Chennai having jurisdiction.",
                ],
            },
        ],
    },
}
