<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from "vue";
import { MessageCircle } from "lucide-vue-next";
import { isMock, request } from "../services/api";
import { boardLink } from "../services/discussions";

const props = defineProps<{ problem: string; exam?: string; newWindow?: boolean }>();
const rooms = ref<{ id: string; name: string; count: number }[]>([]);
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
  <el-dropdown v-else-if="rooms.length > 1" trigger="click">
    <button class="text-link problem-discussion"><MessageCircle :size="16" />本班讨论 · 选择班级</button>
    <template #dropdown>
      <el-dropdown-menu>
        <el-dropdown-item v-for="room in rooms" :key="room.id">
          <RouterLink :to="boardLink(room.id, problem, exam)" :target="newWindow ? '_blank' : undefined" rel="noopener">
            {{ room.name }} · {{ room.count }}
          </RouterLink>
        </el-dropdown-item>
      </el-dropdown-menu>
    </template>
  </el-dropdown>
</template>

<style scoped>
.problem-discussion { font-size: 13px; min-height: 32px; }
</style>
