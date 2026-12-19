import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";

const source = readFileSync(new URL("../custom_components/charm/frontend/charm-panel.js", import.meta.url), "utf8");
let Panel;
runInNewContext(source, {
  HTMLElement: class {
    attachShadow() {
      this.shadowRoot = { addEventListener() {} };
      return this.shadowRoot;
    }
  },
  customElements: {
    define(name, type) {
      assert.equal(name, "charm-house-panel");
      Panel = type;
    },
  },
  Date,
  document: { hidden: false, createElement: () => ({
    dataset: {}, remove() { this.isConnected = false; },
  }) },
});
assert.ok(Panel, "Frontend must register CHaRM component");

function mkRoom(id, type = "android_tv", is_on = true) {
  return { id, type, is_on, streamer_media: `media_player.${id}`, streamer_remote: `remote.${id}` };
}
function entity(state, attributes = {}) {
  return { state, attributes };
}
function check(states, room) {
  const panel = new Panel();
  panel._hass = { states };
  return panel._roomStatus(room);
}

{
  const room = mkRoom("kitchen", "android_tv", false);
  const states = {
    [room.streamer_media]: entity("playing", { app_name: "Channels" }),
    [room.streamer_remote]: entity("on", { current_activity: "com.getchannels.dvr.app.beta" }),
    "sensor.kitchen_tivo_mqtt_playback": entity("playing", {
      channel: "WGN 9.1", program_title: "Morning News",
    }),
  };
  assert.deepEqual(
    JSON.parse(JSON.stringify(check(states, room))),
    { power: "OFF", detail: "TV off" },
    "TiVo buffering after panel power-off must not show as active TV"
  );
  room.is_on = true;
  assert.deepEqual(
    JSON.parse(JSON.stringify(check(states, room))),
    { power: "ON", channels: true, detail: "WGN 9.1 · Morning News" }
  );
  states["sensor.kitchen_tivo_mqtt_playback"].state = "paused";
  assert.equal(check(states, room).detail, "Paused · WGN 9.1 · Morning News");

  // Explicit Android launcher wins over potentially stale Channels media info.
  states[room.streamer_remote].attributes.current_activity = "com.google.android.tvlauncher";
  assert.equal(check(states, room).detail, "Android Home");
  // An unavailable bridge must not keep showing the last program.
  states[room.streamer_remote].attributes.current_activity = "com.getchannels.dvr.app.beta";
  states["sensor.kitchen_tivo_mqtt_playback"].state = "unavailable";
  assert.equal(check(states, room).detail, "Channels");
}

{
  const room = mkRoom("family", "apple_tv", true);
  const states = {
    [room.streamer_media]: entity("playing", {
      app_name: "Hulu", media_title: "The Bear", media_artist: "Composer",
    }),
  };
  assert.equal(check(states, room).detail, "Hulu · The Bear · Composer");
  assert.equal(check({}, room).detail, "No playback details");
}
{
  const room = mkRoom("bar", "integrated_android_tv", true);
  const states = {
    [room.streamer_media]: entity("playing", {
      app_id: "com.netflix.ninja", media_title: "A Documentary",
    }),
  };
  assert.equal(check(states, room).detail, "Netflix · A Documentary");
}
{
  // Room name can include a descriptor while MQTT device ID remains "master".
  const room = mkRoom("master_bedroom", "android_tv", true);
  const states = {
    [room.streamer_media]: entity("playing", { app_name: "Channels" }),
    "sensor.master_tivo_mqtt_playback": entity("playing", {
      channel_number: "6073", program_title: "Breaking News",
    }),
  };
  assert.equal(check(states, room).detail, "6073 · Breaking News");
  room.is_on = null;
  assert.equal(check(states, room).power, "UNKNOWN");
}
{
  // An ADB media_player can supplement Android TV Remote metadata, but its
  // presence does not override an explicit non-Channels foreground activity.
  const room = mkRoom("bedroom", "android_tv", true);
  room.android_adb_media_entity = "media_player.bedroom_adb";
  const states = {
    [room.streamer_media]: entity("on", {}),
    [room.streamer_remote]: entity("on", {}),
    "media_player.bedroom_adb": entity("playing", {
      app_id: "com.netflix.ninja", media_title: "Sample Episode",
    }),
  };
  assert.equal(check(states, room).detail, "Netflix · Sample Episode");
  states[room.streamer_remote].attributes.current_activity = "com.google.android.tvlauncher";
  assert.equal(check(states, room).detail, "Android Home");
}
{
  const room = mkRoom("custom_box", "android_tv", true);
  room.channels_app_package = "com.getchannels.dvr.custom";
  const states = {
    [room.streamer_media]: entity("playing", { app_name: "Channels" }),
    [room.streamer_remote]: entity("on", {
      current_activity: "com.getchannels.dvr.custom",
    }),
  };
  assert.equal(check(states, room).detail, "Channels");
  states[room.streamer_remote].attributes.current_activity =
    "com.google.android.tvlauncher";
  assert.equal(check(states, room).detail, "Android Home");
}
{
  const panel = new Panel();
  const slow = {
    parentElement: { clientWidth: 100 },
    scrollWidth: 300,
    classList: { classes: [], add(name) { this.classes.push(name); } },
    style: {
      values: {},
      setProperty(k,v) { this.values[k] = v; },
      set animationDelay(v) { this.values.delay = v; },
    },
  };
  const short = {
    ...slow,
    scrollWidth: 75,
    classList: { classes: [], add(name) { this.classes.push(name); } },
    style: { setProperty() { throw new Error("short title should not scroll"); } },
  };
  panel.shadowRoot.querySelectorAll = () => [slow, short];
  panel._setupStatusTickers();
  assert.deepEqual(slow.classList.classes, ["scrolling"]);
  assert.equal(slow.style.values["--ticker-travel"], "-203px");
  assert.deepEqual(short.classList.classes, []);
}

