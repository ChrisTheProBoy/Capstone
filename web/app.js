const state = { data: null, dealer: null };
const $ = (id) => document.getElementById(id);

const fmt = (value) => {
  const number = Number(value) || 0;
  return number.toLocaleString("en-IN", { maximumFractionDigits: 3 });
};
const money = (value) =>
  Number(value || 0).toLocaleString("en-IN", { maximumFractionDigits: 2 });
const esc = (value) =>
  String(value ?? "").replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));

let toastTimer = null;
function toast(message) {
  const el = $("toast");
  el.textContent = message;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 2600);
}

async function fetchState() {
  const response = await fetch("/api/state");
  if (!response.ok) throw new Error(`state ${response.status}`);
  return response.json();
}

function dealersById(data) {
  return Object.fromEntries(data.dealers.map((d) => [d.dealer_id, d]));
}
function productsById(data) {
  return Object.fromEntries(data.products.map((p) => [p.product_id, p]));
}

function animateNumber(el, target) {
  if (el.dataset.done === "1") return;
  el.dataset.done = "1";
  const end = Number(target) || 0;
  const start = performance.now();
  const duration = 900;
  const step = (now) => {
    const p = Math.min(1, (now - start) / duration);
    const eased = 1 - Math.pow(1 - p, 3);
    el.textContent = fmt(end * eased);
    if (p < 1) requestAnimationFrame(step);
    else el.textContent = fmt(end);
  };
  requestAnimationFrame(step);
}

/* --------------------------------------------------------------------- KPIs */
function renderKpis(data) {
  Object.entries(data.kpis).forEach(([key, value]) => {
    document.querySelectorAll(`[data-kpi="${key}"]`).forEach((el) => {
      el.dataset.done = "";
      if (key === "recovery_total") el.textContent = money(value);
      else animateNumber(el, value);
    });
  });
  $("heroPeriod").textContent = data.period;
  $("periodBadge").textContent = data.period;
}

/* --------------------------------------------------------------- stock cards */
function renderDealerChips(data) {
  const wrap = $("dealerChips");
  wrap.innerHTML = data.dealers
    .map(
      (dealer) => `<button class="chip${dealer.dealer_id === state.dealer ? " active" : ""}" data-dealer="${esc(
        dealer.dealer_id
      )}" role="tab" aria-selected="${dealer.dealer_id === state.dealer}">${esc(
        dealer.name.split(" ").slice(0, 2).join(" ")
      )}</button>`
    )
    .join("");
  wrap.querySelectorAll("[data-dealer]").forEach((button) => {
    button.addEventListener("click", () => {
      state.dealer = button.dataset.dealer;
      renderDealerChips(state.data);
      renderStock(state.data);
    });
  });
  $("dealerCount").textContent = `${data.dealers.length} dealers`;
}

function renderStock(data) {
  const products = productsById(data);
  const dealers = dealersById(data);
  const dealer = dealers[state.dealer];
  if (!dealer) return;
  const rows = data.positions.filter((p) => p.dealer_id === state.dealer);
  const wrap = $("stockRows");

  if (!rows.length) {
    wrap.innerHTML = `<p class="empty">No stock movement for ${esc(dealer.name)}.</p>`;
    return;
  }

  wrap.innerHTML = rows
    .map((row, index) => {
      const product = products[row.product_id] || { name: row.product_id, pack: "" };
      const inflow = Number(row.opening_stock) + Number(row.acknowledged_receipts) + Number(row.incoming_transfers);
      const ratio = inflow > 0 ? Math.max(4, Math.min(100, (Number(row.book_stock) / inflow) * 100)) : 4;
      return `
      <article class="stock-row" style="animation-delay:${index * 60}ms">
        <div class="stock-head">
          <div class="stock-id">
            <span class="product-dot" style="--h:${(index * 52 + 168) % 360}">${esc(
              product.name.charAt(0)
            )}</span>
            <div>
              <strong>${esc(product.name)}</strong>
              <span>${esc(product.pack)} · ${esc(row.product_id)}</span>
            </div>
          </div>
          <div class="stock-book">
            <strong>${fmt(row.book_stock)}</strong>
            <span>bags available</span>
          </div>
        </div>
        <div class="bar"><span class="bar-in" style="width:${ratio}%"></span></div>
        <dl class="stock-stats">
          <div><dt>Opening</dt><dd>${fmt(row.opening_stock)}</dd></div>
          <div><dt>Receipts</dt><dd>${fmt(row.acknowledged_receipts)}</dd></div>
          <div><dt>Sales</dt><dd>${fmt(row.accepted_sales)}</dd></div>
          <div><dt>Out</dt><dd>${fmt(row.outgoing_transfers)}</dd></div>
          <div><dt>In</dt><dd>${fmt(row.incoming_transfers)}</dd></div>
          <div><dt>Pending</dt><dd class="amber">${fmt(row.pending_receipts)}</dd></div>
        </dl>
      </article>`;
    })
    .join("");
}

