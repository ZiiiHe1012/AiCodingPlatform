<script setup lang="ts">
defineProps<{ name: string }>();
</script>

<template>
  <svg class="nav-symbol" :class="'symbol-' + name" viewBox="0 0 32 32" fill="none" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
    <g v-if="name === 'home'">
      <path fill="var(--mid)" d="M5 13 16 4l11 9v12a3 3 0 0 1-3 3H8a3 3 0 0 1-3-3Z" />
      <path stroke="var(--edge)" stroke-width="3" d="m3 14 11-9a3 3 0 0 1 4 0l11 9" />
      <path fill="var(--accent)" d="M13 28v-7a3 3 0 0 1 6 0v7Z" />
    </g>
    <g v-else-if="name === 'book'">
      <path fill="var(--edge)" d="M2 8q7-2 14 2 7-4 14-2v18q-8-1-14 2-6-3-14-2Z" />
      <path fill="var(--pale)" d="M5 4q7 0 11 4v17q-5-4-11-3Z" />
      <path fill="var(--mid)" d="M27 4q-7 0-11 4v17q5-4 11-3Z" />
      <path stroke="white" stroke-width="1.8" d="m8 10 5 1.6m-5 3 4 1.2" />
    </g>
    <g v-else-if="name === 'calendar'">
      <rect x="3" y="6" width="26" height="23" rx="5" fill="var(--pale)" />
      <path fill="var(--mid)" d="M3 10a5 5 0 0 1 5-5h16a5 5 0 0 1 5 5v3H3Z" />
      <path stroke="var(--edge)" stroke-width="2.8" d="M10 4v4m12-4v4m-11 12 3.5 3.5 6.5-7" />
    </g>
    <g v-else-if="name === 'chart'">
      <rect x="3" y="16" width="7" height="12" rx="2.5" fill="var(--pale)" />
      <rect x="12.5" y="10" width="7" height="18" rx="2.5" fill="var(--mid)" />
      <rect x="22" y="4" width="7" height="24" rx="2.5" fill="var(--edge)" />
    </g>
    <g v-else-if="name === 'trophy'">
      <path stroke="var(--edge)" stroke-width="2.8" d="M9 8H3q0 10 9 10m11-10h6q0 10-9 10m-4 2v6" />
      <path fill="var(--mid)" d="M7 4h18v5q0 13-9 13T7 9Z" />
      <path fill="var(--accent)" d="m16 7 1.7 3.3 3.6.5-2.6 2.5.6 3.7-3.3-1.7-3.3 1.7.6-3.7-2.6-2.5 3.6-.5Z" />
      <rect x="9" y="25" width="14" height="4" rx="2" fill="var(--edge)" />
    </g>
    <g v-else-if="name === 'users'">
      <path fill="var(--mid)" d="M14 24a8 8 0 0 1 16 0q0 3-8 3t-8-3Z" />
      <circle cx="22" cy="10" r="5" fill="var(--mid)" />
      <path fill="var(--edge)" d="M2 25a9 9 0 0 1 18 0q0 3-9 3t-9-3Z" />
      <circle cx="11" cy="9" r="6" fill="var(--edge)" />
    </g>
    <g v-else-if="name === 'folder'">
      <path fill="var(--edge)" d="M2 8q0-3 3-3h7l4 4h10q3 0 3 3v12H2Z" />
      <rect x="5" y="11" width="21" height="9" rx="1" fill="var(--accent)" />
      <path fill="var(--mid)" d="M3 14h26q2 0 1.5 2L29 24q-.5 3-4 3H6q-3 0-3.5-3L1 16q0-2 2-2Z" />
    </g>
    <g v-else-if="name === 'code'">
      <rect x="2" y="5" width="28" height="22" rx="5" fill="var(--edge)" />
      <path fill="var(--pale)" d="M2 11v-1a5 5 0 0 1 5-5h18a5 5 0 0 1 5 5v1Z" />
      <path stroke="white" stroke-width="2.4" d="m9 15 4 3.5L9 22" />
      <path stroke="var(--accent)" stroke-width="2.4" d="M16 22h6" />
    </g>
    <g v-else-if="name === 'key'">
      <path stroke="var(--mid)" stroke-width="5" d="M18 14 5 27m3-3 3 3m1-7 3 3" />
      <circle cx="21" cy="11" r="9" fill="var(--edge)" />
      <circle cx="23" cy="9" r="3" fill="white" />
    </g>
    <g v-else-if="name === 'list'">
      <rect x="5" y="4" width="22" height="25" rx="4" fill="var(--mid)" />
      <rect x="11" y="2" width="10" height="6" rx="2" fill="var(--edge)" />
      <path stroke="white" stroke-width="2.6" d="M11 14h10m-10 6h6" />
    </g>
    <g v-else-if="name === 'activity'">
      <path fill="var(--pale)" d="M4 17h4l5-13 6 23 5-13 4 3v11H4Z" />
      <path stroke="var(--edge)" stroke-width="3.4" d="M2 17h6l5-13 6 23 5-13 2 3h4" />
    </g>
    <g v-else-if="name === 'graduation'">
      <path fill="var(--edge)" d="M7 13v10q9 7 18 0V13Z" />
      <path fill="var(--mid)" d="m0 11 16-8 16 8-16 8Z" />
      <path stroke="var(--accent)" stroke-width="2.3" d="m16 11 12 5v6" />
    </g>
    <g v-else-if="name === 'shield'">
      <path fill="var(--mid)" d="M4 7 16 2l12 5v6q0 11-12 17Q4 24 4 13Z" />
      <path fill="var(--edge)" d="m16 2 12 5v6q0 11-12 17Z" />
      <path stroke="white" stroke-width="2.8" d="m11 15 4 4 6-7" />
    </g>
    <g v-else-if="name === 'ai'">
      <path fill="var(--mid)" d="M16 2 28 9v14l-12 7-12-7V9Z" />
      <path fill="var(--edge)" d="M4 9l12 7 12-7v14l-12 7-12-7Z" />
      <path stroke="white" stroke-width="2.7" d="m11 11 5 5-5 5" />
      <path stroke="var(--accent)" stroke-width="2.7" d="M18 21h5" />
    </g>
  </svg>
