<script setup lang="ts">
defineProps<{
  scene: "book" | "calendar" | "chart" | "trophy" | "class" | "folder" | "terminal" | "pencil" | "shield" | "monitor";
  compact?: boolean;
}>();
</script>

<template>
  <header class="section-heading" :class="['scene-' + scene, { compact }]">
    <div class="heading-content"><slot /></div>
    <svg class="heading-art" viewBox="0 0 420 144" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="object-light" x2=".5" y2="1">
          <stop stop-color="var(--light)" />
          <stop offset="1" stop-color="var(--color)" />
        </linearGradient>
        <linearGradient id="object-edge" x2=".75" y2="1">
          <stop stop-color="var(--color)" />
          <stop offset="1" stop-color="var(--dark)" />
        </linearGradient>
        <linearGradient id="paper-light" x2=".4" y2="1">
          <stop stop-color="#fff" />
          <stop offset="1" stop-color="var(--wash)" />
        </linearGradient>
      </defs>
      <path d="M6 144Q155 74 243 110T420 56v88Z" fill="var(--light)" opacity=".17" />
      <path d="M68 144q102-28 185-22t167-35v57Z" fill="var(--light)" opacity=".28" />
      <path d="M30 99C96 100 155 26 155 56c0 32-66 9-18 3S182 103 261 80s95-51 170-23" stroke="var(--color)" stroke-dasharray="4 7" stroke-linecap="round" stroke-width="1.5" opacity=".5" />
      <ellipse cx="269" cy="126" rx="74" ry="7" fill="var(--dark)" opacity=".09" />
      <g fill="white">
        <path d="M76 38q7-6 18-6 7-18 24-13 8 2 12 12 13-1 20 7Z" />
        <path d="M337 88q6-9 21-9 5-17 19-13 8 1 11 10 14-1 19 12Z" opacity=".85" />
      </g>
      <g class="stars" stroke="var(--color)" stroke-width="2.5" stroke-linecap="round">
        <path d="M184 24v12m-6-6h12m161 74v10m-5-5h10" />
        <path stroke="white" stroke-width="4" d="M356 26v14m-7-7h14M132 103v8m-4-4h8" />
        <circle cx="169" cy="93" r="3" fill="var(--light)" stroke="none" />
        <circle cx="320" cy="22" r="3" fill="white" stroke="none" />
      </g>
      <g class="subject" stroke-linecap="round" stroke-linejoin="round">
        <g v-if="scene === 'book'" transform="translate(262 75) rotate(-9)">
          <path fill="var(--dark)" d="M-72-31Q-40-30 0-16q36-18 72-15v71q-37-3-72 11-32-13-72-11Z"/>
          <path fill="url(#object-edge)" d="M-72-38Q-22-38 0-21q30-15 72-17v71Q33 31 0 44q-32-11-72-11Z"/>
          <path fill="var(--light)" d="M-63-43q33 4 63 22 32-16 63-22v68Q33 25 0 40q-29-14-63-15Z"/>
          <path fill="url(#paper-light)" d="M-56-52q31 4 56 26v62q-25-21-56-18Z"/>
          <path fill="white" d="M55-52Q26-50 0-26v62Q23 17 55 18Z"/>
          <path stroke="var(--light)" stroke-width="4" d="M-44-31q17 3 29 13m-29 2q13 2 24 10M15 4q11-8 27-10M15 15q8-6 20-9"/>
          <path fill="#ff9762" d="m26-42 13-6v35l-6-3-7 9Z"/>
          <path stroke="var(--color)" stroke-width="4" d="m-35 0-6 4 6 6m11-7 6 6-6 4"/>
        </g>
        <g v-else-if="scene === 'calendar'" transform="translate(207 30) rotate(-7 55 45)">
          <rect width="115" height="91" x="3" y="5" rx="14" fill="var(--dark)"/>
          <rect width="114" height="90" rx="13" fill="url(#paper-light)" stroke="white" stroke-width="2"/>
          <path fill="url(#object-edge)" d="M0 26V13Q0 0 13 0h88q13 0 13 13v13Z"/>
          <path stroke="var(--dark)" stroke-width="8" d="M24-7v18M89-7v18"/>
          <path stroke="var(--light)" stroke-width="9" stroke-dasharray="1 20" d="M19 42h80M19 59h49M19 76h49"/>
          <circle cx="99" cy="78" r="24" fill="#2dbba8" stroke="#e0fff6" stroke-width="3"/>
          <path stroke="white" stroke-width="5" d="m88 79 7 7 14-16"/>
        </g>
        <g v-else-if="scene === 'chart' || scene === 'monitor'" transform="translate(197 11)">
          <path fill="var(--light)" opacity=".6" d="m0 99 119-17 32 16-125 18Z"/>
          <g v-if="scene === 'chart'">
            <path fill="var(--dark)" d="M25 68h20v37H25zm38-21h20v52H63zm38-18h20v64h-20Z"/>
            <path fill="url(#object-light)" d="m17 63 21-3v42l-21 3zm38-21 21-3v57l-21 3zm38-18 21-3v69l-21 3Z"/>
            <path stroke="var(--dark)" stroke-width="5" d="m3 54 39-30 21 5 42-26M90 3h15l-1 14"/>
          </g>
          <g v-else transform="rotate(-6 72 66)">
            <path stroke="var(--dark)" stroke-width="8" d="M73 86v17m-18 0h36"/>
            <rect x="12" y="12" width="122" height="78" rx="10" fill="url(#object-edge)" stroke="white" stroke-width="3"/>
            <path stroke="var(--light)" opacity=".6" d="M32 28v48m20-48v48m20-48v48m20-48v48m20-48v48M24 40h97M24 62h97"/>
            <path stroke="#94ffdf" stroke-width="4" d="M22 54h24l10-17 12 32 12-24 7 9h32"/>
          </g>
        </g>
        <g v-else-if="scene === 'trophy'" transform="translate(260 16) rotate(-8 0 58)">
          <path stroke="var(--color)" stroke-width="8" d="M-31 13h-27q1 32 37 34m52-34h27Q57 45 21 47M0 56v32"/>
          <path fill="url(#object-light)" d="M-37 5h74q-2 63-37 63T-37 5Z"/>
          <path stroke="#fff3b3" stroke-width="5" d="M-29 13q1 27 12 36"/>
          <rect x="-41" width="82" height="9" rx="4" fill="var(--color)"/>
          <path fill="#fff9d6" d="m1 16 6 11 12 2-9 9 2 12-11-6-11 6 2-12-9-9 12-2Z"/>
          <path fill="var(--color)" d="M-6 76H6q0 12 17 12v8h-46v-8q17 0 17-12Z"/>
          <rect x="-29" y="93" width="58" height="13" rx="4" fill="#42569c"/>
        </g>
        <g v-else-if="scene === 'class'" transform="translate(258 65) rotate(-7)">
          <path fill="url(#object-edge)" d="M-44-9h88v38q-41 30-88 0Z"/>
          <path fill="var(--dark)" d="m-81-12 81-30 81 30v6L0 25-81-6Z"/>
          <path fill="url(#object-light)" stroke="white" stroke-width="2" d="M-81-12 0-44l81 32L0 19Z"/>
          <path stroke="#ffbc48" stroke-width="4" d="m0-13 61 16v29"/>
          <circle cy="-13" r="6" fill="#fff0b1"/>
          <path fill="#ffa73b" d="m61 22 7 25H54Z"/>
        </g>
        <g v-else-if="scene === 'folder'" transform="translate(204 33) rotate(-8 63 40)">
          <path fill="var(--dark)" d="M0 9q0-9 9-9h37l12 14h58v68H0Z"/>
          <rect x="19" y="-7" width="87" height="81" rx="6" fill="#679bf5" transform="rotate(12 70 27)"/>
          <rect x="10" y="6" width="87" height="64" rx="5" fill="white"/>
          <path stroke="#a8c7ff" stroke-width="4" d="M21 16h36m7 0h9"/>
          <path fill="url(#object-light)" d="M0 33q0-9 9-9h113q8 0 6 9l-10 45q-1 9-10 9H9q-9 0-9-9Z"/>
          <path stroke="white" stroke-width="5" d="m49 46-10 9 10 9m24-18 10 9-10 9m-15 5 7-29"/>
        </g>
        <g v-else-if="scene === 'shield'" transform="translate(266 16) rotate(8)">
          <path fill="var(--dark)" d="M-48 21 0 0l52 20v24Q52 83 4 110q-52-19-52-66Z"/>
          <path fill="url(#object-light)" stroke="white" stroke-width="2" d="M-48 20 0-2l47 22v23q0 42-47 62-48-20-48-62Z"/>
          <path fill="var(--color)" d="M0 8v86q37-19 37-51V27Z"/>
          <path stroke="white" stroke-width="9" d="m-21 49 14 14 28-32"/>
        </g>
        <g v-else-if="scene === 'terminal'" transform="translate(199 34) rotate(-8 64 40)">
          <rect x="5" y="6" width="128" height="84" rx="11" fill="var(--color)"/>
          <rect width="128" height="84" rx="10" fill="#203870" stroke="#fff" stroke-width="2"/>
          <path stroke="#abcfec" opacity=".4" d="M1 21h126"/>
          <circle cx="13" cy="11" r="3" fill="#ff9477"/><circle cx="24" cy="11" r="3" fill="#ffcd74"/><circle cx="35" cy="11" r="3" fill="#58dfc3"/>
          <path stroke="#79ffdf" stroke-width="6" d="m25 39 15 13-15 12m27 0h21"/>
          <path stroke="#ffbc4d" stroke-width="9" d="m124 61-30 30 7 7m1-15 7 7"/>
          <circle cx="131" cy="54" r="14" stroke="#ffd683" stroke-width="10"/>
        </g>
        <g v-else transform="translate(226 16) rotate(-9 44 56)">
          <rect x="3" y="4" width="85" height="103" rx="10" fill="url(#object-light)"/>
          <rect width="84" height="103" rx="10" fill="url(#paper-light)" stroke="white" stroke-width="2"/>
          <rect x="22" y="-3" width="40" height="14" rx="5" fill="var(--color)"/>
          <path stroke="var(--light)" stroke-width="5" d="M16 30h49M16 46h29M16 62h25M16 78h13"/>
          <path fill="#fbac3d" d="m43 87 6-21 61-48 13 16-61 49Z"/>
          <path stroke="#ffe6a0" stroke-width="5" d="m56 69 54-43"/>
          <path fill="#2648ab" d="m43 87 6-21 13 17Z"/>
        </g>
      </g>
    </svg>
  </header>
