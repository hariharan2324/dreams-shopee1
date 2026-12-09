"use strict";

const swatchCode = document.querySelector("[data-swatch-code]");
const swatchPicker = document.querySelector("#swatch-picker");

if (swatchCode && swatchPicker) {
  const syncSwatch = () => {
    const code = swatchCode.value.trim();
    if (/^#[0-9a-f]{6}$/i.test(code)) swatchPicker.value = code;
  };
  document.querySelector("[data-swatch-picker]").hidden = false;
  swatchCode.addEventListener("input", syncSwatch);
  swatchPicker.addEventListener("input", () => { swatchCode.value = swatchPicker.value; });
  syncSwatch();
}

const categoryPhoto = document.querySelector("[data-taxonomy-image]");
const categoryPreview = document.querySelector("[data-taxonomy-preview]");
const clearPhoto = document.querySelector("[data-taxonomy-clear]");

if (categoryPhoto && categoryPreview) {
  const existingSource = categoryPreview.getAttribute("src") || "";
  let objectSource = "";

  function updatePreview() {
    if (objectSource) URL.revokeObjectURL(objectSource);
    const file = categoryPhoto.files[0];
    objectSource = file ? URL.createObjectURL(file) : "";
    const source = objectSource || (clearPhoto?.checked ? "" : existingSource);
    if (source) categoryPreview.src = source;
    else categoryPreview.removeAttribute("src");
    categoryPreview.hidden = !source;
  }

  categoryPhoto.addEventListener("change", () => {
    if (categoryPhoto.files.length && clearPhoto) clearPhoto.checked = false;
    updatePreview();
  });
  if (clearPhoto) clearPhoto.addEventListener("change", () => {
    if (clearPhoto.checked) categoryPhoto.value = "";
    updatePreview();
  });
  updatePreview();
}
