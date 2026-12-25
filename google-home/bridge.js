// Shows Home motion rooms to Google Home as Matter sensors. Run the main app first.
//
//   node bridge.js            every room
//   node bridge.js "Kitchen"  only the named rooms
//
// Trial: each room appears three times, to find which one Google answers questions about:
// an occupancy sensor, a contact sensor (open = movement), and a plug (on = movement).
import { fileURLToPath } from "node:url";
import { mkdirSync } from "node:fs";
import { Endpoint, Environment, ServerNode, VendorId } from "@matter/main";
import { BridgedDeviceBasicInformationServer } from "@matter/main/behaviors/bridged-device-basic-information";
import { OccupancySensingServer } from "@matter/main/behaviors/occupancy-sensing";
import { OccupancySensing } from "@matter/main/clusters/occupancy-sensing";
import { QrCode } from "@matter/main/types";
import { ContactSensorDevice } from "@matter/main/devices/contact-sensor";
import { OnOffPlugInUnitDevice, OnOffPlugInUnitRequirements } from "@matter/main/devices/on-off-plug-in-unit";
import { OccupancySensorDevice } from "@matter/main/devices/occupancy-sensor";
import { AggregatorEndpoint } from "@matter/main/endpoints/aggregator";

const STATE_URL = "http://localhost:8080/api/state";
const RECENT_S = 30;   // movement this recent counts, so a short pause doesn't read as empty
const VENDOR_ID = 0xfff1, PRODUCT_ID = 0x8000;   // Matter test IDs: must match the Google Home developer project

const wanted = process.argv.slice(2);

async function readRooms() {
    const reply = await fetch(STATE_URL, { signal: AbortSignal.timeout(2000) });
    if (!reply.ok) throw new Error(`The app answered ${reply.status}`);
    return (await reply.json()).rooms;
}

async function firstRooms() {
    for (let told = false; ; ) {
        try {
            const rooms = (await readRooms()).filter(r => !wanted.length || wanted.includes(r.name));
            if (rooms.length) return rooms;
            throw new Error("no matching room");
        } catch (e) {
            if (!told) console.log(`Waiting for the Home motion app (${e.message})`);
            told = true;
            await new Promise(r => setTimeout(r, 5000));
        }
    }
}

// Pairing details live with the other private data, outside git.
const storage = fileURLToPath(new URL("../data/matter", import.meta.url));
mkdirSync(storage, { recursive: true, mode: 0o700 });
Environment.default.vars.set("storage.path", storage);
// Announce on one interface only: VPN tunnels would add addresses the phone can't reach.
Environment.default.vars.set("mdns.networkInterface", process.env.BRIDGE_INTERFACE ?? "en0");
Environment.default.vars.set("log.level", process.env.BRIDGE_LOG ?? "warn");

const rooms = await firstRooms();
const server = await ServerNode.create({
    id: "home-motion",
    network: { port: 5540 },
    productDescription: { name: "Home motion", deviceType: AggregatorEndpoint.deviceType },
    basicInformation: {
        vendorId: VendorId(VENDOR_ID), vendorName: "Home motion",
        productId: PRODUCT_ID, productName: "Home motion", productLabel: "ESP32 room sensors", nodeLabel: "Home motion",
        serialNumber: "home-motion-1",
        hardwareVersion: 1, hardwareVersionString: "1", softwareVersion: 1, softwareVersionString: "1",
    },
});
const aggregator = new Endpoint(AggregatorEndpoint, { id: "rooms" });
await server.add(aggregator);

const Occupancy = OccupancySensorDevice.with(
    BridgedDeviceBasicInformationServer, OccupancySensingServer.with(OccupancySensing.Feature.PassiveInfrared));
const Contact = ContactSensorDevice.with(BridgedDeviceBasicInformationServer);

// "Turn everything off" must not change what the sensor says.
class ReadOnlyOnOff extends OnOffPlugInUnitRequirements.OnOffServer {
    on() {}
    off() {}
    toggle() {}
    offWithEffect() {}
    onWithRecallGlobalScene() {}
    onWithTimedOff() {}
}
const Plug = OnOffPlugInUnitDevice.with(BridgedDeviceBasicInformationServer, ReadOnlyOnOff);

const info = (label, serial) => ({
    nodeLabel: label.slice(0, 32), productName: "Home motion room", serialNumber: serial, reachable: true,
});
const sensors = new Map();
for (const { mac, name } of rooms) {
    const id = mac.replaceAll(":", "");
    const occupancy = new Endpoint(Occupancy, {
        id: `motion-${id}`,
        bridgedDeviceBasicInformation: info(`${name} motion`, `m-${id}`),
        occupancySensing: {
            occupancy: { occupied: false },
            occupancySensorType: OccupancySensing.OccupancySensorType.Pir,
            occupancySensorTypeBitmap: { pir: true },
        },
    });
    const contact = new Endpoint(Contact, {
        id: `door-${id}`,
        bridgedDeviceBasicInformation: info(`${name} movement`, `d-${id}`),
        booleanState: { stateValue: true },   // true = closed = no movement
    });
    const plug = new Endpoint(Plug, {
        id: `plug-${id}`,
        bridgedDeviceBasicInformation: info(`${name} activity`, `p-${id}`),
        onOff: { onOff: false },
    });
    await aggregator.add(occupancy);
    await aggregator.add(plug);
    await aggregator.add(contact);
    sensors.set(mac, { name, occupancy, contact, plug, last: "" });
}

async function update() {
    let current = [];
    try { current = await readRooms(); } catch { /* the app is down: show the rooms as offline */ }
    for (const [mac, s] of sensors) {
        const room = current.find(r => r.mac === mac);
        const online = !!room && ["motion", "still"].includes(room.status);
        const moving = online && (room.status === "motion" ||
            (room.last_motion_ago !== null && room.last_motion_ago < RECENT_S));
        const now = !online ? "offline" : moving ? "movement" : "no movement";
        if (now === s.last) continue;
        // Never leave an old "movement" behind when the room goes offline.
        await s.occupancy.set({ bridgedDeviceBasicInformation: { reachable: online }, occupancySensing: { occupancy: { occupied: moving } } });
        await s.contact.set({ bridgedDeviceBasicInformation: { reachable: online }, booleanState: { stateValue: !moving } });
        await s.plug.set({ bridgedDeviceBasicInformation: { reachable: online }, onOff: { onOff: moving } });
        s.last = now;
        console.log(`${new Date().toLocaleTimeString()}  ${s.name}: ${now}`);
    }
}

// The update loop below would otherwise keep a stopped bridge half alive.
for (const signal of ["SIGINT", "SIGTERM"]) process.once(signal, async () => {
    setTimeout(() => process.exit(1), 5000).unref();
    try { await server.close(); } finally { process.exit(0); }
});

await server.start();
if (server.lifecycle.isCommissioned) console.log("Already paired with Google Home.");
else {
    const { qrPairingCode, manualPairingCode } = server.state.commissioning.pairingCodes;
    console.log(`Scan this in the Google Home app:\n\n${QrCode.get(qrPairingCode)}\nSetup code: ${manualPairingCode}`);
}

for (;;) {
    try { await update(); } catch (e) { console.error("Update failed:", e.message); }
    await new Promise(r => setTimeout(r, 1000));
}
