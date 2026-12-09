"use strict";

const productEditor = document.querySelector("[data-product-editor]");

if (productEditor) {
  const category = productEditor.querySelector("#id_category");
  const subcategory = productEditor.querySelector("#id_subcategory");
  const variants = productEditor.querySelector('[data-formset="variants"]');
  const photos = productEditor.querySelector('[data-formset="images"]');

  function filterSubcategories(clearSelection) {
    for (const option of subcategory.options) {
      const unavailable = Boolean(option.value) && option.dataset.category !== category.value;
      if (unavailable && option.selected && clearSelection) subcategory.value = "";
      option.disabled = unavailable && !option.selected;
      option.hidden = unavailable && !option.selected;
    }
  }

  function filterVariantOptions() {
    for (const [group, field] of [["sizes", "size"], ["colors", "color"]]) {
      const offered = new Set(
        [...productEditor.querySelectorAll(`[data-options="${group}"] input:checked`)]
          .map(input => input.value)
      );
      for (const select of variants.querySelectorAll(`select[name$="-${field}"]`)) {
        for (const option of select.options) {
          const unavailable = Boolean(option.value) && !offered.has(option.value) && !option.selected;
          option.hidden = unavailable;
          option.disabled = unavailable;
        }
      }
    }
  }

  function activePhotos() {
    return [...photos.querySelectorAll("[data-row]")].filter(row =>
      !row.querySelector('input[name$="-DELETE"]').checked &&
      !row.querySelector("[data-photo-preview]").hidden
    );
  }

  function updatePhotoButtons() {
    const active = activePhotos();
    for (const row of photos.querySelectorAll("[data-row]")) {
      const index = active.indexOf(row);
      const up = row.querySelector('[data-move="-1"]');
      const down = row.querySelector('[data-move="1"]');
      up.hidden = down.hidden = index < 0;
      up.disabled = index <= 0;
      down.disabled = index < 0 || index === active.length - 1;
    }
  }

  for (const section of productEditor.querySelectorAll("[data-formset]")) {
    const total = section.querySelector('input[name$="-TOTAL_FORMS"]');
    const template = section.querySelector("template");
    const add = section.querySelector("[data-add-row]");
    add.hidden = false;
    add.addEventListener("click", () => {
      const rows = section.querySelector("[data-rows]");
      rows.insertAdjacentHTML("beforeend", template.innerHTML.replaceAll("__prefix__", total.value));
      total.value = String(Number(total.value) + 1);
      rows.lastElementChild.querySelector('input:not([type="hidden"]), select').focus();
      filterVariantOptions();
      updatePhotoButtons();
    });
  }

  photos.addEventListener("change", event => {
    if (event.target.matches("[data-photo-input]")) {
      const row = event.target.closest("[data-row]");
      const preview = row.querySelector("[data-photo-preview]");
      if (!preview.dataset.originalSrc) preview.dataset.originalSrc = preview.getAttribute("src") || "";
      if (preview.dataset.objectUrl) URL.revokeObjectURL(preview.dataset.objectUrl);
      const file = event.target.files[0];
      preview.dataset.objectUrl = file ? URL.createObjectURL(file) : "";
      const source = preview.dataset.objectUrl || preview.dataset.originalSrc;
      if (source) preview.src = source;
      else preview.removeAttribute("src");
      preview.hidden = !source;
      const position = row.querySelector("[data-image-position]");
      if (file && !row.querySelector('input[name$="-id"]').value && !position.dataset.positionSet) {
        const others = activePhotos().filter(other => other !== row);
        position.value = Math.max(-1, ...others.map(other => Number(other.querySelector("[data-image-position]").value))) + 1;
        position.dataset.positionSet = "true";
      }
    }
    updatePhotoButtons();
  });

  photos.addEventListener("click", event => {
    const button = event.target.closest("[data-move]");
    if (!button || button.disabled) return;
    const row = button.closest("[data-row]");
    const active = activePhotos();
    const target = active[active.indexOf(row) + Number(button.dataset.move)];
    if (Number(button.dataset.move) < 0) target.before(row);
    else target.after(row);
    activePhotos().forEach((photo, index) => {
      const position = photo.querySelector("[data-image-position]");
      position.value = index;
      position.dataset.positionSet = "true";
    });
    updatePhotoButtons();
  });

  function selectNewOption(group, option) {
    const container = productEditor.querySelector(`[data-options="${group}"]`);
    let checkbox = [...container.querySelectorAll("input")].find(input => input.value === String(option.id));
    if (!checkbox) {
      const label = document.createElement("label");
      label.className = "block py-1";
      checkbox = document.createElement("input");
      checkbox.type = "checkbox";
      checkbox.name = group;
      checkbox.value = option.id;
      label.append(checkbox, document.createTextNode(" " + option.label));
      container.append(label);
    }
    checkbox.checked = true;

    const field = group === "sizes" ? "size" : "color";
    const selector = `select[name$="-${field}"]`;
    const selects = [...variants.querySelectorAll(selector), ...variants.querySelector("template").content.querySelectorAll(selector)];
    for (const select of selects) {
      if (![...select.options].some(choice => choice.value === String(option.id))) {
        select.add(new Option(option.label, option.id));
      }
    }
    filterVariantOptions();
  }

  for (const panel of productEditor.querySelectorAll("[data-create-option]")) {
    panel.hidden = false;
    const button = panel.querySelector("[data-create]");
    const name = panel.querySelector("[data-option-name]");
    const hex = panel.querySelector("[data-option-hex]");
    const feedback = panel.querySelector("[data-feedback]");
    panel.addEventListener("keydown", event => {
      if (event.target.matches("input") && event.key === "Enter") {
        event.preventDefault();
        button.click();
      }
    });
    button.addEventListener("click", async () => {
      feedback.textContent = "";
      button.disabled = true;
      try {
        const body = new FormData();
        body.append("name", name.value);
        if (hex) body.append("hex_code", hex.value);
        const response = await fetch(panel.dataset.createOption, {
          method: "POST",
          headers: { "X-CSRFToken": productEditor.querySelector('[name="csrfmiddlewaretoken"]').value },
          body,
        });
        if (response.status !== 400 && !response.ok) throw new Error();
        const result = await response.json();
        if (result.errors) feedback.textContent = Object.values(result.errors).flat().join(" ");
        else {
          selectNewOption(panel.dataset.target, result);
          feedback.textContent = result.label + " added and selected.";
          name.value = "";
          if (hex) hex.value = "";
        }
      } catch {
        feedback.textContent = "Could not add the option. Try again.";
      } finally {
        button.disabled = false;
      }
    });
  }

  category.addEventListener("change", () => filterSubcategories(true));
  productEditor.addEventListener("change", event => {
    if (event.target.closest("[data-options]") || event.target.matches("select")) filterVariantOptions();
  });
  filterSubcategories(false);
  filterVariantOptions();
  updatePhotoButtons();
}

for (const form of document.querySelectorAll("form[data-confirm]")) {
  form.addEventListener("submit", event => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
}
