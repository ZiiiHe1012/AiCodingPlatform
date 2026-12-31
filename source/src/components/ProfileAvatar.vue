<script setup lang="ts">
import { computed, ref } from "vue";
const props = defineProps<{ name: string; avatar?: string; size?: number }>();
const failed = ref("");
const photo = computed(() => props.avatar?.startsWith("/api/v1/users/me/avatar?v=")
  || props.avatar?.startsWith("data:image/png;base64,"));
</script>
<template>
  <span
    class="personal-avatar"
    :class="!photo && 'avatar-' + (avatar || 'blue')"
    :style="{
      width: (size || 48) + 'px',
      height: (size || 48) + 'px',
      fontSize: (size || 48) * 0.37 + 'px',
    }"
    :aria-label="name + '的头像'"
  >
    <img v-if="photo && avatar !== failed" :src="avatar" alt="" width="100%" height="100%" @error="failed = avatar || ''" />
    <template v-else>
      <svg viewBox="0 0 100 100" aria-hidden="true">
        <circle cx="77" cy="20" r="22" fill="currentColor" opacity=".1" />
        <path d="M0 85L38 47L100 100H0Z" fill="currentColor" opacity=".1" />
        <circle cx="18" cy="22" r="6" fill="currentColor" opacity=".18" />
      </svg>
      <b>{{ name.slice(0, 1).toUpperCase() }}</b>
    </template>
  </span>
</template>
