"use strict";

const dashboardMenu = document.querySelector("[data-dashboard-menu]");
const dashboardSidebar = document.getElementById("dashboard-sidebar");

if (dashboardMenu && dashboardSidebar) {
  function setMenuOpen(open) {
    dashboardSidebar.toggleAttribute("data-collapsed", !open);
    dashboardMenu.setAttribute("aria-expanded", String(open));
  }

  setMenuOpen(false);
  dashboardMenu.hidden = false;
  dashboardMenu.addEventListener("click", () => {
    setMenuOpen(dashboardMenu.getAttribute("aria-expanded") !== "true");
  });
  dashboardSidebar.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && dashboardMenu.getAttribute("aria-expanded") === "true") {
      setMenuOpen(false);
      dashboardMenu.focus();
    }
  });
}
