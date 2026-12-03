export function $(selector, root = document) {
  return root.querySelector(selector);
}

export function $$(selector, root = document) {
  return [...root.querySelectorAll(selector)];
}

export function cloneTemplate(id) {
  const template = document.getElementById(id);
  if (!(template instanceof HTMLTemplateElement)) {
    throw new Error(`Missing template: ${id}`);
  }
  const node = template.content.firstElementChild;
  if (!node) {
    throw new Error(`Empty template: ${id}`);
  }
  return node.cloneNode(true);
}

export function setText(node, value) {
  if (node) {
    node.textContent = value ?? "";
  }
}

export function show(node, visible = true) {
  if (node) {
    node.hidden = !visible;
  }
}

export function setPressed(button, pressed) {
  if (button) {
    button.setAttribute("aria-pressed", pressed ? "true" : "false");
  }
}

export function clear(node) {
  if (node) {
    while (node.firstChild) {
      node.removeChild(node.firstChild);
    }
  }
}

export function focusHeading(node) {
  if (!node) {
    return;
  }
  if (!node.hasAttribute("tabindex")) {
    node.setAttribute("tabindex", "-1");
  }
  node.focus({ preventScroll: true });
  node.scrollIntoView({ block: "nearest", behavior: "smooth" });
}

export function isTypingTarget(target) {
  if (!(target instanceof HTMLElement)) {
    return false;
  }
  return (
    target.isContentEditable ||
    ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName)
  );
}
