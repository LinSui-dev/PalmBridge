<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
const visible = ref(true);
let timer = 0;
function dismiss() {
  visible.value = false;
  window.clearTimeout(timer);
  window.removeEventListener("keydown", dismiss);
  document.removeEventListener("visibilitychange", dismiss);
}
onMounted(() => {
  timer = window.setTimeout(dismiss, 1550);
  window.addEventListener("keydown", dismiss);
  document.addEventListener("visibilitychange", dismiss);
});
onBeforeUnmount(dismiss);
</script>
<template>
  <Teleport to="body">
    <button
      v-if="visible"
      type="button"
      class="launch"
      aria-label="PalmBridge，点击跳过开屏动画"
      @click="dismiss"
      @animationend.self="dismiss"
    >
      <svg
        viewBox="0 0 112 84"
        fill="none"
        aria-hidden="true"
        stroke-linecap="round"
        stroke-linejoin="round"
        stroke-width="6"
      >
        <path
          class="monitor"
          pathLength="1"
          d="M45 61H16Q10 61 10 55V18Q10 12 16 12H72Q78 12 78 18V38M35 61V72M25 72H46"
        />
        <path
          class="phone"
          pathLength="1"
          d="M78 38H95Q101 38 101 44V67Q101 73 95 73H63Q57 73 57 67V44Q57 38 63 38H78"
        />
        <circle cx="79" cy="63" r="2.6" fill="#90f0ce" class="dot" />
      </svg>
      <span>PalmBridge</span>
    </button>
  </Teleport>
</template>
<style scoped>
button.launch {
  position: fixed;
  inset: 0;
  z-index: 2147483646;
  border: none;
  margin: 0;
  padding: 0;
  width: 100%;
  height: 100%;
  border-radius: 0;
  background: #103838;
  color: white;
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: center;
  gap: 18px;
  cursor: pointer;
  animation: depart 260ms 1120ms ease-in both;
}
.launch svg {
  width: 98px;
  height: 74px;
  stroke-width: 6;
}
.launch path {
  stroke: #86e8bf;
  stroke-dasharray: 1 1;
  animation: trace 630ms cubic-bezier(0.22, 0.7, 0.25, 1) both;
}
.launch .phone {
  stroke: #effff9;
  animation-delay: 300ms;
}
.launch .dot {
  animation: appear 200ms 760ms both;
}
.launch span {
  font:
    650 29px/1.2 "Segoe UI",
    system-ui,
    sans-serif;
  letter-spacing: -0.9px;
  animation: appear 440ms 280ms both;
}
@keyframes trace {
  from {
    stroke-dashoffset: 1;
  }
  to {
    stroke-dashoffset: 0;
  }
}
@keyframes appear {
  from {
    opacity: 0;
    transform: translateY(6px);
  }
  to {
    opacity: 1;
    transform: translateY(0);
  }
}
@keyframes depart {
  to {
    opacity: 0;
  }
}
@media (prefers-reduced-motion: reduce) {
  button.launch {
    display: none;
  }
  .launch * {
    animation: none;
  }
}
</style>
