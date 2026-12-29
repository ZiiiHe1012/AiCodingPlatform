<script setup lang="ts">
defineProps<{ studio?: boolean }>();
</script>

<template>
  <div class="code-scene">
    <svg viewBox="0 0 520 346" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="glass" x1="0" y1="0" x2=".75" y2="1">
          <stop stop-color="#b3edff" stop-opacity=".58" />
          <stop offset="1" stop-color="#9caaff" stop-opacity=".1" />
        </linearGradient>
        <linearGradient id="screen" x2="1" y2=".8">
          <stop stop-color="#293e95" />
          <stop offset="1" stop-color="#0f215e" />
        </linearGradient>
        <linearGradient id="mint" x2=".25" y2="1">
          <stop stop-color="#a0ffec" />
          <stop offset="1" stop-color="#41e5c8" />
        </linearGradient>
      </defs>
      <g stroke="#a3d7ff" stroke-width="1.4">
        <path opacity=".55" stroke-dasharray="4 6" d="M25 116 179 87l69 31 201-36v114l-105 86 26 16-159 29-134-56v-58"/>
        <path d="M62 50v18m-9-9h18m359 229v16m-8-8h16M300 8v12m-6-6h12m189 167v12m-6-6h12"/>
        <circle cx="26" cy="116" r="4"/><circle cx="370" cy="298" r="4"/>
        <circle cx="70" cy="305" r="3" fill="#a3d7ff"/>
      </g>
      <g v-if="studio" stroke-linejoin="round">
        <path d="M34 259 362 196 490 249 170 330Z" fill="#142d96" opacity=".45"/>
        <path d="M34 246v10l136 66 320-80v-10Z" fill="#7fa9ff"/>
        <path d="M34 246 362 182 490 232 170 312Z" fill="#c8e1ff" stroke="#e4f4ff" stroke-width="3"/>
        <path d="M156 269l148-31 54 20-150 35Z" fill="#3161d4" stroke="white" stroke-width="3"/>
        <path d="M174 271l127-28m-110 34 127-28m-109 34 126-28" stroke="#accbff" stroke-width="4" stroke-dasharray="9 5"/>
        <path d="M33 129 119 83 246 58 349 16 475 77V203L390 247" stroke="#accfff" stroke-width="2"/>
        <path class="data" pathLength="100" d="M33 129 119 83 246 58 349 16 475 77V203L390 247" stroke="#7fffe6" stroke-width="6"/>
      </g>
      <g :transform="studio ? 'translate(88 52) scale(.87) skewY(-10)' : 'translate(87 87) skewY(-10)'">
        <g class="window">
          <rect width="296" height="209" rx="17" fill="url(#glass)" stroke="#9bd5ff"/>
          <rect x="17" y="16" width="296" height="209" rx="17" fill="url(#glass)" stroke="#a4d4ff"/>
          <rect x="34" y="41" width="296" height="209" rx="17" fill="#132f8e" opacity=".55"/>
          <rect x="34" y="34" width="296" height="209" rx="17" fill="url(#screen)" stroke="#cde5ff" stroke-width="2"/>
          <path d="M35 72h294M80 72v170" stroke="#90b0fa" opacity=".28"/>
          <circle cx="57" cy="54" r="4" fill="#ff9d9e"/>
          <circle cx="72" cy="54" r="4" fill="#ffda89"/>
          <circle cx="87" cy="54" r="4" fill="#5ee6ca"/>
          <g class="code" stroke-width="7" stroke-linecap="round">
            <path stroke="#7289d8" opacity=".6" d="M55 100h6m-6 22h6m-6 22h6m-6 22h6m-6 22h6m-6 22h6"/>
            <g><path stroke="#73eddb" d="M105 100h40"/><path stroke="#b6acff" d="M161 100h75"/></g>
            <g><path stroke="#73eddb" d="M128 122h18"/><path stroke="#77bcff" d="M162 122h35"/><path stroke="#ffd890" d="M214 122h55"/></g>
            <g><path stroke="#77bcff" d="M128 144h83"/><path stroke="#ffd890" d="M227 144h27"/></g>
            <g><path stroke="#b6acff" d="M128 166h44"/><path stroke="#73eddb" d="M188 166h46"/><path stroke="#77bcff" d="M251 166h28"/></g>
            <g><path stroke="#b6acff" d="M105 188h11"/></g>
            <g><path stroke="#73eddb" d="M105 210h17"/></g>
          </g>
          <path class="cursor" d="M137 201v18" stroke="white" stroke-width="3"/>
        </g>
      </g>
      <g :transform="studio ? 'translate(42 124) skewY(10) scale(.82)' : 'translate(32 171) skewY(10)'">
        <g class="chip">
          <rect y="7" width="120" height="94" rx="20" fill="#8bb2fe"/>
          <rect width="120" height="94" rx="20" fill="#eff6ff" stroke="white" stroke-width="2"/>
          <path d="M41 30 23 47l18 17m38-34 18 17-18 17M66 23 54 71" stroke="#315bec" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>
        </g>
      </g>
      <g v-if="studio" transform="translate(344 117) skewY(-10)">
        <rect y="6" width="113" height="83" rx="13" fill="#82adfd"/>
        <rect width="113" height="83" rx="13" fill="#f1f7ff" stroke="#fff" stroke-width="2"/>
        <path d="M17 23h78M17 42h78M17 61h78" stroke="#c9dafe" stroke-width="2"/>
        <path d="M16 59l23-24 21 13 34-32" stroke="#375fe4" stroke-width="6" stroke-linejoin="round"/>
        <circle cx="94" cy="16" r="7" fill="#16c4aa"/>
      </g>
      <g :transform="studio ? 'translate(307 26) scale(.86) skewY(10)' : 'translate(374 49) skewY(10)'">
        <g class="chip check">
          <rect y="5" width="79" height="76" rx="17" fill="#129aa8"/>
          <rect width="79" height="76" rx="17" fill="url(#mint)" stroke="#b5fff4" stroke-width="2"/>
          <path d="m21 38 13 13 24-27" stroke="#115378" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>
        </g>
      </g>
      <g transform="translate(394 221)">
        <path fill="#adcaff" d="m0 0 24-12L48 0 24 12z"/>
        <path fill="#80abff" d="m0 0 24 12v26L0 25z"/>
        <path fill="#5578fa" d="M48 0 24 12v26l24-13z"/>
      </g>
    </svg>
  </div>
</template>

<style scoped>
.code-scene > svg { display: block; width: 100%; height: 100%; }
.window { animation: float 3.5s ease-in-out infinite alternate; }
.data { stroke-dasharray: 2 48; animation: transmit 6s linear infinite; }
.code g { animation: light-line 6s ease-in-out infinite; }
.code g:nth-of-type(2) { animation-delay: .28s; }
.code g:nth-of-type(3) { animation-delay: .56s; }
.code g:nth-of-type(4) { animation-delay: .84s; }
.code g:nth-of-type(5) { animation-delay: 1.12s; }
.code g:nth-of-type(6) { animation-delay: 1.4s; }
@keyframes light-line { 0%, 22% { opacity: .68; } 9%, 70% { opacity: 1; } }
@keyframes transmit { to { stroke-dashoffset: -100; } }
.chip { animation: float 3s ease-in-out infinite alternate; }
.check { animation-delay: -2s; }
.cursor { animation: blink 1.4s ease-in-out infinite; }
@keyframes float { to { transform: translateY(-12px); } }
@keyframes blink { 50% { opacity: .15; } }
</style>
