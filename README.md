# Dream's Shopee — storefront frontend

A customer-facing e-commerce frontend for **Dream's Shopee**, a family clothing
store on Main Bazaar Road, Kelambakkam, Chennai. Built with Python, Django,
Django Template Language, HTML5, Tailwind CSS and vanilla JavaScript.

PostgreSQL stores accounts, the product catalogue, online variant stock, carts, wishlists, saved addresses and development orders.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env             # then fill in your PostgreSQL values
python manage.py runserver
```

Open http://127.0.0.1:8000.

Then apply the migrations (the database tables for the custom user model are
created by them):

```bash
python manage.py migrate
```

## Database (PostgreSQL)

Django is configured to use PostgreSQL through `psycopg` (version 3). The custom
user model and Django's `auth` / `contenttypes` tables are created by the
project's migrations.

### 1. Install the dependencies

`psycopg[binary]` ships prebuilt PostgreSQL client libraries, so no system
packages are required. On Linux you can also use the system client library
instead:

```bash
sudo apt install libpq-dev     # optional, a C compiler is then needed too
pip install "psycopg[c]>=3.1"   # optional alternative to psycopg[binary]
```

### 2. Create the database and role

```bash
sudo -u postgres psql -c "CREATE ROLE dreamshopee LOGIN PASSWORD 'choose-a-password';"
sudo -u postgres psql -c "CREATE DATABASE dreamshopee OWNER dreamshopee ENCODING 'UTF8';"
```

### 3. Configure the environment

Settings are read from environment variables, loaded from a `.env` file in the
project root by `python-dotenv`. Copy the template and fill it in:

```bash
cp .env.example .env
```

| Variable | Purpose | Default in settings |
| --- | --- | --- |
| `POSTGRES_DB` | Database name | `dreamshopee` |
| `POSTGRES_USER` | Database role | `dreamshopee` |
| `POSTGRES_PASSWORD` | Role password | empty |
| `POSTGRES_HOST` | Host of the server | `localhost` |
| `POSTGRES_PORT` | Port of the server | `5432` |

`.env` is listed in `.gitignore`, so credentials never reach the repository.
Keep `.env.example` free of real values.

### 4. Verify the connection

```bash
python manage.py check --database default
```

This runs Django's checks and opens a PostgreSQL connection without creating any
tables. A missing database, role or password shows up here as a connection
error rather than later at runtime.

Migrations are applied with `python manage.py migrate`. To check the database
connection on its own, `python manage.py check --database default` opens a
connection without changing any data.

## User model

`store/models.py` defines `User`, an `AbstractUser` subclass configured as
`AUTH_USER_MODEL = "store.User"`:

- **Email login:** `username` is removed; `email` is unique and is the
  `USERNAME_FIELD`. Addresses are lower-cased on creation, so they are unique
  regardless of case.
- **Names:** `first_name` and `last_name` are inherited from `AbstractUser`.
- **Profile:** `phone_number` (optional, up to 15 characters).
- **Email verification:** `email_verified` boolean, `False` by default. It is
  set to `True` when the customer opens the link emailed at registration (see
  [Email verification](#email-verification)).
- **Permissions:** `is_staff`, `is_superuser`, `is_active`, `groups` and
  `user_permissions` are unchanged, so staff and superuser access behaves as
  Django expects.
- **Passwords:** hashed with Django's configured hashers (PBKDF2-SHA256 by
  default).
- **Manager:** `store.models.UserManager` provides `create_user(email, password,
  **extra)` and `create_superuser(...)`, and is used by
  `python manage.py createsuperuser`.

## Product catalogue models

`store/models.py` also defines the catalogue tables. The storefront reads them
through `store/catalogue.py` (see [Storefront catalogue](#storefront-catalogue)).

| Model | Purpose |
| --- | --- |
| `Category` | Top-level shop category (Men, Women, Kids): unique name and slug |
| `Subcategory` | Collection inside a category (Sarees under Women); slug unique per category |
| `Size`, `Color` | Reusable size and colour options, with an optional hex swatch on colours |
| `Product` | Name, unique slug and SKU, description, fabric, care instructions, original + selling price, sizes, colours, new-arrival / sale / published flags, timestamps |
| `ProductImage` | Any number of gallery images per product, ordered by `sort_order` |
| `ProductVariant` | A size + colour combination with its own unique SKU and stock quantity |

What the models enforce:

- **Prices:** the selling price must be at least 0.01 and never higher than the
  original price, in `Product.clean()` and in database check constraints.
- **SKUs:** unique, letters/numbers/`-`/`_` only, and not reusable across
  products and variants (each model checks the other table too).
- **Slugs:** unique on products and categories; a subcategory slug is unique
  within its category.
- **Stock:** a non-negative integer, validated and constrained in the database.
- **Variants:** the size and colour must be ones the product offers, and a
  product cannot have two variants with the same size and colour — including two
  "no size, no colour" variants, via a `UNIQUE NULLS NOT DISTINCT` constraint.
- **Categories:** a product's subcategory must belong to its category.
- **Clothing and non-clothing:** sizes and colours are optional, so a candle can
  have a single default variant (no size, no colour) or no variants at all.
- **Deletion:** images and variants go with their product; categories,
  subcategories, sizes and colours are protected while still referenced.

The catalogue tables come from `store/migrations/0002_category_color_size_...`
and are applied with `python manage.py migrate`. `Pillow` is required for the
image field and is listed in `requirements.txt`.

To check the models against the real database (everything runs in a transaction
that is rolled back, so nothing is left behind):

```bash
python manage.py shell < scripts/catalogue_check.py
```

## Admin dashboard

Open `/admin/` and sign in at `/admin/login/` with an existing active staff
account. The storefront sign-in remains for customer accounts. If you need
to create the first administrator locally, use Django's interactive command.

```powershell
.\.venv\Scripts\python.exe manage.py createsuperuser
```

Use **Products** to search the online catalogue, edit prices, visibility,
photos and stock, or archive an item. Restoring an archived item returns it to
drafts. Product and variant records used by orders are protected from deletion.
Use **Categories** to manage categories, optional subcategories, sizes and
colour swatches. Category photos replace the homepage artwork for that category.
Records in use by products cannot be deleted. Orders and Customers are
navigation placeholders until their management screens are implemented.
The old Django admin routes are unmounted. Existing catalogue registrations
remain available to historical regression checks through the test-only
`scripts.legacy_admin_urls` URL configuration. Run those scripts against an
isolated database or schema. The old admin check clears its test catalogue.

Admin sign-in accepts up to 5 attempts per email address and 25 per connection
IP in a ten-minute window. It uses PostgreSQL for the counters, Django sessions
and CSRF protection for sign-in and sign-out. A deployment behind a reverse
proxy needs a trusted way to pass the originating IP. The limiter ignores
client-supplied forwarding headers.

The admin uses a locally built Tailwind stylesheet. Rebuild it after editing
dashboard templates or styles.

```powershell
npx --yes tailwindcss@3.4.17 -c store/dashboard.tailwind.config.cjs -i store/dashboard.tailwind.css -o store/static/store/css/dashboard.css --minify
```

## Storefront catalogue

The customer site is database-driven. `store/catalogue.py` is the only module
that builds catalogue queries; the views, the header navigation and the home
page all ask it for data, so the rules live in one place.

- **Published only:** every query starts from
  `Product.objects.filter(is_published=True)`. Unpublishing a product in the admin
  removes it from the shop, its category, new arrivals and sale, and its detail
  URL returns 404.
- **Real content:** name, description, fabric, care instructions, prices, sizes,
  colours and gallery images come from the product rows. Images are served from
  `MEDIA_URL` (`/media/products/<slug>/…`) in `sort_order`; a product with no
  image shows an initial-letter tile instead of a broken image.
- **Variant stock:** a product's stock is the sum of its variants. The detail page
  shows "In stock", "Only N left" (3 or fewer) or "Out of stock", and disables
  each size and colour whose variants are all sold out. Products without a
  stock-tracked variant are displayed as unavailable.
- **Sale pricing:** `is_on_sale` puts a product on `/sale/` and in the discount
  sort. The percentage and saving are calculated from `original_price` against
  `selling_price`, so a product without a real discount shows no badge.
- **New arrivals:** `is_new_arrival` drives `/new-arrivals/` and the home page
  section.
- **Search, filters, sorting, pagination:** all run as ORM queries — search over
  name, description, fabric, SKU, category and subcategory; filters for category,
  subcategory, size, colour and selling-price range; sorting by newest, price
  ascending/descending, biggest saving and name; nine products per page.
- **Empty states:** a category with no published products, a search with no
  matches or a sale with nothing in it shows the shop's empty-state panel, and the
  home page shows a note when there are no new arrivals.

The historical storefront integration check uses the test-only legacy admin URL
configuration described above. It creates temporary catalogue and staff records:

```bash
python manage.py shell < scripts/storefront_check.py
```

## Cart and wishlist

Bags and saved items are database rows, not browser storage. `store/shopping.py`
holds every rule; the JSON endpoints in `store/urls.py` are what `store.js` calls,
and each response carries the customer's fresh cart and wishlist so the page,
header badges and totals stay in step.

| URL | Method | What it does |
| --- | --- | --- |
| `/cart/add/` | POST | Adds a product with its size and colour, checking stock |
| `/cart/update/` | POST | Sets a line's quantity (0 removes it) |
| `/cart/remove/` | POST | Removes one line |
| `/wishlist/toggle/` | POST | Saves a product, or unsaves it when already saved |
| `/wishlist/remove/` | POST | Removes a saved product |
| `/wishlist/move/` | POST | Moves a saved product into the bag |

- **Ownership:** a signed-in customer's cart and wishlist hang off their account
  (`Cart.user`, `Wishlist.user`). Guests get an opaque token in the Django
  session, so every request can only ever reach its own rows: another session's
  cart line returns 404 rather than being updated.
- **Sign-in merge:** `store/signals.py` folds the guest cart and wishlist into the
  account on `user_logged_in`. Quantities are added together and capped at what
  is in stock; lines that can no longer be bought are dropped.
- **Variants:** a cart line stores the chosen `ProductVariant` size and colour, so
  the same product in two sizes is two lines. A product with variants must be
  added with a real size/colour combination; product cards send the first buyable
  variant and the product page sends the customer's choice.
- **Validation:** the server checks that the product is published, that the
  options match an exact variant, and that the quantity fits its online stock.
  A product without sizes or colours needs a default variant with both options blank.
  Out-of-stock options, impossible combinations and unpublished products are
  refused with a message the storefront shows as a toast.
- **Prices:** nothing is copied at add time. Line totals, subtotal, savings and
  the total are recalculated from `Product.selling_price` and
  `Product.original_price` every time the cart is read, and a line whose product
  was unpublished or sold out is flagged and left out of the totals.
- **Stock deduction:** adding, changing or moving items leaves variant stock
  unchanged. A completed development checkout deducts the purchased quantities.
- **Wishlist to bag:** a saved product with a single buyable option moves straight
  into the bag; one with several sizes keeps the "Choose size" link to the product
  page instead of guessing.

Re-check the whole path — guest carts, merging, isolation, validation, cleanup:

```bash
python manage.py shell < scripts/cart_check.py
```

## Accounts

Registration, sign in and sign out use Django's authentication system with the
custom email-based user model; sessions are stored in PostgreSQL
(`django_session`).

| URL | Method | What it does |
| --- | --- | --- |
| `/register/` | GET, POST | Creates a customer with first name, last name, email, phone and password, then signs them in |
| `/login/` | GET, POST | Signs in with email + password; "Keep me signed in" keeps the session for two weeks |
| `/logout/` | POST | Ends the session and returns to the homepage |
| `/account/` | GET | Customer account; anonymous visitors are sent to `/login/?next=…` |

Validation lives in `store/forms.py` and runs on the server:

- All fields are required except last name; the email is lower-cased and must
  be unique (case-insensitively).
- The phone number must contain 10–15 digits, optionally with `+`, spaces or
  dashes.
- Passwords go through `AUTH_PASSWORD_VALIDATORS` (minimum 8 characters, not
  common, not entirely numeric, not too similar to the name or email) and are
  hashed with PBKDF2-SHA256.
- The terms checkbox must be ticked.

Every form includes `{% csrf_token %}`, so POSTs without a valid token are
rejected with `403`. After sign-in the header switches to "My account" and a
sign-out button, and protected views use `@login_required`.

If the site is opened through a tunnel or proxy (for example a preview URL),
Django sees a different host than the browser's `Origin` and rejects the POST.
List the public origin in the environment, comma-separated:

```bash
CSRF_TRUSTED_ORIGINS=https://my-preview.example.com
```

A quick manual check of the whole flow (creates and then deletes a test account):

```bash
python manage.py shell < scripts/auth_check.py
```

## Email verification

New accounts start unverified (`email_verified = False`) and a verification
email is sent as soon as registration succeeds. Opening the emailed link marks
the account verified; only verified customers may place orders.

| URL | Method | What it does |
| --- | --- | --- |
| `/verify-email/<token>/` | GET | Confirms the address, then shows a result page: verified, already verified, expired or invalid |
| `/verify-email/resend/` | POST | Sends a fresh link to the signed-in customer, then returns to `/account/?verification=sent` (or `limited` / `already`) |

How it works:

- **Signed, expiring links:** `store/verification.py` signs `{pk, email,
  password hash}` with Django's `TimestampSigner` (salt
  `store.email-verification`). Links cannot be forged, expire after
  `EMAIL_VERIFICATION_TIMEOUT` (3 days by default), and stop working once the
  email address or password changes. Opening a link that already verified the
  account says so instead of failing.
- **Rate limiting:** a customer may request one email per
  `EMAIL_VERIFICATION_RESEND_COOLDOWN` (60 seconds) and at most
  `EMAIL_VERIFICATION_RESEND_LIMIT` (5) per hour; the counts live in Django's
  cache. While the limit applies the account page disables the button and shows
  the wait instead of sending.
- **Order guard:** `store/permissions.py` exposes `can_place_order(user)`, true
  only for a signed-in, verified customer. `/checkout/` sends an unverified
  customer back to `/account/?verification=required`, which explains why;
  guests still check out as before.
- **Development:** the default backend is the console backend, so the email and
  its link are printed in the `runserver` terminal. Set
  `EMAIL_BACKEND=django.core.mail.backends.smtp.EmailBackend` plus the SMTP
  values in `.env` to deliver real mail. Set `SITE_URL` when the site runs
  behind a proxy that rewrites `Host` (tunnels, preview URLs), otherwise the
  link points at the proxy's internal address.

| Variable | Purpose | Default in settings |
| --- | --- | --- |
| `EMAIL_BACKEND` | Django email backend | console backend |
| `EMAIL_HOST`, `EMAIL_PORT` | SMTP server | `localhost`, `25` |
| `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD` | SMTP credentials | empty |
| `EMAIL_USE_TLS`, `EMAIL_USE_SSL` | Encrypted SMTP | off |
| `EMAIL_TIMEOUT` | SMTP timeout in seconds | `10` |
| `SITE_URL` | Public origin used in emailed links, e.g. `https://dreamsshopee.in` | empty — the request's host |
| `DEFAULT_FROM_EMAIL` | Sender address | `Dream's Shopee <no-reply@dreamsshopee.in>` |
| `EMAIL_VERIFICATION_TIMEOUT` | Link lifetime in seconds | `259200` (3 days) |
| `EMAIL_VERIFICATION_RESEND_COOLDOWN` | Seconds between resends | `60` |
| `EMAIL_VERIFICATION_RESEND_LIMIT` | Resends allowed per hour | `5` |

