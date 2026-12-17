// Controller/keyboard navigation. Arrow keys (the d-pad arrives as these) move focus spatially;
// face and shoulder buttons come from the Gamepad API, with keyboard equivalents for testing on a PC.
const GAMEPAD_BUTTONS = { activate: 0, back: 1, toggleUnverified: 2, focusSearch: 3, previousTab: 4, nextTab: 5 };
const FOCUSABLE_SELECTOR = ".card, header input, header select, header button, #panel button, #panel a, #panel .help";
const ARROW_DIRECTIONS = { ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right" };
const ACTIVATION_DEBOUNCE_MS = 250;
const CROSS_AXIS_WEIGHT = 3;

let lastActivationTime = 0;
let returnFocusHref = null;
let gamepadPolling = false;
let previousPressed = [];

function isVisible(node) {
  const box = node.getBoundingClientRect();
  return box.width > 0 && box.height > 0;
}

function focusCandidates() {
  const panel = document.getElementById("panel");
  const scope = panel.hidden ? document : panel;
  return [...scope.querySelectorAll(FOCUSABLE_SELECTOR)].filter(isVisible);
}

function boxCenter(node) {
  const box = node.getBoundingClientRect();
  return { x: box.left + box.width / 2, y: box.top + box.height / 2 };
}

function directionScore(from, to, direction) {
  const deltaX = to.x - from.x;
  const deltaY = to.y - from.y;
  const along = { right: deltaX, left: -deltaX, down: deltaY, up: -deltaY }[direction];
  if (along <= 1) return null;
  const across = direction === "left" || direction === "right" ? Math.abs(deltaY) : Math.abs(deltaX);
  return along + CROSS_AXIS_WEIGHT * across;
}

function focusNode(node) {
  node.focus({ preventScroll: true });
  node.scrollIntoView({ block: "nearest", inline: "nearest" });
}

function moveFocus(direction) {
  const candidates = focusCandidates();
  const current = candidates.includes(document.activeElement) ? document.activeElement : null;
  if (!current) {
    if (candidates.length) focusNode(candidates[0]);
    return;
  }
  const origin = boxCenter(current);
  let best = null;
  let bestScore = Infinity;
  candidates.forEach((candidate) => {
    if (candidate === current) return;
    const score = directionScore(origin, boxCenter(candidate), direction);
    if (score !== null && score < bestScore) {
      best = candidate;
      bestScore = score;
    }
  });
  if (best) focusNode(best);
}

function isTextInput(node) {
  return node.tagName === "INPUT" && !["checkbox", "radio", "button"].includes(node.type);
}

function shouldNavigate(target, key) {
  if (!isTextInput(target)) return true;
  if (key === "ArrowUp" || key === "ArrowDown") return true;
  const caretAtStart = target.selectionStart === 0 && target.selectionEnd === 0;
  const caretAtEnd = target.selectionStart === target.value.length && target.selectionEnd === target.value.length;
  return key === "ArrowLeft" ? caretAtStart : caretAtEnd;
}

function activateFocused() {
  const now = Date.now();
  if (now - lastActivationTime < ACTIVATION_DEBOUNCE_MS) return;
  lastActivationTime = now;
  const focused = document.activeElement;
  if (!focused || focused === document.body) return;
  if (isTextInput(focused)) moveFocus("down");
  else focused.click();
}

function goBack() {
  const panel = document.getElementById("panel");
  if (!panel.hidden) {
    window.location.hash = "";
  } else if (isTextInput(document.activeElement)) {
    document.activeElement.blur();
    moveFocus("down");
  }
}

function switchTab(offset) {
  if (document.getElementById("tabs").hidden) return;
  const views = ["search", "installed"];
  const next = views[(views.indexOf(activeView) + offset + views.length) % views.length];
  showView(next);
}

function focusSearch() {
  const panel = document.getElementById("panel");
  if (!panel.hidden) return;
  document.getElementById("search").focus();
}

function toggleUnverified() {
  if (activeView === "search") document.getElementById("unverified").click();
}

function markNavigationActive() {
  document.body.classList.add("nav-active");
}

document.addEventListener("keydown", (event) => {
  markNavigationActive();
  const target = event.target;
  const direction = ARROW_DIRECTIONS[event.key];
  if (direction && shouldNavigate(target, event.key)) {
    event.preventDefault();
    moveFocus(direction);
    return;
  }
  if (event.key === "Enter" || event.key === " ") lastActivationTime = Date.now();
  if (event.key === "Escape" || (event.key === "Backspace" && !isTextInput(target))) {
    event.preventDefault();
    goBack();
    return;
  }
  if (isTextInput(target)) {
    if (event.key === "Enter") goBack();
    return;
  }
  if (event.key === "[") switchTab(-1);
  else if (event.key === "]") switchTab(1);
  else if (event.key === "/") { event.preventDefault(); focusSearch(); }
  else if (event.key === "u") toggleUnverified();
});

document.addEventListener("pointerdown", () => document.body.classList.remove("nav-active"));

window.addEventListener("hashchange", () => {
  const panel = document.getElementById("panel");
  if (!panel.hidden) {
    if (document.activeElement && document.activeElement.matches(".card")) returnFocusHref = document.activeElement.getAttribute("href");
    if (document.body.classList.contains("nav-active")) {
      const first = panel.querySelector(".repo-name") || panel.querySelector("button");
      if (first) focusNode(first);
    }
    return;
  }
  if (returnFocusHref) {
    const card = document.querySelector('a.card[href="' + returnFocusHref + '"]');
    if (card && document.body.classList.contains("nav-active")) focusNode(card);
    returnFocusHref = null;
  }
});

const GAMEPAD_ACTIONS = {
  activate: activateFocused, back: goBack, toggleUnverified, focusSearch,
  previousTab: () => switchTab(-1), nextTab: () => switchTab(1),
};

function pollGamepads() {
  const gamepad = [...navigator.getGamepads()].find(Boolean);
  if (gamepad) {
    const pressed = gamepad.buttons.map((button) => button.pressed);
    Object.entries(GAMEPAD_BUTTONS).forEach(([action, index]) => {
      if (pressed[index] && !previousPressed[index]) {
        markNavigationActive();
        GAMEPAD_ACTIONS[action]();
      }
    });
    previousPressed = pressed;
  }
  requestAnimationFrame(pollGamepads);
}

window.addEventListener("gamepadconnected", () => {
  if (gamepadPolling) return;
  gamepadPolling = true;
  requestAnimationFrame(pollGamepads);
});