</template>

<style>
.section-heading {
  --dark: #2446b3;
  --color: #426de6;
  --light: #8db9ff;
  --wash: #e0eeff;
  position: relative;
  isolation: isolate;
  display: flex;
  align-items: center;
  min-height: 136px;
  padding: 24px max(var(--page-inset), 28%) 24px var(--page-inset);
  margin: 0 calc(-1 * var(--page-inset)) 30px;
  background: linear-gradient(110deg, #f8fbff, var(--wash) 96%);
}
.scene-calendar { --dark: #c14c56; --color: #f17364; --light: #ffb39c; --wash: #ffeadf; }
.scene-chart, .scene-terminal { --dark: #137e92; --color: #1eb6ad; --light: #78ded5; --wash: #d6f6f2; }
.scene-trophy, .scene-folder { --dark: #d67a24; --color: #ffa32a; --light: #ffdb7c; --wash: #fff0d1; }
.scene-class, .scene-pencil { --dark: #5842be; --color: #7962e6; --light: #b5a1ff; --wash: #ede7ff; }
.section-heading.compact { min-height: 108px; margin-bottom: 24px; }
.heading-content {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 14px 26px;
  flex-wrap: wrap;
}
.heading-content h1 { color: #162b51; font-size: clamp(25px, 2.2vw, 32px); margin: 0; overflow-wrap: anywhere; }
.heading-content .el-button { height: 38px; font-size: 14px; border-radius: 10px; }
.heading-content .el-button--default { border-color: transparent; box-shadow: 0 2px 10px #2443820d; color: #2b4c7d; }
.heading-content .el-select { max-width: 100%; }
.heading-art {
  z-index: -1;
  position: absolute;
  right: 0;
  bottom: 0;
  height: 100%;
  width: auto;
  max-width: 45%;
  mask-image: linear-gradient(90deg, transparent, black 34%);
  pointer-events: none;
}
.heading-art .subject { animation: page-float 5s ease-in-out infinite; }
.heading-art .stars { animation: page-twinkle 3s ease-in-out infinite alternate; }
@keyframes page-float { 50% { transform: translateY(-5px); } }
@keyframes page-twinkle { to { opacity: .4; } }
@media (max-width: 1024px) {
  .section-heading { min-height: 114px; margin-bottom: 22px; }
  .heading-content { gap: 12px 18px; }
}
@media (max-width: 760px) {
  .section-heading, .section-heading.compact {
    padding: 18px var(--page-inset);
    min-height: 98px;
    margin-bottom: 20px;
  }
  .heading-content { gap: 12px; }
  .heading-content > div:first-child, .heading-content > h1 { width: 100%; padding-right: 28%; }
  .heading-content h1 { font-size: 22px; }
  .heading-art { right: -12px; max-width: 60%; width: 254px; height: auto; }
  .section-heading:has(.heading-content > .el-select, .button-row > :nth-child(2)) .heading-art {
    width: 174px;
    top: 0;
    bottom: auto;
    mask-image: linear-gradient(black 75%, transparent);
  }
  .section-heading { overflow: clip; }
  .heading-content .el-button { height: 35px; font-size: 13px; padding-inline: 11px; }
  .heading-content .button-row { flex-wrap: wrap; justify-content: flex-start; gap: 7px; }
}
</style>