/* ------------------------------------------------------------- reconciliation */
function renderReconciliation(data) {
  const products = productsById(data);
  const dealers = dealersById(data);
  $("reconRows").innerHTML = data.reconciliations
    .map((row) => {
      const dealer = dealers[row.dealer_id] || { name: row.dealer_id };
      const product = products[row.product_id] || { name: row.product_id };
      const variance = Number(row.variance);
      const varianceClass = variance > Number(row.tolerance) ? "bad" : variance > 0 ? "warn" : "ok";
      const excess = Number(row.excess_bags);
      return `
      <tr>
        <td><strong>${esc(dealer.name.split(" ")[0])} · ${esc(row.dealer_id)}</strong><span class="cell-sub">${esc(product.name)}</span></td>
        <td class="num">${fmt(row.book_stock)}</td>
        <td class="num">${fmt(row.physical_stock)}</td>
        <td class="num"><span class="tag ${varianceClass}">${variance > 0 ? "+" : ""}${fmt(variance)}</span></td>
        <td class="num">${fmt(row.tolerance)}</td>
        <td class="num">${excess > 0 ? `<span class="tag bad">${fmt(excess)}</span>` : "0"}</td>
        <td class="num ${row.recovery_amount > 0 ? "money" : ""}">₹${money(row.recovery_amount)}</td>
      </tr>`;
    })
    .join("");
  if (!data.reconciliations.length) {
    $("reconRows").innerHTML = `<tr><td colspan="7" class="empty">No counts loaded.</td></tr>`;
  }
}

/* ------------------------------------------------------------------ receipts */
function renderReceipts(data) {
  const dealers = dealersById(data);
  const products = productsById(data);
  const pending = data.receipts.filter((r) => !r.acknowledged).length;
  $("receiptCount").textContent = `${pending} pending`;
  $("receiptCount").className = `badge ${pending ? "badge-warn" : "badge-good"}`;

  $("receiptList").innerHTML = data.receipts
    .map((receipt, index) => {
      const dealer = dealers[receipt.dealer_id] || { name: receipt.dealer_id };
      const product = products[receipt.product_id] || { name: receipt.product_id };
      return `
      <li class="item" style="animation-delay:${index * 45}ms">
        <span class="item-mark${receipt.acknowledged ? " ack" : ""}">${receipt.mode === "rake" ? "RK" : "TR"}</span>
        <div class="item-main">
          <strong>${esc(receipt.receipt_id)}</strong>
          <span>${esc(dealer.name)} · ${esc(product.name)}</span>
        </div>
        <div class="item-side">
          <span class="qty">${fmt(receipt.quantity)}</span>
          <span class="tag ${receipt.acknowledged ? "done" : "pending"}">${receipt.acknowledged ? "Saleable" : "Pending"}</span>
          ${receipt.acknowledged ? "" : `<button class="mini-btn" data-ack="${esc(receipt.receipt_id)}">Acknowledge</button>`}
        </div>
      </li>`;
    })
    .join("") || `<li class="empty">No receipts.</li>`;

  $("receiptList").querySelectorAll("[data-ack]").forEach((button) => {
    button.addEventListener("click", async () => {
      button.disabled = true;
      try {
        const response = await fetch("/api/acknowledge", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ receipt_id: button.dataset.ack }),
        });
        const result = await response.json();
        if (!response.ok || result.ok === false) throw new Error(result.error || "acknowledge failed");
        toast(`${result.receipt_id} acknowledged · ${fmt(result.quantity)} bags now saleable`);
        const fresh = await fetchState();
        state.data = fresh;
        render(true);
      } catch (error) {
        toast(String(error.message || error));
        button.disabled = false;
      }
    });
  });
}

/* ---------------------------------------------------------------- transfers */
function renderTransfers(data) {
  const dealers = dealersById(data);
  const products = productsById(data);
  const tagClass = (status) =>
    status === "completed" || status === "received" ? "done" : status === "in_transit" ? "transit" : "bad";
  const label = (status) => status.replace("_", " ");

  $("transferList").innerHTML = data.transfers
    .map((transfer) => {
      const from = dealers[transfer.from_dealer_id] || { name: transfer.from_dealer_id };
      const to = dealers[transfer.to_dealer_id] || { name: transfer.to_dealer_id };
      const product = products[transfer.product_id] || { name: transfer.product_id };
      return `
      <li class="item">
        <span class="item-mark">⇄</span>
        <div class="item-main">
          <strong>${esc(from.name.split(" ")[0])} → ${esc(to.name.split(" ")[0])}</strong>
          <span>${esc(product.name)} · ${esc(transfer.transfer_id)} · ${esc(transfer.from_district)} → ${esc(transfer.to_district)}</span>
        </div>
        <div class="item-side">
          <span class="qty">${fmt(transfer.quantity)}</span>
          <span class="tag ${tagClass(transfer.status)}">${esc(label(transfer.status))}</span>
        </div>
      </li>`;
    })
    .join("") || `<li class="empty">No transfers yet.</li>`;
}