The whole flow can be re-checked locally (creates and deletes its test accounts
and uses an in-memory outbox, so nothing is emailed):

```bash
python manage.py shell < scripts/verification_check.py
```

A user can also be created from a shell:

```python
from django.contrib.auth import get_user_model

User = get_user_model()
User.objects.create_user(
    email="asha@example.com",
    password="secret",
    first_name="Asha",
    last_name="Rao",
    phone_number="9876543210",
)
User.objects.create_superuser(email="owner@example.com", password="secret")
```

## Password reset

Customers reset their own password with Django's token generator; the pages
reuse the sign-in layout and the existing email configuration. The "Forgot
password?" link on `/login/` opens the flow.

| URL | Method | What it does |
| --- | --- | --- |
| `/password-reset/` | GET, POST | Asks for the account email and sends a reset link |
| `/password-reset/sent/` | GET | Generic "check your email" page, identical for known and unknown addresses |
| `/password-reset/<uid>/<token>/` | GET, POST | One-time form for the new password and its confirmation |
| `/password-reset/complete/` | GET | Confirmation once the new password is saved |

- **Links:** Django's `PasswordResetTokenGenerator` signs the user id, password
  hash and last-login time with `SECRET_KEY`. A link expires after
  `PASSWORD_RESET_TIMEOUT` (1 hour by default), stops working the moment the
  password changes and is exchanged for a session token on first use, so every
  link works once. A used or expired link shows "This link has expired" with a
  way to request a new one.
