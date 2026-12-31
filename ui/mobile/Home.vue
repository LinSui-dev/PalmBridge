<script setup lang="ts">
import Launch from "../Launch.vue";
import { ref } from "vue";
import {
  Settings2,
  ScanLine,
  Monitor,
  RefreshCw,
  Ellipsis,
  ArrowRight,
} from "lucide-vue-next";
import Mark from "../Mark.vue";
import { devices, locked } from "./main";
const target = ref("");
function open(uid: string, manage = false) {
  document.dispatchEvent(
    new CustomEvent("palm-device", { detail: { uid, manage } }),
  );
}
</script>
<template>
  <Launch />
  <header>
    <Mark />PalmBridge<button
      id="identity"
      aria-label="本机设置"
      :disabled="locked"
    >
      <Settings2 />
    </button>
  </header>
  <section class="connect">
    <h1 id="headline">连接电脑</h1>
    <div id="targetLine">
      <input
        id="target"
        v-model="target"
        maxlength="64"
        :disabled="locked"
        aria-label="电脑 ID"
        placeholder="输入电脑 ID"
        autocomplete="off"
        @keydown.enter.prevent="($refs.start as HTMLButtonElement).click()"
      />
      <button id="scan" :disabled="locked" aria-label="扫码添加电脑">
        <ScanLine />
      </button>
    </div>
    <label id="keep"
      ><input
        type="checkbox"
        id="remember"
        checked
        :disabled="locked"
      />记住此设备</label
    >
    <button class="primary" ref="start" id="start">
      {{ locked ? "取消" : target.trim() ? "连接电脑" : "扫码连接"
      }}<ArrowRight v-if="!locked" />
    </button>
    <p id="status" role="status"></p>
  </section>
  <div class="listTitle">
    <h2>我的电脑</h2>
    <button id="refresh" :disabled="locked" aria-label="刷新设备">
      <RefreshCw />
    </button>
  </div>
  <div id="computerList">
    <section v-if="!devices.length" class="blank">
      <svg viewBox="0 0 134 84" fill="none" aria-hidden="true">
        <path d="M3 75h128" stroke="#bddad2" />
        <rect
          x="21"
          y="10"
          width="88"
          height="54"
          rx="6"
          fill="#d3eee5"
          stroke="#61a99a"
          stroke-width="2"
        />
        <path
          d="M62 65v9m-16 0h29M35 25h26m-26 7h16"
          stroke="#559d90"
          stroke-width="3"
          stroke-linecap="round"
        />
        <rect
          x="82"
          y="29"
          width="28"
          height="46"
          rx="5"
          fill="#f5fffb"
          stroke="#107766"
          stroke-width="2.5"
        />
        <path
          d="M93 69h6"
          stroke="#107766"
          stroke-linecap="round"
          stroke-width="2"
        />
      </svg>
      <strong>还没有已保存的电脑</strong>
      <p>首次连接时勾选「记住此设备」</p>
    </section>
    <div v-for="pc in devices" :key="pc.uid">
      <button
        :disabled="locked"
        :data-online="pc.status === '在线'"
        @click="open(pc.uid)"
      >
        <Monitor /><span
          ><strong>{{ pc.alias || pc.name }}</strong
          ><small
            >{{ pc.alias ? pc.name + " · " : "" }}{{ pc.status
            }}{{
              pc.last ? " · " + new Date(pc.last).toLocaleDateString() : ""
            }}</small
          ></span
        >
      </button>
      <button
        :disabled="locked"
        :aria-label="'管理 ' + pc.name"
        @click="open(pc.uid, true)"
      >
        <Ellipsis />
      </button>
    </div>
  </div>
  <button id="settings" hidden>设备设置</button>
</template>
