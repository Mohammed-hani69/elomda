document.addEventListener("DOMContentLoaded", () => {
    const lines = document.querySelector("#sales-lines");
    const lineTemplate = document.querySelector("#sales-line-template");
    const addLineButton = document.querySelector("#add-sales-line");
    const cameraDialog = document.querySelector("#barcode-camera-dialog");
    const cameraVideo = document.querySelector("#barcode-camera-video");
    const cameraStatus = document.querySelector("#camera-status");
    const closeCameraButton = document.querySelector("#close-barcode-camera");
    const paymentTypeSelect = document.querySelector("#payment-type");
    const paidAmountInput = document.querySelector("#paid-amount");
    const paymentAmountField = document.querySelector(".payment-amount-field");
    const paymentDestinationFields = document.querySelectorAll(".payment-destination-field");
    const invoiceDestinationSelect = document.querySelector("#invoice-destination");
    const invoicePaymentMethodSelect = document.querySelector("#invoice-payment-method");
    const invoiceDiscountInput = document.querySelector("#discount-amount");
    const invoiceTaxInput = document.querySelector("#tax-amount");
    const warehouseSelect = document.querySelector("#warehouse-id");
    const invoiceTotalDisplay = document.querySelector("#sales-invoice-total");
    const productCountDisplay = document.querySelector("#sales-product-count");
    const costTotalDisplay = document.querySelector("#sales-cost-total");
    const grossProfitDisplay = document.querySelector("#sales-gross-profit");
    const profitMarginDisplay = document.querySelector("#sales-profit-margin");

    const customerSearch = document.querySelector("#customer-search");
    const customerIdInput = document.querySelector("#customer-id");
    const customerNameInput = document.querySelector("#customer-search-name");
    const customerResults = document.querySelector("#customer-search-results");
    const salesFormElement = lines?.closest(".sales-form");
    const customerSearchUrl = salesFormElement?.dataset.customerSearchUrl;
    const stockCheckUrl = salesFormElement?.dataset.stockCheckUrl;

    const clearWalkInCustomer = () => {
        if (!customerIdInput || !customerNameInput) return;
        const name = customerSearch?.value.trim() || "";
        customerIdInput.value = "";
        customerNameInput.value = name;
        const creditOption = paymentTypeSelect?.querySelector('option[value="credit"]');
        const partialOption = paymentTypeSelect?.querySelector('option[value="partial"]');
        if (name) {
            if (paymentTypeSelect.value !== "cash") {
                paymentTypeSelect.value = "cash";
                paymentTypeSelect.dispatchEvent(new Event("change", { bubbles: true }));
            }
            if (creditOption) creditOption.disabled = true;
            if (partialOption) partialOption.disabled = true;
        } else {
            if (creditOption) creditOption.disabled = false;
            if (partialOption) partialOption.disabled = false;
        }
    };

    if (customerSearch && customerResults && customerSearchUrl) {
        let customerSearchGeneration = 0;

        customerSearch.addEventListener("input", () => {
            clearWalkInCustomer();
            const query = customerSearch.value.trim();
            const generation = ++customerSearchGeneration;
            if (query.length < 2) {
                customerResults.replaceChildren();
                customerResults.hidden = true;
                customerSearch.setAttribute("aria-expanded", "false");
                return;
            }

            window.setTimeout(async () => {
                if (generation !== customerSearchGeneration) return;
                try {
                    const url = new URL(customerSearchUrl, window.location.origin);
                    url.searchParams.set("q", query);
                    const response = await fetch(url, { headers: { Accept: "application/json" } });
                    const result = await response.json();
                    customerResults.replaceChildren();

                    for (const customer of result.customers || []) {
                        const option = document.createElement("button");
                        option.type = "button";
                        option.className = "customer-search-option";
                        option.textContent = `${customer.name}${customer.company_name ? ` — ${customer.company_name}` : ""}`;
                        option.addEventListener("mousedown", (event) => event.preventDefault());
                        option.addEventListener("click", () => {
                            customerIdInput.value = String(customer.id);
                            customerNameInput.value = "";
                            customerSearch.value = customer.name;
                            customerResults.hidden = true;
                            customerSearch.setAttribute("aria-expanded", "false");
                            paymentTypeSelect.querySelector('option[value="credit"]').disabled = false;
                            paymentTypeSelect.querySelector('option[value="partial"]').disabled = false;
                        });
                        customerResults.append(option);
                    }

                    const walkInOption = document.createElement("button");
                    walkInOption.type = "button";
                    walkInOption.className = "customer-search-option customer-walk-in-option";
                    walkInOption.textContent = `استخدام الاسم كعميل عادي: ${query}`;
                    walkInOption.addEventListener("mousedown", (event) => event.preventDefault());
                    walkInOption.addEventListener("click", () => {
                        customerIdInput.value = "";
                        customerNameInput.value = query;
                        customerSearch.value = query;
                        customerResults.hidden = true;
                        customerSearch.setAttribute("aria-expanded", "false");
                        paymentTypeSelect.value = "cash";
                        paymentTypeSelect.dispatchEvent(new Event("change", { bubbles: true }));
                    });
                    customerResults.append(walkInOption);
                    customerResults.hidden = false;
                    customerSearch.setAttribute("aria-expanded", "true");
                } catch (error) {
                    customerResults.replaceChildren();
                    customerResults.hidden = true;
                }
            }, 180);
        });

        customerSearch.addEventListener("keydown", (event) => {
            if (event.key === "Enter" && !customerResults.hidden) {
                event.preventDefault();
                customerResults.querySelector(".customer-search-option")?.click();
            }
        });

        customerSearch.addEventListener("blur", () => {
            window.setTimeout(() => {
                customerResults.hidden = true;
                customerSearch.setAttribute("aria-expanded", "false");
            }, 150);
        });
    }

    if (!lines || !lineTemplate || !addLineButton || !cameraDialog || !cameraVideo || !cameraStatus || !closeCameraButton ||
        !paymentTypeSelect || !paidAmountInput || !paymentAmountField || !invoiceDestinationSelect ||
        !invoicePaymentMethodSelect || !invoiceDiscountInput || !invoiceTaxInput || !invoiceTotalDisplay ||
        !productCountDisplay) {
        return;
    }

    const productSearchUrl = lines.dataset.productSearchUrl;
    const productBarcodeUrl = lines.dataset.productBarcodeUrl;
    let cameraStream = null;
    let barcodeDetector = null;
    let scanGeneration = 0;
    let lastScanAt = 0;
    let scanTargetRow = null;
    let lastSearchInput = null;
    let cameraRequestPending = false;

    const numberValue = (row, selector) => Number(row.querySelector(selector).value) || 0;

    const stockWarning = document.createElement("div");
    stockWarning.className = "notice error sales-stock-warning";
    stockWarning.hidden = true;
    stockWarning.setAttribute("role", "alert");
    lines?.before(stockWarning);

    const checkStockAvailability = async () => {
        if (!warehouseSelect || !lines) return true;
        const warehouseId = warehouseSelect.value;
        if (!warehouseId) return true;
        let insufficient = [];

        for (const row of [...lines.children]) {
            const productId = row.querySelector(".sales-product")?.value;
            const unitId = row.querySelector('[name="unit_ids"]')?.value;
            const quantity = numberValue(row, '[name="quantities"]');
            if (!productId || !unitId || quantity <= 0) continue;

            const url = new URL(stockCheckUrl || "/sales/invoices/stock-check", window.location.origin);
            url.searchParams.set("product_id", productId);
            url.searchParams.set("unit_id", unitId);
            url.searchParams.set("warehouse_id", warehouseId);
            url.searchParams.set("quantity", String(quantity));
            const response = await fetch(url, { headers: { Accept: "application/json" } });
            const result = await response.json();
            if (!response.ok || !result.sufficient) {
                insufficient.push(result.error || "الكمية المطلوبة غير متاحة في المخزن المحدد");
                row.classList.add("is-invalid-stock-row");
            } else {
                row.classList.remove("is-invalid-stock-row");
            }
        }

        stockWarning.hidden = insufficient.length === 0;
        stockWarning.textContent = insufficient.join(" — ");
        return insufficient.length === 0;
    };

    if (warehouseSelect) {
        warehouseSelect.addEventListener("change", () => { checkStockAvailability(); });
    }

    const updateInvoiceSummary = () => {
        const selectedProducts = [...lines.children].filter((row) =>
            row.querySelector(".sales-product").value
        ).length;
        const itemsTotal = [...lines.children].reduce((total, row) => {
            const quantity = numberValue(row, '[name="quantities"]');
            const unitPrice = numberValue(row, '[name="unit_prices"]');
            const discount = numberValue(row, '[name="discounts"]');
            const tax = numberValue(row, '[name="taxes"]');
            return total + quantity * unitPrice - discount + tax;
        }, 0);
        const invoiceTotal = itemsTotal - (Number(invoiceDiscountInput.value) || 0) +
            (Number(invoiceTaxInput.value) || 0);
        const displayedTotal = Math.round(invoiceTotal);
        const costTotal = [...lines.children].reduce((total, row) => {
            if (!row.querySelector(".sales-product").value) {
                return total;
            }
            const selectedUnit = row.querySelector(".sales-unit").selectedOptions[0];
            const unitCost = Number(selectedUnit?.dataset.unitCost) || 0;
            return total + numberValue(row, '[name="quantities"]') * unitCost;
        }, 0);
        const grossProfit = displayedTotal - costTotal;
        invoiceTotalDisplay.textContent = new Intl.NumberFormat("ar-EG", {
            maximumFractionDigits: 0,
        }).format(displayedTotal);
        if (costTotalDisplay && grossProfitDisplay && profitMarginDisplay) {
            const formatAmount = (value) => new Intl.NumberFormat("ar-EG", {
                maximumFractionDigits: 0,
            }).format(value);
            costTotalDisplay.textContent = formatAmount(costTotal);
            grossProfitDisplay.textContent = formatAmount(grossProfit);
            profitMarginDisplay.textContent =
                `${formatAmount(displayedTotal ? Math.round(grossProfit / displayedTotal * 100) : 0)}%`;
        }
        productCountDisplay.textContent =
            `عدد المنتجات المختارة: ${selectedProducts} — لا يوجد حد ثابت لعدد الأصناف.`;

        const paymentType = paymentTypeSelect.value;
        const isCredit = paymentType === "credit";
        paymentAmountField.hidden = isCredit;
        paidAmountInput.readOnly = paymentType === "cash";
        if (isCredit) {
            paidAmountInput.value = "0";
        } else if (paymentType === "cash") {
            paidAmountInput.value = String(Math.max(0, displayedTotal));
        }

        const requiresPaymentDetails = paymentType === "cash" || paymentType === "partial";
        paymentDestinationFields.forEach((field) => { field.hidden = !requiresPaymentDetails; });
        invoiceDestinationSelect.required = requiresPaymentDetails;
        invoicePaymentMethodSelect.required = requiresPaymentDetails;
    };

    const showFeedback = (row, message, status = "") => {
        const feedback = row?.querySelector(".barcode-feedback");
        if (feedback) {
            feedback.textContent = message;
            feedback.className = `barcode-feedback ${status}`.trim();
        }
    };

    const createLine = () => {
        const row = lineTemplate.content.firstElementChild.cloneNode(true);
        const productInput = row.querySelector(".sales-product");
        const searchInput = row.querySelector(".sales-product-search");
        const results = row.querySelector(".product-search-results");
        const unitSelect = row.querySelector(".sales-unit");

        searchInput.addEventListener("input", () => {
            productInput.value = "";
            unitSelect.replaceChildren(new Option("الوحدة", ""));
            unitSelect.disabled = true;
            row.querySelector('[name="unit_prices"]').value = "";
            const query = searchInput.value.trim();
            updateInvoiceSummary();
            const generation = (row.searchGeneration || 0) + 1;
            row.searchGeneration = generation;
            if (query.length < 2) {
                results.hidden = true;
                searchInput.setAttribute("aria-expanded", "false");
                return;
            }
            window.setTimeout(async () => {
                if (generation !== row.searchGeneration) {
                    return;
                }
                try {
                    const products = await searchProducts(query);
                    if (generation === row.searchGeneration) {
                        renderProductResults(row, products);
                    }
                } catch (error) {
                    showFeedback(row, error.message, "error");
                }
            }, 180);
        });
        searchInput.addEventListener("keydown", async (event) => {
            if (event.key !== "Enter") {
                return;
            }
            event.preventDefault();
            const query = searchInput.value.trim();
            if (query) {
                await processBarcode(query, row);
            }
        });
        unitSelect.addEventListener("change", () => {
            setUnitPrice(row);
            updateInvoiceSummary();
            checkStockAvailability();
        });
        row.querySelectorAll('[name="quantities"], [name="unit_prices"], [name="discounts"], [name="taxes"]')
            .forEach((input) => input.addEventListener("input", () => {
                updateInvoiceSummary();
                if (input.name === "quantities") checkStockAvailability();
            }));
        row.querySelector(".camera-open-button").addEventListener("click", () => {
            scanTargetRow = row;
            lastSearchInput = searchInput;
            openCamera();
        });
        row.querySelector(".remove-sales-line").addEventListener("click", () => {
            if (lines.children.length > 1) {
                row.remove();
            } else {
                productInput.value = "";
                searchInput.value = "";
                results.hidden = true;
                unitSelect.replaceChildren(new Option("الوحدة", ""));
                unitSelect.disabled = true;
                row.querySelector('[name="quantities"]').value = "";
                row.querySelector('[name="unit_prices"]').value = "";
                row.querySelector('[name="discounts"]').value = "0";
                row.querySelector('[name="taxes"]').value = "0";
            }
            updateInvoiceSummary();
        });
        searchInput.addEventListener("focus", () => {
            lastSearchInput = searchInput;
        });
        searchInput.addEventListener("blur", () => {
            window.setTimeout(() => {
                results.hidden = true;
                searchInput.setAttribute("aria-expanded", "false");
            }, 150);
        });

        lines.append(row);
        return row;
    };

    const completeProductSelection = (row) => {
        updateInvoiceSummary();
        row.querySelector('[name="quantities"]').focus();
    };

    const searchProducts = async (query) => {
        const url = new URL(productSearchUrl, window.location.origin);
        url.searchParams.set("q", query);
        const response = await fetch(url, { headers: { Accept: "application/json" } });
        const result = await readJsonResponse(response, "تعذر البحث عن المنتجات");
        if (!response.ok) {
            throw new Error(result.error || "تعذر البحث عن المنتجات");
        }
        return result.products;
    };

    const readJsonResponse = async (response, fallbackMessage) => {
        const contentType = response.headers.get("content-type") || "";
        if (!contentType.includes("application/json")) {
            throw new Error(`${fallbackMessage}. حدّث الصفحة وحاول مرة أخرى.`);
        }
        return response.json();
    };

    const renderProductResults = (row, products) => {
        const results = row.querySelector(".product-search-results");
        const searchInput = row.querySelector(".sales-product-search");
        results.replaceChildren();
        if (!products.length) {
            const empty = document.createElement("div");
            empty.className = "product-search-empty";
            empty.textContent = "لا توجد منتجات مطابقة";
            results.append(empty);
        } else {
            for (const product of products) {
                const option = document.createElement("button");
                option.type = "button";
                option.className = "product-search-option";
                option.setAttribute("role", "option");
                option.textContent = `${product.product_name} — ${product.code}`;
                option.addEventListener("mousedown", (event) => event.preventDefault());
                option.addEventListener("click", () => {
                    applyProductToRow(row, product);
                    results.hidden = true;
                    searchInput.setAttribute("aria-expanded", "false");
                    completeProductSelection(row);
                });
                results.append(option);
            }
        }
        results.hidden = false;
        searchInput.setAttribute("aria-expanded", "true");
    };

    const setProductUnits = (row, product) => {
        const unitSelect = row.querySelector(".sales-unit");
        unitSelect.replaceChildren(new Option("الوحدة", ""));
        const units = product.units || [{
            unit_id: product.unit_id,
            unit_name: product.unit_name,
            sale_price: product.sale_price,
        }];
        for (const unit of units) {
            const option = new Option(unit.unit_name, unit.unit_id);
            option.dataset.unitPrice = unit.sale_price;
            if (unit.unit_cost !== undefined) {
                option.dataset.unitCost = unit.unit_cost;
            }
            unitSelect.add(option);
        }
        unitSelect.disabled = units.length === 0;
        if (units.length) {
            unitSelect.value = String(units[0].unit_id);
            setUnitPrice(row);
        }
    };

    const applyProductToRow = (row, product) => {
        row.querySelector(".sales-product").value = String(product.product_id);
        row.querySelector(".sales-product-search").value = product.product_name;
        setProductUnits(row, product);
        const quantity = row.querySelector('[name="quantities"]');
        if (!quantity.value) {
            quantity.value = "1";
        }
    };

    const setUnitPrice = (row, scannedPrice) => {
        const unitSelect = row.querySelector(".sales-unit");
        const selectedOption = unitSelect.selectedOptions[0];
        const priceInput = row.querySelector('[name="unit_prices"]');
        if (scannedPrice !== undefined) {
            priceInput.value = String(Math.round(Number(scannedPrice) || 0));
        } else if (selectedOption && selectedOption.dataset.unitPrice) {
            priceInput.value = String(Math.round(Number(selectedOption.dataset.unitPrice) || 0));
        }
    };

    const addScannedProduct = (product, targetRow) => {
        let row = [...lines.children].find((candidate) =>
            candidate.querySelector(".sales-product").value === String(product.product_id) &&
            candidate.querySelector(".sales-unit").value === String(product.unit_id)
        );
        if (row) {
            const quantity = row.querySelector('[name="quantities"]');
            quantity.value = String((Number(quantity.value) || 0) + 1);
        } else {
            row = targetRow || [...lines.children].find((candidate) =>
                !candidate.querySelector(".sales-product").value
            );
            if (!row) {
                row = createLine();
            }
            applyProductToRow(row, {
                product_id: product.product_id,
                product_name: product.product_name,
                units: [{
                    unit_id: product.unit_id,
                    unit_name: product.unit_name,
                    sale_price: product.sale_price,
                    unit_cost: product.unit_cost,
                }],
            });
            row.querySelector('[name="quantities"]').value = "1";
        }
        return row;
    };

    const stopCameraStream = () => {
        scanGeneration += 1;
        if (cameraStream) {
            for (const track of cameraStream.getTracks()) {
                track.stop();
            }
            cameraStream = null;
        }
        cameraVideo.pause();
        cameraVideo.srcObject = null;
        barcodeDetector = null;
    };

    const closeCamera = () => {
        stopCameraStream();
        if (cameraDialog.open) {
            cameraDialog.close();
        }
    };

    const processBarcode = async (barcode, targetRow = scanTargetRow) => {
        const row = targetRow || createLine();
        showFeedback(row, "جارٍ البحث عن المنتج...");
        try {
            const url = new URL(productBarcodeUrl, window.location.origin);
            url.searchParams.set("barcode", barcode);
            const response = await fetch(url, { headers: { Accept: "application/json" } });
            const result = await readJsonResponse(response, "تعذر البحث عن الباركود");
            if (response.status === 404) {
                const products = await searchProducts(barcode);
                const exact = products.find((product) =>
                    product.code.toLocaleLowerCase() === barcode.toLocaleLowerCase() ||
                    product.product_name.toLocaleLowerCase() === barcode.toLocaleLowerCase()
                );
                if (exact) {
                    applyProductToRow(row, exact);
                    row.querySelector(".product-search-results").hidden = true;
                    row.querySelector(".sales-product-search").setAttribute("aria-expanded", "false");
                    showFeedback(row, `تم اختيار ${exact.product_name}`, "success");
                    completeProductSelection(row);
                } else {
                    renderProductResults(row, products);
                    showFeedback(row, products.length ? "اختر المنتج من نتائج البحث." : "لم يتم العثور على منتج مطابق.", products.length ? "" : "error");
                }
                return;
            }
            if (!response.ok) {
                throw new Error(result.error || "تعذر البحث عن الباركود");
            }
            const addedRow = addScannedProduct(result, targetRow);
            showFeedback(addedRow, `تمت إضافة ${result.product_name}`, "success");
            addedRow.querySelector(".sales-product-search").value = result.product_name;
            completeProductSelection(addedRow);
            scanTargetRow = null;
        } catch (error) {
            showFeedback(row, error.message, "error");
        }
    };

    const decodeEan13FromFrame = (frame) => {
        const frameWidth = frame.videoWidth || frame.naturalWidth || frame.width;
        const frameHeight = frame.videoHeight || frame.naturalHeight || frame.height;
        if (!frameWidth || !frameHeight) {
            return null;
        }
        const canvas = document.createElement("canvas");
        const scale = Math.min(1, 960 / frameWidth);
        canvas.width = Math.round(frameWidth * scale);
        canvas.height = Math.round(frameHeight * scale);
        const context = canvas.getContext("2d", { willReadFrequently: true });
        if (!context) {
            return null;
        }
        context.drawImage(frame, 0, 0, canvas.width, canvas.height);

        const leftPatterns = [
            "0001101", "0011001", "0010011", "0111101", "0100011",
            "0110001", "0101111", "0111011", "0110111", "0001011",
        ];
        const mixedPatterns = [
            "0100111", "0110011", "0011011", "0100001", "0011101",
            "0111001", "0000101", "0010001", "0001001", "0010111",
        ];
        const rightPatterns = [
            "1110010", "1100110", "1101100", "1000010", "1011100",
            "1001110", "1010000", "1000100", "1001000", "1110100",
        ];
        const firstDigitParity = [
            "LLLLLL", "LLGLGG", "LLGGLG", "LLGGGL", "LGLLGG",
            "LGGLLG", "LGGGLL", "LGLGLG", "LGLGGL", "LGGLGL",
        ];
        const guardStart = "101";
        const guardCenter = "01010";
        const guardEnd = "101";

        const decodeBits = (bits) => {
            if (bits.length !== 95 || !bits.startsWith(guardStart) ||
                bits.slice(45, 50) !== guardCenter || !bits.endsWith(guardEnd)) {
                return null;
            }

            let leftDigits = "";
            let parity = "";
            for (let group = 0; group < 6; group += 1) {
                const pattern = bits.slice(3 + group * 7, 10 + group * 7);
                let digit = leftPatterns.indexOf(pattern);
                if (digit !== -1) {
                    leftDigits += digit;
                    parity += "L";
                    continue;
                }
                digit = mixedPatterns.indexOf(pattern);
                if (digit === -1) {
                    return null;
                }
                leftDigits += digit;
                parity += "G";
            }

            const firstDigit = firstDigitParity.indexOf(parity);
            if (firstDigit === -1) {
                return null;
            }

            let rightDigits = "";
            for (let group = 0; group < 6; group += 1) {
                const pattern = bits.slice(50 + group * 7, 57 + group * 7);
                const digit = rightPatterns.indexOf(pattern);
                if (digit === -1) {
                    return null;
                }
                rightDigits += digit;
            }

            const digits = `${firstDigit}${leftDigits}${rightDigits}`;
            const checksum = [...digits.slice(0, 12)].reduce((sum, digit, index) =>
                sum + Number(digit) * (index % 2 === 0 ? 1 : 3), 0
            );
            return (10 - checksum % 10) % 10 === Number(digits[12]) ? digits : null;
        };

        const rowStep = Math.max(1, Math.floor(canvas.height / 80));
        for (let y = Math.floor(canvas.height * 0.2); y < canvas.height * 0.8; y += rowStep) {
            const row = context.getImageData(0, y, canvas.width, 1).data;
            let minimum = 255;
            let maximum = 0;
            for (let x = 0; x < canvas.width; x += 1) {
                const offset = x * 4;
                const luminance = (row[offset] * 299 + row[offset + 1] * 587 + row[offset + 2] * 114) / 1000;
                minimum = Math.min(minimum, luminance);
                maximum = Math.max(maximum, luminance);
            }
            if (maximum - minimum < 40) {
                continue;
            }

            const threshold = (minimum + maximum) / 2;
            const bits = new Uint8Array(canvas.width);
            for (let x = 0; x < canvas.width; x += 1) {
                const offset = x * 4;
                const luminance = (row[offset] * 299 + row[offset + 1] * 587 + row[offset + 2] * 114) / 1000;
                bits[x] = luminance < threshold ? 1 : 0;
            }

            const runs = [];
            let runStart = 0;
            for (let x = 1; x <= bits.length; x += 1) {
                if (x === bits.length || bits[x] !== bits[runStart]) {
                    runs.push({ bit: bits[runStart], start: runStart, length: x - runStart });
                    runStart = x;
                }
            }

            for (let index = 0; index + 2 < runs.length; index += 1) {
                const guard = runs.slice(index, index + 3);
                if (guard[0].bit !== 1 || guard[1].bit !== 0 || guard[2].bit !== 1) {
                    continue;
                }
                const moduleWidth = (guard[0].length + guard[1].length + guard[2].length) / 3;
                if (Math.max(...guard.map((run) => run.length)) -
                    Math.min(...guard.map((run) => run.length)) > moduleWidth * 0.8) {
                    continue;
                }

                const sampled = Array.from({ length: 95 }, (_, module) => {
                    const x = Math.floor(guard[0].start + (module + 0.5) * moduleWidth);
                    return bits[x] ? "1" : "0";
                }).join("");
                const decoded = decodeBits(sampled);
                if (decoded) {
                    return decoded;
                }
            }
        }
        return null;
    };

    const scanForBarcode = async (generation) => {
        if (generation !== scanGeneration || !cameraStream) {
            return;
        }

        if (cameraVideo.readyState >= HTMLMediaElement.HAVE_CURRENT_DATA &&
            performance.now() - lastScanAt >= 300) {
            lastScanAt = performance.now();
            let value = null;
            try {
                if (barcodeDetector) {
                    const detections = await barcodeDetector.detect(cameraVideo);
                    value = detections.find((detection) => detection.rawValue)?.rawValue || null;
                }
            } catch (error) {
                cameraStatus.textContent = "جارٍ محاولة قراءة الباركود تلقائيًا...";
            }
            if (!value) {
                value = decodeEan13FromFrame(cameraVideo);
            }
            if (value) {
                cameraStatus.textContent = `تمت قراءة الرمز ${value}، جارٍ البحث عن المنتج...`;
                if (lastSearchInput) {
                    lastSearchInput.value = value;
                }
                const targetRow = scanTargetRow;
                stopCameraStream();
                cameraDialog.close();
                await processBarcode(value, targetRow);
                const selectedProduct = targetRow?.querySelector(".sales-product").value;
                if (selectedProduct) {
                    targetRow.querySelector('[name="quantities"]').focus();
                } else {
                    lastSearchInput?.focus();
                }
                return;
            }
        }

        if (generation === scanGeneration && cameraStream) {
            requestAnimationFrame(() => scanForBarcode(generation));
        }
    };

    const openCamera = async () => {
        if (cameraRequestPending || cameraStream) {
            return;
        }

        cameraRequestPending = true;
        try {
            if (!navigator.mediaDevices?.getUserMedia) {
                throw new Error("المتصفح لا يتيح تشغيل الكاميرا المباشر. افتح النظام عبر HTTPS أو localhost للسماح بالمسح التلقائي.");
            }

            let formats = [];
            if ("BarcodeDetector" in window && typeof window.BarcodeDetector.getSupportedFormats === "function") {
                try {
                    const supportedFormats = await window.BarcodeDetector.getSupportedFormats();
                    formats = [
                        "ean_13", "ean_8", "upc_a", "upc_e",
                        "code_128", "code_39", "code_93", "itf", "codabar",
                    ].filter((format) => supportedFormats.includes(format));
                } catch (error) {
                    formats = [];
                }
            }
            const stream = await navigator.mediaDevices.getUserMedia({
                audio: false,
                video: { facingMode: { ideal: "environment" }, width: { ideal: 1280 }, height: { ideal: 720 } },
            });
            if (cameraDialog.open) {
                for (const track of stream.getTracks()) {
                    track.stop();
                }
                return;
            }

            cameraDialog.showModal();
            cameraStream = stream;
            barcodeDetector = formats.length ? new window.BarcodeDetector({ formats }) : null;
            cameraVideo.srcObject = stream;
            await cameraVideo.play();
            cameraStatus.textContent = barcodeDetector
                ? "وجّه الكاميرا إلى الباركود؛ سيتم قراءته والبحث تلقائيًا."
                : "وجّه الكاميرا إلى باركود EAN-13؛ سيتم قراءته تلقائيًا.";
            lastScanAt = 0;
            scanGeneration += 1;
            requestAnimationFrame(() => scanForBarcode(scanGeneration));
        } catch (error) {
            if (!cameraDialog.open) {
                cameraDialog.showModal();
            }
            cameraStatus.textContent = error.name === "NotAllowedError"
                ? "لم يتم السماح بتشغيل الكاميرا. فعّل الإذن من إعدادات المتصفح ثم أعد المحاولة."
                : error.name === "NotFoundError"
                    ? "لم يتم العثور على كاميرا متاحة في هذا الجهاز."
                    : error.message || "تعذر تشغيل الكاميرا.";
            stopCameraStream();
        } finally {
            cameraRequestPending = false;
        }
    };

    const salesForm = document.querySelector(".sales-form");
    salesForm?.addEventListener("submit", (event) => {
        event.preventDefault();
        const submitButton = salesForm.querySelector('button[type="submit"]');
        if (submitButton?.disabled) return;
        if (submitButton) {
            submitButton.disabled = true;
            submitButton.setAttribute("aria-busy", "true");
        }
        checkStockAvailability()
            .then((available) => {
                if (!available) {
                    submitButton?.removeAttribute("aria-busy");
                    if (submitButton) submitButton.disabled = false;
                    stockWarning.scrollIntoView({ block: "center", behavior: "smooth" });
                    return;
                }
                salesForm.submit();
            })
            .catch(() => {
                salesForm.submit();
            });
    });

    addLineButton.addEventListener("click", () => {
        createLine().querySelector(".sales-product-search").focus();
    });
    paymentTypeSelect.addEventListener("change", updateInvoiceSummary);
    paidAmountInput.addEventListener("input", updateInvoiceSummary);
    invoiceDiscountInput.addEventListener("input", updateInvoiceSummary);
    invoiceTaxInput.addEventListener("input", updateInvoiceSummary);
    const initialLines = JSON.parse(lines.dataset.initialLines || "[]");
    if (initialLines.length) {
        for (const initialLine of initialLines) {
            const row = createLine();
            applyProductToRow(row, initialLine);
            row.querySelector(".sales-unit").value = String(initialLine.unit_id);
            setUnitPrice(row);
            row.querySelector('[name="quantities"]').value = initialLine.quantity;
            row.querySelector('[name="unit_prices"]').value = initialLine.unit_price;
            row.querySelector('[name="discounts"]').value = initialLine.discount;
            row.querySelector('[name="taxes"]').value = initialLine.tax;
        }
        updateInvoiceSummary();
    } else {
        createLine().querySelector(".sales-product-search").focus();
    }
    if (lines.closest(".sales-form")?.dataset.lineError === "1") {
        lines.querySelectorAll('[name="quantities"], [name="unit_prices"], [name="unit_ids"]')
            .forEach((input) => input.classList.add("is-invalid"));
    }
    updateInvoiceSummary();
    closeCameraButton.addEventListener("click", closeCamera);
    cameraDialog.addEventListener("close", stopCameraStream);
});