</template>

<style scoped>
.nav-symbol {
  --edge: #2856d9;
  --mid: #5486ff;
  --pale: #a1c5ff;
  --accent: #82ffe1;
}
:global(.sidebar a:not(.selected, :hover, :focus-visible) .nav-symbol) {
  --edge: #59729e;
  --mid: #8399bd;
  --pale: #b7c6df;
  --accent: #e6efff;
}
.nav-symbol > g > * {
  transform-box: fill-box;
  transform-origin: center;
  transition: fill .18s, stroke .18s, transform .18s var(--ease-out);
}
.symbol-book path:nth-child(3) { transform-origin: left; }
.symbol-calendar rect { transform-origin: top; }
.symbol-chart rect { transform-origin: bottom; }
a:is(:hover, :focus-visible) .symbol-book path:nth-child(3) { transform: skewY(12deg) scaleX(.72); }
a:is(:hover, :focus-visible) .symbol-calendar rect { transform: scaleY(.9) skewX(-4deg); }
a:is(:hover, :focus-visible) .symbol-chart rect:first-child { transform: scaleY(1.45); }
a:is(:hover, :focus-visible) .symbol-chart rect:nth-child(2) { transform: scaleY(1.22); }
a:is(:hover, :focus-visible) .symbol-trophy path:nth-child(3) { transform: scale(1.22) rotate(18deg); fill: white; }
a:is(:hover, :focus-visible) .symbol-folder rect { transform: translateY(-4px); }
a:is(:hover, :focus-visible) .symbol-code path:last-child { transform: translateX(2px); }
</style>
