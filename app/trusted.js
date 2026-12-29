// User-entered values live only on this component's DOM node. No storage, tracking
// or Streamlit callbacks. The two handoffs below require a separate user gesture.
export function mobile(value) {
  const digits = value.normalize("NFKC")
    .replace(/[०-९০-৯૦-૯௦-௯౦-౯೦-೯൦-൯]/gu, ch => String(ch.codePointAt(0) % 16 - 6))
    .replace(/[\s()\-]/g, "");
  const local = digits.match(/^(?:\+?91)?([6-9][0-9]{9})$/);
  if (local) return "91" + local[1];
  if (digits.startsWith("+91") || !/^\+[1-9][0-9]{7,14}$/.test(digits)) return null;
  return digits.slice(1);
}

export function contactName(value) {
  const name = value.normalize("NFC").trim().replace(/\s+/gu, " ");
  return /^[\p{L}][\p{L}\p{M} .'’-]{0,39}$/u.test(name) ? name : null;
}

export function whatsapp(number, message) {
  if (mobile("+" + number) !== number) throw new Error("Invalid recipient");
  return "https://wa.me/" + number + "?text=" + encodeURIComponent(message);
}

export default function ({ parentElement, data }) {
  const root = parentElement.querySelector(".book");
  if (root.epoch !== data.epoch) {
    root.epoch = data.epoch;
    root.book = { contacts: [], selected: 0, warn: false, topic: 0, adding: false };
  }
  const state = root.book;
  const { contacts } = state;
  const { labels: t, topics } = data;
  root.hidden = !data.visible;
  root.replaceChildren();
  if (root.hidden) return;

  function node(parent, tag, text, cls) {
    const el = document.createElement(tag);
    if (text) el.textContent = text;
    if (cls) el.className = cls;
    parent.appendChild(el);
    return el;
  }
  function button(parent, label, action, cls) {
    const el = node(parent, "button", label, cls);
    el.type = "button";
    el.onclick = action;
    return el;
  }
  function draw(focus) {
    root.replaceChildren();
    const left = node(root, "div", "", "people");
    const heading = node(left, "header");
    node(heading, "h3", t.trust_list);
    node(heading, "small", contacts.length + " / 5");
    node(left, "p", t.trust_intro);
    const list = node(left, "div", "", "list");
    contacts.forEach(({ name, number }, index) => {
      const row = node(list, "div", "", "person");
      const select = button(row, "", () => {
        state.selected = index;
        draw("current");
      }, "choose");
      select.setAttribute("aria-pressed", String(index === state.selected));
      node(select, "span", name);
      node(select, "small", "••• " + number.slice(-4));
      const remove = button(row, t.trust_remove, () => {
        contacts.splice(index, 1);
        if (index < state.selected || state.selected >= contacts.length) {
          state.selected = Math.max(0, state.selected - 1);
        }
        draw("current");
      }, "remove");
      remove.setAttribute("aria-label", t.trust_remove + " · " + name);
    });
    if (contacts.length && contacts.length < 5 && !state.adding) {
      button(left, "+ " + t.trust_add, () => {
        state.adding = true;
        draw("name");
      }, "add");
    } else if (contacts.length < 5) {
      const form = node(left, "form");
      form.autocomplete = "off";
      const fields = node(form, "div", "", "fields");
      const name = node(node(fields, "label", t.trust_name), "input");
      const phone = node(node(fields, "label", t.trust_number), "input");
      name.maxLength = 40;
      name.spellcheck = false;
      phone.type = "tel";
      phone.inputMode = "tel";
      phone.maxLength = 26;
      for (const field of [name, phone]) {
        field.required = true;
        field.autocomplete = "off";
      }
      node(form, "small", t.trust_format);
      const error = node(form, "div", "", "error");
      error.setAttribute("role", "alert");
      node(form, "button", "+ " + t.trust_add, "add").type = "submit";
      if (contacts.length) {
        button(form, t.cancel, () => {
          state.adding = false;
          draw("current");
        }, "cancel");
      }
      if (focus === "name") name.focus();
      form.onsubmit = event => {
        event.preventDefault();
        const label = contactName(name.value);
        const number = mobile(phone.value);
        if (!label || !number) {
          error.textContent = t.trust_invalid;
          (label ? phone : name).focus();
        } else if (contacts.some(item => item.number === number)) {
          error.textContent = t.trust_duplicate;
          phone.focus();
        } else if (contacts.length < 5) {
          state.selected = contacts.push({ name: label, number }) - 1;
          state.warn = false;
          state.adding = false;
          draw("current");
        }
      };
    }
    const right = node(root, "div", "", "review");
    const current = contacts[state.selected];
    if (!current) {
      node(right, "h3", t.trust_ask);
      node(right, "p", t.trust_empty);
      node(right, "small", t.draft);
      node(right, "blockquote", t.trust_request);
      return;
    }
    const header = node(right, "header");
    node(header, "h3", current.name + " · ••• " + current.number.slice(-4));
    const call = node(header, "a", t.trust_call, "call");
    call.href = "tel:+" + current.number;
    const options = node(right, "div", "", "options");
    [t.trust_ask, t.trust_warn].forEach((text, index) => {
      const btn = button(options, text, () => {
        state.warn = Boolean(index);
        draw("choice");
      });
      btn.setAttribute("aria-pressed", String(Boolean(index) === state.warn));
    });
    if (state.warn) {
      const topic = node(node(right, "label", t.category), "select");
      topics.forEach(({ title }, index) => topic.add(new Option(title, String(index))));
      topic.selectedIndex = state.topic;
      topic.onchange = () => {
        state.topic = topic.selectedIndex;
        draw("topic");
      };
    }
    const draft = state.warn ? topics[state.topic].text : t.trust_request;
    node(right, "small", t.draft);
    node(right, "blockquote", draft).setAttribute("aria-live", "polite");
    node(right, "p", t.trust_consent);
    // Build the external URL on click only. No prefetch, automated send or tracking pixel.
    button(right, t.trust_open + " ↗", () => {
      window.open(whatsapp(current.number, draft), "_blank", "noopener,noreferrer");
    }, "open");
    if (focus && focus !== "name") {
      const selector = { current: ".choose[aria-pressed=true]", choice: ".options [aria-pressed=true]", topic: "select" }[focus];
      root.querySelector(selector)?.focus({ preventScroll: true });
    }
  }
  draw();
}
