import { onBeforeUnmount, onMounted, ref, shallowReactive, watch, type Ref } from "vue";
import { userId } from "./store";

export function useListView<T extends Record<string, string | number>>(
  name: string, defaults: T, ready?: Ref<boolean>, scope = "",
) {
  const key = "codelab-" + name + ":" + userId();
  const view = shallowReactive(defaults);
  const table = ref<HTMLElement>();
  let top = 0, innerTop = 0;
  try {
    const cached = JSON.parse(sessionStorage.getItem(key) || "null");
    if ((cached?.scope ?? cached?.search) === scope) {
      for (const field of Object.keys(defaults) as (keyof T)[])
        if (typeof cached[field] === typeof defaults[field]) view[field] = cached[field];
      if (Number.isFinite(cached.top)) top = cached.top;
      if (Number.isFinite(cached.innerTop)) innerTop = cached.innerTop;
    }
  } catch { /* Ignore invalid or unavailable session data. */ }

  function remember() {
    if (ready && !ready.value) return;
    try {
      sessionStorage.setItem(key, JSON.stringify({
        ...view, scope, top: window.scrollY, innerTop: table.value?.scrollTop,
      }));
    } catch { /* Storage may be disabled. */ }
  }
  function restore() {
    window.scrollTo(0, top);
    if (table.value) table.value.scrollTop = innerTop;
  }
  onMounted(() => {
    if (ready && !ready.value) {
      window.scrollTo(0, 0);
      watch(ready, restore, { flush: "post", once: true });
    } else restore();
    window.addEventListener("pagehide", remember);
  });
  onBeforeUnmount(() => {
    remember();
    window.removeEventListener("pagehide", remember);
  });
  return { view, table };
}
