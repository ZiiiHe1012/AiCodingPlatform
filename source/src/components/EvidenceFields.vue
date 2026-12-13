<script setup lang="ts">
import { computed } from "vue";

const props = defineProps<{ modelValue: string; disabled: boolean }>();
const emit = defineEmits<{ "update:modelValue": [value: string] }>();
const fields = [
  ["独立诊断", "给出最小反例、关键代码位置与实际观察。"],
  ["方案取舍", "列出两个候选方案，说明你保留和放弃各方案的理由。"],
  ["验证证据", "写出新增用例、所用命令、修复前后的实际输出。"],
];
const answers = computed(() => {
  const parts = props.modelValue.split(/^## (独立诊断|方案取舍|验证证据)[ \t]*\r?$/m);
  const result: Record<string, string> = {};
  for (let i = 1; i < parts.length; i += 2) {
    let value = parts[i + 1].replace(/^\n/, "");
    if (i + 2 < parts.length) value = value.replace(/\n\n$/, "");
    result[parts[i]] = value;
  }
  if (parts[0].trim()) result["独立诊断"] = [parts[0].trim(), result["独立诊断"]].filter(Boolean).join("\n");
  return result;
});
function update(label: string, value: string) {
  const next = { ...answers.value, [label]: value };
  emit("update:modelValue", fields.map(([name]) => "## " + name + "\n" + (next[name] || "")).join("\n\n"));
}
</script>
<template>
  <div class="evidence-fields">
    <label v-for="[label, hint] in fields" :key="label">
      {{ label }}
      <el-input type="textarea" :aria-label="label" :placeholder="hint" :rows="2" :disabled="disabled"
        :model-value="answers[label] || ''" @update:model-value="update(label, $event)" />
    </label>
    <small>每项至少填写 12 个非空白字符。请保留可复查的代码位置和测试输出。</small>
  </div>
</template>
<style scoped>
.evidence-fields { display: grid; gap: 8px; }
.evidence-fields label { display: grid; gap: 3px; }
</style>