{
  const panel = new Panel();
  assert.equal(panel._roomIcon({ id: "kitchen", name: "Kitchen" }), "mdi:chef-hat");
  assert.equal(panel._roomIcon({ id: "media_room", name: "Media Room" }), "mdi:theater");
  assert.equal(panel._roomIcon({ id: "family_room", name: "Family Room" }), "mdi:sofa-outline");
  assert.equal(panel._roomIcon({ id: "bar", name: "Bar" }), "mdi:glass-cocktail");
  assert.equal(panel._roomIcon({ id: "florence_bedroom", name: "Florence Bedroom" }), "mdi:bed-outline");
  assert.equal(panel._roomIcon({ id: "walkout", name: "walkout" }), "mdi:door-open");
  assert.equal(panel._roomIcon({ id: "anything", name: "Workshop" }), "mdi:television");
  assert.equal(
    panel._roomIcon({ id: "kitchen", name: "Kitchen", room_icon: "mdi:coffee" }),
    "mdi:coffee", "user-configured icon should override heuristics"
  );
  assert.equal(
    panel._roomIcon({ id: "kitchen", name: "Kitchen", room_icon: 'mdi:home" onclick="bad' }),
    "mdi:chef-hat", "invalid icon must not inject HTML attributes"
  );
  panel._rooms = [
    { ...mkRoom("kitchen", "android_tv", false), name: "Kitchen", tune_status:"idle", favorites:[] },
    { ...mkRoom("florence_bedroom", "android_tv", false), name: "Florence Bedroom", tune_status:"idle", favorites:[], room_icon:"mdi:flower" },
  ];
  panel._selected = "kitchen";
  panel._mobileView = "rooms";
  panel._household = { interface_mode:"nested", configured:true };
  panel._hass = {states:{}};
  panel.shadowRoot.querySelector = () => null;
  panel.shadowRoot.querySelectorAll = () => [];
  panel._render();
  assert.match(panel.shadowRoot.innerHTML, /<ha-icon icon="mdi:chef-hat"><\/ha-icon>/);
  assert.match(panel.shadowRoot.innerHTML, /<ha-icon icon="mdi:flower"><\/ha-icon>/);
  assert.match(panel.shadowRoot.innerHTML, /grid-auto-rows:146px/,
    "every overview grid row must have the same tile height");
  assert.match(panel.shadowRoot.innerHTML, /grid-template-columns:repeat\(auto-fill,minmax\(min\(100%,210px\),1fr\)\)/);
  assert.match(panel.shadowRoot.innerHTML, /height:auto; min-height:90px/,
    "phone cards must retain touch-friendly sizing without forcing 146px tiles");
}