- **Validation:** the new password and its confirmation must match and pass
  `AUTH_PASSWORD_VALIDATORS`; failures appear inline like the other forms.
- **Rate limiting:** `store/reset_limits.py` allows one email per address per
  `PASSWORD_RESET_REQUEST_COOLDOWN` (60 s) and at most
  `PASSWORD_RESET_REQUEST_LIMIT` (5) per hour, keyed by a hash of the address in
  Django's cache. Throttled requests still get the normal confirmation page.
- **No enumeration:** unknown, inactive and registered addresses all get the
  same redirect and page; only registered active accounts receive mail.
- In development the reset link is printed in the `runserver` terminal by the
  console email backend, like the verification email.

| Variable | Purpose | Default in settings |
| --- | --- | --- |
| `PASSWORD_RESET_TIMEOUT` | Reset link lifetime in seconds | `3600` (1 hour) |
| `PASSWORD_RESET_REQUEST_COOLDOWN` | Seconds between emails per address | `60` |
| `PASSWORD_RESET_REQUEST_LIMIT` | Requests allowed per hour | `5` |

```bash
python manage.py shell < scripts/password_reset_check.py
```

## Development checkout

Set `DEVELOPMENT_ORDER_PLACEMENT=true` in `.env` and use the local Django server
with `DEBUG=True`. Apply the migrations before placing orders. This flow records
orders with pending payment and zero shipping charges. Payment collection,
dispatch and order notifications are outside this flow.

