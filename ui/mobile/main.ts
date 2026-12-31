import { createApp, shallowRef } from "vue";
import Home from "./Home.vue";
export type Device = {
  uid: string;
  name: string;
  alias?: string;
  last?: number;
  status: string;
};
export const devices = shallowRef<Device[]>([]);
export const locked = shallowRef(false);
export function update(rows: Device[], busy: boolean) {
  devices.value = rows;
  locked.value = busy;
}
createApp(Home).mount("#mobile");
