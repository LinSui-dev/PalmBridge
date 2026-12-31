<script setup lang="ts">
import Launch from "../Launch.vue";
import { ref, computed, onMounted, onUnmounted, nextTick } from "vue";
import { invoke } from "@tauri-apps/api/core";
import {
  Monitor,
  Smartphone,
  Network,
  Copy,
  RefreshCw,
  ChevronRight,
  ShieldCheck,
  Moon,
  KeyRound,
  LoaderCircle,
  Wifi,
  Power,
  Plus,
  Settings2,
  ScanLine,
} from "lucide-vue-next";
import Mark from "../Mark.vue";
type Service = {
  address: string;
  id: string;
  name: string;
  note: string;
  monitor: boolean;
  enabled: boolean;
  ready: boolean;
  configured: boolean;
  limit: number | null;
  route: string;
  month: number | null;
  rolling: number | null;
  shared: number | null;
  remote: number | null;
  reachable: boolean | null;
  checked: string;
};
type Phone = {
  uid: string;
  name: string;
  active: boolean;
  temporary: boolean;
  qr: boolean;
};
type State = {
  host: string;
  name: string;
  uid: string;
  url: string;
  directory: string;
  password: boolean;
  qr: string;
  expires: number;
  active: string;
  connection: string;
  busy: boolean;
  flow: string;
  stay: boolean;
  phones: Phone[];
  mode: string;
  services: Service[];
  routes: string[];
};
const pages = [
  { name: "本机", icon: Monitor },
  { name: "授权手机", icon: Smartphone },
  { name: "中继服务", icon: Network },
];
const tab = ref(0),
  state = ref<State>(),
  pending = ref(false),
  notice = ref(""),
  fault = ref("");
const panel = ref<HTMLDialogElement>(),
  confirmBox = ref<HTMLDialogElement>(),
  question = ref(""),
  section = ref("");
let accept: () => void = () => {},
  timer = 0,
  hide = 0,
  reading = false;
const name = ref(""),
  url = ref(""),
  password = ref(""),
  revoke = ref(false);
const selected = ref("cloud"),
  strategy = ref(""),
  service = computed(() =>
    state.value?.services.find((p) => p.id === selected.value),
  );
const form = ref({
  name: "",
  fields: [] as string[],
  route: "",
  enabled: false,
  monitor: true,
  limit: "",
});
const call = <T,>(op: string, data: object = {}) =>
  invoke<T>("request", { op, data });
