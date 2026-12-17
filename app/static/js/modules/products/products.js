document.addEventListener("DOMContentLoaded", () => {
    const input = document.querySelector("#product-live-search");
    const rows = document.querySelectorAll("#product-table-body tr[data-search]");

    if (!input) return;

    input.addEventListener("input", () => {
        const query = input.value.trim().toLowerCase();
        rows.forEach((row) => {
            row.hidden = query !== "" && !row.dataset.search.toLowerCase().includes(query);
        });
    });
});
