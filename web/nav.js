// Controller/keyboard navigation. Arrow keys move focus spatially. In the app, Controller.java turns the d-pad and A into key presses
// and calls DWMG_onController for the other buttons; in a browser everything comes from the Gamepad API.
const GAMEPAD_BUTTONS = { activate: 0, back: 1, toggleUnverified: 2, focusSearch: 3, previousTab: 4, nextTab: 5 };
const FOCUSABLE_SELECTOR = ".card, header input, header select, header button, #hero button, #dualHint button, #suggestions a, #panel button, #panel input, #panel select, #panel a, #panel .help";
const GAMEPAD_ARROWS = { ArrowUp: 12, ArrowDown: 13, ArrowLeft: 14, ArrowRight: 15 };
const STICK_PRESS = 0.5;
const STICK_RELEASE = 0.35; // lower, so a stick resting near the edge or on a diagonal does not flicker
const REPEAT_DELAY_MS = 400;
const REPEAT_INTERVAL_MS = 120;
const ARROW_DIRECTIONS = { ArrowUp: "up", ArrowDown: "down", ArrowLeft: "left", ArrowRight: "right" };
const ACTIVATION_DEBOUNCE_MS = 250;
const CROSS_AXIS_WEIGHT = 3;
const PANEL_MARGIN = 16;

let lastActivationTime = 0;
let returnFocusHref = null;
let gamepadPolling = false;
let previousPressed = [];
let nextRepeatTime = 0;
let stickArrow = null;
let typingInSearch = false;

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
  if (node.id === "search") {
    window.scrollTo(0, 0);
    return;
  }
  node.scrollIntoView({ block: "nearest", inline: "nearest" });
  if (node.closest("#panel")) clearOfPanelEdge(node);
  else if (!node.closest("#header")) clearOfBars(node);
}

function clearOfPanelEdge(node) {
  const panel = document.getElementById("panel");
  const box = node.getBoundingClientRect();
  const edges = panel.getBoundingClientRect();
  if (box.bottom > edges.bottom - PANEL_MARGIN) panel.scrollBy(0, box.bottom - edges.bottom + PANEL_MARGIN);
  else if (box.top < edges.top + PANEL_MARGIN) panel.scrollBy(0, box.top - edges.top - PANEL_MARGIN);
}

// Keeps a focused card out from behind the fixed header and the button hints. The Thor's WebView ignores scroll-margin, so this is done by hand.
function clearOfBars(node) {
  const controls = document.getElementById("controls");
  const box = node.getBoundingClientRect();
  const topLimit = compactHeight + 6;
  const bottomLimit = (controls.hidden ? window.innerHeight : controls.getBoundingClientRect().top) - 2;
  if (box.top < topLimit) window.scrollBy(0, box.top - topLimit);
  else if (box.bottom > bottomLimit) window.scrollBy(0, Math.min(box.bottom - bottomLimit, box.top - topLimit));
  if (isLanding() && window.scrollY <= compactAt()) window.scrollTo(0, compactAt() + 1);
}

function focusFirstResult() {
  if (!document.body.classList.contains("nav-active")) return;
  const panel = document.getElementById("panel");
  const first = panel.hidden ? document.querySelector(isLanding() ? "#search" : "#results .card") : panel.querySelector(".repo-name");
  if (first) focusNode(first);
}

// The header floats over the results, so distance alone would jump into it from the middle of the list, or to a card hidden behind it.
function reachable(candidates, current, direction) {
  const header = document.getElementById("header");
  const row = current.closest(".hero-scroll, #filters");
  if (row && (direction === "left" || direction === "right")) return candidates.filter((candidate) => row.contains(candidate));
  if (direction === "up" && current.closest("#pills")) return candidates.filter((candidate) => candidate.id === "search" || candidate.closest("#pills"));
  const headerBottom = header.getBoundingClientRect().bottom;
  if (header.contains(current)) return candidates.filter((candidate) => header.contains(candidate) || (direction === "down" && boxCenter(candidate).y > headerBottom));
  const top = current.getBoundingClientRect().top;
  const inPage = candidates.filter((candidate) => !header.contains(candidate));
  const isFirstRow = !inPage.some((candidate) => candidate.getBoundingClientRect().bottom <= top + 1);
  return direction === "up" && isFirstRow ? candidates : inPage;
}

