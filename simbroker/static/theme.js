// Vor dem ersten Zeichnen setzen, damit nichts aufblitzt
document.documentElement.dataset.theme = localStorage.getItem("theme") || "dark";
document.documentElement.dataset.design = localStorage.getItem("design") || "neu";