/* --------------------------------------------------------------- ledger feed */
function renderLedger(data) {
  const entries = data.ledger || [];
  $("ledgerList").innerHTML = entries
    .map((entry) => {
      const time = entry.created_at ? new Date(entry.created_at).toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit" }) : "";
      return `
      <li class="item">
        <div class="item-main">
          <strong><span class="kind ${esc(entry.kind)}">${esc(entry.kind.replace("_", " "))}</span>${esc(entry.dealer_id)} · ${esc(entry.product_id)}</strong>
          <span>${esc(entry.reference || entry.entry_id)} · ${esc(time)}</span>
        </div>
        <div class="item-side"><span class="qty">${fmt(entry.quantity)}</span></div>
      </li>`;
    })
    .join("") || `<li class="empty">No ledger entries.</li>`;
}

/* --------------------------------------------------------------------- gate */
function fillGateSelects(data) {
  const dealerSelect = $("gateDealer");
  const productSelect = $("gateProduct");
  if (!dealerSelect.options.length) {
    dealerSelect.innerHTML = data.dealers
      .map((d) => `<option value="${esc(d.dealer_id)}">${esc(d.name)}</option>`)
      .join("");
    dealerSelect.value = state.dealer;
    productSelect.innerHTML = data.products
      .map((p) => `<option value="${esc(p.product_id)}">${esc(p.name)}</option>`)
      .join("");
    dealerSelect.addEventListener("change", () => {
      state.dealer = dealerSelect.value;
      renderDealerChips(state.data);
      renderStock(state.data);
    });
  }
}

function renderGateResult(result) {
  const accepted = Number(result.accepted_quantity);
  const rejected = Number(result.rejected_quantity);
  const total = Math.max(1, accepted + rejected);
  const verdict =
    result.valid
      ? { cls: "ok", text: "Accepted in full. Stock gate passed." }
      : accepted > 0
      ? { cls: "partial", text: "Partially accepted. Remainder exceeds book stock." }
      : { cls: "bad", text: "Rejected. Not enough saleable book stock." };

  $("gateResult").innerHTML = `
    <div class="gate-split">
      <div class="split accepted" style="width:${(accepted / total) * 100}%">${accepted > 0 ? `${fmt(accepted)} accepted` : ""}</div>
      <div class="split rejected" style="width:${(rejected / total) * 100}%">${rejected > 0 ? `${fmt(rejected)} rejected` : ""}</div>
    </div>
    <p class="gate-verdict ${verdict.cls}">${verdict.text}</p>
    <ul class="gate-facts">
      <li>Available <b>${fmt(result.available_stock)}</b></li>
      <li>Requested <b>${fmt(result.requested_quantity)}</b></li>
      <li>Accepted <b>${fmt(accepted)}</b></li>
      <li>Rejected <b>${fmt(rejected)}</b></li>
      <li>Rule <b>${(result.rule_ids || []).join(", ") || "BR-07"}</b></li>
    </ul>`;
}

$("gateForm").addEventListener("submit", async (event) => {
  event.preventDefault();
  const button = event.target.querySelector("button");
  button.disabled = true;
  try {
    const response = await fetch("/api/validate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        dealer_id: $("gateDealer").value,
        product_id: $("gateProduct").value,
        quantity: $("gateQty").value,
      }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || result.error || "gate error");
    renderGateResult(result);
  } catch (error) {
    toast(String(error.message || error));
  } finally {
    button.disabled = false;
  }
});

/* --------------------------------------------------------------------- boot */
function render(first = false) {
  const data = state.data;
  if (!data) return;
  if (!state.dealer) state.dealer = data.dealers[0]?.dealer_id || null;
  renderKpis(data);
  renderDealerChips(data);
  renderStock(data);
  renderReconciliation(data);
  renderReceipts(data);
  renderTransfers(data);
  renderLedger(data);
  fillGateSelects(data);
  if (first) {
    const dealerSelect = $("gateDealer");
    if (dealerSelect.value !== state.dealer) dealerSelect.value = state.dealer;
  }
}

(async function init() {
  try {
    state.data = await fetchState();
    render(true);
  } catch (error) {
    $("stockRows").innerHTML = `<p class="empty">Could not load state: ${esc(error.message)}</p>`;
  }
})();
