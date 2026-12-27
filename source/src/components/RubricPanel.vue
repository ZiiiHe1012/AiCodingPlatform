<script setup lang="ts">
import { ref, onMounted } from "vue";
import { dimensionNames } from "../domain";
import { request, isMock } from "../services/api";

defineProps<{ weights: number[]; verified?: boolean }>();
interface Rubric {
  version: string;
  levels: Record<string, string>;
  criteria: Record<string, Record<string, { name: string; weight: number; partial: string; full: string }>>;
}
const rubric = ref<Rubric>();
const error = ref("");
onMounted(async () => {
  if (isMock) return;
  try {
    rubric.value = await request<Rubric>("GET", "/grading/rubric");
  } catch (e) {
    error.value = (e as Error).message;
  }
});
</script>

<template>
  <div class="statement-body">
    <h2>六维评分量规</h2>
    <p v-if="error" class="danger">{{ error }}</p>
    <p v-if="verified">D1 看故障修复（F2P），D2 看原有功能回归（P2P）。分别按用例通过率计分。</p>
    <p v-else>D1、D2 分别按组等权计分。组内测试全部通过，该组才得分。</p>
    <template v-for="(name, i) in dimensionNames" :key="name">
      <div class="rubric-row"><span>D{{ i + 1 }} {{ name }}</span><b>{{ weights[i] }}%</b></div>
      <p v-if="i === 0">核对核心功能与预期结果。</p>
      <p v-else-if="i === 1">核对边界、异常与回归行为。</p>
      <template v-else-if="rubric">
        <p v-if="i === 4">看你新增或修改的测试，不按用例数量给分。</p>
        <p v-if="i === 5">看验证说明和作答文档，未使用 AI 不扣分。</p>
        <details v-for="(item, key) in rubric.criteria['D' + (i + 1)]" :key="key">
          <summary>{{ item.name }} · {{ item.weight }}%</summary>
          <p>50 分：{{ item.partial }}</p>
          <p>100 分：{{ item.full }}</p>
        </details>
      </template>
    </template>
    <details v-if="rubric">
      <summary>判据档位 · {{ rubric.version }}</summary>
      <p v-for="(label, value) in rubric.levels" :key="value">{{ value }} 分：{{ label }}</p>
    </details>
  </div>
</template>

<style scoped>
details, p { font-size: 12px; margin: 8px 0; line-height: 1.6; }
summary { cursor: pointer; color: #2454a6; }
details p { margin-left: 1em; }
</style>
