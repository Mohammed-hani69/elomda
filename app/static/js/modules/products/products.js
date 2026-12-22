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
    const customCount = barcodeDialog.querySelector("#custom-barcode-count");
    const printCustom = barcodeDialog.querySelector("#print-custom-barcodes");
    let customPrintUrl = "";

    const updateCustomPrintLink = () => {
        const availableQuantity = Number(customCount.max);
        const count = Number(customCount.value);
        const canPrint = Number.isSafeInteger(count)
            && count >= 1
            && count <= availableQuantity;

        printCustom.setAttribute("aria-disabled", String(!canPrint));
        printCustom.classList.toggle("disabled", !canPrint);
        printCustom.tabIndex = canPrint ? 0 : -1;
        if (canPrint) {
            const url = new URL(customPrintUrl, window.location.origin);
            url.searchParams.set("count", String(count));
            printCustom.href = url.toString();
        } else {
            printCustom.removeAttribute("href");
        }
    };

    document.querySelectorAll(".product-barcode-print-button").forEach((button) => {
        button.addEventListener("click", () => {
            const availableQuantity = Number(button.dataset.availableQuantity);
            const isWholeQuantity = Number.isSafeInteger(availableQuantity);
            const maxPrintableQuantity = Math.floor(availableQuantity);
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
            customPrintUrl = button.dataset.printCustomUrl;
            customCount.max = String(maxPrintableQuantity);
            customCount.value = maxPrintableQuantity > 0 ? "1" : "";
            customCount.disabled = maxPrintableQuantity <= 0;
            updateCustomPrintLink();
            barcodeDialog.showModal();
        });
    });

    customCount.addEventListener("input", updateCustomPrintLink);
    barcodeDialog.querySelectorAll(".product-barcode-dialog-close, .product-barcode-dialog-cancel")
        .forEach((button) => button.addEventListener("click", () => barcodeDialog.close()));

    barcodeDialog.addEventListener("click", (event) => {
        if (event.target === barcodeDialog) barcodeDialog.close();
    });
});
