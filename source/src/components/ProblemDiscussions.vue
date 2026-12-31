<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { MessageCircle } from "lucide-vue-next";
import { isMock, request } from "../services/api";
import { boardLink } from "../services/discussions";

const props = defineProps<{ problem: string; exam?: string; newWindow?: boolean }>();
const rooms = ref<{ id: string; name: string; count: number }[]>([]);
function activateRoom(event: Event) {
  // Element Plus handles Enter and Space on the menu item, outside the link.
  if (event.type === "keydown" || event.target === event.currentTarget)
    (event.currentTarget as HTMLElement).querySelector("a")?.click();
}
let version = 0;
async function load() {
  const { problem, exam } = props;
  const current = ++version;
  if (isMock || !problem) return;
  const path = "/problems/" + encodeURIComponent(problem) + "/discussions";
  try {
    const result = await request<typeof rooms.value>("GET", path + (exam ? "?exam=" + encodeURIComponent(exam) : ""));
    if (current === version) rooms.value = result;
  } catch {
    if (current === version) rooms.value = [];
  }
}
watch(() => [props.problem, props.exam], () => {
  rooms.value = [];
  void load();
}, { immediate: true });
onMounted(() => window.addEventListener("focus", load));
onBeforeUnmount(() => window.removeEventListener("focus", load));
</script>

<template>
  <RouterLink v-if="rooms.length === 1" class="text-link problem-discussion"
    :to="boardLink(rooms[0].id, problem, exam)" :target="newWindow ? '_blank' : undefined" rel="noopener">
    <MessageCircle :size="16" />本班讨论 · {{ rooms[0].count }}
  </RouterLink>
  <el-dropdown v-else-if="rooms.length > 1" trigger="click" :max-height="280">
    <button class="text-link problem-discussion"><MessageCircle :size="16" />本班讨论 · 选择班级</button>
    <template #dropdown>
      <el-dropdown-menu>
        <el-dropdown-item v-for="room in rooms" :key="room.id" @click="activateRoom">
          <RouterLink class="room-link" :to="boardLink(room.id, problem, exam)" :target="newWindow ? '_blank' : undefined" rel="noopener">
            <span>{{ room.name }}</span><span>· {{ room.count }}</span>
          </RouterLink>
        </el-dropdown-item>
      </el-dropdown-menu>
    </template>
  </el-dropdown>
</template>

<style scoped>
.text-link.problem-discussion {
  display: inline-flex; min-height: 34px; padding: 5px 11px; margin-block: 6px 10px;
  border: 1px solid #dce6ff; background: #f4f7ff; color: #2c52c1; border-radius: 9px; font-size: 13px;
}
.text-link.problem-discussion:hover { background: #e9f0ff; border-color: #b8ceff; text-decoration: none; }
.room-link {
  display: flex; align-items: center; justify-content: space-between; gap: 12px;
  width: 100%; max-width: min(300px, 74vw); min-height: 32px; white-space: normal; overflow-wrap: anywhere;
}
.room-link span:last-child { white-space: nowrap; color: var(--secondary); }
</style>
