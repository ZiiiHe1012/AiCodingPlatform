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
      <g transform="translate(87 87) skewY(-10)">
        <rect width="296" height="209" rx="17" fill="url(#glass)" stroke="#9bd5ff"/>
        <rect x="17" y="16" width="296" height="209" rx="17" fill="url(#glass)" stroke="#a4d4ff"/>
        <rect x="34" y="41" width="296" height="209" rx="17" fill="#132f8e" opacity=".55"/>
        <rect x="34" y="34" width="296" height="209" rx="17" fill="url(#screen)" stroke="#cde5ff" stroke-width="2"/>
        <path d="M35 72h294M80 72v170" stroke="#90b0fa" opacity=".28"/>
        <circle cx="57" cy="54" r="4" fill="#ff9d9e"/>
        <circle cx="72" cy="54" r="4" fill="#ffda89"/>
        <circle cx="87" cy="54" r="4" fill="#5ee6ca"/>
        <g stroke-width="7" stroke-linecap="round">
          <path stroke="#7289d8" opacity=".6" d="M55 100h6m-6 22h6m-6 22h6m-6 22h6m-6 22h6m-6 22h6"/>
          <path stroke="#73eddb" d="M105 100h40m-17 22h18m42 44h46m-129 44h17"/>
          <path stroke="#b6acff" d="M161 100h75m-108 66h44m-67 22h11"/>
          <path stroke="#77bcff" d="M162 122h35m-69 22h83m40 22h28"/>
          <path stroke="#ffd890" d="M214 122h55m-42 22h27"/>
        </g>
        <path class="cursor" d="M137 201v18" stroke="white" stroke-width="3"/>
      </g>
      <g transform="translate(32 171) skewY(10)">
        <g class="chip">
          <rect y="7" width="120" height="94" rx="20" fill="#8bb2fe"/>
          <rect width="120" height="94" rx="20" fill="#eff6ff" stroke="white" stroke-width="2"/>
          <path d="M41 30 23 47l18 17m38-34 18 17-18 17M66 23 54 71" stroke="#315bec" stroke-width="8" stroke-linecap="round" stroke-linejoin="round"/>
        </g>
      </g>
      <g transform="translate(374 49) skewY(10)">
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
.chip { animation: float 3s ease-in-out infinite alternate; }
.check { animation-delay: -2s; }
.cursor { animation: blink 1.4s ease-in-out infinite; }
@keyframes float { to { transform: translateY(-12px); } }
@keyframes blink { 50% { opacity: .15; } }
</style>
