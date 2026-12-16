import { onBeforeUnmount, shallowRef } from "vue";
import css from "./sandbox-windows.css?inline";

export function useToolWindow(title: string, onClose: () => void) {
  const target = shallowRef<HTMLElement | null>(null);
  let popup: Window | null = null;
  let fallback: HTMLDialogElement | null = null;
  let fallbackHost: Window | null = null;
  let timer: number | undefined;

  function close() {
    if (!target.value) return;
    target.value = null;
    window.clearInterval(timer);
    const closing = popup;
    popup = null;
    if (closing && !closing.closed) {
      closing.removeEventListener("pagehide", close);
      closing.close();
    }
    fallbackHost?.removeEventListener("pagehide", close);
    fallbackHost = null;
    fallback?.remove();
    fallback = null;
    onClose();
  }

  function open(source: Window = window) {
    if (popup?.closed || (fallback && !fallback.isConnected)) close();
    if (target.value) {
      popup?.focus();
      return;
    }
    const { availWidth, availHeight } = source.screen;
    const width = Math.round(availWidth * .96), height = Math.round(availHeight * .9);
    try {
      popup = source.open("", "_blank", `popup=yes,resizable=yes,scrollbars=yes,width=${width},height=${height}`);
    } catch {
      popup = null;
    }
    const doc = popup?.document ?? source.document;
    if (!doc.querySelector("style[data-exam-window]")) {
      const style = doc.createElement("style");
      style.dataset.examWindow = "";
      style.textContent = css;
      doc.head.append(style);
    }
    if (popup) {
      popup.opener = null;
      doc.title = title;
      doc.documentElement.lang = "zh-CN";
      doc.body.style.margin = "0";
      target.value = doc.body;
      popup.addEventListener("pagehide", close, { once: true });
      // Some browsers omit pagehide when a script-opened window is closed.
      timer = window.setInterval(() => { if (popup?.closed) close(); }, 400);
      popup.focus();
    } else {
      fallbackHost = source !== window ? source : null;
      fallbackHost?.addEventListener("pagehide", close, { once: true });
      fallback = doc.createElement("dialog");
      fallback.className = "exam-window-fallback";
      fallback.setAttribute("aria-label", title);
      doc.body.append(fallback);
      fallback.addEventListener("close", close, { once: true });
      fallback.showModal();
      target.value = fallback;
    }
  }
  window.addEventListener("pagehide", close);
  onBeforeUnmount(() => {
    window.removeEventListener("pagehide", close);
    close();
  });
  return { target, open, close };
}
