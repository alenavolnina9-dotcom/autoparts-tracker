(() => {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  /* Mobile sidebar ------------------------------------------------------- */
  const sidebar = $("#sidebar");
  const backdrop = $("#sidebarBackdrop");
  const toggle = $("#sidebarToggle");

  const setSidebar = (open) => {
    if (!sidebar || !backdrop) return;
    sidebar.classList.toggle("is-open", open);
    backdrop.classList.toggle("is-open", open);
    document.body.classList.toggle("sidebar-open", open);
    if (toggle) toggle.setAttribute("aria-expanded", open ? "true" : "false");
  };

  if (toggle) {
    toggle.addEventListener("click", () => setSidebar(!sidebar.classList.contains("is-open")));
  }
  if (backdrop) {
    backdrop.addEventListener("click", () => setSidebar(false));
  }
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape") setSidebar(false);
  });

  /* Flash messages ------------------------------------------------------- */
  $$(".flash").forEach((flash) => {
    const close = $(".flash-close", flash);
    const hide = () => {
      flash.style.opacity = "0";
      flash.style.transform = "translateY(-4px)";
      window.setTimeout(() => flash.remove(), 180);
    };
    if (close) close.addEventListener("click", hide);
    if (!flash.classList.contains("flash-error")) {
      window.setTimeout(hide, 6500);
    }
  });

  /* Password visibility -------------------------------------------------- */
  $$("[data-password-toggle]").forEach((button) => {
    button.addEventListener("click", () => {
      const input = document.getElementById(button.dataset.passwordToggle);
      if (!input) return;
      const show = input.type === "password";
      input.type = show ? "text" : "password";
      const on = $("[data-eye-on]", button);
      const off = $("[data-eye-off]", button);
      if (on) on.hidden = show;
      if (off) off.hidden = !show;
      button.setAttribute("aria-label", show ? "Скрыть пароль" : "Показать пароль");
    });
  });

  /* Demo credentials ----------------------------------------------------- */
  $$("[data-demo-user]").forEach((button) => {
    button.addEventListener("click", () => {
      const username = $("#username");
      const password = $("#password");
      if (!username || !password) return;
      username.value = button.dataset.demoUser || "";
      password.value = button.dataset.demoPassword || "";
      username.dispatchEvent(new Event("input", { bubbles: true }));
      password.dispatchEvent(new Event("input", { bubbles: true }));
      password.focus();
    });
  });

  /* Clickable table rows ------------------------------------------------ */
  $$("tr[data-href]").forEach((row) => {
    row.addEventListener("click", (event) => {
      if (event.target.closest("a, button, form, input, select, textarea, label")) return;
      window.location.href = row.dataset.href;
    });
  });

  /* Quick status changes ------------------------------------------------ */
  $$("[data-quick-status]").forEach((select) => {
    select.addEventListener("change", () => {
      const form = select.closest("form");
      if (form) form.requestSubmit();
    });
  });

  /* Confirm destructive / repeatable actions --------------------------- */
  document.addEventListener("click", (event) => {
    const trigger = event.target.closest("[data-confirm]");
    if (!trigger) return;
    if (!window.confirm(trigger.dataset.confirm)) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  });

  /* Copy to clipboard --------------------------------------------------- */
  const toastHost = document.createElement("div");
  toastHost.className = "toast-host";
  toastHost.setAttribute("aria-live", "polite");
  document.body.appendChild(toastHost);

  const showToast = (text) => {
    const toast = document.createElement("div");
    toast.className = "toast";
    const icon = document.createElement("span");
    icon.className = "toast-icon";
    icon.innerHTML = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="m20 6-11 11-5-5"/></svg>';
    const label = document.createElement("span");
    label.textContent = text;
    toast.append(icon, label);
    toastHost.appendChild(toast);
    window.requestAnimationFrame(() => toast.classList.add("is-visible"));
    window.setTimeout(() => {
      toast.classList.remove("is-visible");
      window.setTimeout(() => toast.remove(), 200);
    }, 2400);
  };

  const copyText = async (text) => {
    try {
      await navigator.clipboard.writeText(text);
    } catch {
      const area = document.createElement("textarea");
      area.value = text;
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      document.execCommand("copy");
      area.remove();
    }
  };

  $$("[data-copy]").forEach((button) => {
    button.addEventListener("click", async (event) => {
      event.stopPropagation();
      await copyText(button.dataset.copy || "");
      showToast(button.dataset.copyLabel || "Скопировано");
    });
  });

  /* Order total calculation -------------------------------------------- */
  const priceInput = $("[data-price]");
  const quantityInput = $("[data-quantity]");
  const totalInput = $("[data-total]");

  if (priceInput && quantityInput && totalInput) {
    const fraction = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
    const money = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });

    const parseNumber = (value) => {
      const normalized = (value || "")
        .replace(/\s/g, "")
        .replace(/\u00a0/g, "")
        .replace(",", ".");
      const result = Number.parseFloat(normalized);
      return Number.isFinite(result) ? result : 0;
    };

    const product = () => Math.round(parseNumber(priceInput.value) * (Number.parseInt(quantityInput.value, 10) || 0) * 100) / 100;
    const formatInput = (value) => {
      if (!Number.isFinite(value)) return "";
      return Number.isInteger(value) ? String(value) : value.toFixed(2);
    };

    let manualTotal = Boolean(totalInput.value) && Math.abs(parseNumber(totalInput.value) - product()) > 0.005;

    const updatePreview = () => {
      const qty = Number.parseInt(quantityInput.value, 10) || 0;
      const price = parseNumber(priceInput.value);
      const total = parseNumber(totalInput.value) || 0;
      const totalPreview = $("[data-total-preview]");
      const qtyPreview = $("[data-quantity-preview]");
      const pricePreview = $("[data-price-preview]");
      if (totalPreview) totalPreview.textContent = `${money.format(total)} ₽`;
      if (qtyPreview) qtyPreview.textContent = `${qty} шт.`;
      if (pricePreview) pricePreview.textContent = `${money.format(price)} ₽`;
    };

    const syncTotal = () => {
      totalInput.value = formatInput(product());
      manualTotal = false;
      updatePreview();
    };

    priceInput.addEventListener("input", () => {
      if (!manualTotal) syncTotal();
      else updatePreview();
    });
    quantityInput.addEventListener("input", () => {
      if (!manualTotal) syncTotal();
      else updatePreview();
    });
    totalInput.addEventListener("input", () => {
      manualTotal = totalInput.value.trim() !== "";
      updatePreview();
    });
    updatePreview();
  }

  /* Phone preview + character counters ---------------------------------- */
  const phoneInput = $("#client_phone");
  if (phoneInput) {
    phoneInput.addEventListener("input", () => {
      const preview = $("[data-phone-preview]");
      if (preview) preview.textContent = phoneInput.value.trim() || "Не указан";
    });
  }

  $$("textarea[maxlength]").forEach((textarea) => {
    const counter = $("[data-char-count]", textarea.closest(".field") || document) || $("[data-char-count]");
    if (!counter) return;
    const update = () => {
      counter.textContent = `${textarea.value.length} / ${textarea.maxLength}`;
    };
    textarea.addEventListener("input", update);
    update();
  });

  /* Admin notification template ---------------------------------------- */
  const templateInput = $("[data-template-input]");
  if (templateInput) {
    const preview = $("[data-message-preview]");
    const counter = $("[data-template-count]");
    const sample = {
      "{client_name}": "Иван",
      "{part_name}": "Колодки тормозные",
      "{article}": "04465-33450",
      "{quantity}": "2",
      "{order_id}": "1042",
      "{store_name}": "АвтоДеталь",
      "{store_phone}": "+7 (495) 120-45-45",
    };

    const renderPreview = () => {
      let text = templateInput.value;
      Object.entries(sample).forEach(([token, value]) => {
        text = text.split(token).join(value);
      });
      if (preview) preview.textContent = text || "Текст сообщения появится здесь";
      if (counter) counter.textContent = `${templateInput.value.length} / 1000`;
    };

    templateInput.addEventListener("input", renderPreview);
    renderPreview();

    $$("[data-template-token]").forEach((button) => {
      button.addEventListener("click", () => {
        const token = button.dataset.templateToken || "";
        const start = templateInput.selectionStart ?? templateInput.value.length;
        const end = templateInput.selectionEnd ?? templateInput.value.length;
        templateInput.setRangeText(token, start, end, "end");
        templateInput.focus();
        templateInput.dispatchEvent(new Event("input", { bubbles: true }));
      });
    });

    $$('input[name="notification_channel"]').forEach((radio) => {
      radio.addEventListener("change", () => {
        const channel = $(".preview-channel");
        if (channel) channel.textContent = radio.value === "max" ? "MAX" : "SMS";
      });
    });
  }

  /* Multi-item order editor -------------------------------------------- */
  const parseAmount = (value) => {
    const normalized = String(value || "")
      .replace(/\s/g, "")
      .replace(/\u00a0/g, "")
      .replace(",", ".");
    const result = Number.parseFloat(normalized);
    return Number.isFinite(result) ? result : 0;
  };
  const moneyFormat = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
  const moneyText = (value) => `${moneyFormat.format(Math.round(value * 100) / 100)} ₽`;

  const itemEditor = $("[data-items]");
  if (itemEditor) {
    const rowsHost = $("[data-item-rows]", itemEditor);
    const template = $("[data-item-template]");
    const addButton = $("[data-add-item]", itemEditor);
    const paidInput = $("[data-paid-input]");
    const paidToggle = $("[data-paid-toggle]");

    const rows = () => $$("[data-item-row]", rowsHost);

    const recalc = () => {
      let total = 0;
      let quantity = 0;
      rows().forEach((row) => {
        const qty = Number.parseInt($("[data-item-qty]", row)?.value, 10) || 0;
        const price = parseAmount($("[data-item-price]", row)?.value);
        const lineTotal = Math.round(qty * price * 100) / 100;
        total += lineTotal;
        quantity += qty;
        const cell = $("[data-item-total]", row);
        if (cell) cell.textContent = moneyText(lineTotal);
      });

      const totalPreview = $("[data-total-preview]");
      if (totalPreview) totalPreview.textContent = moneyText(total);
      const itemsPreview = $("[data-items-preview]");
      if (itemsPreview) itemsPreview.textContent = String(rows().length);
      const quantityPreview = $("[data-quantity-preview]");
      if (quantityPreview) quantityPreview.textContent = `${quantity} шт.`;

      if (paidToggle && paidToggle.checked && paidInput) {
        paidInput.value = total ? String(total) : "0";
      }
      const paid = paidInput ? parseAmount(paidInput.value) : 0;
      const paidPreview = $("[data-paid-preview]");
      if (paidPreview) paidPreview.textContent = moneyText(paid);
      const debtPreview = $("[data-debt-preview]");
      if (debtPreview) debtPreview.textContent = moneyText(Math.max(total - paid, 0));
    };

    const bindRow = (row) => {
      $$("[data-item-qty], [data-item-price]", row).forEach((input) => {
        input.addEventListener("input", recalc);
      });
      const remove = $("[data-item-remove]", row);
      if (remove) {
        remove.addEventListener("click", () => {
          if (rows().length > 1) {
            row.remove();
          } else {
            $$("input", row).forEach((input) => {
              if (input.type === "number") input.value = "1";
              else if (input.name === "item_price") input.value = "0";
              else if (input.type !== "hidden") input.value = "";
            });
          }
          recalc();
        });
      }
    };

    rows().forEach(bindRow);

    if (addButton && template) {
      addButton.addEventListener("click", () => {
        const fragment = template.content.cloneNode(true);
        const row = $("[data-item-row]", fragment);
        rowsHost.appendChild(fragment);
        if (row) {
          bindRow(row);
          const nameInput = $('input[name="item_part_name"]', row);
          if (nameInput) nameInput.focus();
        }
        recalc();
      });
    }

    if (paidToggle) {
      paidToggle.addEventListener("change", recalc);
    }
    if (paidInput) {
      paidInput.addEventListener("input", recalc);
    }
    recalc();
  }

  /* Client picker autofill + garage car selector ----------------------- */
  const clientSelect = $("[data-client-select]");
  if (clientSelect) {
    const carSelect = $("[data-client-car-select]");
    const carHint = $("[data-car-hint]");
    const carsNode = $("[data-client-cars]");
    let carsIndex = {};
    if (carsNode) {
      try {
        carsIndex = JSON.parse(carsNode.textContent || "{}");
      } catch (error) {
        carsIndex = {};
      }
    }

    const fill = (input, value) => {
      if (!input) return;
      input.value = value || "";
      input.dispatchEvent(new Event("input", { bubbles: true }));
    };

    const renderCars = (clientId, selectedId = "") => {
      if (!carSelect) return;
      const cars = carsIndex[String(clientId)] || [];
      carSelect.innerHTML = "";
      const none = document.createElement("option");
      none.value = "";
      none.textContent = cars.length
        ? "— Без автомобиля —"
        : "— В гараже нет автомобилей —";
      carSelect.appendChild(none);
      cars.forEach((car) => {
        const option = document.createElement("option");
        option.value = String(car.id);
        const label = car.model || car.car_body || "Автомобиль";
        option.textContent = car.vin ? `${label} · ${car.vin}` : label;
        option.dataset.vin = car.vin || "";
        option.dataset.body = car.model || car.car_body || "";
        carSelect.appendChild(option);
      });
      carSelect.disabled = !cars.length;
      if (selectedId && cars.some((car) => String(car.id) === String(selectedId))) {
        carSelect.value = String(selectedId);
      }
      if (carHint) {
        carHint.textContent = cars.length
          ? "Автомобиль подставит VIN и модель в заказ. Поля ниже можно изменить."
          : clientId
            ? "У клиента пока нет автомобилей. Добавьте их в карточке клиента."
            : "Выберите клиента, чтобы увидеть его автомобили.";
      }
    };

    const applyCar = () => {
      if (!carSelect || !carSelect.value) return;
      const option = carSelect.selectedOptions[0];
      if (!option) return;
      fill($("[data-client-vin]"), option.dataset.vin);
      fill($("[data-client-body]"), option.dataset.body);
    };

    clientSelect.addEventListener("change", () => {
      const option = clientSelect.selectedOptions[0];
      const value = option ? option.value : "";
      renderCars(value);
      if (!option || !value) return;
      fill($("[data-client-phone]"), option.dataset.phone);
      fill($("[data-client-name]"), option.dataset.name);
      fill($("[data-client-vin]"), option.dataset.vin);
      fill($("[data-client-body]"), option.dataset.body);
    });

    if (carSelect) {
      carSelect.addEventListener("change", applyCar);
      renderCars(clientSelect.value, carSelect.dataset.selectedCar);
    }
  }

  /* Standalone payment form on the order card --------------------------- */
  const paymentForm = $(".payment-form");
  if (paymentForm) {
    const paidInput = $("[data-paid-input]", paymentForm);
    const paidToggle = $("[data-paid-toggle]", paymentForm);
    const totalText = $(".payment-summary strong")?.textContent || "0";
    const total = parseAmount(totalText);
    if (paidToggle && paidInput) {
      paidToggle.addEventListener("change", () => {
        if (paidToggle.checked) paidInput.value = String(total);
      });
    }
  }
})();
