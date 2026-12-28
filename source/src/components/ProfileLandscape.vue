<template>
  <svg class="profile-landscape" viewBox="0 0 960 220" fill="none" aria-hidden="true">
    <defs>
      <linearGradient id="ridge" x2="0.12" y2="1">
        <stop stop-color="#80a9f1" />
        <stop offset="1" stop-color="#cadaff" />
      </linearGradient>
      <linearGradient id="valley" x2="1" y2=".2">
        <stop stop-color="#a3c6ff" />
        <stop offset="1" stop-color="#568ce6" />
      </linearGradient>
      <linearGradient id="forest" x2="1" y2="0">
        <stop stop-color="#6496f0" />
        <stop offset="1" stop-color="#2750b5" />
      </linearGradient>
      <linearGradient id="wing" x2=".8" y2="1">
        <stop stop-color="#63abff" />
        <stop offset="1" stop-color="var(--blue)" />
      </linearGradient>
      <path id="pine" d="M0 0l-5 15 2-1-5 13 4-2-7 15 9-3v8h4v-8l9 3-7-15 4 2-5-13 2 1Z" />
      <g id="grove">
        <use href="#pine" transform="translate(0 11) scale(.68)" />
        <use href="#pine" transform="translate(11 18) scale(.54)" />
        <use href="#pine" x="22" />
        <use href="#pine" transform="translate(35 9) scale(.84)" />
      </g>
    </defs>
    <circle cx="815" cy="109" r="57" fill="#fff" opacity=".18" />
    <circle cx="815" cy="109" r="43" fill="#fffdf2" opacity=".96" />
    <g fill="white" opacity=".77">
      <path d="M244 88q2-12 25-9 5-27 40-19 8-30 43-27 23 2 30 25 21-5 28 14 41-1 46 16Z" />
      <path d="M708 118q8-10 35-10 15-28 45-17 18 5 22 18 36-3 48 9Z" />
      <path d="M884 61q5-11 29-11 10-23 40-22l7 1v32Z" />
    </g>
    <path fill="#c8dffc" d="m42 197 120-54 40 6 53-20 42 13 51-23 32 15 30-3 62 28 41-8 26-16 66 36 40-13 25-12 73 21 62-22 64 7 91-28v96H42Z" />
    <path fill="url(#ridge)" d="m140 220 90-31 95-14 35-16 38-7 39-21 15 4 57-36 18 12 21 4 35 23 12 2 69 32 50-12 48-24 30 1 57-23 28-3 47-33 36 18v124Z" />
    <path fill="#ebf6ff" d="m453 135 56-36 18 12 21 4 35 23-41-15-10 2-21-13-14 16 2-10-23 14 6-8Z" />
    <path fill="#6e95ef" opacity=".32" d="m509 99 18 12 21 4 35 23 12 2 69 32-78-6-43-25 2 9-22-19Z" />
    <path fill="url(#valley)" d="M0 173q90-77 212-47c75 20 89 11 147 29 98 27 164 11 204 19 63 11 90 12 135 7 46-3 91-39 162-47 52-6 88-38 100-43v129H0Z" />
    <path fill="#e2f3ff" d="M298 184h423l-60 7 43 5-59 6 138 18H390Z" />
    <path stroke="#abcaff" stroke-width="2" stroke-linecap="round" d="M554 190h51m8 0h12m-2 7h35m-85 4h24m31 10h64" />
    <path fill="#6699ee" d="M0 149c115 0 149-35 241-8 62 18 63 26 127 29 66 3 109 14 144 21l-97 1 93 11 99 17H0Z" />
    <g fill="#5787dd">
      <use href="#grove" transform="translate(794 158) scale(.68)" />
      <use href="#grove" transform="translate(829 133) scale(.82)" />
      <use href="#grove" transform="translate(861 139)" />
    </g>
    <path fill="#5485df" d="M617 203c47-8 82-6 123-17 55-17 69-10 101-25s73-28 119-33v92H704Z" />
    <g fill="#3a65c5">
      <use href="#grove" transform="translate(752 178) scale(.7)" />
      <use href="#grove" transform="translate(787 172) scale(.82)" />
      <use href="#grove" transform="translate(831 140) scale(1.2)" />
      <use href="#grove" transform="translate(880 119) scale(1.45)" />
    </g>
    <path fill="url(#forest)" d="M664 220c49-27 101-15 154-37s93-13 142-44v81Z" />
    <g fill="#2a50ad">
      <use href="#grove" transform="translate(872 153) scale(1.6)" />
      <use href="#grove" transform="translate(914 86) scale(2.2)" />
    </g>
    <path d="M860 70q5-1 9 4 2-7 9-8m-2-12q5-2 8 2 2-5 7-6m-99 93q3-3 8 1 1-4 5-5" stroke="#5076ba" stroke-width="1.8" stroke-linecap="round" />
    <g stroke="#77a6ed" stroke-width="1.5" stroke-linecap="round">
      <path d="M488 27h10m-5-5v10m117 3h8m-4-4v8"/>
      <circle cx="308" cy="125" r="4" fill="var(--mint)" stroke="white" />
    </g>
    <path class="trail" d="M308 125c60-94 177-112 152-53-17 39-58-6 17-12 104-9 104 94 207 14" stroke="#618eea" stroke-width="1.9" stroke-linecap="round" stroke-dasharray="5 8" />
    <g class="plane">
      <path d="m649 49 116-26-38 77-27-26-17 13-2-23Z" fill="#2144c3" />
      <path d="m649 49 116-26-84 41Z" fill="#669bff" />
      <path d="m683 87 82-64-71 43Z" fill="#729fff" />
      <path d="m694 66 71-43-38 77Z" fill="url(#wing)" />
      <path d="m649 49 116-26-71 43m-13-2 84-41" stroke="#fafcff" stroke-width="1.6" stroke-linejoin="round" />
    </g>
  </svg>
</template>

<style scoped>
.profile-landscape {
  position: absolute;
  bottom: 0;
  right: 0;
  height: 100%;
  mask-image: linear-gradient(to right, transparent, #0002 28%, #000 62%);
}
.plane { animation: glide 6s ease-in-out infinite; transform-origin: 710px 60px; }
.trail { animation: drift 24s linear infinite; }
@keyframes glide {
  50% { transform: translate(6px, -7px) rotate(-3deg); }
}
@keyframes drift {
  to { stroke-dashoffset: -130; }
}
@media (max-width: 1024px) {
  .profile-landscape { right: -48px; height: 90%; }
}
@media (max-width: 620px) {
  .profile-landscape { right: -56px; height: 77%; mask-image: linear-gradient(to left, #000 18%, transparent 47%); }
}
</style>
