<script setup lang="ts">
const skills = defineModel<string[]>({ required: true });
</script>

<template>
  <el-select
    v-model="skills"
    multiple
    filterable
    allow-create
    default-first-option
    :multiple-limit="5"
    placeholder="最多选择 5 个标签"
  >
    <el-option
      v-for="skill in [
        'Vue',
        'React',
        'TypeScript',
        'Python',
        'Java',
        'Node.js',
        '软件测试',
        '工程设计',
      ]"
      :key="skill"
      :value="skill" />
  </el-select>
</template>
