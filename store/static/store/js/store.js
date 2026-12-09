/* Dream's Shopee storefront interactions.
 *
 * The cart and wishlist live in PostgreSQL: this script talks to the JSON
 * endpoints (see store/urls.py) and renders the payloads the server sends.
 * Prices, savings and totals are always the server's numbers, never the
 * browser's, and stock is checked before every change is accepted.
 */
(function () {
  "use strict";

  var csrfMeta = document.querySelector('meta[name="csrf-token"]');
  var csrfToken = csrfMeta ? csrfMeta.content : "";

  var state = {
    cart: readState("cart-state", { items: [], count: 0, subtotal: "0.00", savings: "0.00", total: "0.00" }),
    wishlist: readState("wishlist-state", { items: [], count: 0, slugs: [] }),
  };

  /* ------------------------------------------------------------------ */
  /* Helpers                                                            */
  /* ------------------------------------------------------------------ */

  function readState(id, fallback) {
    var node = document.getElementById(id);
    if (!node) return fallback;
    try {
      return JSON.parse(node.textContent) || fallback;
    } catch (error) {
      return fallback;
    }
  }

  function money(value) {
    var number = Number(value) || 0;
    return "₹" + number.toLocaleString("en-IN", { maximumFractionDigits: 2 });
  }

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function productUrl(slug) {
    return "/product/" + encodeURIComponent(slug) + "/";
  }

  /* ------------------------------------------------------------------ */
  /* Server calls                                                       */
  /* ------------------------------------------------------------------ */

  function request(url, data) {
    return window
      .fetch(url, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "Accept": "application/json",
          "X-CSRFToken": csrfToken,
        },
        body: JSON.stringify(data || {}),
      })
      .then(function (response) {
        return response.json().catch(function () {
          return { ok: false, error: "Something went wrong. Please try again." };
        });
      })
      .then(function (body) {
        if (body.cart) state.cart = body.cart;
        if (body.wishlist) state.wishlist = body.wishlist;
        renderAll();
        if (!body.ok && !body.needs_options) {
          toast(body.error || "Something went wrong. Please try again.");
        }
        return body;
      })
      .catch(function () {
        toast("Could not reach the store — check your connection and try again.");
        return { ok: false };
      });
  }

  function addToCart(payload) {
    return request("/cart/add/", {
      slug: payload.slug,
      size: payload.size || "",
      color: payload.color || "",
      quantity: payload.quantity || 1,
    }).then(function (body) {
      if (body.ok) toast(body.message || "Added to your bag");
      return body;
    });
  }

  function changeQuantity(id, delta) {
    var item = findCartItem(id);
    if (!item) return;
    var quantity = item.qty + delta;
    if (quantity < 1) {
      removeFromCart(id);
      return;
    }
    if (delta < 0 && item.stock > 0) quantity = Math.min(quantity, item.stock);
    if (quantity > item.stock) {
      toast("Only " + item.stock + " left in that option");
      return;
    }
    request("/cart/update/", { item: id, quantity: quantity });
  }

  function removeFromCart(id) {
    request("/cart/remove/", { item: id }).then(function (body) {
      if (body.ok) toast(body.message || "Removed from your bag");
    });
  }

  function toggleWishlist(slug) {
    request("/wishlist/toggle/", { slug: slug }).then(function (body) {
      if (body.ok) toast(body.message || "Wishlist updated");
    });
  }

  function removeWishlist(slug) {
    request("/wishlist/remove/", { slug: slug }).then(function (body) {
      if (body.ok) toast(body.message || "Removed from your wishlist");
    });
  }

  function moveWishlistToCart(slug) {
    request("/wishlist/move/", { slug: slug }).then(function (body) {
      if (body.needs_options && body.redirect) {
        window.location.href = body.redirect;
        return;
      }
      if (body.ok) toast(body.message || "Moved to your bag");
    });
  }

  function findCartItem(id) {
    return state.cart.items.filter(function (item) {
      return String(item.id) === String(id);
    })[0];
  }

  /* ------------------------------------------------------------------ */
  /* Toasts                                                             */
  /* ------------------------------------------------------------------ */

  function toast(message) {
    var stack = document.getElementById("toast-stack");
    if (!stack) return;
    var node = document.createElement("div");
    node.className =
      "ds-toast pointer-events-auto flex max-w-sm items-center gap-2.5 rounded-full bg-ink px-5 py-3 text-[13px] font-medium text-white shadow-panel";
    node.innerHTML =
      '<svg viewBox="0 0 24 24" class="h-4 w-4 shrink-0 text-gold" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m5 13 4 4L19 7"/></svg><span>' +
      escapeHtml(message) +
      "</span>";
    stack.appendChild(node);
    window.setTimeout(function () {
      node.style.transition = "opacity .2s ease, transform .2s ease";
      node.style.opacity = "0";
      node.style.transform = "translateY(8px)";
      window.setTimeout(function () {
        node.remove();
      }, 220);
    }, 2600);
  }

  /* ------------------------------------------------------------------ */
  /* Header counts                                                      */
  /* ------------------------------------------------------------------ */

  function syncCounts() {
    var cartTotal = Number(state.cart.count) || 0;
    var wishTotal = Number(state.wishlist.count) || 0;

    document.querySelectorAll("[data-cart-count]").forEach(function (node) {
      node.textContent = cartTotal;
      node.classList.toggle("hidden", cartTotal === 0);
    });
    document.querySelectorAll("[data-wishlist-count]").forEach(function (node) {
      node.textContent = wishTotal;
      node.classList.toggle("hidden", wishTotal === 0);
    });
    document.querySelectorAll("[data-cart-count-text]").forEach(function (node) {
      node.textContent = cartTotal;
    });
    document.querySelectorAll("[data-cart-count-label]").forEach(function (node) {
      node.textContent = cartTotal === 1 ? "item" : "items";
    });
    document.querySelectorAll("[data-wishlist-count-text]").forEach(function (node) {
      node.textContent = wishTotal;
    });
  }

  function syncWishlistButtons() {
    var saved = state.wishlist.slugs || [];
    document.querySelectorAll("[data-wishlist-toggle]").forEach(function (button) {
      button.classList.toggle("is-saved", saved.indexOf(button.dataset.slug) !== -1);
    });
  }

  /* ------------------------------------------------------------------ */
  /* Cart page                                                          */
  /* ------------------------------------------------------------------ */

  function itemMedia(item) {
    if (item.image) {
      return (
        '<img src="' +
        escapeHtml(item.image) +
        '" alt="' +
        escapeHtml(item.name) +
        '" class="aspect-[3/4] h-full w-full object-cover">'
      );
    }
    return (
      '<span class="grid aspect-[3/4] h-full w-full place-items-center bg-muted font-serif text-xl text-muted-foreground">' +
      escapeHtml(String(item.name || "").slice(0, 1)) +
      "</span>"
    );
  }

  function renderCartPage() {
    var lines = document.querySelector("[data-cart-lines]");
    if (!lines) return;

    var items = state.cart.items || [];
    var empty = document.querySelector("[data-cart-empty]");
    var content = document.querySelector("[data-cart-content]");

    if (empty) empty.classList.toggle("hidden", items.length > 0);
    if (content) content.classList.toggle("hidden", items.length === 0);

    lines.innerHTML = items
      .map(function (item) {
        var maxed = item.stock !== null && item.stock !== undefined && item.qty >= item.stock;
        return (
          '<div class="flex gap-4 py-5">' +
          '<a href="' +
          productUrl(item.slug) +
          '" class="w-20 shrink-0 overflow-hidden rounded-xl bg-muted sm:w-24">' +
          itemMedia(item) +
          "</a>" +
          '<div class="flex min-w-0 flex-1 flex-col justify-between">' +
          '<div class="flex items-start justify-between gap-3">' +
          "<div>" +
          '<a href="' +
          productUrl(item.slug) +
          '" class="text-[13.5px] font-medium hover:text-primary">' +
          escapeHtml(item.name) +
          "</a>" +
          '<p class="mt-0.5 text-[11.5px] text-muted-foreground">' +
          escapeHtml(item.color || "—") +
          " · Size " +
          escapeHtml(item.size || "Free") +
          "</p>" +
          '<div class="mt-1.5 flex items-baseline gap-2">' +
          '<span class="text-[13.5px] font-semibold">' +
          money(item.price) +
          "</span>" +
          (Number(item.mrp) > Number(item.price)
            ? '<span class="text-[11.5px] text-muted-foreground line-through">' + money(item.mrp) + "</span>"
            : "") +
          "</div>" +
          (item.available
            ? ""
            : '<p class="mt-1 text-[11px] font-medium text-destructive">' +
              (item.stock === 0 ? "Out of stock" : item.qty > item.stock ? "Only " + item.stock + " left" : "No longer available") +
              "</p>") +
          "</div>" +
          '<button type="button" data-cart-remove="' +
          escapeHtml(item.id) +
          '" class="grid h-8 w-8 place-items-center rounded-full text-muted-foreground transition hover:bg-destructive/10 hover:text-destructive" aria-label="Remove ' +
          escapeHtml(item.name) +
          '">' +
          '<svg viewBox="0 0 24 24" class="h-4 w-4" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M5 7h14M10 7V5h4v2M7 7l1 13h8l1-13"/></svg>' +
          "</button>" +
          "</div>" +
          '<div class="mt-3 flex items-center justify-between gap-3">' +
          '<div class="flex items-center rounded-full border border-border">' +
          '<button type="button" data-cart-dec="' +
          escapeHtml(item.id) +
          '" class="grid h-8 w-8 place-items-center rounded-l-full hover:bg-secondary" aria-label="Decrease quantity">−</button>' +
          '<span class="w-8 text-center text-[12.5px] font-medium">' +
          item.qty +
          "</span>" +
          '<button type="button" data-cart-inc="' +
          escapeHtml(item.id) +
          '" class="grid h-8 w-8 place-items-center rounded-r-full hover:bg-secondary' +
          (maxed ? " opacity-40" : "") +
          '" aria-label="Increase quantity"' +
          (maxed ? " disabled" : "") +
          ">+</button>" +
          "</div>" +
          '<p class="text-[13.5px] font-semibold">' +
          money(item.line_total) +
          "</p>" +
          "</div>" +
          "</div>" +
          "</div>"
        );
      })
      .join("");

    var savings = Number(state.cart.savings) || 0;

    setText("[data-summary-subtotal]", money(state.cart.original_subtotal));
    setText("[data-summary-total]", money(state.cart.total));
    setText("[data-summary-savings]", money(state.cart.savings));

    var savingsRow = document.querySelector("[data-summary-savings-row]");
    if (savingsRow) savingsRow.classList.toggle("hidden", savings <= 0);

    var checkoutLink = document.querySelector("[data-checkout-link]");
    if (checkoutLink) {
      checkoutLink.classList.toggle("pointer-events-none", items.length === 0);
      checkoutLink.classList.toggle("opacity-50", items.length === 0);
    }
  }

  function setText(selector, value) {
    document.querySelectorAll(selector).forEach(function (node) {
      node.textContent = value;
    });
  }

  /* ------------------------------------------------------------------ */
  /* Wishlist page                                                      */
  /* ------------------------------------------------------------------ */

  function renderWishlistPage() {
    var grid = document.querySelector("[data-wishlist-grid]");
    if (!grid) return;

    var items = state.wishlist.items || [];
    var empty = document.querySelector("[data-wishlist-empty]");
    if (empty) empty.classList.toggle("hidden", items.length > 0);

    grid.innerHTML = items
      .map(function (item) {
        var action = item.can_move
          ? '<button type="button" data-move-to-cart="' +
            escapeHtml(item.slug) +
            '" class="absolute inset-x-3 bottom-3 rounded-full bg-ink/90 py-2.5 text-center text-[12.5px] font-semibold text-white backdrop-blur transition hover:bg-primary">Move to bag</button>'
          : '<a href="' +
            escapeHtml(item.url) +
            '" class="absolute inset-x-3 bottom-3 rounded-full bg-ink/90 py-2.5 text-center text-[12.5px] font-semibold text-white backdrop-blur transition hover:bg-primary">Choose size</a>';

        return (
          '<article class="group">' +
          '<div class="relative overflow-hidden rounded-2xl bg-muted">' +
          '<a href="' +
          escapeHtml(item.url) +
          '" class="block aspect-[3/4]">' +
          itemMedia(item) +
          "</a>" +
          '<button type="button" data-remove-saved="' +
          escapeHtml(item.slug) +
          '" class="absolute right-3 top-3 grid h-9 w-9 place-items-center rounded-full bg-white/90 text-primary shadow-sm backdrop-blur transition hover:bg-white" aria-label="Remove ' +
          escapeHtml(item.name) +
          ' from wishlist">' +
          '<svg viewBox="0 0 24 24" class="h-[17px] w-[17px]" fill="currentColor" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round"><path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1-1.1a5.5 5.5 0 0 0-7.8 7.8L12 21l8.8-8.6a5.5 5.5 0 0 0 0-7.8Z"/></svg>' +
          "</button>" +
          action +
          "</div>" +
          '<div class="mt-3.5">' +
          '<h3 class="text-[14.5px] font-medium leading-snug"><a href="' +
          escapeHtml(item.url) +
          '" class="hover:text-primary">' +
          escapeHtml(item.name) +
          "</a></h3>" +
          '<p class="mt-1.5 text-[15px] font-semibold">' +
          money(item.price) +
          "</p>" +
          "</div>" +
          "</article>"
        );
      })
      .join("");
  }

  function initCheckoutAddress() {
    var choice = document.querySelector("[data-checkout-address-choice]");
    if (!choice) return;
    var fields = document.querySelector("[data-checkout-new-address]");

    function updateFields() {
      var useSaved = choice.value !== "new";
      fields.hidden = useSaved;
      fields.disabled = useSaved;
    }

    choice.addEventListener("change", updateFields);
    updateFields();
  }

  function initProductDetail() {
    var form = document.querySelector("[data-product-form]");
    if (!form) return;

    var sizeInput = form.querySelector('input[name="size"]');
    var colorInput = form.querySelector('input[name="color"]');
    var colorLabel = document.querySelector("[data-color-label]");
    var qtyInput = form.querySelector("[data-qty]");
    var submitButton = form.querySelector('button[type="submit"]');

    form.querySelectorAll("[data-option-size]").forEach(function (button) {
      button.addEventListener("click", function () {
        form.querySelectorAll("[data-option-size]").forEach(function (other) {
          other.className =
            "min-w-[52px] rounded-lg border px-4 py-2.5 text-[13px] font-medium transition border-border text-foreground hover:border-primary";
        });
        button.className =
          "min-w-[52px] rounded-lg border px-4 py-2.5 text-[13px] font-medium transition border-primary bg-primary text-primary-foreground";
        if (sizeInput) sizeInput.value = button.dataset.optionSize;
      });
    });

    form.querySelectorAll("[data-option-color]").forEach(function (button) {
      button.addEventListener("click", function () {
        form.querySelectorAll("[data-option-color]").forEach(function (other) {
          other.classList.remove("ring-2", "ring-offset-2", "ring-primary");
          var check = other.querySelector("[data-color-check]");
          if (check) check.classList.add("hidden");
        });
        button.classList.add("ring-2", "ring-offset-2", "ring-primary");
        var activeCheck = button.querySelector("[data-color-check]");
        if (activeCheck) activeCheck.classList.remove("hidden");
        if (colorInput) colorInput.value = button.dataset.optionColor;
        if (colorLabel) colorLabel.textContent = button.dataset.optionColor;
      });
    });

    document.querySelectorAll("[data-qty-up]").forEach(function (button) {
      button.addEventListener("click", function () {
        var value = Math.max(1, parseInt(qtyInput.value, 10) || 1);
        qtyInput.value = value + 1;
      });
    });
    document.querySelectorAll("[data-qty-down]").forEach(function (button) {
      button.addEventListener("click", function () {
        var value = Math.max(1, parseInt(qtyInput.value, 10) || 1);
        qtyInput.value = Math.max(1, value - 1);
      });
    });

    form.addEventListener("submit", function (event) {
      event.preventDefault();
      if (submitButton) submitButton.disabled = true;
      addToCart({
        slug: form.dataset.slug,
        size: sizeInput ? sizeInput.value : "",
        color: colorInput ? colorInput.value : "",
        quantity: Math.max(1, parseInt(qtyInput.value, 10) || 1),
      }).then(function () {
        if (submitButton) submitButton.disabled = false;
      });
    });

    /* Gallery */
    var galleryMain = document.querySelector("[data-gallery-main]");
    document.querySelectorAll("[data-gallery-thumb]").forEach(function (thumb) {
      thumb.addEventListener("click", function () {
        if (galleryMain) galleryMain.src = thumb.dataset.src;
        document.querySelectorAll("[data-gallery-thumb]").forEach(function (other) {
          other.classList.remove("border-primary");
          other.classList.add("border-transparent");
        });
        thumb.classList.remove("border-transparent");
        thumb.classList.add("border-primary");
      });
    });
  }

  /* ------------------------------------------------------------------ */
  /* Drawers, search, misc interactions                                 */
  /* ------------------------------------------------------------------ */

  function initOverlays() {
    var menu = document.getElementById("mobile-menu");
    var searchPanel = document.getElementById("search-panel");
    var searchInput = document.getElementById("search-input");
    var filters = document.getElementById("filters-drawer");

    document.querySelectorAll("[data-menu-open]").forEach(function (button) {
      button.addEventListener("click", function () {
        menu.classList.remove("hidden");
        menu.classList.add("drawer-enter");
        document.body.classList.add("overflow-hidden");
      });
    });
    document.querySelectorAll("[data-menu-close]").forEach(function (button) {
      button.addEventListener("click", function () {
        menu.classList.add("hidden");
        document.body.classList.remove("overflow-hidden");
      });
    });

    function closeSearch() {
      searchPanel.classList.add("hidden");
    }
    document.querySelectorAll("[data-search-open]").forEach(function (button) {
      button.addEventListener("click", function () {
        var isHidden = searchPanel.classList.contains("hidden");
        searchPanel.classList.toggle("hidden", !isHidden);
        if (isHidden && searchInput) {
          window.setTimeout(function () {
            searchInput.focus();
          }, 60);
        }
      });
    });
    document.querySelectorAll("[data-search-close]").forEach(function (button) {
      button.addEventListener("click", closeSearch);
    });

    if (filters) {
      document.querySelectorAll("[data-filters-open]").forEach(function (button) {
        button.addEventListener("click", function () {
          filters.classList.remove("hidden");
          document.body.classList.add("overflow-hidden");
        });
      });
      document.querySelectorAll("[data-filters-close]").forEach(function (button) {
        button.addEventListener("click", function () {
          filters.classList.add("hidden");
          document.body.classList.remove("overflow-hidden");
        });
      });
    }

    document.addEventListener("keydown", function (event) {
      if (event.key !== "Escape") return;
      closeSearch();
      if (menu) menu.classList.add("hidden");
      if (filters) filters.classList.add("hidden");
      document.body.classList.remove("overflow-hidden");
    });
  }

  function initGlobalActions() {
    document.addEventListener("click", function (event) {
      var addButton = event.target.closest("[data-add-to-cart]");
      if (addButton) {
        event.preventDefault();
        addToCart({
          slug: addButton.dataset.slug,
          size: addButton.dataset.size || "",
          color: addButton.dataset.color || "",
          quantity: 1,
        });
        return;
      }

      var wishButton = event.target.closest("[data-wishlist-toggle]");
      if (wishButton) {
        event.preventDefault();
        toggleWishlist(wishButton.dataset.slug);
        return;
      }

      var moveButton = event.target.closest("[data-move-to-cart]");
      if (moveButton) {
        event.preventDefault();
        moveWishlistToCart(moveButton.dataset.moveToCart);
        return;
      }

      var removeButton = event.target.closest("[data-cart-remove]");
      if (removeButton) {
        removeFromCart(removeButton.dataset.cartRemove);
        return;
      }
      var incButton = event.target.closest("[data-cart-inc]");
      if (incButton) {
        changeQuantity(incButton.dataset.cartInc, 1);
        return;
      }
      var decButton = event.target.closest("[data-cart-dec]");
      if (decButton) {
        changeQuantity(decButton.dataset.cartDec, -1);
        return;
      }

      var savedRemove = event.target.closest("[data-remove-saved]");
      if (savedRemove) {
        removeWishlist(savedRemove.dataset.removeSaved);
        return;
      }

      var demoNote = event.target.closest("[data-demo-note]");
      if (demoNote) {
        event.preventDefault();
        toast(demoNote.dataset.demoNote);
        return;
      }

      var passwordToggle = event.target.closest("[data-toggle-password]");
      if (passwordToggle) {
        var input = document.getElementById(passwordToggle.dataset.togglePassword);
        if (!input) return;
        var isPassword = input.type === "password";
        input.type = isPassword ? "text" : "password";
        passwordToggle.setAttribute("aria-label", isPassword ? "Hide password" : "Show password");
      }
    });

    /* Demo forms (login, register, contact, profile) — no backend yet. */
    document.querySelectorAll("[data-demo-form]").forEach(function (form) {
      form.addEventListener("submit", function (event) {
        event.preventDefault();
        if (!form.checkValidity()) {
          form.reportValidity();
          return;
        }
        toast(form.dataset.message || "This form is a frontend preview.");
        form.reset();
      });
    });

    /* Filter checkboxes apply immediately. */
    document.querySelectorAll('#filters-drawer form input[type="checkbox"], aside form input[type="checkbox"]').forEach(function (input) {
      input.addEventListener("change", function () {
        input.form.submit();
      });
    });
  }

  /* ------------------------------------------------------------------ */
  /* Boot                                                               */
  /* ------------------------------------------------------------------ */

  function renderAll() {
    syncCounts();
    syncWishlistButtons();
    renderCartPage();
    renderWishlistPage();
  }

  document.addEventListener("DOMContentLoaded", function () {
    initOverlays();
    initGlobalActions();
    initProductDetail();
    initCheckoutAddress();
    renderAll();
  });
})();