const relay = computed(() => {
  const s = state.value;
  if (
    !s ||
    s.mode === "off" ||
    !s.services.some((x) => x.enabled && (s.mode === "auto" || s.mode === x.id))
  )
    return "仅直连";
  const ready = s.services.filter(
    (x) =>
      x.ready &&
      ((s.mode === "auto" && x.reachable === true) || s.mode === x.id),
  );
  return ready.length ? "中继备用" : "中继未就绪";
});
function toast(text: string) {
  notice.value = text;
  clearTimeout(hide);
  hide = window.setTimeout(() => (notice.value = ""), 3200);
}
async function refresh() {
  if (reading || pending.value) return;
  reading = true;
  try {
    const next = await call<State>("state");
    if (!state.value) strategy.value = next.mode;
    state.value = next;
    fault.value = "";
  } catch (e) {
    fault.value = String(e);
  } finally {
    reading = false;
  }
}
async function run(op: string, data: object = {}, msg = "已更新") {
  if (pending.value) return;
  pending.value = true;
  notice.value = "";
  try {
    const result = await call<string | boolean>(op, data);
    if (op === "service" && typeof result === "string") selected.value = result;
    if (op === "remove") {
      selected.value = "cloud";
      strategy.value = "";
    }
    panel.value?.close();
    password.value = "";
    form.value.fields = [];
    toast(op === "check" ? String(result) : msg);
  } catch (e) {
    toast(String(e));
  } finally {
    pending.value = false;
    await refresh();
    if (!strategy.value) strategy.value = state.value?.mode || "off";
  }
}
function ask(message: string, fn: () => void) {
  question.value = message;
  accept = fn;
  confirmBox.value?.showModal();
}
function tray(action: string) {
  const s = state.value;
  if (action === "quit")
    ask(
      s?.active
        ? "退出将断开当前手机，确定退出？"
        : "退出后将无法连接此电脑，确定退出？",
      () => call("quit"),
    );
  if (!s) return;
  if (action === "disconnect" && s.active)
    ask("断开当前手机？", () => run("disconnect", { flow: s.flow }));
  if (action === "sleep") run("stay", { value: !s.stay });
}
Object.assign(window, { trayAction: tray });
onMounted(() => {
  refresh();
  timer = window.setInterval(refresh, 900);
});
onUnmounted(() => clearInterval(timer));
async function edit(type: string) {
  const s = state.value!;
  section.value = type;
  notice.value = "";
  name.value = s.name;
  url.value = s.url;
  password.value = "";
  revoke.value = false;
  if (type === "服务配置") {
    const p = service.value;
    form.value = {
      name: p?.name || "",
      fields: Array(selected.value === "cloud" ? 4 : 3).fill(""),
      route: p?.route || "TLS 443",
      enabled: p?.enabled || false,
      monitor: p?.monitor ?? true,
      limit: p?.limit?.toString() || "",
    };
  }
  await nextTick();
  panel.value?.showModal();
}
function save() {
  if (section.value === "本机设置")
    return run("register", { name: name.value, url: url.value });
  if (section.value === "访问密码") {
    const fn = () =>
      run(
        "password",
        { value: password.value, revoke: revoke.value },
        "密码已更新",
      );
    return revoke.value ? ask("撤销全部授权并断开当前手机？", fn) : fn();
  }
  saveService(false);
}
function saveService(preview: boolean) {
  const fn = () =>
    run(
      "service",
      { ...form.value, id: selected.value, preview },
      preview ? "已保存并停用服务，正在核对用量" : "服务已保存",
    );
  if (preview || form.value.enabled || service.value?.enabled)
    ask(
      preview
        ? "保存配置并暂停此服务，核对账户用量？"
        : "保存会关闭原中继通道，启用中继可能产生流量费用。确认保存？",
      fn,
    );
  else fn();
}
function apply() {
  const fn = () => run("mode", { id: strategy.value }, "策略已应用");
  strategy.value === "auto"
    ? ask(
        "将定期检测已启用服务，按顺序使用首个可达服务。检测会消耗少量流量，继续？",
        fn,
      )
    : fn();
}
async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(text);
    toast("已复制");
  } catch {
    toast("请选中内容手动复制");
  }
}
function gb(n: number | null) {
  return n == null ? "—" : n.toFixed(3) + " GB";
}
</script>
<template>
  <Launch />
  <aside>
    <div class="brand"><Mark />PalmBridge</div>
    <div class="session" :class="{ online: state?.active }" v-if="state">
      <div class="live" role="status">
        <LoaderCircle class="spin" v-if="state.busy" /><i v-else />{{
          state.connection
        }}
      </div>
      <p v-if="state.active">{{ state.active }}</p>
      <button v-if="state.active" @click="tray('disconnect')">断开连接</button>
      <small><Wifi />{{ relay }}</small>
    </div>
    <nav>
      <button
        v-for="(p, i) in pages"
        :key="p.name"
        :class="{ chosen: i === tab }"
        @click="
          tab = i;
          refresh();
        "
      >
        <component :is="p.icon" />{{ p.name }}
      </button>
    </nav>
    <button class="exit" @click="tray('quit')"><Power />退出程序</button>
  </aside>
  <main v-if="state" :key="tab">
    <header>
      <h1>{{ pages[tab].name }}</h1>
      <span>{{ state.host }}</span>
    </header>
    <template v-if="tab === 0">
      <section class="pair">
        <div>
          <small>电脑 ID</small>
          <h2>
            {{ state.name || "设置本机 ID"
            }}<button
              v-if="state.name"
              class="plain"
              title="复制 ID"
              @click="copy(state.name)"
            >
              <Copy />
            </button>
          </h2>
          <p>{{ state.directory }}</p>
          <button class="primary" @click="edit('本机设置')">
            <Settings2 />{{ state.name ? "编辑本机" : "设置电脑 ID" }}
          </button>
        </div>
        <div class="qr" v-if="state.qr">
          <small>扫码即授权，仅限可信手机</small
          ><img :src="state.qr" alt="手机配对二维码" /><button
            class="plain"
            title="刷新二维码"
            @click="run('rotate', {}, '二维码已刷新')"
          >
            <RefreshCw />{{ state.expires }} 秒后更新
          </button>
        </div>
        <ScanLine v-else class="placeholder" />
      </section>
      <h3>访问与连接</h3>
      <button class="line" @click="edit('访问密码')">
        <KeyRound />访问密码<span>{{
          state.password ? "已设置" : "未设置"
        }}</span
        ><ChevronRight />
      </button>
      <button class="line" @click="tab = 1">
        <ShieldCheck />授权手机<span>{{ state.phones.length }} 部</span
        ><ChevronRight />
      </button>
      <button
        class="line"
        role="switch"
        :aria-checked="state.stay"
        @click="tray('sleep')"
      >
        <Moon />运行时防止电脑睡眠<span
          class="switch"
          :class="{ on: state.stay }"
        ></span>
      </button>
    </template>
    <template v-else-if="tab === 1">
      <div class="bar">
        <p v-if="state.phones.length">
          已授权 {{ state.phones.length }} 部手机
        </p>
        <span v-else />
        <button
          @click="
            refresh();
            toast('已请求刷新');
          "
        >
          <RefreshCw />刷新
        </button>
      </div>
      <div v-if="!state.phones.length" class="empty">
        <Smartphone />
        <h3>暂无授权手机</h3>
        <p>使用手机扫码连接，在这里管理访问权限。</p>
        <button @click="tab = 0">返回本机配对</button>
      </div>
      <div class="line" v-for="p in state.phones" :key="p.uid">
        <Smartphone />
        <div>
          {{ p.name
          }}<small
            >{{ p.qr ? "扫码" : "电脑 ID" }}{{ p.temporary ? " · 临时" : ""
            }}{{ p.active ? " · 正在控制" : "" }}</small
          >
        </div>
        <span /><button
          class="danger"
          @click="
            ask('撤销 ' + p.name + ' 的授权？正在控制的手机会断开。', () =>
              run('revoke', { id: p.uid }),
            )
          "
        >
          撤销授权
        </button>
      </div>
    </template>
    <template v-else>
      <h3>连接策略</h3>
      <div class="bar">
        <select aria-label="选择连接策略" v-model="strategy">
          <option value="off">仅直连</option>
          <option value="auto">自动选择可达服务</option>
          <option v-for="p in state.services" :key="p.id" :value="p.id">
            直连优先 · {{ p.name }} 备用
          </option></select
        ><button
          class="primary"
          @click="apply"
          :disabled="pending || strategy === state.mode"
        >
          应用策略
        </button>
      </div>
      <div class="bar">
        <h3>服务列表</h3>
        <button
          class="plain"
          @click="
            selected = 'new';
            edit('服务配置');
          "
        >
          <Plus />外部 TURN
        </button>
      </div>
      <div v-for="p in state.services" :key="p.id" class="provider">
        <div class="bar">
          <b>{{ p.name }}</b>
          <button class="check" :disabled="pending || !p.enabled || (state.mode !== 'auto' && state.mode !== p.id)"
            :title="!p.enabled ? '请先启用服务' : state.mode !== 'auto' && state.mode !== p.id ? '请在连接策略中选用该服务' : ''"
            @click="ask('检测 ' + p.name + ' 会消耗少量流量，继续？', () => run('check', { id: p.id }))">检测连通性</button>
          <button
            @click="
              selected = p.id;
              edit('服务配置');
            "
          >
            <Settings2 />配置
          </button>
        </div>
        <p>{{ p.note }}</p>
        <p
          v-if="p.enabled"
          class="reach"
          :class="{
            failed: p.reachable === false,
            success: p.reachable === true,
          }"
        >
          {{
            p.reachable === null
              ? "尚未检测"
              : p.reachable
                ? "可达"
                : "未能连通"
          }}
        </p>
        <div class="metrics" v-if="p.monitor && p.configured">
          <div>
            本月<strong>{{ gb(p.month) }}</strong>
          </div>
          <div>
            近 32 天<strong>{{ gb(p.rolling) }}</strong>
          </div>
          <div>
            本机上限<strong>{{ p.limit ? p.limit + " GB" : "未限制" }}</strong>
          </div>
        </div>
        <p v-if="p.remote != null">
          账户 TURN {{ gb(p.remote) }} · {{ p.checked }}
        </p>
        <p v-if="p.shared != null">共享预留 {{ gb(p.shared) }} / 300 GB</p>
        <p class="warning" v-if="!p.monitor">
          用量监控已关闭，请自行核对流量费用。
        </p>
      </div>
      <details>
        <summary>共享额度授权信息</summary>
        <p>电脑内部标识</p>
        {{ state.uid }}
        <button class="plain" @click="copy(state.uid)">复制</button>
      </details>
    </template>
  </main>
  <main v-else>
    <p>{{ fault || "正在启动远控服务…" }}</p>
  </main>
  <div class="toast" v-if="(notice || fault || pending) && !panel?.open">
    {{ fault || notice || "正在处理…" }}
  </div>
  <dialog
    ref="panel"
    :class="{ wide: section === '服务配置' }"
    @close="
      password = '';
      form.fields = [];
    "
  >
    <form @submit.prevent="save" v-if="state">
      <div class="bar">
        <h2>{{ section }}</h2>
      </div>
      <template v-if="section === '本机设置'">
        <label
          >电脑 ID<input
            required
            maxlength="64"
            v-model.trim="name"
            placeholder="例如，宿舍电脑"
        /></label>
        <label
          >目录地址（选填）<input
            type="url"
            v-model.trim="url"
            :readonly="!!state.url"
            placeholder="https://"
        /></label>
        <p>留空仅扫码连接。登记后不能更换目录。</p>
      </template>
      <template v-else-if="section === '访问密码'">
        <label
          >固定密码<input
            required
            type="password"
            v-model="password"
            minlength="6"
            maxlength="256"
            placeholder="至少 6 位"
        /></label>
        <label
          ><input
            type="checkbox"
            v-model="revoke"
          />撤销所有手机授权并断开连接</label
        >
      </template>
      <template v-else>
        <label
          >服务名称<input
            required
            v-model="form.name"
            :readonly="selected === 'cloud'"
        /></label>
        <p v-if="service?.configured">
          {{ service.address }} 凭据留空沿用已保存的值。
        </p>
        <div class="fields">
          <label
            v-for="(item, i) in selected === 'cloud'
              ? [
                  'Account ID',
                  'TURN Key ID',
                  'TURN Key Secret',
                  'Analytics 只读令牌',
                ]
              : ['TURN 地址', '用户名', '密码']"
            :key="item"
            >{{ item
            }}<input
              v-model="form.fields[i]"
              :type="i >= 2 ? 'password' : 'text'"
              autocomplete="off"
          /></label>
        </div>
        <label v-if="selected === 'cloud'"
          >连接协议<select v-model="form.route">
            <option v-for="route in state.routes" :key="route">
              {{ route }}
            </option>
          </select></label
        >
        <label v-else
          ><input type="checkbox" v-model="form.monitor" />监控流量</label
        >
        <label v-if="form.monitor"
          >本机上限（GB）<input
            type="number"
            min="1"
            :max="selected === 'cloud' ? 300 : 100000"
            v-model="form.limit"
            :required="selected === 'cloud'"
        /></label>
        <label><input type="checkbox" v-model="form.enabled" />启用服务</label>
        <p class="warning">
          {{
            selected === "cloud"
              ? "共享预留上限 300 GB，账户 TURN 达 500 GB 时停用。需目录授权，无法保证零费用。"
              : "外部中继与连通检测可能产生费用，请关注流量消耗。"
          }}
        </p>
        <div class="service-tools" v-if="selected !== 'new'">
          <button
            type="button"
            v-if="selected === 'cloud'"
            @click="saveService(true)"
          >
            保存并核对用量
          </button>
          <button
            type="button"
            v-if="selected !== 'new'"
            class="danger"
            @click="
              ask('删除该服务的凭据？将保留用量记录。', () =>
                run('remove', { id: selected }),
              )
            "
          >
            删除配置
          </button>
        </div>
      </template>
      <p role="status">{{ notice }}</p>
      <div class="actions">
        <button type="button" @click="panel?.close()">关闭</button>
        <button class="primary" :disabled="pending">{{ pending ? "处理中…" : "保存" }}</button>
      </div>
    </form>
  </dialog>
  <dialog ref="confirmBox">
    <h3>{{ question }}</h3>
    <div class="actions">
      <button autofocus @click="confirmBox?.close()">取消</button
      ><button
        class="primary"
        @click="
          confirmBox?.close();
          accept();
        "
      >
        确认
      </button>
    </div>
  </dialog>
</template>