{
  // No DOM renderer is required to test that the panel provides the same
  // drill-down behavior and stable control placement across device types.
  const panel = new Panel();
  panel.shadowRoot.querySelector = () => null;
  panel.shadowRoot.querySelectorAll = () => [];
  const family = {
    ...mkRoom("family", "apple_tv", true),
    name: "Family Room", power_quality: "observed",
    tune_status: "idle", favorites: [{ name: "ABC", number: "7.1" }],
    last_channel: "7.1", default_channel: "2.1",
  };
  const kitchen = {
    ...mkRoom("kitchen", "android_tv", false),
    name: "Kitchen", power_quality: "observed",
    tune_status: "idle", favorites: [{ name: "CBS", number: "2.1" }],
    last_channel: "2.1", default_channel: "2.1", android_api_configured: true,
  };
  panel._rooms = [family, kitchen];
  panel._selected = "family";
  panel._hass = { states: {
    "media_player.family": entity("playing", {
      source_list: ["Channels", "Netflix", "Prime Video", "Disney+"],
      app_name: "Channels", media_title: "Live game",
    }),
  }};
  panel._render();
  assert.match(panel.shadowRoot.innerHTML, /class="layout mobile-list/);
  assert.match(panel.shadowRoot.innerHTML, /TV off/);
  assert.match(panel.shadowRoot.innerHTML, /Netflix/);
  assert.match(panel.shadowRoot.innerHTML, /Prime Video/);
  assert.match(panel.shadowRoot.innerHTML, /data-action="app"/);
  assert.match(panel.shadowRoot.innerHTML, /class="transport"/);
  assert.match(panel.shadowRoot.innerHTML, /class="level-stack" role="group" aria-label="Volume controls"/);
  assert.match(panel.shadowRoot.innerHTML, /class="level-stack" role="group" aria-label="Channel controls"/);
  const transportBlock = panel.shadowRoot.innerHTML.split('class="transport"')[1].split('</div>')[0];
  assert.ok(transportBlock.indexOf("skip_backward") < transportBlock.indexOf("play_pause"));
  assert.ok(transportBlock.indexOf("play_pause") < transportBlock.indexOf("skip_forward"));
  assert.match(transportBlock, /aria-label="Pause"/);

  const click = (dataset) => panel._click({
    target: { closest: () => ({ dataset, disabled: false }) },
  });
  click({ room: "family" });
  assert.equal(panel._mobileView, "remote");
  assert.match(panel.shadowRoot.innerHTML, /class="layout mobile-detail/);
  assert.match(panel.shadowRoot.innerHTML, /data-action="rooms-back"/);
  assert.match(panel.shadowRoot.innerHTML, /aria-label="Directional navigation"/);
  click({ action: "advanced-toggle" });
  assert.equal(panel._advancedOpen, true);
  assert.match(panel.shadowRoot.innerHTML, /aria-label="Directional navigation"/);
  assert.match(panel.shadowRoot.innerHTML, /data-channel-input/);
  click({ action: "rooms-back" });
  assert.equal(panel._mobileView, "rooms");
  assert.match(panel.shadowRoot.innerHTML, /class="layout mobile-list/);
  click({ room: "kitchen" });
  assert.match(panel.shadowRoot.innerHTML, /data-action="channels_home"/);
  assert.match(panel.shadowRoot.innerHTML, /Open Channels/);
  const appBlock = panel.shadowRoot.innerHTML.split('class="app-tiles"')[1].split("</div>")[0];
  assert.ok(appBlock.indexOf("Open Channels") < appBlock.indexOf("Open Netflix"));
  assert.equal((appBlock.match(/class="app-logo"/g) || []).length, 5);
  assert.ok(appBlock.includes("Open Disney+"));
  assert.match(appBlock, /data:image\/png;base64,/);
  assert.match(appBlock, /data:image\/svg\+xml,/);
  assert.ok(!panel.shadowRoot.innerHTML.includes("App launch may require"));
  assert.match(panel.shadowRoot.innerHTML, /data-action="guide"/);
  assert.match(panel.shadowRoot.innerHTML, /compact-status/);
  assert.match(panel.shadowRoot.innerHTML, /data-action="power_on"/);
}


{
  // Household appearance is applied on first load, not re-applied during
  // HA's periodic 3-second polls while the user is viewing a TV remote.
  async function expectMode(mode, count, expectedView) {
    const panel = new Panel();
    panel.shadowRoot.querySelector = () => null;
    panel.shadowRoot.querySelectorAll = () => [];
    let modeNow = mode;
    const rooms = ["family", "kitchen"].slice(0, count).map((id) => ({
      ...mkRoom(id, "apple_tv", true), name: id,
      tune_status: "idle", favorites: [], power_quality: "observed",
    }));
    panel._hass = {
      states: {},
      callWS: async () => ({
        rooms,
        household: { configured: true, interface_mode: modeNow },
      }),
    };
    await panel._loadRooms();
    assert.equal(panel._mobileView, expectedView,
      `incorrect landing view for ${mode} with ${count} TV(s)`);
    assert.match(
      panel.shadowRoot.innerHTML,
      new RegExp(`mode-${mode}`),
    );
    panel._mobileView = expectedView === "rooms" ? "remote" : "rooms";
    const manuallySelected = panel._mobileView;
    await panel._loadRooms();
    assert.equal(panel._mobileView, manuallySelected,
      "polling must never reset navigation during use");
    modeNow = mode === "nested" ? "single" : "nested";
    await panel._loadRooms();
    assert.equal(panel._mobileView, modeNow === "single" ? "remote" : "rooms",
      "changing household preference must reset the landing view");
  }

  await expectMode("auto", 1, "remote");
  await expectMode("auto", 2, "rooms");
  await expectMode("single", 2, "remote");
  await expectMode("nested", 1, "rooms");
  await expectMode("nested", 2, "rooms");
}

console.log("CHaRM room sidebar status tests passed");

{
  const panel = new Panel();
  const room = mkRoom("native", "apple_tv");
  room.favorites = [
    {number: "directv:ESPNHD", channel_aliases: ["ESPN", "ESPNHD", "206"]},
    {number: "xfinity:1:2", channel_aliases: ["ESPN", "ESPND", "32"]},
  ];
  room.native_requested = "xfinity:1:2";
  const attrs = {app_name: "Stream", media_title: "Monday Night Football"};
  panel._hass = {states: {[room.streamer_media]: entity("playing", attrs)}};
  assert.equal(panel._roomStatus(room).detail, "Xfinity Stream · Monday Night Football");
  assert.equal(panel._nativeFavoriteState(room).active, "");
  assert.equal(panel._nativeFavoriteState(room).selected, "xfinity:1:2");
  attrs.media_channel = "ESPN";
  assert.equal(panel._nativeFavoriteState(room).active, "xfinity:1:2");
  attrs.app_name = "DIRECTV";
  assert.equal(panel._nativeFavoriteState(room).active, "directv:ESPNHD");
  attrs.media_channel = "CNN";
  assert.equal(panel._nativeFavoriteState(room).selected, "");
  attrs.app_name = "Netflix";
  assert.equal(panel._nativeFavoriteState(room).active, "");
  attrs.app_name = "Stream";
  attrs.media_channel = "ESPN";
  panel._hass.connection = {connected: false};
  assert.equal(panel._nativeFavoriteState(room).active, "");
  panel._hass.connection.connected = true;
  room.is_on = false;
  assert.equal(panel._nativeFavoriteState(room).active, "");
  assert.equal(panel._appLabel("com.att.tv"), "DIRECTV");
  assert.equal(panel._appLabel("com.xfinity.cloudtvr.tenfoot"), "Xfinity Stream");
}

{
  const panel = new Panel();
  const outer = {scrollTop: 840, scrollLeft: 0};
  const shadow = {host: outer};
  panel.parentNode = shadow;
  panel.scrollTop = 12;
  panel.scrollLeft = 0;
  panel.shadowRoot.querySelector = () => null;
  panel.shadowRoot.querySelectorAll = () => [];
  let html;
  Object.defineProperty(panel.shadowRoot, 'innerHTML', {
    get: () => html,
    set: value => {html=value; outer.scrollTop=0; panel.scrollTop=0;},
  });
  panel._hass = {states: {}};
  panel._render();
  assert.equal(outer.scrollTop, 840, 'restore HA scroll container across shadow boundary');
  assert.equal(panel.scrollTop, 12, 'restore panel scroll after content replacement');
  panel._error = 'Changed status forces another render';
  panel._render();
  assert.equal(outer.scrollTop, 840, 'repeated state changes must not jump to top');
}

{
  // Simulate the panel inside HA's drawer across a shadow boundary.
  const panel = new Panel();
  const styles = [];
  panel.isConnected = true;
  panel.parentNode = {host: {parentNode: {
    localName: "ha-drawer",
    shadowRoot: {append(style) { style.isConnected = true; styles.push(style); }},
  }}};
  panel.shadowRoot.querySelector = () => null;
  panel.shadowRoot.querySelectorAll = () => [];
  const rooms = [{...mkRoom("a", "apple_tv", true), name:"Living Room"},
                 {...mkRoom("b", "apple_tv", true), name:"Guest Room"}];
  panel._hass = {states:{}, callWS: async () => ({rooms})};
  panel._syncKioskShell();
  assert.equal(styles.length, 0);
  panel._kiosk = true;
  panel._shortcut = "guest_room";
  await panel._loadRooms();
  await panel._loadRooms();
  assert.equal(styles.length, 1);
  assert.match(styles[0].textContent, /sidebar-shell/);
  assert.equal(panel._selected, "b");
  assert.doesNotMatch(panel.shadowRoot.innerHTML, /<aside|<header|data-action="rooms-back"/);
  rooms.pop();
  await panel._loadRooms();
  assert.match(panel.shadowRoot.innerHTML, /TV unavailable/);
  assert.doesNotMatch(panel.shadowRoot.innerHTML, /data-action="power_on"/);
  panel._kiosk = false;
  panel._syncKioskShell();
  assert.equal(styles[0].isConnected, false);
}
