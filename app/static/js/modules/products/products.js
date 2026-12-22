document.addEventListener("DOMContentLoaded", () => {
    const input = document.querySelector("#product-live-search");
    const rows = document.querySelectorAll("#product-table-body tr[data-search]");
    const barcodeDialog = document.querySelector("#product-barcode-dialog");

    if (input) {
        input.addEventListener("input", () => {
            const query = input.value.trim().toLowerCase();
            rows.forEach((row) => {
                row.hidden = query !== "" && !row.dataset.search.toLowerCase().includes(query);
            });
        });
    }

    if (!barcodeDialog) return;

    const productName = barcodeDialog.querySelector("#product-barcode-dialog-product");
    const quantityText = barcodeDialog.querySelector("#product-barcode-dialog-quantity");
    const hint = barcodeDialog.querySelector("#product-barcode-dialog-hint");
    const printAvailable = barcodeDialog.querySelector("#print-available-barcodes");
    const printOne = barcodeDialog.querySelector("#print-one-barcode");

    document.querySelectorAll(".product-barcode-print-button").forEach((button) => {
        button.addEventListener("click", () => {
            const availableQuantity = Number(button.dataset.availableQuantity);
            const isWholeQuantity = Number.isSafeInteger(availableQuantity);
            productName.textContent = button.dataset.productName;
            quantityText.textContent = `الكمية المتاحة: ${button.dataset.availableDisplay} من الوحدة الأساسية.`;
            printAvailable.href = button.dataset.printAvailableUrl;
            printAvailable.toggleAttribute("aria-disabled", availableQuantity <= 0 || !isWholeQuantity);
            printAvailable.classList.toggle("disabled", availableQuantity <= 0 || !isWholeQuantity);
            printAvailable.tabIndex = availableQuantity <= 0 || !isWholeQuantity ? -1 : 0;
            hint.hidden = availableQuantity > 0 && isWholeQuantity;
            hint.textContent = availableQuantity <= 0
                ? "لا توجد كمية متاحة لطباعة جميع الملصقات."
                : "الكمية المتاحة كسرية؛ لا يمكن طباعة عدد ملصقات كسري. استخدم طباعة باركود واحد.";
            printOne.href = button.dataset.printOneUrl;
            barcodeDialog.showModal();
        });
    });

    barcodeDialog.querySelectorAll(".product-barcode-dialog-close, .product-barcode-dialog-cancel")
        .forEach((button) => button.addEventListener("click", () => barcodeDialog.close()));

    barcodeDialog.addEventListener("click", (event) => {
        if (event.target === barcodeDialog) barcodeDialog.close();
    });
});
