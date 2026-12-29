<script setup lang="ts">
defineProps<{
  scene: "book" | "calendar" | "chart" | "trophy" | "class" | "folder" | "terminal" | "pencil" | "shield" | "monitor";
  compact?: boolean;
}>();
</script>

<template>
  <header class="section-heading" :class="['scene-' + scene, { compact }]">
    <div class="heading-content"><slot /></div>
    <svg class="heading-art" viewBox="0 0 480 144" fill="none" aria-hidden="true">
      <defs>
        <linearGradient id="header-blue" x2="0" y2="1"><stop stop-color="#538aff"/><stop offset="1" stop-color="#1e49ce"/></linearGradient>
        <linearGradient id="header-flap" x2=".78" y2="1"><stop stop-color="#698fff"/><stop offset=".6" stop-color="#3465f2"/><stop offset="1" stop-color="#1e4cdb"/></linearGradient>
        <linearGradient id="header-mint" x2="0" y2="1"><stop stop-color="#85ffe0"/><stop offset="1" stop-color="#12c5aa"/></linearGradient>
        <linearGradient id="header-paper" x2=".4" y2="1">
          <stop stop-color="#fff"/><stop offset="1" stop-color="#daeaff"/>
        </linearGradient>
      </defs>
      <g transform="translate(0,-3)" stroke-linejoin="round" stroke-linecap="round">
        <g fill="none" stroke-width="1" stroke="#83a6ef" opacity=".68">
          <path d="M-12 92H105L203 37H267M63 146L267 31H394L454 -3M207 150L321 84H471M354 132L414 97H510" />
          <path stroke-dasharray="4 5" d="M-5 38H147L240 92H303M-30 120H171L270 60H395L486 8M337 142l163-95"/>
          <path d="M70 90l99-57 126 73m-194-87L282 124m-80 17L280 97m62-75 118 71" opacity=".34"/>
          <ellipse cx="243" cy="99" rx="143" ry="32" stroke-dasharray="3 5" opacity=".62" />
        </g>
        <g fill="#fff" stroke="#4d79ef" stroke-width="2"><circle cx="102" cy="92" r="3"/><circle cx="415" cy="84" r="3"/><circle cx="374" cy="31" r="3"/></g>
        <g stroke="#4873ed" stroke-width="2" stroke-linecap="round"><path d="M129 24h10m-5-5v10m278 29h8m-4-4v8m-95 61h9m-4-5v10"/></g>
        <path d="M126 99l143 34 144-43-127-24Z" fill="#658be4" opacity=".12"/>
        <path d="M165 100l100 24 140-40-107-21Z" fill="#2859d5" opacity=".14"/>
        <g class="subject">
          <g v-if="scene === 'book'">
            <path d="M140 69l42-13 39 10-42 13Z" fill="#eef7ff" stroke="#759df7"/><path d="M140 69v4l39 10 42-13v-4l-42 13Z" fill="#94b7ff"/>
            <g transform="translate(205 28) skewY(11)">
              <path d="M3 0H35L46 9H126Q133 9 133 16V78Q133 84 127 84H4Q-3 84 -3 78V6Q-3 0 3 0" fill="url(#header-blue)" stroke="#174cc9" stroke-width="2"/>
              <path d="M4 3H34L45 12H126" fill="none" stroke="#9cbfff" stroke-width="2"/>
            </g>
            <g class="file-sheet" transform="matrix(1 .19 .12 1 215 31)">
              <rect width="107" height="78" rx="4" fill="#cce3ff" stroke="#91b7fe"/>
            </g>
            <g class="file-sheet" transform="matrix(1 .19 .21 1 224 19)">
              <rect width="93" height="78" rx="5" fill="#fff" stroke="#accdfd" stroke-width="1.3"/>
              <path d="M11 12H27m6 0h12M11 19h36m-35 8h23m6 0h15" fill="none" stroke="#81acff" stroke-width="3.5" stroke-linecap="round"/>
              <path d="M55 12H76" stroke="#20ccac" stroke-width="3.5" stroke-linecap="round"/>
            </g>
            <g transform="translate(0 -2)">
              <path d="M206 114L335 139 361 81Q364 73 355 71L246 50Q236 48 233 55L208 109Z" fill="#123aba" />
              <path d="M208 109L230 56Q233 49 240 50L354 72Q361 73 358 81L337 131Q334 138 327 136L211 114Q206 113 208 109" fill="url(#header-flap)" stroke="#91b6ff" stroke-width="1.3"/>
              <path d="M227 76l7-16q2-4 8-3l39 8" fill="none" stroke="white" opacity=".44"/>
              <path d="M268 86l-11 7 7 9m37-10 7 10-11 6m-8-25-14 28" fill="none" stroke="#fff" stroke-width="5.1" stroke-linecap="round"/>
              <path d="M302 113l12 2.5" stroke="#72ffdc" stroke-width="4.2" stroke-linecap="round"/>
            </g>
          </g>
          <g v-else-if="scene === 'calendar'">
            <g transform="translate(222 15) skewY(10)">
              <rect x="4" y="5" width="102" height="98" rx="9" fill="#2453c7"/>
              <rect width="103" height="99" rx="9" fill="url(#header-paper)" stroke="#94b8ff" stroke-width="2"/>
              <path d="M0 23V9Q0 0 9 0H94Q103 0 103 9V23Z" fill="url(#header-blue)"/>
              <path d="M16 12h26m8 0h7" stroke="#c6f2ff" stroke-width="4"/>
              <path d="M18 38h44m-44 17h60M18 72h32m-32 12h19" stroke="#91aff7" stroke-width="4"/>
              <path d="M72 37l5 5 10-12" stroke="#09b192" stroke-width="4"/>
            </g>
            <g transform="translate(326 90) skewY(-9)">
              <circle cy="4" r="34" fill="#153b99"/>
              <circle r="34" fill="url(#header-flap)" stroke="#a3c8ff" stroke-width="2"/>
              <circle r="27" stroke="#cce4ff" stroke-dasharray="1 6" stroke-width="2"/>
              <path d="M0 0l-10-8" stroke="white" stroke-width="4"/>
              <path class="clock-hand" d="M0 0V-21" stroke="#79ffdf" stroke-width="3"/>
              <circle r="3.5" fill="white"/>
            </g>
          </g>
          <g v-else-if="scene === 'chart'">
            <g transform="translate(258 68) skewY(-9)">
              <path d="M0-52 55-20 51 31 0 60-55 33-55-21Z" fill="#82aaff"/>
              <path d="M0-58 55-26 51 25 0 54-55 27-55-27Z" fill="url(#header-paper)" stroke="#a6c4ff" stroke-width="2"/>
              <path d="M0-58V54M-55-27 51 25M-55 27 55-26M0-37l36 20v34L0 35l-36-18v-34Z" stroke="#a6c6ff"/>
              <path class="trace" pathLength="1" d="M0-47 31-15 44 22 0 28-49 24-29-15Z" stroke="#315eea" stroke-width="3" fill="#4274fb" fill-opacity=".35"/>
              <g fill="#3463e9"><circle cy="-47" r="4"/><circle cx="-49" cy="24" r="4"/><circle cx="44" cy="22" r="4"/></g>
            </g>
            <g transform="translate(285 72) skewY(9)">
              <rect y="4" width="84" height="48" rx="8" fill="#143cbb"/>
              <rect width="84" height="48" rx="8" fill="url(#header-flap)" stroke="#a9caff"/>
              <path class="trace curve" pathLength="1" d="M10 34 28 21 39 27 59 10 73 15" stroke="#80ffdc" stroke-width="4"/>
            </g>
          </g>
          <g v-else-if="scene === 'trophy'" transform="translate(275 84)">
            <path d="M-84-11l50-9 18 9v40l-49 8-19-9Z" fill="#618ef5"/>
            <path d="M-84-11l50-9 18 9-49 10Z" fill="#b6d3ff"/>
            <path d="M-65-1l49-10v40l-49 8Z" fill="url(#header-paper)"/>
            <path d="M14 1l52-10 20 10v30l-51 10-21-12Z" fill="#608cf4"/>
            <path d="M14 1l52-10 20 10-51 10Z" fill="#b7d5ff"/>
            <path d="M35 11 86 1v30L35 41Z" fill="url(#header-paper)"/>
            <path d="M-41-22l56-12 26 12v57l-56 13-26-13Z" fill="#2344c9"/>
            <path d="M-41-22l56-12 26 12-56 12Z" fill="#8db9ff"/>
            <path d="M-15-10l56-12v57l-56 13Z" fill="url(#header-flap)" stroke="#7fb0ff"/>
            <path d="M-53 13l-6 6 6 4M63 13l6 4-6 6" stroke="#4670e1" stroke-width="3"/>
            <path d="M9 7l8-6v25" stroke="white" stroke-width="6"/>
            <g transform="translate(0 -68)">
              <path d="M-18 7h-15q1 19 22 21M18 7h15q-1 19-22 21M0 31v14m-12 1h24" stroke="#e99732" stroke-width="5"/>
              <path d="M-21 1h42q-1 35-21 35T-21 1Z" fill="#ffc656" stroke="#ffab31" stroke-width="2"/>
              <path class="shine" d="M-14 5q1 13 6 19" stroke="#fff9d4" stroke-width="5"/>
              <path d="M-21 1h42" stroke="#ffe69c" stroke-width="5"/>
            </g>
          </g>
          <g v-else-if="scene === 'class'">
            <path d="M182 88l94-43 94 43-94 42Z" stroke="#527ff9" stroke-width="2"/>
            <path class="signal" pathLength="100" d="M182 88l94-43 94 43-94 42Z" stroke="#10ceaf" stroke-width="5"/>
            <g v-for="(pos, i) in ['translate(242 23) skewY(-10)', 'translate(169 58) skewY(10)', 'translate(318 71) skewY(-10)']" :key="pos" :transform="pos">
              <rect y="5" width="65" height="47" rx="7" fill="#4e77d5"/>
              <rect width="65" height="47" rx="7" :fill="i ? 'url(#header-paper)' : 'url(#header-flap)'" stroke="#9fc2ff"/>
              <path d="M1 11h63" stroke="#96b5fa"/>
              <circle cx="8" cy="6" r="2" fill="#29debf"/>
              <path d="M17 21l10 8-10 8m18 0h11" :stroke="i ? '#3e6bec' : '#80ffde'" stroke-width="4"/>
            </g>
            <path d="M259 95l17-9 17 9v20l-17 9-17-9Z" fill="#12ad9d"/>
            <path d="M259 95l17-9 17 9-17 9Z" fill="#93ffe6"/>
            <path d="M259 95l17 9v20l-17-9Z" fill="#41e2c5"/>
          </g>
          <g v-else-if="scene === 'folder'">
            <g v-for="(y, index) in [73, 48, 23]" :key="y" :transform="'translate(274 ' + y + ')'">
              <g :class="{ 'file-sheet': index }" :style="{ animationDelay: -index + 's' }">
                <path d="M-78 21 4-4 78 17v11L-3 56-78 32Z" fill="#2052d1" stroke="#a3c8ff"/>
                <path d="M-78 21 4-4 78 17-3 45Z" :fill="index === 2 ? 'url(#header-paper)' : 'url(#header-flap)'" stroke="#a3c8ff"/>
                <path d="M-65 30l20 6" stroke="#70ffde" stroke-width="3"/>
                <path v-if="index === 2" d="M-20 17l-13 6 15 5m36-14 15 5-14 6M7 12-7 31" stroke="#325fea" stroke-width="4"/>
              </g>
            </g>
          </g>
          <g v-else-if="scene === 'monitor'">
            <g v-for="x in [203, 278]" :key="x" :transform="x === 203 ? 'translate(203 46)' : 'translate(278 20)'">
              <g v-for="n in 3" :key="n" :transform="'translate(0 ' + ((3 - n) * 25) + ')'">
                <path d="M0 10 33 0 92 12v23L59 46 0 33Z" fill="#2148bd"/>
                <path d="M0 10 33 0 92 12 59 22Z" fill="#a7c7ff" stroke="#d5e7ff"/>
                <path d="M0 10 59 22v24L0 33Z" fill="url(#header-flap)" stroke="#83aaff"/>
                <path d="M10 24l17 3" stroke="#afcbff" stroke-width="3"/>
                <circle class="led" :style="{ animationDelay: -n * .7 + 's' }" cx="45" cy="31" r="3" fill="#6affd8"/>
              </g>
            </g>
            <path class="signal" d="M167 108l95 25 123-39" pathLength="100" stroke="#10c5ac" stroke-width="4"/>
          </g>
          <g v-else-if="scene === 'shield'" transform="translate(282 16) skewY(8)">
            <path fill="#1843bb" d="M-48 21 0 0l52 20v24Q52 83 4 110q-52-19-52-66Z"/>
            <path fill="url(#header-flap)" stroke="white" stroke-width="2" d="M-48 20 0-2l47 22v23q0 42-47 62-48-20-48-62Z"/>
            <path fill="#315ce7" d="M0 8v86q37-19 37-51V27Z"/>
            <path stroke="#83ffdb" stroke-width="9" d="m-21 49 14 14 28-32"/>
          </g>
          <g v-else-if="scene === 'terminal'" transform="translate(204 42) skewY(-10)">
            <rect x="5" y="6" width="128" height="84" rx="11" fill="#315ce7"/>
            <rect width="128" height="84" rx="10" fill="#203870" stroke="#fff" stroke-width="2"/>
            <path stroke="#abcfec" opacity=".4" d="M1 21h126"/>
            <circle cx="13" cy="11" r="3" fill="#ff9477"/><circle cx="24" cy="11" r="3" fill="#ffcd74"/><circle cx="35" cy="11" r="3" fill="#58dfc3"/>
            <path stroke="#79ffdf" stroke-width="6" d="m25 39 15 13-15 12m27 0h21"/>
            <path stroke="#18d5b5" stroke-width="9" d="m124 61-30 30 7 7m1-15 7 7"/>
            <circle cx="131" cy="54" r="14" stroke="#64e9d0" stroke-width="10"/>
          </g>
          <g v-else transform="translate(229 27) skewY(-9)">
            <rect x="3" y="4" width="85" height="103" rx="10" fill="url(#header-flap)"/>
            <rect width="84" height="103" rx="10" fill="url(#header-paper)" stroke="white" stroke-width="2"/>
            <rect x="22" y="-3" width="40" height="14" rx="5" fill="#315ce7"/>
            <path stroke="#8eb6ff" stroke-width="5" d="M16 30h49M16 46h29M16 62h25M16 78h13"/>
            <path fill="#fbac3d" d="m43 87 6-21 61-48 13 16-61 49Z"/>
            <path stroke="#ffe6a0" stroke-width="5" d="m56 69 54-43"/>
            <path fill="#2648ab" d="m43 87 6-21 13 17Z"/>
          </g>
        </g>
        <g v-if="scene === 'book' || scene === 'calendar'">
          <g class="chip-terminal" transform="translate(177 76) skewY(-14)"><rect y="5" width="45" height="42" rx="8" fill="#6c9bfc"/><rect width="45" height="42" rx="8" fill="white" stroke="#b9d4ff" stroke-width="1.4"/><path d="M12 13l8 7-8 7m13-1h8" stroke="#315ce7" fill="none" stroke-width="3.5" stroke-linecap="round"/></g>
        </g>
        <g v-if="scene === 'book' || scene === 'folder' || scene === 'pencil'">
          <g class="chip-pass" transform="translate(345 25) skewY(10)"><rect y="4" width="32" height="32" rx="7" fill="#149884"/><rect width="32" height="32" rx="7" fill="url(#header-mint)" stroke="#8affed" stroke-width="1.5"/><path d="M8 16l6 6L24 10" fill="none" stroke="#0e4972" stroke-width="3.5" stroke-linecap="round"/></g>
        </g>
        <g transform="translate(397 107)" fill="#749cfb"><path d="M-9 0l9-5 9 5v10l-9 5-9-5Z"/><path d="M0 5l9-5v10l-9 5Z" fill="#3669e2"/><path d="M-9 0l9-5 9 5-9 5Z" fill="#aecaff"/></g>
        <circle cx="161" cy="54" r="3.4" fill="#18c5ad"/><circle cx="442" cy="49" r="2" fill="#315ae3"/>
      </g>
    </svg>
  </header>
