<script setup lang="ts">
defineProps<{ name: string }>();
</script>

<template>
  <svg class="nav-symbol" viewBox="0 0 32 32" fill="none" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <g v-if="name === 'home'">
      <path fill="var(--house, #4b76f6)" d="M5 13 16 4l11 9v12a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3Z" />
      <path stroke="var(--roof, #2e55cf)" stroke-width="3" d="m3 14 11-9a3 3 0 0 1 4 0l11 9" />
      <path fill="var(--door, #dceaff)" d="M13 28v-7a3 3 0 0 1 6 0v7Z" />
    </g>
    <g v-else-if="name === 'book'">
      <path fill="#315ce2" d="M2 8q7-2 14 2 7-4 14-2v18q-8-1-14 2-6-3-14-2Z" />
      <path fill="#99bdff" d="M5 4q7 0 11 4v17q-5-4-11-3Z" />
      <path fill="#5c8aff" d="M27 4q-7 0-11 4v17q5-4 11-3Z" />
      <path stroke="white" stroke-width="1.8" d="m8 10 5 1.6m-5 3 4 1.2" />
    </g>
    <g v-else-if="name === 'calendar'">
      <rect x="3" y="6" width="26" height="23" rx="5" fill="#ffd6cd" />
      <path fill="#fa7b68" d="M3 10a5 5 0 0 1 5-5h16a5 5 0 0 1 5 5v3H3Z" />
      <path stroke="#cb4c48" stroke-width="2.8" d="M10 4v4m12-4v4m-11 12 3.5 3.5 6.5-7" />
    </g>
    <g v-else-if="name === 'chart'">
      <rect x="3" y="16" width="7" height="12" rx="2.5" fill="#8ae0d5" />
      <rect x="12.5" y="10" width="7" height="18" rx="2.5" fill="#39bfb2" />
      <rect x="22" y="4" width="7" height="24" rx="2.5" fill="#149b94" />
    </g>
    <g v-else-if="name === 'trophy'">
      <path stroke="#ee9435" stroke-width="2.8" d="M9 8H3q0 10 9 10m11-10h6q0 10-9 10m-4 2v6" />
      <path fill="#ffbd45" d="M7 4h18v5q0 13-9 13T7 9Z" />
      <path fill="#fff4c9" d="m16 7 1.7 3.3 3.6.5-2.6 2.5.6 3.7-3.3-1.7-3.3 1.7.6-3.7-2.6-2.5 3.6-.5Z" />
      <rect x="9" y="25" width="14" height="4" rx="2" fill="#e99536" />
    </g>
    <g v-else-if="name === 'users'">
      <path fill="#b29bfa" d="M14 24a8 8 0 0 1 16 0q0 3-8 3t-8-3Z" />
      <circle cx="22" cy="10" r="5" fill="#b29bfa" />
      <path fill="#7960dc" d="M2 25a9 9 0 0 1 18 0q0 3-9 3t-9-3Z" />
      <circle cx="11" cy="9" r="6" fill="#8465ee" />
    </g>
    <g v-else-if="name === 'folder'">
      <path fill="#ee9947" d="M2 8q0-3 3-3h7l4 4h10q3 0 3 3v12H2Z" />
      <rect x="5" y="11" width="21" height="9" rx="1" fill="#fff6df" />
      <path fill="#ffc458" d="M3 14h26q2 0 1.5 2L29 24q-.5 3-4 3H6q-3 0-3.5-3L1 16q0-2 2-2Z" />
    </g>
    <g v-else-if="name === 'code'">
      <rect x="2" y="5" width="28" height="22" rx="5" fill="#4374df" />
      <path fill="#8db3ff" d="M2 11v-1a5 5 0 0 1 5-5h18a5 5 0 0 1 5 5v1Z" />
      <path stroke="white" stroke-width="2.4" d="m9 15 4 3.5L9 22" />
      <path stroke="#89ffdb" stroke-width="2.4" d="M16 22h6" />
    </g>
    <g v-else-if="name === 'key'">
      <path stroke="#54b9c5" stroke-width="5" d="M18 14 5 27m3-3 3 3m1-7 3 3" />
      <circle cx="21" cy="11" r="9" fill="#2498ae" />
      <circle cx="23" cy="9" r="3" fill="white" />
    </g>
    <g v-else-if="name === 'list'">
      <rect x="5" y="4" width="22" height="25" rx="4" fill="#75a1ff" />
      <rect x="11" y="2" width="10" height="6" rx="2" fill="#365fce" />
      <path stroke="white" stroke-width="2.6" d="M11 14h10m-10 6h6" />
    </g>
    <g v-else-if="name === 'activity'">
      <path fill="#def2ef" d="M4 17h4l5-13 6 23 5-13 4 3v11H4Z" />
      <path stroke="#2bab97" stroke-width="3.4" d="M2 17h6l5-13 6 23 5-13 2 3h4" />
    </g>
    <g v-else-if="name === 'graduation'">
      <path fill="#574fb9" d="M7 13v10q9 7 18 0V13Z" />
      <path fill="#9181ea" d="m0 11 16-8 16 8-16 8Z" />
      <path stroke="#f9ac3d" stroke-width="2.3" d="m16 11 12 5v6" />
    </g>
    <g v-else-if="name === 'shield'">
      <path fill="#5387e9" d="M4 7 16 2l12 5v6q0 11-12 17Q4 24 4 13Z" />
      <path fill="#335ace" d="m16 2 12 5v6q0 11-12 17Z" />
      <path stroke="white" stroke-width="2.8" d="m11 15 4 4 6-7" />
    </g>
    <g v-else-if="name === 'ai'">
      <path fill="#8265e9" d="M13 4q2 11 12 13-10 2-12 13Q11 19 1 17 11 15 13 4Z" />
      <path fill="#548cf4" d="M25 0q1 6 7 7-6 1-7 7-1-6-7-7 6-1 7-7Z" />
    </g>
  </svg>
</template>