`ProductVariant.stock_quantity` is the online quantity. For items without size
or colour choices, create a variant with both fields blank and set the actual
online stock in the online catalogue data. Checkout does not read or write
offline inventory.

Checkout locks the cart, products and online variants in PostgreSQL. It
rechecks the quantities and displayed prices before storing order snapshots,
deducting online stock and clearing the cart in one transaction. Resubmitting
a successful checkout returns the original order. Signed-in shoppers see their
orders in their account. Guests can open confirmation and tracking in the
browser session that placed their order.

## Order cancellation

Customers can cancel their eligible orders from account history or tracking.
Guests use the browser session that placed the order. Set
`ORDER_CANCELLATION_STATUSES` to a comma-separated subset of `pending,confirmed`
in `.env`. It defaults to both and can be left empty to disable cancellation.
Only unpaid, pre-dispatch orders placed through checkout are eligible. The
current model has no separate packing status or cancellation deadline.

Cancellation restores the original variants' online quantities in the same
transaction that marks the order cancelled. Resubmitting the cancellation
does not restore stock twice. If an original variant was deleted, cancellation
cannot complete automatically.

## Pages

| URL | What it shows |
| --- | --- |
| `/` | Homepage: hero, categories, new arrivals, promo banner, store visit |
| `/shop/` | Catalogue with search, filters (category, size, colour, price) and sorting |
| `/shop/<category>/` | Men / Women / Kids collections |
| `/shop/<category>/<subcategory>/` | Shirts, Sarees, Kurtis, Boys … |
| `/new-arrivals/`, `/sale/` | Curated catalogue views |
| `/product/<slug>/` | Product detail: gallery, colours, sizes, quantity, related pieces |
| `/cart/`, `/wishlist/` | Bag and saved items, stored per account or guest session |
| `/login/`, `/register/` | Account screens (registration and email login work) |
| `/verify-email/<token>/` | Confirms an email address from the emailed link |
| `/password-reset/…` | Request a reset link, set a new password, see the result |
| `/logout/` | Signs out (POST only) |
| `/checkout/`, `/order-confirmation/` | Development checkout and persisted order confirmation |
| `/account/` | Profile, orders and addresses (sign-in required; `?tab=orders`, `?tab=addresses`) |
| `/track-order/` | Current order status for the owning account or guest session |
| `/contact/`, `/faq/`, `/about/` | Information pages |
| `/shipping-policy/`, `/returns-policy/`, `/cancellation-policy/`, `/privacy-policy/`, `/terms/` | Policy pages |