</template>

<style>
.section-heading {
  position: relative;
  isolation: isolate;
  display: flex;
  align-items: center;
  min-height: 136px;
  padding: 24px max(var(--page-inset), 29%) 24px var(--page-inset);
  margin: 0 calc(-1 * var(--page-inset)) 30px;
  overflow: clip;
  background: linear-gradient(101deg, #fcfdff, #f4f8ff 41%, #e8f1ff);
}
.section-heading::before {
  content: "";
  position: absolute;
  inset: 0;
  z-index: -2;
  pointer-events: none;
  background: radial-gradient(#6187d459 1px, transparent 1.1px) 0 0 / 15px 15px;
  mask-image: linear-gradient(90deg, transparent 12%, black 95%);
}
.section-heading.compact { min-height: 116px; margin-bottom: 22px; }
.heading-content {
  flex: 1;
  min-width: 0;
  display: flex;
  align-items: center;
  gap: 14px 26px;
  flex-wrap: wrap;
}
.heading-content h1 { color: var(--ink); font-size: clamp(28px, 2.25vw, 32px); font-weight: 700; letter-spacing: -.018em; margin: 0; overflow-wrap: anywhere; text-wrap: balance; }
.scene-book .heading-content .el-button {
  padding-inline: 0;
  background: transparent;
  border: 0;
  box-shadow: none;
  color: #204abf;
  font-size: 13px;
}
.scene-book .heading-content .el-button:hover { color: var(--blue); text-decoration: underline; text-underline-offset: 4px; }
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
  max-width: 40%;
  mask-image: linear-gradient(90deg, transparent, black 34%);
  pointer-events: none;
}
.heading-art :is(.subject, .chip-terminal, .chip-pass, .file-sheet) { animation: page-float 6s ease-in-out infinite; }
.heading-art .chip-terminal { animation-delay: -2s; }
.heading-art .chip-pass { animation-delay: -4s; }
.heading-art .file-sheet { animation-duration: 5s; }
.heading-art .file-sheet + .file-sheet { animation-delay: -1s; }
.heading-art .clock-hand { animation: clock-turn 24s linear infinite; }
.heading-art .shine { animation: gleam 6s ease-in-out infinite; }
.heading-art .led { animation: light-up 2.4s ease-in-out infinite; }
.heading-art .signal { stroke-dasharray: 4 46; animation: flow 6s linear infinite; }
.heading-art .trace { stroke-dasharray: 1; animation: draw-trace .65s var(--ease-out) backwards; }
.heading-art .trace.curve { animation-delay: .15s; }
@keyframes page-float { 50% { translate: 0 -4px; } }
@keyframes clock-turn { to { rotate: 1turn; } }
@keyframes gleam { 0%, 36%, 100% { opacity: 0; } 18% { translate: 17px 0; opacity: .9; } }
@keyframes light-up { 50% { opacity: .18; } }
@keyframes flow { to { stroke-dashoffset: -100; } }
@keyframes draw-trace { from { stroke-dashoffset: 1; fill-opacity: 0; } }
@media (max-width: 1024px) {
  .section-heading { min-height: 114px; margin-bottom: 22px; }
  .heading-content { gap: 12px 18px; }
  .scene-calendar.compact h1 { font-size: clamp(22px, 3.35vw, 28px); }
}
@media (max-width: 760px) {
  .section-heading, .section-heading.compact {
    padding: 18px var(--page-inset);
    min-height: 98px;
    margin-bottom: 20px;
  }
  .heading-content { gap: 12px; }
  .heading-content > div:first-child, .heading-content > h1 { width: 100%; padding-right: 32%; }
  .heading-content h1 { font-size: 22px; }
  .heading-art { right: -12px; max-width: 56%; width: 254px; height: auto; }
  .section-heading:has(.heading-content > .el-select, .button-row > :nth-child(2)) .heading-art {
    width: 174px;
    top: 0;
    bottom: auto;
    mask-image: linear-gradient(black 75%, transparent);
  }
  .heading-content .el-button { height: 35px; font-size: 13px; padding-inline: 11px; }
  .heading-content .button-row { flex-wrap: wrap; justify-content: flex-start; gap: 7px; }
}
</style>