function moveFocus(direction) {
  const candidates = focusCandidates();
  const current = candidates.includes(document.activeElement) ? document.activeElement : null;
  if (!current) {
    const firstCard = candidates.find((candidate) => candidate.matches(".card"));
    if (candidates.length) focusNode(firstCard || candidates[0]);
    return;
  }
  const origin = boxCenter(current);
  let best = null;
  let bestScore = Infinity;
  reachable(candidates, current, direction).forEach((candidate) => {
    if (candidate === current) return;
    const target = boxCenter(candidate);
    const vertical = direction === "up" || direction === "down";
    if (vertical && candidate.closest("#dualHint, .hero-row, .setting, .suggest-link, .facts, header:not(.compact) #search")) target.x = origin.x; // these rows span the page: up/down must not skip them, and lands on their first button
    const score = directionScore(origin, target, direction);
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
  if (!typingInSearch) return true;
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
  if (isTextInput(focused)) {
    if (typingInSearch) leaveTextInput();
    else typingInSearch = true;
  } else focused.click();
}

function leaveTextInput() {
  typingInSearch = false;
  document.activeElement.blur();
  const showButton = document.querySelector("#dualHint button");
  if (showButton && !document.querySelector("#results .card")) focusNode(showButton);
  else moveFocus("down");
  if (!isLanding()) window.scrollTo(0, 0); // keep the "hidden" line above the results in view
}

function goBack() {
  const panel = document.getElementById("panel");
  if (!panel.hidden) {
    window.location.hash = "";
  } else if (isTextInput(document.activeElement)) {
    if (document.activeElement.value.trim()) leaveTextInput();
    else typingInSearch = false; // nothing to look through: stay on the landing page
  } else if (document.getElementById("search").value.trim()) {
    clearSearch();
  } else if (document.activeElement.matches(".card")) {
    focusNode(document.querySelector("#pills button") || document.getElementById("search"));
  }
}

function clearSearch() {
  document.getElementById("search").value = "";
  document.getElementById("platform").value = "";
  render();
  focusNode(document.getElementById("search")); // also scrolls to the top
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
  typingInSearch = true;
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
  if (event.key === "Enter" && target.type === "checkbox") { // browsers only toggle checkboxes with Space
    event.preventDefault();
    activateFocused();
    return;
  }
  if (event.key === "Enter" || event.key === " ") lastActivationTime = Date.now();
  if (event.key === "Escape" || (event.key === "Backspace" && !isTextInput(target))) {
    event.preventDefault();
    goBack();
    return;
  }
  if (isTextInput(target)) {
    if (event.key === "Enter") {
      event.preventDefault(); // or the same press also clicks whatever gets focus next
      if (typingInSearch) goBack();
      else typingInSearch = true;
    } else if (event.key.length === 1) typingInSearch = true;
    return;
  }
  if (event.key === "[") switchTab(-1);
  else if (event.key === "]") switchTab(1);
  else if (event.key === "/") { event.preventDefault(); focusSearch(); }
  else if (event.key === "u") toggleUnverified();
});

document.addEventListener("pointerdown", (event) => {
  document.body.classList.remove("nav-active");
  if (isTextInput(event.target)) typingInSearch = true;
});

// The on-screen keyboard often sends no usable key events, only text.
document.addEventListener("input", (event) => {
  if (isTextInput(event.target)) typingInSearch = true;
});

document.addEventListener("focusout", (event) => {
  if (isTextInput(event.target)) typingInSearch = false;
});

document.addEventListener("click", (event) => {
  const panel = document.getElementById("panel");
  if (panel.hidden || !event.target.isConnected || panel.contains(event.target) || event.target.closest(".card, #settingsButton")) return;
  window.location.hash = "";
});

document.addEventListener("click", (event) => {
  const card = event.target.closest("a.card");
  if (card) returnFocusHref = card.getAttribute("href");
}, true);

window.addEventListener("hashchange", () => {
  const panel = document.getElementById("panel");
  if (!panel.hidden) {
    if (document.activeElement && document.activeElement.matches(".card")) returnFocusHref = document.activeElement.getAttribute("href");
    if (document.body.classList.contains("nav-active")) {
      const first = panel.querySelector(".repo-name") || panel.querySelector("button");
      if (first) setTimeout(() => focusNode(first), 50);
    }
    return;
  }
  if (returnFocusHref) {
    const card = document.querySelector('a.card[href="' + returnFocusHref + '"]');
    if (card && document.body.classList.contains("nav-active")) setTimeout(() => focusNode(card), 50);
    returnFocusHref = null;
  }
});

let controllerPresent = false;

// The page only sees a controller after its first button press; the app can tell right away.
function detectController() {
  controllerPresent = Boolean(deviceBridge && deviceBridge.hasController()) || [...navigator.getGamepads()].some(Boolean);
  document.body.classList.toggle("has-controls", controllerPresent);
  updateControls();
}

function controlHints() {
  const focused = document.activeElement;
  if (!document.getElementById("panel").hidden) return [["A", "Select"], ["B", "Close"]];
  if (typingInSearch) return [["B", "Done"]];
  const hints = [["A", focused.id === "search" ? "Type" : "Select"]];
  if (focused.id !== "search" && document.getElementById("search").value.trim()) hints.push(["B", "Clear search"]);
  else if (focused.matches(".card")) hints.push(["B", document.querySelector("#pills button") ? "Platforms and series" : "Back to search"]);
  if (activeView === "search") hints.push(["X", (document.getElementById("unverified").checked ? "Hide" : "Show") + " unverified"]);
  if (focused.id !== "search") hints.push(["Y", "Search"]);
  if (!document.getElementById("tabs").hidden) hints.push(["L1 R1", activeView === "search" ? "Installed" : "All games"]);
  return hints;
}

function updateControls() {
  const bar = document.getElementById("controls");
  bar.hidden = !controllerPresent;
  if (!controllerPresent) return;
  bar.replaceChildren(...controlHints().map(([button, action]) => {
    const hint = element("span");
    hint.append(...button.split(" ").map((name) => element("b", "", name)), action);
    return hint;
  }));
}

const GAMEPAD_ACTIONS = {
  activate: activateFocused, back: goBack, toggleUnverified, focusSearch,
  previousTab: () => switchTab(-1), nextTab: () => switchTab(1),
};

function runControllerAction(action) {
  markNavigationActive();
  GAMEPAD_ACTIONS[action]();
  updateControls();
}

window.DWMG_onController = runControllerAction;

function pollArrows(pressed) {
  const now = Date.now();
  Object.entries(GAMEPAD_ARROWS).forEach(([key, index]) => {
    if (!pressed[index] || (previousPressed[index] && now < nextRepeatTime)) return;
    nextRepeatTime = now + (previousPressed[index] ? REPEAT_INTERVAL_MS : REPEAT_DELAY_MS);
    markNavigationActive();
    if (shouldNavigate(document.activeElement, key)) moveFocus(ARROW_DIRECTIONS[key]);
    updateControls();
  });
}

function nextStickArrow([stickX = 0, stickY = 0] = []) {
  if (!document.hasFocus()) return null;
  const push = { ArrowUp: -stickY, ArrowDown: stickY, ArrowLeft: -stickX, ArrowRight: stickX };
  if (push[stickArrow] > STICK_RELEASE) return stickArrow;
  const strongest = Object.keys(push).reduce((best, key) => (push[key] > push[best] ? key : best));
  return push[strongest] >= STICK_PRESS ? strongest : null;
}

function pollGamepads() {
  const gamepad = [...navigator.getGamepads()].find(Boolean);
  if (gamepad) {
    const pressed = gamepad.buttons.map((button) => button.pressed);
    Object.entries(GAMEPAD_BUTTONS).forEach(([action, index]) => {
      if (pressed[index] && !previousPressed[index]) runControllerAction(action);
    });
    stickArrow = nextStickArrow(gamepad.axes);
    const dpadPressed = Object.values(GAMEPAD_ARROWS).some((index) => pressed[index]);
    if (stickArrow && !dpadPressed) pressed[GAMEPAD_ARROWS[stickArrow]] = true;
    pollArrows(pressed);
    previousPressed = pressed;
  }
  requestAnimationFrame(pollGamepads);
}

["focusin", "focusout", "keyup", "input", "change"].forEach((type) => document.addEventListener(type, updateControls));
window.addEventListener("hashchange", updateControls);
window.addEventListener("gamepaddisconnected", detectController);
window.addEventListener("gamepadconnected", () => {
  detectController();
  if (gamepadPolling || deviceBridge) return; // the app sends its own controller input
  gamepadPolling = true;
  requestAnimationFrame(pollGamepads);
});

document.getElementById("search").focus({ preventScroll: true });
detectController();
