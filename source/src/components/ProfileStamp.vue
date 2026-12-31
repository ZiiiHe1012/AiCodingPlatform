<template>
  <svg class="profile-stamp" viewBox="0 0 270 166" fill="none" aria-hidden="true">
    <defs>
      <linearGradient id="stamp-sky" x2="0" y2="1">
        <stop stop-color="#578aff" /><stop offset=".51" stop-color="#a1d9ff" />
        <stop offset=".8" stop-color="#ffebca" />
      </linearGradient>
      <linearGradient id="stamp-water" x2="0" y2="1">
        <stop stop-color="#98e5ed" /><stop offset="1" stop-color="#4081e7" />
      </linearGradient>
      <mask id="stamp-edge">
        <rect x="135" y="19" width="104" height="128" fill="white" />
        <path d="M135 19h104v128H135Z" stroke="black" stroke-width="4.5"
          stroke-linecap="round" stroke-dasharray=".01 7.99" />
      </mask>
      <path id="stamp-fir" d="M0 0l-4 10h2l-5 8h3l-5 8H9l-5-8h3l-5-8h2Z" />
    </defs>
    <g class="stamp-print" transform="rotate(9 187 83)">
      <rect x="135" y="19" width="104" height="128" fill="white" mask="url(#stamp-edge)" />
      <path fill="url(#stamp-sky)" d="M143 27h88v74h-88z" />
      <circle cx="202" cy="61" r="17" fill="#fff2d3" opacity=".35" />
      <circle cx="202" cy="61" r="12" fill="#ffdf91" />
      <path fill="#fff" opacity=".8" d="M143 47h39q-2-5-10-4-4-7-10-4-5-9-13-3l-6 1zm72 6h16V41q-7 0-8 7-5-1-8 5Z" />
      <path d="M143 78l24-24 27 20 17-8 20 7v21h-88Z" fill="#789def" />
      <path d="M143 78l24-24 6 5-6-1-7 13 1-6Z" fill="#edf8ff" />
      <path d="M167 54l25 26h-12Z" fill="#4675d7" />
      <path d="M143 79l17-8 15 5 11 8 32-25 13 9v25h-88Z" fill="#4b75ce" />
      <path d="M191 80l27-21 13 9-10-3-4-3-10 14-1-5Z" fill="#d9efff" />
      <path d="M143 85h88v37h-88z" fill="url(#stamp-water)" />
      <path d="M179 85h38l-20 3h10l-8 3 3 4-6 9-2-4 2-4-4-4 1-4Z" fill="#fff2c2" opacity=".85" />
      <path d="M143 83l20-2 28 8-28 1 10 3-30 1zm88-5-16 5-9 3 25 3Z" fill="#2853b5" />
      <path d="M160 100h22m-8 6h10m6 1h6m-10-13h14m7 2h14m-34 17h24" stroke="#defffd" stroke-linecap="round" />
      <g fill="#183e98">
        <use href="#stamp-fir" transform="translate(153 78) scale(1.1)" />
        <use href="#stamp-fir" transform="translate(164 95) scale(.65)" />
        <use href="#stamp-fir" transform="translate(224 96) scale(.75)" />
        <path d="M143 100q15 2 31 14l21 8h-52zm88 4-24 15-12 3h36Z" />
      </g>
      <path d="M175 50q4-2 7 1 1-5 6-6m-2-5q3 0 4 1 1-3 4-4" stroke="#234fae" stroke-linecap="round" />
      <text x="188" y="136" text-anchor="middle" font-size="8.5" font-weight="700" letter-spacing="2.2" fill="#3465bc">CODELAB</text>
    </g>
    <g transform="rotate(-14 112 97)" stroke="#4776c8" opacity=".72">
      <circle cx="112" cy="97" r="33" stroke-width="2" />
      <circle cx="112" cy="97" r="28" stroke-dasharray="2 3" />
      <path d="m91 92 41-7-16 26-8-10-7 4 1-8Zm41-7-30 12m30-12-24 16" stroke-width="1.8" stroke-linejoin="round" />
      <path v-for="y in [86, 94, 102, 110]" :key="y" :d="'M7 ' + y + 'q17-9 34 0t34 0'" stroke-width="1.6" />
    </g>
    <path class="glint" d="M88 17q1 10 10 11-9 1-10 11-1-10-10-11 9-1 10-11" fill="#69a1f2" />
    <path d="M250 116q0 7 7 8-7 1-7 8-1-7-7-8 6-1 7-8" fill="#56bfc1" />
  </svg>
</template>

<style scoped>
.profile-stamp { flex: none; pointer-events: none; }
.stamp-print { filter: drop-shadow(0 4px 5px #315da62b); }
.glint { animation: twinkle 4s ease-in-out infinite; transform-origin: 88px 28px; }
@keyframes twinkle { 50% { transform: scale(.7); opacity: .5; } }
</style>