## Structure

```
dreamshopee/            Project settings and root URL conf
store/
  models.py             User (email login), catalogue, Cart/CartItem, Wishlist/WishlistItem
  dashboard_views.py    Staff authentication and dashboard pages
  dashboard_auth.py     Dashboard authorization and login rate limits
  admin.py              Historical Django admin registrations
  forms.py              Registration, sign-in and password-reset forms
  migrations/           0001_initial.py — users; 0002_* — catalogue; 0003_* — carts and wishlists
  catalogue.py          Published-only ORM queries, filtering, sorting, payloads
  shopping.py           Cart and wishlist rules: owners, stock checks, merging, payloads
  signals.py            Folds a guest cart and wishlist into the account on sign-in
  orders.py             Transactional development checkout and order visibility
  data.py               Store details and hero banners
  content.py            About, FAQ, contact and policy copy
  views.py              One view per page, catalogue read from store/catalogue.py
  verification.py       Signed expiring email-verification links, sending, resend limits
  reset_limits.py       Password-reset request rate limiting
  permissions.py        `can_place_order()` — verified customers only
  urls.py               URL routing
  context_processors.py Header navigation and store details for every template
  templatetags/
    store_extras.py     `inr` currency filter, dict lookup
  templates/store/
    base.html           Layout, Tailwind theme, fonts
    partials/           header, footer, product card, breadcrumbs,
                        pagination, filter fields, auth aside
    emails/             Verification and password-reset emails (plain text + HTML)
    pages/              One template per page
  static/store/
    css/store.css       Small additions on top of Tailwind
    js/store.js         Cart and wishlist calls, drawers, gallery, form feedback
    img/                Photography and favicon
scripts/
  auth_check.py         Manual end-to-end check of the account flow
  verification_check.py Manual end-to-end check of email verification
  password_reset_check.py Manual end-to-end check of password reset
  catalogue_check.py    Catalogue models: constraints, relationships, deletion
  admin_check.py        Admin access control, product editing, uploads, deletion
  storefront_check.py   Database → storefront → admin integration and empty states
  cart_check.py         Cart and wishlist backend: guests, merging, isolation, stock
```

## Notes for the next phase

- **Catalogue:** `store/catalogue.py` owns every catalogue query — add caching,
  annotations or prefetches there rather than in the views. Product photographs
  live in `MEDIA_ROOT`; move them to object storage before launch.
- **Forms:** contact and profile forms still use `data-demo-form` and only show
  a toast. Registration and sign-in are wired to Django (see
  [Accounts](#accounts)).
- **Tailwind:** the page uses the Tailwind Play CDN for a zero-build setup. For
  production, compile Tailwind into `store/static/store/css/` and remove the CDN
  script from `base.html`.
- Banner, hero and category-card photography still lives in
  `store/static/store/img/` — replace it with the shop's own photography before
  launch.
